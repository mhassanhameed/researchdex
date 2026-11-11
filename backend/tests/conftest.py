"""Shared pytest fixtures.

Unit tests never need live Postgres/Redis: the app's lifespan creates lazy clients
(no connection until first use) and readiness tests monkeypatch the probes.

Integration tests (marked `@pytest.mark.integration`) use the fixtures in the second
half of this file: a real, migrated test database and an isolated Redis database.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI
from redis import Redis as SyncRedis
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Environment, LogFormat, Settings
from app.core.events import EventBus, EventStore
from app.db.base import Base
from app.db.session import create_session_factory
from app.main import create_app
from tests.integration_support import (
    TEST_REDIS_URL,
    configured_test_url,
    migrate,
    recreate_database,
    remove_database,
    unavailable,
)

_OPT_IN_TIERS = {"sandbox": "RDX_SANDBOX", "slow": "RDX_SLOW"}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Sandbox (Docker) and slow (paid) tiers run only when their variable is set to 1."""
    del config
    for item in items:
        for marker, variable in _OPT_IN_TIERS.items():
            if marker in item.keywords and os.environ.get(variable) != "1":
                item.add_marker(pytest.mark.skip(reason=f"{marker} tier: set {variable}=1"))


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        log_level="WARNING",
        cors_origins=["http://localhost:5173"],
        dependency_timeout_s=0.5,
        _env_file=None,  # ignore developer .env files in tests
    )


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


# =========================================================================== integration
# Fixtures below need real Postgres + Redis. See tests/integration_support.py.


@pytest.fixture(scope="session")
def integration_db_url() -> Iterator[str]:
    """A fresh test database for this session, migrated to head, removed at the end."""
    url = configured_test_url()

    async def prepare() -> None:
        await recreate_database(url, drop_first=True)
        await migrate(url)

    try:
        asyncio.run(prepare())
    except (OSError, SQLAlchemyError) as exc:
        unavailable(f"Postgres not reachable at {url.render_as_string()} ({type(exc).__name__})")
    yield url.render_as_string(hide_password=False)
    with contextlib.suppress(OSError, SQLAlchemyError):
        asyncio.run(remove_database(url))


@pytest.fixture
def clean_database(integration_db_url: str) -> str:
    """Empty every table before the test (schema stays)."""

    async def truncate() -> None:
        engine = create_async_engine(integration_db_url, poolclass=NullPool)
        tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        try:
            async with engine.begin() as conn:
                await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        finally:
            await engine.dispose()

    asyncio.run(truncate())
    return integration_db_url


@pytest.fixture
def clean_redis() -> str:
    """Empty Redis logical database 15 before the test."""
    client = SyncRedis.from_url(TEST_REDIS_URL)
    try:
        client.flushdb()
    except (RedisError, OSError) as exc:
        unavailable(f"Redis not reachable at {TEST_REDIS_URL} ({type(exc).__name__})")
    finally:
        client.close()
    return TEST_REDIS_URL


@pytest.fixture
def integration_settings(clean_database: str, clean_redis: str) -> Settings:
    return Settings(
        app_env=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        log_level="WARNING",
        database_url=clean_database,  # type: ignore[arg-type]  # str is parsed into a DSN
        redis_url=clean_redis,  # type: ignore[arg-type]
        ws_heartbeat_s=0.5,
        _env_file=None,
    )


@pytest.fixture
async def db_engine(clean_database: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(clean_database)
    yield engine
    await engine.dispose()


@pytest.fixture
async def redis_client(clean_redis: str) -> AsyncIterator[Redis]:
    client = Redis.from_url(clean_redis, decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
def event_store(db_engine: AsyncEngine, redis_client: Redis) -> EventStore:
    return EventStore(create_session_factory(db_engine), EventBus(redis_client))


@pytest.fixture
def integration_app(integration_settings: Settings) -> FastAPI:
    return create_app(integration_settings)


@pytest.fixture
async def integration_client(integration_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with integration_app.router.lifespan_context(integration_app):
        transport = httpx.ASGITransport(app=integration_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            yield http
