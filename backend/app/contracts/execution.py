"""Execution contracts (blueprint §3.4, §9): telemetry, plans, run records and their events.

Telemetry records are parsed from untrusted sandbox stdout, so they are strict: unknown fields,
unknown kinds and oversized text are rejected, never coerced.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field

from app.contracts.common import Contract

MAX_TELEMETRY_TEXT = 2000
MAX_TRACEBACK = 4000
NAME = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:/\-]+$")]


class Fidelity(StrEnum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


class RunPurpose(StrEnum):
    REPRODUCE = "reproduce"
    SIMULATE = "simulate"
    VALIDATE = "validate"
    SWEEP = "sweep"
    SMOKE = "smoke"
    PILOT = "pilot"
    LAB = "lab"  # Stage 7 (F22): exploratory, never compared with the paper


class RunStatus(StrEnum):
    PLANNED = "PLANNED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    QUEUED = "QUEUED"
    PREPARING = "PREPARING"
    RUNNING = "RUNNING"
    COLLECTING = "COLLECTING"
    DONE = "DONE"
    PAUSED = "PAUSED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class FailureClass(StrEnum):
    OOM = "oom"
    TIMEOUT = "timeout"
    CRASH = "crash"
    TELEMETRY_INVALID = "telemetry_invalid"
    ENVIRONMENT = "environment"
    INFRA = "infra"
    PREEMPTED = "preempted"
    CANCELLED = "cancelled"
    CONFIG_INVALID = "config_invalid"
    BUNDLE_INVALID = "bundle_invalid"


class ComputeBackendName(StrEnum):
    FAKE = "fake"
    DOCKER = "docker"
    MODAL = "modal"


class CostBasis(StrEnum):
    NONE = "none"
    ESTIMATED_FROM_RATES = "estimated_from_rates"
    REUSED = "reused"


# ---------------------------------------------------------------- telemetry (@@rdx lines)
class _Telemetry(Contract):
    v: Literal[1]
    t: float = Field(ge=0)


class StartRecord(_Telemetry):
    kind: Literal["start"]
    harness: str = Field(max_length=32)
    seed: int
    seeded: list[str] = Field(max_length=8)
    fidelity: Fidelity
    device: str = Field(max_length=32)


class MetricRecord(_Telemetry):
    kind: Literal["metric"]
    name: NAME
    value: float | None
    nonfinite: Literal["nan", "inf", "-inf"] | None = None
    step: int = Field(ge=0, le=10**12)
    split: NAME


class HealthRecord(_Telemetry):
    kind: Literal["health"]
    issue: Literal["nonfinite_loss"]
    name: NAME
    step: int = Field(ge=0)


class ArtifactRecord(_Telemetry):
    kind: Literal["artifact"]
    name: str = Field(max_length=255)
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class CheckpointRecord(_Telemetry):
    kind: Literal["checkpoint"]
    bytes: int = Field(ge=0)
    n: int | None = Field(default=None, ge=1, le=10**6)  # harness >= 0.2.0: ckpt-<n>.pkl


class RestoredRecord(_Telemetry):
    """The run resumed from checkpoint n (a new segment)."""

    kind: Literal["restored"]
    n: int = Field(ge=1, le=10**6)


class ProgressRecord(_Telemetry):
    """done of total units (epochs, iterations). Timed by the control plane's own clock."""

    kind: Literal["progress"]
    done: int = Field(ge=0, le=10**9)
    total: int = Field(gt=0, le=10**9)


class EndRecord(_Telemetry):
    kind: Literal["end"]
    status: Literal["ok", "stopped"]
    metrics: int = Field(ge=0)
    wall_s: float = Field(ge=0)


class ErrorRecord(_Telemetry):
    kind: Literal["error"]
    stage: Literal["run_config", "load", "config", "run"]
    type: str = Field(max_length=200)
    message: str = Field(max_length=MAX_TELEMETRY_TEXT)
    traceback: str | None = Field(default=None, max_length=MAX_TRACEBACK)


