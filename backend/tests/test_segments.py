"""Stage 6: long runs are segmented. A preempted (or time-limited) full run resumes in a new
sandbox from its last checkpoint and ends with exactly the metrics of one uninterrupted run;
each segment is charged on its own; a full run that stops at its time limit is never DONE."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from app.compute.fake import FakeBackend, Outcome, Script
from app.compute.planner import time_budget
from app.contracts.execution import Fidelity, Hardware, PlanEntry, RunPurpose
from app.core.config import Settings
from app.db.models import (
    ComputeLedgerEntry,
    EventRecord,
    ExperimentPlan,
    MetricSeries,
    Run,
)
from app.studies.execution import _correct_estimates, _projected_full_s
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _approve,
    _billing,
    _drive,
    _runs,
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]


def _expected_loss(seed: int, steps: int = 10) -> list[float]:
    return [2.0 * math.exp(-0.3 * s) + 0.01 * (seed % 7) for s in range(steps)]


async def _series(pipeline: Pipeline, run_id: UUID) -> dict[str, MetricSeries]:
    async with pipeline.sessions() as session:
        rows = (
            await session.scalars(select(MetricSeries).where(MetricSeries.run_id == run_id))
        ).all()
    return {r.name: r for r in rows}


async def _segmented(pipeline: Pipeline) -> list[Run]:
    async with pipeline.sessions() as session:
        return list((await session.scalars(select(Run).where(Run.segment > 0))).all())


async def test_a_preempted_run_resumes_and_ends_with_the_uninterrupted_metrics(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="61" * 32)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    backend.queue(Script(outcome=Outcome.PREEMPTED, checkpoints=True, stop_at=4, wall_s=40.0))
    await _approve(pipeline, settings, study_id, owner, overrides=None)
    study = await _drive(pipeline, study_id, ticks=120)
    assert study.execution_complete, study.failure_reason
    [run] = await _segmented(pipeline)
    assert run.status == "DONE" and run.segment == 1 and run.checkpoint is None
    assert run.segments[0]["ended"] == "preempted" and run.segments[0]["checkpoint"] == 4
    loss = (await _series(pipeline, run.id))["loss"]
    # Step 4 was logged after checkpoint 4 by the lost sandbox: dropped, then logged again once.
    assert loss.steps == [float(s) for s in range(10)]
    assert loss.values == pytest.approx(_expected_loss(run.seed or 0))
    async with pipeline.sessions() as session:
        ledger = (
            await session.scalars(
                select(ComputeLedgerEntry).where(ComputeLedgerEntry.run_id == run.id)
            )
        ).all()
        resumed = (
            await session.scalars(select(EventRecord).where(EventRecord.type == "run.resumed"))
        ).all()
    assert sorted(e.detail["segment"] for e in ledger) == [0, 1]  # each sandbox charged once
    assert sum(Decimal(e.usd) for e in ledger) == Decimal(run.cost_usd) > 0
    assert len(resumed) == 1 and resumed[0].payload["reason"] == "preempted"
    assert len(backend.submitted) >= 11  # 10 runs + the resumed segment
    keys = [s.key for s in backend.submitted]
    assert f"{run.id}-s1" in keys and keys.count(str(run.id)) == 1


async def test_a_full_run_that_stops_at_its_time_limit_is_never_done(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Before Stage 6 an end record with status "stopped" (exit 0) was recorded DONE."""
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="62" * 32)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.STOPPED, stop_at=3))
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=120)
    stopped = [r for r in await _runs(pipeline, study_id) if r.failure_class == "timeout"]
    assert len(stopped) == 1 and stopped[0].status == "FAILED"
    assert "no checkpoint to resume from" in (stopped[0].failure_detail or "")


async def test_a_run_that_stops_with_a_checkpoint_goes_on_in_a_new_segment(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="63" * 32)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.STOPPED, checkpoints=True, stop_at=6))
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=120)
    [run] = await _segmented(pipeline)
    assert run.status == "DONE" and run.segments[0]["ended"] == "time_limit"
    loss = (await _series(pipeline, run.id))["loss"]
    assert loss.values == pytest.approx(_expected_loss(run.seed or 0))


