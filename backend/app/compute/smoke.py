"""Run one sandboxed run to its end and judge it (L0 smoke, blueprint §9.3).

Used by the Coder's `run_smoke` tool and by GENERATING's own final check. Short L0 runs only:
experiment runs in EXECUTING are submitted and polled across reconciler ticks instead.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
from dataclasses import dataclass, field
from typing import Final

from app.compute.backend import ComputeBackend, ExitInfo, RunSpec, SandboxState, SubmitPending
from app.compute.telemetry import ParsedOutput, TelemetryParser
from app.contracts.execution import MetricRecord

POLL_S: Final = 0.5
CREATE_POLL_S: Final = 5.0  # a sandbox still being created is asked for again this often
LOSS_NAMES: Final = ("loss", "train_loss", "training_loss")


@dataclass
class RunOutcome:
    key: str
    exit: ExitInfo | None
    state: SandboxState
    metrics: list[MetricRecord] = field(default_factory=list)
    log: bytes = b""
    error: str | None = None
    rejected: int = 0
    log_truncated: bool = False

    def series(self, name: str) -> list[float | None]:
        return [m.value for m in self.metrics if m.name == name]


async def run_to_end(
    backend: ComputeBackend, spec: RunSpec, *, max_log_bytes: int, wait_s: float, key: str = ""
) -> RunOutcome:
    # Dec 2026: Modal may take minutes to hand a sandbox back. Submission is idempotent by run
    # key, so ask again until it is handed back (the backend gives up at its create deadline),
    # within this smoke's own wait. Before, a slow create crashed GENERATING after L0 passed.
    began = time.monotonic()
    while True:
        try:
            submitted = await backend.submit(spec)
            break
        except SubmitPending:
            if time.monotonic() - began > wait_s:
                # Not left behind unbilled (review, Dec 2026): a creation still in flight is
                # handed to the backend's reaper, which ends and bills it once Modal returns it.
                with contextlib.suppress(SubmitPending):
                    await backend.cancel_run(spec.run_id)
                raise
            await asyncio.sleep(CREATE_POLL_S)
    parser = TelemetryParser(max_log_bytes=max_log_bytes)
    merged = ParsedOutput()
    offset = 0
    # The wait starts again once the sandbox exists: its own time limit counts from creation, so
    # a late hand-back must not cut a smoke short that would finish within that limit.
    deadline = time.monotonic() + wait_s
    try:
        while True:
            result = await backend.poll(submitted.ref, offset)
            offset = result.output_end
            done = result.state is not SandboxState.RUNNING
            parsed = parser.feed(result.output, final=done)
            merged.metrics += parsed.metrics
            merged.error = parsed.error or merged.error
            merged.end = parsed.end or merged.end
            merged.log += parsed.log
            merged.rejected += parsed.rejected
            if done:
                break
            if time.monotonic() > deadline:
                await backend.cancel(submitted.ref)
                result = await backend.poll(submitted.ref, offset)
                break
            await asyncio.sleep(POLL_S)
    finally:
        await backend.cleanup(submitted.ref)
    error = None
    if merged.error is not None:
        error = f"{merged.error.type}: {merged.error.message}"
        if merged.error.traceback:
            error += "\n" + merged.error.traceback[-2500:]
    return RunOutcome(
        key=key,
        exit=result.exit,
        state=result.state,
        metrics=merged.metrics,
        log=merged.log,
        error=error,
        rejected=merged.rejected,
        log_truncated=parser.log_truncated,
    )


def judge_l0(outcome: RunOutcome) -> list[str]:
    """Why an L0 run fails (empty: it passes). Exit 0, telemetry, finite, a falling loss."""
    problems = []
    exit_info = outcome.exit
    if outcome.state is SandboxState.LOST or exit_info is None:
        problems.append("the sandbox was lost before the run finished")
    elif exit_info.timed_out:
        problems.append("the run hit its time limit; L0 must finish quickly")
    elif exit_info.oom_killed:
        problems.append("the run ran out of memory")
    elif exit_info.code != 0:
        problems.append(f"the run exited with code {exit_info.code}")
    if outcome.error:
        problems.append(f"error: {outcome.error}")
    if not outcome.metrics:
        problems.append("no metric was logged with ctx.log")
    nonfinite = sorted({m.name for m in outcome.metrics if m.value is None})
    if nonfinite:
        problems.append(f"non-finite values in {nonfinite}")
    for name in LOSS_NAMES:
        values = [v for v in outcome.series(name) if v is not None and math.isfinite(v)]
        if len(values) >= 2 and not values[-1] < values[0]:
            problems.append(f"{name} did not decrease ({values[0]:.4g} -> {values[-1]:.4g})")
    return problems


def summary(outcome: RunOutcome, problems: list[str]) -> str:
    names = sorted({(m.name, m.split) for m in outcome.metrics})
    lines = [
        f"[{outcome.key}] {'PASS' if not problems else 'FAIL'}",
        f"  exit: {outcome.exit.code if outcome.exit else 'none'}; metrics: "
        + ", ".join(f"{n}/{s} x{len(outcome.series(n))}" for n, s in names[:12]),
    ]
    lines += [f"  - {p[:1500]}" for p in problems]
    return "\n".join(lines)
