"""Science audit M2: a primary target that rests on an INFERRED value is at most Approximate."""

from __future__ import annotations

from uuid import uuid4

from app.compare.classify import Facts, StudyClass, classify
from app.compare.verdicts import Outcome, Verdict
from app.contracts.execution import ConfigDiff
from app.db.models import Parameter
from app.studies.comparison import caps_class, unrecorded_ledger_values


def _diff(label: str, *, inferable: bool = False) -> ConfigDiff:
    return ConfigDiff(
        path="optimization.learning_rate", ledger_value=None, ledger_label="ASSUMED",
        run_value=8.2e-5, reason="r", run_label=label, inferable=inferable,
    )  # fmt: skip


def test_an_inferred_run_value_always_caps_the_class() -> None:
    assert caps_class(_diff("INFERRED"), high=False)
    assert caps_class(_diff("ASSUMED", inferable=True), high=False)
    assert not caps_class(_diff("STATED"), high=True)
    # A dataset prepared with another split than the paper's limits the class by itself.
    split = _diff("ASSUMED").model_copy(update={"setup_difference": True})
    assert caps_class(split, high=False)
    assert not caps_class(_diff("INFERRED_CANDIDATE"), high=False)  # validation runs only


def test_strictly_equivalent_on_an_inferred_value_is_approximate_not_strong() -> None:
    strict = Verdict("P", "scalar", True, Outcome.EQUIVALENT_STRICT, "d = 0.1", "1.2", {"n": 5})
    cap = "optimization.learning_rate = 8.2e-05 (INFERRED, validated on held-out targets)"
    result = classify([strict], Facts(n_min=3, assumed={"P": [cap]}))
    assert result.study_class is StudyClass.APPROXIMATE
    assert any("at most APPROXIMATE" in reason for reason in result.reasons)
    uncapped = classify([strict], Facts(n_min=3))
    assert uncapped.study_class is StudyClass.STRONG  # the cap, not anything else, decided it


def _row(path: str, label: str, value: object, impact: str = "high") -> Parameter:
    evidence = [uuid4()] if label == "STATED" else []
    return Parameter(
        path=path, label=label, value=value, impact=impact, inferable=False, alternatives=[],
        evidence_ids=evidence, confidence=None, rationale=None, default_source=None,
    )  # fmt: skip


def test_an_assumed_ledger_value_used_as_it_is_still_caps() -> None:
    """15 Dec 2026: ResNet-20 ran with the ledger's own ASSUMED learning rate 0.1 (high impact).
    It equals the ledger, so no config diff was stored, and the class came out STRONG."""
    rows = [
        _row("optimization.learning_rate.initial", "ASSUMED", 0.1),
        _row("optimization.optimizer", "STATED", "SGD"),
        _row("optimization.batch_size.cifar", "ASSUMED", 128.0, "medium"),
        _row("model.dropout", "ASSUMED", 0.5),  # never supplied to the run
    ]
    config = {"params": {"initial": 0.1, "optimizer": "SGD", "cifar": 128}}
    found = unrecorded_ledger_values(config, set(), rows, None)
    assert {d.path: d.run_value for d in found} == {
        "optimization.learning_rate.initial": 0.1,
        "optimization.batch_size.cifar": 128,
    }
    high = {p.path for p in rows if p.impact == "high"}
    assert [d.path for d in found if caps_class(d, high=d.path in high)] == [
        "optimization.learning_rate.initial"
    ]
    # A recorded difference speaks for itself (here the owner confirmed another value).
    confirmed = ConfigDiff(
        path="optimization.learning_rate.initial", ledger_value=0.1, ledger_label="ASSUMED",
        run_value=0.2, reason="r", run_label="USER_CONFIRMED",
    )  # fmt: skip
    again = unrecorded_ledger_values(config, {confirmed.path}, rows, None)
    assert [d.path for d in again] == ["optimization.batch_size.cifar"]