async def test_a_forced_preemption_kills_the_sandbox_and_the_run_resumes(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="64" * 32)
    await pipeline.advance(study_id)
    first = len(backend.submitted)  # the L0 smoke runs of code generation came before
    backend.queue(Script(outcome=Outcome.SUCCESS, checkpoints=True, polls=6))
    await _approve(pipeline, settings, study_id, owner)
    assert pipeline.execution is not None
    target = None
    for _ in range(40):
        await pipeline.advance(study_id)
        scripted = {s.run_id for s in backend.submitted[first : first + 1]}  # got the script
        running = [
            r
            for r in await _runs(pipeline, study_id)
            if r.status == "RUNNING" and r.checkpoint and str(r.id) in scripted
        ]
        if running:
            target = running[0]
            break
    assert target is not None, "the scripted run never reached a checkpoint"
    assert await pipeline.execution.force_preemption(target.id)
    await _drive(pipeline, study_id, ticks=160)
    async with pipeline.sessions() as session:
        run = await session.get(Run, target.id)
    assert run is not None and run.status == "DONE" and run.segment == 1
    assert run.segments[0]["ended"] == "preempted"
    loss = (await _series(pipeline, run.id))["loss"]
    assert loss.steps == [float(s) for s in range(10)]
    assert loss.values == pytest.approx(_expected_loss(run.seed or 0))


async def test_a_crash_or_oom_never_resumes(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="65" * 32)
    await pipeline.advance(study_id)
    backend.queue(
        Script(outcome=Outcome.CRASH, checkpoints=True, crash_at=5),
        Script(outcome=Outcome.OOM, checkpoints=True),
    )
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=120)
    assert await _segmented(pipeline) == []
    classes = {r.failure_class for r in await _runs(pipeline, study_id)}
    assert {"crash", "oom"} <= classes


# ---------------------------------------------------------------- measured pilots (D2)
def _pilot(progress: dict[str, Any], started: datetime) -> Run:
    return Run(progress=progress, started_at=started, segment_started_at=started)


def test_a_pilot_with_progress_is_projected_from_its_measured_throughput() -> None:
    t0 = datetime(2026, 11, 13, 12, tzinfo=UTC)
    progress = {
        "total": 164,
        "first": {"done": 1, "at": (t0 + timedelta(seconds=80)).isoformat()},
        "last": {"done": 11, "at": (t0 + timedelta(seconds=280)).isoformat()},
    }
    full, how = _projected_full_s(_pilot(progress, t0), wall_s=300.0)
    # 20 s per epoch, 60 s start-up (80 s to the first epoch less one epoch)
    assert full == pytest.approx(60 + 20 * 164)
    assert how.startswith("measured 20.0 s per unit")


def test_a_pilot_without_progress_is_labelled_unmeasured() -> None:
    full, how = _projected_full_s(_pilot({}, datetime.now(UTC)), wall_s=90.0)
    assert full == pytest.approx(90.0 / 0.05) and how.startswith("unmeasured")


