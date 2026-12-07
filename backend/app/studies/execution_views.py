"""Read models for the execution part of a Study (run detail, plan, implementation)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compare.mapping import TargetData
from app.contracts.events import AgentName, EventIn, EventType
from app.contracts.execution import (
    ApprovalState,
    ArtifactOut,
    BundleFileOut,
    ComputeBackendName,
    CostBasis,
    EnvironmentOut,
    ExecutionOut,
    FailureClass,
    Fidelity,
    ImplementationChoiceOut,
    ImplementationOut,
    MetricSeriesOut,
    NotRun,
    PlanEntry,
    PlanOut,
    RepositoryOut,
    ReusedFrom,
    RunDetailOut,
    RunOut,
    RunPurpose,
    RunStatus,
)
from app.core.artifacts import ArtifactStore
from app.core.audit import record_audit
from app.core.errors import ConflictError, NotFoundError
from app.core.events import EventStore
from app.db.models import (
    Environment,
    ExperimentPlan,
    Implementation,
    MetricSeries,
    Revision,
    Run,
    RunArtifact,
    Study,
    Target,
)
from app.studies.execution import BYPASS_CACHE, split_artifacts_note
from app.studies.naming import experiment_names, experiment_of, metric_labels
from app.studies.states import StudyStatus

LOG_TAIL_BYTES: Final = 16_000


async def _owned_study(session: AsyncSession, owner_id: UUID, study_id: UUID) -> Study:
    study = await session.get(Study, study_id)
    if study is None or study.owner_id != owner_id or study.is_fake or study.delete_requested_at:
        raise NotFoundError("study not found")
    return study


def hardware_summary(hardware: dict[str, Any], backend: str | None) -> str:
    parts = [backend or "unknown backend"]
    cpu = hardware.get("cpu_limit") or hardware.get("cpu")
    if cpu:
        parts.append(f"{cpu:g} CPU" if isinstance(cpu, int | float) else f"{cpu} CPU")
    if hardware.get("gpu"):
        parts.append(str(hardware["gpu"]))
    return ", ".join(parts)


@dataclass(frozen=True)
class ReuseSource:
    """Where a reused run's result came from: the live source run, or the record kept of it."""

    run_id: UUID
    ended_at: datetime | None
    hardware: str
    deleted: bool


def reuse_source(run: Run, origin: Run | None) -> ReuseSource | None:
    """The source of a reused run. The source run may have been deleted with its Study; the
    record written then (`Run.reuse_origin`) is used, so a cached result is always labelled."""
    if origin is not None:
        return ReuseSource(
            origin.id,
            origin.ended_at,
            hardware_summary(origin.hardware or {}, origin.backend),
            False,
        )
    kept = run.reuse_origin
    if not isinstance(kept, dict):
        return None
    try:
        run_id = UUID(str(kept.get("run_id")))
        ended = datetime.fromisoformat(kept["ended_at"]) if kept.get("ended_at") else None
    except (ValueError, TypeError):
        return None
    hardware = kept.get("hardware")
    return ReuseSource(
        run_id,
        ended,
        hardware_summary(hardware if isinstance(hardware, dict) else {}, kept.get("backend")),
        True,
    )


def _reused_from(run: Run, origin: Run | None) -> ReusedFrom | None:
    source = reuse_source(run, origin)
    if source is None:
        return None
    when = (
        source.ended_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if source.ended_at else "?"
    )
    gone = ", since deleted" if source.deleted else ""
    return ReusedFrom(
        run_id=source.run_id,
        ended_at=source.ended_at,
        hardware=source.hardware,
        label=f"reused from run {str(source.run_id)[:8]}{gone} ({when}, {source.hardware})",
    )


def run_out(run: Run, origin: Run | None = None, names: dict[str, str] | None = None) -> RunOut:
    return RunOut(**_run_fields(run, origin, names))


def _run_fields(
    run: Run, origin: Run | None, names: dict[str, str] | None = None
) -> dict[str, Any]:
    failure_detail, artifacts_note = split_artifacts_note(run.failure_detail)
    return {
        "id": run.id,
        "entry_key": run.entry_key,
        "purpose": RunPurpose(run.purpose),
        "status": RunStatus(run.status),
        "fidelity": Fidelity(run.fidelity) if run.fidelity else None,
        "seed": run.seed,
        "backend": ComputeBackendName(run.backend) if run.backend else None,
        "comparable": run.comparable,
        "comparable_reason": run.comparable_reason,
        "cost_usd": run.cost_usd,
        "cost_basis": CostBasis(run.cost_basis),
        "est_cost_usd": run.est_cost_usd,
        "started_at": run.started_at,
        "ended_at": run.ended_at,
        "wall_s": run.wall_s,
        "failure_class": FailureClass(run.failure_class) if run.failure_class else None,
        "failure_detail": failure_detail,
        "reused_from": _reused_from(run, origin),
        "implementation_id": run.implementation_id,
        "artifacts_note": artifacts_note,
        "experiment_name": (names or {}).get(experiment_of(run.entry_key) or ""),
    }


