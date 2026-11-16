"""lab plans and lab run purpose (Stage 7, F22)

An exploratory Lab plan is flagged so it is never taken for the Study's plan, and its runs have
their own purpose. The downgrade refuses while lab runs exist rather than relabel them.

Revision ID: 0017_lab
Revises: 0016_system_flags
Create Date: 2026-11-16 20:05:25.259910+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_lab"
down_revision: str | None = "0016_system_flags"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PURPOSES_OLD = "'reproduce', 'simulate', 'validate', 'sweep', 'smoke', 'pilot'"
PURPOSES_NEW = PURPOSES_OLD + ", 'lab'"


def upgrade() -> None:
    op.add_column(
        "experiment_plans",
        sa.Column("lab", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.drop_constraint(op.f("ck_runs_purpose"), "runs", type_="check")
    op.create_check_constraint(op.f("ck_runs_purpose"), "runs", f"purpose IN ({PURPOSES_NEW})")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT count(*) FROM runs WHERE purpose = 'lab'")).scalar():
        raise RuntimeError("lab runs exist; delete them deliberately before downgrading")
    op.drop_constraint(op.f("ck_runs_purpose"), "runs", type_="check")
    op.create_check_constraint(op.f("ck_runs_purpose"), "runs", f"purpose IN ({PURPOSES_OLD})")
    op.drop_column("experiment_plans", "lab")
