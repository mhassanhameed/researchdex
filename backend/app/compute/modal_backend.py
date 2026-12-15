"""ModalBackend: CPU and GPU sandboxes for real runs (blueprint §10, §11; Stage 3 Slice 12).

Execute phase, every run:
- `block_network=True`, no secrets, no network allowlists or exposed ports;
- CPU, memory, timeout (and a GPU only when the plan asks for one) from the plan entry;
- the program is the harness itself, under `env -i` with a fixed minimal environment, so its exit
  code comes from Modal's control plane, never from anything the run prints;
- the bundle and run config reach the sandbox only as copied image layers; no build step runs them
  (decision 11, asserted on `image_steps`).

Prepare phase (trusted): images from the committed hashed locks, wheels only; datasets uploaded by
our adapters to a Modal Volume mounted read-only and re-checked after the run.

Output survives a worker restart: a new handle reads stdout from the beginning, and the poll skips
what was already parsed. A Modal sandbox's filesystem ends with its program, so artifacts are not
collected on Modal in Stage 3 (none of the recorded bundles saves any); this is recorded on the run.

Modal is used only when COMPUTE_BACKEND=modal is set explicitly (decision 13), and every sandbox
creation first checks this stage's Modal spend against its cap. Credentials are read by the Modal
SDK itself from its own config; this module never reads them.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import shlex
import shutil
import tarfile
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from decimal import ROUND_UP, Decimal
from pathlib import Path
from typing import Any, Final

import modal
from modal.types import FileEntryType

from app.compute.backend import (
    BUNDLE_SUBDIR,
    CHECKPOINT_MAX_BYTES,
    RESTORE_PATH,
    RUN_CONFIG_NAME,
    CollectResult,
    DatasetMount,
    ExitInfo,
    PollResult,
    RunSpec,
    SandboxState,
    SubmitPending,
    SubmitResult,
    checkpoint_file,
)
from app.compute.data_service import DatasetRecord, canonical
from app.compute.datasets import fetch, fingerprint
from app.compute.environments import BASE_LOCK, lock_hash
from app.compute.factory import ComputeSpendCapError, ComputeUnavailableError
from app.compute.local_docker import SANDBOX_ENV
from app.compute.parser_runner import ParserLimits, PdfParseError
from app.compute.planner import CPU_CORE_HOUR_USD, GPU_HOUR_USD, RATES_DATE
from app.contracts.execution import ComputeBackendName, Hardware
from app.contracts.parsed import ParsedPaper
from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)

REPO: Final = Path(__file__).resolve().parents[3]
IMAGES: Final = REPO / "infra" / "images"
PYTHON_BASE: Final = (
    "python:3.12-slim-bookworm"
    "@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df"
)
APP_NAME: Final = "researchdex"
HARNESS_WHEEL_DIR: Final = IMAGES / "base-cpu" / "dist"
# Next to this package, so it resolves in a checkout and in the API image alike (Stage 7: the
# repository-root path did not exist in the image).
PARSER_SCRIPT: Final = Path(__file__).resolve().parents[1] / "ingest" / "parse.py"
READ_CHUNK_S: Final = 2.0
# The last read once the sandbox has exited: the stream should close at once; never wait forever.
FINAL_READ_S: Final = 30.0
# After exit, the rest of the output is read over further polls for up to this long. A finished
# sandbox is reported as exited only when its stream ended (or the cap was reached); past this
# window it ends as truncated (Stage 5: a 4 MB simulation batch outlasted one final read).
DRAIN_S: Final = 600.0
# A run counts as timed out only if the worker itself saw it running this close to its limit.
TIMEOUT_EVIDENCE_S: Final = 30.0
# Stage 7 (CC4): how long one submit waits for Modal to hand a new sandbox back; a slower create
# continues and is picked up by a later tick, so the tick never blocks for an hour.
CREATE_WAIT_S: Final = 60.0
# A creation not handed back after this long is given up on (security review M1).
CREATE_DEADLINE_S: Final = 2 * 3600.0
STALE_BUILD_DIR_S: Final = 24 * 3600.0


def _sweep_stale_build_dirs() -> None:
    """Build-input copies left by a worker that was killed mid-creation (security review L2)."""
    cutoff = time.time() - STALE_BUILD_DIR_S
    for folder in Path(tempfile.gettempdir()).glob("rdx-modal-*"):
        with contextlib.suppress(OSError):
            if folder.is_dir() and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)


COLLECT_NOTE: Final = (
    "artifacts: not collected on Modal in Stage 3 (the sandbox filesystem ends with its program)"
)


class ModalSpendError(ComputeSpendCapError):
    code = "modal_spend_cap"


# ---------------------------------------------------------------- spend log (committed)
class ModalSpendLog:
    """Append-only record of every Modal sandbox, with cost estimated from dated rates.

    A `start` line is written before the sandbox is created and an `end` line with its cost after
    it is cleaned up, so wall time survives a worker restart. The cap check counts a sandbox that
    has started but not ended at its worst case (its whole timeout).
    """

    SNAPSHOT_GLOB: Final = "modal_spend_snapshot_*.jsonl"

    def __init__(self, path: Path, *, stage: str) -> None:
        self._path = path
        self.stage = stage

    @classmethod
    def for_settings(cls, settings: Settings) -> ModalSpendLog:
        """The live log. If it does not exist yet, it starts as a copy of the newest committed
        snapshot (a fresh clone, a wiped `var/`), so the stage cap keeps counting what was spent."""
        path = settings.compute_spend_log
        if not path.exists():
            snapshots = sorted(settings.compute_spend_snapshots.glob(cls.SNAPSHOT_GLOB))
            if snapshots:
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(snapshots[-1], path)
                log.warning("modal_spend_log_seeded", source=snapshots[-1].name)
        return cls(path, stage=settings.compute_stage)

    def entries(self) -> list[dict[str, Any]]:
        if not self._path.is_file():
            return []
        return [json.loads(line) for line in self._path.read_text().splitlines() if line]

    def _write(self, entry: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    def stage_total(self, *, include_open: bool = True) -> Decimal:
        mine = [e for e in self.entries() if e.get("stage") == self.stage]
        ended = {_name(e) for e in mine if e["kind"] == "end"}
        total = sum((Decimal(e["usd"]) for e in mine if e["kind"] == "end"), Decimal(0))
        if include_open:
            total += sum(
                (
                    Decimal(e["worst_usd"])
                    for e in mine
                    if e["kind"] == "start" and _name(e) not in ended
                ),
                Decimal(0),
            )
        return total

    def start(self, *, name: str, purpose: str, hardware: Hardware, timeout_s: int) -> None:
        """Written before the sandbox is created, so a crash can never hide one."""
        if self._find("start", name=name) is not None:
            return
        self._write(
            {
                "kind": "start",
                "at": time.time(),
                "stage": self.stage,
                "name": name,
                "purpose": purpose,
                "hardware": hardware.model_dump(mode="json"),
                "timeout_s": timeout_s,
                "worst_usd": str(modal_cost(timeout_s, hardware.cpu, hardware.gpu)),
            }
        )

    def ensure_started(
        self, *, name: str, purpose: str, hardware: Hardware, timeout_s: int
    ) -> None:
        """Write the start line again if it was lost (Stage 7: one vanished while a pre-commit
        hook stashed the tracked log), so the sandbox still counts towards the cap and gets an
        end line. The restored line is dated now: it is marked, and may under-count the wait."""
        if self._find("start", name=name) is not None:
            return
        log.warning("modal_spend_start_restored", name=name)
        self._write(
            {
                "kind": "start",
                "at": time.time(),
                "stage": self.stage,
                "name": name,
                "purpose": purpose,
                "hardware": hardware.model_dump(mode="json"),
                "timeout_s": timeout_s,
                "worst_usd": str(modal_cost(timeout_s, hardware.cpu, hardware.gpu)),
                "restored": True,
            }
        )

    def attach(self, *, name: str, ref: str, at: float | None = None) -> None:
        """`at`: when Modal handed the sandbox back (default: now)."""
        if self._find("attach", name=name) is None:
            when = time.time() if at is None else at
            self._write(
                {"kind": "attach", "at": when, "stage": self.stage, "name": name, "ref": ref}
            )

    def _find(self, kind: str, **match: str) -> dict[str, Any] | None:
        for entry in self.entries():
            fields = {**entry, "name": _name(entry)}
            if entry["kind"] == kind and all(fields.get(k) == v for k, v in match.items()):
                return entry
        return None

    def name_of(self, ref: str) -> str | None:
        attached = self._find("attach", ref=ref)
        return str(attached["name"]) if attached else None

    def attached(self, ref: str) -> dict[str, Any] | None:
        return self._find("attach", ref=ref)

    def started(self, ref: str) -> dict[str, Any] | None:
        name = self.name_of(ref)
        return self._find("start", name=name) if name else None

    def end(self, ref: str) -> Decimal:
        """Record the cost of a sandbox once, capped at its timeout; later calls change nothing."""
        name = self.name_of(ref)
        if name is None or self._find("end", name=name) is not None:
            return Decimal(0)
        start = self._find("start", name=name)
        if start is None:
            return Decimal(0)
        wall = max(0.0, time.time() - float(start["at"]))
        hardware = Hardware.model_validate(start["hardware"])
        usd = modal_cost(min(wall, float(start["timeout_s"]) + 60), hardware.cpu, hardware.gpu)
        self._write(
            {
                "kind": "end",
                "at": time.time(),
                "stage": self.stage,
                "name": name,
                "ref": ref,
                "purpose": start["purpose"],
                "usd": str(usd),
                "wall_s": round(wall, 2),
                "basis": f"estimated_from_rates ({RATES_DATE})",
            }
        )
        return usd


def _name(entry: dict[str, Any]) -> str:
    """Lines written before sandboxes were named carry only their ref."""
    return str(entry.get("name") or entry.get("ref"))


def modal_cost(wall_s: float, cpu: float, gpu: str | None) -> Decimal:
    hours = Decimal(str(max(wall_s, 0.0))) / 3600
    cost = hours * CPU_CORE_HOUR_USD * Decimal(str(cpu))
    if gpu:
        cost += hours * GPU_HOUR_USD.get(gpu, GPU_HOUR_USD["A100-80GB"])
    return cost.quantize(Decimal("0.000001"), rounding=ROUND_UP)


# ---------------------------------------------------------------- pure definitions (tested)
@dataclass(frozen=True)
class ImageStep:
    kind: str  # "copy" | "run"
    source: str = ""
    target: str = ""
    command: str = ""


def image_steps(
    *,
    lock: Path,
    wheel_dir: Path | None,
    bundle_dir: Path | None,
    extra_files: dict[str, str] | None = None,
) -> list[ImageStep]:
    """The build as data. Only our hashed lock and the harness wheel are installed; bundle files
    and run inputs are copied and never run (decision 11)."""
    steps = [
        ImageStep("copy", str(lock), "/opt/rdx/requirements.lock"),
        ImageStep(
            "run",
            command="pip install --no-cache-dir --no-deps --only-binary :all: "
            "--require-hashes -r /opt/rdx/requirements.lock",
        ),
    ]
    if wheel_dir is not None:
        steps += [
            ImageStep("copy", str(wheel_dir), "/opt/rdx/dist"),
            ImageStep(
                "run",
                command="pip install --no-cache-dir --no-deps --only-binary :all: "
                "/opt/rdx/dist/*.whl",
            ),
        ]
    steps.append(
        ImageStep(
            "run",
            command="pip freeze > /opt/rdx/packages.txt && mkdir -p /work "
            "&& chown 65534:65534 /work",
        )
    )
    if bundle_dir is not None:
        steps.append(ImageStep("copy", str(bundle_dir), f"/rdx/{BUNDLE_SUBDIR}"))
    for source, target in sorted((extra_files or {}).items()):
        steps.append(ImageStep("copy", source, target))
    return steps


def build_image(steps: list[ImageStep]) -> modal.Image:
    image = modal.Image.from_registry(PYTHON_BASE)
    for step in steps:
        if step.kind == "run":
            image = image.run_commands(step.command)
        elif Path(step.source).is_dir():
            image = image.add_local_dir(step.source, step.target, copy=True)
        else:
            image = image.add_local_file(step.source, step.target, copy=True)
    return image


def program(command: tuple[str, ...] | None, *, restore: bool = False) -> list[str]:
    """The sandbox's only program, with nothing inherited from the image's environment."""
    if command is None:
        command = (
            "python",
            "-I",
            "-m",
            "rdx_harness.run",
            "--bundle",
            f"/rdx/{BUNDLE_SUBDIR}",
            "--config",
            f"/rdx/config/{RUN_CONFIG_NAME}",
            "--work",
            "/work",
            "--data",
            "/data",
            *(("--restore", RESTORE_PATH) if restore else ()),
        )
    # Drop root before anything of the run starts: uid/gid 65534, no supplementary groups.
    return [
        "/usr/bin/setpriv",
        "--reuid=65534",
        "--regid=65534",
        "--clear-groups",
        # No privilege can be regained (setuid binaries exist in the image) and no capability
        # is kept, bounding or inheritable.
        "--no-new-privs",
        "--bounding-set=-all",
        "--inh-caps=-all",
        "/usr/bin/env",
        "-i",
        *SANDBOX_ENV,
        *command,
    ]


def create_kwargs(
    spec: RunSpec, *, app: Any, image: Any, volumes: dict[str, Any]
) -> dict[str, Any]:
    """Every execute-phase flag, as sent to `modal.Sandbox.create` (asserted by tests)."""
    kwargs: dict[str, Any] = {
        "app": app,
        "image": image,
        "block_network": True,
        "secrets": [],
        "env": {},
        "cpu": spec.hardware.cpu,
        "memory": spec.hardware.memory_mb,
        "timeout": spec.timeout_s,
        "volumes": volumes,
        "workdir": "/work",
    }
    if spec.hardware.gpu:
        kwargs["gpu"] = spec.hardware.gpu
    return kwargs


# ---------------------------------------------------------------- the backend
@dataclass
class _Stream:
    iterator: Any
    loop: Any = None
    pending: Any = None  # the read in progress; never cancelled (that would end the stream)
    buffer: bytes = b""
    read: int = 0
    closed: bool = False
    exited_at: float | None = None  # when the exit was first seen with output still unread
    broken: bool = False  # the stream failed before its end: whatever followed is lost


@dataclass
class _Creating:
    task: asyncio.Future[tuple[Any, float]]  # (sandbox, when Modal handed it back)
    steps: list[ImageStep]
    directory: Path
    began: float = field(default_factory=time.monotonic)
    hardware: Hardware | None = None  # to restore a lost spend-log start line when reaped
    timeout_s: int = 0


@dataclass
class ModalBackend:
    settings: Settings
    spend: ModalSpendLog
    name: ComputeBackendName = ComputeBackendName.MODAL
    _app: Any = None
    _streams: dict[str, _Stream] = field(default_factory=dict)
    # Trusted: when this worker last saw each sandbox still running (its own clock).
    _seen_running: dict[str, float] = field(default_factory=dict)
    # Creations still waiting for Modal, by sandbox name (this process only).
    _creating: dict[str, _Creating] = field(default_factory=dict)
    # Creations given up on (CREATE_DEADLINE_S): never issued again by this process; a reaper
    # terminates and bills the sandbox if Modal ever hands it back.
    _abandoned: set[str] = field(default_factory=set)
    _reapers: set[asyncio.Task[None]] = field(default_factory=set)
    # What each reaper found: the wall time to charge, or None (the create failed).
    _reaped: dict[str, ExitInfo | None] = field(default_factory=dict)
    create_wait_s: float = CREATE_WAIT_S
    create_deadline_s: float = CREATE_DEADLINE_S

    def __post_init__(self) -> None:
        _sweep_stale_build_dirs()

    async def app(self) -> Any:
        if self._app is None:
            self._app = await modal.App.lookup.aio(
                APP_NAME,
                create_if_missing=True,
                environment_name=self.settings.modal_environment or None,
            )
        return self._app

    def check_cap(self, estimate: Decimal) -> None:
        spent = self.spend.stage_total()
        cap = self.settings.compute_stage_cap_usd
        if spent + estimate > cap:
            raise ModalSpendError(
                f"refused: ${spent:.4f} of Modal spent in {self.spend.stage}, this sandbox could "
                f"cost ${estimate:.4f}, the cap is ${cap:.2f}"
            )

    async def submit(self, spec: RunSpec) -> SubmitResult:
        """Create the run's sandbox, waiting at most `create_wait_s` for Modal to hand it back.

        Stage 7 (CC4): a create can take an hour to return (GPU capacity). The tick used to wait
        for it, so the run was polled only after its sandbox had ended, and Modal keeps no output
        after exit. A slower create raises SubmitPending; the next submit of the same run waits
        on the same creation again (never a second one), while other runs keep being polled.
        """
        name = f"rdx-run-{spec.key}"
        if name in self._abandoned:
            raise ComputeUnavailableError(
                f"{name}: Modal did not hand the sandbox back within "
                f"{self.create_deadline_s / 3600:.1f} h; it is terminated if it ever appears"
            )
        pending = self._creating.get(name)
        if pending is not None and pending.task.get_loop() is not asyncio.get_running_loop():
            # Another event loop's creation cannot be awaited (tests; production runs one loop).
            self._creating.pop(name, None)
            shutil.rmtree(pending.directory, ignore_errors=True)
            pending = None
        if pending is None:
            pending = self._begin_create(name, spec)
            self._creating[name] = pending
        done, _ = await asyncio.wait({pending.task}, timeout=self.create_wait_s)
        if not done:
            if time.monotonic() - pending.began > self.create_deadline_s:
                self._abandon(name, pending)
                raise ComputeUnavailableError(f"{name}: Modal has not handed the sandbox back")
            raise SubmitPending(f"{name}: Modal has not handed the sandbox back yet")
        self._creating.pop(name, None)
        sandbox, handed_back = pending.task.result()  # a failed create raises here, as before
        steps = pending.steps
        ref = str(sandbox.object_id)
        self.spend.ensure_started(
            name=name, purpose="run", hardware=spec.hardware, timeout_s=spec.timeout_s
        )
        self.spend.attach(name=name, ref=ref, at=handed_back)
        hardware = {
            "backend": "modal",
            "cpu_limit": spec.hardware.cpu,
            "memory_mb": spec.hardware.memory_mb,
            "gpu": spec.hardware.gpu,
            "runtime": "gVisor (Modal sandbox)",
            "sandbox": ref,
        }
        limits = {
            "network": "none (block_network=True)",
            "timeout_s": spec.timeout_s,
            "cpus": spec.hardware.cpu,
            "memory_mb": spec.hardware.memory_mb,
            "secrets": "none",
            "gpu": spec.hardware.gpu,
        }
        digest = (
            "sha256:"
            + hashlib.sha256(
                json.dumps([s.__dict__ for s in steps], sort_keys=True).encode()
            ).hexdigest()
        )
        return SubmitResult(ref=ref, hardware=hardware, limits=limits, image_digest=digest)

    def _begin_create(self, name: str, spec: RunSpec) -> _Creating:
        """Start the creation as a task that owns its build inputs.

        The caller's bundle folder is deleted as soon as submit returns, while Modal reads the
        build inputs only during the create, so they are copied to a folder of the creation's
        own, removed when it ends.
        """
        worst = modal_cost(spec.timeout_s, spec.hardware.cpu, spec.hardware.gpu)
        self.check_cap(worst)
        lock = IMAGES / ("base-gpu" if spec.hardware.gpu else "base-cpu") / "requirements.lock"
        directory = Path(tempfile.mkdtemp(prefix="rdx-modal-"))
        try:
            bundle = directory / "bundle"
            shutil.copytree(spec.bundle_dir, bundle)
            config = directory / RUN_CONFIG_NAME
            config.write_bytes(spec.run_config)
            extra = {str(config): f"/rdx/config/{RUN_CONFIG_NAME}"}
            if spec.restore is not None:  # this run's own checkpoint, read-only in the image
                restore = directory / "checkpoint.pkl"
                restore.write_bytes(spec.restore)
                extra[str(restore)] = RESTORE_PATH
            steps = image_steps(
                lock=lock, wheel_dir=HARNESS_WHEEL_DIR, bundle_dir=bundle, extra_files=extra
            )
            image = build_image(steps)
            volumes = {
                f"/data/{m.name}": modal.Volume.from_name(m.ref).read_only() for m in spec.datasets
            }
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        self.spend.start(name=name, purpose="run", hardware=spec.hardware, timeout_s=spec.timeout_s)

        async def timed() -> tuple[Any, float]:
            sandbox = await self._create_once(name, spec, image, volumes)
            return sandbox, time.time()  # when Modal handed it back (security review L1)

        task = asyncio.ensure_future(timed())
        task.add_done_callback(lambda _: shutil.rmtree(directory, ignore_errors=True))
        return _Creating(
            task=task,
            steps=steps,
            directory=directory,
            hardware=spec.hardware,
            timeout_s=spec.timeout_s,
        )

    def _abandon(self, name: str, pending: _Creating) -> None:
        """Give up waiting, but never lose the sandbox: terminate and bill it when it appears."""
        self._creating.pop(name, None)
        self._abandoned.add(name)
        log.warning("modal_create_abandoned", name=name)
        pending.task.add_done_callback(lambda task: self._reap_later(name, task, pending))

    def _reap_later(
        self, name: str, task: asyncio.Future[tuple[Any, float]], pending: _Creating
    ) -> None:
        if task.cancelled() or task.exception() is not None:
            self._reaped[name] = None  # nothing was created: nothing to stop or charge
            return
        reaper = asyncio.ensure_future(self._reap(name, *task.result(), pending))
        self._reapers.add(reaper)
        reaper.add_done_callback(self._reapers.discard)

    async def _reap(self, name: str, sandbox: Any, handed_back: float, pending: _Creating) -> None:
        ref = str(sandbox.object_id)
        stopped: ExitInfo | None = None
        try:
            if pending.hardware is not None:  # security re-audit S-1: a lost start line too
                self.spend.ensure_started(
                    name=name, purpose="run", hardware=pending.hardware, timeout_s=pending.timeout_s
                )
            self.spend.attach(name=name, ref=ref, at=handed_back)
            stopped = await self._stop_and_bill(ref)
        finally:  # security review L-A: an outcome is always recorded, so cancel can finish
            self._reaped[name] = stopped

    async def _stop_and_bill(self, ref: str) -> ExitInfo | None:
        """Terminate the sandbox, record its cost, and return the wall time to charge (the
        upper bound from the request, as every Modal bill)."""
        start = self.spend.started(ref)
        await self.cleanup(ref)
        if start is None:
            return None
        wall = min(time.time() - float(start["at"]), float(start["timeout_s"]) + 60)
        return ExitInfo(code=None, wall_s=wall)

    async def _create_once(
        self, name: str, spec: RunSpec, image: Any, volumes: dict[str, Any]
    ) -> Any:
        """Idempotent by run id: a sandbox of this name that exists already is reused.

        Terminated ones count too: a retry after the first sandbox ended must not start the
        experiment a second time (its spend line would be capped at the first start).
        """
        app = await self.app()
        with contextlib.suppress(modal.exception.NotFoundError):
            return await modal.Sandbox.from_name.aio(
                APP_NAME,
                name,
                environment_name=self.settings.modal_environment or None,
                include_terminated=True,
            )
        try:
            return await modal.Sandbox.create.aio(
                *program(spec.command, restore=spec.restore is not None),
                name=name,
                **create_kwargs(spec, app=app, image=image, volumes=volumes),
            )
        except modal.exception.AlreadyExistsError:
            return await modal.Sandbox.from_name.aio(
                APP_NAME,
                name,
                environment_name=self.settings.modal_environment or None,
                include_terminated=True,
            )

    async def _read(self, ref: str, sandbox: Any, offset: int, *, finished: bool) -> bytes:
        """New output after `offset`, read at most up to the output cap.

        One stream per sandbox is kept for this process. After a worker restart a new stream
        starts at byte 0 and the bytes already parsed are skipped, still never past the cap.
        """
        cap = self.settings.sandbox_max_output_mb * 2**20
        loop = asyncio.get_running_loop()
        state = self._streams.get(ref)
        if state is None or state.loop is not loop:
            # A new event loop cannot await the old one's pending read: start again at byte 0.
            state = _Stream(sandbox.stdout.__aiter__(), loop=loop)
            self._streams[ref] = state
        deadline = time.monotonic() + (FINAL_READ_S if finished else READ_CHUNK_S)
        while state.read < cap and not state.closed:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if state.pending is None:
                state.pending = asyncio.ensure_future(state.iterator.__anext__())
            # asyncio.wait never cancels: a read that is not done yet is picked up next poll.
            done, _ = await asyncio.wait({state.pending}, timeout=remaining)
            if not done:
                break
            future, state.pending = state.pending, None
            try:
                part = future.result()
            except StopAsyncIteration:
                state.closed = True
                break
            except Exception as error:  # the stream broke: what was read stays, the rest is lost
                log.warning("modal_stdout_read_failed", ref=ref, error=type(error).__name__)
                state.closed = True
                state.broken = True
                break
            data = part.encode() if isinstance(part, str) else bytes(part)
            state.buffer += data[: cap - state.read]
            state.read += len(data)
        return state.buffer[offset:]  # at most the output cap is ever held

    async def poll(self, ref: str, offset: int) -> PollResult:
        try:
            sandbox = await modal.Sandbox.from_id.aio(ref)
            code = await sandbox.poll.aio()
        except modal.exception.NotFoundError:
            log.warning("modal_sandbox_not_found", ref=ref)
            self._forget(ref)
            return PollResult(SandboxState.LOST, b"", offset)
        # Any other error (Modal unreachable) propagates: the tick retries it later and never
        # mistakes an unreachable service for a lost sandbox.
        finished = code is not None
        chunk = await self._read(ref, sandbox, offset, finished=finished)
        end = offset + len(chunk)
        if not finished:
            self._seen_running[ref] = time.time()
            return PollResult(SandboxState.RUNNING, chunk, end)
        stream = self._streams.get(ref)
        cap = self.settings.sandbox_max_output_mb * 2**20
        truncated = stream is not None and stream.broken and stream.read < cap
        if stream is not None and not stream.closed and stream.read < cap:
            now = time.monotonic()
            stream.exited_at = stream.exited_at or now
            if now - stream.exited_at < DRAIN_S:
                return PollResult(SandboxState.RUNNING, chunk, end)  # keep reading next poll
            truncated = True
            log.warning("modal_output_not_drained", ref=ref, read=stream.read)
        seen = self._seen_running.get(ref)
        self._forget(ref)
        # Only trusted clocks decide time and timeouts, never the run's own telemetry: the
        # exit happened after the last poll that saw it running and before this one.
        start = self.spend.started(ref)
        wall = time.time() - float(start["at"]) if start else None
        timed_out = False
        past_limit = False  # the exit was first seen after the limit: a timeout is possible
        if start is not None and wall is not None:
            limit = float(start["timeout_s"])
            # Stage 7 (CC4): evidence of how long it ran counts from when Modal handed the
            # sandbox back, never from the request: a create that waited an hour is no timeout.
            attached = self.spend.attached(ref)
            since = float(attached["at"]) if attached else float(start["at"])
            ran_at_least = seen - since if seen is not None else None
            past_limit = wall >= limit - 1
            timed_out = past_limit and (
                ran_at_least is None or ran_at_least >= limit - TIMEOUT_EVIDENCE_S
            )
            # Billed as the upper bound (never less than it ran), but never past the limit.
            wall = min(wall, limit + 60)
        # Exit 137 seen after the limit without timeout evidence: OOM or the timeout kill,
        # undetermined. It is never labelled OOM by guess (it ends as a crash with code 137).
        oom = code == 137 and not past_limit
        return PollResult(
            SandboxState.EXITED,
            chunk,
            end,
            ExitInfo(code, oom_killed=oom, timed_out=timed_out, wall_s=wall, truncated=truncated),
        )

    def _forget(self, ref: str) -> None:
        """Drop this sandbox's stream state: its buffer and any read still waiting."""
        self._seen_running.pop(ref, None)
        dropped = self._streams.pop(ref, None)
        if dropped is not None and dropped.pending is not None:
            dropped.pending.cancel()  # the stream is finished with; ending it is now harmless

    async def collect(self, ref: str) -> CollectResult:
        return CollectResult(files=(), skipped=(COLLECT_NOTE,), truncated=False)

    async def read_checkpoint(self, ref: str, n: int) -> bytes | None:
        """Copied out by a fixed command of ours run in the sandbox: a regular file only, read
        with `head -c` so at most CHECKPOINT_MAX_BYTES + 1 bytes ever reach this worker (review
        M4: a stat-then-read could be raced into reading a huge file)."""
        path = checkpoint_file(int(n))  # an int we format: no shell text from the run
        script = (
            f"[ -f {path} ] && [ ! -L {path} ] && [ ! -p {path} ] && "
            # Stage 7: refuse an over-size file before streaming it (the Modal hostile-checkpoint
            # test found a 256 MB copy on every such read); `head -c` still caps a swapped file.
            f'[ "$(/usr/bin/stat -c %s {path})" -le {CHECKPOINT_MAX_BYTES} ] && '
            f"/usr/bin/head -c {CHECKPOINT_MAX_BYTES + 1} {path}"
        )
        try:
            sandbox = await modal.Sandbox.from_id.aio(ref)
            # As the run's own user, never root (security audit L-1): a swapped link reads only
            # what the run itself could read.
            process = await sandbox.exec.aio(
                "/usr/bin/setpriv",
                "--reuid=65534",
                "--regid=65534",
                "--clear-groups",
                "/bin/sh",
                "-c",
                script,
                text=False,
                timeout=120,
            )
            data = await process.stdout.read.aio()
            code = await process.wait.aio()
        except Exception as error:  # missing, gone or refused: the run simply cannot resume yet
            log.info("modal_checkpoint_unreadable", ref=ref, n=n, error=type(error).__name__)
            return None
        if code != 0 or not isinstance(data, bytes | bytearray) or not data:
            return None
        if len(data) > CHECKPOINT_MAX_BYTES:
            return None
        return bytes(data)

    def creating(self, run_id: str) -> bool:
        return f"rdx-run-{run_id}" in self._creating

    async def cancel_run(self, run_id: str) -> ExitInfo | None:
        """Stop whatever sandbox exists for this run key; its wall time, to be charged.

        A creation still in flight (security review H1) is not given up on: SubmitPending is
        raised so the caller keeps the run and cancels again later, and a reaper terminates and
        bills the sandbox in any case once Modal hands it back.
        """
        name = f"rdx-run-{run_id}"
        pending = self._creating.get(name)
        if pending is not None:
            if not pending.task.done():
                if name not in self._abandoned:
                    self._abandon(name, pending)
                raise SubmitPending(f"{name}: cancel waits until Modal hands the sandbox back")
            self._creating.pop(name, None)
        if name in self._reaped:
            self._abandoned.discard(name)
            reaped = self._reaped.pop(name)
            if reaped is not None:
                return reaped
            # Security review L-B: a create that failed on our side may still exist at Modal;
            # look it up by name below.
        if name in self._abandoned:
            raise SubmitPending(f"{name}: its reaper ends it once Modal hands it back")
        try:
            sandbox = await modal.Sandbox.from_name.aio(
                APP_NAME,
                name,
                environment_name=self.settings.modal_environment or None,
                include_terminated=True,
            )
        except modal.exception.NotFoundError:
            return None
        ref = str(sandbox.object_id)
        self.spend.attach(name=name, ref=ref)
        return await self._stop_and_bill(ref)

    async def cancel(self, ref: str) -> None:
        sandbox = await modal.Sandbox.from_id.aio(ref)
        await sandbox.terminate.aio()

    async def cleanup(self, ref: str) -> None:
        self._forget(ref)
        try:
            sandbox = await modal.Sandbox.from_id.aio(ref)
            await sandbox.terminate.aio()
        except Exception:  # already gone
            log.info("modal_cleanup_noop", ref=ref)
        usd = self.spend.end(ref)
        log.info("modal_spend", ref=ref, usd=str(usd), stage_total=str(self.spend.stage_total()))


