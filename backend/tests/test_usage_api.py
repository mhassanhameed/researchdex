"""GET /studies/{id}/usage: a read-only sum of what a Study has cost (UI overhaul Phase 6)."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER, get_artifact_store
from app.core.artifacts import InMemoryArtifactStore
from app.db.models import ModelCall
from tests.test_studies import _sign_up, _upload

pytestmark = pytest.mark.integration

type Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture(autouse=True)
def store(integration_app: FastAPI) -> InMemoryArtifactStore:
    fake = InMemoryArtifactStore()
    integration_app.dependency_overrides[get_artifact_store] = lambda: fake
    return fake


async def test_usage_sums_model_calls_by_step(
    integration_client: httpx.AsyncClient, sessions: Sessions
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "ada@example.org")}
    study_id = (await _upload(integration_client, csrf, b"%PDF-1.7\n")).json()["id"]
    async with sessions.begin() as session:
        for purpose, tokens, cost, cached in [
            ("extraction", 1000, "0.010", False),
            ("extraction", 500, "0.000", True),
            ("coder", 2000, "0.050", False),
        ]:
            session.add(
                ModelCall(
                    purpose=purpose,
                    provider="anthropic",
                    model="m",
                    prompt_hash="0" * 64,
                    input_tokens=tokens,
                    output_tokens=10,
                    cost_usd=Decimal(cost),
                    cached=cached,
                    study_id=UUID(study_id),
                )
            )
    body = (await integration_client.get(f"/api/v1/studies/{study_id}/usage")).json()
    by_step = {row["purpose"]: row for row in body["llm"]}
    assert by_step["extraction"]["calls"] == 2
    assert by_step["extraction"]["replayed_calls"] == 1
    assert by_step["extraction"]["input_tokens"] == 1500
    assert Decimal(body["llm_cost_usd"]) == Decimal("0.06")
    assert body["compute"] == []
    assert Decimal(body["remaining_usd"]) == Decimal(body["budget_usd"]) - Decimal(
        body["spent_usd"]
    )
    assert body["plan_estimate_usd"] is None

    await _sign_up(integration_client, sessions, "mallory@example.org")
    stranger = await integration_client.get(f"/api/v1/studies/{study_id}/usage")
    assert stranger.status_code == 404
