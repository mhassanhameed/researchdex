"""Fixed-window rate limits on Redis (Stage 7, public deployment).

A limit counts requests per key in a window: `INCR`, with the window's expiry set by the first hit.
It protects the API from bursts (logins, registrations, uploads, package builds); daily quotas
that must survive a Redis flush are counted in Postgres instead (`app/studies/quotas.py`).

If Redis cannot be reached the request is allowed and the failure is logged: a rate limit is a
guard against abuse, not a correctness check, and the API must not go down with its cache.
Quotas that protect money are in Postgres and fail closed.
"""

from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.errors import RateLimitedError
from app.core.logging import get_logger

logger = get_logger(__name__)

PREFIX = "rl:"


@dataclass(frozen=True)
class Limit:
    name: str
    max_hits: int
    window_s: int


async def hit(redis: Redis, limit: Limit, subject: str) -> None:
    """Count one request by `subject` (a user id or a client address); raise when over the limit."""
    if limit.max_hits <= 0:
        return  # 0 turns the limit off (settings)
    key = f"{PREFIX}{limit.name}:{subject}"
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, limit.window_s, nx=True)
            pipe.ttl(key)
            count, _, ttl = await pipe.execute()
    except (RedisError, OSError) as exc:
        logger.warning("rate_limit_unavailable", limit=limit.name, error=type(exc).__name__)
        return
    if int(count) > limit.max_hits:
        retry = int(ttl) if int(ttl) > 0 else limit.window_s
        raise RateLimitedError(
            f"too many requests ({limit.name}): at most {limit.max_hits} per "
            f"{limit.window_s} s. Try again in {retry} s.",
            retry_after_s=retry,
            details={"limit": limit.name, "max": limit.max_hits, "window_s": limit.window_s},
        )
