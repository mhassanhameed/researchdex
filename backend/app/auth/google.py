"""'Continue with Google': server-side OpenID Connect, Authorization Code flow with PKCE (ADR 0017).

No token ever reaches the browser. The flow's secrets (state, nonce, PKCE verifier) live in Redis
for ten minutes, single use, bound to a random cookie scoped to the Google auth path. The ID token
is verified here: signature against the provider's JWKS (cached, refreshed once on an unknown key
id, so rotation works), issuer, audience, expiry and issue time with a small leeway, nonce, and a
verified email. Accounts are matched by the provider's subject, never by email alone; an email
match only links a verified Google address to the account that already owns it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal
from urllib.parse import urlencode

import httpx
import jwt
from redis.asyncio import Redis
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import NewSession, _audit, _open_session
from app.core.errors import AppError
from app.core.logging import get_logger
from app.db.models import Invite, User, UserIdentity, UserSession

logger = get_logger(__name__)

GOOGLE_AUTHORIZE: Final = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN: Final = "https://oauth2.googleapis.com/token"  # noqa: S105 - an endpoint URL
GOOGLE_JWKS: Final = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS: Final = frozenset({"https://accounts.google.com", "accounts.google.com"})
FLOW_TTL_S: Final = 600
LEEWAY_S: Final = 60
JWKS_TTL_S: Final = 3600
FLOW_COOKIE: Final = "rdx_oidc"
FLOW_COOKIE_PATH: Final = "/api/auth/google"

Mode = Literal["login", "register"]

# Every refusal has a reason code; the login page turns it into a plain sentence.
Reason = Literal[
    "state",  # missing, expired, replayed or mismatched state / flow cookie
    "denied",  # the person cancelled at Google, or Google returned an error
    "exchange",  # the code exchange failed
    "token",  # the ID token failed verification (signature, iss, aud, exp, nonce)
    "unverified",  # Google says the email is not verified
    "no_account",  # a new person on the login page
    "invite",  # a new person with no usable invite
    "unavailable",  # Google sign-in is not configured
    "link_admin",  # an admin account is never linked automatically
    "link_conflict",  # the account already has another Google identity
]


class OidcRefusedError(AppError):
    code = "oidc_refused"

    def __init__(self, reason: Reason, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason: Reason = reason


@dataclass(frozen=True)
class Provider:
    authorize_url: str
    token_url: str
    jwks_url: str
    issuers: frozenset[str]
    client_id: str
    client_secret: str
    redirect_uri: str


@dataclass(frozen=True)
class Flow:
    state: str
    nonce: str
    verifier: str
    mode: Mode
    invite: str | None
    next_path: str


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def pkce_challenge(verifier: str) -> str:
    return _b64url(hashlib.sha256(verifier.encode()).digest())


def safe_next(value: str | None) -> str:
    """Only a same-origin relative path: never an absolute URL, //host or a backslash trick."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    if "\\" in value or any(ord(c) < 32 for c in value) or "://" in value:
        return "/"
    return value[:300]


