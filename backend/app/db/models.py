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
    "PAUSED", "FAILED", "CANCELLED",
)  # fmt: skip
RUN_PURPOSES: Final = ("reproduce", "simulate", "validate", "sweep", "smoke", "pilot", "lab")
FIDELITIES: Final = ("L0", "L1", "L2", "L3")
# How a run failed (blueprint §13); decides retries and what the UI says.
FAILURE_CLASSES: Final = (
    "oom", "timeout", "crash", "telemetry_invalid", "environment", "infra", "preempted",
    "cancelled", "config_invalid", "bundle_invalid",
)  # fmt: skip
COMPUTE_BACKENDS: Final = ("fake", "docker", "modal")
ENVIRONMENT_STATUSES: Final = ("resolved", "needs_approval", "built", "failed")
L0_STATUSES: Final = ("pending", "passed", "failed")
APPROVAL_STATES: Final = ("not_needed", "pending", "approved", "denied")
# "estimated_from_rates": requested resources x wall time x dated published rates (Modal).
COST_BASES: Final = ("none", "estimated_from_rates", "reused")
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
VERDICT_OUTCOMES: Final = (
    "equivalent_strict",
    "equivalent_approximate",
    "not_equivalent",
    "undetermined",
    "confirmed",
    "contradicted",
    "partial",
    "not_testable",
)
CLASSIFICATIONS: Final = ("STRONG", "APPROXIMATE", "PARTIAL", "FAILED", "INCONCLUSIVE", "BLOCKED")
# Stage 5: an inference study's phases (blueprint §12.3) and its decision.
INFERENCE_STATUSES: Final = (
    "screening", "round0", "round1", "heldout", "predictive", "validating", "decided", "failed",
)  # fmt: skip
INFERENCE_DECISIONS: Final = (
    "accepted", "rejected", "not_possible", "misspecified", "engine_failed",
)  # fmt: skip


# Stage 6: who put a target or a ledger value there (the owner's additions are checked by code).
# "operator": added by an agent operating the owner's account (automation), never a person's
# confirmation (Stage 7, U-S6-5 decision).
ORIGINS: Final = ("extracted", "user", "operator")
ADDED_ORIGINS: Final = ("user", "operator")  # added from the paper on the owner's account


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
    # NULL for an account made with "Continue with Google" (ADR 0017): password login fails.
    password_hash: Mapped[str | None] = mapped_column(Text)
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
    # How this session signed in: "password" or "google" (ADR 0017; shown in the account menu).
    method: Mapped[str] = mapped_column(Text, server_default=sql_text("'password'"))
    created_at: Mapped[datetime] = created_at()


