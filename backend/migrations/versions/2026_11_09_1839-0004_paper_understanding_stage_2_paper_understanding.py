"""stage 2 paper understanding

Revision ID: 0004_paper_understanding
Revises: 0003_procrastinate
Create Date: 2026-11-09 18:39:42.786192+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_paper_understanding"
down_revision: str | None = "0003_procrastinate"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "figures",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("evidence_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "axes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('vector', 'raster')", name=op.f("ck_figures_kind")),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence.id"],
            name=op.f("fk_figures_evidence_id_evidence"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"], ["papers.id"], name=op.f("fk_figures_paper_id_papers"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_figures")),
    )
    op.create_index("ix_figures_paper_id", "figures", ["paper_id"], unique=False)
    op.create_table(
        "parameter_sets",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("study_id", sa.UUID(), nullable=False),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("created_reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["parameter_sets.id"],
            name=op.f("fk_parameter_sets_parent_id_parameter_sets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["study_id"],
            ["studies.id"],
            name=op.f("fk_parameter_sets_study_id_studies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parameter_sets")),
    )
    op.create_index("ix_parameter_sets_study_id", "parameter_sets", ["study_id"], unique=False)
    op.create_table(
        "targets",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("study_id", sa.UUID(), nullable=False),
        sa.Column("evidence_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("metric", sa.Text(), nullable=True),
        sa.Column("split", sa.Text(), nullable=True),
        sa.Column(
            "observed",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("sigma", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("metric_family", sa.Text(), nullable=True),
        sa.Column("primary", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("role", sa.Text(), nullable=True),
        sa.Column("testable", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("confirmed_by", sa.UUID(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('scalar', 'curve', 'ordering', 'trend', 'qualitative')",
            name=op.f("ck_targets_kind"),
        ),
        sa.CheckConstraint(
            "role IS NULL OR role IN ('calibration', 'validation', 'both', 'display')",
            name=op.f("ck_targets_role"),
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["users.id"],
            name=op.f("fk_targets_confirmed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence.id"],
            name=op.f("fk_targets_evidence_id_evidence"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["study_id"],
            ["studies.id"],
            name=op.f("fk_targets_study_id_studies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_targets")),
    )
    op.create_index("ix_targets_study_id", "targets", ["study_id"], unique=False)
    op.create_table(
        "figure_series",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("figure_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("xs", postgresql.ARRAY(sa.DOUBLE_PRECISION()), nullable=False),
        sa.Column("ys", postgresql.ARRAY(sa.DOUBLE_PRECISION()), nullable=False),
        sa.Column("sigma", postgresql.ARRAY(sa.DOUBLE_PRECISION()), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("confirmed_by", sa.UUID(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_figure_series_version_positive")),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["users.id"],
            name=op.f("fk_figure_series_confirmed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["figure_id"],
            ["figures.id"],
            name=op.f("fk_figure_series_figure_id_figures"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_figure_series")),
    )
    op.create_index("ix_figure_series_figure_id", "figure_series", ["figure_id"], unique=False)
    op.create_table(
        "parameters",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("set_id", sa.UUID(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("distribution", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column(
            "evidence_ids",
            postgresql.ARRAY(sa.UUID()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("inferable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "alternatives",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("impact", sa.Text(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("supersedes_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "label IN ('STATED', 'DERIVED', 'DEFAULTED', 'ASSUMED', 'INFERRED', "
            "'USER_CONFIRMED', 'REDUCED')",
            name=op.f("ck_parameters_label"),
        ),
        sa.ForeignKeyConstraint(
            ["set_id"],
            ["parameter_sets.id"],
            name=op.f("fk_parameters_set_id_parameter_sets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["parameters.id"],
            name=op.f("fk_parameters_supersedes_id_parameters"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parameters")),
        sa.UniqueConstraint("set_id", "path", name=op.f("uq_parameters_set_id_path")),
    )
    op.add_column("evidence", sa.Column("quote", sa.Text(), nullable=True))
    op.add_column(
        "evidence",
        sa.Column("verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("evidence", sa.Column("match_score", sa.Float(), nullable=True))
    op.add_column("method_specs", sa.Column("study_id", sa.UUID(), nullable=False))
    op.add_column("method_specs", sa.Column("schema_version", sa.Text(), nullable=False))
    op.add_column("method_specs", sa.Column("created_by", sa.Text(), nullable=False))
    op.drop_constraint(op.f("uq_method_specs_paper_id_version"), "method_specs", type_="unique")
    op.create_unique_constraint(
        op.f("uq_method_specs_study_id_version"), "method_specs", ["study_id", "version"]
    )
    op.drop_constraint(op.f("fk_method_specs_paper_id_papers"), "method_specs", type_="foreignkey")
    op.create_foreign_key(
        op.f("fk_method_specs_study_id_studies"),
        "method_specs",
        "studies",
        ["study_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_column("method_specs", "edited_by_user")
    op.drop_column("method_specs", "paper_id")
    op.add_column(
        "model_calls",
        sa.Column(
            "cache_creation_input_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
    )
    op.add_column(
        "model_calls",
        sa.Column(
            "cache_read_input_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
    )
    op.add_column("model_calls", sa.Column("study_id", sa.UUID(), nullable=True))
    op.create_index("ix_model_calls_study_id", "model_calls", ["study_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_model_calls_study_id_studies"),
        "model_calls",
        "studies",
        ["study_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("papers", sa.Column("parse_version", sa.Text(), nullable=True))
    op.add_column(
        "studies", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("studies", sa.Column("failure_reason", sa.Text(), nullable=True))
    # Alembic does not compare CHECK constraints, so these two are written by hand.
    op.create_check_constraint(
        op.f("ck_method_specs_created_by"), "method_specs", "created_by IN ('llm', 'user')"
    )
    op.drop_constraint(op.f("ck_evidence_type"), "evidence", type_="check")
    op.create_check_constraint(
        op.f("ck_evidence_type"),
        "evidence",
        "type IN ('text', 'equation', 'figure', 'table', 'algorithm', 'caption')",
    )


def downgrade() -> None:
    # Fails on purpose if `caption` evidence or Study-level specs exist: the old schema cannot
    # hold them, and silently deleting research records is worse than a refused downgrade.
    op.drop_constraint(op.f("ck_evidence_type"), "evidence", type_="check")
    op.create_check_constraint(
        op.f("ck_evidence_type"),
        "evidence",
        "type IN ('text', 'equation', 'figure', 'table', 'algorithm')",
    )
    op.drop_constraint(op.f("ck_method_specs_created_by"), "method_specs", type_="check")
    op.drop_column("studies", "failure_reason")
    op.drop_column("studies", "lease_expires_at")
    op.drop_column("papers", "parse_version")
    op.drop_constraint(op.f("fk_model_calls_study_id_studies"), "model_calls", type_="foreignkey")
    op.drop_index("ix_model_calls_study_id", table_name="model_calls")
    op.drop_column("model_calls", "study_id")
    op.drop_column("model_calls", "cache_read_input_tokens")
    op.drop_column("model_calls", "cache_creation_input_tokens")
    op.add_column(
        "method_specs", sa.Column("paper_id", sa.UUID(), autoincrement=False, nullable=False)
    )
    op.add_column(
        "method_specs",
        sa.Column(
            "edited_by_user",
            sa.BOOLEAN(),
            server_default=sa.text("false"),
            autoincrement=False,
            nullable=False,
        ),
    )
    op.drop_constraint(op.f("fk_method_specs_study_id_studies"), "method_specs", type_="foreignkey")
    op.create_foreign_key(
        op.f("fk_method_specs_paper_id_papers"),
        "method_specs",
        "papers",
        ["paper_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(op.f("uq_method_specs_study_id_version"), "method_specs", type_="unique")
    op.create_unique_constraint(
        op.f("uq_method_specs_paper_id_version"),
        "method_specs",
        ["paper_id", "version"],
        postgresql_nulls_not_distinct=False,
    )
    op.drop_column("method_specs", "created_by")
    op.drop_column("method_specs", "schema_version")
    op.drop_column("method_specs", "study_id")
    op.drop_column("evidence", "match_score")
    op.drop_column("evidence", "verified")
    op.drop_column("evidence", "quote")
    op.drop_table("parameters")
    op.drop_index("ix_figure_series_figure_id", table_name="figure_series")
    op.drop_table("figure_series")
    op.drop_index("ix_targets_study_id", table_name="targets")
    op.drop_table("targets")
    op.drop_index("ix_parameter_sets_study_id", table_name="parameter_sets")
    op.drop_table("parameter_sets")
    op.drop_index("ix_figures_paper_id", table_name="figures")
    op.drop_table("figures")
