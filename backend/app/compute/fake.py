"""FakeBackend: scripted outcomes for tests (blueprint §16). It never starts a process.

A script describes what a run prints and how it ends: success, OOM, timeout, preemption,
a crash at step k, or an output flood. Output is revealed over several polls, like a real run.
"""

from __future__ import annotations

import io
import json
import math
import tarfile
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum

from app.compute.backend import (
    CollectResult,
    ExitInfo,
    PollResult,
    RunSpec,
    SandboxState,
    SubmitPending,
    SubmitResult,
)
from app.compute.collector import CollectLimits, collect_tar
from app.contracts.execution import ComputeBackendName


class Outcome(StrEnum):
    SUCCESS = "success"
    OOM = "oom"
    TIMEOUT = "timeout"
    PREEMPTED = "preempted"
    CRASH = "crash"
    FLOOD = "flood"
    STOPPED = "stopped"  # the harness stopped at its time budget (exit 0, end status "stopped")


def line(kind: str, **fields: object) -> bytes:
    record = {"v": 1, "kind": kind, "t": 0.0, **fields}
    return b"@@rdx " + json.dumps(record, sort_keys=True).encode() + b"\n"


@dataclass
class Script:
    outcome: Outcome = Outcome.SUCCESS
    steps: int = 10
    crash_at: int = 5
    polls: int = 2  # polls before the run has exited
    seed: int = 0
    artifacts: dict[str, bytes] = field(default_factory=dict)
    tar_override: bytes | None = None  # a hand-built (hostile) tar for collector tests
    wall_s: float = 1.5
    forged_end: bool = False  # the experiment prints its own "end" record first (hostile)
    # Stage 6: checkpoint n after step n-1 (n = 1..), and progress lines. With `stop_at`, a
    # PREEMPTED, TIMEOUT or STOPPED run ends after logging step `stop_at` (whose checkpoint is
    # never written, so that metric must be dropped on resume and logged again).
    checkpoints: bool = False
    stop_at: int | None = None
    resume_stop_at: int | None = None  # a resumed segment that stops again at this step
    ignores_restore: bool = False  # hostile or buggy code: starts again from step 0
    lost_at_start: bool = False  # preempted during start-up: no output after the start line

    def output(self, resume_from: int = 0) -> bytes:
        start = {"harness": "0.2.0", "seed": self.seed, "seeded": ["python"], "fidelity": "L0"}
        parts = [line("start", **start, device="cpu")]
        if self.lost_at_start:
            return b"".join(parts)
        if resume_from and self.ignores_restore:
            resume_from = 0
        elif resume_from:
            parts.append(line("restored", n=resume_from))
        if self.forged_end:
            parts.append(line("end", status="ok", metrics=0, wall_s=0.0))
        last = self.crash_at if self.outcome is Outcome.CRASH else self.steps
        cut = self.resume_stop_at if resume_from else self.stop_at
        for step in range(resume_from, last):
            loss = 2.0 * math.exp(-0.3 * step) + 0.01 * (self.seed % 7)
            parts.append(line("metric", name="loss", value=loss, step=step, split="train"))
            if cut is not None and step >= cut:
                break
            if self.checkpoints:
                parts.append(line("checkpoint", bytes=16, n=step + 1))
                parts.append(line("progress", done=step + 1, total=self.steps))
        if cut is not None:
            if self.outcome is Outcome.STOPPED:
                parts.append(line("end", status="stopped", metrics=cut + 1, wall_s=self.wall_s))
            return b"".join(parts)
        if self.outcome in (Outcome.SUCCESS, Outcome.STOPPED):
            parts.append(line("metric", name="accuracy", value=0.9, step=last, split="test"))
            parts.append(line("end", status="ok", metrics=last + 1, wall_s=self.wall_s))
        elif self.outcome is Outcome.CRASH:
            parts.append(line("error", stage="run", type="RuntimeError", message="boom"))
        elif self.outcome is Outcome.FLOOD:
            parts.append((b"x" * 1023 + b"\n") * 4096)  # 4 MiB of noise
        return b"".join(parts)

    def exit(self) -> ExitInfo | None:
        match self.outcome:
            case Outcome.SUCCESS | Outcome.FLOOD | Outcome.STOPPED:
                return ExitInfo(code=0, wall_s=self.wall_s)
            case Outcome.CRASH:
                return ExitInfo(code=12, wall_s=self.wall_s)
            case Outcome.OOM:
                return ExitInfo(code=137, oom_killed=True, wall_s=self.wall_s)
            case Outcome.TIMEOUT:
                return ExitInfo(code=137, timed_out=True, wall_s=self.wall_s)
            case Outcome.PREEMPTED:
                return None


