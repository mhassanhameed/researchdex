"""targets.origin: extracted or added by the owner from the paper (Stage 6)

Revision ID: 0013_target_origin
Revises: 0012_run_segments
Create Date: 2026-11-13 19:53:23.221070+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_target_origin"
down_revision: str | None = "0012_run_segments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "targets",
        sa.Column("origin", sa.Text(), server_default=sa.text("'extracted'"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("targets", "origin")
