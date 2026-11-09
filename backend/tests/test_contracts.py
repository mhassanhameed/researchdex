"""Known-answer and property tests for the event contract and schema export."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from app.contracts import (
    SCHEMA_VERSION,
    AgentName,
    Event,
    EventIn,
    EventType,
    Heartbeat,
    ReplayComplete,
    StreamEvent,
    StreamMessage,
)
from app.contracts.events import MAX_PAYLOAD_BYTES
from scripts import export_contracts

APPENDIX_A_TYPES = {
    "paper_uploaded", "ingest_progress", "evidence_added",
    "spec_drafted", "spec_edited",
    "agent_started", "agent_message", "agent_finished",
    "code_generated", "shadow_generated",
    "layer_started", "layer_passed", "layer_failed",
    "implementations_disagree", "repair_round", "fidelity_report_ready",
    "claim_extracted", "experiment_started", "claim_verdict",
    "run_started", "run_progress", "trace_data", "run_finished",
    "chat_token", "chat_citation",
    "cost_update",
}  # fmt: skip


def _event_in(**overrides: object) -> EventIn:
    fields: dict[str, object] = {
        "run_id": uuid4(),
        "agent": AgentName.EXTRACTOR,
        "type": EventType.AGENT_STARTED,
        "payload": {"message": "reading section 3.2"},
    }
    fields.update(overrides)
    return EventIn.model_validate(fields)


def test_every_appendix_a_event_type_exists() -> None:
    assert {t.value for t in EventType} >= APPENDIX_A_TYPES


def test_brief_agents_all_exist() -> None:
    expected = {
        "orchestrator", "extractor", "coder", "shadow",
        "verifier", "claims", "runner", "explainer",
    }  # fmt: skip
    assert expected <= {a.value for a in AgentName}


def test_defaults_are_filled() -> None:
    event = _event_in()
    assert event.schema_version == SCHEMA_VERSION
    assert event.ts.tzinfo is not None
    assert event.paper_id is None


def test_timestamp_is_normalised_to_utc() -> None:
    karachi = timezone(timedelta(hours=5))
    event = _event_in(ts=datetime(2026, 10, 13, 9, 0, tzinfo=karachi))
    assert event.ts == datetime(2026, 10, 13, 4, 0, tzinfo=UTC)
    assert event.ts.utcoffset() == timedelta(0)


def test_naive_timestamp_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _event_in(ts=datetime(2026, 10, 13, 9, 0))


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError, match="extra"):
        _event_in(colour="blue")


def test_unknown_event_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _event_in(type="agent_exploded")


def test_nan_payload_is_rejected() -> None:
    with pytest.raises(ValidationError, match="strict JSON"):
        _event_in(payload={"loss": math.nan})


def test_oversized_payload_is_rejected() -> None:
    with pytest.raises(ValidationError, match="exceeds"):
        _event_in(payload={"blob": "x" * (MAX_PAYLOAD_BYTES + 1)})


def test_events_are_immutable() -> None:
    event = _event_in()
    with pytest.raises(ValidationError):
        event.agent = AgentName.CODER  # type: ignore[misc]


def test_seq_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Event.from_input(_event_in(), seq=0)


def test_stored_event_round_trips_through_json() -> None:
    stored = Event.from_input(_event_in(), seq=7)
    restored = Event.model_validate_json(stored.model_dump_json())
    assert restored == stored
    assert json.loads(stored.model_dump_json())["type"] == "agent_started"


json_leaf = st.none() | st.booleans() | st.integers() | st.text(max_size=20)
json_value = st.recursive(
    json_leaf | st.floats(allow_nan=False, allow_infinity=False),
    lambda children: (
        st.lists(children, max_size=4) | st.dictionaries(st.text(max_size=8), children, max_size=4)
    ),
    max_leaves=20,
)


@given(
    payload=st.dictionaries(st.text(max_size=8), json_value, max_size=5),
    seq=st.integers(min_value=1, max_value=2**31),
    agent=st.sampled_from(AgentName),
    event_type=st.sampled_from(EventType),
)
def test_any_valid_event_round_trips(
    payload: dict[str, object], seq: int, agent: AgentName, event_type: EventType
) -> None:
    event = Event.from_input(
        EventIn(run_id=uuid4(), agent=agent, type=event_type, payload=payload), seq=seq
    )
    assert Event.model_validate_json(event.model_dump_json()) == event


def test_committed_json_schemas_are_up_to_date() -> None:
    assert export_contracts.main(["--check"]) == 0, "run `make contracts` and commit"


# ---------------------------------------------------------------- stream messages
def test_stream_message_parses_each_kind() -> None:
    event = Event.from_input(_event_in(), seq=1)
    frames = {
        StreamEvent: StreamEvent(event=event).model_dump_json(),
        ReplayComplete: '{"kind": "replay_complete", "last_seq": 4}',
        Heartbeat: '{"kind": "heartbeat", "ts": "2026-10-19T04:00:00Z"}',
    }
    for expected_type, frame in frames.items():
        assert isinstance(StreamMessage.model_validate_json(frame).root, expected_type)


def test_stream_message_rejects_unknown_kind() -> None:
    with pytest.raises(ValidationError):
        StreamMessage.model_validate_json('{"kind": "gossip"}')


def test_replay_complete_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        ReplayComplete(last_seq=-1)