# ---------------------------------------------------------------- runtime (environment + data)
VERIFY_READS = 3  # reads of a dataset volume before its fingerprint stands without agreement


class ModalRuntime:
    name = ComputeBackendName.MODAL
    bills = True

    def __init__(self, settings: Settings) -> None:
        if settings.compute_backend is not ComputeBackendName.MODAL:
            raise ComputeUnavailableError("Modal is used only when COMPUTE_BACKEND=modal is set")
        self.settings = settings
        self._backend = ModalBackend(settings, ModalSpendLog.for_settings(settings))
        self._verified: dict[str, str] = {}

    @property
    def backend(self) -> ModalBackend:
        return self._backend

    async def environment(self, requirements: list[str]) -> Any:
        from app.compute.environments import check_requirements
        from app.compute.runtime import EnvironmentInfo

        policy = check_requirements(requirements)
        base = BASE_LOCK.read_text()
        if policy.needs_approval or policy.extra:
            reason = "; ".join(f"{r.name}: {r.reason}" for r in policy.refused) or (
                "extra packages are not built on Modal in Stage 3"
            )
            return EnvironmentInfo(
                "needs_approval", None, None, lock_hash(base), [], requirements, reason
            )
        packages = [
            {"name": line.split("==")[0], "version": line.split("==")[1].split()[0]}
            for line in base.splitlines()
            if "==" in line and not line.startswith("#")
        ]
        return EnvironmentInfo(
            "built",
            "modal:rdx-base-cpu",
            "sha256:" + lock_hash(base),
            lock_hash(base),
            packages,
            requirements,
        )

    async def datasets(
        self, names: list[str]
    ) -> tuple[tuple[DatasetMount, ...], list[DatasetRecord]]:
        import httpx

        mounts, records = [], []
        for name in sorted(set(names)):
            spec = canonical(name)
            if spec.bundled:
                records.append(DatasetRecord(spec.name, spec.source, None))
                continue
            volume_name = (
                f"rdx-data-{spec.name}-"
                + hashlib.sha256(
                    json.dumps([(f.url, f.checksum) for f in spec.files]).encode()
                ).hexdigest()[:12]
            )
            fp = self._verified.get(volume_name) or await self._stable(volume_name)
            if fp is None:
                async with httpx.AsyncClient(timeout=300) as http:
                    prepared = await fetch(spec, http)
                volume = modal.Volume.from_name(
                    volume_name,
                    create_if_missing=True,
                    environment_name=self.settings.modal_environment or None,
                )
                async with volume.batch_upload.aio(force=True) as upload:
                    with tarfile.open(fileobj=io.BytesIO(prepared.payload)) as archive:
                        for member in archive:
                            handle = archive.extractfile(member)
                            if handle is not None:
                                upload.put_file(io.BytesIO(handle.read()), f"/{member.name}")
                fp = await self._verify(volume_name)
                if fp != prepared.fingerprint:
                    raise ComputeUnavailableError(f"{name}: the Modal volume does not match")
            self._verified[volume_name] = fp
            mounts.append(DatasetMount(name=name, ref=volume_name, fingerprint=fp))
            records.append(DatasetRecord(spec.name, spec.source, fp))
        return tuple(mounts), records

    async def _verify(self, volume_name: str) -> str | None:
        try:
            volume = modal.Volume.from_name(
                volume_name, environment_name=self.settings.modal_environment or None
            )
            entries = await volume.listdir.aio("/", recursive=True)
        except Exception:
            return None
        hashes: dict[str, str] = {}
        for entry in entries:
            # FileEntryType is an int enum: str() gives "1", never "FILE".
            if entry.type == FileEntryType.FILE:
                digest = hashlib.sha256()
                async for part in volume.read_file.aio(entry.path):
                    digest.update(part)  # streamed: a large dataset is never held in memory
                hashes[entry.path.lstrip("/")] = digest.hexdigest()
        return fingerprint(hashes) if hashes else None

    async def _stable(self, volume_name: str) -> str | None:
        """A volume's fingerprint once two reads in a row agree (Dec 2026: a single read of a
        volume could hash differently while nothing changed it: a CIFAR-10 mount was recorded
        as 67f8dcbc..., every other read as 679b8201..., and runs were failed as "a dataset
        volume changed"). After VERIFY_READS reads without agreement, the last read stands."""
        last = await self._verify(volume_name)
        for _ in range(VERIFY_READS - 1):
            again = await self._verify(volume_name)
            if again is not None and again == last:
                return again
            last = again
        if last is not None:
            log.warning("modal_volume_reads_disagree", volume=volume_name)
        return last

    async def unchanged(self, mounts: tuple[DatasetMount, ...]) -> bool | None:
        if not mounts:
            return None
        return all([await self._unchanged(m) for m in mounts])

    async def _unchanged(self, mount: DatasetMount) -> bool:
        if await self._verify(mount.ref) == mount.fingerprint:
            return True
        # One read that differs is not proof: ask until two reads agree.
        return await self._stable(mount.ref) == mount.fingerprint


