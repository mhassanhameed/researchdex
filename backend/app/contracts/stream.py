"""Stream contract: the messages a client receives over the run-events WebSocket,
and the page returned by the REST replay endpoint.

WebSocket protocol for `/api/v1/runs/{run_id}/events?after_seq=N`:

    server → client, in this order:
      {"kind": "event", "event": {...seq: N+1...}}      ← history after N, oldest first
      {"kind": "event", "event": {...}}                 ← ...
      {"kind": "replay_complete", "last_seq": 41}       ← history done, now live
      {"kind": "event", "event": {...seq: 42...}}       ← live events as they happen
      {"kind": "heartbeat", "ts": "..."}                ← when idle, every few seconds

Guarantees: events arrive in `seq` order, with no gaps and no duplicates. A client
that disconnects reconnects with `after_seq=<last seq it saw>` and misses nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, RootModel

from app.contracts.common import Contract
from app.contracts.events import Event


def _utcnow() -> datetime:
    return datetime.now(UTC)


class StreamEvent(Contract):
    kind: Literal["event"] = "event"
    event: Event


class ReplayComplete(Contract):
    """Sent once, after the stored history has been delivered and before live events."""

    kind: Literal["replay_complete"] = "replay_complete"
    last_seq: int = Field(ge=0, description="Highest seq delivered so far (0 = no events yet).")


class Heartbeat(Contract):
    """Keep-alive while a run is idle; lets both sides detect dead connections."""

    kind: Literal["heartbeat"] = "heartbeat"
    ts: AwareDatetime = Field(default_factory=_utcnow)


StreamItem = Annotated[StreamEvent | ReplayComplete | Heartbeat, Field(discriminator="kind")]


class StreamMessage(RootModel[StreamItem]):
    """Any message on the run-events WebSocket. `kind` tells the client which one."""


class EventPage(Contract):
    """REST replay page: `GET /api/v1/runs/{run_id}/events?after_seq=N&limit=M`."""

    events: list[Event]
    last_seq: int = Field(ge=0, description="seq of the last event in this page (or after_seq).")
    has_more: bool = Field(description="True if more events exist after this page.")
