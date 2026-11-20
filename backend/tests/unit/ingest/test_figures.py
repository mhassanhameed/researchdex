"""The digitiser recovers the SynthPaper data to within 0.5% of each axis."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import pytest

from app.contracts.parsed import (
    DigitisedFigure,
    ParsedDrawing,
    ParsedPage,
    ParsedPaper,
    ParsedTable,
)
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


S7 = sorted(path.stem for path in (OUT / "s7").glob("s7_*.pdf"))


@pytest.mark.parametrize("case", S7)
def test_the_stage7_batch_figures_have_the_right_scale(case: str) -> None:
    """EVALUATION_PLAN v1.11: in s7_mlp_04, 05 and 10 the wide labels "4 x 10^-1" started just
    outside the label window while their raised exponents fell inside and were read as tick
    labels of -1, which forced a linear fit of a log axis. Every s7 figure is checked."""
    key = json.loads((OUT / "s7" / f"{case}.answer_key.json").read_text())
    paper = ParsedPaper.model_validate(parse_pdf(str(OUT / "s7" / f"{case}.pdf"), max_pages=20))
    figures = {f.reference: f for page in paper.pages for f in digitise_page(page)}
    for figure in key["figures"]:
        assert figure["name"] in figures, figure["name"]
        assert figures[figure["name"]].y_axis.scale == figure["yscale"], figure["name"]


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


@pytest.mark.parametrize("case", CASES)
def test_the_reported_uncertainty_covers_the_true_values(case: str) -> None:
    figures = _figures(case)
    for expected in _key(case)["figures"]:
        by_label = {s.label: s for s in figures[expected["name"]].series}
        for truth in expected["series"]:
            got = by_label[truth["label"]]
            inside = sum(
                abs(a - b) <= 1.645 * s
                for a, b, s in zip(got.ys, truth["ys"], got.sigma, strict=True)
            )
            assert inside / len(got.ys) >= 0.9
            assert all(s > 0 for s in got.sigma)


def test_hostile_geometry_is_refused_quickly() -> None:
    lines = [[[float(i), 0.0], [float(i), 200.0]] for i in range(10_000)]
    lines += [[[0.0, float(i)], [200.0, float(i)]] for i in range(10_000)]
    drawing = ParsedDrawing(
        polylines=lines, stroke=[0.0, 0.0, 0.0], fill=None, width=1.0, dashes=None,
        rect=[0, 0, 200, 200],
    )  # fmt: skip
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text="", spans=[], tables=[], images=[],
        drawings=[drawing],
    )  # fmt: skip
    # CPU time of this process, not wall time: other work on the machine (a parallel test
    # session, a CI neighbour) cannot make it flaky. Normally about 0.4 s; the guard it tests
    # (refusing hostile geometry instead of meshing 10^8 crossings) keeps it far below 5 s.
    started = time.process_time()
    assert digitise_page(page) == []
    assert time.process_time() - started < 5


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


def test_a_raised_exponent_without_its_base_is_never_a_tick_label() -> None:
    """EVALUATION_PLAN v1.11, second guard: tick labels share one size; an exponent is smaller."""
    from app.contracts.parsed import ParsedSpan
    from app.ingest.figures import _with_exponents

    spans = [
        ParsedSpan(text="10", bbox=[183.5, 373.1, 195.0, 383.6], size=9.0, font="F"),
        ParsedSpan(text="0", bbox=[195.1, 371.9, 199.1, 379.3], size=6.3, font="F"),
        ParsedSpan(text="2 \u00d7 10", bbox=[168.1, 329.6, 196.3, 340.1], size=9.0, font="F"),
        ParsedSpan(text="0", bbox=[196.4, 328.4, 200.4, 335.8], size=6.3, font="F"),
        # the exponent of a "4 x 10" whose base was not selected
        ParsedSpan(text="\u22121", bbox=[191.4, 429.3, 200.7, 436.7], size=6.3, font="F"),
    ]
    assert sorted(value for value, _, _ in _with_exponents(spans)) == [1.0, 2.0]
