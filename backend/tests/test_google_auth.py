"""'Continue with Google' (ADR 0017) against mocked Google endpoints. No real Google call.

The token endpoint and JWKS are served by an httpx MockTransport with a test RSA key; the browser's
trip to Google is replaced by reading `state` and `nonce` from the redirect URL.
"""

from __future__ import annotations

import base64
import hashlib
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.auth import google
from app.auth import service as auth_service
from app.core.config import Environment, LogFormat, Settings
from app.db.models import AuditLog, Invite, User, UserIdentity
from tests.test_studies import PASSWORD, _sign_up

pytestmark = pytest.mark.integration

CLIENT_ID = "client-123.apps.googleusercontent.com"
SECRET = "very-secret-value-never-logged"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

type Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def integration_settings(clean_database: str, clean_redis: str) -> Settings:
    return Settings(
        app_env=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        log_level="INFO",
        database_url=clean_database,  # type: ignore[arg-type]
        redis_url=clean_redis,  # type: ignore[arg-type]
        google_oauth_client_id=CLIENT_ID,
        google_oauth_client_secret=SECRET,  # type: ignore[arg-type]
        _env_file=None,
    )


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture(autouse=True)
def fresh_jwks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(google, "JWKS", google.JwksCache())


class FakeGoogle:
    """Mocked token + JWKS endpoints. `claims` edits what the next ID token says."""

    def __init__(self) -> None:
        self.claims: dict[str, Any] = {}
        self.key = KEY
        self.token_status = 200
        self.challenge = ""
        self.nonce = ""
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url == httpx.URL(google.GOOGLE_JWKS):
            public = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
            return httpx.Response(200, json={"keys": [{**public, "kid": "k1", "alg": "RS256"}]})
        if request.url == httpx.URL(google.GOOGLE_TOKEN):
            form = parse_qs(request.content.decode())
            verifier = form["code_verifier"][0]
            digest = hashlib.sha256(verifier.encode()).digest()
            assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.challenge
            assert form["client_secret"] == [SECRET]
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            now = int(time.time())
            claims = {
                "iss": "https://accounts.google.com",
                "aud": CLIENT_ID,
                "sub": "google-sub-1",
                "email": "ada@example.org",
                "email_verified": True,
                "nonce": self.nonce,
                "iat": now,
                "exp": now + 600,
            } | self.claims
            claims = {k: v for k, v in claims.items() if v is not None}
            token = jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": "k1"})
            return httpx.Response(200, json={"id_token": token})
        return httpx.Response(404)


@pytest.fixture
def fake_google(integration_app: FastAPI, integration_client: httpx.AsyncClient) -> FakeGoogle:
    fake = FakeGoogle()
    integration_app.state.oidc_http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    return fake


async def _start(
    client: httpx.AsyncClient, fake: FakeGoogle, **params: str
) -> httpx.Response | dict[str, str]:
    response = await client.get("/api/auth/google/start", params=params)
    assert response.status_code == 302
    location = response.headers["location"]
    if not location.startswith("https://accounts.google.com/"):
        return response
    query = {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}
    assert query["code_challenge_method"] == "S256"
    assert query["scope"] == "openid email profile"
    assert query["prompt"] == "select_account"
    assert query["client_id"] == CLIENT_ID
    fake.challenge, fake.nonce = query["code_challenge"], query["nonce"]
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/api/auth/google" in cookie
    return query


async def _callback(client: httpx.AsyncClient, **params: str) -> httpx.Response:
    return await client.get("/api/auth/google/callback", params=params)


def _refused(response: httpx.Response) -> str:
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith(("/login?", "/register?"))
    return parse_qs(urlparse(location).query)["google_error"][0]


async def _new_invite(sessions: Sessions) -> str:
    async with sessions() as session:
        return await auth_service.create_invite(session, valid_for=timedelta(days=1))


async def _signed_in_as(client: httpx.AsyncClient) -> dict[str, Any]:
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    body: dict[str, Any] = me.json()
    return body


