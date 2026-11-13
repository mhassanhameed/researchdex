"""inference studies

Revision ID: 0010_inference
Revises: 0009_comparison
Create Date: 2026-11-12 16:55:07.402981+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_inference"
down_revision: str | None = "0009_comparison"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "inference_studies",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("study_id", sa.UUID(), nullable=False),
        sa.Column("revision_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'screening'"), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column(
            "parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "skipped",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "priors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "roles",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("roles_confirmed_by", sa.UUID(), nullable=True),
        sa.Column(
            "calibration_target_ids",
            postgresql.ARRAY(sa.UUID()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column(
            "validation_target_ids",
            postgresql.ARRAY(sa.UUID()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column(
            "points",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("n_sims", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("fidelity", sa.Text(), nullable=True),
        sa.Column("k", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("m", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "screen",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "posterior",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "diagnostics",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "validation",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("decision", sa.Text(), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("created_revision_id", sa.UUID(), nullable=True),
        sa.Column(
            "cost_usd",
            sa.Numeric(precision=12, scale=6),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "decision IS NULL OR decision IN "
            "('accepted', 'rejected', 'not_possible', 'misspecified')",
            name=op.f("ck_inference_studies_decision"),
        ),
        sa.CheckConstraint(
            "status IN ('screening', 'round0', 'round1', 'heldout', 'predictive', "
            "'validating', 'decided', 'failed')",
            name=op.f("ck_inference_studies_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_revision_id"],
            ["revisions.id"],
            name=op.f("fk_inference_studies_created_revision_id_revisions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["revisions.id"],
            name=op.f("fk_inference_studies_revision_id_revisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["roles_confirmed_by"],
            ["users.id"],
            name=op.f("fk_inference_studies_roles_confirmed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["study_id"],
            ["studies.id"],
            name=op.f("fk_inference_studies_study_id_studies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_studies")),
    )
    op.create_index(
        "ix_inference_studies_study_id", "inference_studies", ["study_id"], unique=False
    )
    op.create_index(
        "uq_inference_studies_one_open",
        "inference_studies",
        ["study_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('decided', 'failed')"),
    )
    op.add_column("experiment_plans", sa.Column("inference_study_id", sa.UUID(), nullable=True))
    op.create_index(
        op.f("ix_experiment_plans_inference_study_id"),
        "experiment_plans",
        ["inference_study_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_experiment_plans_inference_study_id_inference_studies"),
        "experiment_plans",
        "inference_studies",
        ["inference_study_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.add_column("runs", sa.Column("inference_study_id", sa.UUID(), nullable=True))
    op.create_index(
        op.f("ix_runs_inference_study_id"), "runs", ["inference_study_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_runs_inference_study_id_inference_studies"),
        "runs",
        "inference_studies",
        ["inference_study_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_runs_inference_study_id_inference_studies"), "runs", type_="foreignkey"
    )
    op.drop_index(op.f("ix_runs_inference_study_id"), table_name="runs")
    op.drop_column("runs", "inference_study_id")
    op.drop_constraint(
        op.f("fk_experiment_plans_inference_study_id_inference_studies"),
        "experiment_plans",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_experiment_plans_inference_study_id"), table_name="experiment_plans")
    op.drop_column("experiment_plans", "inference_study_id")
    op.drop_index("uq_inference_studies_one_open", table_name="inference_studies")
    op.drop_index("ix_inference_studies_study_id", table_name="inference_studies")
    op.drop_table("inference_studies")