async def test_the_full_runs_take_the_gpu_whose_pilot_measured_the_lowest_cost(
    pipeline: Pipeline, settings: Settings
) -> None:
    study_id, _owner = await _study(pipeline, "cc1_mlp", sha="66" * 32)
    await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        existing = await session.scalar(select(ExperimentPlan))
    assert existing is not None
    gpu = {g: Hardware(cpu=4, memory_mb=16384, gpu=g) for g in ("L4", "T4")}

    def entry(key: str, fidelity: Fidelity, purpose: RunPurpose, hardware: Hardware) -> Any:
        return PlanEntry(
            key=key, experiment="resnet", params={}, fidelity=fidelity, purpose=purpose,
            seeds=[0], hardware=hardware, timeout_s=5400, est_seconds_per_run=1800,
            est_cost_usd=Decimal("1"),
        ).model_dump(mode="json")  # fmt: skip

    t0 = datetime.now(UTC) - timedelta(minutes=10)

    def measured(seconds_per_epoch: float) -> dict[str, Any]:
        return {
            "total": 164,
            "first": {"done": 1, "at": (t0 + timedelta(seconds=60)).isoformat()},
            "last": {
                "done": 9,
                "at": (t0 + timedelta(seconds=60 + 8 * seconds_per_epoch)).isoformat(),
            },
        }

    async with pipeline.sessions.begin() as session:
        plan = ExperimentPlan(
            revision_id=existing.revision_id,
            entries=[
                entry("resnet:L1:pilot:L4", Fidelity.L1, RunPurpose.PILOT, gpu["L4"]),
                entry("resnet:L1:pilot:T4", Fidelity.L1, RunPurpose.PILOT, gpu["T4"]),
                entry("resnet:L3:reproduce", Fidelity.L3, RunPurpose.REPRODUCE, gpu["L4"]),
            ],
        )
        session.add(plan)
        await session.flush()
        common = {"revision_id": existing.revision_id, "plan_id": plan.id, "study_id": study_id}
        l4 = Run(**common, entry_key="resnet:L1:pilot:L4", purpose="pilot", fidelity="L1",
                 status="DONE", started_at=t0, progress=measured(14.0))  # fmt: skip
        t4 = Run(**common, entry_key="resnet:L1:pilot:T4", purpose="pilot", fidelity="L1",
                 status="RUNNING", started_at=t0, progress=measured(25.0))  # fmt: skip
        full = Run(**common, entry_key="resnet:L3:reproduce", purpose="reproduce",
                   fidelity="L3", status="PLANNED", config={"time_budget_s": 5400.0})  # fmt: skip
        session.add_all([l4, t4, full])
        await session.flush()
        l4.progress = {**l4.progress, "projected_full_s": 60 + 14 * 164, "projection": "m"}
        await _correct_estimates(session, l4, 300.0, bills=True)  # T4 still running: wait
        assert plan.entries[2]["pilot_note"] is None
        t4.status = "DONE"
        await _correct_estimates(session, t4, 300.0, bills=True)
    async with pipeline.sessions() as session:
        stored = await session.get(ExperimentPlan, plan.id)
        row = await session.get(Run, full.id)
    assert stored is not None and row is not None
    chosen = PlanEntry.model_validate(stored.entries[2])
    assert chosen.hardware.gpu == "L4"  # 14 s/epoch at $0.80/h beats 25 s/epoch at $0.59/h
    assert chosen.est_seconds_per_run == pytest.approx(60 + 14 * 164, rel=0.02)
    assert chosen.pilot_note and "L4" in chosen.pilot_note and "T4" in chosen.pilot_note
    assert row.est_cost_usd == chosen.est_cost_usd
    # The harness's budget leaves the sandbox's start-up time (image, CUDA, data) before it.
    assert row.config["time_budget_s"] == time_budget(chosen.timeout_s) < chosen.timeout_s


def test_a_busy_worker_gets_a_conservative_bound_from_our_own_clock() -> None:
    """CC4 attempt 1: a blocked worker read 25 epochs in one poll, 430 s after the start. The
    run's own clock is never used (review M3); our clock bounds the rate from above."""
    t0 = datetime(2026, 11, 13, 20, 50, tzinfo=UTC)
    seen = {"done": 25, "at": (t0 + timedelta(seconds=430)).isoformat(), "segment": 0}
    progress = {"total": 164, "first": seen, "last": seen}
    full, how = _projected_full_s(_pilot(progress, t0), wall_s=430.0)
    assert how.startswith("measured by our clock with start-up included (conservative)")
    assert full == pytest.approx(430 / 25 * 164)  # never below what our clock saw


