"""Advance Studies one step at a time, from database state alone (blueprint §9.1).

Each step is one transaction holding the Study's row lock: the status, any Revision change
and the events commit together. If a worker dies, the lock is released and nothing is
half-done, so the next tick simply carries on.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.studies import (
    RevisionCreatedPayload,
    StudyClassifiedPayload,
    StudyTransitionPayload,
)
from app.core.events import EventStore
from app.core.logging import get_logger
from app.db.models import Revision, Study
from app.studies.fake_steps import FAKE_CLASSIFICATION, FAKE_REASON, next_fake_status
from app.studies.states import TERMINAL, WAITING, StudyStatus, assert_transition

logger = get_logger(__name__)

DEFAULT_BATCH: Final = 100
FAILED_STEP_RETRY: Final = timedelta(seconds=30)
_PARKED: Final = sorted(TERMINAL | WAITING)


async def _current_revision(session: AsyncSession, study: Study) -> Revision | None:
    if study.current_revision_id is None:
        return None
    return await session.get(Revision, study.current_revision_id)


async def _new_revision(
    session: AsyncSession, study: Study, *, parent: Revision | None, reason: str
) -> Revision:
    revision = Revision(
        study_id=study.id,
        number=parent.number + 1 if parent else 1,
        parent_id=parent.id if parent else None,
        reason=reason,
    )
    session.add(revision)
    await session.flush()
    study.current_revision_id = revision.id
    return revision


async def _step(
    session: AsyncSession, store: EventStore, study: Study, *, step_seconds: float
) -> list[Event]:
    """Advance one fake Study by one state. The caller holds the row lock and commits."""
    current = StudyStatus(study.status)
    revision = await _current_revision(session, study)
    target = next_fake_status(
        current,
        revision_number=revision.number if revision else 0,
        max_revisions=study.max_revisions,
    )
    assert_transition(current, target)

    def event(kind: EventType, payload: dict[str, object]) -> EventIn:
        return EventIn(
            run_id=study.id,
            paper_id=study.paper_id,
            agent=AgentName.ORCHESTRATOR,
            type=kind,
            payload=payload,
        )

    pending: list[EventIn] = []
    if current in {StudyStatus.PLANNING, StudyStatus.REVISING}:
        if revision is not None:
            revision.status = "completed"
        parent = revision
        revision = await _new_revision(
            session, study, parent=parent, reason="inference" if parent else "initial"
        )
        pending.append(
            event(
                EventType.REVISION_CREATED,
                RevisionCreatedPayload(
                    revision_id=revision.id,
                    number=revision.number,
                    parent_id=revision.parent_id,
                    reason=revision.reason,
                    fake=True,
                ).model_dump(mode="json"),
            )
        )

    study.status = target.value
    pending.insert(
        0,
        event(
            EventType.STUDY_TRANSITIONED,
            StudyTransitionPayload(
                from_status=current.value,
                to_status=target.value,
                revision_number=revision.number if revision else None,
                fake=True,
            ).model_dump(mode="json"),
        ),
    )

    if target is StudyStatus.CLASSIFIED:
        if revision is None:
            raise RuntimeError("a Study cannot be classified without a Revision")
        revision.status = "completed"
        revision.classification = FAKE_CLASSIFICATION
        revision.reasons = [FAKE_REASON]
        study.next_step_at = None
        pending.append(
            event(
                EventType.STUDY_CLASSIFIED,
                StudyClassifiedPayload(
                    classification=FAKE_CLASSIFICATION,
                    reasons=[FAKE_REASON],
                    revision_number=revision.number,
                    fake=True,
                ).model_dump(mode="json"),
            )
        )
    else:
        study.next_step_at = datetime.now(UTC) + timedelta(seconds=step_seconds)

    return [await store.append_in_session(session, item) for item in pending]


async def advance_study(
    factory: async_sessionmaker[AsyncSession],
    store: EventStore,
    *,
    study_id: UUID,
    expected: StudyStatus,
    step_seconds: float,
) -> bool:
    """Advance only if the Study is still in `expected`, so repeating a step does nothing."""
    async with factory() as session, session.begin():
        study = await session.scalar(select(Study).where(Study.id == study_id).with_for_update())
        if study is None or not study.is_fake or study.status != expected.value:
            return False
        events = await _step(session, store, study, step_seconds=step_seconds)
    await store.publish_committed(events)
    return True


async def _postpone(factory: async_sessionmaker[AsyncSession], study_id: UUID) -> None:
    async with factory() as session, session.begin():
        study = await session.get(Study, study_id, with_for_update=True)
        if study is not None:
            study.next_step_at = datetime.now(UTC) + FAILED_STEP_RETRY


async def tick(
    factory: async_sessionmaker[AsyncSession],
    store: EventStore,
    *,
    step_seconds: float,
    batch: int = DEFAULT_BATCH,
) -> int:
    """Advance every due fake Study by one step. Safe to run concurrently. Returns the count."""
    cutoff = datetime.now(UTC)
    advanced = 0
    for _ in range(batch):
        study_id: UUID | None = None
        try:
            async with factory() as session, session.begin():
                study = await session.scalar(
                    select(Study)
                    .where(
                        Study.is_fake,
                        Study.next_step_at <= cutoff,
                        Study.status.notin_([state.value for state in _PARKED]),
                    )
                    .order_by(Study.next_step_at)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                if study is None:
                    return advanced
                study_id = study.id
                events = await _step(session, store, study, step_seconds=step_seconds)
        except Exception:
            # One bad Study must not stop the others: it is retried later.
            logger.exception("reconciler_step_failed", study_id=str(study_id))
            if study_id is None:
                raise
            await _postpone(factory, study_id)
            continue
        await store.publish_committed(events)
        advanced += 1
    return advanced
