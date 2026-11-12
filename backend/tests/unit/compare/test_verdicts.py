"""The verdict engine: §5.2 outcomes, orderings, curves, and calibration by simulation."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.compare.mapping import ExperimentData, FigureLine, RunData, Series, TargetData
from app.compare.policy import load_policy
from app.compare.stats import SigmaSource
from app.compare.verdicts import (
    Context,
    Outcome,
    PaperSigma,
    equivalence,
    judge,
    scalar_test,
)

POLICY = load_policy()
KEY = ("final_test_accuracy", "test")


def _runs(values: list[float], prefix: str = "r") -> tuple[RunData, ...]:
    return tuple(
        RunData(f"{prefix}{i}", i, {KEY: Series((9.0,), (v,))}) for i, v in enumerate(values)
    )


def _experiment(key: str, width: int, values: list[float]) -> ExperimentData:
    return ExperimentData(key, {"hidden_units": width}, frozenset(), _runs(values, key))


def _scalar(description: str, value: float, std: float, tid: str = "T") -> TargetData:
    return TargetData(
        tid,
        "scalar",
        description,
        "test accuracy (percent)",
        "test",
        True,
        True,
        value=value,
        sigma={"kind": "reported", "value": std},
    )


@pytest.mark.parametrize(
    ("low", "high", "outcome"),
    [
        (-0.4, 0.4, Outcome.EQUIVALENT_STRICT),
        (-1.0, 1.4, Outcome.EQUIVALENT_APPROX),
        (-3.0, -1.6, Outcome.NOT_EQUIVALENT),
        (1.6, 3.0, Outcome.NOT_EQUIVALENT),
        (-2.0, 0.0, Outcome.UNDETERMINED),
    ],
)
def test_the_section_5_2_table(low: float, high: float, outcome: Outcome) -> None:
    assert equivalence(low, high, 0.5, 1.5) is outcome


def test_an_inflated_scalar_is_not_equivalent_with_its_numbers_in_the_reason() -> None:
    # CC5: reported 99.54 +/- 0.89, true about 94.5 (inflated by 5 points).
    target = _scalar("Final test accuracy with 8 hidden units", 99.54, 0.89)
    ctx = Context(
        POLICY,
        [_experiment("hidden_8", 8, [0.944, 0.951, 0.939, 0.948, 0.946])],
        [target],
        paper_seeds=3,
    )
    verdict = judge(target, ctx)
    assert verdict.outcome is Outcome.NOT_EQUIVALENT
    assert verdict.policy_version == POLICY.version and len(verdict.run_ids) == 5
    assert "CI [" in verdict.reason and "τ_approx = 1.5" in verdict.reason
    assert any("fraction → percent" in n for n in verdict.notes)


def test_one_seed_is_never_enough() -> None:
    target = _scalar("Final test accuracy with 8 hidden units", 95.0, 0.5)
    ctx = Context(POLICY, [_experiment("hidden_8", 8, [0.95])], [target], paper_seeds=3)
    assert judge(target, ctx).outcome is Outcome.UNDETERMINED


def test_an_ordering_takes_its_direction_from_the_papers_own_numbers() -> None:
    t8 = _scalar("Final test accuracy with 8 hidden units", 99.54, 0.89, "T3")
    t6 = _scalar("Final test accuracy with 6 hidden units", 96.48, 0.85, "T2")
    order = TargetData(
        "T1",
        "ordering",
        "8 hidden units more accurate than 6 hidden units",
        "test accuracy",
        "test",
        True,
        True,
    )
    experiments = [
        _experiment("hidden_6", 6, [0.912, 0.918, 0.909, 0.921, 0.915]),
        _experiment("hidden_8", 8, [0.944, 0.951, 0.939, 0.948, 0.946]),
    ]
    ctx = Context(POLICY, experiments, [t8, t6, order], paper_seeds=3)
    verdict = judge(order, ctx)
    assert verdict.outcome is Outcome.CONFIRMED
    assert "DERIVED from the paper's own values" in verdict.notes[0]
    swapped = Context(
        POLICY,
        [
            _experiment("hidden_6", 6, [0.944, 0.951, 0.939, 0.948, 0.946]),
            _experiment("hidden_8", 8, [0.912, 0.918, 0.909, 0.921, 0.915]),
        ],
        [t8, t6, order],
        paper_seeds=3,
    )
    assert judge(order, swapped).outcome is Outcome.CONTRADICTED


def test_qualitative_targets_are_not_testable() -> None:
    target = TargetData("Q", "qualitative", "instabilities", None, None, True, False)
    assert judge(target, Context(POLICY, [], [target], None)).outcome is Outcome.NOT_TESTABLE


def test_a_curve_that_tracks_the_figure_is_equivalent() -> None:
    xs = tuple(float(x) for x in range(10))
    paper = tuple(90.0 + x * 0.5 for x in xs)
    line = FigureLine("8 units", xs, paper, tuple(0.2 for _ in xs))
    runs = tuple(
        RunData(
            f"r{i}",
            i,
            {
                ("test_accuracy", "test"): Series(
                    xs, tuple((90.0 + x * 0.5 + 0.05 * (i - 2)) / 100 for x in xs)
                )
            },
        )
        for i in range(5)
    )
    experiment = ExperimentData("hidden_8", {"hidden_units": 8}, frozenset({"C"}), runs)
    target = TargetData(
        "C", "curve", "Test accuracy per epoch", "test accuracy", "test", False, True, lines=(line,)
    )
    verdict = judge(target, Context(POLICY, [experiment], [target], 3))
    assert verdict.outcome in {Outcome.EQUIVALENT_STRICT, Outcome.EQUIVALENT_APPROX}


@settings(max_examples=60, deadline=None)
@given(
    st.lists(st.floats(-5, 5, allow_nan=False), min_size=2, max_size=8),
    st.floats(0, 2),
)
def test_more_paper_uncertainty_never_makes_a_verdict_stronger(
    ours: list[float], sp: float
) -> None:
    rank = {
        Outcome.EQUIVALENT_STRICT: 0,
        Outcome.EQUIVALENT_APPROX: 1,
        Outcome.UNDETERMINED: 2,
        Outcome.NOT_EQUIVALENT: 2,
    }
    tight = PaperSigma(sp, SigmaSource.RESOLUTION, math.inf, None)
    loose = PaperSigma(sp + 1.0, SigmaSource.RESOLUTION, math.inf, None)
    a, _ = scalar_test(ours, 0.0, tight, 0.5, 1.5, 0.9)
    b, _ = scalar_test(ours, 0.0, loose, 0.5, 1.5, 0.9)
    if a in (Outcome.EQUIVALENT_STRICT, Outcome.EQUIVALENT_APPROX):
        assert rank[b] >= rank[a]


@pytest.mark.parametrize("n_p", [3, 5])
@pytest.mark.parametrize("seeds", [3, 5, 10])
def test_calibration_by_simulation_false_strong_at_most_5_percent(seeds: int, n_p: int) -> None:
    """DoD: with the true difference exactly at τ, a Strict verdict happens at most 5% of the
    time (and an equivalent one at most 5% at τ_approx). Both sides' noise is simulated."""
    rng = np.random.default_rng(4)
    strict, approx = 0.5, 1.5
    s_ours, s_paper = 0.8, 0.6
    trials = 4000
    for delta, allowed in (
        (strict, {Outcome.EQUIVALENT_STRICT}),
        (approx, {Outcome.EQUIVALENT_STRICT, Outcome.EQUIVALENT_APPROX}),
    ):
        hits = 0
        for _ in range(trials):
            ours = rng.normal(delta, s_ours, seeds)
            paper_runs = rng.normal(0.0, s_paper, n_p)
            paper = float(paper_runs.mean())
            sigma = PaperSigma(
                float(paper_runs.std(ddof=1)), SigmaSource.REPORTED_STD, n_p - 1, None
            )
            outcome, _ = scalar_test(list(ours), paper, sigma, strict, approx, 0.9)
            hits += outcome in allowed
        assert hits / trials <= 0.05, (seeds, n_p, delta, hits / trials)


