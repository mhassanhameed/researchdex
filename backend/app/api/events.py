"""Run events over HTTP (replay page) and WebSocket (replay, then live).

    GET  /api/v1/runs/{run_id}/events?after_seq=0&limit=500   → EventPage (JSON)
    WS   /api/v1/runs/{run_id}/events?after_seq=0             → StreamMessage frames

The React app uses the WebSocket. The GET endpoint exists for debugging, exports,
scripts and tests (`curl` cannot speak WebSocket).
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status

from app.contracts.events import Event
from app.contracts.stream import EventPage
from app.core.config import Settings
from app.core.events import EventBus, EventStore, get_event_store, stream_run_events
from app.core.logging import bind_context, clear_context, get_logger
from app.core.metrics import WEBSOCKET_CONNECTIONS

router = APIRouter(prefix="/runs", tags=["events"])
logger = get_logger(__name__)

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
    settings: Settings = websocket.app.state.settings
    store: EventStore = websocket.app.state.event_store
    bus: EventBus = websocket.app.state.event_bus

    async def fetch_after(seq: int, limit: int) -> list[Event]:
        return await store.read(run_id, after_seq=seq, limit=limit)

    async def pump() -> None:
        """Send replay + live events until the client leaves or something fails."""
        # Subscribe BEFORE replaying, so an event stored during the replay is not missed.
        async with bus.subscribe(run_id) as live:
            async for message in stream_run_events(
                after_seq=after_seq,
                fetch_after=fetch_after,
                live=live,
                heartbeat_s=settings.ws_heartbeat_s,
                page_size=settings.event_page_size,
            ):
                await websocket.send_text(message.model_dump_json())

    async def watch_for_disconnect() -> None:
        """Return as soon as the client closes, so resources are freed immediately
        instead of at the next heartbeat. Messages from the client are ignored."""
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass

    # Browsers do NOT apply CORS to WebSockets, so check the Origin ourselves: only our
    # frontend's origins (or non-browser clients, which send no Origin) may connect.
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        logger.warning("ws_origin_rejected", origin=origin, run_id=str(run_id))
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    WEBSOCKET_CONNECTIONS.inc()
    bind_context(run_id=str(run_id))
    logger.info("ws_connected", after_seq=after_seq)
    tasks = {asyncio.create_task(pump()), asyncio.create_task(watch_for_disconnect())}
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            task.result()  # re-raise a failure from pump(), if any
        logger.info("ws_disconnected")
    except WebSocketDisconnect:
        logger.info("ws_disconnected")
    except Exception:
        # Redis/Postgres failure mid-stream: tell the client to reconnect (it resumes by seq).
        logger.exception("ws_stream_failed")
        await _close_quietly(websocket, status.WS_1011_INTERNAL_ERROR, "stream failed; reconnect")
    finally:
        for task in tasks:
            task.cancel()
        WEBSOCKET_CONNECTIONS.dec()
        clear_context()


async def _close_quietly(websocket: WebSocket, code: int, reason: str) -> None:
    with suppress(RuntimeError):  # already closed by the client
        await websocket.close(code=code, reason=reason)
