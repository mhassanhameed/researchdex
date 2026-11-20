"""Stage 6 (CC7): a target the plan does not run is never judged against another experiment."""

from __future__ import annotations

from typing import Any

from app.compare.mapping import ExperimentData, RunData, Series, TargetData
from app.compare.policy import load_policy
from app.compare.verdicts import Context, Outcome
from app.studies.comparison import not_run_verdict


def _ctx(linked: frozenset[str]) -> tuple[Context, TargetData, TargetData]:
    cora = TargetData("cora", "scalar", "GCN accuracy on Cora", "accuracy %", "test", True, True)
    citeseer = TargetData(
        "citeseer", "scalar", "GCN accuracy on Citeseer", "accuracy %", "test", True, True
    )
    run = RunData("r", 0, {("accuracy", "test"): Series((0,), (81.0,))})
    experiment = ExperimentData("gcn_cora", {}, linked, (run,))
    return Context(load_policy(), [experiment], [cora, citeseer], None), cora, citeseer


def test_an_out_of_scope_target_is_not_run_even_with_a_single_experiment() -> None:
    ctx, cora, citeseer = _ctx(frozenset({"cora"}))
    not_run = {"citeseer": "T3: outside the approved scope"}
    verdict = not_run_verdict(citeseer, ctx, not_run)
    assert verdict is not None and verdict.outcome is Outcome.UNDETERMINED
    assert verdict.reason == "not run (the Coder's reason): T3: outside the approved scope"
    assert not verdict.run_ids
    assert not_run_verdict(cora, ctx, not_run) is None  # judged normally


def test_a_target_an_experiment_links_is_judged_even_if_also_listed_not_run() -> None:
    ctx, _, citeseer = _ctx(frozenset({"citeseer"}))
    assert not_run_verdict(citeseer, ctx, {"citeseer": "x: partly"}) is None


def test_a_target_the_owner_added_says_so_in_its_verdict() -> None:
    """Science audit M-6: who chose a target is part of its verdict's reason."""
    from collections import Counter

    from app.studies.comparison import _judge_all

    target = TargetData("t1", "scalar", "ResNet-20 test error", "error (%)", "test", True, True)
    facts: dict[str, Any] = {
        "paper_seeds": None, "not_run": {}, "evidence": {"t1": (7, None)}, "assumed_by_run": {},
        "fitted": [], "warnings": [], "added_targets": {"t1": "user"},
        "added_values": {"a.b": "user", "c.d": "user"},
    }  # fmt: skip
    loaded: Any = ([target], [], facts, [], [], Counter())
    _, verdicts, _, _ = _judge_all(loaded, load_policy(), None)
    assert verdicts[0].reason.endswith(
        "[evidence: p. 7] [target added by the owner from the paper; 2 ledger values added by "
        "the owner]"
    )


def test_an_operators_addition_is_never_presented_as_the_owners() -> None:
    """Stage 7 (U-S6-5 decision): an operator acting on the owner's account is named as such."""
    from collections import Counter

    from app.studies.comparison import _judge_all

    target = TargetData("t1", "scalar", "ResNet-20 test error", "error (%)", "test", True, True)
    facts: dict[str, Any] = {
        "paper_seeds": None, "not_run": {}, "evidence": {"t1": (7, None)}, "assumed_by_run": {},
        "fitted": [], "warnings": [], "added_targets": {"t1": "operator"},
        "added_values": {"a.b": "operator", "c.d": "user"},
    }  # fmt: skip
    loaded: Any = ([target], [], facts, [], [], Counter())
    _, verdicts, _, _ = _judge_all(loaded, load_policy(), None)
    reason = verdicts[0].reason
    assert (
        "[target added by the operator (an automation agent on the owner's account, not a "
        "person) from the paper; 1 ledger values added by the operator" in reason
    )
    assert "1 ledger values added by the owner]" in reason
    assert verdicts[0].stats["operator_values"] == ["a.b"]
    assert verdicts[0].stats["owner_values"] == ["c.d"]
