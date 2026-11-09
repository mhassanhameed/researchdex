"""Initial schema: all brief tables plus event_streams.

Revision ID: 0001_initial
Revises:
Create Date: 2026-10-19 09:00:00+05:00

Tables, in dependency order:
    papers → evidence, method_specs → claims, tools → verification_reports, runs
    events, event_streams (append-only log, no foreign keys)
    chat_messages, model_calls
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIM = 384  # frozen copy: migrations must not import app code that may change


def _uuid_pk() -> sa.Column[Any]:
    return sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _created_at() -> sa.Column[Any]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _updated_at() -> sa.Column[Any]:
    return sa.Column(
        "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _jsonb(name: str, *, default: str | None = None, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(
        name,
        postgresql.JSONB(astext_type=sa.Text()),
        server_default=sa.text(default) if default else None,
        nullable=nullable,
    )


def upgrade() -> None:
    # Extensions: also created by infra/postgres/init on a fresh compose volume, but a
    # migration must work on any database (CI service container, managed Postgres).
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # ------------------------------------------------------------------ papers
    op.create_table(
        "papers",
        _uuid_pk(),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'uploaded'"), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint(
            "status IN ('uploaded', 'ingesting', 'ready', 'failed')",
            name=op.f("ck_papers_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_papers")),
        sa.UniqueConstraint("content_hash", name=op.f("uq_papers_content_hash")),
    )

    # ------------------------------------------------------------------ evidence
    op.create_table(
        "evidence",
        _uuid_pk(),
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        _jsonb("bbox", nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        _jsonb("data", default="'{}'::jsonb"),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(dim=EMBEDDING_DIM), nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "type IN ('text', 'equation', 'figure', 'table', 'algorithm')",
            name=op.f("ck_evidence_type"),
        ),
        sa.CheckConstraint("page >= 1", name=op.f("ck_evidence_page_positive")),
        sa.CheckConstraint(
            "bbox IS NULL OR jsonb_array_length(bbox) = 4",
            name=op.f("ck_evidence_bbox_has_four_numbers"),
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_evidence_paper_id_papers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence")),
        sa.UniqueConstraint("paper_id", "key", name=op.f("uq_evidence_paper_id_key")),
    )
    op.create_index("ix_evidence_paper_id_page", "evidence", ["paper_id", "page"])
    op.create_index(
        "ix_evidence_embedding_hnsw",
        "evidence",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    # ------------------------------------------------------------------ method_specs
    op.create_table(
        "method_specs",
        _uuid_pk(),
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        _jsonb("spec"),
        sa.Column("edited_by_user", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        _created_at(),
        sa.CheckConstraint("version >= 1", name=op.f("ck_method_specs_version_positive")),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_method_specs_paper_id_papers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["method_specs.id"],
            name=op.f("fk_method_specs_parent_id_method_specs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_method_specs")),
        sa.UniqueConstraint("paper_id", "version", name=op.f("uq_method_specs_paper_id_version")),
    )

    # ------------------------------------------------------------------ claims
    op.create_table(
        "claims",
        _uuid_pk(),
        sa.Column("spec_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        _jsonb("evidence_keys", default="'[]'::jsonb"),
        sa.Column("verdict", sa.Text(), nullable=True),
        _jsonb("experiment", nullable=True),
        _jsonb("plot_data", nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "type IN ('mathematical', 'behavioural', 'large_scale')", name=op.f("ck_claims_type")
        ),
        sa.CheckConstraint(
            "verdict IS NULL OR verdict IN "
            "('reproduced', 'partially_reproduced', 'not_reproduced', 'not_testable')",
            name=op.f("ck_claims_verdict"),
        ),
        sa.ForeignKeyConstraint(
            ["spec_id"],
            ["method_specs.id"],
            name=op.f("fk_claims_spec_id_method_specs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claims")),
        sa.UniqueConstraint("spec_id", "key", name=op.f("uq_claims_spec_id_key")),
    )

    # ------------------------------------------------------------------ tools
    op.create_table(
        "tools",
        _uuid_pk(),
        sa.Column("spec_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.Text(), server_default=sa.text("'primary'"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        _jsonb("parameter_schema", default="'{}'::jsonb"),
        _jsonb("switches", default="'{}'::jsonb"),
        _jsonb("trace_schema", default="'{}'::jsonb"),
        _created_at(),
        sa.CheckConstraint("role IN ('primary', 'shadow')", name=op.f("ck_tools_role")),
        sa.CheckConstraint("version >= 1", name=op.f("ck_tools_version_positive")),
        sa.ForeignKeyConstraint(
            ["spec_id"],
            ["method_specs.id"],
            name=op.f("fk_tools_spec_id_method_specs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tools")),
        sa.UniqueConstraint(
            "spec_id", "role", "version", name=op.f("uq_tools_spec_id_role_version")
        ),
    )

    # ------------------------------------------------------------------ verification_reports
    op.create_table(
        "verification_reports",
        _uuid_pk(),
        sa.Column("tool_id", sa.UUID(), nullable=False),
        _jsonb("layers"),
        sa.Column("confidence_label", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "confidence_label IN ('verified_against_reference', 'passes_tests_only', 'unverified')",
            name=op.f("ck_verification_reports_confidence_label"),
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 1", name=op.f("ck_verification_reports_score_range")
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"],
            ["tools.id"],
            name=op.f("fk_verification_reports_tool_id_tools"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_reports")),
    )

    # ------------------------------------------------------------------ runs
    op.create_table(
        "runs",
        _uuid_pk(),
        sa.Column("tool_id", sa.UUID(), nullable=False),
        _jsonb("parameters", default="'{}'::jsonb"),
        sa.Column("input_ref", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'queued'"), nullable=False),
        _jsonb("outputs", nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name=op.f("ck_runs_status")
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"], ["tools.id"], name=op.f("fk_runs_tool_id_tools"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
    )
    op.create_index("ix_runs_tool_id_created_at", "runs", ["tool_id", "created_at"])

    # ------------------------------------------------------------------ events
    op.create_table(
        "events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("paper_id", sa.UUID(), nullable=True),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("agent", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        _jsonb("payload"),
        sa.Column("schema_version", sa.Text(), nullable=False),
        _created_at(),
        sa.CheckConstraint("seq >= 1", name=op.f("ck_events_seq_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
        sa.UniqueConstraint("run_id", "seq", name=op.f("uq_events_run_id_seq")),
    )
    op.create_index("ix_events_paper_id", "events", ["paper_id"])

    op.create_table(
        "event_streams",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("last_seq", sa.Integer(), nullable=False),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("run_id", name=op.f("pk_event_streams")),
    )

    # ------------------------------------------------------------------ chat_messages
    op.create_table(
        "chat_messages",
        _uuid_pk(),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("paper_id", sa.UUID(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        _jsonb("citations", default="'[]'::jsonb"),
        _created_at(),
        sa.CheckConstraint(
            "role IN ('user', 'assistant', 'system', 'tool')", name=op.f("ck_chat_messages_role")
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
        "ix_chat_messages_session_id_created_at", "chat_messages", ["session_id", "created_at"]
    )

    # ------------------------------------------------------------------ model_calls
    op.create_table(
        "model_calls",
        _uuid_pk(),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_hash", sa.String(length=64), nullable=False),
        _jsonb("response", nullable=True),
        sa.Column("input_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "cost_usd",
            sa.Numeric(precision=12, scale=6),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("cached", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("paper_id", sa.UUID(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_model_calls_paper_id_papers"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_calls")),
    )
    op.create_index("ix_model_calls_model_prompt_hash", "model_calls", ["model", "prompt_hash"])
    op.create_index("ix_model_calls_run_id", "model_calls", ["run_id"])


def downgrade() -> None:
    # Reverse dependency order. Dropping a table drops its indexes and constraints too.
    # Extensions stay installed: the compose init script also creates them, and other
    # objects may depend on them.
    for table in (
        "model_calls",
        "chat_messages",
        "event_streams",
        "events",
        "runs",
        "verification_reports",
        "tools",
        "claims",
        "method_specs",
        "evidence",
        "papers",
    ):
        op.drop_table(table)
