"""The event system: store (Postgres), bus (Redis fan-out), stream merger, fake run.

How other code emits an event (Yousaf's and Azaan's agents, workers, routes):

    from app.contracts import AgentName, EventIn, EventType
    from app.core.events import get_event_store

    store = get_event_store(request)            # in a route; workers get it at startup
    event = await store.append(EventIn(run_id=run_id, paper_id=paper_id,
                                       agent=AgentName.CODER,
                                       type=EventType.CODE_GENERATED,
                                       payload={"tool": "attention", "lines": 42}))
    event.seq                                    # assigned by the store
"""

from __future__ import annotations

from fastapi import Request

from app.core.events.bus import EventBus, RedisSubscription, channel_for
from app.core.events.store import EventStore
from app.core.events.stream import LiveEvents, stream_run_events


def get_event_store(request: Request) -> EventStore:
    """FastAPI dependency: the process-wide event store created in the lifespan."""
    store: EventStore = request.app.state.event_store
    return store


__all__ = [
    "EventBus",
    "EventStore",
    "LiveEvents",
    "RedisSubscription",
    "channel_for",
    "get_event_store",
    "stream_run_events",
]
