"""Paper overview and questions about the paper: storage, API reads and worker steps (UI Phase 4).

The API never calls a model (in production it holds no provider key): it records a pending
overview or question; the worker's tick finds pending rows and answers them through the gateway
(record/replay, spend caps, the Study's token budget and the owner's daily quota all apply).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts.overview import (
    PaperOverviewContent,
    PaperOverviewOut,
    QuestionOut,
)
from app.contracts.parsed import ParsedPaper
from app.core.artifacts import ArtifactStore
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.llm.gateway import LlmGateway
from app.core.logging import get_logger
from app.db.models import Evidence, Paper, PaperOverview, PaperQuestion, Study
from app.ingest.verify import PageIndex, build_page_index
from app.spec.overview import (
    FALLBACK_QUESTIONS,
    answer_request,
    check_answer,
    check_overview,
    chunks,
    excerpts_text,
    overview_request,
    retrieve,
)

logger = get_logger(__name__)

DUE_LIMIT: Final = 20
MAX_PENDING_QUESTIONS: Final = 3  # per Study, so one person cannot queue a flood

type Sessions = async_sessionmaker[AsyncSession]


async def _owned(session: AsyncSession, owner_id: UUID, study_id: UUID) -> Study:
    study = await session.get(Study, study_id)
    if study is None or study.owner_id != owner_id or study.is_fake or study.delete_requested_at:
        raise NotFoundError("study not found")
    return study


# ---------------------------------------------------------------- API side (no model calls)


def _overview_out(row: PaperOverview | None) -> PaperOverviewOut:
    if row is None:
        return PaperOverviewOut(
            status="missing",
            content=None,
            model=None,
            generated_at=None,
            fallback_questions=list(FALLBACK_QUESTIONS),
        )
    content = PaperOverviewContent.model_validate(row.content) if row.status == "ready" else None
    return PaperOverviewOut(
        status=row.status,  # type: ignore[arg-type]  # checked by the table's constraint
        content=content,
        model=row.model,
        generated_at=row.updated_at if row.status == "ready" else None,
        fallback_questions=list(FALLBACK_QUESTIONS),
    )


async def load_overview(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID
) -> PaperOverviewOut:
    study = await _owned(session, owner_id, study_id)
    row = await session.scalar(
        select(PaperOverview).where(PaperOverview.paper_id == study.paper_id)
    )
    return _overview_out(row)


async def ensure_overview(session: AsyncSession, study: Study) -> None:
    """Queue the paper's overview if it has none; a failed one is queued again. Safe under
    concurrency: papers are shared, so two Studies of one paper can get here at once (review M1),
    and an optional overview must never fail a Study."""
    await session.execute(
        insert(PaperOverview)
        .values(paper_id=study.paper_id, study_id=study.id)
        .on_conflict_do_nothing(index_elements=["paper_id"])
    )
    await session.execute(
        update(PaperOverview)
        .where(PaperOverview.paper_id == study.paper_id, PaperOverview.status == "failed")
        .values(status="pending", failure=None, study_id=study.id)
    )


async def request_overview(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID
) -> PaperOverviewOut:
    """For a Study made before overviews existed: queue it once. The Overview tab asks on first
    view (UI round 2); the row is unique per paper, so asking again changes nothing."""
    study = await _owned(session, owner_id, study_id)
    if study.current_revision_id is None and study.status in {"CREATED", "INGESTING", "EXTRACTING"}:
        raise ConflictError("the paper is still being read")
    await ensure_overview(session, study)
    await session.commit()
    return await load_overview(session, owner_id=owner_id, study_id=study_id)


def _question_out(row: PaperQuestion) -> QuestionOut:
    answer = row.answer or {}
    return QuestionOut(
        id=row.id,
        question=row.question,
        status=row.status,  # type: ignore[arg-type]  # checked by the table's constraint
        found=answer.get("found") if row.status == "answered" else None,
        answer=answer.get("sentences", []) if row.status == "answered" else [],
        created_at=row.created_at,
        answered_at=row.answered_at,
    )


async def ask(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID, question: str
) -> QuestionOut:
    study = await _owned(session, owner_id, study_id)
    pending = await session.scalar(
        select(func.count()).where(
            PaperQuestion.study_id == study.id, PaperQuestion.status == "pending"
        )
    )
    if (pending or 0) >= MAX_PENDING_QUESTIONS:
        raise ConflictError("wait for the earlier questions to be answered")
    row = PaperQuestion(study_id=study.id, user_id=owner_id, question=" ".join(question.split()))
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _question_out(row)


async def list_questions(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID
) -> list[QuestionOut]:
    study = await _owned(session, owner_id, study_id)
    rows = await session.scalars(
        select(PaperQuestion)
        .where(PaperQuestion.study_id == study.id)
        .order_by(PaperQuestion.created_at.desc())
        .limit(50)
    )
    return [_question_out(r) for r in rows.all()]


async def get_question(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID, question_id: UUID
) -> QuestionOut:
    study = await _owned(session, owner_id, study_id)
    row = await session.get(PaperQuestion, question_id)
    if row is None or row.study_id != study.id:
        raise NotFoundError("question not found")
    return _question_out(row)


async def evidence_ids_for(session: AsyncSession, study: Study) -> set[UUID]:
    """Evidence the overview and the answers cite, so their page links resolve."""
    wanted: set[UUID] = set()
    overview = await session.scalar(
        select(PaperOverview).where(
            PaperOverview.paper_id == study.paper_id, PaperOverview.status == "ready"
        )
    )
    if overview is not None:
        content = overview.content
        for section in ("summary", "did", "found", "terms"):
            for item in content.get(section, []):
                if item.get("evidence_id"):
                    wanted.add(UUID(str(item["evidence_id"])))
    answers = await session.scalars(
        select(PaperQuestion.answer).where(
            PaperQuestion.study_id == study.id, PaperQuestion.status == "answered"
        )
    )
    for answer in answers.all():
        for item in answer.get("sentences", []):
            if item.get("evidence_id"):
                wanted.add(UUID(str(item["evidence_id"])))
    return wanted


# ---------------------------------------------------------------- worker side


async def due_overviews(sessions: Sessions) -> list[UUID]:
    async with sessions() as session:
        rows = await session.scalars(
            select(PaperOverview.id).where(PaperOverview.status == "pending").limit(DUE_LIMIT)
        )
        return list(rows.all())


async def due_questions(sessions: Sessions) -> list[UUID]:
    async with sessions() as session:
        rows = await session.scalars(
            select(PaperQuestion.id)
            .where(PaperQuestion.status == "pending")
            .order_by(PaperQuestion.created_at)
            .limit(DUE_LIMIT)
        )
        return list(rows.all())


async def _insert_evidence(session: AsyncSession, paper_id: UUID, quotes: list[Any]) -> None:
    """The same rows extraction writes for its verified quotes (stable ids; never duplicated)."""
    if not quotes:
        return
    await session.execute(
        insert(Evidence)
        .values(
            [
                {
                    "id": q.id,
                    "paper_id": paper_id,
                    "key": f"quote:{q.id.hex}",
                    "type": "text",
                    "page": q.page,
                    "bbox": list(q.bbox),
                    "content": q.quote,
                    "quote": q.quote,
                    "verified": True,
                    "match_score": q.score,
                    "data": {"rects": [list(rect) for rect in q.rects]},
                }
                for q in {q.id: q for q in quotes}.values()
            ]
        )
        .on_conflict_do_nothing()
    )


class Assistant:
    """Answers pending overviews and questions in the worker."""

    def __init__(self, sessions: Sessions, artifacts: ArtifactStore, gateway: LlmGateway) -> None:
        self.sessions = sessions
        self.artifacts = artifacts
        self.gateway = gateway

    async def _paper(self, paper_id: UUID) -> tuple[ParsedPaper, dict[int, PageIndex]]:
        from app.studies.pipeline import parsed_key  # the pipeline imports this module

        async with self.sessions() as session:
            paper = await session.get(Paper, paper_id)
        if paper is None:
            raise AppError("the paper no longer exists")
        stored = await self.artifacts.get_bytes(parsed_key(paper))
        parsed = await asyncio.to_thread(ParsedPaper.model_validate_json, stored)
        pages = await asyncio.to_thread(
            lambda: {page.number: build_page_index(page) for page in parsed.pages}
        )
        return parsed, pages

    async def overview(self, overview_id: UUID) -> None:
        async with self.sessions() as session:
            row = await session.get(PaperOverview, overview_id)
            if row is None or row.status != "pending":
                return
            paper_id, study_id = row.paper_id, row.study_id
        try:
            parsed, pages = await self._paper(paper_id)
            result = await self.gateway.call(
                overview_request(parsed, study_id=study_id, paper_id=paper_id)
            )
            content, quotes = check_overview(result.output, pages, paper_id=paper_id)
        except Exception as error:
            message = error.message if isinstance(error, AppError) else type(error).__name__
            logger.warning("overview_failed", overview_id=str(overview_id), error=message)
            async with self.sessions.begin() as session:
                failed = await session.get(PaperOverview, overview_id)
                if failed is not None:
                    failed.status, failed.failure = "failed", message[:500]
            return
        async with self.sessions.begin() as session:
            await _insert_evidence(session, paper_id, quotes)
            done = await session.get(PaperOverview, overview_id)
            if done is not None:
                done.status = "ready"
                done.content = content.model_dump(mode="json")
                done.model = result.model
        logger.info(
            "overview_ready",
            overview_id=str(overview_id),
            verified=len(quotes),
            reused=result.reused,
        )

    async def answer(self, question_id: UUID) -> None:
        async with self.sessions() as session:
            row = await session.get(PaperQuestion, question_id)
            if row is None or row.status != "pending":
                return
            study = await session.get(Study, row.study_id)
            if study is None:
                return
            text, study_id, paper_id = row.question, study.id, study.paper_id
        try:
            parsed, pages = await self._paper(paper_id)
            selected = retrieve(text, chunks(parsed))
            sentences: list[Any] = []
            quotes: list[Any] = []
            if selected:
                result = await self.gateway.call(
                    answer_request(
                        text, excerpts_text(selected), study_id=study_id, paper_id=paper_id
                    )
                )
                sentences, quotes = check_answer(result.output, pages, paper_id=paper_id)
        except Exception as error:
            message = error.message if isinstance(error, AppError) else type(error).__name__
            logger.warning("question_failed", question_id=str(question_id), error=message)
            async with self.sessions.begin() as session:
                failed = await session.get(PaperQuestion, question_id)
                if failed is not None:
                    failed.status, failed.failure = "failed", message[:500]
                    failed.answered_at = datetime.now(UTC)
            return
        async with self.sessions.begin() as session:
            await _insert_evidence(session, paper_id, quotes)
            done = await session.get(PaperQuestion, question_id)
            if done is not None:
                done.status = "answered"
                done.answer = {
                    "found": bool(sentences),
                    "sentences": [s.model_dump(mode="json") for s in sentences],
                }
                done.answered_at = datetime.now(UTC)