async def start(
    redis: Redis,
    provider: Provider,
    *,
    mode: Mode,
    invite: str | None,
    next_path: str | None,
    login_hint: str | None = None,
) -> tuple[str, str]:
    """(flow cookie value, the provider URL to redirect to)."""
    flow = Flow(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        verifier=secrets.token_urlsafe(48),
        mode=mode,
        invite=invite,
        next_path=safe_next(next_path),
    )
    binding = secrets.token_urlsafe(32)
    await redis.set(f"oidc:{binding}", json.dumps(flow.__dict__), ex=FLOW_TTL_S)
    params = {
        "client_id": provider.client_id,
        "redirect_uri": provider.redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": flow.state,
        "nonce": flow.nonce,
        "code_challenge": pkce_challenge(flow.verifier),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    if login_hint:
        params["login_hint"] = login_hint[:200]
    return binding, f"{provider.authorize_url}?{urlencode(params)}"


async def take_flow(redis: Redis, binding: str | None, state: str | None) -> Flow:
    """The stored flow, deleted on first read (single use); the state compared in constant time."""
    if not binding or not state:
        raise OidcRefusedError("state", "missing flow cookie or state")
    raw = await redis.getdel(f"oidc:{binding}")
    if raw is None:
        raise OidcRefusedError("state", "no flow for this cookie (expired or already used)")
    data = json.loads(raw)
    if not hmac.compare_digest(str(data["state"]).encode(), state.encode()):
        raise OidcRefusedError("state", "state mismatch")
    return Flow(**data)


class JwksCache:
    """The provider's signing keys, cached; an unknown key id triggers one refresh (rotation)."""

    def __init__(self) -> None:
        self._keys: dict[str, dict[str, Any]] = {}
        self._fetched = 0.0
        self._url = ""

    async def key(self, http: httpx.AsyncClient, url: str, kid: str) -> jwt.PyJWK:
        stale = url != self._url or time.monotonic() - self._fetched > JWKS_TTL_S
        if stale or kid not in self._keys:
            response = await http.get(url, timeout=10)
            response.raise_for_status()
            self._keys = {k["kid"]: k for k in response.json().get("keys", []) if "kid" in k}
            self._fetched, self._url = time.monotonic(), url
        if kid not in self._keys:
            raise OidcRefusedError("token", "unknown signing key")
        return jwt.PyJWK(self._keys[kid])


JWKS: Final = JwksCache()


async def exchange_and_verify(
    http: httpx.AsyncClient,
    provider: Provider,
    flow: Flow,
    code: str,
    *,
    jwks: JwksCache | None = None,
) -> GoogleIdentity:
    jwks = jwks or JWKS
    try:
        response = await http.post(
            provider.token_url,
            data={
                "code": code,
                "client_id": provider.client_id,
                "client_secret": provider.client_secret,
                "redirect_uri": provider.redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": flow.verifier,
            },
            timeout=15,
        )
    except httpx.HTTPError as error:
        raise OidcRefusedError(
            "exchange", f"token endpoint unreachable: {type(error).__name__}"
        ) from error
    if response.status_code != 200:
        raise OidcRefusedError("exchange", f"token endpoint answered {response.status_code}")
    try:
        id_token = response.json().get("id_token")
    except ValueError as error:
        raise OidcRefusedError("exchange", "token response is not JSON") from error
    if not isinstance(id_token, str):
        raise OidcRefusedError("exchange", "no id_token in the token response")
    try:
        header = jwt.get_unverified_header(id_token)
        if header.get("alg") != "RS256":
            raise OidcRefusedError("token", "unexpected signing algorithm")
        key = await jwks.key(http, provider.jwks_url, str(header.get("kid", "")))
        claims = jwt.decode(
            id_token,
            key=key,
            algorithms=["RS256"],
            audience=provider.client_id,
            leeway=LEEWAY_S,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except OidcRefusedError:
        raise
    except (jwt.PyJWTError, httpx.HTTPError, ValueError) as error:
        raise OidcRefusedError("token", f"id token rejected: {type(error).__name__}") from error
    if claims.get("iss") not in provider.issuers:
        raise OidcRefusedError("token", "wrong issuer")
    if not hmac.compare_digest(str(claims.get("nonce", "")).encode(), flow.nonce.encode()):
        raise OidcRefusedError("token", "nonce mismatch")
    if claims.get("email_verified") is not True or not claims.get("email"):
        raise OidcRefusedError("unverified", "email not verified by the provider")
    return GoogleIdentity(subject=str(claims["sub"]), email=str(claims["email"]).strip().lower())


async def sign_in(
    session: AsyncSession, identity: GoogleIdentity, flow: Flow, *, ttl: timedelta
) -> NewSession:
    """Known subject → sign in; verified email of an existing account → link; a new person →
    only with a usable invite (consumed here, atomically). Never grants the admin role."""
    linked = await session.scalar(
        select(User)
        .join(UserIdentity, UserIdentity.user_id == User.id)
        .where(UserIdentity.provider == "google", UserIdentity.subject == identity.subject)
    )
    if linked is not None:
        created = await _open_session(session, linked, ttl, method="google")
        _audit(session, "auth.login", user_id=linked.id, target="google")
        await session.commit()
        return created

    existing = await session.scalar(select(User).where(User.email == identity.email))
    if existing is not None:
        # Security audit M1 (6 Dec 2026): password registration never proved who owns the
        # address, so a verified Google sign-in takes the account over cleanly: the password
        # set by whoever registered stops working and every open session ends. Admin accounts
        # are never linked automatically, and an account keeps at most one Google identity.
        if existing.role == "admin":
            raise OidcRefusedError("link_admin", "automatic linking refused for an admin account")
        other = await session.scalar(
            select(UserIdentity.id).where(
                UserIdentity.user_id == existing.id, UserIdentity.provider == "google"
            )
        )
        if other is not None:
            raise OidcRefusedError("link_conflict", "account already linked to another Google id")
        session.add(
            UserIdentity(
                provider="google",
                subject=identity.subject,
                user_id=existing.id,
                email=identity.email,
            )
        )
        had_password = existing.password_hash is not None
        existing.password_hash = None
        await session.execute(delete(UserSession).where(UserSession.user_id == existing.id))
        _audit(session, "auth.identity_linked", user_id=existing.id, target="google")
        created = await _open_session(session, existing, ttl, method="google")
        try:
            await session.commit()
        except IntegrityError as error:  # two callbacks for the same new subject at once
            await session.rollback()
            raise OidcRefusedError("state", "identity linked concurrently") from error
        logger.info(
            "google_identity_linked", user_id=str(existing.id), password_removed=had_password
        )
        return created

    if flow.mode != "register":
        raise OidcRefusedError("no_account")
    if not flow.invite:
        raise OidcRefusedError("invite", "no invite code")
    now = datetime.now(UTC)
    user = User(email=identity.email, password_hash=None, role="user")
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:  # raced with another registration of the same address
        await session.rollback()
        raise OidcRefusedError("state", "account created concurrently") from error
    consumed = await session.scalar(
        update(Invite)
        .where(Invite.code == flow.invite, Invite.used_at.is_(None), Invite.expires_at > now)
        .values(used_by=user.id, used_at=now)
        .returning(Invite.code)
    )
    if consumed is None:
        await session.rollback()
        raise OidcRefusedError("invite", "invite not usable")
    session.add(
        UserIdentity(
            provider="google", subject=identity.subject, user_id=user.id, email=identity.email
        )
    )
    created = await _open_session(session, user, ttl, method="google")
    _audit(session, "auth.registered", user_id=user.id, target="google")
    await session.commit()
    logger.info("user_registered", user_id=str(user.id), method="google")
    return created


async def invite_usable(session: AsyncSession, code: str) -> bool:
    found = await session.scalar(
        select(Invite.code).where(
            Invite.code == code, Invite.used_at.is_(None), Invite.expires_at > datetime.now(UTC)
        )
    )
    return found is not None
