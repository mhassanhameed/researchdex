"""Shared contracts between tracks. See `common.py` for the rules.

`CONTRACT_MODELS` is the registry exported to JSON Schema (and later TypeScript).
When you add a contract (Method Spec, Trace, Fidelity Report, ...), add it here and
run `make contracts`; CI fails if the committed schema files are out of date.
"""

from __future__ import annotations

from typing import Final

from pydantic import BaseModel

from app.contracts.common import SCHEMA_VERSION, Contract
from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.stream import (
    EventPage,
    Heartbeat,
    ReplayComplete,
    StreamEvent,
    StreamMessage,
)

CONTRACT_MODELS: Final[dict[str, type[BaseModel]]] = {
    "event": Event,
    "event_in": EventIn,
    "event_page": EventPage,
    "stream_message": StreamMessage,
}

__all__ = [
    "CONTRACT_MODELS",
    "SCHEMA_VERSION",
    "AgentName",
    "Contract",
    "Event",
    "EventIn",
    "EventPage",
    "EventType",
    "Heartbeat",
    "ReplayComplete",
    "StreamEvent",
    "StreamMessage",
]