# ---------------------------------------------------------------- PDF parsing on Modal
async def parse_pdf_in_modal(pdf: bytes, limits: ParserLimits, settings: Settings) -> ParsedPaper:
    """ADR 0010 on Modal: PyMuPDF in a network-less sandbox; the PDF is a copied image layer."""
    from app.compute.sandbox_parser import _failure, parser_command

    if len(pdf) > limits.max_bytes:
        raise PdfParseError("too_large")
    backend = ModalBackend(settings, ModalSpendLog.for_settings(settings))
    hardware = Hardware(cpu=1, memory_mb=max(512, limits.memory_bytes // 2**20 + 256))
    with tempfile.TemporaryDirectory(prefix="rdx-parse-") as directory:
        folder = Path(directory)
        (folder / "paper.pdf").write_bytes(pdf)
        script = folder / "parse.py"
        script.write_bytes(PARSER_SCRIPT.read_bytes())
        spec = RunSpec(
            run_id="parse",
            image="",
            bundle_dir=folder,
            run_config=b"{}",
            hardware=hardware,
            timeout_s=max(30, int(limits.wall_seconds)),
            command=parser_command(limits, f"/rdx/{BUNDLE_SUBDIR}/parse.py"),
        )
        backend.check_cap(modal_cost(spec.timeout_s, hardware.cpu, None))
        steps = image_steps(
            lock=IMAGES / "parser" / "requirements.lock", wheel_dir=None, bundle_dir=folder
        )
        name = f"rdx-parse-{uuid.uuid4().hex[:16]}"
        backend.spend.start(
            name=name, purpose="pdf_parse", hardware=hardware, timeout_s=spec.timeout_s
        )
        try:
            sandbox = await modal.Sandbox.create.aio(
                *program(spec.command),
                name=name,
                **create_kwargs(
                    spec, app=await backend.app(), image=build_image(steps), volumes={}
                ),
            )
        except Exception as error:
            log.warning("modal_parser_not_started", error=type(error).__name__)
            raise PdfParseError("crashed") from error
    ref = str(sandbox.object_id)
    # Security S-2: a start line lost meanwhile is restored, so the sandbox is billed and capped.
    backend.spend.ensure_started(
        name=name, purpose="pdf_parse", hardware=hardware, timeout_s=spec.timeout_s
    )
    backend.spend.attach(name=name, ref=ref)
    try:
        await asyncio.wait_for(sandbox.wait.aio(), limits.wall_seconds + 60)
        code = sandbox.returncode
        stdout = await bounded(sandbox.stdout, limits.max_output_bytes + 1)
        stderr = await bounded(sandbox.stderr, 8000)
    except TimeoutError as error:
        raise PdfParseError("timeout") from error
    finally:
        await backend.cleanup(ref)
    if len(stdout) > limits.max_output_bytes:
        raise PdfParseError("too_complex")
    if code != 0:
        raise _failure(code, stdout, stderr, oom=code == 137)
    try:
        return ParsedPaper.model_validate_json(stdout)
    except Exception as error:
        raise PdfParseError("bad_output") from error


async def bounded(stream: Any, cap: int) -> bytes:
    """Read a sandbox stream into memory, never more than `cap` bytes (hostile output)."""
    parts: list[bytes] = []
    size = 0
    async for part in stream:
        data = part.encode() if isinstance(part, str) else bytes(part)
        parts.append(data[: cap - size])
        size += len(data)
        if size >= cap:
            break
    return b"".join(parts)


def shell(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)
