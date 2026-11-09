"""Developer-only run events over HTTP (replay page) and WebSocket (replay, then live).

    GET  /api/v1/runs/{run_id}/events?after_seq=0&limit=500   → EventPage (JSON)
    WS   /api/v1/runs/{run_id}/events?after_seq=0             → StreamMessage frames

Mounted only with the other developer routes: these have no ownership check. The product
routes are `/api/v1/studies/{id}/events`.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, WebSocket

from app.api.event_stream import serve_event_stream
from app.contracts.stream import EventPage
from app.core.events import EventStore, get_event_store

router = APIRouter(prefix="/runs", tags=["events"])
AfterSeq = Annotated[int, Query(ge=0, description="Return events with seq greater than this.")]


@router.get("/{run_id}/events", response_model=EventPage)
async def list_run_events(
    run_id: UUID,
    store: Annotated[EventStore, Depends(get_event_store)],
    after_seq: AfterSeq = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> EventPage:
    # Ask for one extra row: if it exists, there is another page.
    events = await store.read(run_id, after_seq=after_seq, limit=limit + 1)
    has_more = len(events) > limit
    page = events[:limit]
    return EventPage(
        events=page,
        last_seq=page[-1].seq if page else after_seq,
        has_more=has_more,
    )


@router.websocket("/{run_id}/events")
async def stream_run_events_ws(websocket: WebSocket, run_id: UUID, after_seq: AfterSeq = 0) -> None:
    await serve_event_stream(websocket, run_id, after_seq=after_seq)
