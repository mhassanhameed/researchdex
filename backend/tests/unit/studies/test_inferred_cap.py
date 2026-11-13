"""Science audit M2: a primary target that rests on an INFERRED value is at most Approximate."""

from __future__ import annotations

from app.compare.classify import Facts, StudyClass, classify
from app.compare.verdicts import Outcome, Verdict
from app.contracts.execution import ConfigDiff
from app.studies.comparison import caps_class


def _diff(label: str, *, inferable: bool = False) -> ConfigDiff:
    return ConfigDiff(
        path="optimization.learning_rate", ledger_value=None, ledger_label="ASSUMED",
        run_value=8.2e-5, reason="r", run_label=label, inferable=inferable,
    )  # fmt: skip


def test_an_inferred_run_value_always_caps_the_class() -> None:
    assert caps_class(_diff("INFERRED"), high=False)
    assert caps_class(_diff("ASSUMED", inferable=True), high=False)
    assert not caps_class(_diff("STATED"), high=True)
    assert not caps_class(_diff("INFERRED_CANDIDATE"), high=False)  # validation runs only


def test_strictly_equivalent_on_an_inferred_value_is_approximate_not_strong() -> None:
    strict = Verdict("P", "scalar", True, Outcome.EQUIVALENT_STRICT, "d = 0.1", "1.2", {"n": 5})
    cap = "optimization.learning_rate = 8.2e-05 (INFERRED, validated on held-out targets)"
    result = classify([strict], Facts(n_min=3, assumed={"P": [cap]}))
    assert result.study_class is StudyClass.APPROXIMATE
    assert any("at most APPROXIMATE" in reason for reason in result.reasons)
    uncapped = classify([strict], Facts(n_min=3))
    assert uncapped.study_class is StudyClass.STRONG  # the cap, not anything else, decided it
