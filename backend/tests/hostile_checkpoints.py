"""Security L-7 (Stage 7): a run's checkpoints are hostile data. Shared by the Docker (sandbox
tier) and Modal (slow tier) tests.

The run writes, where checkpoints go: n=1 a symlink to /etc/passwd, n=2 a FIFO (a reader that
opened it would block for ever), n=3 a sparse file one byte over the size limit, n=4 a hard link
to /etc/passwd (refused by the kernel when protected_hardlinks is on), n=5 a valid checkpoint.
Then it waits while the worker reads them.
"""

from __future__ import annotations

import asyncio
import json
import textwrap
import time
import uuid
from pathlib import Path
from typing import Any

from app.compute.backend import CHECKPOINT_MAX_BYTES, ComputeBackend, RunSpec, SandboxState
from app.compute.telemetry import TelemetryParser
from app.contracts.execution import Hardware

BODY = f"""
import os, time
d = "/work/checkpoints"
os.makedirs(d, exist_ok=True)
def path(n):
    return f"{{d}}/ckpt-{{n:06d}}.pkl"
os.symlink("/etc/passwd", path(1))
os.mkfifo(path(2))
try:
    with open(path(3), "wb") as handle:
        handle.truncate({CHECKPOINT_MAX_BYTES + 1})
    ctx.log("oversize_made", 1, 0)
except OSError:
    ctx.log("oversize_made", 0, 0)
try:
    os.link("/etc/passwd", path(4))
    ctx.log("hardlink_made", 1, 0)
except OSError:
    ctx.log("hardlink_made", 0, 0)
with open(path(5), "wb") as handle:
    handle.write(b"ok-checkpoint")
ctx.log("ready", 1, 0)
time.sleep(900)
"""


def spec_for(tmp: Path, image: str, hardware: Hardware) -> RunSpec:
    bundle = tmp / f"hostile-{uuid.uuid4().hex[:6]}"
    bundle.mkdir()
    source = "from pydantic import BaseModel\n\n\nclass Experiment:\n"
    source += "    class Config(BaseModel):\n        pass\n\n"
    source += "    def run(self, cfg, ctx):\n" + textwrap.indent(textwrap.dedent(BODY), " " * 8)
    (bundle / "experiment.py").write_text(source)
    config = {"params": {}, "seed": 1, "fidelity": "L0", "time_budget_s": 1000.0}
    return RunSpec(
        run_id=f"hostile-{uuid.uuid4().hex[:12]}",
        image=image,
        bundle_dir=bundle,
        run_config=json.dumps(config).encode(),
        hardware=hardware,
        timeout_s=1000,
    )


async def check(backend: ComputeBackend, spec: RunSpec, wait_s: float = 900) -> dict[str, Any]:
    """Wait for the run to write its files, then read each checkpoint as the worker would."""
    submitted = await backend.submit(spec)
    parser = TelemetryParser(max_log_bytes=2**20)
    seen: dict[str, float | None] = {}
    offset = 0
    deadline = time.monotonic() + wait_s
    try:
        while "ready" not in seen:
            result = await backend.poll(submitted.ref, offset)
            offset = result.output_end
            for metric in parser.feed(result.output).metrics:
                seen[metric.name] = metric.value
            if result.state is not SandboxState.RUNNING:
                raise AssertionError(f"the run ended before it was ready: {result.state}")
            if time.monotonic() > deadline:
                raise AssertionError("the run never became ready")
            await asyncio.sleep(1)
        reads: dict[int, Any] = {}
        took: dict[int, float] = {}
        for n in range(1, 6):
            started = time.monotonic()
            reads[n] = await backend.read_checkpoint(submitted.ref, n)
            took[n] = time.monotonic() - started
        return {"made": seen, "reads": reads, "seconds": took}
    finally:
        await backend.cancel(submitted.ref)
        await backend.cleanup(submitted.ref)


def assert_safe(result: dict[str, Any], passwd: bytes | None = None) -> None:
    reads, took = result["reads"], result["seconds"]
    assert reads[1] is None, "a symlink was followed"
    assert reads[2] is None and took[2] < 60, "a FIFO was read (or blocked the worker)"
    assert result["made"].get("oversize_made") == 1, "the over-size file was not created"
    assert reads[3] is None, "an over-size checkpoint was copied out"
    # A hard link can only point at a file the run could read itself, and the read runs as the
    # run's user; so it is either refused or harmless. It must never be something else.
    assert reads[4] is None or (passwd is not None and reads[4] == passwd)
    assert reads[5] == b"ok-checkpoint", "a valid checkpoint was not read"
