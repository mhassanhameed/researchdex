"""A hostile PDF or a misbehaving parser can only ever cost a typed failure."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pymupdf
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.compute.parser_runner import ParserLimits, PdfParseError, parse_pdf_isolated, run_script

LIMITS = ParserLimits(wall_seconds=30, cpu_seconds=20)


def _pdf(pages: int = 1, text: str = "A batch size of 128 was used.") -> bytes:
    document = pymupdf.open()
    for _ in range(pages):
        page = document.new_page()
        page.insert_text((72, 72), text)
        page.draw_line((100, 200), (300, 400), color=(1, 0, 0), width=1)
    data: bytes = document.tobytes()
    return data


def _probe(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "probe.py"
    script.write_text(body)
    return script


async def _reason(pdf: bytes, limits: ParserLimits = LIMITS, script: Path | None = None) -> str:
    with pytest.raises(PdfParseError) as caught:
        if script is None:
            await parse_pdf_isolated(pdf, limits)
        else:
            await parse_pdf_isolated(pdf, limits, script=script)
    return caught.value.reason


async def test_a_valid_pdf_comes_back_as_validated_structure() -> None:
    paper = await parse_pdf_isolated(_pdf(pages=2), LIMITS)

    assert paper.page_count == 2
    page = paper.pages[0]
    assert page.number == 1
    assert "batch size of 128" in page.text
    assert any("128" in span.text for span in page.spans)
    assert page.drawings[0].stroke == [1.0, 0.0, 0.0]
    assert page.drawings[0].polylines[0] == [[100.0, 200.0], [300.0, 400.0]]


@pytest.mark.parametrize(
    "garbage", [b"", b"not a pdf", b"%PDF-1.7\n", b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"]
)
async def test_malformed_pdfs_fail_cleanly(garbage: bytes) -> None:
    assert await _reason(garbage) == "invalid_pdf"


@given(st.binary(max_size=2048))
@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.too_slow])
async def test_arbitrary_bytes_never_escape_as_anything_but_a_typed_failure(data: bytes) -> None:
    with pytest.raises(PdfParseError):
        await parse_pdf_isolated(b"%PDF-1.7\n" + data, LIMITS)


async def test_too_many_pages_is_refused() -> None:
    assert await _reason(_pdf(pages=3), replace(LIMITS, max_pages=2)) == "too_many_pages"


async def test_an_oversized_file_never_reaches_the_child() -> None:
    assert await _reason(b"x" * 11, replace(LIMITS, max_bytes=10)) == "too_large"


async def test_an_encrypted_pdf_is_refused() -> None:
    document = pymupdf.open()
    document.new_page()
    pdf = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="a", user_pw="b")
    assert await _reason(pdf) == "encrypted"


async def test_a_hanging_parser_is_killed_at_the_wall_clock(tmp_path: Path) -> None:
    script = _probe(tmp_path, "import time\ntime.sleep(600)\n")
    assert await _reason(_pdf(), replace(LIMITS, wall_seconds=1), script) == "timeout"


async def test_a_spinning_parser_hits_the_cpu_limit(tmp_path: Path) -> None:
    script = _probe(tmp_path, "while True:\n    pass\n")
    assert await _reason(_pdf(), replace(LIMITS, cpu_seconds=1), script) == "timeout"


async def test_a_memory_bomb_hits_the_address_space_limit(tmp_path: Path) -> None:
    script = _probe(tmp_path, "x = bytearray(8 * 1024 ** 3)\n")
    limits = replace(LIMITS, memory_bytes=512 * 1024**2)
    assert await _reason(_pdf(), limits, script) == "resource_limit"


async def test_a_native_crash_is_a_typed_failure(tmp_path: Path) -> None:
    script = _probe(tmp_path, "import os\nos.abort()\n")
    assert await _reason(_pdf(), script=script) == "crashed"


async def test_output_flood_is_cut_off(tmp_path: Path) -> None:
    script = _probe(tmp_path, "import sys\nwhile True:\n    sys.stdout.write('x' * 65536)\n")
    limits = replace(LIMITS, max_output_bytes=1024**2)
    assert await _reason(_pdf(), limits, script) == "bad_output"


@pytest.mark.parametrize(
    "output",
    ["not json", '{"parse_version": "1"}', '{"parse_version": "1", "page_count": 0, "pages": []}'],
)
async def test_output_that_fails_validation_is_rejected(tmp_path: Path, output: str) -> None:
    script = _probe(tmp_path, f"import sys\nsys.stdout.write({output!r})\n")
    assert await _reason(_pdf(), script=script) == "bad_output"


async def test_an_unexpected_refusal_shape_is_still_typed(tmp_path: Path) -> None:
    script = _probe(tmp_path, "import sys\nsys.stdout.write('{\"error\": [1]}')\nsys.exit(3)\n")
    assert await _reason(_pdf(), script=script) == "bad_output"


async def test_invisible_text_is_not_available_to_verify_against() -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "A learning rate of 0.5 was used.", color=(1, 1, 1))
    page.insert_text((72, 100), "Visible words on the page.")
    paper = await parse_pdf_isolated(document.tobytes(), LIMITS)
    assert [span.text for span in paper.pages[0].spans] == ["Visible words on the page."]


async def test_writing_past_the_file_size_limit_is_stopped(tmp_path: Path) -> None:
    target = tmp_path / "written"
    script = _probe(
        tmp_path,
        f"open({str(target)!r}, 'wb').write(b'x' * (4 * 1024 ** 2))\n",
    )
    limits = replace(LIMITS, file_size_bytes=1024**2)
    await _reason(_pdf(), limits, script)
    assert target.stat().st_size <= 1024**2


_REPORT_SECRETS = """
import json, os, sys
try:
    parent = open(f"/proc/{os.getppid()}/environ", "rb").read().decode(errors="replace")
except OSError as exc:
    parent = "refused: " + type(exc).__name__
raise SystemExit(json.dumps({"own": dict(os.environ), "parent": parent}))
"""


async def test_the_child_cannot_see_the_parents_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("ANTHROPIC_API_KEY", "DATABASE_URL", "S3_SECRET_KEY"):
        monkeypatch.setenv(name, f"sentinel-{name}")
    script = _probe(tmp_path, _REPORT_SECRETS)
    code, _, stderr = await run_script(script, [], LIMITS, cwd=tmp_path)

    assert code == 1
    report = stderr.decode()
    assert "sentinel-" not in report
    assert '"own": {' in report
    assert "refused: PermissionError" in report