def test_zero_based_epochs_are_aligned_to_a_one_based_figure() -> None:
    xs = tuple(float(x) for x in range(1, 11))
    line = FigureLine("8 units", xs, tuple(0.5 + 0.04 * x for x in xs), tuple(0.001 for _ in xs))
    runs = tuple(
        RunData(
            f"r{i}",
            i,
            {
                ("test_accuracy", "test"): Series(
                    tuple(float(x) for x in range(10)),
                    tuple(100 * (0.5 + 0.04 * (x + 1)) + 0.01 * (i - 2) for x in range(10)),
                )
            },
        )
        for i in range(5)
    )
    experiment = ExperimentData("hidden_8", {"hidden_units": 8}, frozenset({"C"}), runs)
    target = TargetData(
        "C", "curve", "Test accuracy per epoch", "test accuracy", "test", False, True, lines=(line,)
    )
    verdict = judge(target, Context(POLICY, [experiment], [target], 3))
    assert verdict.outcome in {Outcome.EQUIVALENT_STRICT, Outcome.EQUIVALENT_APPROX}
    assert any("shifted by +1" in n for n in verdict.notes)
    assert any("percent → fraction" in n for n in verdict.notes)


@pytest.mark.parametrize("seeds", [2, 3, 5, 10])
def test_an_ordering_with_no_true_difference_is_confirmed_at_most_5_percent(seeds: int) -> None:
    """Science audit: the bootstrap confirmed a non-existent order 10-16% of the time."""
    from app.compare.verdicts import ordering_confidence

    rng = np.random.default_rng(7)
    trials = 20_000
    confirmed = 0
    for _ in range(trials):
        p = ordering_confidence(rng.normal(0, 1, seeds), rng.normal(0, 1, seeds))
        confirmed += p is not None and p >= POLICY.confirm
    assert confirmed / trials <= 0.055, confirmed / trials  # 5% plus Monte Carlo noise


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("8 hidden units more accurate than 6 hidden units", ("hidden_8", "hidden_6")),
        ("6 units is worse than 8 units", ("hidden_8", "hidden_6")),
        ("8 > 6 units", ("hidden_8", "hidden_6")),
        ("6 units, and 8 units is better", None),  # no comparative between the two mentions
        ("8 units more accurate than 6, which is worse", ("hidden_8", "hidden_6")),
        ("compare 8 and 6 units", None),
        ("width 8 outperformed width 6 on test accuracy", ("hidden_8", "hidden_6")),
        ("6 units is outperformed by 8 units", ("hidden_8", "hidden_6")),
        ("8 units do not outperform 6 units", None),  # negated: never read as a claim
        ("8 units is not better than 6 units", None),
        ("8 units is no more accurate than 6 units", None),
        ("8 units aren't more accurate than 6", None),
    ],
)
def test_the_text_direction_needs_a_comparative_between_the_named_experiments(
    text: str, expected: tuple[str, str] | None
) -> None:
    from app.compare.verdicts import _text_direction

    experiments = [_experiment("hidden_6", 6, [0.9]), _experiment("hidden_8", 8, [0.9])]
    family, _ = POLICY.family("test accuracy")
    from app.compare.mapping import named_experiments

    pair = tuple(named_experiments(text, experiments))
    order, _ = _text_direction(text, pair, family, experiments) if len(pair) == 2 else (None, "")
    assert order == expected


