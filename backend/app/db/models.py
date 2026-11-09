"""ORM models for every ResearchDex table (blueprint §15). Schema changes ship with an
Alembic migration in the same commit (`make migration m="..."`); CI fails on drift.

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
from sqlalchemy import text as sql_text  # aliased: avoids clashing with column names
from sqlalchemy.dialects.postgresql import ARRAY, DOUBLE_PRECISION, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, updated_at, uuid_pk

# BGE-small-en-v1.5 produces 384-dimensional embeddings. Changing the embedding model
# to one with a different size requires a migration (and re-embedding).
EMBEDDING_DIM: Final[int] = 384

PAPER_STATUSES: Final = ("uploaded", "ingesting", "ready", "failed")
EVIDENCE_TYPES: Final = ("text", "equation", "figure", "table", "algorithm", "caption")
PAPER_SOURCES: Final = ("upload", "arxiv")
USER_ROLES: Final = ("user", "admin")
# Blueprint §9.2 run lifecycle, plus the two ways a run can end early.
RUN_STATUSES: Final = (
    "PLANNED", "AWAITING_APPROVAL", "QUEUED", "PREPARING", "RUNNING", "COLLECTING", "DONE",
    "FAILED", "CANCELLED",
)  # fmt: skip
# The allowed transitions between these live in app/studies/states.py (Stage 1, Slice 4).
STUDY_STATUSES: Final = (
    "CREATED", "INGESTING", "EXTRACTING", "PLANNING", "GENERATING", "EXECUTING", "COMPARING",
    "DIAGNOSING", "INFERRING", "REVISING",
    "AWAITING_INPUT", "AWAITING_APPROVAL", "PAUSED",
    "CLASSIFIED", "FAILED", "BLOCKED", "CANCELLED",
)  # fmt: skip
REVISION_REASONS: Final = ("initial", "inference", "diagnosis", "user", "repair")
REVISION_STATUSES: Final = ("in_progress", "completed", "failed")
# Blueprint §4.3: every parameter has exactly one of these.
PROVENANCE_LABELS: Final = (
    "STATED", "DERIVED", "DEFAULTED", "ASSUMED", "INFERRED", "USER_CONFIRMED", "REDUCED",
)  # fmt: skip
SPEC_CREATORS: Final = ("llm", "user")
FIGURE_KINDS: Final = ("vector", "raster")
TARGET_KINDS: Final = ("scalar", "curve", "ordering", "trend", "qualitative")
TARGET_ROLES: Final = ("calibration", "validation", "both", "display")
# Blueprint §5.4 study-level classes.
CLASSIFICATIONS: Final = ("STRONG", "APPROXIMATE", "PARTIAL", "FAILED", "INCONCLUSIVE", "BLOCKED")


def one_of(column: str, values: tuple[str, ...]) -> str:
    """SQL for a CHECK constraint: `column IN ('a', 'b', ...)`."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


