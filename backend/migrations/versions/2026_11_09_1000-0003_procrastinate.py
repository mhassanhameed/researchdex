"""Add the Procrastinate job queue tables.

The SQL is a frozen copy of Procrastinate 3.10.0's schema, so this migration keeps producing
the same result after the library is upgraded.

Revision ID: 0003_procrastinate
Revises: 0002_schema_v2
Create Date: 2026-11-09 10:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0003_procrastinate"
down_revision: str | None = "0002_schema_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA: Final = Path(__file__).resolve().parents[1] / "sql" / "procrastinate_3_10_0.sql"

_DROP_ALL: Final = """
DO $$
DECLARE item record;
BEGIN
    FOR item IN SELECT tablename FROM pg_tables
                WHERE schemaname = current_schema() AND tablename LIKE 'procrastinate\\_%'
    LOOP
        EXECUTE format('DROP TABLE %I CASCADE', item.tablename);
    END LOOP;
    FOR item IN SELECT p.oid::regprocedure AS signature
                FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = current_schema() AND p.proname LIKE 'procrastinate\\_%'
    LOOP
        EXECUTE format('DROP FUNCTION %s CASCADE', item.signature);
    END LOOP;
    FOR item IN SELECT t.typname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
                WHERE n.nspname = current_schema() AND t.typname LIKE 'procrastinate\\_%'
                  AND t.typtype IN ('e', 'c')
    LOOP
        EXECUTE format('DROP TYPE %I CASCADE', item.typname);
    END LOOP;
END $$;
"""


def _execute_script(sql: str) -> None:
    """Run many statements at once, which asyncpg allows only outside prepared statements."""
    raw = op.get_bind().connection.driver_connection
    assert raw is not None  # noqa: S101
    await_only(raw.execute(sql))


def upgrade() -> None:
    _execute_script(_SCHEMA.read_text(encoding="utf-8"))


def downgrade() -> None:
    _execute_script(_DROP_ALL)
