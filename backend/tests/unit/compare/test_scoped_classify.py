"""Verdict policy 1.3: the class within a scope approved before results (Stage 7)."""

from __future__ import annotations

from app.compare.classify import Facts, Scope, StudyClass, classify, classify_within_scope
from app.compare.verdicts import Outcome, Verdict


def _v(tid: str, outcome: Outcome, primary: bool = True, n: int = 3) -> Verdict:
    return Verdict(tid, "scalar", primary, outcome, f"{tid} reason", "1.3", {"n": n})


# CC4 in Stage 6: the in-scope ResNet-20 row passed approximately; ImageNet, ResNet-110 and the
# trend were primary, outside the scope and not run (undetermined).
CC4 = [
    _v("resnet20", Outcome.EQUIVALENT_APPROX),
    _v("imagenet", Outcome.UNDETERMINED),
    _v("resnet110", Outcome.UNDETERMINED),
    _v("trend", Outcome.UNDETERMINED),
]
SCOPE = Scope("Table 6, ResNet-20 only", frozenset({"resnet20"}), ("scope approved before runs",))


def test_cc4_is_inconclusive_for_the_paper_and_approximate_within_the_scope() -> None:
    whole = classify(CC4, Facts(n_min=3))
    scoped = classify_within_scope(CC4, Facts(n_min=3), SCOPE)
    assert whole.study_class is StudyClass.INCONCLUSIVE  # the whole-paper class is unchanged
    assert scoped.classification.study_class is StudyClass.APPROXIMATE
    assert scoped.label == "APPROXIMATE within approved scope"
    assert [v.target_id for v in scoped.excluded] == ["imagenet", "resnet110", "trend"]
    reasons = scoped.classification.reasons
    assert reasons[0].endswith("(within approved scope)")
    assert "scope approved before runs" in reasons
    assert "excluded (outside the approved scope): [undetermined] primary imagenet" in reasons


def test_an_in_scope_target_counts_as_primary_even_if_the_extractor_did_not_mark_it() -> None:
    verdicts = [_v("resnet20", Outcome.EQUIVALENT_STRICT, primary=False), *CC4[1:]]
    scoped = classify_within_scope(verdicts, Facts(n_min=3), SCOPE)
    assert scoped.classification.study_class is StudyClass.STRONG


def test_a_failing_in_scope_target_still_fails_within_the_scope() -> None:
    verdicts = [_v("resnet20", Outcome.NOT_EQUIVALENT), *CC4[1:]]
    scoped = classify_within_scope(verdicts, Facts(n_min=3), SCOPE)
    assert scoped.classification.study_class is StudyClass.FAILED


def test_an_excluded_failure_is_listed_never_hidden() -> None:
    verdicts = [CC4[0], _v("imagenet", Outcome.NOT_EQUIVALENT)]
    scoped = classify_within_scope(verdicts, Facts(n_min=3), SCOPE)
    assert scoped.classification.study_class is StudyClass.APPROXIMATE
    assert any("[not_equivalent] primary imagenet" in r for r in scoped.classification.reasons)


def test_caps_still_apply_within_the_scope() -> None:
    facts = Facts(n_min=3, assumed={"resnet20": ["optimization.lr = 0.1 (ASSUMED)"]})
    strict = [_v("resnet20", Outcome.EQUIVALENT_STRICT)]
    scoped = classify_within_scope(strict, facts, SCOPE)
    assert scoped.classification.study_class is StudyClass.APPROXIMATE
    few = classify_within_scope([_v("resnet20", Outcome.EQUIVALENT_STRICT, n=2)], Facts(3), SCOPE)
    assert few.classification.study_class is StudyClass.APPROXIMATE


def test_a_blocked_target_outside_the_scope_does_not_block_and_inside_it_does() -> None:
    facts = Facts(n_min=3, blocked={"imagenet": "outside the scope", "resnet20": "no GPU"})
    scoped = classify_within_scope([_v("imagenet", Outcome.UNDETERMINED)], facts, SCOPE)
    assert scoped.classification.study_class is StudyClass.BLOCKED


def test_a_scope_whose_targets_were_never_judged_is_inconclusive() -> None:
    scoped = classify_within_scope(CC4[1:], Facts(n_min=3), SCOPE)
    assert scoped.classification.study_class is StudyClass.INCONCLUSIVE