def test_error_rates_are_lower_is_better() -> None:
    assert POLICY.family("test error (percent)")[0].higher_is_better is False
    assert POLICY.family("test accuracy")[0].higher_is_better is True


def test_a_missing_paper_uncertainty_is_undetermined_never_zero() -> None:
    target = TargetData(
        "T",
        "scalar",
        "x with 8 hidden units",
        "test accuracy",
        "test",
        True,
        True,
        value=95.0,
        sigma=None,
    )
    ctx = Context(POLICY, [_experiment("hidden_8", 8, [0.95, 0.951, 0.949])], [target], 3)
    verdict = judge(target, ctx)
    assert verdict.outcome is Outcome.UNDETERMINED and "no uncertainty" in verdict.reason


def test_percent_runs_against_a_fraction_paper_keep_point_margins() -> None:
    """Reviewer B1: after percent -> fraction, tau must be 0.005 (0.5 points), never 0.5."""
    target = TargetData(
        "T",
        "scalar",
        "x with 8 hidden units",
        "test accuracy",
        "test",
        True,
        True,
        value=0.95,
        sigma={"kind": "reported", "value": 0.002},
    )
    runs = _experiment("hidden_8", 8, [93.0, 93.1, 92.9, 93.05, 92.95])
    verdict = judge(target, Context(POLICY, [runs], [target], 3))
    assert verdict.stats["tau_strict"] == pytest.approx(0.005)
    assert verdict.stats["tau_approx"] == pytest.approx(0.015)
    # A 2-point gap is never equivalent (before the fix: strictly equivalent with tau 0.5).
    assert verdict.outcome not in {Outcome.EQUIVALENT_STRICT, Outcome.EQUIVALENT_APPROX}


