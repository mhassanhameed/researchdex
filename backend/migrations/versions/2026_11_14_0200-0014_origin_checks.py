"""parameters.origin; CHECKs on targets.origin, parameters.origin, runs.segment (Stage 6)

Revision ID: 0014_origin_checks
Revises: 0013_target_origin
Create Date: 2026-11-14 00:35:19.696819+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_origin_checks"
down_revision: str | None = "0013_target_origin"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OWNER_ADDED = "Added by the owner from the paper; the quote and value were verified by code."


def upgrade() -> None:
    op.add_column(
        "parameters",
        sa.Column("origin", sa.Text(), server_default=sa.text("'extracted'"), nullable=False),
    )
    # A one-time backfill of the new column, not an edit of history: owner additions made before
    # it existed are recognised by the checker's rationale (review R6).
    op.execute(
        sa.text("UPDATE parameters SET origin = 'user' WHERE rationale = :r").bindparams(
            r=OWNER_ADDED
        )
    )
    for table in ("targets", "parameters"):
        op.create_check_constraint(
            op.f(f"ck_{table}_origin"), table, "origin IN ('extracted', 'user')"
        )
    op.create_check_constraint(op.f("ck_runs_segment"), "runs", "segment >= 0")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_runs_segment"), "runs", type_="check")
    for table in ("parameters", "targets"):
        op.drop_constraint(op.f(f"ck_{table}_origin"), table, type_="check")
    op.drop_column("parameters", "origin")
