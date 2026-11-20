"""Stage 7 (U-S6-17): a declared stop gate is a hard check in code, not advice to a driver.

A gated Study's full runs never start before a post-pilot approval, and `decide_plan` refuses
that approval, before anything changes, when the gate fails on the measured facts."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from app.compute.fake import FakeBackend
from app.core.config import Settings
from app.core.errors import ConflictError
from app.db.models import ExperimentPlan, Run, Study
from app.studies.execution import FULL_FIDELITIES, decide_plan
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _approve,
    _billing,
    _get,
    _runs,
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]

MEASURED = "measured 5.8 s per unit over 8 of 164 units, plus 40 s start-up"


async def _gated_study_at_the_post_pilot_gate(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend, sha: str, max_usd: str
) -> tuple[UUID, UUID]:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha=sha)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.stop_gate = {"full_runs_max_usd": max_usd, "stage_reserve_usd": "0"}
        row.budget_usd = Decimal("100")  # the study budget is not what stops it here
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)  # the plan: pilots may run
    for _ in range(120):
        if (await _get(pipeline, study_id)).status != "EXECUTING":
            break
        await pipeline.advance(study_id)
    return study_id, owner


def _full(runs: list[Run]) -> list[Run]:
    return [r for r in runs if r.purpose != "pilot" and r.fidelity in FULL_FIDELITIES]


async def _plan(pipeline: Pipeline, study_id: UUID) -> ExperimentPlan:
    async with pipeline.sessions() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        plan = await session.scalar(
            select(ExperimentPlan)
            .where(ExperimentPlan.revision_id == study.current_revision_id)
            .order_by(ExperimentPlan.created_at.desc())
        )
    assert plan is not None
    return plan


async def _decide(pipeline: Pipeline, settings: Settings, study_id: UUID, owner: UUID) -> None:
    async with pipeline.sessions() as session:
        await decide_plan(
            session,
            pipeline.events,
            settings,
            owner_id=owner,
            study_id=study_id,
            approve=True,
            actor="test script",
            max_budget_usd=Decimal("1000"),
        )


async def _add_measured_pilots(pipeline: Pipeline, study_id: UUID) -> None:
    """cc1 is C0 and plans no pilots: add one DONE, measured pilot per gated experiment, and give
    each full entry a cost of $0.10 per run (the fake planner priced them before billing)."""
    plan = await _plan(pipeline, study_id)
    async with pipeline.sessions.begin() as session:
        row = await session.get(ExperimentPlan, plan.id)
        assert row is not None
        row.entries = [{**e, "est_cost_usd": "0.10"} for e in row.entries]
        experiments = {
            e["key"].split(":", 1)[0] for e in row.entries if e["fidelity"] in FULL_FIDELITIES
        }
        for experiment in sorted(experiments):
            session.add(
                Run(
                    study_id=study_id, revision_id=row.revision_id, plan_id=row.id,
                    entry_key=f"{experiment}:L1:pilot", purpose="pilot", fidelity="L1",
                    status="DONE", progress={"projection": MEASURED},
                )
            )  # fmt: skip


async def test_full_runs_wait_for_a_post_pilot_approval_even_when_the_gate_passes(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _gated_study_at_the_post_pilot_gate(
        pipeline, settings, backend, "g1" * 32, max_usd="1000"
    )
    study = await _get(pipeline, study_id)
    runs = await _runs(pipeline, study_id)
    assert study.status == "AWAITING_APPROVAL"
    assert _full(runs) and all(r.status == "PLANNED" for r in _full(runs))  # none submitted
    plan = await _plan(pipeline, study_id)
    assert plan.stop_gate_state is not None and plan.stop_gate_state["state"] == "pending"
    # No pilot measured anything (cc1 plans none): the gate refuses, whoever approves.
    with pytest.raises(ConflictError, match="stop gate failed: no pilot"):
        await _decide(pipeline, settings, study_id, owner)
    after = await _get(pipeline, study_id)
    assert after.status == "AWAITING_APPROVAL" and after.budget_usd == study.budget_usd
    assert (await _plan(pipeline, study_id)).approval_state == "pending"
    # Once a pilot measured the throughput (and the cost is under the gate) it may pass.
    await _add_measured_pilots(pipeline, study_id)
    await _decide(pipeline, settings, study_id, owner)
    plan = await _plan(pipeline, study_id)
    assert plan.stop_gate_state is not None and plan.stop_gate_state["state"] == "passed"
    assert plan.stop_gate_state["approved_by"] == "test script"
    for _ in range(120):
        if (await _get(pipeline, study_id)).status not in {"EXECUTING", "COMPARING"}:
            break
        await pipeline.advance(study_id)
    assert all(r.status != "PLANNED" for r in _full(await _runs(pipeline, study_id)))


async def test_a_gate_measured_over_its_limit_refuses_every_approval(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _gated_study_at_the_post_pilot_gate(
        pipeline, settings, backend, "g2" * 32, max_usd="0"
    )
    await _add_measured_pilots(pipeline, study_id)
    with pytest.raises(ConflictError, match=r"over the gate.s \$0\.00"):
        await _decide(pipeline, settings, study_id, owner)
    with pytest.raises(ConflictError, match="stop gate"):
        await _approve(pipeline, settings, study_id, owner)  # the owner in person too
    assert all(r.status == "PLANNED" for r in _full(await _runs(pipeline, study_id)))
    assert (await _get(pipeline, study_id)).status == "AWAITING_APPROVAL"


async def test_a_study_without_a_gate_runs_as_before(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="g3" * 32)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.budget_usd = Decimal("100")
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    for _ in range(200):
        if (await _get(pipeline, study_id)).status not in {"EXECUTING", "COMPARING", "DIAGNOSING"}:
            break
        await pipeline.advance(study_id)
    assert (await _get(pipeline, study_id)).execution_complete
    assert (await _plan(pipeline, study_id)).stop_gate_state is None