class UserIdentity(Base):
    """An external sign-in linked to an account (ADR 0017). Identified by the provider's
    subject (`sub`), never by email alone."""

    __tablename__ = "user_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject"),
        CheckConstraint("provider IN ('google')", name="provider"),
        Index("ix_user_identities_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    provider: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(Text)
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


class SystemFlag(Base):
    """Operator switches for the whole deployment (Stage 7), e.g. `compute_paused`.

    The current value only; every change is also written to `audit_log`.
    """

    __tablename__ = "system_flags"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = updated_at()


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
    # Stage 3: the scope the user approved for runs (part of the Coder's recorded opening), the
    # declared probe point for simulator checks, and whether every planned run has finished.
    run_scope: Mapped[str | None] = mapped_column(Text)
    simulate_probe: Mapped[dict[str, Any] | None] = mapped_column()
    execution_complete: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    # Stage 7 (U-S6-17): a declared post-pilot stop gate {full_runs_max_usd, stage_reserve_usd}.
    # When set, full runs never start before an approval that code refuses if the gate fails.
    stop_gate: Mapped[dict[str, Any] | None] = mapped_column()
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
    # UI round 2: the owner asked for this Study to be deleted while work was still open. From
    # then on it is a 404 for everyone; the worker stops its runs and then removes it.
    delete_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class DeletedStudy(Base):
    """What remains of a deleted Study: who owned it and when it was created and deleted.

    No title and no content. It keeps the new-Study quota honest: deleting a Study must never
    give its owner another one within the same 24 hours."""

    __tablename__ = "deleted_studies"
    __table_args__ = (Index("ix_deleted_studies_owner_id_created_at", "owner_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # the Study's id
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # of the Study
    deleted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()")
    )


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
        CheckConstraint(
            f"scoped_classification IS NULL OR {one_of('scoped_classification', CLASSIFICATIONS)}",
            name="scoped_classification",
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
    # Stage 7 (verdict policy 1.3): the class within a scope approved before any result, with the
    # excluded targets. NULL when no scope applies. `classification` stays the whole-paper class.
    scoped_classification: Mapped[str | None] = mapped_column(Text)
    scoped_reasons: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    scope_excluded: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    # What this revision runs (§15.2). Set by PLANNING and GENERATING.
    spec_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("method_specs.id", ondelete="SET NULL")
    )
    parameter_set_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("parameter_sets.id", ondelete="SET NULL")
    )
    implementation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("implementations.id", ondelete="SET NULL", use_alter=True)
    )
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
        CheckConstraint(one_of("origin", ORIGINS), name="origin"),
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
    origin: Mapped[str] = mapped_column(Text, server_default=sql_text("'extracted'"))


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
        CheckConstraint(one_of("origin", ORIGINS), name="origin"),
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
    # Stage 6: "extracted" (the Extractor proposed it) or "user" (the owner added it from the
    # paper; the same code checks verified its quote and value). Never "model-free" evidence.
    origin: Mapped[str] = mapped_column(Text, server_default=sql_text("'extracted'"))
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stage 7: who confirmed on the owner's account: NULL for the owner in person, else the
    # operator's name (a script or agent id). An operator's confirmation is never the user's.
    confirmed_actor: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- execution
