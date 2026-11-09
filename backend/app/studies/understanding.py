"""Read a Study's checked understanding, and let its owner confirm the targets."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.events import AgentName, EventIn, EventType
from app.contracts.extraction import MethodSpec, ReproducibilityProfile
from app.contracts.studies import StudyTransitionPayload
from app.contracts.understanding import (
    EvidenceOut,
    ExtractionInfo,
    FigureOut,
    ParameterOut,
    SeriesOut,
    StudyUnderstanding,
    TargetOut,
)
from app.core.audit import record_audit
from app.core.errors import AppError, ConflictError
from app.core.events import EventStore
from app.db.models import (
    Evidence,
    Figure,
    FigureSeries,
    MethodSpecRecord,
    Parameter,
    ParameterSet,
    Study,
    Target,
)
from app.studies.service import get_study
from app.studies.states import StudyStatus, assert_transition


def _spec_evidence_ids(spec: MethodSpec) -> set[UUID]:
    items = [
        spec.objective,
        *spec.datasets,
        spec.model,
        spec.objective_fn,
        spec.optimization,
        spec.evaluation,
        *spec.experiments,
    ]
    items += [item for item in (spec.initialization, spec.environment) if item is not None]
    return {evidence_id for item in items for evidence_id in item.evidence_ids}


def _evidence_out(row: Evidence) -> EvidenceOut:
    rects = row.data.get("rects") or ([row.bbox] if row.bbox else [])
    return EvidenceOut(
        id=row.id,
        kind=row.type,
        page=row.page,
        bbox=row.bbox,
        rects=rects,
        text=row.quote or row.content,
        verified=row.verified,
    )


def _parameter_out(row: Parameter) -> ParameterOut:
    return ParameterOut(
        id=row.id,
        path=row.path,
        value=row.value,
        label=row.label,
        evidence_ids=row.evidence_ids,
        confidence=row.confidence,
        inferable=row.inferable,
        alternatives=row.alternatives,
        impact=row.impact,
        rationale=row.rationale,
        default_source=row.default_source,
    )


def _target_out(row: Target) -> TargetOut:
    return TargetOut(
        id=row.id,
        kind=row.kind,
        description=row.description,
        metric=row.metric,
        split=row.split,
        observed=row.observed,
        sigma=row.sigma,
        primary=row.primary,
        testable=row.testable,
        role=row.role,
        evidence_id=row.evidence_id,
        confirmed_at=row.confirmed_at,
    )


async def _figures(session: AsyncSession, paper_id: UUID) -> list[FigureOut]:
    figures = list((await session.scalars(select(Figure).where(Figure.paper_id == paper_id))).all())
    series_rows = await session.scalars(
        select(FigureSeries).where(FigureSeries.figure_id.in_([f.id for f in figures]))
    )
    by_figure: dict[UUID, list[SeriesOut]] = defaultdict(list)
    for row in series_rows:
        by_figure[row.figure_id].append(
            SeriesOut(
                id=row.id,
                label=row.label,
                xs=row.xs,
                ys=row.ys,
                sigma=row.sigma,
                method=row.method,
                confirmed=row.confirmed_by is not None,
            )
        )
    return [
        FigureOut(
            id=figure.id,
            evidence_id=figure.evidence_id,
            reference=figure.axes.get("reference"),
            kind=figure.kind,
            y_scale=figure.axes["y"]["scale"],
            series=by_figure[figure.id],
        )
        for figure in figures
    ]


async def load_understanding(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID
) -> StudyUnderstanding:
    study = await get_study(session, owner_id=owner_id, study_id=study_id)
    if study.profile is None:
        return StudyUnderstanding(
            profile=None,
            extraction=None,
            method_spec=None,
            parameters=[],
            targets=[],
            evidence=[],
            figures=[],
        )
    record = await session.scalar(
        select(MethodSpecRecord)
        .where(MethodSpecRecord.study_id == study.id)
        .order_by(MethodSpecRecord.version.desc())
        .limit(1)
    )
    ledger = await session.scalar(
        select(ParameterSet)
        .where(ParameterSet.study_id == study.id)
        .order_by(ParameterSet.created_at.desc())
        .limit(1)
    )
    if record is None or ledger is None:
        raise ConflictError("this Study's extraction is incomplete")
    spec = MethodSpec.model_validate(record.spec)
    profile = ReproducibilityProfile.model_validate(study.profile["profile"])
    info = study.profile["extraction"]
    parameters = list(
        (
            await session.scalars(
                select(Parameter).where(Parameter.set_id == ledger.id).order_by(Parameter.path)
            )
        ).all()
    )
    targets = list(
        (
            await session.scalars(
                select(Target).where(Target.study_id == study.id).order_by(Target.created_at)
            )
        ).all()
    )
    figures = await _figures(session, study.paper_id)
    wanted = _spec_evidence_ids(spec) | set(profile.evidence_ids)
    wanted |= {evidence_id for row in parameters for evidence_id in row.evidence_ids}
    wanted |= {row.evidence_id for row in targets}
    wanted |= {figure.evidence_id for figure in figures}
    evidence = await session.scalars(select(Evidence).where(Evidence.id.in_(wanted)))
    return StudyUnderstanding(
        profile=profile,
        extraction=ExtractionInfo(
            model=info["model"],
            recorded_at=info["recorded_at"],
            reused=info["reused"],
            rejected_quotes=len(info["rejected_quotes"]),
            dropped_targets=info["dropped_targets"],
            conflicts=info["conflicts"],
            warnings=info["warnings"],
        ),
        method_spec=spec,
        parameters=[_parameter_out(row) for row in parameters],
        targets=[_target_out(row) for row in targets],
        evidence=[_evidence_out(row) for row in evidence],
        figures=figures,
    )


async def confirm_targets(
    session: AsyncSession,
    events: EventStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    target_ids: list[UUID],
) -> Study:
    """Record the owner's confirmation and move on to PLANNING, where Stage 2 stops."""
    await get_study(session, owner_id=owner_id, study_id=study_id)  # 404 for anyone else
    study = await session.get(Study, study_id, with_for_update=True, populate_existing=True)
    if study is None:
        raise ConflictError("this Study no longer exists")
    current = StudyStatus(study.status)
    if study.is_fake or current is not StudyStatus.AWAITING_INPUT:
        raise ConflictError("this Study is not waiting for target confirmation")
    rows = list((await session.scalars(select(Target).where(Target.study_id == study.id))).all())
    known = {row.id: row for row in rows}
    wanted = set(target_ids)
    if not wanted <= set(known):
        raise AppError("one of these targets does not belong to this Study")
    if not all(known[target_id].testable for target_id in wanted):
        raise AppError("a target that cannot be tested cannot be confirmed")
    now = datetime.now(UTC)
    for target_id in wanted:
        known[target_id].confirmed_by = owner_id
        known[target_id].confirmed_at = now
    assert_transition(current, StudyStatus.PLANNING)
    study.status = StudyStatus.PLANNING.value
    record_audit(
        session,
        action="study.targets_confirmed",
        user_id=owner_id,
        target=str(study.id),
        data={"targets": [str(target_id) for target_id in sorted(wanted)]},
    )
    event = await events.append_in_session(
        session,
        EventIn(
            run_id=study.id,
            paper_id=study.paper_id,
            agent=AgentName.ORCHESTRATOR,
            type=EventType.STUDY_TRANSITIONED,
            payload=StudyTransitionPayload(
                from_status=current.value, to_status=StudyStatus.PLANNING.value, fake=False
            ).model_dump(mode="json"),
        ),
    )
    await session.commit()
    await events.publish_committed([event])
    await session.refresh(study)  # `updated_at` is set by the database
    return study