async def test_a_new_person_with_an_invite_registers_and_consumes_it(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions
) -> None:
    code = await _new_invite(sessions)
    query = await _start(
        integration_client, fake_google, mode="register", invite=code, next="/studies/new"
    )
    assert isinstance(query, dict)
    response = await _callback(integration_client, state=query["state"], code="auth-code")
    assert response.status_code == 302 and response.headers["location"] == "/studies/new"
    me = await _signed_in_as(integration_client)
    assert me["user"]["email"] == "ada@example.org"
    assert me["user"]["role"] == "user"  # never admin automatically
    assert me["method"] == "google"
    async with sessions() as session:
        invite = await session.get(Invite, code)
        user = await session.scalar(select(User).where(User.email == "ada@example.org"))
        assert invite is not None and user is not None and invite.used_by == user.id
        assert user.password_hash is None
    # password login fails for a Google-only account
    login = await integration_client.post(
        "/api/v1/auth/login", json={"email": "ada@example.org", "password": PASSWORD}
    )
    assert login.status_code == 401


async def test_a_new_person_without_an_invite_is_refused(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions
) -> None:
    # On the login page: a clear "no account" refusal, nothing created.
    query = await _start(integration_client, fake_google, mode="login")
    assert isinstance(query, dict)
    assert (
        _refused(await _callback(integration_client, state=query["state"], code="c"))
        == "no_account"
    )
    # On the register page with a bad code: refused before leaving for Google.
    response = await _start(integration_client, fake_google, mode="register", invite="not-a-code")
    assert isinstance(response, httpx.Response) and _refused(response) == "invite"
    async with sessions() as session:
        assert (await session.scalar(select(User).where(User.email == "ada@example.org"))) is None


async def test_a_known_subject_signs_in_and_an_email_match_links(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions
) -> None:
    await _sign_up(integration_client, sessions, "ada@example.org")  # a password account
    integration_client.cookies.clear()
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert (await _callback(integration_client, state=query["state"], code="c")).status_code == 302
    async with sessions() as session:
        identity = await session.scalar(select(UserIdentity))
        assert identity is not None and identity.subject == "google-sub-1"
        audit = await session.scalar(
            select(AuditLog).where(AuditLog.action == "auth.identity_linked")
        )
        assert audit is not None
    # Audit M1: the link takes the account over; the password set at registration stops working.
    integration_client.cookies.clear()
    login = await integration_client.post(
        "/api/v1/auth/login", json={"email": "ada@example.org", "password": PASSWORD}
    )
    assert login.status_code == 401
    # The second time, the subject is known (even if Google now reports another address).
    integration_client.cookies.clear()
    fake_google.claims = {"email": "ada.renamed@example.org"}
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert (await _callback(integration_client, state=query["state"], code="c")).status_code == 302
    assert (await _signed_in_as(integration_client))["user"]["email"] == "ada@example.org"


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        ({"email_verified": False}, "unverified"),
        ({"aud": "someone-else"}, "token"),
        ({"iss": "https://evil.example"}, "token"),
        ({"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200}, "token"),
        ({"nonce": "not-the-nonce"}, "token"),
        ({"sub": None}, "token"),
    ],
)
async def test_a_bad_id_token_is_refused(
    integration_client: httpx.AsyncClient,
    fake_google: FakeGoogle,
    sessions: Sessions,
    claims: dict[str, Any],
    reason: str,
) -> None:
    await _sign_up(integration_client, sessions, "ada@example.org")
    integration_client.cookies.clear()
    fake_google.claims = claims
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert _refused(await _callback(integration_client, state=query["state"], code="c")) == reason
    assert (await integration_client.get("/api/v1/auth/me")).status_code == 401


async def test_a_token_signed_by_another_key_is_refused(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions
) -> None:
    await _sign_up(integration_client, sessions, "ada@example.org")
    integration_client.cookies.clear()
    fake_google.key = OTHER_KEY
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert _refused(await _callback(integration_client, state=query["state"], code="c")) == "token"


async def test_state_is_single_use_bound_and_required(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions
) -> None:
    await _sign_up(integration_client, sessions, "ada@example.org")
    integration_client.cookies.clear()
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert _refused(await _callback(integration_client, state="forged", code="c")) == "state"
    # the forged attempt used up the flow: the real state no longer works either
    assert _refused(await _callback(integration_client, state=query["state"], code="c")) == "state"
    assert _refused(await _callback(integration_client, code="c")) == "state"
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert (await _callback(integration_client, state=query["state"], code="c")).status_code == 302
    replay = await _callback(integration_client, state=query["state"], code="c")
    assert _refused(replay) == "state"


