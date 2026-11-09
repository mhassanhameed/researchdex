"""What the Study page reads: the checked understanding of a paper, and target confirmation."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, JsonValue

from app.contracts.common import Contract
from app.contracts.extraction import MethodSpec, ParameterValue, ReproducibilityProfile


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
    label: str
    evidence_ids: list[UUID]
    confidence: float | None
    inferable: bool
    alternatives: list[str]
    impact: str | None
    rationale: str | None
    default_source: str | None


class TargetOut(Contract):
    id: UUID
    kind: str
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
