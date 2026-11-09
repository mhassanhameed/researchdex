"""Helpers for integration tests (real Postgres + Redis).

Where the services come from:
- locally: `make up-deps` (the compose Postgres and Redis on localhost);
- in CI: service containers in the GitHub Actions job.

Isolation from your development data:
- a separate database, `researchdex_test` (created automatically, migrated to head);
- Redis logical database 15 (your dev data lives in database 0).

If the services are unreachable, integration tests are SKIPPED with a clear message,
unless RDX_REQUIRE_INTEGRATION=1 (set in CI), in which case they FAIL. CI can never
go green by silently skipping them.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final, NoReturn

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[1]

TEST_DATABASE_URL: Final[str] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://researchdex:researchdex@localhost:5432/researchdex_test",
)
TEST_REDIS_URL: Final[str] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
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
    return make_url(TEST_DATABASE_URL)
