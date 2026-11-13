"""Shared contracts between tracks. See `common.py` for the rules.

`CONTRACT_MODELS` is the registry exported to JSON Schema (and later TypeScript).
When you add a contract (Method Spec, Trace, Fidelity Report, ...), add it here and
run `make contracts`; CI fails if the committed schema files are out of date.
"""

from __future__ import annotations

from typing import Final

from pydantic import BaseModel

from app.contracts.common import SCHEMA_VERSION, Contract
from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.execution import (
    ExperimentPlanEntries,
    ImplementationPayload,
    PlanCreatedPayload,
    PlanEntry,
    RunFinishedPayload,
    RunMetricsPayload,
    RunStartedPayload,
    TelemetryLine,
)
from app.contracts.extraction import (
    CheckedExtraction,
    ExtractionProposal,
    LedgerEntry,
    MethodSpec,
    ProvenanceLabel,
    ReproducibilityProfile,
)
from app.contracts.inference import (
    InferenceDecidedPayload,
    InferencePreviewOut,
    InferenceRoundPayload,
    InferenceStartRequest,
    InferenceStudyOut,
    RevisionDiffOut,
)
from app.contracts.stream import (
    EventPage,
    Heartbeat,
    ReplayComplete,
    StreamEvent,
    StreamMessage,
)
from app.contracts.studies import (
    RevisionCreatedPayload,
    StudyClassifiedPayload,
    StudyTransitionPayload,
)
from app.contracts.understanding import StudyUnderstanding

CONTRACT_MODELS: Final[dict[str, type[BaseModel]]] = {
    "event": Event,
    "event_in": EventIn,
    "checked_extraction": CheckedExtraction,
    "event_page": EventPage,
    "extraction_proposal": ExtractionProposal,
    "ledger_entry": LedgerEntry,
    "method_spec": MethodSpec,
    "reproducibility_profile": ReproducibilityProfile,
    "stream_message": StreamMessage,
    "revision_created_payload": RevisionCreatedPayload,
    "study_classified_payload": StudyClassifiedPayload,
    "study_transition_payload": StudyTransitionPayload,
    "study_understanding": StudyUnderstanding,
    "plan_entry": PlanEntry,
    "plan_created_payload": PlanCreatedPayload,
    "implementation_payload": ImplementationPayload,
    "run_started_payload": RunStartedPayload,
    "run_metrics_payload": RunMetricsPayload,
    "run_finished_payload": RunFinishedPayload,
    "telemetry_line": TelemetryLine,
    "experiment_plan_entries": ExperimentPlanEntries,
    "inference_round_payload": InferenceRoundPayload,
    "inference_decided_payload": InferenceDecidedPayload,
    "inference_study": InferenceStudyOut,
    "inference_preview": InferencePreviewOut,
    "inference_start_request": InferenceStartRequest,
    "revision_diff": RevisionDiffOut,
}

__all__ = [
    "CONTRACT_MODELS",
    "SCHEMA_VERSION",
    "AgentName",
    "CheckedExtraction",
    "Contract",
    "Event",
    "EventIn",
    "EventPage",
    "EventType",
    "ExtractionProposal",
    "Heartbeat",
    "ImplementationPayload",
    "LedgerEntry",
    "MethodSpec",
    "PlanCreatedPayload",
    "ProvenanceLabel",
    "ReplayComplete",
    "ReproducibilityProfile",
    "RevisionCreatedPayload",
    "RunFinishedPayload",
    "RunMetricsPayload",
    "RunStartedPayload",
    "StreamEvent",
    "StreamMessage",
    "StudyClassifiedPayload",
    "StudyTransitionPayload",
    "StudyUnderstanding",
]
