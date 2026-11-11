"""Helpers for integration tests (real Postgres + Redis).

Where the services come from:
- locally: `make up-deps` (the compose Postgres and Redis on localhost);
- in CI: service containers in the GitHub Actions job.

Isolation from your development data:
- a separate database, `researchdex_test` (created automatically, migrated to head), on
  the Postgres the app's settings point at; TEST_DATABASE_URL overrides it;
- Redis logical database 15 on the Redis the app's settings point at (your dev data lives
  in database 0); TEST_REDIS_URL overrides it.

If the services are unreachable, integration tests are SKIPPED with a clear message,
unless RDX_REQUIRE_INTEGRATION=1 (set in CI and by `make test` / `make check`), in which
case they FAIL. Neither can go green by silently skipping them.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final, NoReturn
from urllib.parse import urlsplit, urlunsplit

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[1]

TEST_DATABASE_NAME: Final[str] = "researchdex_test"
TEST_REDIS_DB: Final[int] = 15


def derive_test_database_url(app_database_url: str) -> str:
    """The app's Postgres URL with only the database name replaced.

    Host, port and credentials follow the app's settings, so a developer whose Postgres
    is published on another port needs no extra configuration.
    """
    url = make_url(app_database_url).set(database=TEST_DATABASE_NAME)
    return url.render_as_string(hide_password=False)


def derive_test_redis_url(app_redis_url: str) -> str:
    """The app's Redis URL with only the logical database replaced."""
    return urlunsplit(urlsplit(app_redis_url)._replace(path=f"/{TEST_REDIS_DB}"))


TEST_DATABASE_URL: Final[str] = os.environ.get("TEST_DATABASE_URL") or derive_test_database_url(
    str(get_settings().database_url)
)
TEST_REDIS_URL: Final[str] = os.environ.get("TEST_REDIS_URL") or derive_test_redis_url(
    str(get_settings().redis_url)
)
REQUIRE_INTEGRATION: Final[bool] = os.environ.get("RDX_REQUIRE_INTEGRATION") == "1"


def unavailable(reason: str) -> NoReturn:
    """Skip locally, fail in CI."""
    message = f"{reason}. Start the services with `make up-deps`."
    if REQUIRE_INTEGRATION:
        pytest.fail(message, pytrace=False)
    pytest.skip(message)


def alembic_config(connection: Connection) -> Config:
    """Alembic config that reuses an existing (sync-facing) connection."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False  # keep pytest's logging intact
    return config


def upgrade_to_head(connection: Connection) -> None:
    command.upgrade(alembic_config(connection), "head")


async def recreate_database(url: URL, *, drop_first: bool) -> None:
    """Create the database in `url` (optionally dropping it first)."""
    admin = create_async_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    try:
        async with admin.connect() as conn:
            if drop_first:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
            )
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        await admin.dispose()


async def migrate(url: URL) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(upgrade_to_head)
    finally:
        await engine.dispose()


def configured_test_url() -> URL:
    """The test database for THIS pytest process.

    Each session gets its own name (`researchdex_test_p<pid>`): two sessions at once (a sandbox
    tier next to `make test`, or a reviewer's run) used to drop each other's database mid-test.
    """
    url = make_url(TEST_DATABASE_URL)
    return url.set(database=f"{url.database}_p{os.getpid()}")


async def remove_database(url: URL) -> None:
    """Remove this session's throwaway test database at the end of the session."""
    admin = create_async_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
    finally:
        await admin.dispose()