TelemetryRecord = Annotated[
    StartRecord
    | MetricRecord
    | HealthRecord
    | ArtifactRecord
    | CheckpointRecord
    | RestoredRecord
    | ProgressRecord
    | EndRecord
    | ErrorRecord,
    Field(discriminator="kind"),
]


# ---------------------------------------------------------------- plans
class Hardware(Contract):
    cpu: float = Field(gt=0, le=64)
    memory_mb: int = Field(gt=0, le=262_144)
    gpu: str | None = None


class Reduction(Contract):
    """One value an L2 run changes from the paper, and why (blueprint §9.3)."""

    path: str
    paper_value: Any
    run_value: Any
    factor: float = Field(gt=0, le=1)
    why: str = Field(max_length=300)


class ReductionManifest(Contract):
    """What an L2 run reduces. Its absolute values are projections, never verdicts."""

    reductions: list[Reduction] = Field(min_length=1)
    reason: str = Field(max_length=500)
    comparable_to_paper: Literal[False] = False


class PlanEntry(Contract):
    """One experiment configuration at one fidelity, run once per seed."""

    key: str = Field(max_length=120)
    experiment: str = Field(max_length=200)
    params: dict[str, Any]
    fidelity: Fidelity
    purpose: RunPurpose
    seeds: list[int] = Field(min_length=1, max_length=50)
    hardware: Hardware
    timeout_s: int = Field(gt=0)
    est_seconds_per_run: float = Field(ge=0)
    est_cost_usd: Decimal = Field(ge=0)
    target_ids: list[UUID] = Field(default_factory=list)
    config_diff: list[ConfigDiff] = Field(default_factory=list)
    needs_approval: list[str] = Field(default_factory=list)
    # Stage 6: how the L1 pilots measured this entry's cost (written by code after the pilots).
    pilot_note: str | None = Field(default=None, max_length=1000)
    # Stage 6: an L2 entry's declared reductions (None for every other fidelity).
    manifest: ReductionManifest | None = None


class ConfigDiff(Contract):
    """How a resolved run value differs from the ledger (no label is ever upgraded)."""

    path: str
    ledger_value: Any
    ledger_label: str
    run_value: Any
    reason: str
    # The label the run value carries: STATED (one listed value), ASSUMED, DEFAULTED,
    # USER_CONFIRMED, or SIMULATE_PROBE (a simulator check's input, never a result).
    run_label: str = "ASSUMED"
    inferable: bool = False
    # The run is set up differently from the paper in a way that is known and cannot be removed
    # (a dataset prepared with another split). It limits the class like a high-impact assumption.
    setup_difference: bool = False


class NotRun(Contract):
    subject: str
    reason: str
    target_ids: list[UUID] = Field(default_factory=list)


class ApprovalState(StrEnum):
    NOT_NEEDED = "not_needed"
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"


# ---------------------------------------------------------------- event payloads
class PlanCreatedPayload(Contract):
    plan_id: UUID
    entries: int
    runs: int
    est_cost_usd: Decimal
    approval_state: ApprovalState
    approval_reasons: list[str]


class ImplementationPayload(Contract):
    implementation_id: UUID | None
    round: int = Field(ge=0)
    l0_status: Literal["pending", "passed", "failed"]
    detail: str | None = None


class RunStartedPayload(Contract):
    run_id: UUID
    entry_key: str | None
    fidelity: Fidelity
    seed: int
    backend: ComputeBackendName
    reused_from_run_id: UUID | None = None


class MetricPoint(Contract):
    name: str
    split: str
    step: int
    value: float | None
    nonfinite: Literal["nan", "inf", "-inf"] | None = None


class RunMetricsPayload(Contract):
    run_id: UUID
    points: list[MetricPoint] = Field(max_length=500)


