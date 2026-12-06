"""Inference contracts (Stage 5, blueprint §12.4): event payloads and the API view of a study.

Everything here is computed by code: the posterior, the diagnostics, the validation comparison
and the decision. Rejected and not-possible inferences are shown exactly like accepted ones.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from app.contracts.common import Contract


class InferenceStatus(StrEnum):
    SCREENING = "screening"
    ROUND0 = "round0"
    ROUND1 = "round1"
    HELDOUT = "heldout"
    PREDICTIVE = "predictive"
    VALIDATING = "validating"
    DECIDED = "decided"
    FAILED = "failed"


class InferenceDecision(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    NOT_POSSIBLE = "not_possible"
    MISSPECIFIED = "misspecified"
    # The engine or the step crashed (Stage 6): shown as an engine error, never folded into
    # "not possible", which means the evidence or the budget does not allow an inference.
    ENGINE_FAILED = "engine_failed"


class Identifiability(StrEnum):
    IDENTIFIED = "identified"
    WEAK = "weakly_identified"
    NOT_IDENTIFIABLE = "not_identifiable"
    SCREENED_OUT = "not_identifiable_from_this_evidence"  # the screen kept the ledger value


class InferenceRoundPayload(Contract):
    inference_study_id: UUID
    status: InferenceStatus
    points: int = Field(ge=0)
    message: str


class InferenceDecidedPayload(Contract):
    inference_study_id: UUID
    decision: InferenceDecision
    reason: str
    created_revision_number: int | None = None


class RoleOut(Contract):
    target_id: UUID
    description: str
    kind: str
    role: str
    reason: str


class PosteriorParameterOut(Contract):
    path: str
    name: str
    prior: dict[str, Any]
    ledger_value: Any = None
    identifiability: Identifiability | None = None
    screen_index: float | None = None
    contraction: float | None = None
    # Continuous unknowns (natural scale).
    median: float | None = None
    q05: float | None = None
    q25: float | None = None
    q75: float | None = None
    q95: float | None = None
    # A categorical unknown.
    map_category: str | None = None
    category_probabilities: dict[str, float] | None = None


class ValidationChangeOut(Contract):
    target_id: UUID
    description: str
    before: str
    after: str | None
    before_d: float | None = None
    after_d: float | None = None
    after_ci_width: float | None = None
    change: str  # "improved" | "unchanged" | "worse" | "not_run"
    reason: str


class InferenceStudyOut(Contract):
    id: UUID
    revision_number: int
    status: InferenceStatus
    decision: InferenceDecision | None
    decision_reason: str | None
    method: str
    roles: list[RoleOut]
    roles_confirmed: bool
    parameters: list[PosteriorParameterOut]
    skipped: dict[str, str]
    k: int
    m: int
    k_close_to_m: bool
    n_sims: int
    fidelity: str | None
    cost_usd: Decimal
    diagnostics: dict[str, Any]
    validation: list[ValidationChangeOut]
    robustness: list[dict[str, Any]] = Field(default_factory=list)
    created_revision_number: int | None = None
    # UI overhaul (0.26.0): attempts are listed newest first with their date.
    created_at: datetime | None = None


class UnknownOut(Contract):
    path: str
    name: str
    prior: dict[str, Any]
    ledger_value: Any = None


class InferencePreviewOut(Contract):
    """What "Infer missing details" would do, before anything runs or is spent."""

    can_start: bool
    reason: str | None = None
    roles: list[RoleOut]
    unknowns: list[UnknownOut]
    skipped: dict[str, str]
    simulations: int = Field(ge=0)
    estimate_usd: Decimal = Field(ge=0)
    estimate_basis: str


class InferenceStartRequest(Contract):
    # target_id -> role; omitted: the roles assigned by code, recorded as not confirmed.
    roles: dict[UUID, Literal["calibration", "validation", "both", "display"]] | None = Field(
        default=None, max_length=500
    )
    # How much more the user approves spending on this inference: the Study's budget becomes at
    # least what it has spent plus this amount (never lowered).
    approve_additional_usd: Decimal | None = Field(default=None, ge=0, le=100)


class LedgerChangeOut(Contract):
    path: str
    before_value: Any = None
    before_label: str | None = None
    after_value: Any = None
    after_label: str | None = None


class VerdictChangeOut(Contract):
    target_id: UUID
    description: str
    before: str | None
    after: str | None
    fitted: bool = False


class RevisionDiffOut(Contract):
    number: int
    parent_number: int | None
    reason: str
    classification_before: str | None
    classification_after: str | None
    ledger: list[LedgerChangeOut]
    verdicts: list[VerdictChangeOut]
    inference_study_id: UUID | None = None
