"""Register PDFs as Papers. This module owns the `papers` table."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Paper

MAX_FILENAME_LENGTH: Final = 255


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


def safe_filename(raw: str) -> str:
    name = PurePosixPath(raw.replace("\\", "/")).name
    return clean_text(name, limit=MAX_FILENAME_LENGTH) or "paper.pdf"


async def register_paper(
    session: AsyncSession, *, sha256: str, object_key: str, source: PdfSource
) -> UUID:
    """The Paper for these bytes. ON CONFLICT makes two simultaneous uploads safe."""
    await session.execute(
        insert(Paper)
        .values(
            sha256=sha256,
            object_key=object_key,
            filename=safe_filename(source.filename),
            source=source.kind,
            arxiv_id=source.arxiv_id,
        )
        .on_conflict_do_nothing(index_elements=[Paper.sha256])
    )
    return (await session.execute(select(Paper.id).where(Paper.sha256 == sha256))).scalar_one()
