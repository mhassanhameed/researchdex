"""The committed SynthPapers hide what their answer keys say is hidden, and state the rest."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from app.compare.power import smallest_inflation

OUT = Path(__file__).parents[4] / "eval" / "synthpapers" / "out"
CASES = ["cc1_mlp", "cc2_sir", "cc5_fabricated", "cc5_structural", "grounding_edited"]


def _text(case: str) -> str:
    document = pymupdf.open(OUT / f"{case}.pdf")
    return " ".join(page.get_text() for page in document)


def _key(case: str) -> dict[str, Any]:
    key: dict[str, Any] = json.loads((OUT / f"{case}.answer_key.json").read_text())
    return key


def test_every_committed_case_is_a_real_pdf_not_an_lfs_pointer() -> None:
    for case in CASES:
        assert (OUT / f"{case}.pdf").read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("case", CASES)
def test_hidden_values_never_appear_in_the_paper(case: str) -> None:
    text = _text(case)
    for name, value in _key(case)["hidden"].items():
        assert str(value) not in text, name


@pytest.mark.parametrize("case", CASES)
def test_stated_values_do_appear_in_the_paper(case: str) -> None:
    text = _text(case)
    for name, value in _key(case)["stated"].items():
        assert str(value) in text, name


def test_the_fabricated_paper_is_outside_the_margin_and_still_plausible() -> None:
    """ADR 0011: the inflation is the smallest half point with power >= 0.95 under the t test."""
    key = _key("cc5_fabricated")
    power = key["power"]
    assert power["n_seeds"] == 5
    for width, std in power["seed_std_pp"].items():
        assert power["p_not_equivalent"][width] >= 0.95
        sized = smallest_inflation(
            seed_std=std,
            n=power["n_seeds"],
            sigma_p=std,  # the rebuilt paper prints the sample std
            df_p=key["stated"]["seeds"] - 1,
            paper_seeds=key["stated"]["seeds"],
            tau=key["tau_approx_pp"],
        )
        assert sized.inflation <= key["inflated_by_points"]
    assert key["expected"]["study_class"] == "partial"
    assert "more accurate than the network" in _text("cc5_fabricated")
    for width, reported in key["reported_accuracy"].items():
        true = key["true_accuracy"][width]
        assert true <= 95  # headroom, so the inflation never needs an impossible value
        assert reported == pytest.approx(true + key["inflated_by_points"], abs=0.011)
        assert reported <= 100


def test_the_grounding_paper_differs_from_cc1_only_by_the_edited_value() -> None:
    assert "batch size of 64" in _text("cc1_mlp")
    assert "batch size of 48" in _text("grounding_edited")
    assert "batch size of 64" not in _text("grounding_edited")
