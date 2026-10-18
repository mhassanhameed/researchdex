"""Shared async Redis client (job queue + event fan-out from Week 2)."""

from __future__ import annotations

from redis.asyncio import Redis

from app.core.config import Settings


def create_redis(settings: Settings) -> Redis:
    client: Redis = Redis.from_url(
        str(settings.redis_url),
        decode_responses=True,
        socket_connect_timeout=settings.dependency_timeout_s,
        socket_timeout=settings.dependency_timeout_s,
        health_check_interval=30,
    )
    return client


async def ping_redis(client: Redis) -> None:
    """Raise if Redis is unreachable. Used by the readiness probe."""
    if not await client.ping():
        raise ConnectionError("redis PING returned a falsy reply")