def batch_output(config: dict[str, object], steps: int = 10) -> bytes:
    """A simulation batch (Stage 5): each item's loss decays at a rate set by its parameters.

    rate = 0.3 * prod(sqrt(v / 0.001)) over numeric params whose name contains "rate", so a
    test inference has something real to recover. Never used outside tests.
    """
    base = config.get("params") or {}
    parts = [line("start", harness="0.2.0", seed=0, seeded=["python"], fidelity="L3")]
    items = config.get("batch") or []
    if not isinstance(base, dict) or not isinstance(items, list):
        raise TypeError("a batch config needs params and batch")
    for item in items:
        params = {**base, **item["params"]}
        rate = 0.3
        for name, value in params.items():
            if "rate" in name and isinstance(value, int | float) and value > 0:
                rate *= math.sqrt(value / 0.001)
        prefix = f"sim/{item['point']}/{item['seed']}/"
        noise = 1.0 + 0.01 * ((item["seed"] * 7919) % 13 - 6)
        for step in range(steps):
            loss = 2.0 * math.exp(-rate * step) * noise
            parts.append(line("metric", name=f"{prefix}loss", value=loss, step=step, split="train"))
        parts.append(line("metric", name=f"{prefix}accuracy", value=0.9, step=steps, split="test"))
    parts.append(line("end", status="ok", metrics=len(items) * (steps + 1), wall_s=1.5))
    return b"".join(parts)


def _restored_step(restore: bytes | None) -> int:
    if not restore or not restore.startswith(b"fake-ckpt:"):
        return 0
    return int(restore.split(b":", 1)[1])


@dataclass
class _Sandbox:
    spec: RunSpec
    script: Script
    output: bytes
    polled: int = 0
    cancelled: bool = False
    cleaned: bool = False
    visible: int = 0


