"""ORM models for every ResearchDex table (brief, Section 6) plus `event_streams`.

Ownership (who writes the rows):
    papers, evidence, method_specs, chat_messages, model_calls ......... Yousaf
    tools, verification_reports, runs ................................... Azaan
    claims ............................ Yousaf creates, Azaan adds verdicts
    events, event_streams .................... Hassan's event store (everyone emits)

Hassan owns the schema itself: any change here ships with an Alembic migration in
the same PR (`make migration m="..."`), and CI fails if models and migrations drift.

Design choices:
- Status/type columns are TEXT + CHECK constraint, not Postgres ENUM types: adding a
  value to an ENUM needs special migration handling; changing a CHECK is one line.
- Flexible, evolving structures (the spec itself, layer results, payloads) are JSONB.
  Their shape is enforced by Pydantic contracts in app/contracts, not by the DB.
- Child rows are deleted with their parent (ON DELETE CASCADE) so deleting a paper
  never leaves orphans.
- `events` has NO foreign keys: it is an append-only log that must accept writes fast
  and survive deletion of the things it describes (replay/audit).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text  # aliased: `Claim.text` is also a column name
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, updated_at, uuid_pk

# BGE-small-en-v1.5 produces 384-dimensional embeddings. Changing the embedding model
# to one with a different size requires a migration (and re-embedding).
EMBEDDING_DIM: Final[int] = 384

PAPER_STATUSES: Final = ("uploaded", "ingesting", "ready", "failed")
EVIDENCE_TYPES: Final = ("text", "equation", "figure", "table", "algorithm")
TOOL_ROLES: Final = ("primary", "shadow")
CONFIDENCE_LABELS: Final = ("verified_against_reference", "passes_tests_only", "unverified")
CLAIM_TYPES: Final = ("mathematical", "behavioural", "large_scale")
CLAIM_VERDICTS: Final = ("reproduced", "partially_reproduced", "not_reproduced", "not_testable")
RUN_STATUSES: Final = ("queued", "running", "succeeded", "failed")
CHAT_ROLES: Final = ("user", "assistant", "system", "tool")


def one_of(column: str, values: tuple[str, ...]) -> str:
    """SQL for a CHECK constraint: `column IN ('a', 'b', ...)`."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


# --------------------------------------------------------------------------- papers
class Paper(Base):
    """An uploaded PDF. `content_hash` (SHA-256 of the bytes) makes re-uploads free."""

    __tablename__ = "papers"
    __table_args__ = (CheckConstraint(one_of("status", PAPER_STATUSES), name="status"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    title: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(Text)
    file_path: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'uploaded'"))
    page_count: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


# --------------------------------------------------------------------------- evidence
class Evidence(Base):
    """One extracted piece of a paper. Everything else links back to these rows.

    `key` is the human-readable id used inside specs ("eq1", "fig2", "p4") and is
    unique within a paper. `bbox` is [x0, y0, x1, y1] in PDF points on `page`.
    """

    __tablename__ = "evidence"
    __table_args__ = (
        UniqueConstraint("paper_id", "key"),
        CheckConstraint(one_of("type", EVIDENCE_TYPES), name="type"),
        CheckConstraint("page >= 1", name="page_positive"),
        CheckConstraint(
            "bbox IS NULL OR jsonb_array_length(bbox) = 4", name="bbox_has_four_numbers"
        ),
        Index("ix_evidence_paper_id_page", "paper_id", "page"),
        # Approximate nearest-neighbour index for "search the paper by meaning".
        Index(
            "ix_evidence_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    page: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list[Any] | None] = mapped_column()
    content: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- method specs
class MethodSpecRecord(Base):
    """One version of a paper's Method Spec. Edits create a new version (never overwrite)."""

    __tablename__ = "method_specs"
    __table_args__ = (
        UniqueConstraint("paper_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("method_specs.id", ondelete="SET NULL")
    )
    spec: Mapped[dict[str, Any]] = mapped_column()
    edited_by_user: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- tools
class Tool(Base):
    """Generated code for a spec. `role` separates the Coder's and the Shadow's versions."""

    __tablename__ = "tools"
    __table_args__ = (
        UniqueConstraint("spec_id", "role", "version"),
        CheckConstraint(one_of("role", TOOL_ROLES), name="role"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    spec_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("method_specs.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(Text, server_default=sql_text("'primary'"))
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    code: Mapped[str] = mapped_column(Text)
    parameter_schema: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    switches: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    trace_schema: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- verification
class VerificationReport(Base):
    """A Fidelity Report: per-layer results, the confidence label and a 0..1 score."""

    __tablename__ = "verification_reports"
    __table_args__ = (
        CheckConstraint(one_of("confidence_label", CONFIDENCE_LABELS), name="confidence_label"),
        CheckConstraint("score >= 0 AND score <= 1", name="score_range"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tools.id", ondelete="CASCADE"))
    layers: Mapped[dict[str, Any]] = mapped_column()
    confidence_label: Mapped[str] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- claims
class Claim(Base):
    """A statement the paper makes. The verdict stays NULL until the Claims Lab tests it."""

    __tablename__ = "claims"
    __table_args__ = (
        UniqueConstraint("spec_id", "key"),
        CheckConstraint(one_of("type", CLAIM_TYPES), name="type"),
        CheckConstraint(f"verdict IS NULL OR {one_of('verdict', CLAIM_VERDICTS)}", name="verdict"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    spec_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("method_specs.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    evidence_keys: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    verdict: Mapped[str | None] = mapped_column(Text)
    experiment: Mapped[dict[str, Any] | None] = mapped_column()
    plot_data: Mapped[dict[str, Any] | None] = mapped_column()
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- runs
class Run(Base):
    """One execution of a tool with specific parameters and input."""

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(one_of("status", RUN_STATUSES), name="status"),
        Index("ix_runs_tool_id_created_at", "tool_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tools.id", ondelete="CASCADE"))
    parameters: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    input_ref: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'queued'"))
    outputs: Mapped[dict[str, Any] | None] = mapped_column()
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- events
class EventStream(Base):
    """One row per run: the last sequence number handed out. Makes `seq` gap-free."""

    __tablename__ = "event_streams"

    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    last_seq: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class EventRecord(Base):
    """Append-only event log; the source of truth for live view, replay and demo mode.

    `agent` and `type` are plain TEXT on purpose: the Pydantic contract validates them,
    so adding an event type never needs a database migration.
    """

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("run_id", "seq"),
        CheckConstraint("seq >= 1", name="seq_positive"),
        Index("ix_events_paper_id", "paper_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    seq: Mapped[int] = mapped_column(Integer)
    paper_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    agent: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column()
    schema_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- chat
class ChatMessage(Base):
    """One chat turn. `citations` points at evidence keys/pages the answer relied on."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint(one_of("role", CHAT_ROLES), name="role"),
        Index("ix_chat_messages_session_id_created_at", "session_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    paper_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- model calls
class ModelCall(Base):
    """Audit row for every LLM/VLM call: powers caching, cost tracking and evaluation."""

    __tablename__ = "model_calls"
    __table_args__ = (
        Index("ix_model_calls_model_prompt_hash", "model", "prompt_hash"),
        Index("ix_model_calls_run_id", "run_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    purpose: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, Any] | None] = mapped_column()
    input_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql_text("0"))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    cached: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    paper_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("papers.id", ondelete="SET NULL"))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
