"""A real Study goes PLANNING -> GENERATING -> (approval) -> EXECUTING on recordings and the
FakeBackend, then COMPARING classifies it, and a repeat of the same runs is reused and labelled."""

from __future__ import annotations

import io
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.compare.policy import load_policy
from app.compute.fake import FakeBackend, Outcome, Script
from app.compute.parser_runner import ParserLimits
from app.compute.runtime import FakeRuntime
from app.contracts.events import EventType
from app.contracts.execution import ApprovalState, RunStatus
from app.core.artifacts import InMemoryArtifactStore
from app.core.config import Environment, LlmModeName, Settings
from app.core.errors import ConflictError
from app.core.events import EventStore
from app.core.llm import LlmGateway
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import (
    AuditLog,
    ComputeLedgerEntry,
    ExperimentPlan,
    Implementation,
    MetricSeries,
    Paper,
    Report,
    Revision,
    Run,
    Study,
    User,
)
from app.db.models import Verdict as VerdictRow
from app.studies.execution import Execution, decide_plan
from app.studies.execution_views import load_execution, load_run
from app.studies.pipeline import Pipeline
from app.studies.states import StudyStatus

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[2]
SYNTH: Final = ROOT / "eval" / "synthpapers" / "out"
RECORDINGS: Final = Path(__file__).parent / "recordings"

type Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
def settings() -> Settings:
    return Settings(app_env=Environment.TEST, llm_mode=LlmModeName.REPLAY, _env_file=None)


@pytest.fixture
def backend() -> FakeBackend:
    return FakeBackend()


@pytest.fixture
def pipeline(
    sessions: Sessions,
    tmp_path: Path,
    event_store: EventStore,
    settings: Settings,
    backend: FakeBackend,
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
    runtime = FakeRuntime(backend)
    return Pipeline(
        sessions=sessions,
        events=event_store,
        artifacts=artifacts,
        gateway=gateway,
        limits=ParserLimits(wall_seconds=30, cpu_seconds=20),
        lease=timedelta(minutes=15),
        max_llm_retries=0,
        execution=Execution(
            sessions=sessions,
            events=event_store,
            artifacts=artifacts,
            settings=settings,
            runtime_factory=lambda: runtime,
            owned=Pipeline._owned,
        ),
    )


async def _study(
    pipeline: Pipeline, case: str, *, sha: str, probe: dict[str, float] | None = None
) -> tuple[UUID, UUID]:
    pdf = (SYNTH / f"{case}.pdf").read_bytes()
    await pipeline.artifacts.put_file(sha, io.BytesIO(pdf), content_type="application/pdf")
    async with pipeline.sessions.begin() as session:
        user = await session.scalar(select(User).where(User.email == "o@x.org"))
        if user is None:
            user = User(email="o@x.org", password_hash="x")
            session.add(user)
            await session.flush()
        paper = await session.scalar(select(Paper).where(Paper.sha256 == sha))
        if paper is None:
            paper = Paper(filename=f"{case}.pdf", object_key=sha, sha256=sha)
            session.add(paper)
            await session.flush()
        study = Study(owner_id=user.id, paper_id=paper.id, title=case, simulate_probe=probe)
        session.add(study)
    await pipeline.advance(study.id)  # INGESTING, EXTRACTING -> AWAITING_INPUT
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study.id)
        assert row is not None and row.status == "AWAITING_INPUT"
        row.status = "PLANNING"  # target confirmation is covered by test_understanding_api
    return study.id, user.id


async def _get(pipeline: Pipeline, study_id: UUID) -> Study:
    async with pipeline.sessions() as session:
        study = await session.get(Study, study_id)
    assert study is not None
    return study


async def _runs(pipeline: Pipeline, study_id: UUID) -> list[Run]:
    async with pipeline.sessions() as session:
        rows = await session.scalars(select(Run).where(Run.study_id == study_id))
        return list(rows.all())


async def _drive(pipeline: Pipeline, study_id: UUID, *, ticks: int = 80) -> Study:
    for _ in range(ticks):
        study = await _get(pipeline, study_id)
        if study.status not in {"EXECUTING", "COMPARING", "DIAGNOSING"}:
            return study
        await pipeline.advance(study_id)
    return await _get(pipeline, study_id)


