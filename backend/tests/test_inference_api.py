"""Stage 5 API: preview, start, list and revision diff are owner-only and CSRF-protected."""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER, get_artifact_store
from app.core.artifacts import InMemoryArtifactStore
from app.db.models import Revision
from tests.test_studies import _sign_up, _upload

pytestmark = pytest.mark.integration

type Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
def store(integration_app: FastAPI) -> InMemoryArtifactStore:
    fake = InMemoryArtifactStore()
    integration_app.dependency_overrides[get_artifact_store] = lambda: fake
    return fake


async def _study(client: httpx.AsyncClient, csrf: dict[str, str]) -> UUID:
    response = await _upload(client, csrf)
    assert response.status_code == 201, response.text
    return UUID(response.json()["id"])


async def test_inference_routes_belong_to_the_owner(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "infer@example.org")}
    study_id = await _study(integration_client, csrf)
    base = f"/api/v1/studies/{study_id}"

    listed = await integration_client.get(f"{base}/inference")
    assert listed.status_code == 200 and listed.json() == []

    no_csrf = await integration_client.post(f"{base}/inference", json={})
    assert no_csrf.status_code in {401, 403}
    # A Study that is not classified (or blocked) cannot start an inference.
    refused = await integration_client.post(f"{base}/inference", json={}, headers=csrf)
    assert refused.status_code == 409, refused.text
    bad_role = await integration_client.post(
        f"{base}/inference", json={"roles": {str(study_id): "everything"}}, headers=csrf
    )
    assert bad_role.status_code == 422
    # L-2: the preview takes the chosen roles as "target_id:role"; anything else is refused.
    bad_preview = await integration_client.get(
        f"{base}/inference/preview", params={"role": f"{study_id}:everything"}
    )
    assert bad_preview.status_code == 422
    well_formed = await integration_client.get(
        f"{base}/inference/preview", params={"role": f"{study_id}:validation"}
    )
    # Parsed; this Study has nothing to infer from yet, so the preview refuses (409), never 422.
    assert well_formed.status_code == 409, well_formed.text

    other = {CSRF_HEADER: await _sign_up(integration_client, sessions, "other@example.org")}
    assert (await integration_client.get(f"{base}/inference")).status_code == 404
    assert (await integration_client.get(f"{base}/inference/preview")).status_code == 404
    assert (
        await integration_client.post(f"{base}/inference", json={}, headers=other)
    ).status_code == 404
    assert (await integration_client.get(f"{base}/revisions/1/diff")).status_code == 404


async def test_the_first_revision_has_an_empty_diff(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "diff@example.org")}
    study_id = await _study(integration_client, csrf)
    async with sessions.begin() as session:
        if await session.scalar(select(Revision).where(Revision.study_id == study_id)) is None:
            session.add(Revision(study_id=study_id, number=1))
    diff = await integration_client.get(f"/api/v1/studies/{study_id}/revisions/1/diff")
    assert diff.status_code == 200, diff.text
    body = diff.json()
    assert body["number"] == 1 and body["parent_number"] is None
    assert body["ledger"] == [] and body["inference_study_id"] is None
    missing = await integration_client.get(f"/api/v1/studies/{study_id}/revisions/9/diff")
    assert missing.status_code == 404
