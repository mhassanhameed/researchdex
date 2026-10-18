"""Health, readiness, metrics and request-correlation behaviour."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.api import health


async def _ok() -> None:
    return None


async def test_live_reports_service_identity(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live")

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "status": "ok",
        "service": "researchdex-api",
        "version": "0.1.0",
        "environment": "test",
    }


async def test_ready_ok_when_all_dependencies_answer(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health, "ping_database", lambda _engine: _ok())
    monkeypatch.setattr(health, "ping_redis", lambda _redis: _ok())

    response = await client.get("/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert set(body["checks"]) == {"postgres", "redis"}
    assert all(check["status"] == "ok" for check in body["checks"].values())


async def test_ready_503_when_a_dependency_fails_without_leaking_details(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(_redis: object) -> None:
        raise ConnectionError("redis://:secret@internal-host:6379 refused")

    monkeypatch.setattr(health, "ping_database", lambda _engine: _ok())
    monkeypatch.setattr(health, "ping_redis", broken)

    response = await client.get("/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "error"
    assert body["checks"]["postgres"]["status"] == "ok"
    assert body["checks"]["redis"] == {
        "status": "error",
        "latency_ms": body["checks"]["redis"]["latency_ms"],
        "error": "ConnectionError",
    }
    assert "secret" not in response.text
    assert "internal-host" not in response.text


async def test_ready_503_when_a_dependency_hangs(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def hangs(_engine: object) -> None:
        await asyncio.sleep(10)

    monkeypatch.setattr(health, "ping_database", hangs)
    monkeypatch.setattr(health, "ping_redis", lambda _redis: _ok())

    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["checks"]["postgres"]["error"] == "TimeoutError"


async def test_metrics_exposes_http_counters(client: httpx.AsyncClient) -> None:
    await client.get("/health/live")

    response = await client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "researchdex_http_requests_total" in response.text
    assert 'route="/health/live"' in response.text


async def test_request_id_is_generated_when_missing(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live")

    request_id = response.headers["x-request-id"]
    assert len(request_id) == 32
    int(request_id, 16)  # a uuid4 hex string


async def test_safe_caller_request_id_is_echoed(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live", headers={"X-Request-ID": "trace-abc.123"})

    assert response.headers["x-request-id"] == "trace-abc.123"


async def test_unsafe_caller_request_id_is_replaced(client: httpx.AsyncClient) -> None:
    hostile = "x" * 200  # too long: could be used to flood logs
    response = await client.get("/health/live", headers={"X-Request-ID": hostile})

    assert response.headers["x-request-id"] != hostile
    assert len(response.headers["x-request-id"]) == 32


async def test_cors_allows_the_frontend_origin(client: httpx.AsyncClient) -> None:
    response = await client.options(
        "/health/live",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


async def test_cors_rejects_unknown_origins(client: httpx.AsyncClient) -> None:
    response = await client.options(
        "/health/live",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )

    assert "access-control-allow-origin" not in response.headers