async def _approve(
    pipeline: Pipeline,
    settings: Settings,
    study_id: UUID,
    owner: UUID,
    overrides: dict[str, object] | None = None,
) -> None:
    async with pipeline.sessions() as session:
        await decide_plan(
            session,
            pipeline.events,
            settings,
            owner_id=owner,
            study_id=study_id,
            approve=True,
            overrides=overrides,
        )


async def test_cc1_is_generated_planned_approved_and_executed(
    pipeline: Pipeline, settings: Settings
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="c" * 64)
    await pipeline.advance(study_id)  # PLANNING -> GENERATING -> plan

    study = await _get(pipeline, study_id)
    assert study.status == "AWAITING_APPROVAL", study.failure_reason
    async with pipeline.sessions() as session:
        implementation = await session.scalar(select(Implementation))
        plan = await session.scalar(select(ExperimentPlan))
    assert implementation is not None and implementation.l0_status == "passed"
    assert implementation.generator["replayed"] is True
    assert plan is not None and plan.approval_state == "pending"
    choices = [r for r in plan.approval_reasons if r["kind"] == "choice"]
    assert {c["label"] for c in choices} <= {"DEFAULTED", "ASSUMED"}
    # Every unstated value a run uses is shown at the gate with its weak label (the re-recorded
    # CC1 resolves lr and the init scheme from the ledger's first alternative, not as choices).
    diffs = {d["path"]: d for e in plan.entries for d in e["config_diff"]}
    assert diffs["optimization.learning_rate"]["run_value"] == 0.001
    assert {d["run_label"] for d in diffs.values()} <= {"DEFAULTED", "ASSUMED", "STATED"}
    assert diffs["optimization.learning_rate"]["run_label"] == "ASSUMED"
    # The ledger's phrase is read into a scheme token; the label stays ASSUMED (Stage 5, Slice 0).
    scheme = diffs["initialization.scheme"]
    assert scheme["run_value"] == "glorot_uniform" and scheme["run_label"] == "ASSUMED"
    assert "sklearn MLP default Glorot uniform" in scheme["reason"]

    await _approve(pipeline, settings, study_id, owner)
    study = await _drive(pipeline, study_id)
    assert study.status == "CLASSIFIED" and study.execution_complete

    runs = await _runs(pipeline, study_id)
    assert len(runs) == 10  # 2 widths x 5 seeds at L3 (C0: no pilot)
    assert all(r.status == "DONE" and r.backend == "fake" for r in runs)
    assert sorted({r.seed or 0 for r in runs}) == [0, 1, 2, 3, 4]
    assert all(r.comparable and r.comparable_reason for r in runs)
    assert all(r.cache_key and r.hardware and r.limits and r.image_digest for r in runs)
    assert all("learning_rate" in r.config["params"] for r in runs)
    # A value the paper lists ("32, 64") is chosen per experiment and typed, never the raw string.
    assert {r.config["params"]["hidden_units"] for r in runs} == {32, 64}
    async with pipeline.sessions() as session:
        series = (await session.scalars(select(MetricSeries))).all()
        ledger = (await session.scalars(select(ComputeLedgerEntry))).all()
        audit = (
            await session.scalars(select(AuditLog).where(AuditLog.action == "plan.approved"))
        ).all()
    assert {(s.name, s.split) for s in series} == {("loss", "train"), ("accuracy", "test")}
    assert all(len(s.values) == 10 for s in series if s.name == "loss")
    assert all(e.usd == 0 and e.basis == "none" for e in ledger)
    assert len([e for e in ledger if e.run_id is not None]) == 10
    smoke = [e for e in ledger if e.detail.get("purpose") == "smoke"]
    assert len(smoke) == 2  # the L0 smoke runs are compute too, and recorded
    assert len(audit) == 1

    async with pipeline.sessions() as session:
        view = await load_execution(session, owner_id=owner, study_id=study_id)
    assert view.notice is None  # Stage 4: a finished execution goes on to comparison
    async with pipeline.sessions() as session:
        revision = await session.scalar(select(Revision).where(Revision.study_id == study_id))
        verdicts = (await session.scalars(select(VerdictRow))).all()
        reports = (await session.scalars(select(Report))).all()
    assert revision is not None and revision.classification and revision.reasons
    assert revision.reasons[0].startswith(revision.classification)
    assert verdicts and all(v.policy_version == load_policy().version for v in verdicts)
    assert len(reports) == 1 and reports[0].snapshot["classification"] == revision.classification
    assert view.implementation is not None and view.plan is not None
    events = await pipeline.events.read(study_id, after_seq=0, limit=500)
    kinds = [e.type for e in events]
    assert EventType.IMPLEMENTATION_GENERATED in kinds and EventType.PLAN_CREATED in kinds
    assert kinds.count(EventType.STUDY_RUN_STARTED) == 10
    assert kinds.count(EventType.STUDY_RUN_FINISHED) == 10
    assert EventType.STUDY_RUN_METRIC in kinds
    assert "COMPARING" in [e.payload.get("to_status") for e in events]  # Stage 4 step

    # The same paper again: every run is an identical earlier execution, reused and labelled.
    second, _ = await _study(pipeline, "cc1_mlp", sha="c" * 64)
    await pipeline.advance(second)
    await _approve(pipeline, settings, second, owner)
    await _drive(pipeline, second)
    reused = await _runs(pipeline, second)
    assert len(reused) == 10
    assert all(r.reused_from_run_id and r.cost_basis == "reused" for r in reused)
    async with pipeline.sessions() as session:
        detail = await load_run(
            session, pipeline.artifacts, owner_id=owner, study_id=second, run_id=reused[0].id
        )
    assert detail.reused_from is not None
    assert detail.reused_from.label.startswith(
        f"reused from run {str(detail.reused_from.run_id)[:8]}"
    )
    assert detail.metric_series and detail.hardware


