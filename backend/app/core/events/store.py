"""The event store: append events with a gap-free per-run `seq`, and read them back.

How `seq` stays gap-free and collision-free, even with many concurrent writers:

    BEGIN;
      INSERT INTO event_streams (run_id, last_seq) VALUES (:run, 1)
      ON CONFLICT (run_id) DO UPDATE SET last_seq = event_streams.last_seq + 1
      RETURNING last_seq;                      -- row lock: other writers for this run wait
      INSERT INTO events (..., seq) VALUES (..., <returned last_seq>);
    COMMIT;                                    -- lock released, next writer gets +1

- Two writers on the SAME run are serialised by the row lock → no duplicate seq.
- If the transaction fails, the counter rolls back with it → no gap.
- Writers on DIFFERENT runs lock different rows → they never wait for each other.
- UNIQUE(run_id, seq) on `events` is a final safety net.

After COMMIT the event is published to Redis (best effort, see bus.py).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts.events import AgentName, Event, EventIn, EventType
from app.core.events.bus import EventBus
from app.core.logging import get_logger
from app.core.metrics import EVENTS_APPENDED_TOTAL
from app.db.models import EventRecord, EventStream

MAX_READ_LIMIT: Final[int] = 1000

logger = get_logger(__name__)


def _to_record(event: Event) -> EventRecord:
    return EventRecord(
        run_id=event.run_id,
        seq=event.seq,
        paper_id=event.paper_id,
        ts=event.ts,
        agent=event.agent.value,
        type=event.type.value,
        payload=event.payload,
        schema_version=event.schema_version,
    )


def _to_contract(record: EventRecord) -> Event:
    return Event(
        schema_version=record.schema_version,
        run_id=record.run_id,
        paper_id=record.paper_id,
        agent=AgentName(record.agent),
        type=EventType(record.type),
        ts=record.ts,
        payload=record.payload,
        seq=record.seq,
    )


class EventStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], bus: EventBus) -> None:
        self._session_factory = session_factory
        self._bus = bus

    async def append(self, event: EventIn) -> Event:
        """Store one event (assigning its seq), then announce it on the bus."""
        async with self._session_factory.begin() as session:
            stored = await self.append_in_session(session, event)
        # Committed: the event is durable. Only now tell listeners about it.
        await self.publish_committed([stored])
        return stored

    async def append_in_session(self, session: AsyncSession, event: EventIn) -> Event:
        """Store one event in the caller's transaction, so it commits with a state change.

        The caller must call `publish_committed` after its commit, and never before.
        """
        seq = await self._next_seq(session, event.run_id)
        stored = Event.from_input(event, seq=seq)
        session.add(_to_record(stored))
        return stored

    async def publish_committed(self, events: Sequence[Event]) -> None:
        """Announce events that are already committed. Lost publishes are healed on read."""
        for stored in events:
            EVENTS_APPENDED_TOTAL.labels(stored.type.value).inc()
            await self._bus.publish(stored)

    async def read(self, run_id: UUID, *, after_seq: int = 0, limit: int = 500) -> list[Event]:
        """Events of one run with seq > after_seq, oldest first, at most `limit`."""
        limit = max(1, min(limit, MAX_READ_LIMIT))
        query = (
            select(EventRecord)
            .where(EventRecord.run_id == run_id, EventRecord.seq > after_seq)
            .order_by(EventRecord.seq)
            .limit(limit)
        )
        async with self._session_factory() as session:
            records = (await session.scalars(query)).all()
        return [_to_contract(record) for record in records]

    async def last_seq(self, run_id: UUID) -> int:
        """Highest seq handed out for this run (0 if the run has no events)."""
        async with self._session_factory() as session:
            value = await session.scalar(
                select(EventStream.last_seq).where(EventStream.run_id == run_id)
            )
        return value or 0

    @staticmethod
    async def _next_seq(session: AsyncSession, run_id: UUID) -> int:
        statement = (
            pg_insert(EventStream)
            .values(run_id=run_id, last_seq=1)
            .on_conflict_do_update(
                index_elements=[EventStream.run_id],
                set_={"last_seq": EventStream.last_seq + 1, "updated_at": func.now()},
            )
            .returning(EventStream.last_seq)
        )
        seq: int = (await session.execute(statement)).scalar_one()
        return seq
