"""What the Extractor proposes, and what code accepts after checking it (blueprint §4).

`Proposed*` models are the schema sent to the model. They carry no numeric bounds, which
Structured Outputs cannot express, and they are never stored as they are. Code verifies every
quote and builds the validated models below them.

They use plain strings where a value may be absent, with "" meaning "not given": every nullable
or union field makes the compiled schema larger, and the API refuses one that is too large.

`ProposedLabel` is deliberately narrower than `ProvenanceLabel`: a model can never claim that a
value was DERIVED, INFERRED, USER_CONFIRMED or REDUCED.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from app.contracts.common import Contract


class ProvenanceLabel(StrEnum):
    STATED = "STATED"
    DERIVED = "DERIVED"
    DEFAULTED = "DEFAULTED"
    ASSUMED = "ASSUMED"
    INFERRED = "INFERRED"
    USER_CONFIRMED = "USER_CONFIRMED"
    REDUCED = "REDUCED"


class PaperClass(StrEnum):
    ML_TRAINING = "ml_training"
    ML_FINETUNE = "ml_finetune"
    ML_INFERENCE_EVAL = "ml_inference_eval"
    RL = "rl"
    CLASSICAL_ML = "classical_ml"
    ALGORITHMIC = "algorithmic"
    SCIENTIFIC_SIMULATION = "scientific_simulation"
    STATISTICAL_ANALYSIS = "statistical_analysis"
    THEORY_ONLY = "theory_only"
    NON_COMPUTATIONAL = "non_computational"


class ComputeClass(StrEnum):
    C0 = "C0"
    C1 = "C1"
    C2 = "C2"
    C3 = "C3"
    C4 = "C4"


class DataAvailability(StrEnum):
    PUBLIC_AUTO = "public_auto"
    PUBLIC_MANUAL = "public_manual"
    PRIVATE = "private"
    NONE_NEEDED = "none_needed"


class Framework(StrEnum):
    PYTORCH = "pytorch"
    JAX = "jax"
    TENSORFLOW = "tensorflow"
    NUMPY_SCIPY = "numpy_scipy"
    SKLEARN = "sklearn"
    OTHER = "other"


class TargetKind(StrEnum):
    SCALAR = "scalar"
    CURVE = "curve"
    ORDERING = "ordering"
    TREND = "trend"
    QUALITATIVE = "qualitative"


type ParameterValue = str | float | bool | None
type ProposedLabel = Literal["STATED", "DEFAULTED", "ASSUMED"]
type Impact = Literal["low", "medium", "high"]


# ---------------------------------------------------------------------- proposals
class ProposedEvidence(Contract):
    quote: str = Field(description="Copied word for word from the paper, one passage.")
    page: int = Field(description="1-based PDF page the quote is on.")


class ProposedProfile(Contract):
    paper_class: PaperClass
    compute_class: ComputeClass
    data_availability: DataAvailability
    code_availability: str = Field(description="Official repository URL, or empty if none.")
    framework: Framework
    evidence: list[ProposedEvidence]


class ProposedSpecItem(Contract):
    text: str
    evidence: list[ProposedEvidence]


class ProposedMethodSpec(Contract):
    objective: ProposedSpecItem
    datasets: list[ProposedSpecItem]
    model: ProposedSpecItem
    objective_fn: ProposedSpecItem
    optimization: ProposedSpecItem
    initialization: ProposedSpecItem = Field(description="Empty text if the paper is silent.")
    evaluation: ProposedSpecItem
    experiments: list[ProposedSpecItem]
    environment: ProposedSpecItem = Field(description="Empty text if the paper is silent.")


class ProposedParameter(Contract):
    path: str = Field(description="Dotted name, for example optimization.learning_rate.")
    value: str = Field(description="The value as written, or empty if the paper gives none.")
    label: ProposedLabel
    evidence: list[ProposedEvidence] = Field(description="Required for STATED.")
    default_source: str = Field(description="The framework or paper, for DEFAULTED; else empty.")
    confidence: float = Field(description="From 0 to 1.")
    inferable: bool = Field(description="Could a run constrain this value if it is unknown?")
    alternatives: list[str]
    impact: Impact
    rationale: str


class ProposedTarget(Contract):
    kind: TargetKind
    description: str
    metric: str
    split: str
    value: str = Field(description="The reported number, for a scalar; else empty.")
    uncertainty: str = Field(description="The reported +/- value; empty if none.")
    figure_ref: str = Field(description="For example Figure 2, for a curve; else empty.")
    primary: bool = Field(description="Is this one of the paper's headline claims?")
    testable: bool
    evidence: list[ProposedEvidence]


class ExtractionProposal(Contract):
    profile: ProposedProfile
    method_spec: ProposedMethodSpec
    parameters: list[ProposedParameter]
    targets: list[ProposedTarget]


# ---------------------------------------------------------------------- validated
class SpecItem(Contract):
    text: str
    evidence_ids: tuple[UUID, ...]
    verified: bool = Field(description="At least one quote was found on its cited page.")


class MethodSpec(Contract):
    objective: SpecItem
    datasets: tuple[SpecItem, ...]
    model: SpecItem
    objective_fn: SpecItem
    optimization: SpecItem
    initialization: SpecItem | None
    evaluation: SpecItem
    experiments: tuple[SpecItem, ...]
    environment: SpecItem | None


class ReproducibilityProfile(Contract):
    paper_class: PaperClass
    compute_class: ComputeClass
    data_availability: DataAvailability
    code_availability: str | None
    framework: Framework
    evidence_ids: tuple[UUID, ...]
    # Datasets of this paper that are prepared here (registry names), decided by code. They are
    # available to a run whatever `data_availability` says about the paper's data as a whole.
    prepared_datasets: tuple[str, ...] = ()


class LedgerEntry(Contract):
    path: str = Field(min_length=1)
    value: ParameterValue
    label: ProvenanceLabel
    evidence_ids: tuple[UUID, ...]
    confidence: float | None = Field(ge=0, le=1)
    inferable: bool
    alternatives: tuple[str, ...]
    impact: Impact | None
    rationale: str | None
    default_source: str | None = None

    @model_validator(mode="after")
    def _stated_has_evidence(self) -> LedgerEntry:
        if self.label is ProvenanceLabel.STATED and not self.evidence_ids:
            raise ValueError("a STATED entry needs verified evidence")
        return self


class VerifiedQuote(Contract):
    """A quote code found on its cited page. The id is stable for a paper, page and text."""

    id: UUID
    page: int = Field(ge=1)
    quote: str
    score: float
    bbox: tuple[float, float, float, float]
    rects: tuple[tuple[float, float, float, float], ...]


class RejectedQuote(Contract):
    page: int
    quote: str
    reason: str
    used_by: str


class ExtractedTarget(Contract):
    kind: TargetKind
    description: str
    metric: str | None
    split: str | None
    observed: dict[str, JsonValue]
    sigma: dict[str, JsonValue] | None
    primary: bool
    testable: bool
    evidence_id: UUID


class CheckedExtraction(Contract):
    """Everything that survived code's checks, and an account of what did not."""

    profile: ReproducibilityProfile
    method_spec: MethodSpec
    ledger: tuple[LedgerEntry, ...]
    targets: tuple[ExtractedTarget, ...]
    evidence: tuple[VerifiedQuote, ...]
    rejected_quotes: tuple[RejectedQuote, ...]
    dropped_targets: tuple[str, ...]
    conflicts: tuple[str, ...]
    warnings: tuple[str, ...]
