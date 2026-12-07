"""Writing a model call's cost row so that it is never lost (UI round 2).

A Study can be deleted while a model call for it is still in flight (a question being answered).
The call was paid for, so its row must still be written: without the Study, and with the owner
taken from the Study's tombstone, so that it keeps counting against that owner's daily quota.
"""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.db.models import DeletedStudy, ModelCall, Paper

logger = get_logger(__name__)


async def record_call(
    sessions: async_sessionmaker[AsyncSession], make_row: Callable[[], ModelCall]
) -> None:
    try:
        async with sessions.begin() as session:
            session.add(make_row())
        return
    except IntegrityError:
        row = make_row()
        async with sessions() as session:
            gone = (
                await session.get(DeletedStudy, row.study_id) if row.study_id is not None else None
            )
        if gone is None:
            raise  # not a deleted Study: the failure is the caller's to see
    logger.warning("model_call_for_deleted_study", study_id=str(row.study_id))
    async with sessions.begin() as session:
        row.owner_id = gone.owner_id
        row.study_id = None
        if row.paper_id is not None and await session.get(Paper, row.paper_id) is None:
            row.paper_id = None
            row.response = None  # the paper's content is gone; only the cost stays
        session.add(row)
