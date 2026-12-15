"""Read a Study's checked understanding, and let its owner confirm the targets."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.codegen.scopes import generated_scope
from app.contracts.events import AgentName, EventIn, EventType
from app.contracts.extraction import (
    MethodSpec,
    ProposedEvidence,
    ProposedTarget,
    ProvenanceLabel,
    ReproducibilityProfile,
    TargetKind,
)
from app.contracts.parsed import ParsedPaper
from app.contracts.studies import StudyTransitionPayload
from app.contracts.understanding import (
    AddDeviationRequest,
    AddParameterRequest,
    AddTargetRequest,
    EvidenceOut,
    ExtractionInfo,
    FigureOut,
    ParameterOut,
    SeriesOut,
    StudyUnderstanding,
    TargetOut,
)
from app.core.artifacts import ArtifactStore
from app.core.audit import record_audit
from app.core.errors import AppError, ConflictError
from app.core.events import EventStore
from app.db.models import (
    Evidence,
    Figure,
    FigureSeries,
    MethodSpecRecord,
    Paper,
    Parameter,
    ParameterSet,
    Study,
    Target,
)
from app.ingest.verify import build_page_index
from app.spec.checks import check_user_parameter, check_user_target
from app.studies import overview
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


def parameter_out(row: Parameter) -> ParameterOut:
    return ParameterOut(
        id=row.id,
        path=row.path,
        value=row.value,
        label=ProvenanceLabel(row.label),
        evidence_ids=row.evidence_ids,
        confidence=row.confidence,
        inferable=row.inferable,
        alternatives=row.alternatives,
        impact=row.impact,
        rationale=row.rationale,
        default_source=row.default_source,
    )


def target_out(row: Target) -> TargetOut:
    return TargetOut(
        id=row.id,
        kind=TargetKind(row.kind),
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
        origin=row.origin,
        confirmed_actor=row.confirmed_actor,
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
    wanted |= await overview.evidence_ids_for(session, study)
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
        parameters=[parameter_out(row) for row in parameters],
        targets=[target_out(row) for row in targets],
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
    actor: str | None = None,
) -> Study:
    """Record the owner's confirmation and move on to PLANNING, where Stage 2 stops.

    `actor` names an operator (an automation agent) confirming on the owner's account:
    it is stored with each confirmation, which is then never presented as the owner's own."""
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
    left_out = {row.id for row in rows if row.testable and row.primary} - wanted
    if study.run_scope is None and wanted and left_out:
        # Confirmed targets define the run scope: the Coder sees only these, the others go to
        # not_run as "not selected by the user", and policy 1.3 gives the scoped class. Only
        # when the user left out a testable primary target: the form ticks every testable
        # primary by default, and keeping that default is not a selection (CI, 15 Dec 2026).
        study.run_scope = generated_scope([known[t].description for t in wanted])
    for target_id in wanted:
        known[target_id].confirmed_by = owner_id
        known[target_id].confirmed_at = now
        known[target_id].confirmed_actor = actor
    assert_transition(current, StudyStatus.PLANNING)
    study.status = StudyStatus.PLANNING.value
    record_audit(
        session,
        action="study.targets_confirmed",
        user_id=owner_id,
        target=str(study.id),
        data={
            "targets": [str(target_id) for target_id in sorted(wanted)],
            "actor": actor or "owner",
            "run_scope": study.run_scope,
        },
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


async def add_target(
    session: AsyncSession,
    artifacts: ArtifactStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    request: AddTargetRequest,
    actor: str | None = None,
) -> Target:
    """Add a scalar target the Extractor did not propose (Stage 6), before confirmation.

    The quote, the page and the value are checked by the Extractor's own target checks; a
    target that fails them is refused with the reason. The target is stored with
    origin "user", so reports say who chose it; with `actor` (an operator, i.e. an automation agent
    acting on the owner's account) the origin is "operator", never the user's."""
    await get_study(session, owner_id=owner_id, study_id=study_id)  # 404 for anyone else
    study = await session.get(Study, study_id, with_for_update=True, populate_existing=True)
    if study is None:
        raise ConflictError("this Study no longer exists")
    if study.is_fake or StudyStatus(study.status) is not StudyStatus.AWAITING_INPUT:
        raise ConflictError("targets can be added only while the Study waits for confirmation")
    paper = await session.get(Paper, study.paper_id)
    if paper is None:
        raise ConflictError("the Study's paper no longer exists")
    from app.studies.pipeline import parsed_key  # the stored parse of this paper

    parsed = ParsedPaper.model_validate_json(await artifacts.get_bytes(parsed_key(paper)))
    proposed = ProposedTarget(
        kind=TargetKind.SCALAR,
        description=request.description,
        metric=request.metric,
        split=request.split,
        value=request.value,
        uncertainty=request.uncertainty,
        figure_ref="",
        primary=request.primary,
        testable=True,
        evidence=[ProposedEvidence(quote=request.quote, page=request.page)],
    )
    pages = {page.number: build_page_index(page) for page in parsed.pages}
    tables = {page.number: page.tables for page in parsed.pages}
    checked = check_user_target(proposed, pages, paper_id=paper.id, tables=tables)
    if isinstance(checked, str):
        raise AppError(f"the target was not added: {checked}")
    target, quotes, warnings = checked
    await _insert_evidence(session, paper.id, quotes)
    row = Target(
        study_id=study.id,
        evidence_id=target.evidence_id,
        kind=target.kind.value,
        description=target.description,
        metric=target.metric,
        split=target.split,
        observed=dict(target.observed),
        sigma=target.sigma,
        primary=target.primary,
        testable=target.testable,
        origin="operator" if actor else "user",
    )
    session.add(row)
    await session.flush()
    record_audit(
        session,
        action="study.target_added",
        user_id=owner_id,
        target=str(study.id),
        data={
            "target": str(row.id),
            "description": row.description,
            "value": request.value,
            "page": request.page,
            "warnings": warnings,
            "actor": actor or "owner",
        },
    )
    await session.commit()
    return row


OWNER_ADDED_SET: Final = "owner added from the paper"


async def add_parameter(
    session: AsyncSession,
    artifacts: ArtifactStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    request: AddParameterRequest,
    actor: str | None = None,
) -> Parameter:
    """Add (or correct with evidence) one ledger value from the paper before confirmation.

    The value is checked by the Extractor's own parameter checks and accepted only as STATED.
    History is kept: a new ledger set supersedes the previous one (no row is edited)."""
    await get_study(session, owner_id=owner_id, study_id=study_id)
    study = await session.get(Study, study_id, with_for_update=True, populate_existing=True)
    if study is None:
        raise ConflictError("this Study no longer exists")
    if study.is_fake or StudyStatus(study.status) is not StudyStatus.AWAITING_INPUT:
        raise ConflictError("values can be added only while the Study waits for confirmation")
    paper = await session.get(Paper, study.paper_id)
    if paper is None:
        raise ConflictError("the Study's paper no longer exists")
    from app.studies.pipeline import parsed_key

    parsed = ParsedPaper.model_validate_json(await artifacts.get_bytes(parsed_key(paper)))
    pages = {page.number: build_page_index(page) for page in parsed.pages}
    checked = check_user_parameter(
        request.path,
        request.value,
        ProposedEvidence(quote=request.quote, page=request.page),
        pages,
        paper_id=paper.id,
        operator=actor,
    )
    if isinstance(checked, str):
        raise AppError(f"the value was not added: {checked}")
    entry, quotes = checked
    await _insert_evidence(session, paper.id, quotes)
    latest = await session.scalar(
        select(ParameterSet)
        .where(ParameterSet.study_id == study.id)
        .order_by(ParameterSet.created_at.desc())
    )
    previous = (
        list((await session.scalars(select(Parameter).where(Parameter.set_id == latest.id))).all())
        if latest
        else []
    )
    conflicting = next(
        (
            p
            for p in previous
            if p.path == entry.path
            and p.label == ProvenanceLabel.STATED.value
            and str(p.value) != str(entry.value)
        ),
        None,
    )
    if conflicting is not None:  # science audit M-5: never override stated evidence silently
        raise AppError(
            f"the value was not added: the paper's text already states {entry.path} = "
            f"{conflicting.value!r} with a verified quote; two stated values conflict, which only "
            "a person can resolve"
        )
    new_set = ParameterSet(
        study_id=study.id, parent_id=latest.id if latest else None, created_reason=OWNER_ADDED_SET
    )
    session.add(new_set)
    await session.flush()
    replaced = None
    for p in previous:
        if p.path == entry.path:
            replaced = p
            continue
        session.add(
            Parameter(
                set_id=new_set.id, path=p.path, value=p.value, distribution=p.distribution,
                label=p.label, evidence_ids=list(p.evidence_ids), confidence=p.confidence,
                inferable=p.inferable, alternatives=list(p.alternatives), impact=p.impact,
                rationale=p.rationale, default_source=p.default_source, supersedes_id=p.id,
                origin=p.origin,
            )
        )  # fmt: skip
    row = Parameter(
        set_id=new_set.id,
        path=entry.path,
        value=entry.value,
        label=entry.label.value,
        evidence_ids=list(entry.evidence_ids),
        confidence=entry.confidence,
        inferable=False,
        alternatives=list(replaced.alternatives) if replaced else [],
        impact=entry.impact,
        rationale=entry.rationale,
        supersedes_id=replaced.id if replaced else None,
        origin="operator" if actor else "user",
    )
    session.add(row)
    await session.flush()
    record_audit(
        session,
        action="study.parameter_added",
        user_id=owner_id,
        target=str(study.id),
        data={
            "path": entry.path,
            "value": request.value,
            "page": request.page,
            "replaced": {"label": replaced.label, "value": replaced.value} if replaced else None,
            "actor": actor or "owner",
        },
    )
    await session.commit()
    return row


DEVIATION_SET: Final = "deviation recorded"


async def add_deviation(
    session: AsyncSession,
    *,
    owner_id: UUID,
    study_id: UUID,
    request: AddDeviationRequest,
    actor: str | None = None,
) -> Parameter:
    """Record a known deviation of the reproduction from the paper as an ASSUMED ledger value
    (Stage 7). It is shown with its reason, caps the class like any assumption (U7), and goes to
    the Coder with the rest of the ledger. A new ledger set supersedes the previous one."""
    await get_study(session, owner_id=owner_id, study_id=study_id)
    study = await session.get(Study, study_id, with_for_update=True, populate_existing=True)
    if study is None:
        raise ConflictError("this Study no longer exists")
    if study.is_fake or StudyStatus(study.status) is not StudyStatus.AWAITING_INPUT:
        raise ConflictError("deviations can be recorded only while the Study waits for input")
    latest = await session.scalar(
        select(ParameterSet)
        .where(ParameterSet.study_id == study.id)
        .order_by(ParameterSet.created_at.desc())
    )
    previous = (
        list((await session.scalars(select(Parameter).where(Parameter.set_id == latest.id))).all())
        if latest
        else []
    )
    if any(p.path == request.path and p.label == ProvenanceLabel.STATED.value for p in previous):
        raise AppError(f"{request.path} is stated by the paper; a deviation cannot replace it")
    new_set = ParameterSet(
        study_id=study.id, parent_id=latest.id if latest else None, created_reason=DEVIATION_SET
    )
    session.add(new_set)
    await session.flush()
    replaced = None
    for p in previous:
        if p.path == request.path:
            replaced = p
            continue
        session.add(
            Parameter(
                set_id=new_set.id, path=p.path, value=p.value, distribution=p.distribution,
                label=p.label, evidence_ids=list(p.evidence_ids), confidence=p.confidence,
                inferable=p.inferable, alternatives=list(p.alternatives), impact=p.impact,
                rationale=p.rationale, default_source=p.default_source, supersedes_id=p.id,
                origin=p.origin,
            )
        )  # fmt: skip
    row = Parameter(
        set_id=new_set.id,
        path=request.path,
        value=request.value,
        label=ProvenanceLabel.ASSUMED.value,
        evidence_ids=[],
        confidence=None,
        inferable=False,
        alternatives=[],
        impact="high",
        rationale=f"Deviation from the paper: {request.rationale}",
        supersedes_id=replaced.id if replaced else None,
        origin="operator" if actor else "user",
    )
    session.add(row)
    await session.flush()
    record_audit(
        session,
        action="study.deviation_recorded",
        user_id=owner_id,
        target=str(study.id),
        data={
            "path": request.path,
            "value": request.value,
            "rationale": request.rationale,
            "actor": actor or "owner",
        },
    )
    await session.commit()
    return row


async def _insert_evidence(session: AsyncSession, paper_id: UUID, quotes: list[Any]) -> None:
    if not quotes:
        return
    await session.execute(
        insert(Evidence)
        .values(
            [
                {
                    "id": quote.id,
                    "paper_id": paper_id,
                    "key": f"quote:{quote.id.hex}",
                    "type": "text",
                    "page": quote.page,
                    "bbox": list(quote.bbox),
                    "content": quote.quote,
                    "quote": quote.quote,
                    "verified": True,
                    "match_score": quote.score,
                    "data": {"rects": [list(rect) for rect in quote.rects]},
                }
                for quote in quotes
            ]
        )
        .on_conflict_do_nothing()
    )
