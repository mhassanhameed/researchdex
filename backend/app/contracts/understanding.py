"""What the Study page reads: the checked understanding of a paper, and target confirmation."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, JsonValue

from app.contracts.common import Contract
from app.contracts.extraction import (
    MethodSpec,
    ParameterValue,
    ProvenanceLabel,
    ReproducibilityProfile,
    TargetKind,
)


class EvidenceOut(Contract):
    id: UUID
    kind: str
    page: int
    bbox: list[float] | None
    rects: list[list[float]]
    text: str
    verified: bool


class ParameterOut(Contract):
    id: UUID
    path: str
    value: ParameterValue
    label: ProvenanceLabel
    evidence_ids: list[UUID]
    confidence: float | None
    inferable: bool
    alternatives: list[str]
    impact: str | None
    rationale: str | None
    default_source: str | None


class TargetOut(Contract):
    id: UUID
    kind: TargetKind
    description: str
    metric: str | None
    split: str | None
    observed: dict[str, JsonValue]
    sigma: dict[str, JsonValue] | None
    primary: bool
    testable: bool
    role: str | None
    evidence_id: UUID
    confirmed_at: datetime | None
    # Stage 6: "user" when the owner added it from the paper; Stage 7: "operator" when an
    # automation agent did so on the owner's account.
    origin: str = "extracted"
    confirmed_actor: str | None = Field(
        default=None,
        description="The operator that confirmed it on the owner's account; null: the owner.",
    )


class SeriesOut(Contract):
    id: UUID
    label: str | None
    xs: list[float]
    ys: list[float]
    sigma: list[float]
    method: str
    confirmed: bool


class FigureOut(Contract):
    id: UUID
    evidence_id: UUID
    reference: str | None
    kind: str
    y_scale: str
    series: list[SeriesOut]


class ExtractionInfo(Contract):
    """Where the extraction came from. `reused` answers must be labelled as such in the UI."""

    model: str
    recorded_at: datetime
    reused: bool
    rejected_quotes: int
    dropped_targets: list[str]
    conflicts: list[str]
    warnings: list[str]


class StudyUnderstanding(Contract):
    """Empty until extraction has finished."""

    profile: ReproducibilityProfile | None
    extraction: ExtractionInfo | None
    method_spec: MethodSpec | None
    parameters: list[ParameterOut]
    targets: list[TargetOut]
    evidence: list[EvidenceOut]
    figures: list[FigureOut]


class ConfirmTargetsRequest(Contract):
    target_ids: Annotated[list[UUID], Field(min_length=1, max_length=500)]


class AddTargetRequest(Contract):
    """A scalar result the owner adds from the paper (Stage 6). Code checks it exactly as it
    checks the Extractor's targets: the quote must be on the page and contain the value."""

    description: Annotated[str, Field(min_length=3, max_length=300)]
    metric: Annotated[str, Field(min_length=1, max_length=100)]
    split: Annotated[str, Field(max_length=50)] = "test"
    value: Annotated[str, Field(min_length=1, max_length=40)]
    uncertainty: Annotated[str, Field(max_length=40)] = ""
    page: Annotated[int, Field(ge=1, le=2000)]
    quote: Annotated[str, Field(min_length=8, max_length=600)]
    primary: bool = True


class AddDeviationRequest(Contract):
    """Stage 7: a way the reproduction knowingly differs from the paper, recorded as ASSUMED with
    its reason (e.g. CC4: batch-norm statistics over one GPU, where the paper used two). Never
    STATED, never quoted: it is a decision about the reproduction, not a fact from the paper."""

    path: Annotated[str, Field(pattern=r"^deviation\.[a-z0-9_]+(\.[a-z0-9_]+)*$", max_length=120)]
    value: Annotated[str, Field(min_length=1, max_length=120)]
    rationale: Annotated[str, Field(min_length=20, max_length=600)]


class AddParameterRequest(Contract):
    """A ledger value the owner adds from the paper (Stage 6). Accepted only as STATED: code
    checks the quote on its page and the value in the quote, as for the Extractor's values."""

    path: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$", max_length=120)]
    value: Annotated[str, Field(min_length=1, max_length=120)]
    page: Annotated[int, Field(ge=1, le=2000)]
    quote: Annotated[str, Field(min_length=8, max_length=600)]