def plan_out(row: ExperimentPlan) -> PlanOut:
    reasons = [r for r in row.approval_reasons if isinstance(r, dict)]
    return PlanOut(
        id=row.id,
        approval_state=ApprovalState(row.approval_state),
        est_cost_usd=row.est_cost_usd,
        entries=[PlanEntry.model_validate(e) for e in row.entries],
        not_run=[NotRun.model_validate(n) for n in row.not_run],
        approval_reasons=[str(r["text"]) for r in reasons if r.get("kind") == "reason"],
        implementation_choices=[
            ImplementationChoiceOut(**{k: v for k, v in r.items() if k != "kind"})
            for r in reasons
            if r.get("kind") == "choice"
        ],
        needed_values=[str(r["path"]) for r in reasons if r.get("kind") == "needed"],
        decided_at=row.decided_at,
        created_at=row.created_at,
    )


async def load_execution(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> ExecutionOut:
    study = await _owned_study(session, owner_id, study_id)
    plan = implementation = None
    environment = None
    runs: list[Run] = []
    origins: dict[UUID, Run] = {}
    if study.current_revision_id is not None:
        revision = await session.get(Revision, study.current_revision_id)
        plan = await session.scalar(
            select(ExperimentPlan)
            .where(
                ExperimentPlan.revision_id == study.current_revision_id,
                ExperimentPlan.inference_study_id.is_(None),  # not an inference plan
                ExperimentPlan.lab.is_(False),  # never a Lab plan (Stage 7)
            )
            .order_by(ExperimentPlan.created_at.desc())
            .limit(1)
        )
        if revision is not None and revision.implementation_id is not None:
            implementation = await session.get(Implementation, revision.implementation_id)
            if implementation is not None and implementation.environment_id is not None:
                environment = await session.get(Environment, implementation.environment_id)
        if plan is not None:
            runs = list(
                (
                    await session.scalars(
                        select(Run).where(Run.plan_id == plan.id).order_by(Run.created_at, Run.seed)
                    )
                ).all()
            )
            wanted = {r.reused_from_run_id for r in runs if r.reused_from_run_id}
            if wanted:
                found = await session.scalars(select(Run).where(Run.id.in_(wanted)))
                origins = {r.id: r for r in found.all()}
    names = experiment_names(plan.entries) if plan is not None else {}
    return ExecutionOut(
        study_id=study.id,
        status=study.status,
        execution_complete=study.execution_complete,
        notice=None,
        run_scope=study.run_scope,
        budget_usd=study.budget_usd,
        spent_usd=study.spent_usd,
        plan=plan_out(plan) if plan is not None else None,
        implementation=_implementation_out(implementation, environment),
        experiment_names=names,
        runs=[
            run_out(r, origins.get(r.reused_from_run_id) if r.reused_from_run_id else None, names)
            for r in runs
        ],
    )


def _implementation_out(
    row: Implementation | None, environment: Environment | None
) -> ImplementationOut | None:
    if row is None:
        return None
    return ImplementationOut(
        id=row.id,
        content_hash=row.content_hash,
        files=[
            BundleFileOut(name=f["name"], bytes=f["bytes"], sha256=f["sha256"]) for f in row.files
        ],
        repair_rounds=row.repair_rounds,
        l0_status=row.l0_status,
        replayed=bool(row.generator.get("replayed")),
        turns=row.generator.get("turns"),
        environment=EnvironmentOut(
            lock_hash=environment.lock_hash,
            image_ref=environment.image_ref,
            image_digest=environment.image_digest,
            packages=list(environment.packages),
        )
        if environment is not None
        else None,
        repository=repository_of(row),
        origin="repository" if row.origin == "repository" else "generated",
        failure_reason=row.failure_reason,
        created_at=row.created_at,
    )


def implementation_out(
    row: Implementation | None, environment: Environment | None
) -> ImplementationOut | None:
    """Public name for the Code tab (app/studies/implementation_files.py)."""
    return _implementation_out(row, environment)


def repository_of(row: Implementation) -> RepositoryOut | None:
    """What a repository-mode implementation records about its source (Stage 6), or None."""
    repo = row.generator.get("repository")
    if not isinstance(repo, dict) or not repo.get("name"):
        return None
    return RepositoryOut(
        name=str(repo["name"]),
        source=str(repo.get("source") or ""),
        readme_notes=[str(n) for n in repo.get("readme_notes") or []],
    )


async def load_run(
    session: AsyncSession, artifacts: ArtifactStore, *, owner_id: UUID, study_id: UUID, run_id: UUID
) -> RunDetailOut:
    await _owned_study(session, owner_id, study_id)
    run = await session.get(Run, run_id)
    if run is None or run.study_id != study_id:
        raise NotFoundError("run not found")
    origin = await session.get(Run, run.reused_from_run_id) if run.reused_from_run_id else None
    source = origin or run
    series = (
        await session.scalars(select(MetricSeries).where(MetricSeries.run_id == run.id))
    ).all()
    files = (
        await session.scalars(
            select(RunArtifact).where(RunArtifact.run_id == source.id).order_by(RunArtifact.name)
        )
    ).all()
    logs = [f for f in files if f.kind == "log"]
    environment = await session.get(Environment, run.environment_id) if run.environment_id else None
    tail = b""
    for item in reversed(logs):
        tail = await artifacts.get_bytes(item.object_key) + tail
        if len(tail) >= LOG_TAIL_BYTES:
            break
    plan = await session.get(ExperimentPlan, run.plan_id) if run.plan_id else None
    targets = (await session.scalars(select(Target).where(Target.study_id == study_id))).all()
    labels = metric_labels(
        [(s.name, s.split) for s in series],
        [
            TargetData(str(t.id), t.kind, t.description, t.metric, t.split, t.primary, t.testable)
            for t in targets
        ],
    )
    names = experiment_names(plan.entries) if plan is not None else {}
    return RunDetailOut(
        **_run_fields(run, origin, names),
        cache_key=run.cache_key,
        config=run.config,
        config_diff=list(run.config_diff),
        hardware=run.hardware,
        hardware_reported=run.hardware_reported,
        limits=run.limits,
        image_digest=run.image_digest,
        packages=list(environment.packages) if environment else [],
        dataset_checksums=run.dataset_checksums,
        manifest=run.manifest,
        metric_series=[_series_out(s, labels.get((s.name, s.split))) for s in series],
        artifacts=[
            ArtifactOut(name=f.name, sha256=f.sha256, bytes=f.bytes)
            for f in files
            if f.kind != "log"
        ],
        artifacts_truncated=source.artifacts_truncated,
        log_tail=tail[-LOG_TAIL_BYTES:].decode(errors="replace"),
        log_truncated=source.log_truncated,
        telemetry_rejected=source.telemetry_rejected,
    )


def _series_out(row: MetricSeries, label: str | None = None) -> MetricSeriesOut:
    values = [v if math.isfinite(v) else None for v in row.values]
    return MetricSeriesOut(
        name=row.name,
        split=row.split,
        steps=list(row.steps),
        values=values,
        nonfinite=sum(v is None for v in values),
        label=label,
    )


async def rerun(
    session: AsyncSession,
    events: EventStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    run_id: UUID,
) -> RunOut:
    """One-click re-run: a new run of the same plan entry and seed that bypasses the cache.

    Only for a finished run of the Study's current plan, while the Study is executing, and only
    once at a time for the same entry and seed.
    """
    study = await session.get(Study, study_id, with_for_update=True)
    if study is None or study.owner_id != owner_id or study.is_fake or study.delete_requested_at:
        raise NotFoundError("study not found")
    if StudyStatus(study.status) is not StudyStatus.EXECUTING:
        raise ConflictError("runs can be re-run only while the Study is executing")
    run = await session.get(Run, run_id)
    if run is None or run.study_id != study_id:
        raise NotFoundError("run not found")
    current = await session.scalar(
        select(ExperimentPlan.id)
        .where(
            ExperimentPlan.revision_id == study.current_revision_id,
            ExperimentPlan.lab.is_(False),  # never a Lab plan (Stage 7)
        )
        .order_by(ExperimentPlan.created_at.desc())
        .limit(1)
    )
    if run.plan_id != current:
        raise ConflictError("only runs of the current plan can be re-run")
    if run.status not in {RunStatus.DONE.value, RunStatus.FAILED.value}:
        raise ConflictError("only a finished run can be re-run")
    pending = await session.scalar(
        select(Run.id)
        .where(
            Run.plan_id == run.plan_id,
            Run.entry_key == run.entry_key,
            Run.seed == run.seed,
            Run.status.in_(
                [RunStatus.PLANNED.value, RunStatus.QUEUED.value, RunStatus.RUNNING.value]
            ),
        )
        .limit(1)
    )
    if pending is not None:
        raise ConflictError("a re-run of this run is already queued")
    fresh = Run(
        revision_id=run.revision_id,
        study_id=run.study_id,
        plan_id=run.plan_id,
        entry_key=run.entry_key,
        implementation_id=run.implementation_id,
        environment_id=run.environment_id,
        purpose=run.purpose,
        status=RunStatus.PLANNED.value,
        seed=run.seed,
        fidelity=run.fidelity,
        config=run.config,
        config_diff=run.config_diff,
        comparable=run.comparable,
        comparable_reason=run.comparable_reason,
        est_cost_usd=run.est_cost_usd,
        cache_key=BYPASS_CACHE,
    )
    session.add(fresh)
    await session.flush()
    study.execution_complete = False
    study.next_step_at = datetime.now(UTC)
    record_audit(
        session,
        action="run.rerun",
        user_id=owner_id,
        target=str(fresh.id),
        data={"study": str(study.id), "of_run": str(run.id), "cache": "bypassed"},
    )
    stored = await events.append_in_session(
        session,
        EventIn(
            run_id=study.id,
            paper_id=study.paper_id,
            agent=AgentName.RUNNER,
            type=EventType.LEDGER_UPDATED,
            payload={"rerun_of": str(run.id), "run_id": str(fresh.id), "cache": "bypassed"},
        ),
    )
    await session.commit()
    await events.publish_committed([stored])
    await session.refresh(fresh)
    return run_out(fresh)
