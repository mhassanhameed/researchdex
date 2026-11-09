"""Register, log in, log out, and read the current user."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Response, status

from app.api.deps import SESSION_COOKIE, AppSettings, CsrfProtectedUser, CurrentUser, DbSession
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
    body: RegisterRequest, response: Response, session: DbSession, settings: AppSettings
) -> AuthState:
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
    body: LoginRequest, response: Response, session: DbSession, settings: AppSettings
) -> AuthState:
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