async def test_an_override_at_the_gate_is_user_confirmed_on_every_run(
    pipeline: Pipeline, settings: Settings
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="d" * 64)
    await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        plan = await session.scalar(select(ExperimentPlan))
    assert plan is not None
    # Any ASSUMED value shown at the gate can be overridden (here the scheme read from the ledger).
    path = "initialization.scheme"
    assert any(d["path"] == path for e in plan.entries for d in e["config_diff"])
    await _approve(pipeline, settings, study_id, owner, overrides={path: "kaiming_uniform"})
    await _drive(pipeline, study_id)
    runs = await _runs(pipeline, study_id)
    assert runs and all(
        any(d["path"] == path and d["reason"].startswith("USER_CONFIRMED") for d in r.config_diff)
        for r in runs
    )


async def test_a_denied_plan_blocks_the_study(pipeline: Pipeline, settings: Settings) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="e" * 64)
    await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        await decide_plan(
            session, pipeline.events, settings, owner_id=owner, study_id=study_id, approve=False
        )
    study = await _get(pipeline, study_id)
    assert study.status == "BLOCKED" and study.failure_reason == "the plan was denied by its owner"
    assert await _runs(pipeline, study_id) == []


async def test_cc2_reproduction_is_blocked_and_its_probe_is_a_simulator_check(
    pipeline: Pipeline, settings: Settings
) -> None:
    probe = {"transmission_rate": 0.3, "recovery_rate": 0.1}
    study_id, owner = await _study(pipeline, "cc2_sir", sha="f" * 64, probe=probe)
    await pipeline.advance(study_id)
    study = await _get(pipeline, study_id)
    if study.status == "AWAITING_APPROVAL":
        await _approve(pipeline, settings, study_id, owner)
    study = await _drive(pipeline, study_id)
    assert study.execution_complete, study.failure_reason
    (run,) = await _runs(pipeline, study_id)
    assert run.purpose == "simulate" and not run.comparable
    assert run.comparable_reason == "simulator check, not a reproduction"
    assert run.config["params"]["transmission_rate"] == 0.3
    async with pipeline.sessions() as session:
        plan = await session.scalar(select(ExperimentPlan))
    assert plan is not None
    assert any("inferable" in item["reason"] for item in plan.not_run)


async def test_failure_classes_are_recorded(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="g" * 64)
    await pipeline.advance(study_id)
    backend.queue(
        Script(outcome=Outcome.OOM),
        Script(outcome=Outcome.TIMEOUT),
        Script(outcome=Outcome.CRASH),
        Script(outcome=Outcome.PREEMPTED),
    )
    await _approve(pipeline, settings, study_id, owner)
    study = await _drive(pipeline, study_id)
    assert study.execution_complete
    classes = sorted(r.failure_class or "" for r in await _runs(pipeline, study_id))
    assert {"oom", "timeout", "crash", "preempted"} <= set(classes)


