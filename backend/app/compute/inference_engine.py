"""Run the NPE engine in a sandbox (Stage 5, D1; EVALUATION_PLAN v1.2 item 1).

The engine (`infer/src/rdx_infer`) is our own code, but it runs on numbers produced by untrusted
experiments, so it gets the same sandbox as the PDF parser: no network, no secrets, read-only
code, limits on memory, pids and time. Its files and a job file are copied in; one JSON result
comes back on stdout, capped and validated here. Nothing in this process imports torch.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.compute.backend import BUNDLE_SUBDIR, RunSpec, SandboxState
from app.contracts.execution import Hardware
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger

log = get_logger(__name__)

ENGINE_FILES: Final = ("__init__.py", "npe.py", "diagnostics.py", "main.py")
ENGINE_IMAGE: Final = "rdx-base-cpu:dev"  # numpy, scipy and torch, as the engine needs
ENGINE_HARDWARE: Final = Hardware(cpu=2, memory_mb=3072)
ENGINE_TIMEOUT_S: Final = 1800
MAX_OUTPUT_BYTES: Final = 64 * 2**20
POLL_S: Final = 1.0
_HERE: Final = Path(__file__).resolve()


class EngineError(AppError):
    code = "inference_engine_failed"
    cost_usd: Decimal = Decimal(0)  # what a failed Modal run still cost (recorded by the caller)


def engine_source() -> Path:
    """The engine files: /app/infer/rdx_infer in the image, infer/src/rdx_infer in the repo."""
    for candidate in (
        _HERE.parents[2] / "infer" / "rdx_infer",
        _HERE.parents[3] / "infer" / "src" / "rdx_infer",
    ):
        if all((candidate / name).is_file() for name in ENGINE_FILES):
            return candidate
    raise EngineError("the inference engine files are missing from this installation")


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PosteriorOut(_Out):
    samples: list[list[float]] = Field(min_length=1, max_length=20_000)
    leakage: float = Field(ge=0, le=1)
    category_probabilities: list[float] | None = None


class TruncatedOut(_Out):
    theta: list[list[float]] = Field(max_length=5_000)
    threshold: float
    acceptance: float = Field(ge=0, le=1)


class EngineResult(_Out):
    training: dict[str, Any]
    posterior: PosteriorOut
    truncated: TruncatedOut | None = None
    sbc: dict[str, Any] | None = None
    predictive: list[list[float]] | None = Field(default=None, max_length=1000)
    cost_usd: Decimal = Decimal(0)


class Engine(Protocol):
    async def run(self, job: dict[str, Any]) -> EngineResult: ...


def _parse(stdout: bytes, code: int | None) -> dict[str, Any]:
    try:
        data = json.loads(stdout)
    except ValueError as error:
        raise EngineError(f"the engine returned invalid output (exit {code})") from error
    if not isinstance(data, dict):
        raise EngineError("the engine returned invalid output")
    if code != 0 or "error" in data:
        raise EngineError(f"the engine failed: {str(data.get('error', code))[:300]}")
    return data


def _bundle(folder: Path, job: dict[str, Any]) -> None:
    package = folder / "rdx_infer"
    package.mkdir()
    source = engine_source()
    for name in ENGINE_FILES:
        shutil.copyfile(source / name, package / name)
    (folder / "job.json").write_text(json.dumps(job, allow_nan=False))


def _command() -> tuple[str, ...]:
    root = f"/rdx/{BUNDLE_SUBDIR}"
    return ("python", "-I", f"{root}/rdx_infer/main.py", f"{root}/job.json")


class DockerEngine:
    def __init__(self, settings: Settings) -> None:
        from app.compute.factory import docker_backend

        self._backend = docker_backend(settings, max_output_bytes=MAX_OUTPUT_BYTES + 1)

    async def run(self, job: dict[str, Any]) -> EngineResult:
        backend = self._backend
        with tempfile.TemporaryDirectory(prefix="rdx-infer-") as directory:
            folder = Path(directory)
            _bundle(folder, job)
            spec = RunSpec(
                run_id=f"infer-{uuid.uuid4().hex[:16]}",
                image=ENGINE_IMAGE,
                bundle_dir=folder,
                run_config=b"{}",
                hardware=ENGINE_HARDWARE,
                timeout_s=ENGINE_TIMEOUT_S,
                command=_command(),
            )
            submitted = await backend.submit(spec)
        stdout = b""
        deadline = time.monotonic() + ENGINE_TIMEOUT_S + 60
        try:
            while True:
                result = await backend.poll(submitted.ref, len(stdout))
                stdout += result.output
                if len(stdout) > MAX_OUTPUT_BYTES:
                    raise EngineError("the engine's output is larger than allowed")
                if result.state is SandboxState.LOST:
                    raise EngineError("the engine's sandbox was lost")
                if result.state is SandboxState.EXITED:
                    break
                if time.monotonic() > deadline:
                    await backend.cancel(submitted.ref)
                    raise EngineError("the engine took too long")
                await asyncio.sleep(POLL_S)
            code = result.exit.code if result.exit else None
            if code != 0:
                stderr = await backend.read_errors(submitted.ref)
                log.warning("inference_engine_failed", code=code, stderr=ascii(stderr[-500:]))
            data = await asyncio.to_thread(_parse, stdout, code)
        finally:
            await backend.cleanup(submitted.ref)
        try:
            return EngineResult.model_validate(data)
        except ValidationError as error:
            raise EngineError("the engine returned a malformed result") from error


class ModalEngine:
    """The same job in a network-less Modal sandbox; cost is capped and logged per stage."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def run(self, job: dict[str, Any]) -> EngineResult:
        import modal

        from app.compute import modal_backend as mb

        settings = self._settings
        backend = mb.ModalBackend(settings, mb.ModalSpendLog.for_settings(settings))
        with tempfile.TemporaryDirectory(prefix="rdx-infer-") as directory:
            folder = Path(directory)
            _bundle(folder, job)
            spec = RunSpec(
                run_id="infer",
                image="",
                bundle_dir=folder,
                run_config=b"{}",
                hardware=ENGINE_HARDWARE,
                timeout_s=ENGINE_TIMEOUT_S,
                command=_command(),
            )
            try:
                backend.check_cap(mb.modal_cost(spec.timeout_s, ENGINE_HARDWARE.cpu, None))
            except mb.ModalSpendError as error:
                raise EngineError(error.message) from error
            steps = mb.image_steps(
                lock=mb.IMAGES / "base-cpu" / "requirements.lock", wheel_dir=None, bundle_dir=folder
            )
            name = f"rdx-infer-{uuid.uuid4().hex[:16]}"
            backend.spend.start(
                name=name, purpose="inference", hardware=ENGINE_HARDWARE, timeout_s=spec.timeout_s
            )
            sandbox = await modal.Sandbox.create.aio(
                *mb.program(spec.command),
                name=name,
                **mb.create_kwargs(
                    spec, app=await backend.app(), image=mb.build_image(steps), volumes={}
                ),
            )
        ref = str(sandbox.object_id)
        # Security S-2: a start line lost meanwhile is restored, so it is still billed and capped.
        backend.spend.ensure_started(
            name=name, purpose="inference", hardware=ENGINE_HARDWARE, timeout_s=spec.timeout_s
        )
        backend.spend.attach(name=name, ref=ref)
        cost = Decimal(0)
        try:
            try:
                await asyncio.wait_for(sandbox.wait.aio(), ENGINE_TIMEOUT_S + 60)
                code = sandbox.returncode
                stdout = await asyncio.wait_for(
                    mb.bounded(sandbox.stdout, MAX_OUTPUT_BYTES + 1), mb.DRAIN_S
                )
            except TimeoutError as error:
                raise EngineError("the engine took too long") from error
            finally:
                # `end` records the cost once and returns it; `cleanup` would call it again and
                # get 0 (the security audit's M1: engine spend never reached the Study ledger).
                cost = backend.spend.end(ref)
                await backend.cleanup(ref)
            if len(stdout) > MAX_OUTPUT_BYTES:
                raise EngineError("the engine's output is larger than allowed")
            data = _parse(stdout, code)
            try:
                return EngineResult.model_validate({**data, "cost_usd": cost})
            except ValidationError as error:
                raise EngineError("the engine returned a malformed result") from error
        except EngineError as error:
            error.cost_usd = cost  # the run was paid for even though it failed
            raise
