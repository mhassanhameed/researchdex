"""Shared pytest fixtures.

Unit tests never need live Postgres/Redis: the app's lifespan creates lazy clients
(no connection until first use) and readiness tests monkeypatch the probes.
Tests that need live services are marked `@pytest.mark.integration`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Environment, LogFormat, Settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        log_level="WARNING",
        cors_origins=["http://localhost:5173"],
        dependency_timeout_s=0.5,
        _env_file=None,  # ignore developer .env files in tests
    )


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http
