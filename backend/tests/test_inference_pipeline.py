"""Stage 5: a classified CC1 Study goes through INFERRING on the FakeBackend and the FakeEngine.

The fake simulator is not the paper's, so the decision here says nothing about CC1; these tests
check the machinery and its guarantees: frozen roles, calibration-only observables, sandboxed
batches, recorded decisions, and (when accepted) Revision 2 with INFERRED values and fitted
calibration verdicts.
"""

from __future__ import annotations

import dataclasses
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import numpy as np
import pytest
from sqlalchemy import select

from app.compute.fake import FakeBackend
from app.compute.parser_runner import ParserLimits
from app.compute.planner import GPU_HOUR_USD
from app.compute.runtime import FakeRuntime
from app.contracts.events import EventType
from app.contracts.execution import ComputeBackendName, Fidelity, Hardware, RunPurpose
from app.contracts.inference import InferenceStatus
from app.core.artifacts import InMemoryArtifactStore
from app.core.config import LlmModeName, Settings
from app.core.events import EventStore
from app.core.llm import LlmGateway
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import (
    ComputeLedgerEntry,
    ExperimentPlan,
    InferenceStudy,
    Parameter,
    Revision,
    Run,
    Study,
    Target,
)
from app.db.models import Verdict as VerdictRow
from app.inference import analysis
from app.inference import views as inference_views
from app.inference.engine import FakeEngine
from app.inference.service import (
    BaseEntry,
    Inference,
    InferenceError,
    _base_entries,
    _entry,
    _RefusedError,
    _unknowns,
    start_inference,
)
from app.ops import service as ops
from app.studies.execution import (
    ENGINE_RESERVATION,
    Execution,
    decide_plan,
    owner_quota_refusal,
)
from app.studies.leases import LeaseLostError
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures as the Stage 3/4 pipeline tests
    Sessions,
    _approve,
    _billing,
    _drive,
    _get,
    _study,
    sessions,
    settings,
)

# Each test drives a whole inference (about 70 fake runs): slow under a loaded `make check`.
pytestmark = [pytest.mark.integration, pytest.mark.timeout(300)]
__all__ = ["sessions", "settings"]
RECORDINGS: Final = Path(__file__).parent / "recordings"


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture
def pipeline(
    sessions: Sessions,
    tmp_path: Path,
    event_store: EventStore,
    settings: Settings,
    engine: FakeEngine,
) -> Pipeline:
    gateway = LlmGateway(
        sessions,
        mode=LlmModeName.REPLAY,
        recordings=RecordingStore(RECORDINGS / "llm"),
        spend_log=SpendLog(tmp_path / "unused.jsonl"),
        spend_cap_usd=Decimal(0),
        study_token_budget=10**9,
        client=None,
    )
    artifacts = InMemoryArtifactStore()
    runtime = FakeRuntime(FakeBackend())
    execution = Execution(
        sessions=sessions,
        events=event_store,
        artifacts=artifacts,
        settings=settings,
        runtime_factory=lambda: runtime,
        owned=Pipeline._owned,
    )
    return Pipeline(
        sessions=sessions,
        events=event_store,
        artifacts=artifacts,
        gateway=gateway,
        limits=ParserLimits(wall_seconds=30, cpu_seconds=20),
        lease=timedelta(minutes=15),
        max_llm_retries=0,
        execution=execution,
        inference=Inference(sessions, execution, engine, settings),
    )


async def _classified_cc1(pipeline: Pipeline, settings: Settings, sha: str) -> tuple[UUID, UUID]:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha=sha)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    study = await _drive(pipeline, study_id)
    assert study.status == "CLASSIFIED"
    return study_id, owner


async def _start(
    pipeline: Pipeline, study_id: UUID, owner: UUID, roles: dict[str, str] | None = None
) -> InferenceStudy:
    assert pipeline.inference is not None
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        inference, stored = await pipeline.inference.start(
            session, study, user_id=owner, roles=roles
        )
    await pipeline.events.publish_committed(stored)  # after the commit, like the API
    return inference


async def _drive_inference(pipeline: Pipeline, study_id: UUID, ticks: int = 600) -> Study:
    for _ in range(ticks):
        study = await _get(pipeline, study_id)
        if study.status not in {"INFERRING", "EXECUTING", "COMPARING", "DIAGNOSING"}:
            return study
        await pipeline.advance(study_id)
    return await _get(pipeline, study_id)


async def _targets(pipeline: Pipeline, study_id: UUID) -> dict[str, Target]:
    async with pipeline.sessions() as session:
        rows = (await session.scalars(select(Target).where(Target.study_id == study_id))).all()
    return {str(t.id): t for t in rows}


