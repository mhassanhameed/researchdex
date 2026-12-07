"""A Study's usage and cost, read from the existing records (UI overhaul Phase 6).

Read-only: model calls (`model_calls`, by step), runs (their recorded cost), the Study's budget,
and the current plan's estimate against what its runs cost. Nothing here changes a budget, a
gate or a quota.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.execution import (
    ComputeUsageOut,
    CostBasis,
    Fidelity,
    LlmUsageOut,
    RunPurpose,
    RunStatus,
    UsageOut,
)
from app.core.errors import NotFoundError
from app.db.models import ExperimentPlan, ModelCall, Run, Study


async def load_usage(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> UsageOut:
    study = await session.get(Study, study_id)
    if study is None or study.owner_id != owner_id or study.is_fake or study.delete_requested_at:
        raise NotFoundError("study not found")
    llm_rows = (
        await session.execute(
            select(
                ModelCall.purpose,
                func.count(),
                func.sum(case((ModelCall.cached, 1), else_=0)),
                func.coalesce(func.sum(ModelCall.input_tokens), 0),
                func.coalesce(func.sum(ModelCall.output_tokens), 0),
                func.coalesce(func.sum(ModelCall.cost_usd), 0),
            )
            .where(ModelCall.study_id == study.id)
            .group_by(ModelCall.purpose)
            .order_by(ModelCall.purpose)
        )
    ).all()
    llm = [
        LlmUsageOut(
            purpose=str(purpose),
            calls=int(calls),
            replayed_calls=int(replayed or 0),
            input_tokens=int(tokens_in),
            output_tokens=int(tokens_out),
            cost_usd=Decimal(cost),
        )
        for purpose, calls, replayed, tokens_in, tokens_out, cost in llm_rows
    ]
    runs = (
        await session.scalars(
            select(Run).where(Run.study_id == study.id).order_by(Run.created_at, Run.seed)
        )
    ).all()
    compute = [
        ComputeUsageOut(
            run_id=r.id,
            entry_key=r.entry_key,
            purpose=RunPurpose(r.purpose),
            fidelity=Fidelity(r.fidelity) if r.fidelity else None,
            seed=r.seed,
            status=RunStatus(r.status),
            cost_usd=r.cost_usd,
            est_cost_usd=r.est_cost_usd,
            cost_basis=CostBasis(r.cost_basis),
        )
        for r in runs
    ]
    plan = None
    if study.current_revision_id is not None:
        plan = await session.scalar(
            select(ExperimentPlan)
            .where(
                ExperimentPlan.revision_id == study.current_revision_id,
                ExperimentPlan.inference_study_id.is_(None),
                ExperimentPlan.lab.is_(False),
            )
            .order_by(ExperimentPlan.created_at.desc())
            .limit(1)
        )
    plan_actual = (
        sum((r.cost_usd for r in runs if r.plan_id == plan.id), Decimal(0)) if plan else None
    )
    return UsageOut(
        budget_usd=study.budget_usd,
        spent_usd=study.spent_usd,
        remaining_usd=max(Decimal(0), study.budget_usd - study.spent_usd),
        llm=llm,
        llm_cost_usd=sum((row.cost_usd for row in llm), Decimal(0)),
        compute=compute,
        compute_cost_usd=sum((row.cost_usd for row in compute), Decimal(0)),
        plan_estimate_usd=plan.est_cost_usd if plan else None,
        plan_actual_usd=plan_actual,
    )
