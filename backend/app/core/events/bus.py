"""Redis fan-out: tell every open WebSocket that a new event exists.

Redis pub/sub is fire-and-forget: a message published while nobody listens is lost.
That is fine here because Redis is only the *doorbell*. Postgres is the source of
truth, and the stream merger (stream.py) re-reads Postgres to fill any gap. So:

- publishing never raises: if Redis is down, the event is already safely stored;
- subscribing waits for Redis to confirm, so nothing published afterwards is missed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Final
from uuid import UUID

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError

from app.contracts.events import Event
from app.core.logging import get_logger
from app.core.metrics import EVENT_PUBLISH_FAILURES_TOTAL

CHANNEL_PREFIX: Final[str] = "researchdex:events:"
SUBSCRIBE_CONFIRM_TIMEOUT_S: Final[float] = 5.0
_POLL_SLICE_S: Final[float] = 1.0  # stay below the client's socket timeout

logger = get_logger(__name__)


def channel_for(run_id: UUID) -> str:
    return f"{CHANNEL_PREFIX}{run_id}"


class RedisSubscription:
    """Live events for one run. `get()` returns the next event, or None on timeout."""

    def __init__(self, pubsub: PubSub) -> None:
        self._pubsub = pubsub

    async def get(self, max_wait_s: float) -> Event | None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max_wait_s
        while (remaining := deadline - loop.time()) > 0:
            message = await self._pubsub.get_message(
                ignore_subscribe_messages=True, timeout=min(remaining, _POLL_SLICE_S)
            )
            if message is None or message.get("type") != "message":
                continue
            try:
                return Event.model_validate_json(message["data"])
            except ValidationError:
                # A malformed message must not kill the stream; the DB has the truth.
                logger.warning("malformed_event_on_bus", channel=message.get("channel"))
        return None


class EventBus:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def publish(self, event: Event) -> None:
        """Best effort: log and count failures, never raise (the event is already stored)."""
        try:
            await self._redis.publish(channel_for(event.run_id), event.model_dump_json())
        except (RedisError, OSError) as exc:
            EVENT_PUBLISH_FAILURES_TOTAL.inc()
            logger.warning(
                "event_publish_failed", run_id=str(event.run_id), seq=event.seq, error=repr(exc)
            )

    @asynccontextmanager
    async def subscribe(self, run_id: UUID) -> AsyncIterator[RedisSubscription]:
        pubsub = self._redis.pubsub()
        channel = channel_for(run_id)
        try:
            await pubsub.subscribe(channel)
            await self._wait_for_confirmation(pubsub)
            yield RedisSubscription(pubsub)
        finally:
            # If the connection is already gone, unsubscribing fails; closing still frees it.
            with suppress(RedisError, OSError):
                await pubsub.unsubscribe(channel)
            await pubsub.aclose()  # type: ignore[no-untyped-call]  # redis stubs lack it

    @staticmethod
    async def _wait_for_confirmation(pubsub: PubSub) -> None:
        """Block until Redis acknowledges SUBSCRIBE: from then on no publish is missed."""
        async with asyncio.timeout(SUBSCRIBE_CONFIRM_TIMEOUT_S):
            while True:
                message = await pubsub.get_message(timeout=_POLL_SLICE_S)
                if message is not None and message.get("type") == "subscribe":
                    return