# --------------------------------------------------------------------------- accounts
class User(Base):
    """An account. `email` is stored lower-cased by app/auth."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint(one_of("role", USER_ROLES), name="role"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, server_default=sql_text("'user'"))
    created_at: Mapped[datetime] = created_at()


class UserSession(Base):
    """A server-side login. Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "sessions"
    __table_args__ = (Index("ix_sessions_user_id", "user_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()


class Invite(Base):
    """A single-use registration code. `created_by` is NULL for `make invite` codes."""

    __tablename__ = "invites"

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    used_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()


class AuditLog(Base):
    """Append-only record of security-relevant actions; survives deletion of the user."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_user_id", "user_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(Text)
    target: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- papers
class Paper(Base):
    """A PDF in the artifact store. `sha256` (of the bytes) makes re-uploads free."""

    __tablename__ = "papers"
    __table_args__ = (
        CheckConstraint(one_of("status", PAPER_STATUSES), name="status"),
        CheckConstraint(one_of("source", PAPER_SOURCES), name="source"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    title: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    source: Mapped[str] = mapped_column(Text, server_default=sql_text("'upload'"))
    arxiv_id: Mapped[str | None] = mapped_column(Text)
    parse_version: Mapped[str | None] = mapped_column(Text)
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
    `quote` and `verified` record what code checked against the page text (blueprint §4.1).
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
    quote: Mapped[str | None] = mapped_column(Text)
    verified: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    match_score: Mapped[float | None] = mapped_column(Float)
    data: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- studies
class Study(Base):
    """One reproduction attempt of a paper by one user; `status` is its reconciler state."""

    __tablename__ = "studies"
    __table_args__ = (
        CheckConstraint(one_of("status", STUDY_STATUSES), name="status"),
        CheckConstraint("max_revisions >= 1", name="max_revisions_positive"),
        Index("ix_studies_owner_id_created_at", "owner_id", "created_at"),
        Index("ix_studies_status_next_step_at", "status", "next_step_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # RESTRICT: a paper is shared between studies through sha256 de-duplication.
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("papers.id", ondelete="RESTRICT"))
    title: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'CREATED'"))
    profile: Mapped[dict[str, Any] | None] = mapped_column()
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql_text("2"))
    spent_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql_text("0"))
    # use_alter: studies and revisions reference each other.
    current_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "revisions.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_studies_current_revision_id_revisions",
        )
    )
    max_revisions: Mapped[int] = mapped_column(Integer, server_default=sql_text("3"))
    is_fake: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    next_step_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A worker owns a long step until this time; after it, the reconciler retries (ADR 0010).
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Revision(Base):
    """One pass of the reproduction loop. `parent_id` forms the lineage chain."""

    __tablename__ = "revisions"
    __table_args__ = (
        UniqueConstraint("study_id", "number"),
        CheckConstraint("number >= 1", name="number_positive"),
        CheckConstraint(one_of("reason", REVISION_REASONS), name="reason"),
        CheckConstraint(one_of("status", REVISION_STATUSES), name="status"),
        CheckConstraint(
            f"classification IS NULL OR {one_of('classification', CLASSIFICATIONS)}",
            name="classification",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL")
    )
    reason: Mapped[str] = mapped_column(Text, server_default=sql_text("'initial'"))
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'in_progress'"))
    classification: Mapped[str | None] = mapped_column(Text)
    reasons: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- paper understanding
class MethodSpecRecord(Base):
    """One immutable version of a Study's Method Spec. An edit creates a new version."""

    __tablename__ = "method_specs"
    __table_args__ = (
        UniqueConstraint("study_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(one_of("created_by", SPEC_CREATORS), name="created_by"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("method_specs.id", ondelete="SET NULL")
    )
    spec: Mapped[dict[str, Any]] = mapped_column()
    schema_version: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class ParameterSet(Base):
    """An immutable snapshot of the Parameter Ledger. A change creates a new snapshot."""

    __tablename__ = "parameter_sets"
    __table_args__ = (Index("ix_parameter_sets_study_id", "study_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("parameter_sets.id", ondelete="SET NULL")
    )
    created_reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class Parameter(Base):
    """One ledger entry (blueprint §4.3). `supersedes_id` links entries across snapshots."""

    __tablename__ = "parameters"
    __table_args__ = (
        UniqueConstraint("set_id", "path"),
        CheckConstraint(one_of("label", PROVENANCE_LABELS), name="label"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parameter_sets.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(Text)
    value: Mapped[Any] = mapped_column(JSONB)
    distribution: Mapped[dict[str, Any] | None] = mapped_column()
    label: Mapped[str] = mapped_column(Text)
    evidence_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), server_default=sql_text("'{}'::uuid[]")
    )
    confidence: Mapped[float | None] = mapped_column(Float)
    inferable: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    alternatives: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    impact: Mapped[str | None] = mapped_column(Text)
    rationale: Mapped[str | None] = mapped_column(Text)
    default_source: Mapped[str | None] = mapped_column(Text)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("parameters.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at()


class Figure(Base):
    """A figure found in a paper; `axes` holds its calibration."""

    __tablename__ = "figures"
    __table_args__ = (
        CheckConstraint(one_of("kind", FIGURE_KINDS), name="kind"),
        Index("ix_figures_paper_id", "paper_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    axes: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    created_at: Mapped[datetime] = created_at()


class FigureSeries(Base):
    """One digitised curve. `sigma` is the per-point uncertainty from axis calibration."""

    __tablename__ = "figure_series"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_figure_series_figure_id", "figure_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    figure_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("figures.id", ondelete="CASCADE"))
    label: Mapped[str | None] = mapped_column(Text)
    xs: Mapped[list[float]] = mapped_column(ARRAY(DOUBLE_PRECISION))
    ys: Mapped[list[float]] = mapped_column(ARRAY(DOUBLE_PRECISION))
    sigma: Mapped[list[float]] = mapped_column(ARRAY(DOUBLE_PRECISION))
    method: Mapped[str] = mapped_column(Text)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column(Integer, server_default=sql_text("1"))
    created_at: Mapped[datetime] = created_at()


class Target(Base):
    """A reported result to compare against (blueprint §4.4). `role` is set by the planner."""

    __tablename__ = "targets"
    __table_args__ = (
        CheckConstraint(one_of("kind", TARGET_KINDS), name="kind"),
        CheckConstraint(f"role IS NULL OR {one_of('role', TARGET_ROLES)}", name="role"),
        Index("ix_targets_study_id", "study_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    # Required: a target without verified evidence is dropped, never stored.
    evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    metric: Mapped[str | None] = mapped_column(Text)
    split: Mapped[str | None] = mapped_column(Text)
    observed: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    sigma: Mapped[dict[str, Any] | None] = mapped_column()
    metric_family: Mapped[str | None] = mapped_column(Text)
    primary: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    role: Mapped[str | None] = mapped_column(Text)
    testable: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("true"))
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- runs
class Run(Base):
    """One execution for a Revision. Minimal subset of §15.2; later stages add the rest."""

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(one_of("status", RUN_STATUSES), name="status"),
        Index("ix_runs_revision_id", "revision_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'PLANNED'"))
    seed: Mapped[int | None] = mapped_column(BigInteger)
    fidelity: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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


# --------------------------------------------------------------------------- model calls
class ModelCall(Base):
    """Audit row for every LLM/VLM call: powers caching, cost tracking and evaluation."""

    __tablename__ = "model_calls"
    __table_args__ = (
        Index("ix_model_calls_model_prompt_hash", "model", "prompt_hash"),
        Index("ix_model_calls_run_id", "run_id"),
        Index("ix_model_calls_study_id", "study_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    purpose: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, Any] | None] = mapped_column()
    input_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    cache_creation_input_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    cache_read_input_tokens: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql_text("0"))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    cached: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    paper_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("papers.id", ondelete="SET NULL"))
    study_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("studies.id", ondelete="SET NULL")
    )
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