async def test_denied_consent_and_a_failed_exchange_land_on_the_login_page(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    denied = await _callback(integration_client, state=query["state"], error="access_denied")
    assert _refused(denied) == "denied"
    fake_google.token_status = 400
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert (
        _refused(await _callback(integration_client, state=query["state"], code="c")) == "exchange"
    )


@pytest.mark.parametrize(
    "target",
    ["https://evil.example/x", "//evil.example/x", "/\\evil.example", "javascript:alert(1)"],
)
async def test_next_is_only_a_same_origin_path(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions, target: str
) -> None:
    await _sign_up(integration_client, sessions, "ada@example.org")
    integration_client.cookies.clear()
    query = await _start(integration_client, fake_google, next=target)
    assert isinstance(query, dict)
    response = await _callback(integration_client, state=query["state"], code="c")
    assert response.status_code == 302 and response.headers["location"] == "/"


async def test_the_secret_never_leaves_the_server(
    integration_client: httpx.AsyncClient,
    fake_google: FakeGoogle,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    providers = await integration_client.get("/api/v1/auth/providers")
    assert providers.json() == {"google": True}
    query = await _start(integration_client, fake_google, mode="login")
    assert isinstance(query, dict)
    fake_google.claims = {"nonce": "x"}
    refused = await _callback(integration_client, state=query["state"], code="secret-code-777")
    capsys.readouterr()  # the test's own console output; the server's records are in caplog
    # Server output only: drop the lines the TEST's HTTP client writes about its own requests
    # to http://testserver (they show the URL the test sent, not anything the server logged).
    server_log = "\n".join(
        record.getMessage()
        for record in caplog.records
        if not (record.name == "httpx" and "http://testserver" in record.getMessage())
    )
    everything = server_log + refused.text + str(refused.headers)
    assert SECRET not in everything
    assert "secret-code-777" not in everything
    assert any(
        r.name == "httpx" and "oauth2.googleapis.com" in r.getMessage() for r in caplog.records
    )
    assert "id_token" not in server_log


def test_safe_next() -> None:
    check: Callable[[str | None], str] = google.safe_next
    assert check("/studies/1?tab=code") == "/studies/1?tab=code"
    for bad in (None, "", "studies", "//x", "/\\x", "https://x", "/a\x00b"):
        assert check(bad) == "/"


def test_google_is_off_without_both_settings() -> None:
    assert not Settings(app_env=Environment.TEST, _env_file=None).google_enabled
    assert not Settings(
        app_env=Environment.TEST, google_oauth_client_id="x", _env_file=None
    ).google_enabled


def test_production_refuses_the_fake_provider() -> None:
    with pytest.raises(ValueError, match="OIDC_FAKE_ENABLED"):
        Settings(
            app_env=Environment.PRODUCTION,
            compute_backend="modal",  # type: ignore[arg-type]
            oidc_fake_enabled=True,
            _env_file=None,
        )


def test_the_default_redirect_uri() -> None:
    dev = Settings(app_env=Environment.TEST, _env_file=None)
    assert dev.google_redirect_uri == "http://localhost:5173/api/auth/google/callback"
    prod = Settings(
        app_env=Environment.PRODUCTION,
        compute_backend="modal",  # type: ignore[arg-type]
        rdx_host="researchdex.austriaeast.cloudapp.azure.com",
        _env_file=None,
    )
    assert prod.google_redirect_uri == (
        "https://researchdex.austriaeast.cloudapp.azure.com/api/auth/google/callback"
    )


async def test_an_admin_account_is_never_linked_automatically(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions
) -> None:
    await _sign_up(integration_client, sessions, "ada@example.org")
    async with sessions() as session:
        await auth_service.set_role(session, email="ada@example.org", role="admin")
    integration_client.cookies.clear()
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert (
        _refused(await _callback(integration_client, state=query["state"], code="c"))
        == "link_admin"
    )
    async with sessions() as session:
        assert (await session.scalar(select(UserIdentity))) is None


async def test_an_account_keeps_at_most_one_google_identity(
    integration_client: httpx.AsyncClient, fake_google: FakeGoogle, sessions: Sessions
) -> None:
    await _sign_up(integration_client, sessions, "ada@example.org")
    integration_client.cookies.clear()
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    assert (await _callback(integration_client, state=query["state"], code="c")).status_code == 302
    integration_client.cookies.clear()
    fake_google.claims = {"sub": "google-sub-OTHER"}
    query = await _start(integration_client, fake_google)
    assert isinstance(query, dict)
    refused = await _callback(integration_client, state=query["state"], code="c")
    assert _refused(refused) == "link_conflict"
