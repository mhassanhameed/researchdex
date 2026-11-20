"""Shared route dependencies: who is calling, and did their browser mean to."""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service
from app.auth.service import Principal
from app.core import ratelimit
from app.core.artifacts import ArtifactStore
from app.core.config import Settings
from app.core.errors import AuthenticationError, CsrfError
from app.db.session import get_session
from app.ingest.arxiv import ArxivFetcher

SESSION_COOKIE: Final = "rdx_session"
CSRF_HEADER: Final = "x-csrf-token"

DbSession = Annotated[AsyncSession, Depends(get_session)]


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


AppSettings = Annotated[Settings, Depends(get_app_settings)]


def get_artifact_store(request: Request) -> ArtifactStore:
    store: ArtifactStore = request.app.state.artifact_store
    return store


Store = Annotated[ArtifactStore, Depends(get_artifact_store)]


def get_arxiv_fetcher(request: Request) -> ArxivFetcher:
    fetcher: ArxivFetcher = request.app.state.arxiv_fetcher
    return fetcher


Arxiv = Annotated[ArxivFetcher, Depends(get_arxiv_fetcher)]


async def get_principal(request: Request, session: DbSession) -> Principal:
    token = request.cookies.get(SESSION_COOKIE)
    principal = await service.resolve_session(session, token) if token else None
    # Return the connection to the pool: the route may now spend a long time on slow I/O.
    await session.rollback()
    if principal is None:
        raise AuthenticationError("not logged in")
    return principal


CurrentUser = Annotated[Principal, Depends(get_principal)]


async def require_csrf(request: Request, principal: CurrentUser) -> Principal:
    """For every unsafe request made with a session cookie."""
    if not service.csrf_matches(principal, request.headers.get(CSRF_HEADER)):
        raise CsrfError("missing or invalid CSRF token")
    return principal


CsrfProtectedUser = Annotated[Principal, Depends(require_csrf)]


def client_address(request: Request) -> str:
    """The caller's address. Behind Caddy, uvicorn's proxy-header handling sets it from
    X-Forwarded-For, trusting only the proxy (`--forwarded-allow-ips`)."""
    return request.client.host if request.client else "unknown"


def client_key(request: Request) -> str:
    """The client address as a rate-limit subject: an IPv6 client counts as its /64 (L9)."""
    return ratelimit.address_key(client_address(request))


async def rate_limit(
    request: Request,
    *,
    name: str,
    max_hits: int,
    window_s: int,
    subject: str,
    fail_closed: bool = False,
    count: bool = True,
) -> None:
    """Count one request against a burst limit (Redis); raises 429 when it is used up.
    `count=False` only checks (for limits that count failures, recorded with `count=True` after
    the failure). `fail_closed` refuses (503) when Redis is down, for credential guards."""
    settings: Settings = request.app.state.settings
    if not settings.rate_limits_active:
        return
    limit = ratelimit.Limit(
        name=name, max_hits=max_hits, window_s=window_s, fail_closed=fail_closed
    )
    if count:
        await ratelimit.hit(request.app.state.redis, limit, subject)
    else:
        await ratelimit.check(request.app.state.redis, limit, subject)