# ---------------------------------------------------------------- reviewer findings (Stage 3)
class BillingFakeRuntime(FakeRuntime):
    bills = True


def _billing(pipeline: Pipeline, backend: FakeBackend) -> None:
    runtime = BillingFakeRuntime(backend)
    assert pipeline.execution is not None
    pipeline.execution._runtime = runtime


async def test_a_crash_right_after_submit_never_submits_twice(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="i" * 64)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    smoke_submits = len(backend.submitted)
    backend.fail_after_submit = 1  # the first run's submit succeeds, then the worker "dies"
    study = await _drive(pipeline, study_id)
    assert study.execution_complete
    runs = await _runs(pipeline, study_id)
    assert all(r.status == "DONE" for r in runs)
    assert len(backend.submitted) - smoke_submits == len(runs)  # exactly one sandbox per run
    events = await pipeline.events.read(study_id, after_seq=0, limit=1000)
    assert [e.type for e in events].count(EventType.STUDY_RUN_STARTED) == len(runs)


async def test_a_sandbox_still_being_created_is_waited_for_not_counted_as_an_error(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Stage 7 (CC4): Modal took up to an hour to hand sandboxes back and the tick waited on
    each one. A pending creation now leaves the run QUEUED for later ticks, more times than the
    infrastructure-error limit, while the other runs keep going."""
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="p" * 64)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    smoke_submits = len(backend.submitted)
    backend.pending_submits = 7  # above MAX_INFRA_ERRORS (5)
    study = await _drive(pipeline, study_id)
    assert study.status == "CLASSIFIED" and study.execution_complete
    runs = await _runs(pipeline, study_id)
    assert all(r.status == "DONE" and r.infra_errors == 0 for r in runs)
    assert len(backend.submitted) - smoke_submits == len(runs)  # one sandbox per run, no more
    assert backend.pending_submits == 0


async def test_a_transient_poll_error_does_not_fail_the_study(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="j" * 64)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    original = backend.poll
    failures = {"left": 3}

    async def flaky(ref: str, offset: int):  # type: ignore[no-untyped-def]
        if failures["left"]:
            failures["left"] -= 1
            raise ConnectionError("the backend is unreachable")
        return await original(ref, offset)

    monkeypatch.setattr(backend, "poll", flaky)
    study = await _drive(pipeline, study_id)
    assert study.status == "CLASSIFIED" and study.execution_complete
    assert all(r.status == "DONE" and r.infra_errors == 0 for r in await _runs(pipeline, study_id))


async def test_the_budget_gate_asks_once_and_approval_raises_the_budget(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="k" * 64)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.budget_usd = Decimal("0.01")
        row.spent_usd = Decimal("0.02")  # over budget already: any billed run needs approval
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    await pipeline.advance(study_id)
    study = await _get(pipeline, study_id)
    assert study.status == "AWAITING_APPROVAL"
    async with pipeline.sessions() as session:
        plan = await session.scalar(
            select(ExperimentPlan).order_by(ExperimentPlan.created_at.desc())
        )
    assert plan is not None and plan.approval_state == "pending"
    assert any("study budget" in r.get("text", "") for r in plan.approval_reasons)
    with pytest.raises(Exception, match="before the plan's runs start"):
        await _approve(pipeline, settings, study_id, owner, overrides={"x": 1})
    await _approve(pipeline, settings, study_id, owner)
    study = await _get(pipeline, study_id)
    assert study.budget_usd >= Decimal("0.02")
    async with pipeline.sessions() as session:
        audit = (
            await session.scalars(select(AuditLog).where(AuditLog.action == "plan.approved"))
        ).all()
    assert audit[-1].data["budget_usd"] == str(study.budget_usd)


async def test_the_stage_cap_blocks_and_active_runs_are_settled(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="l" * 64)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    backend.queue(*[Script(polls=50) for _ in range(2)])  # two long runs stay active
    await pipeline.advance(study_id)  # starts the first runs
    assert pipeline.execution is not None
    pipeline.execution.settings = settings.model_copy(update={"compute_stage_cap_usd": Decimal(0)})
    async with pipeline.sessions.begin() as session:
        session.add(
            ComputeLedgerEntry(
                study_id=None,
                run_id=None,
                provider="modal",
                usd=Decimal("0.01"),
                basis="estimated_from_rates",
                detail={"stage": settings.compute_stage},
            )
        )
    for _ in range(10):  # until a slot frees and the next start meets the cap
        await pipeline.advance(study_id)
        if (await _get(pipeline, study_id)).status != "EXECUTING":
            break
    study = await _get(pipeline, study_id)
    assert study.status == "BLOCKED" and "compute cap" in (study.failure_reason or "")
    for _ in range(5):
        await pipeline.advance(study_id)  # the settle path
    runs = await _runs(pipeline, study_id)
    assert not [r for r in runs if r.status in {"QUEUED", "RUNNING"}]
    cancelled = [r for r in runs if r.status == "CANCELLED"]
    assert cancelled and all(r.failure_class == "cancelled" for r in cancelled)


async def test_a_rerun_is_guarded_and_audited(pipeline: Pipeline, settings: Settings) -> None:
    from app.studies.execution_views import rerun

    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="m" * 64)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    # A re-run is allowed while the Study executes (after classification it is Stage 5's
    # "revise and re-run"): take the first finished run while others are still going.
    for _ in range(40):
        await pipeline.advance(study_id)
        finished = [r for r in await _runs(pipeline, study_id) if r.status == "DONE"]
        if finished:
            break
    assert (await _get(pipeline, study_id)).status == "EXECUTING"
    done = finished[0]
    async with pipeline.sessions() as session:
        fresh = await rerun(
            session, pipeline.events, owner_id=owner, study_id=study_id, run_id=done.id
        )
    async with pipeline.sessions() as session:
        with pytest.raises(Exception, match="already queued"):
            await rerun(session, pipeline.events, owner_id=owner, study_id=study_id, run_id=done.id)
    study = await _drive(pipeline, study_id)
    assert study.execution_complete
    rows = {r.id: r for r in await _runs(pipeline, study_id)}
    assert rows[fresh.id].status == "DONE" and rows[fresh.id].reused_from_run_id is None
    async with pipeline.sessions() as session:
        audit = await session.scalar(select(AuditLog).where(AuditLog.action == "run.rerun"))
        verdicts = (await session.scalars(select(VerdictRow))).all()
    assert audit is not None
    # One sample per seed (reviewer M3): the re-run supersedes the original in every verdict.
    used = {str(r) for v in verdicts for r in v.run_ids}
    assert str(fresh.id) in used and str(done.id) not in used
    for v in verdicts:
        if v.stats.get("n") is not None and v.run_ids:
            assert v.stats["n"] <= len({rows[UUID(str(r))].seed for r in v.run_ids})


# ---------------------------------------------------------------- reviewer re-check (Stage 3)
async def test_a_queued_run_whose_submit_happened_is_cancelled_when_the_study_ends(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="n" * 64)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    backend.fail_after_submit = 1  # submitted, then the worker "died" before recording it
    await pipeline.advance(study_id)
    queued = [r for r in await _runs(pipeline, study_id) if r.status == "QUEUED"]
    assert queued and queued[0].sandbox_ref is None
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.status = "CANCELLED"
    for _ in range(5):
        await pipeline.advance(study_id)
    ref = backend.by_run[str(queued[0].id)].ref
    assert backend.sandboxes[ref].cancelled and backend.sandboxes[ref].cleaned
    assert not [r for r in await _runs(pipeline, study_id) if r.status in {"QUEUED", "RUNNING"}]


async def test_a_run_cancelled_while_its_sandbox_is_being_created_waits_for_it(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Security review H1 (Stage 7): ending such a run at once left the sandbox, handed back
    later, running unwatched and uncharged. The run waits for its creation, then is ended."""
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="q" * 64)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    backend.pending_submits = 4
    await pipeline.advance(study_id)  # the first run's creation is now in flight
    queued = [r for r in await _runs(pipeline, study_id) if r.status == "QUEUED"]
    assert queued and queued[0].sandbox_ref is None
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.status = "CANCELLED"
    await pipeline.advance(study_id)
    waiting = {r.id: r.status for r in await _runs(pipeline, study_id)}
    assert waiting[queued[0].id] == "QUEUED"  # not ended while its sandbox may still appear
    for _ in range(6):
        await pipeline.advance(study_id)
    assert not [r for r in await _runs(pipeline, study_id) if r.status in {"QUEUED", "RUNNING"}]
    # Security review M-A: the sandbox it had is charged to the Study, at its plan's hardware.
    async with pipeline.sessions() as session:
        charged = (
            await session.scalars(
                select(ComputeLedgerEntry).where(ComputeLedgerEntry.run_id == queued[0].id)
            )
        ).all()
    assert len(charged) == 1 and charged[0].usd > 0
    assert charged[0].detail["wall_s"] == backend.reaped_wall_s


