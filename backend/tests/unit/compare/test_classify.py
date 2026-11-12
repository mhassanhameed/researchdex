"""Study classification (§5.4 precedence, ADR 0011) and the CC5 answer key."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app.compare.classify import Facts, StudyClass, classify
from app.compare.mapping import ExperimentData, RunData, Series, TargetData
from app.compare.policy import load_policy
from app.compare.verdicts import Context, Outcome, Verdict, judge

KEY = Path(__file__).parents[4] / "eval" / "synthpapers" / "out" / "cc5_fabricated.answer_key.json"
FACTS = Facts(n_min=3)


def _v(tid: str, outcome: Outcome, primary: bool = True, n: int = 5) -> Verdict:
    return Verdict(tid, "scalar", primary, outcome, f"{tid} reason", "1.0", {"n": n})


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        ([Outcome.EQUIVALENT_STRICT, Outcome.CONFIRMED], StudyClass.STRONG),
        ([Outcome.EQUIVALENT_STRICT, Outcome.EQUIVALENT_APPROX], StudyClass.APPROXIMATE),
        ([Outcome.EQUIVALENT_STRICT, Outcome.NOT_EQUIVALENT], StudyClass.PARTIAL),
        ([Outcome.CONFIRMED, Outcome.PARTIAL], StudyClass.PARTIAL),
        ([Outcome.NOT_EQUIVALENT, Outcome.UNDETERMINED], StudyClass.FAILED),
        ([Outcome.CONTRADICTED], StudyClass.FAILED),
        ([Outcome.EQUIVALENT_STRICT, Outcome.UNDETERMINED], StudyClass.INCONCLUSIVE),
    ],
)
def test_the_precedence_table(outcomes: list[Outcome], expected: StudyClass) -> None:
    verdicts = [_v(f"T{i}", o) for i, o in enumerate(outcomes)]
    result = classify(verdicts, FACTS)
    assert result.study_class is expected
    assert result.reasons[0].startswith(expected.value)


def test_non_primary_targets_never_decide() -> None:
    verdicts = [_v("P", Outcome.EQUIVALENT_STRICT), _v("S", Outcome.NOT_EQUIVALENT, primary=False)]
    assert classify(verdicts, FACTS).study_class is StudyClass.STRONG


def test_too_few_seeds_or_an_assumed_value_caps_at_approximate() -> None:
    few = classify([_v("P", Outcome.EQUIVALENT_STRICT, n=2)], FACTS)
    assert few.study_class is StudyClass.APPROXIMATE and "fewer than 3 seeds" in few.reasons[0]
    capped = classify(
        [_v("P", Outcome.EQUIVALENT_STRICT)],
        Facts(n_min=3, assumed={"P": ["optimization.learning_rate = 0.001 (ASSUMED)"]}),
    )
    assert capped.study_class is StudyClass.APPROXIMATE
    assert any("learning_rate" in r for r in capped.reasons)


def test_fitted_targets_alone_are_inconclusive() -> None:
    result = classify([_v("P", Outcome.EQUIVALENT_STRICT)], Facts(n_min=3, fitted=frozenset({"P"})))
    assert result.study_class is StudyClass.INCONCLUSIVE and "fitted only" in result.reasons[0]


def test_blocked_names_what_blocks_it() -> None:
    result = classify([], Facts(n_min=3, blocked={"T1": "model.beta: inferable, not stated"}))
    assert result.study_class is StudyClass.BLOCKED
    assert any("model.beta" in r for r in result.reasons)
    partly = classify(
        [_v("T1", Outcome.EQUIVALENT_STRICT)],
        Facts(n_min=3, blocked={"T2": "data unavailable"}),
    )
    assert partly.study_class is StudyClass.INCONCLUSIVE
    assert any("data unavailable" in r for r in partly.reasons)


def test_a_warning_never_changes_the_class() -> None:
    verdicts = [_v("P", Outcome.EQUIVALENT_STRICT)]
    warned = classify(verdicts, Facts(n_min=3, warnings=("figure and table disagree",)))
    assert warned.study_class is StudyClass.STRONG and warned.warnings


def test_cc5_fabricated_matches_its_answer_key() -> None:
    """Simulated from the answer key's true accuracies and seed spreads (5 seeds, fixed RNG)."""
    key = json.loads(KEY.read_text())
    rng = np.random.default_rng(11)
    seed_std = key["power"]["seed_std_pp"]

    def experiment(width: int) -> ExperimentData:
        true = key["true_accuracy"][str(width)]
        values = rng.normal(true, seed_std[str(width)], 5) / 100
        runs = tuple(
            RunData(f"w{width}s{i}", i, {("final_test_accuracy", "test"): Series((9,), (v,))})
            for i, v in enumerate(values)
        )
        return ExperimentData(f"hidden_{width}", {"hidden_units": width}, frozenset(), runs)

    targets = [
        TargetData(
            f"S{w}",
            "scalar",
            f"Final test accuracy with {w} hidden units",
            "test accuracy (percent)",
            "test",
            True,
            True,
            value=key["reported_accuracy"][str(w)],
            sigma={"kind": "reported", "value": seed_std[str(w)]},
        )
        for w in (8, 6)
    ] + [
        TargetData(
            "O",
            "ordering",
            "8 hidden units more accurate than 6 hidden units",
            "test accuracy",
            "test",
            True,
            True,
        )
    ]
    ctx = Context(load_policy(), [experiment(6), experiment(8)], targets, paper_seeds=3)
    verdicts = [judge(t, ctx) for t in targets]
    by_id = {v.target_id: v.outcome for v in verdicts}
    assert by_id == {
        "S8": Outcome.NOT_EQUIVALENT,
        "S6": Outcome.NOT_EQUIVALENT,
        "O": Outcome.CONFIRMED,
    }
    result = classify(verdicts, Facts(n_min=3))
    assert result.study_class.value.lower() == key["expected"]["study_class"]
    assert any("test accuracy" in r for r in result.reasons)


def test_a_verdict_without_a_seed_count_never_supports_strong() -> None:
    ordering = Verdict("O", "ordering", True, Outcome.CONFIRMED, "o", "1.1", {})
    assert classify([ordering], FACTS).study_class is StudyClass.APPROXIMATE


def test_a_partial_primary_curve_makes_the_study_partial() -> None:
    curve = Verdict("C", "curve", True, Outcome.PARTIAL, "c", "1.1", {"n": 5})
    assert classify([curve], FACTS).study_class is StudyClass.PARTIAL


def test_an_unconfirmed_raster_curve_never_supports_strong() -> None:
    curve = Verdict("C", "curve", True, Outcome.EQUIVALENT_STRICT, "c", "1.1", {"n": 5})
    result = classify([curve], Facts(n_min=3, raster=frozenset({"C"})))
    assert result.study_class is StudyClass.APPROXIMATE
    assert any("raster" in r for r in result.reasons)


def test_the_three_outcome_lists_agree() -> None:
    from app.contracts.comparison import VerdictOutcome
    from app.db.models import VERDICT_OUTCOMES

    assert {o.value for o in Outcome} == {o.value for o in VerdictOutcome} == set(VERDICT_OUTCOMES)