async def test_cc1_inference_freezes_roles_and_never_observes_a_validation_target(
    pipeline: Pipeline, settings: Settings, engine: FakeEngine
) -> None:
    study_id, owner = await _classified_cc1(pipeline, settings, "a" * 64)
    inference = await _start(pipeline, study_id, owner)
    targets = await _targets(pipeline, study_id)
    calibration = {str(t) for t in inference.calibration_target_ids}
    validation = {str(t) for t in inference.validation_target_ids}
    assert calibration and validation and not calibration & validation
    # The pre-registered CC1 split (EVALUATION_PLAN v1.2 item 10).
    assert {targets[t].kind for t in calibration} == {"curve"}
    assert all("loss" in (targets[t].metric or "") for t in calibration)
    assert {targets[t].kind for t in validation} == {"scalar", "curve", "ordering"}
    assert {p["path"] for p in inference.parameters} == {
        "optimization.learning_rate",
        "initialization.scheme",
    }
    assert inference.roles_confirmed_by is None  # assigned by code; nobody confirmed them (D4)
    study = await _get(pipeline, study_id)
    assert study.status == "INFERRING"

    final = await _drive_inference(pipeline, study_id)
    async with pipeline.sessions() as session:
        row = await session.get(InferenceStudy, inference.id)
        runs = (
            await session.scalars(select(Run).where(Run.inference_study_id == inference.id))
        ).all()
        plans = (
            await session.scalars(
                select(ExperimentPlan).where(ExperimentPlan.inference_study_id == inference.id)
            )
        ).all()
    assert row is not None and row.status == "decided" and row.decision is not None
    assert row.decision_reason
    # Every engine job saw exactly the calibration series (m = 2 loss curves), never more.
    assert engine.jobs and all(np.asarray(job["x_o"]).shape[0] == row.m for job in engine.jobs)
    assert row.m == 2 and row.screen["channels"]
    assert {c["target_id"] for c in row.screen["channels"]} <= calibration
    # Simulations are sandboxed batch runs that are never compared with the paper.
    simulations = [r for r in runs if r.purpose == "simulate"]
    assert simulations and all(r.config.get("batch") and not r.comparable for r in simulations)
    assert all(r.backend == "fake" and r.hardware for r in simulations if r.status == "DONE")
    assert {p.entries[0]["key"].split(":")[1] for p in plans} >= {"screening"}
    if row.decision in {"rejected", "misspecified", "not_possible", "engine_failed"}:
        assert final.status == "CLASSIFIED"
        async with pipeline.sessions() as session:
            revisions = (
                await session.scalars(select(Revision).where(Revision.study_id == study_id))
            ).all()
        assert len(revisions) == 1  # no revision without an accepted inference