@pytest.mark.parametrize("cancel_fails", [False, True])
async def test_a_run_given_up_while_its_sandbox_is_being_created_is_charged_its_worst_case(
    pipeline: Pipeline,
    settings: Settings,
    backend: FakeBackend,
    monkeypatch: pytest.MonkeyPatch,
    cancel_fails: bool,
) -> None:
    """Security review M-A: infrastructure errors end the run while a creation is in flight;
    its cost cannot be known yet, so the worst case (timeout + 60 s) is charged now."""
    study_id, owner = await _study(
        pipeline, "cc5_fabricated", sha=("s" if cancel_fails else "r") * 64
    )
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    backend.pending_submits = 1
    await pipeline.advance(study_id)  # the first run's creation is now in flight
    queued = [r for r in await _runs(pipeline, study_id) if r.status == "QUEUED"]
    assert len(queued) == 1
    backend.pending_submits = 99  # cancel keeps finding it in flight

    async def broken(spec: Any) -> Any:
        raise ConnectionError("Modal is unreachable")

    monkeypatch.setattr(backend, "submit", broken)
    if cancel_fails:  # Modal unreachable for the cancel too (security re-review, LOW 1)
        monkeypatch.setattr(backend, "cancel_run", broken)
    for _ in range(8):
        await pipeline.advance(study_id)
    async with pipeline.sessions() as session:
        run = await session.get(Run, queued[0].id)
        charged = (
            await session.scalars(
                select(ComputeLedgerEntry).where(ComputeLedgerEntry.run_id == queued[0].id)
            )
        ).all()
    assert run is not None and run.status == "FAILED" and run.failure_class == "infra"
    assert len(charged) == 1 and charged[0].usd > 0
    assert charged[0].detail["wall_s"] > 60  # the entry's timeout + 60 s, not a guess below it


