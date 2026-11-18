"""Serve one event stream over a WebSocket: replay, then live."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect, status

from app.contracts.events import Event
from app.core.config import Settings
from app.core.events import EventBus, EventStore, stream_run_events
from app.core.logging import bind_context, clear_context, get_logger
from app.core.metrics import WEBSOCKET_CONNECTIONS

logger = get_logger(__name__)


async def serve_event_stream(
    websocket: WebSocket,
    stream_id: UUID,
    *,
    after_seq: int,
    authorize: Callable[[], Awaitable[bool]] | None = None,
) -> None:
    settings: Settings = websocket.app.state.settings
    store: EventStore = websocket.app.state.event_store
    bus: EventBus = websocket.app.state.event_bus

    async def fetch_after(seq: int, limit: int) -> list[Event]:
        return await store.read(stream_id, after_seq=seq, limit=limit)

    async def pump() -> None:
        """Send replay + live events until the client leaves or something fails."""
        # Subscribe BEFORE replaying, so an event stored during the replay is not missed.
        async with bus.subscribe(stream_id) as live:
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
    if origin is not None and not _origin_allowed(origin, websocket, settings):
        logger.warning("ws_origin_rejected", origin=origin, run_id=str(stream_id))
        await _refuse(websocket)
        return
    if authorize is not None and not await authorize():
        await _refuse(websocket)
        return

    await websocket.accept()
    WEBSOCKET_CONNECTIONS.inc()
    bind_context(run_id=str(stream_id))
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


async def _refuse(websocket: WebSocket) -> None:
    """Accept first: closing before that is an HTTP 403, and a browser cannot see the code."""
    await websocket.accept()
    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)


async def _close_quietly(websocket: WebSocket, code: int, reason: str) -> None:
    with suppress(RuntimeError):  # already closed by the client
        await websocket.close(code=code, reason=reason)


def _origin_allowed(origin: str, websocket: WebSocket, settings: Settings) -> bool:
    """A listed origin, or the page's own origin (Stage 7, security audit L1).

    In production Caddy serves the app and the API on one origin and `CORS_ORIGINS` is empty,
    so the browser's same-origin WebSocket must be accepted by its Host. A page on another site
    cannot make a browser send our Host with its own Origin equal to it. Plain http only on a
    developer machine."""
    if origin in settings.cors_origins:
        return True
    host = websocket.headers.get("host")
    if not host:
        return False
    schemes = ("https",) if not settings.dev_endpoints_enabled else ("https", "http")
    return any(origin == f"{scheme}://{host}" for scheme in schemes)
