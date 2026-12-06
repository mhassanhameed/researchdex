"""'Continue with Google' (ADR 0017): routes only; the flow is in app/auth/google.py.

Mounted at exactly /api/auth/google/... (outside /api/v1) because that callback path is the one
registered with Google. Every refusal lands on the login (or register) page with a reason code
the page turns into a plain sentence; the reason is logged without any token or code.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.auth import _set_cookie
from app.api.deps import AppSettings, DbSession, client_key, rate_limit
from app.auth import google
from app.auth.fake_oidc import FAKE_CLIENT_ID, FAKE_CLIENT_SECRET, FAKE_ISSUER, FakeOidc
from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"], include_in_schema=False)


def _provider(request: Request, settings: Settings) -> google.Provider:
    if settings.oidc_fake_enabled:
        # The browser reaches the fake provider through the public base URL (a dev proxy); the
        # API's own token and key calls go straight to the socket this request arrived on, which
        # also works inside a container where the public host is not reachable.
        base = str(request.base_url).rstrip("/")
        server = request.scope.get("server") or ("127.0.0.1", 8000)
        internal = f"http://127.0.0.1:{server[1]}"
        return google.Provider(
            authorize_url=f"{base}/api/auth/fake-oidc/authorize",
            token_url=f"{internal}/api/auth/fake-oidc/token",
            jwks_url=f"{internal}/api/auth/fake-oidc/jwks",
            issuers=frozenset({FAKE_ISSUER}),
            client_id=FAKE_CLIENT_ID,
            client_secret=FAKE_CLIENT_SECRET,
            redirect_uri=f"{base}/api/auth/google/callback",
        )
    if not settings.google_oauth_client_id or settings.google_oauth_client_secret is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return google.Provider(
        authorize_url=google.GOOGLE_AUTHORIZE,
        token_url=google.GOOGLE_TOKEN,
        jwks_url=google.GOOGLE_JWKS,
        issuers=google.GOOGLE_ISSUERS,
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret.get_secret_value(),
        redirect_uri=settings.google_redirect_uri,
    )


def _refuse(mode: str, reason: str) -> RedirectResponse:
    page = "/register" if mode == "register" else "/login"
    response = RedirectResponse(f"{page}?{urlencode({'google_error': reason})}", status_code=302)
    response.delete_cookie(google.FLOW_COOKIE, path=google.FLOW_COOKIE_PATH)
    return response


async def _limit(request: Request, settings: Settings, name: str) -> None:
    await rate_limit(
        request,
        name=name,
        max_hits=settings.rate_oidc_per_15min,
        window_s=900,
        subject=client_key(request),
        fail_closed=True,
    )


@router.get("/google/start")
async def google_start(
    request: Request,
    session: DbSession,
    settings: AppSettings,
    mode: Literal["login", "register"] = "login",
    invite: Annotated[str | None, Query(max_length=128)] = None,
    next: Annotated[str | None, Query(max_length=300)] = None,
    login_hint: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    provider = _provider(request, settings)
    await _limit(request, settings, "oidc_start")
    invite = (invite or "").strip() or None
    # A register flow's invite is checked BEFORE leaving for Google; consumed only on success.
    if mode == "register" and (invite is None or not await google.invite_usable(session, invite)):
        logger.info("oidc_refused", reason="invite", stage="start")
        return _refuse(mode, "invite")
    binding, url = await google.start(
        request.app.state.redis,
        provider,
        mode=mode,
        invite=invite if mode == "register" else None,
        next_path=next,
        login_hint=login_hint,
    )
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        google.FLOW_COOKIE,
        binding,
        max_age=google.FLOW_TTL_S,
        path=google.FLOW_COOKIE_PATH,
        httponly=True,
        # Lax, not Strict: the callback is a cross-site top-level redirect from Google.
        samesite="lax",
        secure=settings.session_cookie_secure,
    )
    return response


@router.get("/google/callback")
async def google_callback(
    request: Request,
    session: DbSession,
    settings: AppSettings,
    state: Annotated[str | None, Query(max_length=200)] = None,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    provider = _provider(request, settings)
    await _limit(request, settings, "oidc_callback")
    binding = request.cookies.get(google.FLOW_COOKIE)
    mode = "login"
    try:
        flow = await google.take_flow(request.app.state.redis, binding, state)
        mode = flow.mode
        if error or not code:
            raise google.OidcRefusedError("denied", f"provider error: {(error or 'no code')[:40]}")
        http = request.app.state.oidc_http
        identity = await google.exchange_and_verify(http, provider, flow, code)
        created = await google.sign_in(
            session, identity, flow, ttl=timedelta(hours=settings.session_ttl_hours)
        )
    except google.OidcRefusedError as refused:
        logger.info("oidc_refused", reason=refused.reason, detail=refused.message[:120])
        return _refuse(mode, refused.reason)
    response = RedirectResponse(flow.next_path, status_code=302)
    response.delete_cookie(google.FLOW_COOKIE, path=google.FLOW_COOKIE_PATH)
    _set_cookie(response, created, settings)
    return response


# ---------------------------------------------------------------- fake provider (developers)


def _fake(request: Request) -> FakeOidc:
    fake: FakeOidc | None = getattr(request.app.state, "fake_oidc", None)
    if fake is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return fake


@router.get("/fake-oidc/authorize")
async def fake_authorize(request: Request) -> Response:
    target = _fake(request).authorize(dict(request.query_params))
    return RedirectResponse(target, status_code=302)


@router.post("/fake-oidc/token")
async def fake_token(request: Request) -> Response:
    form = {k: str(v) for k, v in (await request.form()).items()}
    issued = _fake(request).token(form)
    if issued is None:
        return JSONResponse({"error": "invalid_grant"}, status_code=400)
    return JSONResponse(issued)


@router.get("/fake-oidc/jwks")
async def fake_jwks(request: Request) -> Response:
    return JSONResponse(_fake(request).jwks())