async def test_cleanup_happens_after_the_end_is_committed_and_errors_are_kept(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="o" * 64)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    backend.queue(Script(outcome=Outcome.CRASH, polls=3))
    seen: list[str] = []
    original = backend.cleanup

    async def cleanup(ref: str) -> None:
        async with pipeline.sessions() as session:
            row = await session.scalar(select(Run).where(Run.sandbox_ref == ref))
        seen.append(row.status if row else "?")
        await original(ref)

    monkeypatch.setattr(backend, "cleanup", cleanup)
    await _drive(pipeline, study_id)
    assert seen and all(status in {"DONE", "FAILED", "CANCELLED"} for status in seen)
    crashed = [r for r in await _runs(pipeline, study_id) if r.failure_class == "crash"]
    assert crashed and "RuntimeError: boom" in (crashed[0].failure_detail or "")


async def test_approval_counts_the_runs_in_flight(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """A gate reached mid-run: approving reserves every open run, the ones in flight too."""
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="p" * 64)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    backend.queue(*[Script(polls=40) for _ in range(4)])  # four long runs stay in flight
    await pipeline.advance(study_id)
    async with pipeline.sessions.begin() as session:
        runs = (await session.scalars(select(Run).where(Run.study_id == study_id))).all()
        assert any(r.status == RunStatus.RUNNING.value for r in runs)
        open_runs = [r for r in runs if r.status in {"PLANNED", "QUEUED", "RUNNING"}]
        for run in runs:
            run.est_cost_usd = Decimal("0.30")
        # The gate as the budget check leaves it: the Study waits, its plan pending again.
        row = await session.get(Study, study_id)
        assert row is not None
        row.status = StudyStatus.AWAITING_APPROVAL.value
        plan = await session.scalar(
            select(ExperimentPlan).where(ExperimentPlan.revision_id == row.current_revision_id)
        )
        assert plan is not None
        plan.approval_state = ApprovalState.PENDING.value
    await _approve(pipeline, settings, study_id, owner)
    study = await _get(pipeline, study_id)
    assert study.budget_usd >= Decimal("0.30") * len(open_runs)


