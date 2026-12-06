"""Register, log in, log out, and read the current user."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from fastapi import APIRouter, Request, Response, status

from app.api.deps import (
    SESSION_COOKIE,
    AppSettings,
    CsrfProtectedUser,
    CurrentUser,
    DbSession,
    client_address,
    client_key,
    rate_limit,
)
from app.auth import service
from app.auth.service import NewSession, Principal
from app.contracts.auth import (
    AuthProviders,
    AuthState,
    LoginRequest,
    RegisterRequest,
    UserOut,
)
from app.core import ratelimit
from app.core.config import Settings

router = APIRouter(prefix="/auth", tags=["auth"])


def _auth_state(principal: Principal) -> AuthState:
    return AuthState(
        user=UserOut(id=principal.user_id, email=principal.email, role=principal.role),
        csrf_token=principal.csrf_token,
        method="google" if principal.method == "google" else "password",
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


# A pair (account, address) that logged in is remembered this long (security L-a).
KNOWN_PAIR_TTL_S: Final = 30 * 24 * 3600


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
        subject=client_key(request),
        fail_closed=True,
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
    # Security L9 and its audit (L-a, L-b, L-c). Per address (spraying many accounts), per IPv6
    # /48 (one network, many /64s) and per address and account (guessing one password): every
    # attempt counts. Per account from all addresses (a distributed guess): attempts are counted
    # atomically before the password check and taken back on success, so only failures remain
    # and concurrent guesses cannot pass the cap. A pair (account, address) that has logged in
    # before skips that per-account cap, so strangers elsewhere cannot lock its owner out. All
    # of these fail closed: a Redis outage must not open unlimited guessing.
    raw_address = client_address(request)
    address = ratelimit.address_key(raw_address)
    email = body.email.strip().lower()
    pair = f"{email}|{address}"
    subjects = [("login_addr", address, settings.rate_login_per_15min)]
    network = ratelimit.network_key(raw_address)
    if network is not None:
        subjects.append(("login_net", network, settings.rate_login_per_15min * 10))
    subjects.append(("login_pair", pair, settings.rate_login_per_15min))
    for name, subject, max_hits in subjects:
        await rate_limit(
            request,
            name=name,
            max_hits=max_hits,
            window_s=900,
            subject=subject,
            fail_closed=True,
        )
    active = settings.rate_limits_active
    redis = request.app.state.redis
    failures = ratelimit.Limit(
        name="login_email_failures",
        max_hits=settings.rate_login_failures_per_email_15min,
        window_s=900,
        fail_closed=True,
    )
    gated = active and not await ratelimit.known(redis, "login_known", pair)
    if gated:
        await ratelimit.hit(redis, failures, email)
    created = await service.login(
        session,
        email=body.email,
        password=body.password,
        session_ttl=timedelta(hours=settings.session_ttl_hours),
    )
    if active:
        if gated:
            await ratelimit.undo(redis, failures, email)
        await ratelimit.remember(redis, "login_known", pair, KNOWN_PAIR_TTL_S)
    _set_cookie(response, created, settings)
    return _auth_state(created.principal)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(principal: CsrfProtectedUser, session: DbSession, response: Response) -> None:
    await service.logout(session, principal)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/providers", response_model=AuthProviders)
async def providers(settings: AppSettings) -> AuthProviders:
    """Which sign-in buttons to show (ADR 0017): Google only when it is configured."""
    return AuthProviders(google=settings.google_enabled)


@router.get("/me", response_model=AuthState)
async def me(principal: CurrentUser) -> AuthState:
    return _auth_state(principal)
