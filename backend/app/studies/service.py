"""Create and read Studies. Ownership is enforced here: another user's Study is a 404."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import PurePosixPath
from typing import BinaryIO, Final, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service as auth_service
from app.core.artifacts import ArtifactStore
from app.core.audit import record_audit
from app.core.errors import NotFoundError, PayloadTooLargeError, UnsupportedMediaError
from app.db.models import Paper, Revision, Study
from app.ingest.arxiv import ArxivFetcher
from app.ingest.service import PdfSource, clean_text, register_paper, safe_filename
from app.studies.fake_steps import FAKE_MAX_REVISIONS

PDF_MAGIC: Final = b"%PDF-"
MAX_TITLE_LENGTH: Final = 300
LIST_LIMIT: Final = 200
_CHUNK: Final = 1024 * 1024


def _inspect(file: BinaryIO, *, max_bytes: int) -> str:
    """Check the type and size, and return the SHA-256. Blocking: call in a thread."""
    file.seek(0)
    if file.read(len(PDF_MAGIC)) != PDF_MAGIC:
        raise UnsupportedMediaError("the file is not a PDF")
    file.seek(0)
    digest = hashlib.sha256()
    size = 0
    while chunk := file.read(_CHUNK):
        size += len(chunk)
        if size > max_bytes:
            raise PayloadTooLargeError("the file is larger than the upload limit")
        digest.update(chunk)
    file.seek(0)
    return digest.hexdigest()


async def create_study(
    session: AsyncSession,
    store: ArtifactStore,
    *,
    owner_id: UUID,
    file: BinaryIO,
    source: PdfSource,
    title: str | None,
    max_bytes: int,
    fake_pipeline: bool = False,
    budget_usd: Decimal | None = None,
) -> Study:
    sha256 = await asyncio.to_thread(_inspect, file, max_bytes=max_bytes)
    # The object goes first, so a Paper row never points at a missing object. Keys are
    # content-addressed, so a crash here only leaves a harmless reusable object.
    object_key = f"papers/{sha256}.pdf"
    if not await store.exists(object_key):
        await store.put_file(object_key, file, content_type="application/pdf")
    paper_id = await register_paper(session, sha256=sha256, object_key=object_key, source=source)
    # Deleting the last Study of this paper removes the object (app/studies/deletion.py). If
    # that happened between the check above and the paper row, put the object back.
    if not await store.exists(object_key):
        file.seek(0)
        await store.put_file(object_key, file, content_type="application/pdf")

    fallback = PurePosixPath(safe_filename(source.filename)).stem
    study = Study(
        owner_id=owner_id,
        paper_id=paper_id,
        title=clean_text(title or "", limit=MAX_TITLE_LENGTH) or fallback or "Untitled study",
    )
    if budget_usd is not None:
        # Dec 2026: COMPUTE_STUDY_BUDGET_USD is a new Study's budget (it was only the planner's
        # warning; every Study got the column's default of $2).
        study.budget_usd = budget_usd
    if fake_pipeline:
        study.is_fake = True
        study.max_revisions = FAKE_MAX_REVISIONS
        study.next_step_at = datetime.now(UTC)
    session.add(study)
    await session.flush()
    record_audit(
        session,
        action="study.created",
        user_id=owner_id,
        target=str(study.id),
        data={"source": source.kind, "sha256": sha256},
    )
    await session.commit()
    await session.refresh(study)
    return study


async def create_study_from_arxiv(
    session: AsyncSession,
    store: ArtifactStore,
    arxiv: ArxivFetcher,
    *,
    owner_id: UUID,
    arxiv_id: str,
    title: str | None,
    max_bytes: int,
    fake_pipeline: bool = False,
    budget_usd: Decimal | None = None,
) -> Study:
    with await arxiv.fetch(arxiv_id, max_bytes=max_bytes) as pdf:
        return await create_study(
            session,
            store,
            owner_id=owner_id,
            file=cast(BinaryIO, pdf),
            source=PdfSource(
                filename=f"{arxiv_id.replace('/', '_')}.pdf", kind="arxiv", arxiv_id=arxiv_id
            ),
            title=title or f"arXiv:{arxiv_id}",
            max_bytes=max_bytes,
            fake_pipeline=fake_pipeline,
            budget_usd=budget_usd,
        )


async def token_owns_study(session: AsyncSession, token: str | None, study_id: UUID) -> bool:
    """Whether this session cookie belongs to the owner of the Study."""
    if not token:
        return False
    principal = await auth_service.resolve_session(session, token)
    if principal is None:
        return False
    owned = await session.scalar(
        select(Study.id).where(
            Study.id == study_id,
            Study.owner_id == principal.user_id,
            Study.delete_requested_at.is_(None),
        )
    )
    return owned is not None


async def list_studies(session: AsyncSession, *, owner_id: UUID) -> list[Study]:
    query = (
        select(Study)
        .where(Study.owner_id == owner_id, Study.delete_requested_at.is_(None))
        .order_by(Study.created_at.desc())
        .limit(LIST_LIMIT)
    )
    return list((await session.scalars(query)).all())


async def list_extras(
    session: AsyncSession, studies: list[Study]
) -> dict[UUID, tuple[str | None, str | None]]:
    """For each Study: (the paper's extracted title, the current revision's classification)."""
    if not studies:
        return {}
    titles = dict(
        (
            await session.execute(
                select(Paper.id, Paper.title).where(Paper.id.in_({s.paper_id for s in studies}))
            )
        )
        .tuples()
        .all()
    )
    revisions = {s.current_revision_id for s in studies if s.current_revision_id is not None}
    classes: dict[UUID, str | None] = {}
    if revisions:
        classes = dict(
            (
                await session.execute(
                    select(Revision.id, Revision.classification).where(Revision.id.in_(revisions))
                )
            )
            .tuples()
            .all()
        )
    return {
        s.id: (
            titles.get(s.paper_id),
            classes.get(s.current_revision_id) if s.current_revision_id else None,
        )
        for s in studies
    }


async def get_study(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> Study:
    study = await session.scalar(
        select(Study).where(
            Study.id == study_id,
            Study.owner_id == owner_id,
            Study.delete_requested_at.is_(None),
        )
    )
    if study is None:
        raise NotFoundError("study not found")
    return study


async def get_study_pdf(
    session: AsyncSession, store: ArtifactStore, *, owner_id: UUID, study_id: UUID
) -> bytes:
    study = await get_study(session, owner_id=owner_id, study_id=study_id)
    paper = await session.get(Paper, study.paper_id)
    if paper is None:
        raise NotFoundError("study not found")
    return await store.get_bytes(paper.object_key)
