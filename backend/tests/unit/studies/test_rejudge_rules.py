"""What a re-judged Study says about itself, and which settings the report warns about."""

from __future__ import annotations

from app.compare.classify import Facts, StudyClass, classify
from app.compare.verdicts import Outcome, Verdict
from app.contracts.execution import ConfigDiff
from app.studies.comparison import (
    _never_read,
    _rank,
    _rejudged_note,
    caps_class,
    unrecorded_ledger_values,
)
from tests.unit.studies.test_inferred_cap import _row


def test_the_note_states_both_classes_and_the_changed_verdicts_itself() -> None:
    before, after = ("INCONCLUSIVE", "STRONG"), ("INCONCLUSIVE", "APPROXIMATE")
    same = _rejudged_note("a fix.", before, after, {"t": "x"}, {"t": "x"}, {"1.4"}, "1.5")
    assert "The class was INCONCLUSIVE, and STRONG within the approved scope." in same
    assert "It is now INCONCLUSIVE, and APPROXIMATE within the approved scope." in same
    assert "No single verdict changed" in same and same.endswith("Why: a fix.")
    moved = _rejudged_note("a fix.", before, after, {"t": "x"}, {"t": "y"}, {"1.3"}, "1.5")
    assert "Verdicts that changed: 1 from x to y" in moved


def test_a_better_class_ranks_higher() -> None:
    order = ["STRONG", "APPROXIMATE", "PARTIAL", "INCONCLUSIVE"]
    assert [_rank(c) for c in order] == sorted((_rank(c) for c in order), reverse=True)
    assert _rank(None) == _rank("INCONCLUSIVE")


def test_an_assumed_setting_no_code_reads_is_named() -> None:
    rows = [_row("optimization.lr", "ASSUMED", 0.1), _row("optimization.momentum", "STATED", 0.9)]
    assert _never_read({"unread": ["lr", "momentum"]}, rows, None) == ["optimization.lr"]
    assert _never_read({}, rows, None) == []


def test_resnet_20_is_approximate_not_strong() -> None:
    """The live Study of 15 Dec 2026, from its ledger row to its class."""
    path = "optimization.learning_rate.initial"
    found = unrecorded_ledger_values(
        {"params": {"initial": 0.1}}, set(), [_row(path, "ASSUMED", 0.1)], None
    )
    assert [type(d) for d in found] == [ConfigDiff] and caps_class(found[0], high=True)
    strict = Verdict("T", "scalar", True, Outcome.EQUIVALENT_STRICT, "d = -0.08", "1.5", {"n": 3})
    assert classify([strict], Facts(n_min=3)).study_class is StudyClass.STRONG
    capped = classify([strict], Facts(n_min=3, assumed={"T": [f"{path} = 0.1 (ASSUMED)"]}))
    assert capped.study_class is StudyClass.APPROXIMATE
