"""Register, log in, log out, and read the current user."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Request, Response, status

from app.api.deps import (
    SESSION_COOKIE,
    AppSettings,
    CsrfProtectedUser,
    CurrentUser,
    DbSession,
    client_address,
    rate_limit,
)
from app.auth import service
from app.auth.service import NewSession, Principal
from app.contracts.auth import AuthState, LoginRequest, RegisterRequest, UserOut
from app.core.config import Settings

router = APIRouter(prefix="/auth", tags=["auth"])


def _auth_state(principal: Principal) -> AuthState:
    return AuthState(
        user=UserOut(id=principal.user_id, email=principal.email, role=principal.role),
        csrf_token=principal.csrf_token,
    )


def _set_cookie(response: Response, created: NewSession, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        created.token,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )


@router.post("/register", response_model=AuthState, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> AuthState:
    await rate_limit(
        request,
        name="register",
        max_hits=settings.rate_register_per_hour,
        window_s=3600,
        subject=client_address(request),
    )
    created = await service.register(
        session,
        invite_code=body.invite_code,
        email=body.email,
        password=body.password,
        session_ttl=timedelta(hours=settings.session_ttl_hours),
    )
    _set_cookie(response, created, settings)
    return _auth_state(created.principal)


@router.post("/login", response_model=AuthState)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> AuthState:
    # Per address (spraying many accounts) and per account (guessing one password from many).
    for name, subject in (
        ("login_addr", client_address(request)),
        ("login_email", body.email.strip().lower()),
    ):
        await rate_limit(
            request,
            name=name,
            max_hits=settings.rate_login_per_15min,
            window_s=900,
            subject=subject,
        )
    created = await service.login(
        session,
        email=body.email,
        password=body.password,
        session_ttl=timedelta(hours=settings.session_ttl_hours),
    )
    _set_cookie(response, created, settings)
    return _auth_state(created.principal)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(principal: CsrfProtectedUser, session: DbSession, response: Response) -> None:
    await service.logout(session, principal)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=AuthState)
async def me(principal: CurrentUser) -> AuthState:
    return _auth_state(principal)
