"""PDF parsing inside the network-less sandbox (ADR 0010 release gate, Stage 3 Slice 6).

The PDF is untrusted input to a large native parser. Here the parser runs in a container with the
same hardening as an experiment: no network, no secrets, no host files, a read-only root
filesystem, uid 65534, and limits on memory, pids and time. Inside the container, the same rlimits
as the process runner still apply, as a second layer. The result comes back as JSON on stdout,
capped and validated. Every failure becomes the same typed `PdfParseError` as before.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from app.compute.backend import BUNDLE_SUBDIR, RunSpec, SandboxState
from app.compute.local_docker import LocalDockerBackend
from app.compute.parser_runner import (
    _BOOTSTRAP,
    ParserLimits,
    PdfParseError,
    _rlimits,
    parse_pdf_isolated,
)
from app.contracts.execution import Hardware
from app.contracts.parsed import ParsedPaper
from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)

PARSER_IMAGE: Final = "rdx-parser:dev"
PARSER_SCRIPT: Final = "/opt/rdx-parser/parse.py"
PDF_NAME: Final = "paper.pdf"
POLL_S: Final = 0.25

PdfParser = Callable[[bytes], Awaitable[ParsedPaper]]


def parser_command(limits: ParserLimits, script: str = PARSER_SCRIPT) -> tuple[str, ...]:
    # stdout is a file inside the sandbox, so the file-size limit must sit above the output cap.
    sized = replace(limits, file_size_bytes=limits.max_output_bytes + 2**20)
    rlimits = json.dumps(_rlimits(sized))
    return (
        "python", "-I", "-c", _BOOTSTRAP, rlimits, script,
        f"/rdx/{BUNDLE_SUBDIR}/{PDF_NAME}", str(limits.max_pages),
    )  # fmt: skip


def _failure(code: int | None, stdout: bytes, stderr: bytes, *, oom: bool) -> PdfParseError:
    if code == 3:
        try:
            reason = json.loads(stdout).get("error")
        except (ValueError, AttributeError):
            return PdfParseError("bad_output")
        return PdfParseError(reason if isinstance(reason, str) else "bad_output")
    if b"File too large" in stderr:
        return PdfParseError("too_complex")
    if oom or b"MemoryError" in stderr:
        return PdfParseError("resource_limit")
    if code in {137, -9, 152, -24}:  # SIGKILL or SIGXCPU
        return PdfParseError("timeout")
    return PdfParseError("crashed")


async def parse_pdf_in_docker(
    pdf: bytes,
    limits: ParserLimits,
    backend: LocalDockerBackend,
    *,
    image: str = PARSER_IMAGE,
    script: str = PARSER_SCRIPT,
    extra_files: dict[str, bytes] | None = None,
) -> ParsedPaper:
    """Parse `pdf` in a Docker sandbox, or raise `PdfParseError`. Never raises anything else."""
    if len(pdf) > limits.max_bytes:
        raise PdfParseError("too_large")
    run_id = f"parse-{uuid.uuid4().hex[:16]}"
    memory_mb = max(256, limits.memory_bytes // 2**20 + 256)
    with tempfile.TemporaryDirectory(prefix="rdx-parse-") as directory:
        folder = Path(directory)
        (folder / PDF_NAME).write_bytes(pdf)
        for name, data in (extra_files or {}).items():  # test probes only
            (folder / name).write_bytes(data)
        spec = RunSpec(
            run_id=run_id,
            image=image,
            bundle_dir=folder,
            run_config=b"{}",
            hardware=Hardware(cpu=1, memory_mb=memory_mb),
            timeout_s=max(1, int(limits.wall_seconds)),
            command=parser_command(limits, script),
        )
        try:
            submitted = await backend.submit(spec)
        except Exception as error:
            log.warning("pdf_sandbox_not_started", error_type=type(error).__name__)
            raise PdfParseError("crashed") from error
    stdout = b""
    deadline = time.monotonic() + limits.wall_seconds + 30
    try:
        while True:
            result = await backend.poll(submitted.ref, len(stdout))
            stdout += result.output
            if len(stdout) > limits.max_output_bytes:
                raise PdfParseError("too_complex")
            if result.state is SandboxState.LOST:
                raise PdfParseError("crashed")
            if result.state is SandboxState.EXITED:
                break
            if time.monotonic() > deadline:
                await backend.cancel(submitted.ref)
                raise PdfParseError("timeout")
            await asyncio.sleep(POLL_S)
        exit_info = result.exit
        if exit_info is None or exit_info.timed_out:
            raise PdfParseError("timeout")
        if exit_info.code != 0:
            stderr = await backend.read_errors(submitted.ref)
            log.warning("pdf_parser_failed", exit_code=exit_info.code, stderr=ascii(stderr[-500:]))
            raise _failure(exit_info.code, stdout, stderr, oom=exit_info.oom_killed)
        try:
            return await asyncio.to_thread(ParsedPaper.model_validate_json, stdout)
        except (ValidationError, RecursionError) as error:
            raise PdfParseError("bad_output") from error
    finally:
        await backend.cleanup(submitted.ref)


def build_pdf_parser(settings: Settings, limits: ParserLimits) -> PdfParser:
    """`process` (developer machines and tests only) or the sandbox of the configured backend."""
    if settings.resolved_pdf_parser == "process":

        async def in_process(pdf: bytes) -> ParsedPaper:
            return await parse_pdf_isolated(pdf, limits)

        return in_process
    backend_name = settings.resolved_compute_backend
    if backend_name is not None and backend_name.value == "docker":
        from app.compute.factory import docker_backend

        # One byte past the cap, so an oversize parse is seen as too_complex, not bad_output.
        backend = docker_backend(settings, max_output_bytes=limits.max_output_bytes + 1)

        async def in_docker(pdf: bytes) -> ParsedPaper:
            return await parse_pdf_in_docker(pdf, limits, backend)

        return in_docker

    if backend_name is not None and backend_name.value == "modal":
        from app.compute.modal_backend import parse_pdf_in_modal

        async def in_modal(pdf: bytes) -> ParsedPaper:
            return await parse_pdf_in_modal(pdf, limits, settings)

        return in_modal

    async def refuse(pdf: bytes) -> ParsedPaper:
        del pdf
        raise PdfParseError("crashed")

    log.error("pdf_parser_unavailable", backend=str(backend_name))
    return refuse