class Environment(Base):
    """A resolved, wheels-only package set on a base image (blueprint §9.5). Content-addressed."""

    __tablename__ = "environments"
    __table_args__ = (CheckConstraint(one_of("status", ENVIRONMENT_STATUSES), name="status"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    lock_hash: Mapped[str] = mapped_column(Text, unique=True)
    base_image: Mapped[str] = mapped_column(Text)
    image_ref: Mapped[str | None] = mapped_column(Text)
    image_digest: Mapped[str | None] = mapped_column(Text)
    requirements: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    # `uv pip freeze` output as [{name, version}], recorded by trusted code at build time.
    packages: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    # Requirements outside the base lock and allowlist: [{name, version, source, reason}].
    needs_approval: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    status: Mapped[str] = mapped_column(Text)
    resolver_output: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class Implementation(Base):
    """A generated (or adapted) experiment bundle, stored in the artifact store."""

    __tablename__ = "implementations"
    __table_args__ = (
        CheckConstraint(one_of("l0_status", L0_STATUSES), name="l0_status"),
        CheckConstraint("origin IN ('generated', 'repository')", name="origin"),
        Index("ix_implementations_study_id", "study_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    content_hash: Mapped[str] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(Text)
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("environments.id", ondelete="SET NULL")
    )
    origin: Mapped[str] = mapped_column(Text, server_default=sql_text("'generated'"))
    # Model, recording hash, turns, cost: how it was produced.
    generator: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    files: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    config_schema: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    l0_status: Mapped[str] = mapped_column(Text, server_default=sql_text("'pending'"))
    experiments: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    repair_rounds: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class ExperimentPlan(Base):
    """Runs x fidelity x seeds with estimated cost, and its approval (blueprint §8 Planner)."""

    __tablename__ = "experiment_plans"
    __table_args__ = (
        CheckConstraint(one_of("approval_state", APPROVAL_STATES), name="approval_state"),
        Index("ix_experiment_plans_revision_id", "revision_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    entries: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    # Experiments or targets left out, each with its reason.
    not_run: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    est_cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql_text("0"))
    approval_state: Mapped[str] = mapped_column(Text, server_default=sql_text("'not_needed'"))
    approval_reasons: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    # Stage 7: the post-pilot stop gate of a Study that declares one: {state: pending|passed,
    # checked_at, full_runs_usd, stage_usd, reason}. Full runs start only once it is "passed".
    stop_gate_state: Mapped[dict[str, Any] | None] = mapped_column()
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set for an inference study's simulation and validation plans (Stage 5); NULL for the
    # revision's own reproduction plan.
    # Stage 7 (F22): an exploratory Lab plan. Never the Study's plan, never compared.
    lab: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    inference_study_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("inference_studies.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = created_at()


class Run(Base):
    """One execution (blueprint §9.4). Every field of the run record lives here."""

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(one_of("status", RUN_STATUSES), name="status"),
        CheckConstraint(one_of("purpose", RUN_PURPOSES), name="purpose"),
        CheckConstraint(f"fidelity IS NULL OR {one_of('fidelity', FIDELITIES)}", name="fidelity"),
        CheckConstraint(
            f"failure_class IS NULL OR {one_of('failure_class', FAILURE_CLASSES)}",
            name="failure_class",
        ),
        CheckConstraint(
            f"backend IS NULL OR {one_of('backend', COMPUTE_BACKENDS)}", name="backend"
        ),
        CheckConstraint(one_of("cost_basis", COST_BASES), name="cost_basis"),
        CheckConstraint("segment >= 0", name="segment"),
        Index("ix_runs_revision_id", "revision_id"),
        Index("ix_runs_cache_key", "cache_key"),
        Index("ix_runs_plan_id", "plan_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    study_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("studies.id", ondelete="CASCADE"), index=True
    )
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("experiment_plans.id", ondelete="CASCADE")
    )
    entry_key: Mapped[str | None] = mapped_column(Text)  # the plan entry this run executes
    inference_study_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("inference_studies.id", ondelete="CASCADE"), index=True
    )
    implementation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("implementations.id", ondelete="SET NULL")
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("environments.id", ondelete="SET NULL")
    )
    purpose: Mapped[str] = mapped_column(Text, server_default=sql_text("'reproduce'"))
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'PLANNED'"))
    # Identity and lineage (§9.4, §9.6).
    cache_key: Mapped[str | None] = mapped_column(Text)
    reused_from_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL")
    )
    # The source run's id, end time, hardware and backend, written when the source run is
    # deleted with its Study (UI round 2): a reused result keeps saying where it came from.
    reuse_origin: Mapped[dict[str, Any] | None] = mapped_column()
    # Configuration.
    seed: Mapped[int | None] = mapped_column(BigInteger)
    fidelity: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    config_diff: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    manifest: Mapped[dict[str, Any] | None] = mapped_column()
    comparable: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    comparable_reason: Mapped[str | None] = mapped_column(Text)
    # Execution: hardware from the trusted side; anything the sandbox said, kept apart.
    backend: Mapped[str | None] = mapped_column(Text)
    hardware: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    hardware_reported: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql_text("'{}'::jsonb")
    )
    limits: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    image_digest: Mapped[str | None] = mapped_column(Text)
    dataset_checksums: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql_text("'{}'::jsonb")
    )
    sandbox_ref: Mapped[str | None] = mapped_column(Text)
    failure_class: Mapped[str | None] = mapped_column(Text)
    failure_detail: Mapped[str | None] = mapped_column(Text)
    exit_code: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    wall_s: Mapped[float | None] = mapped_column(Float)
    est_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql_text("0"))
    cost_basis: Mapped[str] = mapped_column(Text, server_default=sql_text("'none'"))
    # Outputs: logs in object storage (size-capped), the stdout position already parsed.
    log_object_key: Mapped[str | None] = mapped_column(Text)
    log_bytes: Mapped[int] = mapped_column(BigInteger, server_default=sql_text("0"))
    log_truncated: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    output_offset: Mapped[int] = mapped_column(BigInteger, server_default=sql_text("0"))
    metric_points: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    # Stage 6: segmented runs. A run that is preempted or reaches its sandbox's time limit
    # resumes in a new sandbox from its last checkpoint; each segment is charged on its own.
    segment: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    segment_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # [{segment, ended, wall_s, cost_usd, checkpoint}] for the segments before the current one.
    segments: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    # The last checkpoint copied out of the sandbox: {n, key, bytes, series: {name|split: len}}.
    # The bytes are never unpickled outside a sandbox of this run.
    checkpoint: Mapped[dict[str, Any] | None] = mapped_column()
    # Progress lines timed by the control plane's clock: {total, first: {done, at}, last: ...}.
    progress: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    # Consecutive infrastructure errors while handling this run; at the limit only it fails.
    infra_errors: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    telemetry_rejected: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    artifacts_truncated: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    # Polling (a run is never awaited inside a worker, §9.1).
    next_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = created_at()


