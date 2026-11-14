"""Reports and share links (Stage 4 decision U11).

The owner sees the frozen snapshot of the latest classified revision plus the revision history.
A share link is a random token shown once; only its SHA-256 is stored. The public page serves the
snapshot itself (never the PDF, never anything live) and stops working when revoked.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.comparison import (
    ComparisonOut,
    ReportOut,
    RevisionSummary,
    ShareLinkOut,
    StudyClassName,
)
from app.core.audit import record_audit
from app.core.errors import NotFoundError
from app.db.models import Report, Revision, Study

TOKEN_BYTES: Final = 32


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _owned(session: AsyncSession, owner_id: UUID, study_id: UUID) -> Study:
    study = await session.get(Study, study_id)
    if study is None or study.owner_id != owner_id or study.is_fake:
        raise NotFoundError("study not found")
    return study


async def _latest(session: AsyncSession, study_id: UUID) -> Report:
    report = await session.scalar(
        select(Report)
        .join(Revision, Revision.id == Report.revision_id)
        .where(Report.study_id == study_id)
        .order_by(Revision.number.desc())
        .limit(1)
    )
    if report is None:
        raise NotFoundError("this Study has no report yet")
    return report


async def revisions(session: AsyncSession, study_id: UUID) -> list[RevisionSummary]:
    rows = (
        await session.scalars(
            select(Revision).where(Revision.study_id == study_id).order_by(Revision.number)
        )
    ).all()
    return [
        RevisionSummary(
            id=r.id,
            number=r.number,
            reason=r.reason,
            status=r.status,
            classification=StudyClassName(r.classification) if r.classification else None,
            created_at=r.created_at,
            scoped_classification=(
                StudyClassName(r.scoped_classification) if r.scoped_classification else None
            ),
        )
        for r in rows
    ]


async def load_report(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> ReportOut:
    await _owned(session, owner_id, study_id)
    report = await _latest(session, study_id)
    active = await session.scalar(
        select(Report.id).where(Report.study_id == study_id, Report.share_token_hash.is_not(None))
    )
    return ReportOut(
        report=ComparisonOut.model_validate(report.snapshot),
        shared=active is not None,
        revisions=await revisions(session, study_id),
    )


async def _clear_links(session: AsyncSession, study_id: UUID) -> None:
    """Every share link of the Study stops working, older revisions' included."""
    await session.execute(
        update(Report)
        .where(Report.study_id == study_id, Report.share_token_hash.is_not(None))
        .values(share_token_hash=None, revoked_at=datetime.now(UTC))
    )


async def share(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> ShareLinkOut:
    """A new link; any earlier link for this report stops working."""
    await _owned(session, owner_id, study_id)
    report = await _latest(session, study_id)
    await _clear_links(session, study_id)  # one live link per Study, on the latest report
    token = secrets.token_urlsafe(TOKEN_BYTES)
    report.share_token_hash = token_hash(token)
    report.shared_at = datetime.now(UTC)
    report.revoked_at = None
    record_audit(session, action="report.shared", user_id=owner_id, target=f"report:{report.id}")
    await session.commit()
    return ShareLinkOut(url_path=f"/r/{token}", token=token)


async def revoke(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> None:
    await _owned(session, owner_id, study_id)
    report = await _latest(session, study_id)
    await _clear_links(session, study_id)
    record_audit(session, action="report.revoked", user_id=owner_id, target=f"report:{report.id}")
    await session.commit()


async def shared_report(session: AsyncSession, token: str) -> ComparisonOut:
    """The public snapshot. Unknown, revoked and malformed tokens all look the same."""
    if not 20 <= len(token) <= 100:
        raise NotFoundError("report not found")
    report = await session.scalar(
        select(Report).where(
            Report.share_token_hash == token_hash(token), Report.revoked_at.is_(None)
        )
    )
    if report is None:
        raise NotFoundError("report not found")
    return ComparisonOut.model_validate(report.snapshot)
