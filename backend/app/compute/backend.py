"""The ComputeBackend interface (blueprint §7.1, §9.5).

Runs are submitted and then polled on later reconciler ticks; nothing here waits for a run to
finish (§9.1). Every backend enforces the execute-phase rules: no network, no secrets, CPU, memory
and time limits, read-only code and data, and a writable /work only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from app.contracts.execution import ComputeBackendName, Hardware

# Must match harness/pyproject.toml (a test checks it); part of every run's cache key.
HARNESS_VERSION = "0.2.0"
BUNDLE_SUBDIR = "bundle"
SANDBOX_CODE = f"/rdx/{BUNDLE_SUBDIR}"
SANDBOX_DATA = "/data"
SANDBOX_WORK = "/work"
RUN_CONFIG_NAME = "run.json"
RESTORE_PATH = "/rdx/restore/checkpoint.pkl"
SANDBOX_CHECKPOINTS = f"{SANDBOX_WORK}/checkpoints"
CHECKPOINT_MAX_BYTES = 256 * 2**20  # larger checkpoints are not copied out (the run cannot resume)


def checkpoint_file(n: int) -> str:
    """Where harness >= 0.2.0 writes checkpoint n (must match rdx_harness.context)."""
    return f"{SANDBOX_CHECKPOINTS}/ckpt-{n:06d}.pkl"


class SubmitPending(Exception):  # noqa: N818 (a state, not a failure)
    """The sandbox is still being created; submit again on a later tick (Stage 7, CC4).

    Not an error: the run stays QUEUED, no infrastructure error is counted, and the next submit
    of the same run continues the same creation (submission is idempotent by run key).
    """


def sandbox_key(run_id: str, segment: int) -> str:
    return run_id if segment == 0 else f"{run_id}-s{segment}"


@dataclass(frozen=True)
class DatasetMount:
    name: str
    ref: str  # a backend-specific volume or host path, prepared by trusted code
    fingerprint: str  # sha256 over the dataset's files


@dataclass(frozen=True)
class RunSpec:
    """Everything a backend needs to start one untrusted run. Contains no secrets."""

    run_id: str
    image: str
    bundle_dir: Path  # local copy of the implementation bundle (read-only in the sandbox)
    run_config: bytes  # rdx_harness RunConfig JSON, written to /work/run.json by trusted code
    hardware: Hardware
    timeout_s: int
    datasets: tuple[DatasetMount, ...] = ()
    # None: the rdx-harness entry point. Otherwise a fixed command of ours (the PDF parser); its
    # stderr is kept apart so stdout carries only the result.
    command: tuple[str, ...] | None = None
    # Extra files placed next to the bundle under /rdx/bundle (for example, the PDF to parse).
    # Stage 6: the segment number (0 for the first sandbox of a run) and, when resuming, the
    # bytes of this run's own last checkpoint, placed read-only at RESTORE_PATH. Trusted code
    # never unpickles them; only a sandbox of the same run reads them.
    segment: int = 0
    restore: bytes | None = None

    @property
    def key(self) -> str:
        """The sandbox name key: one sandbox per (run, segment), each idempotent on its own."""
        return sandbox_key(self.run_id, self.segment)


class SandboxState(StrEnum):
    STARTING = "starting"
    RUNNING = "running"
    EXITED = "exited"
    LOST = "lost"  # the backend no longer knows the sandbox (infra failure)


@dataclass(frozen=True)
class ExitInfo:
    code: int | None
    oom_killed: bool = False
    timed_out: bool = False
    wall_s: float | None = None
    # The sandbox exited but its output could not be read to the end in time (not a flood: the
    # output cap was not reached). The run's telemetry is incomplete and the run must fail.
    truncated: bool = False


@dataclass(frozen=True)
class PollResult:
    state: SandboxState
    output: bytes  # stdout+stderr bytes after the given offset
    output_end: int  # the offset to pass next time
    exit: ExitInfo | None = None


@dataclass(frozen=True)
class CollectedFile:
    name: str
    data: bytes
    sha256: str


@dataclass(frozen=True)
class CollectResult:
    files: tuple[CollectedFile, ...]
    skipped: tuple[str, ...] = ()  # each "name: reason"
    truncated: bool = False
    datasets_unchanged: bool | None = None  # None: not checked by this backend


@dataclass(frozen=True)
class SubmitResult:
    ref: str
    hardware: dict[str, Any] = field(default_factory=dict)  # from the trusted side
    limits: dict[str, Any] = field(default_factory=dict)
    image_digest: str | None = None


class ComputeBackend(Protocol):
    name: ComputeBackendName

    async def submit(self, spec: RunSpec) -> SubmitResult: ...

    async def poll(self, ref: str, offset: int) -> PollResult: ...

    async def collect(self, ref: str) -> CollectResult: ...

    async def cancel(self, ref: str) -> None: ...

    async def cancel_run(self, run_id: str) -> ExitInfo | None:
        """Stop and remove whatever sandbox exists for this run key (idempotent). Returns its
        wall time when it ran and must be charged; raises SubmitPending while its creation is
        still in flight (cancel again later)."""
        ...

    async def read_checkpoint(self, ref: str, n: int) -> bytes | None:
        """Checkpoint n of a running (or just exited) sandbox, or None if it is missing, not a
        regular file, or larger than CHECKPOINT_MAX_BYTES. The bytes are hostile data."""
        ...

    async def cleanup(self, ref: str) -> None: ...

    def creating(self, run_id: str) -> bool:
        """A creation for this run key is in flight in this process (Stage 7)."""
        ...
