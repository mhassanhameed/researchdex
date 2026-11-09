"""The real path of a Study: INGESTING, EXTRACTING, then waiting for target confirmation.

A step takes minutes, so it does not hold the Study's row lock (ADR 0010). One transaction claims
it with a lease, the work runs unlocked, and another transaction commits results, status and
events together. If a worker dies, the lease expires and the step runs again. The gateway keeps
paid answers, so a repeat costs nothing.
"""

from __future__ import annotations

import asyncio
import io
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated
from app.contracts.common import SCHEMA_VERSION
from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.extraction import CheckedExtraction
from app.contracts.parsed import DigitisedFigure, ParsedPaper
from app.contracts.studies import StudyTransitionPayload
from app.core.artifacts import ArtifactStore
from app.core.config import LlmModeName, Settings
from app.core.errors import AppError
from app.core.events import EventStore
from app.core.llm import LlmGateway, LlmResult
from app.core.logging import get_logger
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
from app.ingest.figures import digitise_page, table_numbers
from app.spec.extractor import MAX_RETRIES, extract
from app.studies.states import StudyStatus, assert_transition

logger = get_logger(__name__)

PARSED_FORMAT: Final = "1"
_STEPS: Final = (StudyStatus.CREATED, StudyStatus.INGESTING, StudyStatus.EXTRACTING)
_GENERIC_FAILURE: Final = "an internal error stopped this step"
_REFERENCE_SPACE: Final = re.compile(r"\s+")
DUE_LIMIT: Final = 20


def _parsed_key(paper: Paper) -> str:
    return f"parsed/{paper.sha256}.v{PARSED_FORMAT}.json"


def _reference_key(reference: str) -> str:
    return _REFERENCE_SPACE.sub(" ", reference.strip().lower()).replace("fig.", "figure")


async def due_real_studies(
    sessions: async_sessionmaker[AsyncSession], *, limit: int = DUE_LIMIT
) -> list[UUID]:
    """Real Studies with a step to run: not fake, and no live lease on them."""
    async with sessions() as session:
        rows = await session.scalars(
            select(Study.id)
            .where(
                Study.is_fake.is_(False),
                Study.status.in_([status.value for status in _STEPS]),
                or_(
                    Study.lease_expires_at.is_(None),
                    Study.lease_expires_at <= datetime.now(UTC),
                ),
            )
            .order_by(Study.created_at)
            .limit(limit)
        )
        return list(rows.all())


def _event(study: Study, kind: EventType, payload: dict[str, Any]) -> EventIn:
    return EventIn(
        run_id=study.id,
        paper_id=study.paper_id,
        agent=AgentName.EXTRACTOR,
        type=kind,
        payload=payload,
    )


def _transition(study: Study, target: StudyStatus, *, reason: str | None = None) -> EventIn:
    current = StudyStatus(study.status)
    assert_transition(current, target)
    study.status = target.value
    return _event(
        study,
        EventType.STUDY_TRANSITIONED,
        StudyTransitionPayload(
            from_status=current.value, to_status=target.value, fake=False, reason=reason
        ).model_dump(mode="json"),
    )


