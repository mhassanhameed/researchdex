"""The digitiser recovers the SynthPaper data to within 0.5% of each axis."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from app.contracts.parsed import DigitisedFigure, ParsedPaper, ParsedTable
from app.ingest.figures import digitise_page, table_numbers
from app.ingest.parse import parse_pdf

OUT = Path(__file__).parents[4] / "eval" / "synthpapers" / "out"
CASES = ["cc1_mlp", "cc2_sir", "cc5_structural"]
MAX_AXIS_ERROR = 0.005


def _paper(case: str) -> ParsedPaper:
    return ParsedPaper.model_validate(parse_pdf(str(OUT / f"{case}.pdf"), max_pages=20))


def _key(case: str) -> dict[str, Any]:
    key: dict[str, Any] = json.loads((OUT / f"{case}.answer_key.json").read_text())
    return key


def _figures(case: str) -> dict[str, DigitisedFigure]:
    figures: dict[str, DigitisedFigure] = {}
    for page in _paper(case).pages:
        for figure in digitise_page(page):
            assert figure.reference is not None
            figures[figure.reference] = figure
    return figures


def _transform(values: list[float], scale: str) -> list[float]:
    return [math.log10(value) for value in values] if scale == "log" else values


@pytest.mark.parametrize("case", CASES)
def test_every_figure_is_found_with_the_right_scale(case: str) -> None:
    figures = _figures(case)
    expected = _key(case)["figures"]
    assert set(figures) == {figure["name"] for figure in expected}
    for figure in expected:
        assert figures[figure["name"]].y_axis.scale == figure["yscale"]
        assert figures[figure["name"]].page == figure["page"]


@pytest.mark.parametrize("case", CASES)
def test_series_are_within_half_a_percent_of_each_axis(case: str) -> None:
    figures = _figures(case)
    for expected in _key(case)["figures"]:
        figure = figures[expected["name"]]
        assert len(figure.series) == len(expected["series"])
        by_label = {series.label: series for series in figure.series}
        scale = expected["yscale"]
        for truth in expected["series"]:
            got = by_label[truth["label"]]
            assert len(got.xs) == len(truth["xs"])
            true_ys = _transform(truth["ys"], scale)
            got_ys = _transform(got.ys, scale)
            x_axis = max(truth["xs"]) - min(truth["xs"])
            y_axis = max(true_ys) - min(true_ys)
            x_error = max(abs(a - b) for a, b in zip(got.xs, truth["xs"], strict=True))
            y_error = max(abs(a - b) for a, b in zip(got_ys, true_ys, strict=True))
            assert x_error / x_axis < MAX_AXIS_ERROR
            assert y_error / y_axis < MAX_AXIS_ERROR


def test_sigma_is_reported_for_every_point() -> None:
    for figure in _figures("cc1_mlp").values():
        for series in figure.series:
            assert len(series.sigma) == len(series.ys)
            assert all(value >= 0 for value in series.sigma)


def test_a_plot_without_readable_ticks_is_skipped_not_guessed() -> None:
    page = _paper("cc1_mlp").pages[0]
    stripped = page.model_copy(update={"spans": []})
    assert digitise_page(stripped) == []


def test_table_numbers_keep_their_row_and_column() -> None:
    table = ParsedTable(
        bbox=[0, 0, 1, 1],
        rows=[["Hidden units", "Accuracy", "Std"], ["64", "97.50", "0.12"], ["32", "n/a", None]],
    )
    numbers = table_numbers(table)
    assert [(n.row, n.column, n.value) for n in numbers] == [
        ("64", "Hidden units", 64.0),
        ("64", "Accuracy", 97.5),
        ("64", "Std", 0.12),
        ("32", "Hidden units", 32.0),
    ]


def test_the_table_in_a_real_paper_is_found() -> None:
    tables = [table for page in _paper("cc1_mlp").pages for table in page.tables]
    key = _key("cc1_mlp")
    values = {n.value for table in tables for n in table_numbers(table)}
    assert key["reported_accuracy"]["64"] in values
