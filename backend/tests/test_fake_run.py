"""The scripted fake run: valid events, a coherent story, correct playback."""

from __future__ import annotations

import math
from uuid import uuid4

import pytest

from app.contracts import Event, EventIn, EventType
from app.core.events.fake import attention_heatmap, build_fake_run_script, play_fake_run


class RecordingSink:
    def __init__(self) -> None:
        self.events: list[Event] = []

    async def append(self, event: EventIn) -> Event:
        stored = Event.from_input(event, seq=len(self.events) + 1)
        self.events.append(stored)
        return stored


def test_every_step_is_a_valid_event() -> None:
    run_id, paper_id = uuid4(), uuid4()
    for step in build_fake_run_script():
        EventIn(
            run_id=run_id, paper_id=paper_id, agent=step.agent, type=step.type, payload=step.payload
        )


def test_story_order_matches_the_brief() -> None:
    types = [step.type for step in build_fake_run_script()]

    assert types[0] is EventType.PAPER_UPLOADED
    assert types.index(EventType.SPEC_DRAFTED) < types.index(EventType.CODE_GENERATED)
    assert types.index(EventType.IMPLEMENTATIONS_DISAGREE) < types.index(EventType.REPAIR_ROUND)
    assert types.index(EventType.REPAIR_ROUND) < types.index(EventType.FIDELITY_REPORT_READY)
    assert types.index(EventType.FIDELITY_REPORT_READY) < types.index(EventType.TRACE_DATA)


def test_all_six_layers_pass() -> None:
    passed = {
        step.payload["layer"]
        for step in build_fake_run_script()
        if step.type is EventType.LAYER_PASSED
    }
    assert passed == {1, 2, 3, 4, 5, 6}


def test_script_is_short_enough_to_demo() -> None:
    total = sum(step.delay_s for step in build_fake_run_script())
    assert 5 < total < 30


def test_heatmap_rows_are_probability_distributions() -> None:
    matrix = attention_heatmap()

    assert len(matrix) == 4
    assert all(len(row) == 4 for row in matrix)
    assert all(math.isclose(sum(row), 1.0, abs_tol=1e-3) for row in matrix)
    assert all(0 <= value <= 1 for row in matrix for value in row)


async def test_playback_appends_every_step_in_order() -> None:
    sink, run_id, paper_id = RecordingSink(), uuid4(), uuid4()

    count = await play_fake_run(sink, run_id, paper_id, speed=1000)

    assert count == len(build_fake_run_script()) == len(sink.events)
    assert [e.type for e in sink.events] == [s.type for s in build_fake_run_script()]
    assert {e.run_id for e in sink.events} == {run_id}
    assert {e.paper_id for e in sink.events} == {paper_id}


async def test_speed_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        await play_fake_run(RecordingSink(), uuid4(), uuid4(), speed=0)


async def test_every_scripted_event_is_marked_fake_and_claims_nothing() -> None:
    sink = RecordingSink()
    await play_fake_run(sink, uuid4(), uuid4(), speed=1000)
    assert all(event.payload["fake"] is True for event in sink.events)
    text = " ".join(str(event.payload) for event in sink.events).lower()
    assert "reproduced" not in text
    assert "verified" not in text
