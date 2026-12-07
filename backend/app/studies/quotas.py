"""Daily per-user quotas counted in Postgres (Stage 7, public deployment).

They protect money and capacity, so they fail closed and survive a Redis flush. Admins are exempt.
The model-token quota lives in the LLM gateway and the compute-dollar quota in execution, where
the spending happens; this module holds the Study-creation quota.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import QuotaExceededError
from app.db.models import DeletedStudy, Study

WINDOW = timedelta(days=1)


async def check_new_study(
    session: AsyncSession, *, owner_id: UUID, role: str, per_day: int, now: datetime | None = None
) -> None:
    """Refuse a new Study when the owner created `per_day` in the last 24 hours."""
    if role == "admin" or per_day <= 0:
        return
    now = now or datetime.now(UTC)
    count, oldest = (
        await session.execute(
            select(func.count(), func.min(Study.created_at)).where(
                Study.owner_id == owner_id, Study.created_at >= now - WINDOW
            )
        )
    ).one()
    # A deleted Study still counts (UI round 2): deleting must never hand back quota.
    gone, oldest_gone = (
        await session.execute(
            select(func.count(), func.min(DeletedStudy.created_at)).where(
                DeletedStudy.owner_id == owner_id, DeletedStudy.created_at >= now - WINDOW
            )
        )
    ).one()
    count += gone
    oldest = min((at for at in (oldest, oldest_gone) if at is not None), default=None)
    if count >= per_day:
        retry = int(((oldest or now) + WINDOW - now).total_seconds())
        raise QuotaExceededError(
            f"daily quota reached: at most {per_day} new Studies per 24 hours",
            retry_after_s=retry,
            details={"quota": "studies_per_day", "max": per_day},
        )