@dataclass(frozen=True)
class Pipeline:
    sessions: async_sessionmaker[AsyncSession]
    events: EventStore
    artifacts: ArtifactStore
    gateway: LlmGateway
    limits: ParserLimits
    lease: timedelta
    max_llm_retries: int

    async def _commit_events(self, session: AsyncSession, items: list[EventIn]) -> list[Event]:
        return [await self.events.append_in_session(session, item) for item in items]

    def _renew(self, study: Study) -> None:
        study.lease_expires_at = datetime.now(UTC) + self.lease

    async def _claim(self, study_id: UUID) -> StudyStatus | None:
        """Take the lease, and leave CREATED if needed. None means there is nothing to do."""
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None or study.is_fake or StudyStatus(study.status) not in _STEPS:
                return None
            lease = study.lease_expires_at
            if lease is not None and lease > datetime.now(UTC):
                return None
            items = []
            if study.status == StudyStatus.CREATED:
                items.append(_transition(study, StudyStatus.INGESTING))
            self._renew(study)
            status = StudyStatus(study.status)
            events = await self._commit_events(session, items)
        await self.events.publish_committed(events)
        return status

    async def advance(self, study_id: UUID) -> None:
        """Run whatever is left of this Study's steps. Any failure ends in FAILED, with a reason."""
        status = await self._claim(study_id)
        if status is None:
            return
        try:
            if status is StudyStatus.INGESTING:
                await self._ingest(study_id)
            await self._extract(study_id)
        except AppError as exc:
            logger.info("study_step_failed", study_id=str(study_id), code=exc.code)
            await self._fail(study_id, exc.message)
        except Exception:
            logger.exception("study_step_crashed", study_id=str(study_id))
            await self._fail(study_id, _GENERIC_FAILURE)

    async def _fail(self, study_id: UUID, reason: str) -> None:
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None or StudyStatus(study.status) not in _STEPS:
                return
            event = _transition(study, StudyStatus.FAILED, reason=reason)
            study.failure_reason = reason
            study.lease_expires_at = None
            events = await self._commit_events(session, [event])
        await self.events.publish_committed(events)

    async def _load_context(self, study_id: UUID) -> tuple[Paper, bytes]:
        async with self.sessions() as session:
            study = await session.get(Study, study_id)
            paper = await session.get(Paper, study.paper_id) if study else None
        if paper is None:
            raise AppError("the Study's paper no longer exists")
        return paper, await self.artifacts.get_bytes(paper.object_key)

    async def _ingest(self, study_id: UUID) -> None:
        paper, pdf = await self._load_context(study_id)
        parsed = await parse_pdf_isolated(pdf, self.limits)
        body = parsed.model_dump_json().encode()
        await self.artifacts.put_file(
            _parsed_key(paper), io.BytesIO(body), content_type="application/json"
        )
        figures = await asyncio.to_thread(_digitise, parsed)
        async with self.sessions.begin() as session:
            locked = await session.get(Paper, paper.id, with_for_update=True)
            if locked is None:
                raise AppError("the Study's paper no longer exists")
            if locked.parse_version is None:  # the first Study of this paper stores its figures
                await _store_paper_structure(session, locked, parsed, figures)
                locked.parse_version = parsed.parse_version
                locked.page_count = parsed.page_count
                locked.status = "ready"
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None:
                raise AppError("the Study no longer exists")
            event = _transition(study, StudyStatus.EXTRACTING)
            self._renew(study)
            events = await self._commit_events(session, [event])
        await self.events.publish_committed(events)

    async def _extract(self, study_id: UUID) -> None:
        paper, pdf = await self._load_context(study_id)
        stored = await self.artifacts.get_bytes(_parsed_key(paper))
        parsed = await asyncio.to_thread(ParsedPaper.model_validate_json, stored)
        checked, result = await extract(
            self.gateway,
            pdf,
            parsed,
            paper_id=paper.id,
            study_id=study_id,
            max_retries=self.max_llm_retries,
        )
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None:
                raise AppError("the Study no longer exists")
            await _store_extraction(session, study, checked, result)
            items = [
                _event(
                    study,
                    EventType.SPEC_EXTRACTED,
                    {"verified_quotes": len(checked.evidence), "reused": result.reused},
                ),
                _event(
                    study,
                    EventType.LEDGER_UPDATED,
                    {"parameters": len(checked.ledger), "targets": len(checked.targets)},
                ),
                _transition(study, StudyStatus.AWAITING_INPUT),
            ]
            study.lease_expires_at = None
            events = await self._commit_events(session, items)
        await self.events.publish_committed(events)


def _digitise(paper: ParsedPaper) -> list[DigitisedFigure]:
    """One unreadable figure must not cost the whole paper."""
    figures = []
    for page in paper.pages:
        try:
            figures.extend(digitise_page(page))
        except (ArithmeticError, ValueError):
            logger.warning("figure_digitising_failed", page=page.number)
    return figures


