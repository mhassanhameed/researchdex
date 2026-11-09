"""The event store: gap-free per-run seq under concurrency, reads, and Redis fan-out."""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.contracts import AgentName, Event, EventIn, EventType
from app.core.events import EventBus, EventStore
from app.core.events import store as store_module
from app.db.session import create_session_factory

pytestmark = pytest.mark.integration


def _event(run_id: UUID, n: int = 0) -> EventIn:
    return EventIn(
        run_id=run_id,
        agent=AgentName.CODER,
        type=EventType.AGENT_MESSAGE,
        payload={"message": f"step {n}", "nested": {"values": [n, n * 0.5]}},
    )


async def test_seq_starts_at_one_and_increments(event_store: EventStore) -> None:
    run = uuid4()

    stored = [await event_store.append(_event(run, n)) for n in range(3)]

    assert [e.seq for e in stored] == [1, 2, 3]
    assert await event_store.last_seq(run) == 3


async def test_each_run_has_its_own_sequence(event_store: EventStore) -> None:
    run_a, run_b = uuid4(), uuid4()

    await event_store.append(_event(run_a))
    await event_store.append(_event(run_a))
    first_b = await event_store.append(_event(run_b))

    assert first_b.seq == 1


async def test_concurrent_appends_get_unique_gap_free_seqs(event_store: EventStore) -> None:
    run = uuid4()

    stored = await asyncio.gather(*(event_store.append(_event(run, n)) for n in range(50)))

    assert sorted(e.seq for e in stored) == list(range(1, 51))


async def test_failed_append_leaves_no_gap(
    event_store: EventStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = uuid4()

    def explode(_: Event) -> object:
        raise RuntimeError("simulated crash after the seq was taken")

    with monkeypatch.context() as patch:
        patch.setattr(store_module, "_to_record", explode)
        with pytest.raises(RuntimeError):
            await event_store.append(_event(run))

    survivor = await event_store.append(_event(run))
    assert survivor.seq == 1  # the counter rolled back with the failed transaction


async def test_read_round_trips_and_pages(event_store: EventStore) -> None:
    run = uuid4()
    stored = [await event_store.append(_event(run, n)) for n in range(5)]

    assert await event_store.read(run) == stored
    assert await event_store.read(run, after_seq=2, limit=2) == stored[2:4]
    assert await event_store.read(run, after_seq=5) == []
    assert await event_store.read(uuid4()) == []


async def test_unknown_run_has_last_seq_zero(event_store: EventStore) -> None:
    assert await event_store.last_seq(uuid4()) == 0


async def test_appended_event_is_published_to_subscribers(
    event_store: EventStore, redis_client: Redis
) -> None:
    run = uuid4()
    async with EventBus(redis_client).subscribe(run) as live:
        stored = await event_store.append(_event(run))
        received = await live.get(max_wait_s=2)

    assert received == stored


async def test_subscription_returns_none_when_idle(redis_client: Redis) -> None:
    async with EventBus(redis_client).subscribe(uuid4()) as live:
        assert await live.get(max_wait_s=0.2) is None


async def test_redis_outage_does_not_lose_or_fail_the_append(db_engine: AsyncEngine) -> None:
    dead_redis = Redis.from_url("redis://localhost:1/0", socket_connect_timeout=0.2)
    store = EventStore(create_session_factory(db_engine), EventBus(dead_redis))
    run = uuid4()

    stored = await store.append(_event(run))

    assert stored.seq == 1
    assert await store.read(run) == [stored]  # durable in Postgres despite Redis being down
    await dead_redis.aclose()