async def test_a_forged_end_record_never_lowers_cost_or_hides_a_timeout(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """The experiment shares stdout with the harness: its telemetry is never trusted for time."""
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="r" * 64)
    await pipeline.advance(study_id)
    backend.queue(Script(outcome=Outcome.TIMEOUT, wall_s=300.0, forged_end=True))
    await _approve(pipeline, settings, study_id, owner)
    await _drive(pipeline, study_id)
    forged = [r for r in await _runs(pipeline, study_id) if r.failure_class == "timeout"]
    assert forged, "the forged end record hid the timeout"
    assert forged[0].wall_s == pytest.approx(300.0)  # the backend's time, not the record's 0 s
    assert forged[0].hardware_reported.get("harness_wall_s") == 0.0  # kept, labelled, unused


async def test_a_waiting_tick_reconciles_a_queued_run_without_a_second_submit(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="s" * 64)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    backend.fail_after_submit = 1  # submitted, then the worker "died" before recording it
    await pipeline.advance(study_id)
    queued = [r for r in await _runs(pipeline, study_id) if r.status == "QUEUED"]
    assert queued and queued[0].sandbox_ref is None
    submits = len(backend.submitted)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.status = StudyStatus.AWAITING_APPROVAL.value
        budget = row.budget_usd
    await pipeline.advance(study_id)
    run = next(r for r in await _runs(pipeline, study_id) if r.id == queued[0].id)
    assert run.status in {"RUNNING", "DONE"}
    assert run.sandbox_ref == backend.by_run[str(run.id)].ref
    assert len(backend.submitted) == submits  # attached to the same sandbox, none started
    assert (await _get(pipeline, study_id)).budget_usd == budget


async def test_one_approval_at_the_budget_gate_lets_the_runs_start(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Security round 2 R2-M1: the approval reserves what the budget check demands (each run's
    worst case in one sandbox), so approving once never leaves the Study looping at the gate."""
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="kk" * 32)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.budget_usd = Decimal("0.00")  # every billed run needs an approval
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)  # the plan
    approvals = 0
    for _ in range(200):
        study = await _get(pipeline, study_id)
        if study.status == "AWAITING_APPROVAL":
            approvals += 1
            assert approvals <= 1, "the Study asked again after an approval: the gate loops"
            await _approve(pipeline, settings, study_id, owner)
            continue
        if study.status not in {"EXECUTING", "COMPARING", "DIAGNOSING"}:
            break
        await pipeline.advance(study_id)
    study = await _get(pipeline, study_id)
    assert approvals == 1 and study.execution_complete
    async with pipeline.sessions() as session:
        audit = (
            await session.scalars(select(AuditLog).where(AuditLog.action == "plan.approved"))
        ).all()
    assert audit[-1].data["actor"] == "owner"


async def test_an_approval_over_a_ceiling_is_refused_before_anything_changes(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Security round 3: a script's budget ceiling refuses, it never just stops afterwards."""
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="kc" * 32)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.budget_usd = Decimal("0.00")
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    for _ in range(20):
        if (await _get(pipeline, study_id)).status == "AWAITING_APPROVAL":
            break
        await pipeline.advance(study_id)
    before = await _get(pipeline, study_id)
    assert before.status == "AWAITING_APPROVAL"
    async with pipeline.sessions() as session:
        with pytest.raises(Exception, match="over the ceiling"):
            await decide_plan(
                session,
                pipeline.events,
                settings,
                owner_id=owner,
                study_id=study_id,
                approve=True,
                actor="test script",
                max_budget_usd=Decimal("0.00"),
            )
    after = await _get(pipeline, study_id)
    assert after.status == "AWAITING_APPROVAL" and after.budget_usd == before.budget_usd
    async with pipeline.sessions() as session:
        plan = await session.scalar(
            select(ExperimentPlan).order_by(ExperimentPlan.created_at.desc())
        )
    assert plan is not None and plan.approval_state == "pending"