async def _store_paper_structure(
    session: AsyncSession,
    paper: Paper,
    parsed: ParsedPaper,
    figures: list[DigitisedFigure],
) -> None:
    for page in parsed.pages:
        for index, table in enumerate(page.tables):
            numbers = [number.model_dump() for number in table_numbers(table)]
            session.add(
                Evidence(
                    paper_id=paper.id,
                    key=f"table:{page.number}:{index}",
                    type="table",
                    page=page.number,
                    bbox=table.bbox,
                    content="\n".join(" | ".join(cell or "" for cell in row) for row in table.rows),
                    data={"numbers": numbers},
                )
            )
    for index, figure in enumerate(figures):
        evidence = Evidence(
            paper_id=paper.id,
            key=f"figure:{figure.page}:{index}",
            type="figure",
            page=figure.page,
            bbox=figure.bbox,
            content=figure.reference or "Vector figure",
        )
        session.add(evidence)
        await session.flush()
        row = Figure(
            paper_id=paper.id,
            evidence_id=evidence.id,
            kind="vector",
            axes={
                "reference": figure.reference,
                "x": figure.x_axis.model_dump(),
                "y": figure.y_axis.model_dump(),
            },
        )
        session.add(row)
        await session.flush()
        session.add_all(
            FigureSeries(
                figure_id=row.id,
                label=series.label,
                xs=series.xs,
                ys=series.ys,
                sigma=series.sigma,
                method=series.method,
            )
            for series in figure.series
        )


async def _store_extraction(
    session: AsyncSession,
    study: Study,
    checked: CheckedExtraction,
    result: LlmResult[Any],
) -> None:
    if checked.evidence:
        await session.execute(
            insert(Evidence)
            .values(
                [
                    {
                        "id": quote.id,
                        "paper_id": study.paper_id,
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
                    for quote in checked.evidence
                ]
            )
            .on_conflict_do_nothing()
        )
    study.profile = {
        "profile": checked.profile.model_dump(mode="json"),
        "extraction": {
            "model": result.model,
            "recorded_at": result.recorded_at.isoformat(),
            "reused": result.reused,
            "rejected_quotes": [item.model_dump(mode="json") for item in checked.rejected_quotes],
            "dropped_targets": list(checked.dropped_targets),
            "conflicts": list(checked.conflicts),
            "warnings": list(checked.warnings),
        },
    }
    session.add(
        MethodSpecRecord(
            study_id=study.id,
            version=1,
            spec=checked.method_spec.model_dump(mode="json"),
            schema_version=SCHEMA_VERSION,
            created_by="llm",
        )
    )
    ledger = ParameterSet(study_id=study.id, created_reason="extraction")
    session.add(ledger)
    await session.flush()
    session.add_all(
        Parameter(
            set_id=ledger.id,
            path=entry.path,
            value=entry.value,
            label=entry.label.value,
            evidence_ids=list(entry.evidence_ids),
            confidence=entry.confidence,
            inferable=entry.inferable,
            alternatives=list(entry.alternatives),
            impact=entry.impact,
            rationale=entry.rationale,
        )
        for entry in checked.ledger
    )
    figures = {
        _reference_key(row.axes["reference"]): row.id
        for row in await session.scalars(select(Figure).where(Figure.paper_id == study.paper_id))
        if row.axes.get("reference")
    }
    for target in checked.targets:
        observed = dict(target.observed)
        reference = observed.get("figure_ref")
        if isinstance(reference, str):
            figure_id = figures.get(_reference_key(reference))
            observed["figure_id"] = str(figure_id) if figure_id else None
        session.add(
            Target(
                study_id=study.id,
                evidence_id=target.evidence_id,
                kind=target.kind.value,
                description=target.description,
                metric=target.metric,
                split=target.split,
                observed=observed,
                sigma=target.sigma,
                primary=target.primary,
                testable=target.testable,
            )
        )


def build_pipeline(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    events: EventStore,
    artifacts: ArtifactStore,
    gateway: LlmGateway,
) -> Pipeline:
    return Pipeline(
        sessions=sessions,
        events=events,
        artifacts=artifacts,
        gateway=gateway,
        limits=ParserLimits(
            max_pages=settings.pdf_max_pages,
            max_bytes=settings.upload_max_mb * 1024**2,
            wall_seconds=settings.pdf_parse_timeout_s,
            cpu_seconds=settings.pdf_parse_cpu_s,
            memory_bytes=settings.pdf_parse_memory_mb * 1024**2,
        ),
        lease=timedelta(seconds=settings.pipeline_lease_seconds),
        # A replay holds only the first answer, so asking again could only miss.
        max_llm_retries=MAX_RETRIES if settings.llm_mode is LlmModeName.LIVE else 0,
    )
