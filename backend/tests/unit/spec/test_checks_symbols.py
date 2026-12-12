# ruff: noqa: RUF001  (Greek symbols are the subject of these tests)
"""EVALUATION_PLAN v1.14, fixes F1-F4 (docs/history/stage-7-real-diagnosis.md).

The positive cases are the quotes traced on the four real papers (v1.13); each fails on the code
before its fix. The negative cases keep the rules a model can never talk its way past.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.contracts.extraction import ProvenanceLabel
from app.contracts.parsed import ParsedPage, ParsedSpan
from app.ingest.verify import build_page_index, normalise, numbers_in, symbol_terms
from app.spec.checks import _ADVISORY
from tests.unit.spec.test_checks import _check, _entry, _parameter

LINES = [
    "Results for Fig 2A were obtained using m0 = m = 5. The slope of the dashed line is 2.9.",
    "We used v = 0.03 in the simulations we report on here.",
    "We measure distances (r = 1) while the time unit, ∆t = 1 was the time interval between",
    "two updates of the positions.",
    "Densities were fixed at ρ = 0.4 for these runs of the model.",
    "Without lack of generality, we can set δ = 1 in what follows.",
    "We average over at least 10 different realizations of the random networks.",
    "We set γ = .55 and a and b are set such that the step decreases.",
    "We used a batch size of 1 and using 10000 sweeps through the whole data set.",
    "Results are aver-",
    "aged over 50 runs of the sampler.",
    # Negative cases.
    "In this work we take n = 3 nodes initially and m = 4 later on.",
    "We use m = 3 for the first network and m = 4 for the second one.",
    "A rate between 0.1 and 1 works for every run we tried here.",
    "We sweep the decay over 3 values on a validation split.",
    "The model has 2.55 percent error on the test split here.",
    "Results are summarised in the next table of",
    "We trained 3 models, batch size of the network was tuned on a validation split.",
    "Weights lie between −1 and 1 for every layer of the model here.",
    "Rates between the values 0.1 and 1 were tried for every run.",
    "the appendix for all the seeds we used.",
]


def _pages() -> dict[int, Any]:
    spans = [
        ParsedSpan(text=line, bbox=[72, 100 + 14 * i, 500, 112 + 14 * i], size=10, font="F")
        for i, line in enumerate(LINES)
    ]
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text="\n".join(LINES), spans=spans,
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    return {1: build_page_index(page)}


def _label(path: str, value: Any, quote: str) -> Any:
    checked = _check(
        [_parameter(path, value, "STATED", {"quote": quote, "page": 1})], pages=_pages()
    )
    return _entry(checked, path)


@pytest.mark.parametrize(
    ("path", "value", "quote"),
    [
        # F1: a symbol bound by "=", including a chain of symbols.
        ("model.m0", 5, "using m0 = m = 5."),
        ("model.m", 5, "using m0 = m = 5."),
        ("model.speed_v", 0.03, "We used v = 0.03 in the simulations"),
        ("model.interaction_radius_r", 1, "We measure distances (r = 1) while"),
        ("simulation.density_rho", 0.4, "Densities were fixed at ρ = 0.4 for these runs"),
        ("model.recovery_rate_delta", 1, "we can set δ = 1 in what follows."),
        # F1 + F3: a Greek symbol with a leading-dot decimal.
        ("optimization.mog.gamma", 0.55, "We set γ = .55 and a and b are set"),
        # A': a binder after the name, the number before it.
        (
            "evaluation.network_realizations",
            10,
            "at least 10 different realizations of the random networks.",
        ),
        # F2: "sweeps" after a number is a count, not a search.
        ("simulation.mog.batch_size", 1, "a batch size of 1 and using 10000 sweeps through"),
        ("simulation.mog.sweeps", 10000, "a batch size of 1 and using 10000 sweeps through"),
        # F4: a quote that stops before its value is completed from the page.
        ("evaluation.logreg.runs", 50, "Results are aver-"),
    ],
)
def test_a_value_the_quote_binds_stays_stated(path: str, value: Any, quote: str) -> None:
    entry = _label(path, value, quote)
    assert entry.label is ProvenanceLabel.STATED, entry.rationale
    assert entry.value == float(value)


def test_between_at_a_sentence_end_does_not_clear_the_value() -> None:
    entry = _label("model.time_step", 1, "the time unit, ∆t = 1 was the time interval between")
    assert entry.value == 1.0
    assert "recommendation" not in (entry.rationale or "")


@pytest.mark.parametrize(
    ("path", "value", "quote", "reason"),
    [
        # Another symbol's value.
        ("model.m", 3, "we take n = 3 nodes initially and m = 4 later on.", "not tied"),
        # The same symbol bound to two values.
        ("model.m", 3, "We use m = 3 for the first network and m = 4", "not tied"),
        # Real advice and real searches stay advisory, and lose their value.
        ("optimization.rate", 0.1, "A rate between 0.1 and 1 works for every run", "search"),
        ("optimization.decay", 3, "We sweep the decay over 3 values", "search"),
        # A digit before the dot: 2.55 is not .55.
        ("optimization.gamma", 0.55, "The model has 2.55 percent error", "not in"),
        # A': an unrelated number before "<name> of", in another clause (review S4).
        (
            "optimization.batch_size",
            3,
            "We trained 3 models, batch size of the network",
            "not tied",
        ),
        # A completed sentence without the value stays ASSUMED.
        ("evaluation.runs", 50, "Results are summarised in the next table of", "not in"),
    ],
)
def test_what_the_quote_does_not_bind_is_assumed(
    path: str, value: Any, quote: str, reason: str
) -> None:
    entry = _label(path, value, quote)
    assert entry.label is ProvenanceLabel.ASSUMED
    assert reason in (entry.rationale or "")


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("γ = .55 and", [0.55]),
        ("(.5)", [0.5]),
        ("fig. 3.5 shows", [3.5]),
        ("2.55 percent", [2.55]),
        ("version 1.2.3", [1.2]),  # unchanged: the ".3" is never read on its own
    ],
)
def test_leading_dot_decimals(text: str, values: list[float]) -> None:
    assert [n.value for n in numbers_in(text)] == pytest.approx(values)


@pytest.mark.parametrize(
    ("path", "symbols"),
    [
        ("model.m0", ["m0"]),
        ("model.speed_v", ["v"]),
        ("simulation.density_rho", ["ρ"]),
        ("optimization.mog.gamma", ["γ"]),
        ("optimization.batch_size", []),
    ],
)
def test_symbols_come_from_the_path(path: str, symbols: list[str]) -> None:
    assert symbol_terms(path) == symbols


def test_a_completion_without_the_value_leaves_no_trace() -> None:
    """Review S3: completing every quote recorded evidence and a "completed by code" warning
    for sentences that never held the value."""
    checked = _check(
        [
            _parameter(
                "evaluation.runs",
                50,
                "STATED",
                {"quote": "Results are summarised in the next table of", "page": 1},
            )
        ],
        pages=_pages(),
    )
    assert not any("completed" in w for w in checked.warnings)
    assert len(checked.evidence) == 1


@pytest.mark.parametrize(
    ("text", "advisory"),
    [
        ("A rate between 0.1 and 1 works", True),
        ("Weights lie between \u22121 and 1 for every layer", True),  # Unicode minus (S5)
        ("Rates between the values 0.1 and 1 were used", True),  # words first (S5)
        ("batch sizes between 32, 64, 128 and 256", True),  # a list (S5)
        ("the time unit, \u2206t = 1 was the time interval between", False),
        ("using 10000 sweeps through the whole data set", False),
    ],
)
def test_advice_words_are_read_in_context(text: str, advisory: bool) -> None:
    assert (_ADVISORY.search(normalise(text)) is not None) is advisory
