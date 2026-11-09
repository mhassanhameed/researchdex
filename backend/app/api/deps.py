"""Shared route dependencies: who is calling, and did their browser mean to."""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service
from app.auth.service import Principal
from app.core.config import Settings
from app.core.errors import AuthenticationError, CsrfError
from app.db.session import get_session

SESSION_COOKIE: Final = "rdx_session"
CSRF_HEADER: Final = "x-csrf-token"

DbSession = Annotated[AsyncSession, Depends(get_session)]


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


AppSettings = Annotated[Settings, Depends(get_app_settings)]


async def get_principal(request: Request, session: DbSession) -> Principal:
    token = request.cookies.get(SESSION_COOKIE)
    principal = await service.resolve_session(session, token) if token else None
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