class MetricSeries(Base):
    """One metric of one run on one split, as parallel float arrays."""

    __tablename__ = "metric_series"

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(Text, primary_key=True)
    split: Mapped[str] = mapped_column(Text, primary_key=True)
    steps: Mapped[list[float]] = mapped_column(
        ARRAY(DOUBLE_PRECISION), server_default=sql_text("'{}'")
    )
    # NaN and infinities are stored as such: they are evidence (divergence), not noise.
    values: Mapped[list[float]] = mapped_column(
        ARRAY(DOUBLE_PRECISION), server_default=sql_text("'{}'")
    )


class RunArtifact(Base):
    """A file a run produced, copied out of /work by the trusted collector."""

    __tablename__ = "artifacts"
    __table_args__ = (Index("ix_artifacts_run_id", "run_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text, server_default=sql_text("'file'"))
    name: Mapped[str] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text)
    bytes: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at()


class ComputeLedgerEntry(Base):
    """Money spent on compute, one row per run (blueprint §10.4)."""

    __tablename__ = "compute_ledger"
    __table_args__ = (
        CheckConstraint(one_of("provider", COMPUTE_BACKENDS), name="provider"),
        Index("ix_compute_ledger_study_id", "study_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("studies.id", ondelete="SET NULL")
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    # Set when the row's Study is deleted (study_id becomes NULL): the spend still counts
    # against this owner's daily quota. NULL while the Study exists (the owner is the Study's).
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    provider: Mapped[str] = mapped_column(Text)
    usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    basis: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- comparison (Stage 4)
class Verdict(Base):
    """One target's verdict for one revision (blueprint §5.2). Never updated; replaced only by
    `Comparison.rejudge`, which keeps the old rows in the audit log."""

    __tablename__ = "verdicts"
    __table_args__ = (
        UniqueConstraint("revision_id", "target_id"),
        CheckConstraint(one_of("outcome", VERDICT_OUTCOMES), name="outcome"),
        Index("ix_verdicts_revision_id", "revision_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    target_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("targets.id", ondelete="CASCADE"))
    outcome: Mapped[str] = mapped_column(Text)
    primary: Mapped[bool] = mapped_column(Boolean)
    reason: Mapped[str] = mapped_column(Text)
    # The numbers that decided it: d, CI, margins, n, sigma source, p for orderings, ...
    stats: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    run_ids: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    experiments: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    notes: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    fidelity: Mapped[str | None] = mapped_column(Text)
    fitted: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    policy_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class Diagnosis(Base):
    """Diagnosis v1 for one revision: code-checked hypotheses with their runs."""

    __tablename__ = "diagnoses"

    id: Mapped[uuid.UUID] = uuid_pk()
    revision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("revisions.id", ondelete="CASCADE"), unique=True
    )
    hypotheses: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    created_at: Mapped[datetime] = created_at()


class InferenceStudy(Base):
    """One inference of a revision's unstated parameters (blueprint §12, §15). Kept when rejected.

    `revision_id` is the revision whose unknowns are inferred; `created_revision_id` is the
    Revision n+1 an accepted inference created. Roles are frozen here before any simulation.
    """

    __tablename__ = "inference_studies"
    __table_args__ = (
        CheckConstraint(one_of("status", INFERENCE_STATUSES), name="status"),
        CheckConstraint(
            f"decision IS NULL OR {one_of('decision', INFERENCE_DECISIONS)}", name="decision"
        ),
        Index("ix_inference_studies_study_id", "study_id"),
        # At most one inference per Study is still running (two taps cannot start two).
        Index(
            "uq_inference_studies_one_open",
            "study_id",
            unique=True,
            postgresql_where=sql_text("status NOT IN ('decided', 'failed')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("revisions.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'screening'"))
    method: Mapped[str] = mapped_column(Text)
    # [{path, name, prior}] and {path: why not inferred}.
    parameters: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    skipped: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    priors: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    # {target_id: {role, reason}}; who confirmed them (NULL: assigned by code, not confirmed).
    roles: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    roles_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    calibration_target_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), server_default=sql_text("'{}'::uuid[]")
    )
    validation_target_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), server_default=sql_text("'{}'::uuid[]")
    )
    # Every simulated point: {id, round, theta (unconstrained), values (run values)}.
    points: Mapped[list[Any]] = mapped_column(server_default=sql_text("'[]'::jsonb"))
    n_sims: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    fidelity: Mapped[str | None] = mapped_column(Text)
    k: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    m: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    screen: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    # Security L-3: the experiments every simulation runs, frozen at start (the ones priced and
    # approved). NULL only for inferences started before this column existed.
    base_entries: Mapped[list[Any] | None] = mapped_column(nullable=True)
    posterior: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    diagnostics: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    validation: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    decision: Mapped[str | None] = mapped_column(Text)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    created_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL")
    )
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql_text("0"))
    created_at: Mapped[datetime] = created_at()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Report(Base):
    """A frozen snapshot of a classified revision. A share link reads only this snapshot."""

    __tablename__ = "reports"
    __table_args__ = (Index("ix_reports_study_id", "study_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    revision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("revisions.id", ondelete="CASCADE"), unique=True
    )
    snapshot: Mapped[dict[str, Any]] = mapped_column()
    # SHA-256 of the share token; the token itself is shown once and never stored.
    share_token_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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
    # Set when the row's Study is deleted (see ComputeLedgerEntry.owner_id).
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


# --------------------------------------------------------------------------- paper overview (UI)
OVERVIEW_STATUSES: Final = ("pending", "ready", "failed")
QUESTION_STATUSES: Final = ("pending", "answered", "failed")


class PaperOverview(Base):
    """The plain-language overview of a paper, checked by code (UI overhaul Phase 4).

    One per paper: generated once after extraction (or when an older Study asks for it), stored
    checked, never regenerated on page load. `content` is a `PaperOverviewContent` contract."""

    __tablename__ = "paper_overviews"
    __table_args__ = (
        UniqueConstraint("paper_id"),
        CheckConstraint(one_of("status", OVERVIEW_STATUSES), name="status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    # The Study whose budget pays for it (the first to need it).
    study_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("studies.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'pending'"))
    content: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    model: Mapped[str | None] = mapped_column(Text)
    failure: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PaperQuestion(Base):
    """A question about a paper and its checked answer (UI overhaul Phase 4). The API records it
    pending; the worker answers it (the API process never calls a model provider)."""

    __tablename__ = "paper_questions"
    __table_args__ = (
        CheckConstraint(one_of("status", QUESTION_STATUSES), name="status"),
        Index("ix_paper_questions_study_id", "study_id"),
        Index("ix_paper_questions_status", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'pending'"))
    # A `QuestionAnswerContent` contract once answered.
    answer: Mapped[dict[str, Any]] = mapped_column(server_default=sql_text("'{}'::jsonb"))
    failure: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
