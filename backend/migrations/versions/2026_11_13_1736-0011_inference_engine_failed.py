"""inference decision engine_failed

Revision ID: 0011_inference_engine_failed
Revises: 0010_inference
Create Date: 2026-11-13 17:36:47.118427+00:00

Stage 6 Slice 0: an engine crash is its own decision, no longer folded into not_possible.
Autogenerate does not see check-constraint changes, so this is written by hand.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_inference_engine_failed"
down_revision: str | None = "0010_inference"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_inference_studies_decision"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "inference_studies", type_="check")
    op.create_check_constraint(
        op.f(NAME),
        "inference_studies",
        "decision IS NULL OR decision IN "
        "('accepted', 'rejected', 'not_possible', 'misspecified', 'engine_failed')",
    )


def downgrade() -> None:
    # Refuse rather than rewrite history: an engine_failed decision has no faithful older value.
    count = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM inference_studies WHERE decision = 'engine_failed'")
    )
    if count:
        raise RuntimeError(
            f"{count} inference studies have decision 'engine_failed'; downgrading would lose it"
        )
    op.drop_constraint(op.f(NAME), "inference_studies", type_="check")
    op.create_check_constraint(
        op.f(NAME),
        "inference_studies",
        "decision IS NULL OR decision IN ('accepted', 'rejected', 'not_possible', 'misspecified')",
    )