class RunFinishedPayload(Contract):
    run_id: UUID
    status: RunStatus
    failure_class: FailureClass | None = None
    wall_s: float | None = None
    cost_usd: Decimal
    cost_basis: CostBasis
    reused_from_run_id: UUID | None = None
    ended_at: datetime | None = None


class RunResumedPayload(Contract):
    """A segment of a long run ended (preempted, or its sandbox's time limit) and the run is
    queued again from checkpoint n. The segment's cost is charged now."""

    run_id: UUID
    segment: int = Field(ge=1)  # the segment that starts next
    reason: Literal["preempted", "time_limit"]
    checkpoint: int = Field(ge=1)
    wall_s: float | None = None
    cost_usd: Decimal


class TelemetryLine(Contract):
    """Wrapper used to validate one parsed `@@rdx` line and to export its schema."""

    record: TelemetryRecord


class ExperimentPlanEntries(Contract):
    entries: list[PlanEntry]
    not_run: list[NotRun]


# ---------------------------------------------------------------- API responses
class ImplementationChoiceOut(Contract):
    path: str
    name: str
    value: Any
    label: Literal["DEFAULTED", "ASSUMED"]
    reason: str
    experiment: str


class PlanOut(Contract):
    id: UUID
    approval_state: ApprovalState
    est_cost_usd: Decimal
    entries: list[PlanEntry]
    not_run: list[NotRun]
    approval_reasons: list[str]
    implementation_choices: list[ImplementationChoiceOut]
    # Inferable values nobody stated: settable at the gate (USER_CONFIRMED), else Stage 5.
    needed_values: list[str] = Field(default_factory=list)
    decided_at: datetime | None
    created_at: datetime


class EnvironmentOut(Contract):
    lock_hash: str
    image_ref: str | None
    image_digest: str | None
    packages: list[dict[str, str]]


class BundleFileOut(Contract):
    name: str
    bytes: int
    sha256: str


class RepositoryOut(Contract):
    """Stage 6 repository mode, shown as stored (Stage 7): the pinned source and what its own
    README says about reproducing the paper, verbatim."""

    name: str
    source: str
    readme_notes: list[str] = Field(default_factory=list)


class ImplementationOut(Contract):
    id: UUID
    content_hash: str
    files: list[BundleFileOut]
    repair_rounds: int
    l0_status: str
    replayed: bool
    turns: int | None
    environment: EnvironmentOut | None
    repository: RepositoryOut | None = None
    # UI overhaul (0.26.0): what the Code tab shows next to the files.
    origin: Literal["generated", "repository"] = "generated"
    failure_reason: str | None = None
    created_at: datetime | None = None


class ImplementationVersionOut(Contract):
    """One implementation of a Study, newest first in `ImplementationViewOut.versions`."""

    id: UUID
    revision_number: int | None
    l0_status: str
    created_at: datetime
    files: list[BundleFileOut] = Field(default_factory=list)


class ImplementationViewOut(Contract):
    """The Code tab: the current revision's implementation and every earlier one."""

    current: ImplementationOut | None
    versions: list[ImplementationVersionOut]


class ReusedFrom(Contract):
    run_id: UUID
    ended_at: datetime | None
    hardware: str
    label: str  # "reused from run 1a2b3c4d (2026-11-11 14:02 UTC, docker, 2 CPU)"


class RunOut(Contract):
    id: UUID
    entry_key: str | None
    experiment_name: str | None = Field(
        default=None,
        description='What sets the run\'s experiment apart in its plan ("64 hidden units").',
    )
    purpose: RunPurpose
    status: RunStatus
    fidelity: Fidelity | None
    seed: int | None
    backend: ComputeBackendName | None
    comparable: bool
    comparable_reason: str | None
    cost_usd: Decimal
    cost_basis: CostBasis
    est_cost_usd: Decimal | None
    started_at: datetime | None
    ended_at: datetime | None
    wall_s: float | None
    failure_class: FailureClass | None
    failure_detail: str | None
    reused_from: ReusedFrom | None
    # UI overhaul (0.26.0): the code this run executed, and the files it could not keep (an
    # expected limit of cloud sandboxes, not a failure; split out of `failure_detail`).
    implementation_id: UUID | None = None
    artifacts_note: str | None = None


