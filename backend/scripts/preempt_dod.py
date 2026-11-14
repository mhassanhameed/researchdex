"""Stage 6 DoD: a forced preemption resumes with identical metrics (fixed seed).

`make preempt-dod backend=docker|modal [gpu=T4]`. Modal SPENDS MONEY (a few cents; the stage cap
is checked before every sandbox). Docker is free.

Two runs of the same fixed-seed CNN (synthetic data, dropout, batch norm, shuffled loader, SGD with
a step schedule): A runs uninterrupted; B is killed right after its checkpoint `kill_after` has
been copied out (as the control plane does on every poll) and resumes in a NEW sandbox from those
bytes. B's metrics are what the control plane keeps (everything before checkpoint n, then the new
segment). The check passes only if they equal A's metrics exactly, value for value.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from app.compute.backend import ComputeBackend, RunSpec, SandboxState
from app.compute.telemetry import TelemetryParser
from app.contracts.execution import Hardware

BUNDLE: Final = """
import torch
from pydantic import BaseModel
from torch import nn
from torch.utils.data import DataLoader, TensorDataset


class Experiment:
    class Config(BaseModel):
        epochs: int = 4
        images: int = 2048

    def run(self, cfg, ctx):
        device = ctx.device
        data = torch.Generator().manual_seed(1234)
        x = torch.randn(cfg.images, 3, 32, 32, generator=data)
        y = torch.randint(0, 10, (cfg.images,), generator=data)
        workers = 2 if device == "cuda" else 0
        loader = DataLoader(TensorDataset(x, y), batch_size=128, shuffle=True, num_workers=workers)
        model = nn.Sequential(
            nn.Conv2d(3, 16, 3, padding=1), nn.BatchNorm2d(16), nn.ReLU(), nn.Dropout(0.2),
            nn.Conv2d(16, 32, 3, stride=2, padding=1), nn.ReLU(),
            nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Linear(32, 10),
        ).to(device)
        opt = torch.optim.SGD(model.parameters(), lr=0.1, momentum=0.9, weight_decay=1e-4)
        sched = torch.optim.lr_scheduler.MultiStepLR(opt, [2, 4], 0.1)
        start = 0
        state = ctx.restore()
        if state is not None:
            model.load_state_dict(state["model"])
            opt.load_state_dict(state["opt"])
            sched.load_state_dict(state["sched"])
            start = state["epoch"]
        step = start * len(loader)
        for epoch in range(start, cfg.epochs):
            model.train()
            total = 0.0
            for xb, yb in loader:
                xb, yb = xb.to(device), yb.to(device)
                loss = nn.functional.cross_entropy(model(xb), yb)
                opt.zero_grad()
                loss.backward()
                opt.step()
                ctx.log("loss", loss.item(), step)
                total += loss.item()
                step += 1
            sched.step()
            ctx.log("epoch_loss", total / len(loader), epoch + 1)
            ctx.checkpoint({"model": model.state_dict(), "opt": opt.state_dict(),
                            "sched": sched.state_dict(), "epoch": epoch + 1})
            ctx.progress(epoch + 1, cfg.epochs)