async def test_an_accepted_inference_creates_revision_2_with_inferred_values(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The statistics are forced to pass so the Reviser path runs end to end."""
    monkeypatch.setattr(analysis, "predictive_coverage", lambda *a, **k: 1.0)
    monkeypatch.setattr(
        analysis,
        "decide",
        lambda changes, **k: analysis.Decision("accepted", "forced by the test"),
    )
    study_id, owner = await _classified_cc1(pipeline, settings, "b" * 64)
    inference = await _start(pipeline, study_id, owner)
    final = await _drive_inference(pipeline, study_id)
    # Revision 2's plan goes through the same approval gate as Revision 1's.
    assert final.status == "AWAITING_APPROVAL", final.failure_reason
    await _approve(pipeline, settings, study_id, owner)
    final = await _drive_inference(pipeline, study_id)
    assert final.status == "CLASSIFIED", final.failure_reason
    async with pipeline.sessions() as session:
        row = await session.get(InferenceStudy, inference.id)
        assert row is not None and row.decision == "accepted"
        revision = await session.get(Revision, row.created_revision_id)
        assert revision is not None and revision.number == 2 and revision.reason == "inference"
        assert revision.classification is not None
        params = (
            await session.scalars(
                select(Parameter).where(Parameter.set_id == revision.parameter_set_id)
            )
        ).all()
        inferred = [p for p in params if p.label == "INFERRED"]
        runs = (
            await session.scalars(
                select(Run).where(Run.revision_id == revision.id, Run.purpose == "reproduce")
            )
        ).all()
        verdicts = (
            await session.scalars(select(VerdictRow).where(VerdictRow.revision_id == revision.id))
        ).all()
        events = await pipeline.events.read(study_id, after_seq=0, limit=2000)
    assert inferred and all(p.supersedes_id and p.distribution for p in inferred)
    assert all(
        (p.distribution or {}).get("inference_study_id") == str(inference.id) for p in inferred
    )
    # Every re-run shows the INFERRED value it used.
    assert runs and all(any(d["run_label"] == "INFERRED" for d in r.config_diff) for r in runs)
    # Calibration targets are verdicted as fitted; validation targets are not.
    calibration = {str(t) for t in row.calibration_target_ids}
    assert {str(v.target_id) for v in verdicts if v.fitted} == calibration & {
        str(v.target_id) for v in verdicts
    }
    kinds = [e.type for e in events]
    assert EventType.INFERENCE_DECIDED in kinds and EventType.REVISION_CREATED in kinds
    assert EventType.INFERENCE_ROUND in kinds


async def test_without_calibration_evidence_the_inference_is_not_possible(
    pipeline: Pipeline, settings: Settings
) -> None:
    study_id, owner = await _classified_cc1(pipeline, settings, "c" * 64)
    targets = await _targets(pipeline, study_id)
    everything_validates = dict.fromkeys(targets, "validation")
    inference = await _start(pipeline, study_id, owner, roles=everything_validates)
    assert inference.decision == "not_possible"
    assert "no calibration evidence" in (inference.decision_reason or "")
    study = await _get(pipeline, study_id)
    assert study.status == "CLASSIFIED"  # nothing ran, nothing changed
    async with pipeline.sessions() as session:
        count = (
            await session.scalars(select(Run).where(Run.inference_study_id == inference.id))
        ).all()
    assert count == []


async def test_the_preview_uses_the_roles_the_person_chose(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Security L-2: the preview used the default roles only, so its estimate and "can start"
    could differ from what the start checks with the person's roles."""
    study_id, owner = await _classified_cc1(pipeline, settings, "d" * 64)
    targets = await _targets(pipeline, study_id)
    async with pipeline.sessions() as session:
        default = await inference_views.preview(
            session, settings, owner_id=owner, study_id=study_id
        )
        chosen = await inference_views.preview(
            session,
            settings,
            owner_id=owner,
            study_id=study_id,
            chosen=[f"{t}:validation" for t in targets],
        )
    assert default.can_start
    assert not chosen.can_start and "no calibration evidence" in (chosen.reason or "")
    assert {r.role for r in chosen.roles} == {"validation"}


async def test_every_phase_simulates_the_experiments_frozen_at_start(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Security L-3: each phase re-derived the experiments from the latest approved plan, so a
    plan that changed after the start (and its approval) changed what was simulated."""
    from app.inference.service import _frozen_base

    study_id, owner = await _classified_cc1(pipeline, settings, "e" * 64)
    inference = await _start(pipeline, study_id, owner)
    async with pipeline.sessions.begin() as session:
        row = await session.get(InferenceStudy, inference.id)
        assert row is not None and row.base_entries
        frozen = [b.experiment for b in await _frozen_base(session, row, settings)]
        plans = (
            await session.scalars(
                select(ExperimentPlan).where(
                    ExperimentPlan.revision_id == row.revision_id,
                    ExperimentPlan.inference_study_id.is_(None),
                )
            )
        ).all()
        for plan in plans:  # the revision's approved plan changes after the start
            plan.entries = []
    async with pipeline.sessions() as session:
        row = await session.get(InferenceStudy, inference.id)
        assert row is not None
        with pytest.raises(InferenceError, match="no experiment to simulate"):
            await _base_entries(session, row.revision_id)
        assert [b.experiment for b in await _frozen_base(session, row, settings)] == frozen
    study = await _drive_inference(pipeline, study_id)
    assert study.status != "INFERRING"
    async with pipeline.sessions() as session:
        done = await session.get(InferenceStudy, inference.id)
    assert done is not None and done.n_sims > 0  # it simulated the frozen experiments


async def test_the_start_prices_and_freezes_one_computation_of_the_experiments(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security audit L-d: the start computed the experiments twice (to price, then to freeze),
    so a plan approved in between made the frozen set differ from what was priced."""
    from app.inference import service as inference_service

    study_id, owner = await _classified_cc1(pipeline, settings, "f" * 64)
    calls: list[UUID] = []
    real = inference_service._base_entries

    async def counted(session: Any, revision_id: UUID, **kwargs: Any) -> Any:
        calls.append(revision_id)
        return await real(session, revision_id, **kwargs)

    monkeypatch.setattr(inference_service, "_base_entries", counted)
    await _start(pipeline, study_id, owner)
    assert len(calls) == 1


# ---------------------------------------------------------------- the decisions (review M8)
async def _decided(pipeline: Pipeline, inference_id: UUID) -> InferenceStudy:
    async with pipeline.sessions() as session:
        row = await session.get(InferenceStudy, inference_id)
    assert row is not None
    return row


async def test_a_posterior_that_fails_sbc_is_rejected_and_kept(
    pipeline: Pipeline, settings: Settings, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine.sbc_passes = False
    monkeypatch.setattr(analysis, "predictive_coverage", lambda *a, **k: 1.0)
    study_id, owner = await _classified_cc1(pipeline, settings, "d" * 64)
    inference = await _start(pipeline, study_id, owner)
    final = await _drive_inference(pipeline, study_id)
    row = await _decided(pipeline, inference.id)
    assert final.status == "CLASSIFIED"
    assert row.decision == "rejected" and "simulation-based calibration" in (
        row.decision_reason or ""
    )
    assert row.posterior.get("parameters")  # the rejected posterior is kept and shown


async def test_an_engine_crash_returns_the_study_to_where_it_was(
    pipeline: Pipeline, settings: Settings, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review B1: an optional action must never fail a classified Study."""

    async def boom(job: dict[str, object]) -> object:
        raise RuntimeError("the engine fell over")

    monkeypatch.setattr(engine, "run", boom)
    study_id, owner = await _classified_cc1(pipeline, settings, "e" * 64)
    inference = await _start(pipeline, study_id, owner)
    final = await _drive_inference(pipeline, study_id)
    row = await _decided(pipeline, inference.id)
    assert final.status == "CLASSIFIED"
    # Stage 6 Slice 0: a crash is a visible engine failure, never "not possible".
    assert row.decision == "engine_failed" and "RuntimeError" in (row.decision_reason or "")
    async with pipeline.sessions() as session:
        active = (
            await session.scalars(
                select(Run).where(
                    Run.inference_study_id == inference.id,
                    Run.status.in_(["PLANNED", "QUEUED", "RUNNING"]),
                )
            )
        ).all()
    assert active == []
    again = await _start(pipeline, study_id, owner)  # and it can be tried again
    assert again.id != inference.id


async def test_a_screen_that_keeps_nothing_is_not_possible(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis, "screen_indices", lambda theta, x, priors: [0.0] * len(priors))
    study_id, owner = await _classified_cc1(pipeline, settings, "f" * 64)
    inference = await _start(pipeline, study_id, owner)
    await _drive_inference(pipeline, study_id)
    row = await _decided(pipeline, inference.id)
    assert row.decision == "not_possible"
    assert "no unknown is identifiable from this evidence" in (row.decision_reason or "")
    assert row.n_sims == 48  # only the screen was simulated


async def test_a_run_gated_by_the_budget_ends_the_inference_instead_of_looping(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review M1."""
    study_id, owner = await _classified_cc1(pipeline, settings, "1" * 64)
    assert pipeline.execution is not None

    async def over_budget(study: UUID, run: Run) -> tuple[bool, str, bool]:
        return False, "the next run would pass the study budget ($0.10)", False

    monkeypatch.setattr(pipeline.execution, "_affordable", over_budget)
    inference = await _start(pipeline, study_id, owner)
    final = await _drive_inference(pipeline, study_id, ticks=20)
    row = await _decided(pipeline, inference.id)
    assert final.status == "CLASSIFIED"
    assert row.decision == "not_possible" and "study budget" in (row.decision_reason or "")


async def test_too_few_predictive_draws_is_not_called_misspecified(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review M4: an infrastructure shortfall is never a scientific claim."""
    monkeypatch.setattr(analysis, "PREDICTIVE_MIN_DRAWS", 10_000)
    study_id, owner = await _classified_cc1(pipeline, settings, "2" * 64)
    inference = await _start(pipeline, study_id, owner)
    await _drive_inference(pipeline, study_id)
    row = await _decided(pipeline, inference.id)
    assert row.decision == "not_possible"
    assert "predictive simulations finished" in (row.decision_reason or "")


async def test_only_one_inference_per_study_can_be_open(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Review M6: a second start is refused, and the database refuses two open rows."""
    from sqlalchemy.exc import IntegrityError

    from app.inference.service import InferenceError

    study_id, owner = await _classified_cc1(pipeline, settings, "3" * 64)
    first = await _start(pipeline, study_id, owner)
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        study.status = "CLASSIFIED"  # pretend the first never left, to reach the unique index
    with pytest.raises(InferenceError):
        await _start(pipeline, study_id, owner)
    with pytest.raises(IntegrityError):
        async with pipeline.sessions.begin() as session:
            session.add(
                InferenceStudy(study_id=study_id, revision_id=first.revision_id, method="x")
            )


async def test_reentry_after_a_crash_reuses_the_stored_engine_result(
    pipeline: Pipeline, settings: Settings, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review M5: a crash between the engine and the next phase never pays the engine twice."""
    assert pipeline.inference is not None
    original = pipeline.inference._new_phase
    crashed: list[bool] = []

    async def crash_once(*args: object, **kwargs: object) -> None:
        if args[3] is InferenceStatus.ROUND1 and not crashed:
            crashed.append(True)
            raise LeaseLostError  # the worker died after the engine, before round 1 was saved
        await original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(pipeline.inference, "_new_phase", crash_once)
    study_id, owner = await _classified_cc1(pipeline, settings, "4" * 64)
    inference = await _start(pipeline, study_id, owner)
    for _ in range(600):
        row = await _decided(pipeline, inference.id)
        if row.status not in {"screening", "round0"}:
            break
        async with pipeline.sessions.begin() as session:  # a dead worker's lease has expired
            study = await session.get(Study, study_id)
            assert study is not None
            study.lease_expires_at = None
        await pipeline.advance(study_id)
    assert crashed and row.status == "round1"
    round0_jobs = [j for j in engine.jobs if j["tasks"].get("truncate")]
    assert len(round0_jobs) == 1  # the stored proposal was reused, not recomputed
    async with pipeline.sessions() as session:
        plans = (
            await session.scalars(
                select(ExperimentPlan).where(ExperimentPlan.inference_study_id == inference.id)
            )
        ).all()
    assert sorted(p.entries[0]["key"].split(":")[1] for p in plans) == [
        "round0",
        "round1",
        "screening",
    ]


async def test_engine_spend_reaches_the_study_ledger_even_when_the_engine_fails(
    pipeline: Pipeline, settings: Settings, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security audit M1 / L-new-3: every paid engine run is charged to the Study."""
    from app.compute.inference_engine import EngineError
    from app.db.models import ComputeLedgerEntry

    real = engine.run
    calls: list[int] = []

    async def paid(job: dict[str, object]) -> object:
        calls.append(1)
        if len(calls) == 2:  # the second (round 1) engine run fails after being paid for
            error = EngineError("the engine took too long")
            error.cost_usd = Decimal("0.020000")
            raise error
        result = await real(job)
        return result.model_copy(update={"cost_usd": Decimal("0.010000")})

    monkeypatch.setattr(engine, "run", paid)
    study_id, owner = await _classified_cc1(pipeline, settings, "5" * 64)
    before = (await _get(pipeline, study_id)).spent_usd
    inference = await _start(pipeline, study_id, owner)
    await _drive_inference(pipeline, study_id)
    row = await _decided(pipeline, inference.id)
    assert row.decision == "engine_failed" and "took too long" in (row.decision_reason or "")
    async with pipeline.sessions() as session:
        ledger = (
            await session.scalars(
                select(ComputeLedgerEntry).where(
                    ComputeLedgerEntry.study_id == study_id,
                    ComputeLedgerEntry.detail["purpose"].astext == "inference_engine",
                )
            )
        ).all()
    assert sorted(e.usd for e in ledger) == [Decimal("0.010000"), Decimal("0.020000")]
    assert row.cost_usd == Decimal("0.030000")
    assert (await _get(pipeline, study_id)).spent_usd == before + Decimal("0.030000")


async def test_a_modal_cap_refusal_ends_the_inference_instead_of_looping(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review R1: the stage cap refuses at submit; the run stays QUEUED without a sandbox."""
    from app.compute.factory import ComputeSpendCapError

    study_id, owner = await _classified_cc1(pipeline, settings, "6" * 64)
    assert pipeline.execution is not None
    backend = pipeline.execution.runtime.backend

    async def refuse(spec: object) -> object:
        raise ComputeSpendCapError("refused: $4.99 of Modal spent, the cap is $5.00")

    monkeypatch.setattr(backend, "submit", refuse)
    inference = await _start(pipeline, study_id, owner)
    final = await _drive_inference(pipeline, study_id, ticks=20)
    row = await _decided(pipeline, inference.id)
    assert final.status == "CLASSIFIED"
    assert row.decision == "not_possible" and "the cap is $5.00" in (row.decision_reason or "")


async def test_a_screened_out_unknown_runs_with_its_exact_ledger_value(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review R2: what is simulated and validated is what the revision runs (v1.2 item 7)."""
    monkeypatch.setattr(
        analysis,
        "screen_indices",
        lambda theta, x, priors: [0.0 if p.kind == "log_uniform" else 0.9 for p in priors],
    )
    study_id, owner = await _classified_cc1(pipeline, settings, "7" * 64)
    inference = await _start(pipeline, study_id, owner)
    for _ in range(80):
        row = await _decided(pipeline, inference.id)
        if row.status != "screening":
            break
        await pipeline.advance(study_id)
    later = [p for p in row.points if p["phase"] != "screening"]
    assert later and all(p["values"]["optimization.learning_rate"] == 0.001 for p in later)


async def test_missing_validation_runs_are_never_counted_as_improvement(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Science audit M1: a median validation run that did not finish ends "not possible"."""
    assert pipeline.inference is not None
    monkeypatch.setattr(analysis, "predictive_coverage", lambda *a, **k: 1.0)

    async def incomplete(inference_id: UUID) -> dict[str, list[str]]:
        return {"median": ["mlp_h64:validate:median seed 3: FAILED (oom)"]}

    monkeypatch.setattr(pipeline.inference, "_incomplete_validation", incomplete)
    study_id, owner = await _classified_cc1(pipeline, settings, "8" * 64)
    inference = await _start(pipeline, study_id, owner)
    final = await _drive_inference(pipeline, study_id)
    row = await _decided(pipeline, inference.id)
    assert final.status == "CLASSIFIED"
    assert row.decision == "not_possible" and "seed 3: FAILED" in (row.decision_reason or "")


async def test_a_blocked_study_whose_plan_needs_the_unknowns_is_still_inferred(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Stage 7 E5 (Hassan, 18 Nov): CC2 without a probe needs both unstated rates, so Revision 1
    runs nothing and ends BLOCKED. Inference used to stop with "the revision has no experiment
    to simulate"; now it plans the experiment with the unknowns as its own inputs. The revision
    itself still runs nothing."""
    study_id, owner = await _study(pipeline, "cc2_sir", sha="e5" * 32)
    await pipeline.advance(study_id)
    assert (await _get(pipeline, study_id)).status == "AWAITING_APPROVAL"
    async with pipeline.sessions() as session:
        await decide_plan(
            session, pipeline.events, settings, owner_id=owner, study_id=study_id, approve=False
        )
    assert (await _get(pipeline, study_id)).status == "BLOCKED"
    inference = await _start(pipeline, study_id, owner)
    assert {p["path"] for p in inference.parameters} == {
        "model.transmission_rate",
        "model.recovery_rate",
    }
    await _drive_inference(pipeline, study_id)
    row = await _decided(pipeline, inference.id)
    assert row.decision != "engine_failed", row.decision_reason
    assert row.status == "decided"
    async with pipeline.sessions() as session:
        runs = (
            await session.scalars(select(Run).where(Run.inference_study_id == inference.id))
        ).all()
        own = (
            await session.scalars(
                select(Run).where(Run.study_id == study_id, Run.inference_study_id.is_(None))
            )
        ).all()
    assert runs and own == []  # the revision itself never ran
    items = [item["params"] for r in runs for item in r.config.get("batch", [])]
    drawn = {(p["transmission_rate"], p["recovery_rate"]) for p in items}
    assert len(drawn) > 10  # every simulation item runs its own draw, never the placeholder
    assert not any(d.get("run_label") == "SIMULATE_PROBE" for r in runs for d in r.config_diff)


async def test_an_experiment_also_missing_a_value_nobody_infers_is_never_simulated(
    pipeline: Pipeline, settings: Settings
) -> None:
    """The re-plan supplies only the unknowns: CC2 needs both rates, so with one of them left
    out the experiment stays not run and inference still refuses (never a guessed value)."""
    study_id, owner = await _study(pipeline, "cc2_sir", sha="e6" * 32)
    await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        await decide_plan(
            session, pipeline.events, settings, owner_id=owner, study_id=study_id, approve=False
        )
    inference = await _start(pipeline, study_id, owner)
    unknowns = [u for u in _unknowns(inference) if u.name == "transmission_rate"]
    assert len(unknowns) == 1
    async with pipeline.sessions() as session:
        with pytest.raises(InferenceError, match="no experiment to simulate"):
            await _base_entries(
                session, inference.revision_id, unknowns=unknowns, settings=settings
            )
        both = await _base_entries(
            session, inference.revision_id, unknowns=_unknowns(inference), settings=settings
        )
    assert [b.experiment for b in both] == ["sir_single"]


async def test_paused_compute_holds_the_inference_engine(
    pipeline: Pipeline, settings: Settings, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security audit M1 (Stage 7): the kill switch also holds inference engine runs; the
    inference is not ended, and continues once compute resumes."""
    study_id, owner = await _classified_cc1(pipeline, settings, "m1" * 32)
    inference = await _start(pipeline, study_id, owner)
    async with pipeline.sessions.begin() as session:
        await ops.set_compute_pause(
            session, actor_id=owner, role="admin", paused=True, reason="test"
        )
    calls: list[int] = []
    real_run = engine.run

    async def counted(job: dict[str, Any]) -> Any:
        calls.append(1)
        return await real_run(job)

    monkeypatch.setattr(engine, "run", counted)
    for _ in range(200):
        await pipeline.advance(study_id)
    row = await _decided(pipeline, inference.id)
    assert row.decision is None and row.status != "decided"
    assert calls == []  # the engine never ran while paused
    async with pipeline.sessions.begin() as session:
        await ops.set_compute_pause(
            session, actor_id=owner, role="admin", paused=False, reason="test"
        )
    await _drive_inference(pipeline, study_id)
    assert (await _decided(pipeline, inference.id)).status == "decided"


async def test_an_engine_run_counts_against_the_owners_daily_compute_quota(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Security audit M2 (Stage 7): engine runs skipped the daily quota. Now one is checked under
    the owner's lock, its worst case is reserved while it runs (other claims see it), released
    afterwards, and a reservation left by a dead worker expires after its timeout."""
    study_id, owner = await _classified_cc1(pipeline, settings, "m2" * 32)
    inference = await _start(pipeline, study_id, owner)
    service = pipeline.inference
    assert service is not None
    limit = settings.quota_compute_usd_per_day

    async def refusal(upcoming: str) -> str | None:
        async with pipeline.sessions() as session:
            return await owner_quota_refusal(session, owner, Decimal(upcoming), limit=limit)

    await service._reserve_engine(study_id, inference.id, Decimal("2.50"), 600)
    assert await refusal("0.40") is None
    assert "daily compute quota" in (await refusal("0.60") or "")  # 2.50 is held

    await service._release_engine(inference.id)
    assert await refusal("2.90") is None
    async with pipeline.sessions.begin() as session:  # a dead worker's reservation, long past
        row = await session.get(InferenceStudy, inference.id)
        assert row is not None
        row.diagnostics = {
            **row.diagnostics,
            ENGINE_RESERVATION: {"usd": "2.50", "until": "2026-01-01T00:00:00+00:00"},
        }
    assert await refusal("2.90") is None
    async with pipeline.sessions.begin() as session:  # spend already near the quota
        session.add(
            ComputeLedgerEntry(study_id=study_id, provider="modal", usd=Decimal("2.90"), basis="t")
        )
    with pytest.raises(_RefusedError, match="daily compute quota"):
        await service._reserve_engine(study_id, inference.id, Decimal("0.20"), 600)


async def test_a_billed_engine_run_holds_its_reservation_only_while_it_runs(
    pipeline: Pipeline, settings: Settings, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security audit M2 (Stage 7): `_run_engine` itself reserves before the engine starts and
    releases afterwards, even when the engine fails."""
    from app.inference.engine import EngineError

    study_id, owner = await _classified_cc1(pipeline, settings, "m3" * 32)
    inference = await _start(pipeline, study_id, owner)
    service = pipeline.inference
    assert service is not None and pipeline.execution is not None
    _billing(pipeline, FakeBackend())
    seen: list[object] = []

    async def failing(job: dict[str, Any]) -> Any:
        async with pipeline.sessions() as session:
            row = await session.get(InferenceStudy, inference.id)
            assert row is not None
            seen.append(row.diagnostics.get(ENGINE_RESERVATION))
        raise EngineError("the engine crashed")

    monkeypatch.setattr(engine, "run", failing)
    with pytest.raises(EngineError):
        await service._run_engine(study_id, inference.id, {"theta": [[0.0]] * 20})
    assert len(seen) == 1 and isinstance(seen[0], dict) and Decimal(str(seen[0]["usd"])) > 0
    async with pipeline.sessions() as session:
        row = await session.get(InferenceStudy, inference.id)
        assert row is not None
    assert ENGINE_RESERVATION not in row.diagnostics


async def _blocked_cc2(pipeline: Pipeline, settings: Settings, sha: str) -> tuple[UUID, UUID]:
    study_id, owner = await _study(pipeline, "cc2_sir", sha=sha)
    await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        await decide_plan(
            session, pipeline.events, settings, owner_id=owner, study_id=study_id, approve=False
        )
    assert (await _get(pipeline, study_id)).status == "BLOCKED"
    return study_id, owner


def _modal(settings: Settings) -> Settings:
    return settings.model_copy(update={"compute_backend": ComputeBackendName.MODAL})


async def test_a_replanned_inference_is_previewed_priced_and_needs_its_cost_approved(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Security audit M3 (Stage 7): an inference that plans its own experiments (CC2 blocked on
    the unstated rates) ran outside any approved plan, and its preview raised. Now the preview
    prices it, says it is in no approved plan, and on billed compute the start is refused unless
    the user approves at least that amount."""
    study_id, owner = await _blocked_cc2(pipeline, settings, "m4" * 32)
    modal = _modal(settings)
    async with pipeline.sessions() as session:
        shown = await inference_views.preview(session, modal, owner_id=owner, study_id=study_id)
    assert shown.can_start, shown.reason
    assert shown.estimate_usd > 0 and shown.simulations > 0
    assert "no plan you approved" in shown.estimate_basis

    async def start(approve: Decimal | None) -> InferenceStudy:
        async with pipeline.sessions.begin() as session:
            study = await session.get(Study, study_id)
            assert study is not None
            inference, _ = await start_inference(
                session, pipeline.events, study, user_id=owner, settings=modal, budget_usd=approve
            )
            return inference

    with pytest.raises(InferenceError, match="in no approved plan"):
        await start(None)
    with pytest.raises(InferenceError, match="in no approved plan"):
        await start(shown.estimate_usd - Decimal("0.01"))
    assert (await _get(pipeline, study_id)).status == "BLOCKED"  # nothing started
    inference = await start(shown.estimate_usd)
    assert inference.status != "decided"
    study = await _get(pipeline, study_id)
    assert study.status == "INFERRING"
    assert Decimal(study.budget_usd) >= Decimal(study.spent_usd) + shown.estimate_usd


async def test_an_approved_plans_inference_needs_no_extra_approval(
    pipeline: Pipeline, settings: Settings
) -> None:
    """M3 asks for approval only for re-planned experiments: CC1's own approved plan still
    starts on billed compute without an amount, as before."""
    study_id, owner = await _classified_cc1(pipeline, settings, "m5" * 32)
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        await start_inference(
            session, pipeline.events, study, user_id=owner, settings=_modal(settings)
        )
    assert (await _get(pipeline, study_id)).status == "INFERRING"


async def test_a_replan_that_needs_a_gpu_is_refused_and_the_preview_says_why(
    pipeline: Pipeline, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M3: no approved plan priced a GPU for these experiments, so inference never plans one."""
    from app.inference import service as inference_service

    study_id, owner = await _blocked_cc2(pipeline, settings, "m6" * 32)
    from app.studies.execution import replan as real

    def on_gpu(*args: Any, **kwargs: Any) -> Any:
        plan = real(*args, **kwargs)
        gpu = [
            e.model_copy(update={"hardware": e.hardware.model_copy(update={"gpu": "L4"})})
            for e in plan.entries.entries
        ]
        entries = plan.entries.model_copy(update={"entries": gpu})
        return dataclasses.replace(plan, entries=entries)

    monkeypatch.setattr(inference_service, "replan", on_gpu)
    async with pipeline.sessions() as session:
        shown = await inference_views.preview(session, settings, owner_id=owner, study_id=study_id)
    assert not shown.can_start and "would need a GPU" in (shown.reason or "")
    assert shown.simulations == 0
    with pytest.raises(InferenceError, match="would need a GPU"):
        await _start(pipeline, study_id, owner)
    assert (await _get(pipeline, study_id)).status == "BLOCKED"


def test_simulation_entries_are_priced_at_their_hardware_gpu_included() -> None:
    """M3: inference priced every simulation as CPU only, so a GPU experiment looked cheap."""
    cpu = Hardware(cpu=2, memory_mb=4096)
    gpu = Hardware(cpu=2, memory_mb=4096, gpu="L4")

    def cost(hardware: Hardware) -> Decimal:
        b = BaseEntry("e", {}, [0], hardware, 600, 3600.0, Fidelity.L3, [])
        return _entry(b, "k", {}, RunPurpose.SIMULATE, [0], 3600.0).est_cost_usd

    assert cost(gpu) - cost(cpu) == GPU_HOUR_USD["L4"]


async def test_a_denied_plans_experiments_are_never_simulated(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Security re-audit M3-b: inference took the latest plan whatever its approval, so a
    denied plan (GPU entries included) was simulated without any approval. Now a denied plan
    is skipped; CC1's experiments are not blocked by the unknowns, so nothing is re-planned and
    the start is refused."""
    study_id, owner = await _classified_cc1(pipeline, settings, "m7" * 32)
    async with pipeline.sessions.begin() as session:
        plans = (
            await session.scalars(
                select(ExperimentPlan).where(
                    ExperimentPlan.inference_study_id.is_(None),
                    ExperimentPlan.revision_id
                    == select(Revision.id).where(Revision.study_id == study_id).scalar_subquery(),
                )
            )
        ).all()
        assert plans
        for plan in plans:
            plan.approval_state = "denied"
        study = await session.get(Study, study_id)
        assert study is not None
        study.status = "BLOCKED"
    with pytest.raises(InferenceError, match="no experiment to simulate"):
        await _start(pipeline, study_id, owner)
    assert (await _get(pipeline, study_id)).status == "BLOCKED"
