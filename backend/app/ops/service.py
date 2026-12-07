"""The compute kill switch and the admin Ops summary (Stage 7, F23 minimal).

The switch is a row in `system_flags`, so it survives restarts and a Redis flush. While it is on,
`ExecutionService._start` submits nothing new: planned runs stay PLANNED and start when it is
turned off. Runs already in flight are not killed (stopping them could lose paid work); an admin
can still cancel a Study the usual way. Every change is audited.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Final
from uuid import UUID

from sqlalchemy import cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Date

from app.auth import service as auth
from app.contracts.ops import (
    ComputePauseOut,
    DaySpend,
    Failure,
    InviteCreatedOut,
    InviteList,
    InviteOut,
    OpsSummaryOut,
    StudySpend,
)
from app.core.audit import record_audit
from app.core.errors import ForbiddenError
from app.db.models import ComputeLedgerEntry, Invite, ModelCall, Run, Study, SystemFlag, User

COMPUTE_PAUSED: Final = "compute_paused"
DAYS: Final = 7
TOP: Final = 20


def require_admin(role: str) -> None:
    if role != "admin":
        raise ForbiddenError("the Ops page is for admins only")


async def compute_pause(session: AsyncSession) -> ComputePauseOut:
    row = await session.get(SystemFlag, COMPUTE_PAUSED)
    if row is None:
        return ComputePauseOut(paused=False)
    email = None
    if row.updated_by is not None:
        email = await session.scalar(select(User.email).where(User.id == row.updated_by))
    return ComputePauseOut(
        paused=bool(row.value.get("paused", False)),
        reason=row.value.get("reason"),
        updated_at=row.updated_at,
        updated_by=email,
    )


async def is_compute_paused(session: AsyncSession) -> bool:
    row = await session.get(SystemFlag, COMPUTE_PAUSED)
    return row is not None and bool(row.value.get("paused", False))


async def set_compute_pause(
    session: AsyncSession, *, actor_id: UUID, role: str, paused: bool, reason: str
) -> ComputePauseOut:
    require_admin(role)
    row = await session.get(SystemFlag, COMPUTE_PAUSED, with_for_update=True)
    value = {"paused": paused, "reason": reason}
    if row is None:
        session.add(SystemFlag(key=COMPUTE_PAUSED, value=value, updated_by=actor_id))
    else:
        row.value = value
        row.updated_by = actor_id
    record_audit(
        session,
        action="ops.compute_paused" if paused else "ops.compute_resumed",
        user_id=actor_id,
        target=COMPUTE_PAUSED,
        data={"reason": reason},
    )
    await session.flush()
    stored = await session.get(SystemFlag, COMPUTE_PAUSED)
    if stored is not None:
        await session.refresh(stored)  # updated_at is set by the database
    return await compute_pause(session)


async def summary(
    session: AsyncSession, *, role: str, now: datetime | None = None
) -> OpsSummaryOut:
    require_admin(role)
    now = now or datetime.now(UTC)
    since = now - timedelta(days=DAYS)

    runs = dict(
        (await session.execute(select(Run.status, func.count()).group_by(Run.status)))
        .tuples()
        .all()
    )
    studies = dict(
        (await session.execute(select(Study.status, func.count()).group_by(Study.status)))
        .tuples()
        .all()
    )
    queued = await session.scalar(
        text(
            "SELECT count(*) FROM procrastinate_jobs"
            " WHERE status = 'todo' AND queue_name = 'pipeline'"
        )
    )

    llm_day = cast(func.timezone("UTC", ModelCall.created_at), Date)
    llm_rows = await session.execute(
        select(llm_day, ModelCall.study_id, func.sum(ModelCall.cost_usd))
        .where(ModelCall.created_at >= since, ModelCall.cached.is_(False))
        .group_by(llm_day, ModelCall.study_id)
    )
    cmp_day = cast(func.timezone("UTC", ComputeLedgerEntry.at), Date)
    cmp_rows = await session.execute(
        select(cmp_day, ComputeLedgerEntry.study_id, func.sum(ComputeLedgerEntry.usd))
        .where(ComputeLedgerEntry.at >= since)
        .group_by(cmp_day, ComputeLedgerEntry.study_id)
    )
    by_day: dict[date, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    by_study: dict[UUID, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for index, rows in ((0, llm_rows), (1, cmp_rows)):
        for day, study_id, usd in rows.tuples():
            by_day[day][index] += Decimal(usd or 0)
            if study_id is not None:
                by_study[study_id][index] += Decimal(usd or 0)
    today = now.astimezone(UTC).date()
    spend_by_day = [
        DaySpend(day=d, llm_usd=by_day[d][0], compute_usd=by_day[d][1])
        for d in (today - timedelta(days=i) for i in range(DAYS))
    ]
    top = sorted(by_study.items(), key=lambda kv: kv[1][0] + kv[1][1], reverse=True)[:TOP]
    names = {
        sid: (title, email)
        for sid, title, email in (
            await session.execute(
                select(Study.id, Study.title, User.email)
                .join(User, User.id == Study.owner_id)
                .where(Study.id.in_([sid for sid, _ in top]))
            )
        ).tuples()
    }
    spend_by_study = [
        StudySpend(
            study_id=sid,
            title=names.get(sid, ("(deleted)", ""))[0],
            owner=names.get(sid, ("", "(deleted)"))[1],
            llm_usd=usd[0],
            compute_usd=usd[1],
        )
        for sid, usd in top
    ]

    failed_runs = await session.execute(
        select(Run.id, Run.study_id, Run.ended_at, Run.failure_detail)
        .where(Run.status == "FAILED", Run.ended_at >= since, Run.study_id.is_not(None))
        .order_by(Run.ended_at.desc())
        .limit(TOP)
    )
    failed_studies = await session.execute(
        select(Study.id, Study.updated_at, Study.failure_reason)
        .where(Study.status == "FAILED", Study.updated_at >= since)
        .order_by(Study.updated_at.desc())
        .limit(TOP)
    )
    failures = [
        Failure(kind="run", id=rid, study_id=sid, at=at, reason=why)
        for rid, sid, at, why in failed_runs.tuples()
        if sid is not None and at is not None
    ] + [
        Failure(kind="study", id=sid, study_id=sid, at=at, reason=why)
        for sid, at, why in failed_studies.tuples()
    ]
    failures.sort(key=lambda f: f.at, reverse=True)

    return OpsSummaryOut(
        pause=await compute_pause(session),
        runs_by_status=runs,
        studies_by_status=studies,
        queued_jobs=int(queued or 0),
        spend_by_day=spend_by_day,
        spend_by_study=spend_by_study,
        failures=failures[:TOP],
    )


# ---------------------------------------------------------------- invites (UI round 2)
def _invite_out(invite: Invite, email: str | None) -> InviteOut:
    return InviteOut(
        id=auth.invite_id(invite.code),
        hint=invite.code[:4],
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        created_by=email,
    )


async def list_invites(session: AsyncSession, *, role: str) -> InviteList:
    require_admin(role)
    rows = await auth.active_invites(session)
    return InviteList(invites=[_invite_out(invite, email) for invite, email in rows])


async def create_invite(
    session: AsyncSession, *, actor_id: UUID, role: str, valid_for: timedelta
) -> InviteCreatedOut:
    """The existing invite service makes the code (and audits it); the code is returned once."""
    require_admin(role)
    code = await auth.create_invite(session, valid_for=valid_for, created_by=actor_id)
    invite = await session.get(Invite, code)
    email = await session.scalar(select(User.email).where(User.id == actor_id))
    if invite is None:  # cannot happen: it was committed just above
        raise ForbiddenError("the invite could not be created")
    return InviteCreatedOut(code=code, invite=_invite_out(invite, email))


async def revoke_invite(session: AsyncSession, *, actor_id: UUID, role: str, invite: str) -> None:
    require_admin(role)
    await auth.revoke_invite(session, invite=invite, revoked_by=actor_id)