async def test_a_resumed_segment_that_makes_no_progress_is_not_resumed_again(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Review B1: without a new checkpoint in the segment, no further segment (no loop)."""
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="67" * 32)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.STOPPED, checkpoints=True, stop_at=4))
    backend.scripts_on_resume.append(
        Script(outcome=Outcome.STOPPED, checkpoints=False, resume_stop_at=6)
    )
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=120)
    [run] = await _segmented(pipeline)
    assert run.segment == 1 and run.status == "FAILED" and run.failure_class == "timeout"
    assert len(run.segments) == 1  # resumed once, then stopped without progress: not again


async def test_a_resumed_segment_that_does_not_restore_fails_and_is_not_compared(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Review B1: code that ignores ctx.restore() would log steps 0.. again after the kept ones."""
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="68" * 32)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.PREEMPTED, checkpoints=True, stop_at=4))
    backend.scripts_on_resume.append(Script(outcome=Outcome.SUCCESS, ignores_restore=True))
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=120)
    [run] = await _segmented(pipeline)
    assert run.status == "FAILED" and run.failure_class == "telemetry_invalid"
    assert "did not restore checkpoint 4" in (run.failure_detail or "")
    verdict_runs = {rid for v in await _verdict_run_ids(pipeline) for rid in v}
    assert str(run.id) not in verdict_runs  # review R7: the comparison never used it


async def test_when_the_last_pilot_fails_the_full_runs_still_take_the_measured_gpu(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Review M2: L4 finishes first (T4 still running), then T4 fails."""
    study_id, _owner = await _study(pipeline, "cc1_mlp", sha="69" * 32)
    await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        existing = await session.scalar(select(ExperimentPlan))
    assert existing is not None
    gpu = {g: Hardware(cpu=4, memory_mb=16384, gpu=g) for g in ("L4", "T4")}

    def entry(key: str, fidelity: Fidelity, purpose: RunPurpose, hardware: Hardware) -> Any:
        return PlanEntry(
            key=key, experiment="resnet", params={}, fidelity=fidelity, purpose=purpose,
            seeds=[0], hardware=hardware, timeout_s=5400, est_seconds_per_run=1800,
            est_cost_usd=Decimal("1"),
        ).model_dump(mode="json")  # fmt: skip

    t0 = datetime.now(UTC) - timedelta(minutes=10)
    progress = {
        "total": 100,
        "first": {"done": 1, "at": (t0 + timedelta(seconds=60)).isoformat(), "segment": 0},
        "last": {"done": 11, "at": (t0 + timedelta(seconds=160)).isoformat(), "segment": 0},
    }
    async with pipeline.sessions.begin() as session:
        plan = ExperimentPlan(
            revision_id=existing.revision_id,
            entries=[
                entry("resnet:L1:pilot:L4", Fidelity.L1, RunPurpose.PILOT, gpu["L4"]),
                entry("resnet:L1:pilot:T4", Fidelity.L1, RunPurpose.PILOT, gpu["T4"]),
                entry("resnet:L3:reproduce", Fidelity.L3, RunPurpose.REPRODUCE, gpu["T4"]),
            ],
        )
        session.add(plan)
        await session.flush()
        common = {"revision_id": existing.revision_id, "plan_id": plan.id, "study_id": study_id}
        l4 = Run(**common, entry_key="resnet:L1:pilot:L4", purpose="pilot", fidelity="L1",
                 status="DONE", started_at=t0, segment_started_at=t0,
                 progress=progress)  # fmt: skip
        t4 = Run(**common, entry_key="resnet:L1:pilot:T4", purpose="pilot", fidelity="L1",
                 status="RUNNING", started_at=t0)  # fmt: skip
        session.add_all([l4, t4, Run(**common, entry_key="resnet:L3:reproduce",
                        purpose="reproduce", fidelity="L3", status="PLANNED")])  # fmt: skip
        await session.flush()
        await _correct_estimates(session, l4, 300.0, bills=True)  # T4 still running: wait
        t4.status = "FAILED"
        await _correct_estimates(session, t4, 300.0, bills=True, done=False)
    async with pipeline.sessions() as session:
        stored = await session.get(ExperimentPlan, plan.id)
    assert stored is not None
    chosen = PlanEntry.model_validate(stored.entries[2])
    assert chosen.hardware.gpu == "L4" and chosen.pilot_note and "T4" not in chosen.pilot_note


async def test_a_resumed_segment_over_the_study_budget_waits_for_approval(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review M1: a resumed segment is a submission and checks the budget like any other."""
    assert pipeline.execution is not None
    execution = pipeline.execution
    real = execution._affordable
    asked: list[int] = []

    async def affordable(study_id: UUID, run: Run) -> tuple[bool, str, bool]:
        if run.segment > 0:
            asked.append(run.segment)
            return False, "the next segment would pass the study budget", False
        return await real(study_id, run)

    monkeypatch.setattr(execution, "_affordable", affordable)
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="6a" * 32)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.PREEMPTED, checkpoints=True, stop_at=4))
    await _approve(pipeline, settings, study_id, owner)
    study = await _drive(pipeline, study_id, ticks=120)
    [run] = await _segmented(pipeline)
    assert asked and study.status == "AWAITING_APPROVAL"
    assert run.status == "QUEUED" and run.sandbox_ref is None  # not submitted


