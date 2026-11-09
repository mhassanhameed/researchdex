"""End to end over HTTP and WebSocket: fake run → store → Redis → stream → client."""

from __future__ import annotations

import asyncio
import time
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.contracts import Event, StreamMessage
from app.contracts.stream import Heartbeat, ReplayComplete, StreamEvent
from app.core.config import Settings
from app.core.metrics import REGISTRY
from app.main import create_app

pytestmark = pytest.mark.integration


def _wait_for_events(client: TestClient, path: str, count: int, timeout_s: float = 20) -> None:
    """Poll the REST replay endpoint until `count` events are stored."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        page = client.get(path, params={"limit": 1000}).json()
        if len(page["events"]) >= count:
            return
        time.sleep(0.1)
    pytest.fail(f"fake run did not store {count} events within {timeout_s}s")


def test_websocket_receives_a_whole_run_in_order(integration_settings: Settings) -> None:
    with TestClient(create_app(integration_settings)) as client:
        started = client.post("/api/v1/dev/fake-runs", json={"speed": 20}).json()
        events: list[Event] = []
        replay_completes = 0

        # Connect while the run is still producing: part replay, part live.
        with client.websocket_connect(started["events_path"]) as ws:
            while len(events) < started["steps"]:
                message = StreamMessage.model_validate_json(ws.receive_text()).root
                if isinstance(message, StreamEvent):
                    events.append(message.event)
                elif isinstance(message, ReplayComplete):
                    replay_completes += 1

    assert [e.seq for e in events] == list(range(1, started["steps"] + 1))  # no gaps, no dups
    assert replay_completes == 1
    assert events[0].type.value == "paper_uploaded"
    assert {str(e.run_id) for e in events} == {started["run_id"]}


def test_websocket_resumes_after_seq_then_heartbeats(integration_settings: Settings) -> None:
    with TestClient(create_app(integration_settings)) as client:
        started = client.post("/api/v1/dev/fake-runs", json={"speed": 50}).json()
        _wait_for_events(client, started["events_path"], started["steps"])

        with client.websocket_connect(f"{started['events_path']}?after_seq=10") as ws:
            first = StreamMessage.model_validate_json(ws.receive_text()).root
            rest = [
                StreamMessage.model_validate_json(ws.receive_text()).root
                for _ in range(started["steps"] - 10)  # remaining events + replay_complete
            ]
            idle = StreamMessage.model_validate_json(ws.receive_text()).root

    assert isinstance(first, StreamEvent)
    assert first.event.seq == 11
    assert rest[-1] == ReplayComplete(last_seq=started["steps"])
    assert isinstance(idle, Heartbeat)


def test_websocket_rejects_invalid_run_id(integration_settings: Settings) -> None:
    with (
        TestClient(create_app(integration_settings)) as client,
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/api/v1/runs/not-a-uuid/events") as ws,
    ):
        ws.receive_text()


async def test_rest_replay_pages_events(integration_client: httpx.AsyncClient) -> None:
    store_run = uuid4()
    empty = await integration_client.get(f"/api/v1/runs/{store_run}/events")
    assert empty.json() == {"events": [], "last_seq": 0, "has_more": False}

    started = (await integration_client.post("/api/v1/dev/fake-runs", json={"speed": 100})).json()
    path = started["events_path"]
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        page = (await integration_client.get(path, params={"limit": 1000})).json()
        if len(page["events"]) == started["steps"]:
            break
        await asyncio.sleep(0.1)

    first = (await integration_client.get(path, params={"limit": 10})).json()
    rest = (await integration_client.get(path, params={"after_seq": 10, "limit": 1000})).json()

    assert [e["seq"] for e in first["events"]] == list(range(1, 11))
    assert first["has_more"] is True
    assert first["last_seq"] == 10
    assert rest["events"][0]["seq"] == 11
    assert rest["has_more"] is False
    assert rest["last_seq"] == started["steps"]


async def test_rest_rejects_negative_after_seq(integration_client: httpx.AsyncClient) -> None:
    response = await integration_client.get(f"/api/v1/runs/{uuid4()}/events?after_seq=-1")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_closing_the_websocket_frees_the_connection_promptly(
    integration_settings: Settings,
) -> None:
    def open_connections() -> float:
        return REGISTRY.get_sample_value("researchdex_websocket_connections") or 0.0

    baseline = open_connections()
    with TestClient(create_app(integration_settings)) as client:
        with client.websocket_connect(f"/api/v1/runs/{uuid4()}/events") as ws:
            assert ws.receive_json()["kind"] == "replay_complete"
            assert open_connections() == baseline + 1
        deadline = time.monotonic() + 2  # well under the 15 s heartbeat in production
        while open_connections() != baseline and time.monotonic() < deadline:
            time.sleep(0.05)

    assert open_connections() == baseline


def test_websocket_rejects_foreign_origins(integration_settings: Settings) -> None:
    """CORS does not cover WebSockets: a page on another site must not read our events."""
    path = f"/api/v1/runs/{uuid4()}/events"
    with TestClient(create_app(integration_settings)) as client:
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(path, headers={"origin": "https://evil.example"}) as ws,
        ):
            ws.receive_text()

        with client.websocket_connect(path, headers={"origin": "http://localhost:5173"}) as ws:
            assert ws.receive_json()["kind"] == "replay_complete"
