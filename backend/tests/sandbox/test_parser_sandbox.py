"""The PDF parser in the network-less sandbox (ADR 0010 release gate). Same typed failures as the
process runner, plus what the process runner could not promise: no network and no host files."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pymupdf
import pytest

from app.compute.local_docker import LocalDockerBackend
from app.compute.parser_runner import ParserLimits, PdfParseError, parse_pdf_isolated
from app.compute.sandbox_parser import parse_pdf_in_docker

pytestmark = pytest.mark.sandbox

LIMITS = ParserLimits(wall_seconds=30, cpu_seconds=20)
SYNTH = Path(__file__).resolve().parents[3] / "eval" / "synthpapers" / "out"
PROBE = "/rdx/bundle/probe.py"


def _pdf(text: str = "A batch size of 128 was used.") -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    data: bytes = document.tobytes()
    return data


async def _reason(
    backend: LocalDockerBackend,
    pdf: bytes,
    limits: ParserLimits = LIMITS,
    probe: str | None = None,
) -> str:
    with pytest.raises(PdfParseError) as caught:
        if probe is None:
            await parse_pdf_in_docker(pdf, limits, backend)
        else:
            await parse_pdf_in_docker(
                pdf, limits, backend, script=PROBE, extra_files={"probe.py": probe.encode()}
            )
    return caught.value.reason


async def test_a_synthpaper_parses_exactly_as_in_the_process_runner(
    docker_backend: LocalDockerBackend,
) -> None:
    pdf = (SYNTH / "cc1_mlp.pdf").read_bytes()
    sandboxed = await parse_pdf_in_docker(pdf, LIMITS, docker_backend)
    local = await parse_pdf_isolated(pdf, LIMITS)
    assert sandboxed.model_dump() == local.model_dump()
    assert sandboxed.page_count == 2


@pytest.mark.parametrize("garbage", [b"", b"%PDF-1.7\n%%EOF", b"not a pdf at all" * 100])
async def test_malformed_pdfs_fail_cleanly(
    docker_backend: LocalDockerBackend, garbage: bytes
) -> None:
    assert await _reason(docker_backend, garbage) == "invalid_pdf"


async def test_an_encrypted_pdf_is_refused(docker_backend: LocalDockerBackend) -> None:
    document = pymupdf.open(stream=_pdf())
    data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    assert await _reason(docker_backend, data) == "encrypted"


async def test_a_hanging_parser_times_out(docker_backend: LocalDockerBackend) -> None:
    probe = "import time\ntime.sleep(600)\n"
    assert await _reason(docker_backend, _pdf(), replace(LIMITS, wall_seconds=3), probe) == (
        "timeout"
    )


async def test_a_memory_bomb_is_a_resource_limit(docker_backend: LocalDockerBackend) -> None:
    limits = replace(LIMITS, memory_bytes=512 * 1024**2)
    probe = "x = bytearray(8 * 1024 ** 3)\n"
    assert await _reason(docker_backend, _pdf(), limits, probe) == "resource_limit"


async def test_a_native_crash_is_typed(docker_backend: LocalDockerBackend) -> None:
    assert await _reason(docker_backend, _pdf(), probe="import os\nos.abort()\n") == "crashed"


async def test_an_output_flood_is_cut_off(docker_backend: LocalDockerBackend) -> None:
    probe = "import sys\nwhile True:\n    sys.stdout.write('x' * 65536)\n"
    limits = replace(LIMITS, max_output_bytes=1024**2)
    assert await _reason(docker_backend, _pdf(), limits, probe) == "too_complex"


async def test_output_that_fails_validation_is_rejected(
    docker_backend: LocalDockerBackend,
) -> None:
    probe = "import sys\nsys.stdout.write('not json')\n"
    assert await _reason(docker_backend, _pdf(), probe=probe) == "bad_output"


# The probes answer through the refusal channel: exit 3 with a reason the runner knows.
_NETWORK = """
import json, socket, sys
reached = []
for host, port in (("1.1.1.1", 53), ("pypi.org", 443), ("postgres", 5432), ("redis", 6379)):
    try:
        socket.create_connection((host, port), timeout=3).close()
        reached.append(host)
    except OSError:
        pass
sys.stdout.write(json.dumps({"error": "crashed" if reached else "invalid_pdf"}))
sys.exit(3)
"""

_HOST_FILES = """
import json, os, sys
pattern = ("KEY", "SECRET", "TOKEN", "DATABASE", "PASSWORD", "S3_")
listed = [p for p in ("/home", "/root") if os.path.isdir(p) and os.access(p, os.R_OK)
          and os.listdir(p)]
shadow = os.access("/etc/shadow", os.R_OK)
own = [k for k in os.environ if any(w in k for w in pattern)]
init = open("/proc/1/environ", "rb").read().decode(errors="replace").split("\\0")
inherited = [k for k in init if any(w in k.split("=", 1)[0] for w in pattern)
             and not k.startswith("GPG_KEY=")]
bad = listed or shadow or own or inherited
sys.stdout.write(json.dumps({"error": "crashed" if bad else "invalid_pdf"}))
sys.exit(3)
"""


async def test_the_parser_cannot_reach_the_network(docker_backend: LocalDockerBackend) -> None:
    assert await _reason(docker_backend, _pdf(), probe=_NETWORK) == "invalid_pdf"


async def test_the_parser_sees_no_host_files_or_secrets(
    docker_backend: LocalDockerBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sentinel")
    assert await _reason(docker_backend, _pdf(), probe=_HOST_FILES) == "invalid_pdf"
