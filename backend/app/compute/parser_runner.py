"""Run the PDF parser in a restricted child process (ADR 0010).

The child gets an empty environment, resource limits, a wall-clock timeout and a private
working directory. Whatever happens to it, the caller gets a `ParsedPaper` or a
`PdfParseError`. In Stage 3 this moves into the network-less sandbox; until then the child has
no secrets but can still reach the network and read files its user can read.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import json
import os
import signal
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from app.contracts.parsed import ParsedPaper
from app.core.errors import AppError
from app.core.logging import get_logger

logger = get_logger(__name__)

PARSE_SCRIPT: Final = Path(__file__).resolve().parents[1] / "ingest" / "parse.py"
_EXIT_REFUSED: Final = 3
_MIB: Final = 1024 * 1024
_READ_CHUNK: Final = 64 * 1024
_PR_SET_DUMPABLE: Final = 4
_STDERR_KEPT: Final = 2000
_REAP_SECONDS: Final = 5.0

# Applies the limits, then runs the script. It runs before the script sees any input.
_BOOTSTRAP: Final = (
    "import json,resource,runpy,sys\n"
    "for name,(soft,hard) in json.loads(sys.argv[1]).items():\n"
    "    resource.setrlimit(getattr(resource,name),(soft,hard))\n"
    "sys.argv=sys.argv[2:]\n"
    "runpy.run_path(sys.argv[0],run_name='__main__')\n"
)

_REASONS: Final = {
    "timeout": "the PDF took too long to parse",
    "resource_limit": "the PDF needs more memory than the parser may use",
    "crashed": "the PDF parser crashed on this file",
    "bad_output": "the PDF parser returned invalid output",
    "invalid_pdf": "the file could not be read as a PDF",
    "encrypted": "the PDF is password protected",
    "too_many_pages": "the PDF has more pages than the limit",
    "too_large": "the PDF is larger than the parser's limit",
    "too_complex": "the PDF has more content than the parser's limit",
}


class PdfParseError(AppError):
    """Parsing failed. `reason` is machine-readable; the message is safe to show a user."""

    code = "pdf_parse_failed"

    def __init__(self, reason: str) -> None:
        super().__init__(_REASONS[reason], details={"reason": reason})
        self.reason = reason


@dataclass(frozen=True)
class ParserLimits:
    max_pages: int = 100
    max_bytes: int = 50 * _MIB
    wall_seconds: float = 120.0
    cpu_seconds: int = 90
    memory_bytes: int = 2048 * _MIB
    file_size_bytes: int = 16 * _MIB
    max_output_bytes: int = 64 * _MIB


def _hide_own_environment() -> None:
    """Stop same-user processes reading /proc/<our pid>/environ, which the empty env can't."""
    if sys.platform == "linux":
        if ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
            raise PdfParseError("crashed")  # fail closed: the child must not read our environment


def _rlimits(limits: ParserLimits) -> dict[str, tuple[int, int]]:
    return {
        "RLIMIT_CPU": (limits.cpu_seconds, limits.cpu_seconds + 1),
        "RLIMIT_AS": (limits.memory_bytes, limits.memory_bytes),
        "RLIMIT_FSIZE": (limits.file_size_bytes, limits.file_size_bytes),
        "RLIMIT_CORE": (0, 0),
        "RLIMIT_NOFILE": (64, 64),
        "RLIMIT_NPROC": (0, 0),
    }


