"""runs: segments, checkpoint and progress (Stage 6 segmented resume, measured pilots)

Revision ID: 0012_run_segments
Revises: 0011_inference_engine_failed
Create Date: 2026-11-13 18:16:43.161893+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_run_segments"
down_revision: str | None = "0011_inference_engine_failed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs", sa.Column("segment", sa.Integer(), server_default=sa.text("0"), nullable=False)
    )
    op.add_column(
        "runs", sa.Column("segment_started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "runs",
        sa.Column(
            "segments",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "runs", sa.Column("checkpoint", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
    op.add_column(
        "runs",
        sa.Column(
            "progress",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("runs", "progress")
    op.drop_column("runs", "checkpoint")
    op.drop_column("runs", "segments")
    op.drop_column("runs", "segment_started_at")
    op.drop_column("runs", "segment")
