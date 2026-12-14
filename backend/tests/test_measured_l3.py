"""Dec 2026: measure, don't block. A C4 experiment's L1 pilot measures the full run; the L3
runs go ahead when the projection fits one sandbox's limit and the budget (the L2 fallback is
then cancelled), and are cancelled with the measured basis when it does not."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select

from app.compute.planner import CPU_HARDWARE, MEASURED_L3, gpu_hardware
from app.contracts.execution import Fidelity, Hardware, PlanEntry, RunPurpose
from app.core.config import Settings
from app.db.models import ExperimentPlan, Run, Study
from app.studies.execution import _correct_estimates
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]


def _entry(key: str, fidelity: Fidelity, purpose: RunPurpose, hardware: Hardware) -> Any:
    return PlanEntry(
        key=key, experiment="resnet20", params={}, fidelity=fidelity, purpose=purpose,
        seeds=[0, 1, 2], hardware=hardware, timeout_s=7200, est_seconds_per_run=3600,
        est_cost_usd=Decimal("1"),
    ).model_dump(mode="json")  # fmt: skip


async def _measure(
    pipeline: Pipeline, sha: str, seconds_per_epoch: float, *, with_l2: bool = True
) -> dict[str, Run]:
    study_id, _owner = await _study(pipeline, "cc1_mlp", sha=sha)
    await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        existing = await session.scalar(
            select(ExperimentPlan).join(Run, isouter=True).where(Run.study_id == study_id)
        ) or await session.scalar(select(ExperimentPlan).order_by(ExperimentPlan.created_at.desc()))
    assert existing is not None
    t0 = datetime.now(UTC) - timedelta(minutes=10)
    progress = {
        "total": 182,
        "first": {"done": 1, "at": (t0 + timedelta(seconds=60)).isoformat()},
        "last": {
            "done": 5,
            "at": (t0 + timedelta(seconds=60 + 4 * seconds_per_epoch)).isoformat(),
        },
    }
    l4 = gpu_hardware("L4")
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        study.budget_usd = Decimal("5.00")
        plan = ExperimentPlan(
            revision_id=existing.revision_id,
            entries=[
                _entry("resnet20:L1:pilot:L4", Fidelity.L1, RunPurpose.PILOT, l4),
                _entry("resnet20:L1:pilot:cpu", Fidelity.L1, RunPurpose.PILOT, CPU_HARDWARE),
                _entry("resnet20:L3:reproduce", Fidelity.L3, RunPurpose.REPRODUCE, l4),
                *(
                    [_entry("resnet20:L2:reproduce", Fidelity.L2, RunPurpose.REPRODUCE, l4)]
                    if with_l2
                    else []
                ),
            ],
            approval_reasons=[
                {"kind": "reason", "text": MEASURED_L3.format(experiments="resnet20")}
            ],
        )
        session.add(plan)
        await session.flush()
        common = {"revision_id": existing.revision_id, "plan_id": plan.id, "study_id": study_id}
        gpu_pilot = Run(**common, entry_key="resnet20:L1:pilot:L4", purpose="pilot",
                        fidelity="L1", status="DONE", started_at=t0, progress=progress)  # fmt: skip
        cpu_pilot = Run(**common, entry_key="resnet20:L1:pilot:cpu", purpose="pilot",
                        fidelity="L1", status="FAILED", started_at=t0)  # fmt: skip
        rows = {"pilot": gpu_pilot, "cpu": cpu_pilot}
        for fidelity in ("L3", "L2") if with_l2 else ("L3",):
            for seed in (0, 1, 2):
                rows[f"{fidelity}:{seed}"] = Run(
                    **common, entry_key=f"resnet20:{fidelity}:reproduce", purpose="reproduce",
                    fidelity=fidelity, seed=seed, status="PLANNED", config={},
                )  # fmt: skip
        session.add_all(list(rows.values()))
        await session.flush()
        await _correct_estimates(session, gpu_pilot, 300.0, bills=True)
    async with pipeline.sessions() as session:
        fresh = {k: await session.get(Run, r.id) for k, r in rows.items()}
        stored = await session.get(ExperimentPlan, plan.id)
    assert stored is not None
    fresh["plan"] = stored  # type: ignore[assignment]
    return fresh  # type: ignore[return-value]


async def test_a_measured_full_run_that_fits_runs_at_l3_and_the_fallback_is_cancelled(
    pipeline: Pipeline, settings: Settings
) -> None:
    rows = await _measure(pipeline, "71" * 32, seconds_per_epoch=7.0)  # ~21 min a run
    l3 = [rows[f"L3:{s}"] for s in (0, 1, 2)]
    l2 = [rows[f"L2:{s}"] for s in (0, 1, 2)]
    assert all(r.status == "PLANNED" for r in l3)
    assert all(r.status == "CANCELLED" and "not needed" in (r.failure_detail or "") for r in l2)
    plan: ExperimentPlan = rows["plan"]  # type: ignore[assignment]
    l3_entry = PlanEntry.model_validate(plan.entries[2])
    assert l3_entry.timeout_s == 3600  # 2.5 x ~21 min, at least one hour (was 1.5 x)
    assert l3_entry.pilot_note and "measured L3 fits" in l3_entry.pilot_note
    assert "worst case" in l3_entry.pilot_note
    # The fallback keeps its own formula estimate.
    assert PlanEntry.model_validate(plan.entries[3]).est_seconds_per_run == 3600


async def test_a_measured_full_run_that_does_not_fit_is_cancelled_with_the_basis(
    pipeline: Pipeline, settings: Settings
) -> None:
    rows = await _measure(pipeline, "72" * 32, seconds_per_epoch=40.0)  # ~2 h a run
    l3 = [rows[f"L3:{s}"] for s in (0, 1, 2)]
    l2 = [rows[f"L2:{s}"] for s in (0, 1, 2)]
    assert all(r.status == "CANCELLED" for r in l3)
    assert all("does not fit" in (r.failure_detail or "") for r in l3)
    assert all("2 h limit" in (r.failure_detail or "") for r in l3)
    assert all(r.status == "PLANNED" for r in l2)


async def test_a_measured_full_run_that_does_not_fit_and_has_no_reduction_is_blocked(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Review, Dec 2026: with no declared L2, the plan says the experiment ran nothing."""
    rows = await _measure(pipeline, "73" * 32, seconds_per_epoch=40.0, with_l2=False)
    l3 = [rows[f"L3:{s}"] for s in (0, 1, 2)]
    assert all(r.status == "CANCELLED" for r in l3)
    assert all("Blocked (hardware): no reduction declared" in (r.failure_detail or "") for r in l3)
    plan: ExperimentPlan = rows["plan"]  # type: ignore[assignment]
    blocked = [n for n in plan.not_run if n["subject"] == "resnet20 at full length (L3)"]
    assert len(blocked) == 1
    assert blocked[0]["reason"].startswith("Blocked (hardware): measured L3 does not fit")