def _kill_group(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


async def _read_capped(stream: asyncio.StreamReader, limit: int) -> bytes:
    """Read until EOF. Raises `PdfParseError` once more than `limit` bytes have arrived."""
    received = bytearray()
    while chunk := await stream.read(_READ_CHUNK):
        received.extend(chunk)
        if len(received) > limit:
            raise PdfParseError("bad_output")
    return bytes(received)


async def _drain_tail(stream: asyncio.StreamReader) -> bytes:
    """Keep only the end of stderr, so a noisy child cannot fill the parent's memory."""
    tail = b""
    while chunk := await stream.read(_READ_CHUNK):
        tail = (tail + chunk)[-_STDERR_KEPT:]
    return tail


async def run_script(
    script: Path, arguments: list[str], limits: ParserLimits, *, cwd: Path
) -> tuple[int, bytes, bytes]:
    """Run `script` under the limits and return (exit code, stdout, end of stderr)."""
    _hide_own_environment()
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-c",
        _BOOTSTRAP,
        json.dumps(_rlimits(limits)),
        str(script),
        *arguments,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={},
        cwd=cwd,
        start_new_session=True,
    )
    if process.stdout is None or process.stderr is None:
        raise PdfParseError("crashed")

    stdout_stream, stderr_stream = process.stdout, process.stderr

    async def collect() -> tuple[int, bytes, bytes]:
        readers = [
            asyncio.create_task(_read_capped(stdout_stream, limits.max_output_bytes)),
            asyncio.create_task(_drain_tail(stderr_stream)),
        ]
        try:
            stdout, stderr = await asyncio.gather(*readers)
        finally:
            for reader in readers:  # one failing must not leave the other reading
                reader.cancel()
            await asyncio.gather(*readers, return_exceptions=True)
        return await process.wait(), stdout, stderr

    try:
        return await asyncio.wait_for(collect(), timeout=limits.wall_seconds)
    except TimeoutError as exc:
        raise PdfParseError("timeout") from exc
    finally:
        # Also on success: anything the child left running must not outlive it.
        _kill_group(process.pid)
        await _reap(process, stdout_stream, stderr_stream)


async def _reap(
    process: asyncio.subprocess.Process,
    stdout: asyncio.StreamReader,
    stderr: asyncio.StreamReader,
) -> None:
    """Finish off a killed child. `wait()` never returns while its pipes hold unread data."""

    async def discard(stream: asyncio.StreamReader) -> None:
        while await stream.read(_READ_CHUNK):
            pass

    try:
        async with asyncio.timeout(_REAP_SECONDS):
            await asyncio.gather(discard(stdout), discard(stderr))
            await process.wait()
    except TimeoutError:
        logger.warning("pdf_parser_not_reaped", pid=process.pid)


def _failure_from_exit(code: int, stdout: bytes, stderr: bytes) -> PdfParseError:
    if code == _EXIT_REFUSED:
        try:
            reason = json.loads(stdout)["error"]
        except (ValueError, KeyError, TypeError, RecursionError):
            return PdfParseError("bad_output")
        known = isinstance(reason, str) and reason in _REASONS
        return PdfParseError(reason if known else "bad_output")
    logger.warning("pdf_parser_failed", exit_code=code, stderr=ascii(stderr[-500:]))
    if code in {-signal.SIGXCPU, -signal.SIGKILL}:
        return PdfParseError("timeout")
    if b"MemoryError" in stderr:
        return PdfParseError("resource_limit")
    return PdfParseError("crashed")


async def parse_pdf_isolated(
    pdf: bytes, limits: ParserLimits, *, script: Path = PARSE_SCRIPT
) -> ParsedPaper:
    """Parse `pdf` in a restricted child, or raise `PdfParseError`. Never raises anything else."""
    if len(pdf) > limits.max_bytes:
        raise PdfParseError("too_large")
    try:
        with tempfile.TemporaryDirectory(prefix="rdx-parse-") as directory:
            workdir = Path(directory)
            path = workdir / "paper.pdf"
            await asyncio.to_thread(path.write_bytes, pdf)
            code, stdout, stderr = await run_script(
                script, [str(path), str(limits.max_pages)], limits, cwd=workdir
            )
    except OSError as exc:
        logger.warning("pdf_parser_not_started", error_type=type(exc).__name__)
        raise PdfParseError("crashed") from exc
    if code != 0:
        raise _failure_from_exit(code, stdout, stderr)
    try:
        return await asyncio.to_thread(ParsedPaper.model_validate_json, stdout)
    except (ValidationError, RecursionError) as exc:
        raise PdfParseError("bad_output") from exc
