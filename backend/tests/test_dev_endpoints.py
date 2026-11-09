"""Developer-only routes: validated input, and absent from production builds."""

from __future__ import annotations

import httpx

from app.core.config import Environment, LogFormat, Settings
from app.main import create_app


async def test_dev_routes_do_not_exist_in_production() -> None:
    settings = Settings(
        app_env=Environment.PRODUCTION,
        log_format=LogFormat.CONSOLE,
        log_level="WARNING",
        _env_file=None,
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            response = await http.post("/api/v1/dev/fake-runs", json={"speed": 1})

    assert response.status_code == 404


async def test_fake_run_speed_must_be_positive(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/dev/fake-runs", json={"speed": 0})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_fake_run_rejects_unknown_fields(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/dev/fake-runs", json={"speed": 1, "colour": "red"})

    assert response.status_code == 422