def test_a_small_percent_value_is_read_as_percent_from_the_quote() -> None:
    """Reviewer M1: 0.8 (%) against run fractions near 0.008."""
    target = TargetData(
        "T",
        "scalar",
        "x with 8 hidden units",
        "test accuracy",
        "test",
        True,
        True,
        value=0.8,
        sigma={"kind": "reported", "value": 0.05},
        percent_quote=True,
    )
    runs = _experiment("hidden_8", 8, [0.0079, 0.0081, 0.008, 0.0082, 0.0078])
    verdict = judge(target, Context(POLICY, [runs], [target], 3))
    assert verdict.outcome is Outcome.EQUIVALENT_STRICT
    assert any("fraction → percent" in n for n in verdict.notes)


@pytest.mark.parametrize(
    ("paper", "runs", "expected"),
    [
        (0.5, [0.025, 0.0251, 0.0249, 0.0252, 0.0248], Outcome.NOT_EQUIVALENT),  # 2.5% vs 0.5%
        (7.0, [0.07, 0.0701, 0.0699, 0.07, 0.07], Outcome.EQUIVALENT_STRICT),  # the same 7%
    ],
)
def test_error_rates_are_converted_like_accuracy(
    paper: float, runs: list[float], expected: Outcome
) -> None:
    """Reviewer NB1: the error family lost its percent/fraction conversion in policy 1.1."""
    target = TargetData(
        "T",
        "scalar",
        "x with 8 hidden units",
        "test error (%)",
        "test",
        True,
        True,
        value=paper,
        sigma={"kind": "rounding", "value": 0.05},
    )
    run_set = tuple(
        RunData(f"r{i}", i, {("final_test_error", "test"): Series((9.0,), (v,))})
        for i, v in enumerate(runs)
    )
    experiment = ExperimentData("hidden_8", {"hidden_units": 8}, frozenset(), run_set)
    verdict = judge(target, Context(POLICY, [experiment], [target], 3))
    assert verdict.outcome is expected
    assert any("fraction → percent" in n for n in verdict.notes)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("width 6 test error exceeded width 8", ("hidden_8", "hidden_6")),  # higher error: worse
        ("width 6 error exceeds width 8", ("hidden_8", "hidden_6")),
        ("width 8 error is exceeded by width 6", ("hidden_8", "hidden_6")),
    ],
)
def test_size_verbs_follow_the_metric_direction(text: str, expected: tuple[str, str]) -> None:
    """Reviewer NM3: 'exceeded' is about size, not quality; for an error rate higher is worse."""
    from app.compare.mapping import named_experiments
    from app.compare.verdicts import _text_direction

    experiments = [_experiment("hidden_6", 6, [0.2]), _experiment("hidden_8", 8, [0.1])]
    family, _ = POLICY.family("test error")
    pair = tuple(named_experiments(text.replace("width ", ""), experiments))
    assert len(pair) == 2
    order, _ = _text_direction(text, (pair[0], pair[1]), family, experiments)
    assert order == expected
