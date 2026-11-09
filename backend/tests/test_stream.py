"""Unit tests for the replay + live merge algorithm (no Postgres, no Redis).

A list stands in for the event store and an asyncio.Queue for Redis, so every
tricky case (duplicates, gaps, lost publishes, idle periods) is deterministic.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable
from uuid import UUID, uuid4

from app.contracts import AgentName, Event, EventIn, EventType
from app.contracts.stream import Heartbeat, ReplayComplete, StreamEvent
from app.core.events.stream import StreamOutput, stream_run_events

RUN: UUID = uuid4()


def make_event(seq: int) -> Event:
    return Event.from_input(
        EventIn(
            run_id=RUN, agent=AgentName.SYSTEM, type=EventType.RUN_PROGRESS, payload={"step": seq}
        ),
        seq=seq,
    )


class FakeStore:
    """In-memory stand-in for EventStore.read."""

    def __init__(self, seqs: Iterable[int] = ()) -> None:
        self.events: list[Event] = [make_event(s) for s in seqs]
        self.calls = 0

    def add(self, *seqs: int) -> None:
        self.events.extend(make_event(s) for s in seqs)

    async def fetch_after(self, after_seq: int, limit: int) -> list[Event]:
        self.calls += 1
        newer = sorted((e for e in self.events if e.seq > after_seq), key=lambda e: e.seq)
        return newer[:limit]


class FakeLive:
    """In-memory stand-in for the Redis subscription."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue[Event] = asyncio.Queue()

    def push(self, *seqs: int) -> None:
        for seq in seqs:
            self.queue.put_nowait(make_event(seq))

    async def get(self, max_wait_s: float) -> Event | None:
        try:
            return await asyncio.wait_for(self.queue.get(), max_wait_s)
        except TimeoutError:
            return None


def stream(
    store: FakeStore,
    live: FakeLive,
    *,
    after_seq: int = 0,
    page_size: int = 500,
    heartbeat_s: float = 0.05,
) -> AsyncIterator[StreamOutput]:
    return stream_run_events(
        after_seq=after_seq,
        fetch_after=store.fetch_after,
        live=live,
        heartbeat_s=heartbeat_s,
        page_size=page_size,
    )


async def take(messages: AsyncIterator[StreamOutput], count: int) -> list[StreamOutput]:
    out: list[StreamOutput] = []
    async with asyncio.timeout(2):
        async for message in messages:
            out.append(message)
            if len(out) == count:
                break
    return out


def seqs_of(messages: list[StreamOutput]) -> list[int]:
    return [m.event.seq for m in messages if isinstance(m, StreamEvent)]


async def test_replays_history_then_marks_replay_complete() -> None:
    messages = await take(stream(FakeStore(range(1, 4)), FakeLive()), 4)

    assert seqs_of(messages) == [1, 2, 3]
    assert messages[3] == ReplayComplete(last_seq=3)


async def test_empty_run_reports_replay_complete_at_zero() -> None:
    messages = await take(stream(FakeStore(), FakeLive()), 1)

    assert messages == [ReplayComplete(last_seq=0)]


async def test_after_seq_skips_what_the_client_already_has() -> None:
    messages = await take(stream(FakeStore(range(1, 6)), FakeLive(), after_seq=3), 3)

    assert seqs_of(messages) == [4, 5]
    assert messages[2] == ReplayComplete(last_seq=5)


async def test_replay_pages_through_long_histories() -> None:
    store = FakeStore(range(1, 8))

    messages = await take(stream(store, FakeLive(), page_size=2), 8)

    assert seqs_of(messages) == [1, 2, 3, 4, 5, 6, 7]
    assert store.calls == 4  # pages of 2, 2, 2, 1


async def test_live_events_follow_replay() -> None:
    live = FakeLive()
    live.push(3, 4)

    messages = await take(stream(FakeStore(range(1, 3)), live), 5)

    assert seqs_of(messages) == [1, 2, 3, 4]
    assert isinstance(messages[2], ReplayComplete)


async def test_duplicates_from_the_bus_are_dropped() -> None:
    live = FakeLive()
    live.push(2, 3, 3, 4)  # 2 was replayed already; 3 is published twice

    messages = await take(stream(FakeStore(range(1, 3)), live), 5)

    assert seqs_of(messages) == [1, 2, 3, 4]


async def test_gap_is_backfilled_from_the_store_in_order() -> None:
    store = FakeStore(range(1, 3))
    live = FakeLive()
    store.add(3, 4, 5)  # stored, but the bus delivers 5 first, then 3 and 4 late
    live.push(5, 3, 4, 6)
    store.add(6)

    messages = await take(stream(store, live), 7)

    assert seqs_of(messages) == [1, 2, 3, 4, 5, 6]


async def test_idle_connection_gets_heartbeats() -> None:
    messages = await take(stream(FakeStore(range(1, 2)), FakeLive()), 4)

    assert seqs_of(messages) == [1]
    assert isinstance(messages[1], ReplayComplete)
    assert all(isinstance(m, Heartbeat) for m in messages[2:])


async def test_lost_publish_is_recovered_when_idle() -> None:
    store = FakeStore(range(1, 2))
    messages_iter = stream(store, FakeLive())
    first_two = await take(messages_iter, 2)  # event 1 + replay_complete
    store.add(2)  # stored, but its Redis publish was lost

    recovered = await take(messages_iter, 1)

    assert seqs_of(first_two) == [1]
    assert seqs_of(recovered) == [2]
