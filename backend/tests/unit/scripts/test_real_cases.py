"""Real papers load only with the sha256 the user's marks were read from (EVAL. PLAN v1.13)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from scripts import llm_record


def test_a_real_paper_with_the_checked_hash_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = b"%PDF-1.4 checked"
    (tmp_path / "ba1999.pdf").write_bytes(body)
    monkeypatch.setitem(llm_record.REAL_CASES, "ba1999", hashlib.sha256(body).hexdigest())
    assert llm_record.load_real_pdf("ba1999", tmp_path) == body


def test_a_real_paper_with_another_hash_is_refused(tmp_path: Path) -> None:
    (tmp_path / "ba1999.pdf").write_bytes(b"%PDF-1.4 a different file")
    with pytest.raises(SystemExit, match="is not the checked"):
        llm_record.load_real_pdf("ba1999", tmp_path)


def test_the_four_v1_13_papers_are_the_real_cases() -> None:
    assert set(llm_record.REAL_CASES) == {"ba1999", "vicsek1995", "ps2001", "sgld2011"}


def test_an_edited_or_masked_copy_is_loaded_only_by_its_v1_15_hash(tmp_path: Path) -> None:
    (tmp_path / "ba1999_edit.pdf").write_bytes(b"%PDF-1.4 another edit")
    with pytest.raises(SystemExit, match="is not the checked"):
        llm_record.load_real_pdf("ba1999_edit", tmp_path)
    assert set(llm_record.REAL_VARIANTS) == {
        f"{case}_{kind}" for case in llm_record.REAL_CASES for kind in ("edit", "mask")
    }
