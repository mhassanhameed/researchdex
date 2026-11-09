"""Merge stored history and live events into one ordered, gap-free, duplicate-free stream.

This is the algorithm behind the run-events WebSocket. It is written against two
small interfaces (a `fetch_after` function and a `LiveEvents` source) instead of
Postgres and Redis directly, so it can be unit-tested with fakes.

    1. (caller) subscribe to live events FIRST, so nothing can slip past unseen
    2. replay: page through stored events with seq > after_seq
    3. send replay_complete
    4. loop:
         live event arrives   → seq <= last: duplicate, drop
                                seq == last+1: send it
                                seq  > last+1: a gap (missed or out-of-order publish)
                                               → backfill from the store, then continue
         nothing for a while  → reconcile with the store (catches lost publishes);
                                if still nothing new, send a heartbeat
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol

from app.contracts.events import Event
from app.contracts.stream import Heartbeat, ReplayComplete, StreamEvent

FetchAfter = Callable[[int, int], Awaitable[list[Event]]]
"""(after_seq, limit) -> stored events with seq > after_seq, oldest first."""

StreamOutput = StreamEvent | ReplayComplete | Heartbeat


class LiveEvents(Protocol):
    async def get(self, max_wait_s: float) -> Event | None:
        """Next live event, or None if none arrived within `max_wait_s` seconds."""
        ...


async def _stored_after(
    fetch_after: FetchAfter, after_seq: int, page_size: int
) -> AsyncIterator[Event]:
    """Yield every stored event with seq > after_seq, page by page."""
    cursor = after_seq
    while True:
        page = await fetch_after(cursor, page_size)
        for event in page:
            yield event
            cursor = event.seq
        if len(page) < page_size:
            return


async def stream_run_events(
    *,
    after_seq: int,
    fetch_after: FetchAfter,
    live: LiveEvents,
    heartbeat_s: float,
    page_size: int = 500,
) -> AsyncIterator[StreamOutput]:
    last = after_seq

    # 2. Replay history.
    async for event in _stored_after(fetch_after, last, page_size):
        if event.seq > last:
            last = event.seq
            yield StreamEvent(event=event)

    # 3. History done.
    yield ReplayComplete(last_seq=last)

    # 4. Live.
    while True:
        incoming = await live.get(max_wait_s=heartbeat_s)

        if incoming is not None and incoming.seq <= last:
            continue  # duplicate (already sent during replay or backfill)

        if incoming is not None and incoming.seq == last + 1:
            last = incoming.seq
            yield StreamEvent(event=incoming)
            continue

        # Either a gap (incoming.seq > last + 1) or an idle timeout: ask the store.
        caught_up = False
        async for event in _stored_after(fetch_after, last, page_size):
            if event.seq > last:
                last = event.seq
                caught_up = True
                yield StreamEvent(event=event)

        if incoming is not None and incoming.seq == last + 1:
            # Not yet visible in the store (should not happen: we publish after commit).
            last = incoming.seq
            yield StreamEvent(event=incoming)
        elif incoming is None and not caught_up:
            yield Heartbeat()
