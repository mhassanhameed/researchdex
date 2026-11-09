"""Schema v2: accounts, studies and revisions; drop the v1 product tables.

Revision ID: 0002_schema_v2
Revises: 0001_initial
Create Date: 2026-11-09 07:09:54.145498+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_schema_v2"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), server_default=sa.text("'user'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("role IN ('user', 'admin')", name=op.f("ck_users_role")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target", sa.Text(), nullable=True),
        sa.Column(
            "data",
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
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_audit_log_user_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    op.create_index("ix_audit_log_user_id", "audit_log", ["user_id"], unique=False)
    op.create_table(
        "invites",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("used_by", sa.UUID(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_invites_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["used_by"], ["users.id"], name=op.f("fk_invites_used_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_invites")),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sessions_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"], unique=False)
    op.create_table(
        "studies",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'CREATED'"), nullable=False),
        sa.Column("profile", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "budget_usd",
            sa.Numeric(precision=12, scale=6),
            server_default=sa.text("2"),
            nullable=False,
        ),
        sa.Column(
            "spent_usd",
            sa.Numeric(precision=12, scale=6),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("current_revision_id", sa.UUID(), nullable=True),
        sa.Column("max_revisions", sa.Integer(), server_default=sa.text("3"), nullable=False),
        sa.Column("is_fake", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("next_step_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('CREATED', 'INGESTING', 'EXTRACTING', 'PLANNING', 'GENERATING', "
            "'EXECUTING', 'COMPARING', 'DIAGNOSING', 'INFERRING', 'REVISING', 'AWAITING_INPUT', "
            "'AWAITING_APPROVAL', 'PAUSED', 'CLASSIFIED', 'FAILED', 'BLOCKED', 'CANCELLED')",
            name=op.f("ck_studies_status"),
        ),
        sa.CheckConstraint("max_revisions >= 1", name=op.f("ck_studies_max_revisions_positive")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_studies_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_studies_paper_id_papers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_studies")),
    )
    op.create_index(
        "ix_studies_owner_id_created_at", "studies", ["owner_id", "created_at"], unique=False
    )
    op.create_index(
        "ix_studies_status_next_step_at", "studies", ["status", "next_step_at"], unique=False
    )
    op.create_table(
        "revisions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("study_id", sa.UUID(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("reason", sa.Text(), server_default=sa.text("'initial'"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'in_progress'"), nullable=False),
        sa.Column("classification", sa.Text(), nullable=True),
        sa.Column(
            "reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "classification IS NULL OR classification IN ('STRONG', 'APPROXIMATE', 'PARTIAL', "
            "'FAILED', 'INCONCLUSIVE', 'BLOCKED')",
            name=op.f("ck_revisions_classification"),
        ),
        sa.CheckConstraint(
            "reason IN ('initial', 'inference', 'diagnosis', 'user', 'repair')",
            name=op.f("ck_revisions_reason"),
        ),
        sa.CheckConstraint(
            "status IN ('in_progress', 'completed', 'failed')", name=op.f("ck_revisions_status")
        ),
        sa.CheckConstraint("number >= 1", name=op.f("ck_revisions_number_positive")),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["revisions.id"],
            name=op.f("fk_revisions_parent_id_revisions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["study_id"],
            ["studies.id"],
            name=op.f("fk_revisions_study_id_studies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_revisions")),
        sa.UniqueConstraint("study_id", "number", name=op.f("uq_revisions_study_id_number")),
    )
    op.create_foreign_key(
        "fk_studies_current_revision_id_revisions",
        "studies",
        "revisions",
        ["current_revision_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # v1 runs belong to tools and have no meaning in the v2 model (blueprint §15.1).
    op.drop_table("runs")
    op.drop_table("verification_reports")
    op.drop_table("tools")
    op.drop_table("claims")
    op.drop_table("chat_messages")
    op.create_table(
        "runs",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("revision_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'PLANNED'"), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=True),
        sa.Column("fidelity", sa.Text(), nullable=True),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('PLANNED', 'AWAITING_APPROVAL', 'QUEUED', 'PREPARING', 'RUNNING', "
            "'COLLECTING', 'DONE', 'FAILED', 'CANCELLED')",
            name=op.f("ck_runs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["revisions.id"],
            name=op.f("fk_runs_revision_id_revisions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
    )
    op.create_index("ix_runs_revision_id", "runs", ["revision_id"], unique=False)

    # Renamed in place so rows written under 0001 survive.
    op.alter_column("papers", "file_path", new_column_name="object_key")
    op.alter_column("papers", "content_hash", new_column_name="sha256")
    op.execute("ALTER TABLE papers RENAME CONSTRAINT uq_papers_content_hash TO uq_papers_sha256")
    op.add_column(
        "papers", sa.Column("source", sa.Text(), server_default=sa.text("'upload'"), nullable=False)
    )
    op.add_column("papers", sa.Column("arxiv_id", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_papers_source"), "papers", "source IN ('upload', 'arxiv')")


def downgrade() -> None:
    op.drop_index("ix_runs_revision_id", table_name="runs")
    op.drop_table("runs")

    op.drop_constraint(op.f("ck_papers_source"), "papers", type_="check")
    op.drop_column("papers", "arxiv_id")
    op.drop_column("papers", "source")
    op.execute("ALTER TABLE papers RENAME CONSTRAINT uq_papers_sha256 TO uq_papers_content_hash")
    op.alter_column("papers", "sha256", new_column_name="content_hash")
    op.alter_column("papers", "object_key", new_column_name="file_path")

    op.create_table(
        "chat_messages",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column("session_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("paper_id", sa.UUID(), autoincrement=False, nullable=True),
        sa.Column("role", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column("content", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column(
            "citations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.CheckConstraint(
            "role = ANY (ARRAY['user'::text, 'assistant'::text, 'system'::text, 'tool'::text])",
            name=op.f("ck_chat_messages_role"),
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_chat_messages_paper_id_papers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
    )
    op.create_index(
        op.f("ix_chat_messages_session_id_created_at"),
        "chat_messages",
        ["session_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "claims",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column("spec_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("key", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column("text", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column("type", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column(
            "evidence_keys",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column("verdict", sa.TEXT(), autoincrement=False, nullable=True),
        sa.Column(
            "experiment",
            postgresql.JSONB(astext_type=sa.Text()),
            autoincrement=False,
            nullable=True,
        ),
        sa.Column(
            "plot_data", postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=True
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.CheckConstraint(
            "type = ANY (ARRAY['mathematical'::text, 'behavioural'::text, 'large_scale'::text])",
            name=op.f("ck_claims_type"),
        ),
        sa.CheckConstraint(
            "verdict IS NULL OR verdict IN ('reproduced', 'partially_reproduced', "
            "'not_reproduced', 'not_testable')",
            name=op.f("ck_claims_verdict"),
        ),
        sa.ForeignKeyConstraint(
            ["spec_id"],
            ["method_specs.id"],
            name=op.f("fk_claims_spec_id_method_specs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claims")),
        sa.UniqueConstraint(
            "spec_id",
            "key",
            name=op.f("uq_claims_spec_id_key"),
            postgresql_include=[],
            postgresql_nulls_not_distinct=False,
        ),
    )
    op.create_table(
        "tools",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column("spec_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column(
            "role",
            sa.TEXT(),
            server_default=sa.text("'primary'::text"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column("version", sa.INTEGER(), autoincrement=False, nullable=False),
        sa.Column("name", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column("code", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column(
            "parameter_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column(
            "switches",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column(
            "trace_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.CheckConstraint(
            "role = ANY (ARRAY['primary'::text, 'shadow'::text])", name=op.f("ck_tools_role")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_tools_version_positive")),
        sa.ForeignKeyConstraint(
            ["spec_id"],
            ["method_specs.id"],
            name=op.f("fk_tools_spec_id_method_specs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tools")),
        sa.UniqueConstraint(
            "spec_id",
            "role",
            "version",
            name=op.f("uq_tools_spec_id_role_version"),
            postgresql_include=[],
            postgresql_nulls_not_distinct=False,
        ),
    )
    op.create_table(
        "verification_reports",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column("tool_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column(
            "layers", postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=False
        ),
        sa.Column("confidence_label", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column("score", sa.DOUBLE_PRECISION(precision=53), autoincrement=False, nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.CheckConstraint(
            "confidence_label IN ('verified_against_reference', 'passes_tests_only', 'unverified')",
            name=op.f("ck_verification_reports_confidence_label"),
        ),
        sa.CheckConstraint(
            "score >= 0::double precision AND score <= 1::double precision",
            name=op.f("ck_verification_reports_score_range"),
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"],
            ["tools.id"],
            name=op.f("fk_verification_reports_tool_id_tools"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_reports")),
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tool_id", sa.UUID(), nullable=False),
        sa.Column(
            "parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("input_ref", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("outputs", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name=op.f("ck_runs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"], ["tools.id"], name=op.f("fk_runs_tool_id_tools"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
    )
    op.create_index(
        op.f("ix_runs_tool_id_created_at"), "runs", ["tool_id", "created_at"], unique=False
    )
    op.drop_constraint("fk_studies_current_revision_id_revisions", "studies", type_="foreignkey")
    op.drop_table("revisions")
    op.drop_index("ix_studies_status_next_step_at", table_name="studies")
    op.drop_index("ix_studies_owner_id_created_at", table_name="studies")
    op.drop_table("studies")
    op.drop_index("ix_sessions_user_id", table_name="sessions")
    op.drop_table("sessions")
    op.drop_table("invites")
    op.drop_index("ix_audit_log_user_id", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("users")