class FakeBackend:
    name = ComputeBackendName.FAKE

    def __init__(self, *, limits: CollectLimits | None = None) -> None:
        self.scripts: deque[Script] = deque()
        self.sandboxes: dict[str, _Sandbox] = {}
        self.submitted: list[RunSpec] = []
        self.by_run: dict[str, SubmitResult] = {}
        self.fail_after_submit = 0  # tests: raise after this many real submits
        # tests: this many submits of one run (the first one to try) find its sandbox still
        # being created, in a row, as a slow Modal create does
        self.pending_submits = 0
        self._pending_key: str | None = None
        self.reaped_wall_s = 120.0  # what a sandbox stopped as it was handed back ran for
        self.scripts_on_resume: deque[Script] = deque()
        self._limits = limits or CollectLimits(64, 64 * 2**20, 64 * 2**20)

    def queue(self, *scripts: Script) -> None:
        self.scripts.extend(scripts)

    async def submit(self, spec: RunSpec) -> SubmitResult:
        if spec.key in self.by_run:  # idempotent by run key, like the real backends
            return self.by_run[spec.key]
        if self.pending_submits and self._pending_key in (None, spec.key):
            self._pending_key = spec.key
            self.pending_submits -= 1
            raise SubmitPending(f"rdx-run-{spec.key}: still being created")
        if self._pending_key == spec.key:
            self._pending_key = None  # this submit collects the creation
        if self.fail_after_submit:
            self.fail_after_submit -= 1
            await self._submit_new(spec)
            raise ConnectionError("the worker died after submitting")
        return await self._submit_new(spec)

    async def _submit_new(self, spec: RunSpec) -> SubmitResult:
        script = self.scripts.popleft() if self.scripts else Script()
        if script.seed == 0:  # follow the run's own seed unless the test fixed one
            script.seed = int(json.loads(spec.run_config).get("seed", 0))
        ref = f"fake-{len(self.submitted) + 1}"
        self.submitted.append(spec)
        config = json.loads(spec.run_config) if spec.run_config else {}
        resume = _restored_step(spec.restore)
        if resume and self.scripts_on_resume:  # what a resumed segment does (default: finish)
            script = self.scripts_on_resume.popleft()

        output = batch_output(config) if config.get("batch") else script.output(resume_from=resume)
        self.sandboxes[ref] = _Sandbox(spec, script, output)
        result = SubmitResult(
            ref=ref,
            hardware={
                "backend": "fake",
                "cpu": spec.hardware.cpu,
                "memory_mb": spec.hardware.memory_mb,
                "gpu": spec.hardware.gpu,
            },
            limits={"timeout_s": spec.timeout_s, "network": "none"},
            image_digest="sha256:" + "0" * 64,
        )
        self.by_run[spec.key] = result
        return result

    async def poll(self, ref: str, offset: int) -> PollResult:
        box = self.sandboxes.get(ref)
        if box is None or box.cleaned:
            return PollResult(SandboxState.LOST, b"", offset)
        box.polled += 1
        if box.cancelled:
            return PollResult(SandboxState.EXITED, b"", offset, ExitInfo(code=137))
        done = box.polled >= box.script.polls
        visible = len(box.output) if done else len(box.output) * box.polled // box.script.polls
        box.visible = max(box.visible, visible)
        chunk = box.output[offset:visible]
        if not done:
            return PollResult(SandboxState.RUNNING, chunk, visible)
        exit_info = box.script.exit()
        if exit_info is None:
            return PollResult(SandboxState.LOST, chunk, visible)
        return PollResult(SandboxState.EXITED, chunk, visible, exit_info)

    async def collect(self, ref: str) -> CollectResult:
        box = self.sandboxes[ref]
        if box.script.tar_override is not None:
            return collect_tar(io.BytesIO(box.script.tar_override), self._limits)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for name, data in box.script.artifacts.items():
                info = tarfile.TarInfo(f"artifacts/{name}")
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        buffer.seek(0)
        result = collect_tar(buffer, self._limits)
        return CollectResult(result.files, result.skipped, result.truncated, True)

    async def read_checkpoint(self, ref: str, n: int) -> bytes | None:
        box = self.sandboxes.get(ref)
        if box is None or box.cleaned:
            return None
        marker = b'"kind": "checkpoint", "n": %d,' % n
        return f"fake-ckpt:{n}".encode() if marker in box.output[: box.visible] else None

    def creating(self, run_id: str) -> bool:
        # In flight until a submit collects it, as on Modal.
        return self._pending_key == run_id

    async def cancel_run(self, run_id: str) -> ExitInfo | None:
        if self._pending_key == run_id:
            if self.pending_submits:
                self.pending_submits -= 1  # the creation is still in flight, as on Modal
                raise SubmitPending(f"rdx-run-{run_id}: cancel waits for the sandbox")
            self._pending_key = None
            return ExitInfo(code=None, wall_s=self.reaped_wall_s)  # handed back, then stopped
        submitted = self.by_run.get(run_id)
        if submitted is not None:
            await self.cancel(submitted.ref)
            await self.cleanup(submitted.ref)
        return None

    async def cancel(self, ref: str) -> None:
        if ref in self.sandboxes:
            self.sandboxes[ref].cancelled = True

    async def cleanup(self, ref: str) -> None:
        if ref in self.sandboxes:
            self.sandboxes[ref].cleaned = True
