"""Fixed-window rate limits on Redis (Stage 7, public deployment).

A limit counts requests per key in a window: `INCR`, with the window's expiry set by the first hit.
It protects the API from bursts (logins, registrations, uploads, package builds); daily quotas
that must survive a Redis flush are counted in Postgres instead (`app/studies/quotas.py`).

If Redis cannot be reached the request is allowed and the failure is logged: a rate limit is a
guard against abuse, not a correctness check, and the API must not go down with its cache.
Quotas that protect money are in Postgres and fail closed. Limits that guard credentials
(login, registration) fail closed too (`Limit.fail_closed`, security L9): without them a Redis
outage would open unlimited password guessing.

Client addresses are keyed by `address_key` (L9): an IPv6 client usually controls a whole /64,
so each of its 2^64 addresses must not get its own budget.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.errors import RateLimitedError, ServiceUnavailableError
from app.core.logging import get_logger

logger = get_logger(__name__)

PREFIX = "rl:"


@dataclass(frozen=True)
class Limit:
    name: str
    max_hits: int
    window_s: int
    fail_closed: bool = False


def address_key(address: str) -> str:
    """The rate-limit subject for a client address: IPv4 as is, IPv6 as its /64 network (an
    IPv4-mapped IPv6 address as the IPv4 address). Anything unparsable is kept as given."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.IPv6Network(f"{ip}/64", strict=False))
    return str(ip)


def network_key(address: str) -> str | None:
    """A coarser subject for IPv6 clients: their /48 (security L-c: a /48 holds 65,536 /64s).
    None for IPv4 and anything unparsable, which `address_key` already covers."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is None:
        return str(ipaddress.IPv6Network(f"{ip}/48", strict=False))
    return None


async def undo(redis: Redis, limit: Limit, subject: str) -> None:
    """Take back one counted request (a login that succeeded is not a failure: L-b counts each
    attempt atomically before the password check and takes successes back)."""
    try:
        await redis.decr(f"{PREFIX}{limit.name}:{subject}")
    except (RedisError, OSError) as exc:
        logger.warning("rate_limit_unavailable", limit=limit.name, error=type(exc).__name__)


async def remember(redis: Redis, name: str, subject: str, ttl_s: int) -> None:
    """Mark a subject as known (a pair that logged in successfully, L-a)."""
    try:
        await redis.set(f"{PREFIX}{name}:{subject}", "1", ex=ttl_s)
    except (RedisError, OSError) as exc:
        logger.warning("rate_limit_unavailable", limit=name, error=type(exc).__name__)


async def known(redis: Redis, name: str, subject: str) -> bool:
    """Whether `remember` marked this subject; False if Redis cannot say."""
    try:
        return bool(await redis.exists(f"{PREFIX}{name}:{subject}"))
    except (RedisError, OSError):
        return False


def _unavailable(limit: Limit, exc: Exception) -> None:
    logger.warning("rate_limit_unavailable", limit=limit.name, error=type(exc).__name__)
    if limit.fail_closed:
        raise ServiceUnavailableError(
            "this action is briefly unavailable; try again in a minute",
            details={"limit": limit.name},
        ) from exc


def _refuse(limit: Limit, ttl: int) -> None:
    retry = ttl if ttl > 0 else limit.window_s
    raise RateLimitedError(
        f"too many requests ({limit.name}): at most {limit.max_hits} per "
        f"{limit.window_s} s. Try again in {retry} s.",
        retry_after_s=retry,
        details={"limit": limit.name, "max": limit.max_hits, "window_s": limit.window_s},
    )


async def check(redis: Redis, limit: Limit, subject: str) -> None:
    """Raise if `subject` has already used up `limit`, without counting this request. Used with
    `hit` after the fact, for limits that count failures only (L9: failed logins per account)."""
    if limit.max_hits <= 0:
        return
    key = f"{PREFIX}{limit.name}:{subject}"
    try:
        async with redis.pipeline(transaction=False) as pipe:
            pipe.get(key)
            pipe.ttl(key)
            count, ttl = await pipe.execute()
    except (RedisError, OSError) as exc:
        _unavailable(limit, exc)
        return
    if count is not None and int(count) >= limit.max_hits:
        _refuse(limit, int(ttl))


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
        _unavailable(limit, exc)
        return
    if int(count) > limit.max_hits:
        _refuse(limit, int(ttl))