class MetricSeriesOut(Contract):
    name: str
    split: str
    steps: list[float]
    values: list[float | None]  # None where the run logged NaN or infinity
    nonfinite: int
    label: str | None = Field(
        default=None,
        description=(
            "The paper's words for this metric, when the comparison reads a target from this "
            "series; null otherwise (the page then puts `name` into words)."
        ),
    )


class ArtifactOut(Contract):
    name: str
    sha256: str
    bytes: int


class RunDetailOut(RunOut):
    cache_key: str | None
    config: dict[str, Any]
    config_diff: list[dict[str, Any]]
    hardware: dict[str, Any]
    hardware_reported: dict[str, Any]
    limits: dict[str, Any]
    image_digest: str | None
    packages: list[dict[str, str]]
    dataset_checksums: dict[str, Any]
    manifest: dict[str, Any] | None
    metric_series: list[MetricSeriesOut]
    artifacts: list[ArtifactOut]
    artifacts_truncated: bool
    log_tail: str
    log_truncated: bool
    telemetry_rejected: int


class ExecutionOut(Contract):
    study_id: UUID
    status: str
    execution_complete: bool
    notice: str | None
    run_scope: str | None
    budget_usd: Decimal
    spent_usd: Decimal
    plan: PlanOut | None
    implementation: ImplementationOut | None
    runs: list[RunOut]
    experiment_names: dict[str, str] = Field(
        default_factory=dict, description="A readable name per experiment id in the plan."
    )


class ApprovePlanRequest(Contract):
    overrides: dict[str, str | float | int | bool] = Field(default_factory=dict, max_length=50)


PlanEntry.model_rebuild()


# ---------------------------------------------------------------- the Lab (Stage 7, F22)
class LabParameterOut(Contract):
    """One slider: an inference unknown, its prior range and, when inferred, its posterior."""

    path: str
    name: str
    kind: str  # "log_uniform", "uniform" or "categorical"
    low: float | None = None
    high: float | None = None
    categories: list[str] = Field(default_factory=list)
    ledger_value: Any = None  # what the current revision runs with
    median: float | None = None
    q05: float | None = None
    q95: float | None = None
    map_category: str | None = None


class LabExperimentOut(Contract):
    experiment: str
    est_seconds: float


class LabRunOut(Contract):
    run: RunOut
    experiment: str
    values: dict[str, Any]  # path -> the value a person chose


class LabOut(Contract):
    available: bool
    reason: str | None = None
    inference_id: UUID | None = None
    inference_decision: str | None = None
    max_seconds: int
    experiments: list[LabExperimentOut]
    parameters: list[LabParameterOut]
    runs: list[LabRunOut]


class LabRunRequest(Contract):
    experiment: str = Field(max_length=200)
    values: dict[str, float | int | str] = Field(max_length=20)


class LlmUsageOut(Contract):
    """Model calls for one step (the gateway's `purpose`), summed."""

    purpose: str
    calls: int
    replayed_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


class ComputeUsageOut(Contract):
    run_id: UUID
    entry_key: str | None
    purpose: RunPurpose
    fidelity: Fidelity | None
    seed: int | None
    status: RunStatus
    cost_usd: Decimal
    est_cost_usd: Decimal | None
    cost_basis: CostBasis


class UsageOut(Contract):
    """Everything a Study has cost so far (UI overhaul: one collapsed "Usage & cost" panel)."""

    budget_usd: Decimal
    spent_usd: Decimal
    remaining_usd: Decimal
    llm: list[LlmUsageOut]
    llm_cost_usd: Decimal
    compute: list[ComputeUsageOut]
    compute_cost_usd: Decimal
    plan_estimate_usd: Decimal | None
    plan_actual_usd: Decimal | None
