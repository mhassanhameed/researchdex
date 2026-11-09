"""Every error response uses the same envelope and never leaks internals."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from app.contracts.auth import RegisterRequest
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.main import create_app


@pytest.fixture
async def error_app(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)

    @application.get("/boom/app-error")
    async def app_error() -> None:
        raise NotFoundError("paper 42 not found", details={"paper_id": 42})

    @application.get("/boom/crash")
    async def crash() -> None:
        raise RuntimeError("database password is hunter2")

    @application.post("/boom/register")
    async def register(body: RegisterRequest) -> None:
        raise AssertionError(f"validation should have refused {body.email}")

    @application.get("/boom/typed/{count}")
    async def typed(count: int) -> dict[str, int]:
        return {"count": count}

    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def error_client(error_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    # raise_app_exceptions=False: assert on the 500 response the browser would get.
    transport = httpx.ASGITransport(app=error_app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


async def test_unknown_route_uses_envelope(error_client: httpx.AsyncClient) -> None:
    response = await error_client.get("/does-not-exist")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["x-request-id"]


async def test_app_error_carries_code_message_and_details(
    error_client: httpx.AsyncClient,
) -> None:
    response = await error_client.get("/boom/app-error")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "paper 42 not found"
    assert error["details"] == {"paper_id": 42}


async def test_validation_error_lists_problems(error_client: httpx.AsyncClient) -> None:
    response = await error_client.get("/boom/typed/not-a-number")

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["path", "count"]


async def test_validation_error_never_echoes_the_submitted_value(
    error_client: httpx.AsyncClient,
) -> None:
    response = await error_client.post(
        "/boom/register",
        json={"invite_code": "code", "email": "a@example.org", "password": "hunter2"},
    )

    assert response.status_code == 422
    assert "hunter2" not in response.text
    detail = response.json()["error"]["details"][0]
    assert detail["loc"] == ["body", "password"]
    assert detail["type"] == "string_too_short"
    assert detail["ctx"] == {"min_length": 12}


async def test_unhandled_exception_is_generic_500(error_client: httpx.AsyncClient) -> None:
    response = await error_client.get("/boom/crash")

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert error["request_id"]
    assert "hunter2" not in response.text
