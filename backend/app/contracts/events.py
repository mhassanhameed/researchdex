"""Event contract v0: the envelope every backend action is wrapped in.

Every meaningful action (agent started, tool called, layer passed, chart data
ready) becomes one `Event`. Events are appended to Postgres, fanned out over Redis
and streamed to React over a WebSocket. The frontend's UI state is a pure function
of the ordered event list, so live view, replay and demo mode share one code path.

Two shapes:
- `EventIn`  : what producers (agents, workers) emit. No `seq`: the event store
               assigns it atomically per run, so producers can never collide.
- `Event`    : what is stored and streamed. `seq` is gap-free and starts at 1 per run;
               a reconnecting client asks for "everything after seq N".

Payloads are untyped JSON objects in v0. Each producing track adds a typed payload
model for its events as the contract matures (tracked in contracts/CHANGELOG.md).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Final
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator

from app.contracts.common import SCHEMA_VERSION, Contract

MAX_PAYLOAD_BYTES: Final[int] = 1_000_000  # keep single WebSocket frames sane


class EventType(StrEnum):
    """Every event type, from Appendix A of the brief plus `run_failed`."""

    # ingestion
    PAPER_UPLOADED = "paper_uploaded"
    INGEST_PROGRESS = "ingest_progress"
    EVIDENCE_ADDED = "evidence_added"
    # method spec
    SPEC_DRAFTED = "spec_drafted"
    SPEC_EDITED = "spec_edited"
    # agent activity (canvas)
    AGENT_STARTED = "agent_started"
    AGENT_MESSAGE = "agent_message"
    AGENT_FINISHED = "agent_finished"
    # code generation
    CODE_GENERATED = "code_generated"
    SHADOW_GENERATED = "shadow_generated"
    # fidelity engine
    LAYER_STARTED = "layer_started"
    LAYER_PASSED = "layer_passed"
    LAYER_FAILED = "layer_failed"
    IMPLEMENTATIONS_DISAGREE = "implementations_disagree"
    REPAIR_ROUND = "repair_round"
    FIDELITY_REPORT_READY = "fidelity_report_ready"
    # claims lab
    CLAIM_EXTRACTED = "claim_extracted"
    EXPERIMENT_STARTED = "experiment_started"
    CLAIM_VERDICT = "claim_verdict"
    # runs and visual data
    RUN_STARTED = "run_started"
    RUN_PROGRESS = "run_progress"
    TRACE_DATA = "trace_data"
    RUN_FINISHED = "run_finished"
    RUN_FAILED = "run_failed"  # added: explicit failure, never a silent stop
    # chat
    CHAT_TOKEN = "chat_token"  # noqa: S105  (event name, not a credential)
    CHAT_CITATION = "chat_citation"
    # cost
    COST_UPDATE = "cost_update"
    # study timeline (blueprint §14)
    STUDY_TRANSITIONED = "study.transitioned"
    SPEC_EXTRACTED = "spec.extracted"
    LEDGER_UPDATED = "ledger.updated"
    PLAN_CREATED = "plan.created"
    STUDY_RUN_STARTED = "run.started"
    STUDY_RUN_METRIC = "run.metric"
    STUDY_RUN_FINISHED = "run.finished"
    STUDY_RUN_RESUMED = "run.resumed"  # Stage 6: a segment ended; the run goes on from a checkpoint
    PLAN_APPROVAL_REQUESTED = "plan.approval_requested"
    PLAN_DECIDED = "plan.decided"
    IMPLEMENTATION_GENERATED = "implementation.generated"
    IMPLEMENTATION_REPAIR_ROUND = "implementation.repair_round"
    VERDICT_COMPUTED = "verdict.computed"
    DIAGNOSIS_HYPOTHESIS = "diagnosis.hypothesis"
    INFERENCE_ROUND = "inference.round"
    INFERENCE_DECIDED = "inference.decided"
    REVISION_CREATED = "revision.created"
    STUDY_CLASSIFIED = "study.classified"


class AgentName(StrEnum):
    """Who emitted the event. `system` covers non-agent infrastructure."""

    ORCHESTRATOR = "orchestrator"
    EXTRACTOR = "extractor"
    CODER = "coder"
    SHADOW = "shadow"
    VERIFIER = "verifier"
    CLAIMS = "claims"
    RUNNER = "runner"
    EXPLAINER = "explainer"
    SYSTEM = "system"


def _utcnow() -> datetime:
    return datetime.now(UTC)


class EventIn(Contract):
    """An event as emitted by a producer, before the store assigns `seq`."""

    schema_version: str = SCHEMA_VERSION
    run_id: UUID = Field(description="One pipeline job or user session; the replay unit.")
    paper_id: UUID | None = Field(default=None, description="Paper this event concerns.")
    agent: AgentName
    type: EventType
    ts: AwareDatetime = Field(default_factory=_utcnow, description="UTC emit time.")
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("ts")
    @classmethod
    def _to_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @field_validator("payload")
    @classmethod
    def _bounded_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            encoded = json.dumps(value, allow_nan=False, default=str)
        except ValueError as exc:  # NaN/Infinity are not valid JSON for the browser
            raise ValueError(f"payload is not strict JSON: {exc}") from exc
        if len(encoded.encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError(f"payload exceeds {MAX_PAYLOAD_BYTES} bytes; store it as an artifact")
        return value


class Event(EventIn):
    """A stored, ordered event. `seq` is gap-free and starts at 1 within each run."""

    seq: int = Field(ge=1)

    @classmethod
    def from_input(cls, event: EventIn, *, seq: int) -> Event:
        return cls(**event.model_dump(), seq=seq)