async def test_a_ceiling_below_the_study_budget_refuses_before_any_run_starts(
    pipeline: Pipeline, settings: Settings
) -> None:
    """Security re-audit N-2 and N-3: the approver's ceiling holds before runs start too, and a
    ceiling that is not a finite amount never disables it."""
    from app.core.errors import ConflictError

    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="kd" * 32)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.budget_usd = Decimal("10.00")
    await pipeline.advance(study_id)
    for ceiling, message in (
        (Decimal("1.00"), "over the ceiling"),
        (Decimal("Infinity"), "finite"),
    ):
        async with pipeline.sessions() as session:
            with pytest.raises(ConflictError, match=message):
                await decide_plan(
                    session, pipeline.events, settings, owner_id=owner, study_id=study_id,
                    approve=True, actor="test script", max_budget_usd=ceiling,
                )  # fmt: skip
    assert (await _get(pipeline, study_id)).status == "AWAITING_APPROVAL"
    assert not await _runs(pipeline, study_id)


async def test_a_plan_that_runs_nothing_cannot_be_approved(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Stage 7 (found by the E3/E4 evaluation): CC2 without a probe needs both rates. Approving
    its empty plan used to leave the Study EXECUTING for ever; now it is refused before anything
    changes, and denying it ends the Study BLOCKED."""
    study_id, owner = await _study(pipeline, "cc2_sir", sha="e0" * 32)
    await pipeline.advance(study_id)
    assert (await _get(pipeline, study_id)).status == "AWAITING_APPROVAL"
    async with pipeline.sessions() as session:
        with pytest.raises(ConflictError, match=r"runs nothing: it needs .*transmission_rate"):
            await decide_plan(
                session, pipeline.events, settings, owner_id=owner, study_id=study_id,
                approve=True,
            )  # fmt: skip
    assert (await _get(pipeline, study_id)).status == "AWAITING_APPROVAL"
    async with pipeline.sessions() as session:
        await decide_plan(
            session, pipeline.events, settings, owner_id=owner, study_id=study_id, approve=False
        )
    assert (await _get(pipeline, study_id)).status == "BLOCKED"


async def test_an_execution_already_approved_with_nothing_to_run_ends(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """A Study stuck before the fix (an empty plan approved) ends its execution and is compared:
    every target is reported as not run."""
    study_id, _ = await _study(pipeline, "cc2_sir", sha="e1" * 32)
    await pipeline.advance(study_id)
    smoke = len(backend.submitted)  # the L0 smoke run of code generation
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        plan = await session.scalar(
            select(ExperimentPlan).where(ExperimentPlan.revision_id == study.current_revision_id)
        )
        assert plan is not None and plan.entries == []
        plan.approval_state = "approved"
        study.status = "EXECUTING"
    study = await _drive(pipeline, study_id)
    assert study.status not in {"EXECUTING", "AWAITING_APPROVAL"}
    assert len(backend.submitted) == smoke  # nothing ran


async def test_a_repositorys_readme_notes_are_shown_with_the_code_and_the_result(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Stage 7 (Stage 6 known issue): repository mode stored the README's own disclaimer but
    showed it nowhere. It is now on the implementation and a warning of the report."""
    from app.studies.reports import load_report

    study_id, owner = await _study(pipeline, "cc1_mlp", sha="e2" * 32)
    await pipeline.advance(study_id)
    note = "This re-implementation is not intended for reproduction of the results reported."
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        revision = await session.get(Revision, study.current_revision_id)
        assert revision is not None
        implementation = await session.get(Implementation, revision.implementation_id)
        assert implementation is not None
        implementation.generator = {
            **implementation.generator,
            "repository": {
                "name": "repo",
                "source": "github.com/x/repo at abc",
                "readme_notes": [note],
            },
        }
    await _approve(pipeline, settings, study_id, owner)
    assert (await _drive(pipeline, study_id)).status == "CLASSIFIED"
    async with pipeline.sessions() as session:
        view = await load_execution(session, owner_id=owner, study_id=study_id)
        report = await load_report(session, owner_id=owner, study_id=study_id)
    assert view.implementation is not None and view.implementation.repository is not None
    assert view.implementation.repository.readme_notes == [note]
    assert any(note in w and "github.com/x/repo" in w for w in report.report.warnings)