"""


def say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


@dataclass
class Segment:
    ref: str
    metrics: list[tuple[str, str, int, float | None]] = field(default_factory=list)
    checkpoint: bytes | None = None
    kept: int = 0  # metrics before the copied checkpoint
    exit_code: int | None = None
    wall_s: float = 0.0
    restored: bool = False


async def _segment(
    backend: ComputeBackend,
    spec: RunSpec,
    *,
    kill_after: int | None,
    timeout_s: float,
) -> Segment:
    submitted = await backend.submit(spec)
    segment = Segment(ref=submitted.ref)
    parser = TelemetryParser(max_log_bytes=2**20)
    offset = 0
    started = time.monotonic()
    try:
        while time.monotonic() - started < timeout_s:
            result = await backend.poll(submitted.ref, offset)
            done = result.state is not SandboxState.RUNNING
            data = result.output if done else result.output[: result.output.rfind(b"\n") + 1]
            offset += len(data)
            parsed = parser.feed(data, final=done)
            before = len(segment.metrics)
            segment.metrics += [(m.name, m.split, m.step, m.value) for m in parsed.metrics]
            segment.restored = segment.restored or b'"kind":"restored"' in data.replace(b" ", b"")
            if kill_after is not None and parsed.checkpoints:
                n, index = parsed.checkpoints[-1]
                blob = await backend.read_checkpoint(submitted.ref, n) if n >= kill_after else None
                if blob is None and n >= kill_after:
                    # As in the control plane: a checkpoint already replaced is skipped and the
                    # next one is copied instead (the run is killed only after a good copy).
                    say(f"  checkpoint {n} was already replaced; waiting for the next one")
                if blob is not None:
                    segment.checkpoint, segment.kept = blob, before + index
                    await backend.cancel(submitted.ref)  # the forced preemption
                    say(f"  killed after checkpoint {n} ({len(blob)} bytes copied out)")
                    return segment
            if done:
                segment.exit_code = result.exit.code if result.exit else None
                segment.wall_s = result.exit.wall_s or 0.0 if result.exit else 0.0
                return segment
            await asyncio.sleep(1.0)
        raise RuntimeError("the run did not finish in time")
    finally:
        await backend.cleanup(submitted.ref)


async def resume_check(
    backend: ComputeBackend,
    image: str,
    hardware: Hardware,
    *,
    kill_after: int = 2,
    epochs: int = 5,
    timeout_s: float = 1200,
) -> dict[str, Any]:
    device = "cuda" if hardware.gpu else "cpu"
    # On a GPU an epoch of 2,048 images takes well under a poll interval; 16x the data keeps the
    # run alive long enough to be killed mid-run (a finished Modal sandbox keeps no files).
    images = 131072 if hardware.gpu else 2048
    config = json.dumps(
        {
            "params": {"epochs": epochs, "images": images},
            "seed": 7,
            "fidelity": "L3",
            "device": device,
            "time_budget_s": timeout_s,
        }
    ).encode()
    with tempfile.TemporaryDirectory(prefix="rdx-preempt-") as directory:
        bundle = Path(directory)
        (bundle / "experiment.py").write_text(BUNDLE)
        tag = uuid.uuid4().hex[:8]

        def spec(name: str, segment: int = 0, restore: bytes | None = None) -> RunSpec:
            return RunSpec(
                run_id=f"preempt-{tag}-{name}", image=image, bundle_dir=bundle, run_config=config,
                hardware=hardware, timeout_s=int(timeout_s), segment=segment, restore=restore,
            )  # fmt: skip

        say("run A: uninterrupted")
        whole = await _segment(backend, spec("a"), kill_after=None, timeout_s=timeout_s)
        say(f"  exit {whole.exit_code}, {len(whole.metrics)} metric points")
        say(f"run B: killed after checkpoint {kill_after}, then resumed in a new sandbox")
        first = await _segment(backend, spec("b"), kill_after=kill_after, timeout_s=timeout_s)
        second = await _segment(
            backend, spec("b", 1, first.checkpoint), kill_after=None, timeout_s=timeout_s
        )
        say(f"  resumed segment: exit {second.exit_code}, restored={second.restored}")
    resumed = first.metrics[: first.kept] + second.metrics
    identical = whole.exit_code == 0 and second.exit_code == 0 and resumed == whole.metrics
    differing = [(a, b) for a, b in zip(whole.metrics, resumed, strict=False) if a != b][:5]
    return {
        "identical": identical,
        "points_uninterrupted": len(whole.metrics),
        "points_resumed": len(resumed),
        "dropped_after_checkpoint": len(first.metrics) - first.kept,
        "restored": second.restored,
        "first_differences": differing,
        "final_epoch_loss": [m[3] for m in whole.metrics if m[0] == "epoch_loss"][-1:],
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["docker", "modal"], default="docker")
    parser.add_argument("--gpu", default="T4")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    from app.core.config import get_settings

    settings = get_settings()
    if args.backend == "docker":
        from app.compute.factory import docker_backend
        from app.compute.runtime import DockerRuntime

        runtime = DockerRuntime(docker_backend(settings))
        env = await runtime.environment([])
        if env.image is None:
            raise SystemExit(f"no image: {env.refusal}")
        backend: Any = runtime.backend
        image, hardware = env.image, Hardware(cpu=2, memory_mb=4096)
    else:
        from app.compute.modal_backend import ModalBackend, ModalSpendLog

        backend = ModalBackend(
            settings, ModalSpendLog(settings.compute_spend_log, stage=settings.compute_stage)
        )
        image, hardware = "modal", Hardware(cpu=4, memory_mb=16384, gpu=args.gpu)
    result = await resume_check(backend, image, hardware)
    result |= {"backend": args.backend, "hardware": hardware.model_dump(mode="json")}
    if args.backend == "modal":
        result["modal_stage_total_usd"] = str(backend.spend.stage_total())
    say(json.dumps(result, indent=1, default=str))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=1, default=str) + "\n")
    raise SystemExit(0 if result["identical"] else 1)


if __name__ == "__main__":
    asyncio.run(main())
