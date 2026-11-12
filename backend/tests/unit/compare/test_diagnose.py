"""Diagnosis v1: health and metric-definition checks, sensitivity candidates."""

from __future__ import annotations

from app.compare.diagnose import FailedRun, Kind, Unstated, diagnose
from app.compare.mapping import ExperimentData, RunData, Series
from app.compare.verdicts import Outcome, Verdict


def _exp(loss: tuple[float, ...], acc: tuple[float, ...] = (0.5, 0.9, 0.8)) -> ExperimentData:
    run = RunData(
        "r0",
        0,
        {
            ("loss", "train"): Series((0, 1, 2), loss),
            ("test_accuracy", "test"): Series((0, 1, 2), acc),
            ("final_test_accuracy", "test"): Series((2,), (acc[-1],)),
        },
    )
    return ExperimentData("e", {}, frozenset(), (run,))


def _failing(converted: bool = True) -> Verdict:
    notes = ("unit conversion fraction → percent (code)",) if converted else ()
    return Verdict(
        "T",
        "scalar",
        True,
        Outcome.NOT_EQUIVALENT,
        "r",
        "1.0",
        {"ci": [-12, -8], "paper": 90.0, "mean": 80.0, "metric": "final_test_accuracy"},
        ("r0",),
        ("e",),
        notes,
    )


def test_divergence_and_a_flat_loss_are_reported() -> None:
    hyps = diagnose([], [_exp((1.0, float("nan"), 2.0))], [], [])
    assert any("NaN" in h.title for h in hyps)
    flat = diagnose([], [_exp((1.0, 1.2, 1.5))], [], [])
    assert any("did not decrease" in h.title and h.supporting_runs == ("r0",) for h in flat)


def test_failed_runs_are_counted_by_class() -> None:
    hyps = diagnose([], [], [FailedRun("x", "e", "timeout"), FailedRun("y", "e", "timeout")], [])
    assert any(h.title == "2 run(s) ended as timeout" for h in hyps)


def test_best_value_hypothesis_when_it_explains_the_gap() -> None:
    hyps = diagnose([_failing()], [_exp((1.0, 0.5, 0.2))], [], [])
    titles = [h.title for h in hyps if h.kind is Kind.METRIC_DEFINITION]
    assert any("best value" in t for t in titles) and any("units" in t for t in titles)


def test_sensitivity_candidates_only_when_a_primary_target_fails() -> None:
    unstated = [
        Unstated("model.init", "pytorch_default", "DEFAULTED", "low", "implementation choice"),
        Unstated("optimization.learning_rate", 0.001, "ASSUMED", "high", "assumed parameter"),
    ]
    hyps = [h for h in diagnose([_failing()], [], [], unstated) if h.kind is Kind.SENSITIVITY]
    assert [h.title.split(" =")[0] for h in hyps] == ["optimization.learning_rate", "model.init"]
    passing = Verdict("T", "scalar", True, Outcome.EQUIVALENT_STRICT, "r", "1.0")
    assert not [h for h in diagnose([passing], [], [], unstated) if h.kind is Kind.SENSITIVITY]
