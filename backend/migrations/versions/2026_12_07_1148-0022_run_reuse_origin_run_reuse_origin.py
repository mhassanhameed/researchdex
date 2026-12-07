"""Runs keep a record of a reused source run that was deleted (UI round 2).

Revision ID: 0022_run_reuse_origin
Revises: 0021_study_deletion
Create Date: 2026-12-07 11:48:40.011925+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022_run_reuse_origin"
down_revision: str | None = "0021_study_deletion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs", sa.Column("reuse_origin", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("runs", "reuse_origin")
