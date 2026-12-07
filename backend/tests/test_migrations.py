"""Migrations: they build the schema, match the models exactly, and reverse cleanly."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.base import Base
from tests.integration_support import (
    alembic_config,
    configured_test_url,
    recreate_database,
    unavailable,
)

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {
    "users", "sessions", "invites", "audit_log", "papers", "evidence", "method_specs",
    "studies", "revisions", "runs", "events", "event_streams", "model_calls",
    "parameter_sets", "parameters", "targets", "figures", "figure_series",
    "environments", "implementations", "experiment_plans", "metric_series", "artifacts",
    "compute_ledger", "verdicts", "diagnoses", "reports", "inference_studies", "system_flags",
    "procrastinate_jobs", "procrastinate_workers", "procrastinate_events",
    "procrastinate_periodic_defers",
    "paper_overviews", "paper_questions",  # UI overhaul (0019)
    "user_identities",  # Google sign-in (0020)
    "deleted_studies",  # UI round 2 (0021)
}  # fmt: skip


@pytest.fixture
async def scratch_engine() -> AsyncIterator[AsyncEngine]:
    """An EMPTY throwaway database, so these tests never disturb the shared test DB."""
    url = configured_test_url()
    url = url.set(database=f"{url.database}_migrations")
    try:
        await recreate_database(url, drop_first=True)
    except (OSError, SQLAlchemyError) as exc:
        unavailable(f"Postgres not reachable ({type(exc).__name__})")
    engine = create_async_engine(url, poolclass=NullPool)
    yield engine
    await engine.dispose()


def _upgrade(conn: Connection) -> None:
    command.upgrade(alembic_config(conn), "head")


def _downgrade(conn: Connection) -> None:
    command.downgrade(alembic_config(conn), "base")


def _tables(conn: Connection) -> set[str]:
    return set(inspect(conn).get_table_names())


def _include_name(name: str | None, type_: str, _parents: Any) -> bool:
    return not (type_ == "table" and name is not None and name.startswith("procrastinate_"))


def _model_vs_db_diff(conn: Connection) -> list[Any]:
    # The same filter as migrations/env.py: Procrastinate's tables are not in our models.
    opts = {"compare_type": True, "include_name": _include_name}
    context = MigrationContext.configure(conn, opts=opts)
    return list(compare_metadata(context, Base.metadata))


async def test_upgrade_creates_every_table(scratch_engine: AsyncEngine) -> None:
    async with scratch_engine.begin() as conn:
        await conn.run_sync(_upgrade)
        tables = await conn.run_sync(_tables)

    assert tables == EXPECTED_TABLES | {"alembic_version"}


async def test_models_and_migrations_agree(scratch_engine: AsyncEngine) -> None:
    async with scratch_engine.begin() as conn:
        await conn.run_sync(_upgrade)
        diff = await conn.run_sync(_model_vs_db_diff)

    assert diff == [], f"models differ from migrations; run `make migration`: {diff}"


async def test_downgrade_then_upgrade_round_trips(scratch_engine: AsyncEngine) -> None:
    async with scratch_engine.begin() as conn:
        await conn.run_sync(_upgrade)
        await conn.run_sync(_downgrade)
        after_downgrade = await conn.run_sync(_tables)
        await conn.run_sync(_upgrade)
        after_upgrade = await conn.run_sync(_tables)

    assert after_downgrade == {"alembic_version"}
    assert after_upgrade == EXPECTED_TABLES | {"alembic_version"}


async def test_schema_v2_keeps_existing_papers_and_reverses(scratch_engine: AsyncEngine) -> None:
    """0002 renames paper columns in place, so rows written under 0001 survive both ways."""

    def to(revision: str) -> Callable[[Connection], None]:
        def run(conn: Connection) -> None:
            config = alembic_config(conn)
            current = MigrationContext.configure(conn).get_current_revision()
            if revision == "0001_initial" and current == "0002_schema_v2":
                command.downgrade(config, revision)
            else:
                command.upgrade(config, revision)

        return run

    digest = "a" * 64
    async with scratch_engine.begin() as conn:
        await conn.run_sync(to("0001_initial"))
        await conn.execute(
            text(
                "INSERT INTO papers (filename, file_path, content_hash) "
                "VALUES ('a.pdf', 'papers/a.pdf', :digest)"
            ),
            {"digest": digest},
        )
        await conn.run_sync(to("0002_schema_v2"))
        upgraded = (await conn.execute(text("SELECT sha256, object_key, source FROM papers"))).one()
        await conn.run_sync(to("0001_initial"))
        downgraded = (await conn.execute(text("SELECT content_hash, file_path FROM papers"))).one()

    assert tuple(upgraded) == (digest, "papers/a.pdf", "upload")
    assert tuple(downgraded) == (digest, "papers/a.pdf")
