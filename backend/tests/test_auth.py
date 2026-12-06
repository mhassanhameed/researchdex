"""Auth end to end against real Postgres: invites, sessions, cookies and CSRF."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Final

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER, SESSION_COOKIE
from app.auth import service
from app.db.models import AuditLog, Invite, User, UserSession

pytestmark = pytest.mark.integration

EMAIL: Final = "ada@example.org"
PASSWORD: Final = "correct horse battery"
REGISTER: Final = "/api/v1/auth/register"
LOGIN: Final = "/api/v1/auth/login"
LOGOUT: Final = "/api/v1/auth/logout"
ME: Final = "/api/v1/auth/me"


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db_engine, expire_on_commit=False)


async def _invite(sessions: async_sessionmaker[AsyncSession], *, days: int = 7) -> str:
    async with sessions() as session:
        return await service.create_invite(session, valid_for=timedelta(days=days))


async def _register(
    client: httpx.AsyncClient, code: str, email: str = EMAIL, password: str = PASSWORD
) -> httpx.Response:
    return await client.post(
        REGISTER, json={"invite_code": code, "email": email, "password": password}
    )


async def test_register_logs_in_and_me_returns_the_user(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    response = await _register(integration_client, await _invite(sessions))

    assert response.status_code == 201
    assert response.json()["user"]["email"] == EMAIL
    me = await integration_client.get(ME)
    assert me.status_code == 200
    assert me.json()["user"]["email"] == EMAIL
    assert me.json()["csrf_token"] == response.json()["csrf_token"]


async def test_password_is_stored_as_argon2id_and_token_only_as_a_hash(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await _register(integration_client, await _invite(sessions))
    token = integration_client.cookies[SESSION_COOKIE]

    async with sessions() as session:
        user = (await session.scalars(select(User))).one()
        stored = (await session.scalars(select(UserSession))).one()

    assert user.password_hash is not None  # a password account (Google-only accounts have none)
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    assert stored.token_hash != token
    assert len(stored.token_hash) == 64


async def test_session_cookie_is_httponly_and_samesite(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    response = await _register(integration_client, await _invite(sessions))

    cookie = response.headers["set-cookie"].lower()
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie  # local HTTP; production is covered in test_config


async def test_email_is_normalised(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await _register(integration_client, await _invite(sessions), email="  Ada@Example.ORG ")
    integration_client.cookies.clear()

    response = await integration_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 200


async def test_unknown_invite_is_rejected(integration_client: httpx.AsyncClient) -> None:
    response = await _register(integration_client, "nope")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_invite"


async def test_expired_invite_is_rejected(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    code = await _invite(sessions)
    async with sessions.begin() as session:
        await session.execute(
            update(Invite).values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )

    response = await _register(integration_client, code)

    assert response.json()["error"]["code"] == "invalid_invite"


async def test_invite_cannot_be_reused(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    code = await _invite(sessions)
    await _register(integration_client, code)

    response = await _register(integration_client, code, email="other@example.org")

    assert response.json()["error"]["code"] == "invalid_invite"


async def test_concurrent_use_of_one_invite_creates_one_user(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    code = await _invite(sessions)

    responses = await asyncio.gather(
        *(_register(integration_client, code, email=f"u{i}@example.org") for i in range(5))
    )

    assert sorted(r.status_code for r in responses) == [201, 400, 400, 400, 400]
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 1


async def test_duplicate_email_conflicts_and_leaves_the_invite_unused(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await _register(integration_client, await _invite(sessions))
    second = await _invite(sessions)

    response = await _register(integration_client, second)

    assert response.status_code == 409
    async with sessions() as session:
        invite = await session.get(Invite, second)
    assert invite is not None
    assert invite.used_at is None


@pytest.mark.parametrize("password", ["short", "x" * 129])
async def test_password_length_is_validated(
    integration_client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    password: str,
) -> None:
    response = await _register(integration_client, await _invite(sessions), password=password)

    assert response.status_code == 422


async def test_login_errors_do_not_reveal_whether_the_account_exists(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await _register(integration_client, await _invite(sessions))
    integration_client.cookies.clear()

    wrong = await integration_client.post(LOGIN, json={"email": EMAIL, "password": "wrong-pass"})
    unknown = await integration_client.post(
        LOGIN, json={"email": "nobody@example.org", "password": "wrong-pass"}
    )

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"]
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


async def test_failed_login_is_audited(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await integration_client.post(LOGIN, json={"email": EMAIL, "password": "wrong-pass"})

    async with sessions() as session:
        actions = (await session.scalars(select(AuditLog.action))).all()
    assert actions == ["auth.login_failed"]


async def test_me_without_a_cookie_is_401(integration_client: httpx.AsyncClient) -> None:
    response = await integration_client.get(ME)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_expired_session_is_401(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await _register(integration_client, await _invite(sessions))
    async with sessions.begin() as session:
        await session.execute(
            update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )

    assert (await integration_client.get(ME)).status_code == 401


async def test_logout_needs_the_csrf_token(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await _register(integration_client, await _invite(sessions))

    missing = await integration_client.post(LOGOUT)
    wrong = await integration_client.post(LOGOUT, headers={CSRF_HEADER: "wrong"})

    assert missing.status_code == wrong.status_code == 403
    assert missing.json()["error"]["code"] == "csrf_failed"
    assert (await integration_client.get(ME)).status_code == 200


async def test_logout_ends_the_server_side_session(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    registered = await _register(integration_client, await _invite(sessions))
    token = integration_client.cookies[SESSION_COOKIE]

    response = await integration_client.post(
        LOGOUT, headers={CSRF_HEADER: registered.json()["csrf_token"]}
    )

    assert response.status_code == 204
    # Replaying the old cookie must fail: the row is gone, not just the browser's copy.
    integration_client.cookies.set(SESSION_COOKIE, token)
    assert (await integration_client.get(ME)).status_code == 401
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(UserSession)) == 0


async def test_a_spent_invite_cannot_reveal_who_has_an_account(
    integration_client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    code = await _invite(sessions)
    await _register(integration_client, code, email="taken@example.org")

    taken = await _register(integration_client, code, email="taken@example.org")
    free = await _register(integration_client, code, email="free@example.org")

    assert taken.status_code == free.status_code
    assert taken.json()["error"]["code"] == free.json()["error"]["code"] == "invalid_invite"