async def _verdict_run_ids(pipeline: Pipeline) -> list[list[str]]:
    from app.db.models import Verdict as VerdictRow

    async with pipeline.sessions() as session:
        return [list(v.run_ids or []) for v in (await session.scalars(select(VerdictRow))).all()]


async def test_a_segment_preempted_during_start_up_resumes_from_the_inherited_checkpoint(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Review round 2 R1: a preemption is external; at most two in a row without progress."""
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="6b" * 32)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.PREEMPTED, checkpoints=True, stop_at=4))
    backend.scripts_on_resume.extend(
        [Script(outcome=Outcome.PREEMPTED, lost_at_start=True), Script(outcome=Outcome.SUCCESS)]
    )
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=160)
    [run] = await _segmented(pipeline)
    assert run.status == "DONE" and run.segment == 2
    assert [s["ended"] for s in run.segments] == ["preempted", "preempted"]
    loss = (await _series(pipeline, run.id))["loss"]
    assert loss.steps == [float(s) for s in range(10)]
    assert loss.values == pytest.approx(_expected_loss(run.seed or 0))


async def test_three_idle_preemptions_in_a_row_end_the_run(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="6c" * 32)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.PREEMPTED, checkpoints=True, stop_at=4))
    backend.scripts_on_resume.extend(
        [Script(outcome=Outcome.PREEMPTED, lost_at_start=True) for _ in range(3)]
    )
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=160)
    [run] = await _segmented(pipeline)
    assert run.status == "FAILED" and run.failure_class == "preempted" and run.segment == 3


@pytest.mark.parametrize(("interval", "most_copies"), [(300.0, 2), (0.0, None)])
async def test_a_run_cannot_force_a_checkpoint_copy_on_every_poll(
    pipeline: Pipeline,
    settings: Settings,
    backend: FakeBackend,
    interval: float,
    most_copies: int | None,
) -> None:
    """Security L-2 (Stage 7): a newer checkpoint on every poll is copied at most once per
    interval while the run lives; its final poll still copies the newest one."""
    assert pipeline.execution is not None
    pipeline.execution.settings = settings.model_copy(
        update={"checkpoint_copy_interval_s": interval}
    )
    study_id, owner = await _study(pipeline, "cc1_mlp", sha=f"6{int(interval) % 10}" * 32)
    await pipeline.advance(study_id)
    first = len(backend.submitted)
    backend.queue(Script(outcome=Outcome.SUCCESS, checkpoints=True, polls=6))
    reads: dict[str, list[int]] = {}
    original = backend.read_checkpoint

    async def counting(ref: str, n: int) -> bytes | None:
        reads.setdefault(ref, []).append(n)
        return await original(ref, n)

    backend.read_checkpoint = counting  # type: ignore[method-assign]
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id, ticks=160)
    assert len(backend.submitted) > first
    assert len(reads) == 1, reads  # only the scripted run writes checkpoints
    copies = next(iter(reads.values()))
    assert copies == sorted(copies) and copies[-1] == max(copies)  # only ever newer, last = newest
    if most_copies is None:
        assert len(copies) > 2  # without an interval every newer checkpoint is copied
    else:
        assert len(copies) <= most_copies
