"""Create and read Studies. Ownership is enforced here: another user's Study is a 404."""

from __future__ import annotations

import asyncio
import hashlib
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import BinaryIO, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.artifacts import ArtifactStore
from app.core.errors import NotFoundError, PayloadTooLargeError, UnsupportedMediaError
from app.db.models import AuditLog, Paper, Study
from app.studies.fake_steps import FAKE_MAX_REVISIONS

PDF_MAGIC: Final = b"%PDF-"
MAX_TITLE_LENGTH: Final = 300
MAX_FILENAME_LENGTH: Final = 255
LIST_LIMIT: Final = 200
_CHUNK: Final = 1024 * 1024


@dataclass(frozen=True, slots=True)
class PdfSource:
    """Where a PDF came from. `filename` is untrusted."""

    filename: str
    kind: str = "upload"
    arxiv_id: str | None = None


def clean_text(value: str, *, limit: int) -> str:
    """Drop control and format characters (e.g. bidi overrides) and bound the length."""
    kept = "".join(c for c in value if unicodedata.category(c) not in {"Cc", "Cf"})
    return " ".join(kept.split())[:limit]


def _safe_filename(raw: str) -> str:
    name = PurePosixPath(raw.replace("\\", "/")).name
    return clean_text(name, limit=MAX_FILENAME_LENGTH) or "paper.pdf"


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


async def _paper_id_for(
    session: AsyncSession, *, sha256: str, object_key: str, source: PdfSource
) -> UUID:
    """The Paper for these bytes. ON CONFLICT makes two simultaneous uploads safe."""
    await session.execute(
        insert(Paper)
        .values(
            sha256=sha256,
            object_key=object_key,
            filename=_safe_filename(source.filename),
            source=source.kind,
            arxiv_id=source.arxiv_id,
        )
        .on_conflict_do_nothing(index_elements=[Paper.sha256])
    )
    return (await session.execute(select(Paper.id).where(Paper.sha256 == sha256))).scalar_one()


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
) -> Study:
    sha256 = await asyncio.to_thread(_inspect, file, max_bytes=max_bytes)
    # The object goes first, so a Paper row never points at a missing object. Keys are
    # content-addressed, so a crash here only leaves a harmless reusable object.
    object_key = f"papers/{sha256}.pdf"
    if not await store.exists(object_key):
        await store.put_file(object_key, file, content_type="application/pdf")
    paper_id = await _paper_id_for(session, sha256=sha256, object_key=object_key, source=source)

    fallback = PurePosixPath(_safe_filename(source.filename)).stem
    study = Study(
        owner_id=owner_id,
        paper_id=paper_id,
        title=clean_text(title or "", limit=MAX_TITLE_LENGTH) or fallback or "Untitled study",
    )
    if fake_pipeline:
        study.is_fake = True
        study.max_revisions = FAKE_MAX_REVISIONS
        study.next_step_at = datetime.now(UTC)
    session.add(study)
    await session.flush()
    session.add(
        AuditLog(
            user_id=owner_id,
            action="study.created",
            target=str(study.id),
            data={"source": source.kind, "sha256": sha256},
        )
    )
    await session.commit()
    await session.refresh(study)
    return study


async def list_studies(session: AsyncSession, *, owner_id: UUID) -> list[Study]:
    query = (
        select(Study)
        .where(Study.owner_id == owner_id)
        .order_by(Study.created_at.desc())
        .limit(LIST_LIMIT)
    )
    return list((await session.scalars(query)).all())


async def get_study(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> Study:
    study = await session.scalar(
        select(Study).where(Study.id == study_id, Study.owner_id == owner_id)
    )
    if study is None:
        raise NotFoundError("study not found")
    return study
