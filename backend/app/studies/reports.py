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
from app.db.models import ExperimentPlan, Report, Revision, Run, Study
from app.studies.comparison import settings_used
from app.studies.naming import experiment_names

TOKEN_BYTES: Final = 32


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _owned(session: AsyncSession, owner_id: UUID, study_id: UUID) -> Study:
    study = await session.get(Study, study_id)
    if study is None or study.owner_id != owner_id or study.is_fake or study.delete_requested_at:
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
        report=await _with_names(
            session,
            await _with_current_counts(session, ComparisonOut.model_validate(report.snapshot)),
        ),
        shared=active is not None,
        revisions=await revisions(session, study_id),
    )


async def _with_current_counts(session: AsyncSession, body: ComparisonOut) -> ComparisonOut:
    """The owner's view counts each distinct setting once, for every revision (UI round 2).

    A report frozen before contract 0.28.0 stored one count per run ("30 our assumption" for ten
    runs sharing three settings). The snapshot is not rewritten: the count is taken again from
    the stored config diffs of the same runs the verdicts used. A shared copy stays as frozen
    (`shared_report`): what was shared is what is shown.
    """
    run_ids = {run_id for verdict in body.verdicts for run_id in verdict.run_ids}
    if not run_ids:
        return body
    runs = (await session.scalars(select(Run).where(Run.id.in_(run_ids)))).all()
    if len(runs) != len(run_ids):
        return body  # a run is gone: keep what was recorded
    counted = await settings_used(session, body.revision_id, runs)
    if counted == body.settings:
        return body
    # Two counts of one report must not pass silently: say which this is.
    note = (
        "The settings below are counted once per distinct setting, with the assumed values taken "
        "from the ledger as they are. The shared copy and the download of this older report keep "
        "the count they were made with."
    )
    return body.model_copy(update={"settings": counted, "warnings": [*body.warnings, note]})


async def _with_names(session: AsyncSession, body: ComparisonOut) -> ComparisonOut:
    """Adds a readable name per experiment, from the reproduction plan of the report's revision."""
    # The plan the verdicts' own runs belong to; for a report with no runs, the revision's
    # latest reproduction plan.
    run_ids = {run_id for verdict in body.verdicts for run_id in verdict.run_ids}
    plan_ids = (
        set(
            (
                await session.scalars(
                    select(Run.plan_id).where(Run.id.in_(run_ids), Run.plan_id.is_not(None))
                )
            ).all()
        )
        if run_ids
        else set()
    )
    if len(plan_ids) > 1:
        return body  # runs of several plans: no single set of names is right
    query = select(ExperimentPlan).where(
        ExperimentPlan.revision_id == body.revision_id,
        ExperimentPlan.inference_study_id.is_(None),
        ExperimentPlan.lab.is_(False),
    )
    if plan_ids:
        query = select(ExperimentPlan).where(ExperimentPlan.id.in_(plan_ids))
    plan = await session.scalar(query.order_by(ExperimentPlan.created_at.desc()).limit(1))
    if plan is None:
        return body
    return body.model_copy(update={"experiment_names": experiment_names(plan.entries)})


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
    # Locked and read again: a delete that committed since the check above must win, or a new
    # link would outlive the delete request.
    locked = await session.get(Study, study_id, with_for_update=True, populate_existing=True)
    if locked is None or locked.delete_requested_at is not None:
        raise NotFoundError("study not found")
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
        select(Report)
        .join(Study, Study.id == Report.study_id)
        .where(
            Report.share_token_hash == token_hash(token),
            Report.revoked_at.is_(None),
            Study.delete_requested_at.is_(None),  # a Study being deleted shares nothing
        )
    )
    if report is None:
        raise NotFoundError("report not found")
    # Names are labels read from the same revision's plan, not results: every number, verdict
    # and count on a shared page is the frozen copy's.
    return await _with_names(session, ComparisonOut.model_validate(report.snapshot))
