"""Reports and share links: owner-only report, a token shown once, logged-out read, revocation."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER, get_artifact_store
from app.contracts.comparison import ComparisonOut, StudyClassName
from app.core.artifacts import InMemoryArtifactStore
from app.db.models import AuditLog, Report, Revision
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


async def _classified_study(
    client: httpx.AsyncClient, sessions: Sessions, csrf: dict[str, str]
) -> UUID:
    response = await _upload(client, csrf)
    assert response.status_code == 201, response.text
    study_id = UUID(response.json()["id"])
    async with sessions.begin() as session:
        revision = await session.scalar(select(Revision).where(Revision.study_id == study_id))
        if revision is None:
            revision = Revision(study_id=study_id, number=1)
            session.add(revision)
            await session.flush()
        revision.classification = "PARTIAL"
        revision.reasons = ["PARTIAL because at least one primary target passes and one fails"]
        body = ComparisonOut(
            study_id=study_id,
            revision_id=revision.id,
            revision_number=1,
            title="t",
            classification=StudyClassName.PARTIAL,
            reasons=list(revision.reasons),
            warnings=[],
            verdicts=[],
            hypotheses=[],
            policy_version="1.0",
            settings={"ASSUMED": 2},
            generated_at=datetime.now(UTC),
        )
        session.add(
            Report(
                study_id=study_id, revision_id=revision.id, snapshot=body.model_dump(mode="json")
            )
        )
    return study_id


async def test_a_share_link_reads_logged_out_until_revoked(
    integration_client: httpx.AsyncClient,
    integration_app: FastAPI,
    sessions: Sessions,
    store: InMemoryArtifactStore,
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    study_id = await _classified_study(integration_client, sessions, csrf)

    report = await integration_client.get(f"/api/v1/studies/{study_id}/report")
    assert report.status_code == 200
    assert report.json()["report"]["classification"] == "PARTIAL"
    assert report.json()["shared"] is False and report.json()["revisions"][0]["number"] == 1

    no_csrf = await integration_client.post(f"/api/v1/studies/{study_id}/report/share")
    assert no_csrf.status_code in {401, 403}
    link = await integration_client.post(f"/api/v1/studies/{study_id}/report/share", headers=csrf)
    assert link.status_code == 200
    token = link.json()["token"]
    assert link.json()["url_path"] == f"/r/{token}" and len(token) >= 40
    async with sessions() as session:
        row = await session.scalar(select(Report).where(Report.study_id == study_id))
        audit = await session.scalar(select(AuditLog).where(AuditLog.action == "report.shared"))
    assert row is not None and row.share_token_hash and token not in row.share_token_hash
    assert audit is not None

    transport = httpx.ASGITransport(app=integration_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as anonymous:
        shared = await anonymous.get(f"/api/v1/shared/{token}")
        assert shared.status_code == 200
        assert shared.json()["classification"] == "PARTIAL"
        assert shared.headers["cache-control"] == "no-store"
        assert (await anonymous.get(f"/api/v1/studies/{study_id}/report")).status_code == 401
        assert (await anonymous.get("/api/v1/shared/" + "x" * 43)).status_code == 404

        again = await integration_client.post(
            f"/api/v1/studies/{study_id}/report/share", headers=csrf
        )
        assert (await anonymous.get(f"/api/v1/shared/{token}")).status_code == 404  # rotated
        new_token = again.json()["token"]
        assert (await anonymous.get(f"/api/v1/shared/{new_token}")).status_code == 200
        revoked = await integration_client.delete(
            f"/api/v1/studies/{study_id}/report/share", headers=csrf
        )
        assert revoked.status_code == 204
        assert (await anonymous.get(f"/api/v1/shared/{new_token}")).status_code == 404


async def test_another_user_cannot_read_or_share_the_report(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "first@example.org")}
    study_id = await _classified_study(integration_client, sessions, csrf)
    other = {CSRF_HEADER: await _sign_up(integration_client, sessions, "second@example.org")}
    assert (await integration_client.get(f"/api/v1/studies/{study_id}/report")).status_code == 404
    shared = await integration_client.post(
        f"/api/v1/studies/{study_id}/report/share", headers=other
    )
    assert shared.status_code == 404


async def test_revoking_ends_every_link_of_the_study_and_404s_keep_their_headers(
    integration_client: httpx.AsyncClient,
    integration_app: FastAPI,
    sessions: Sessions,
    store: InMemoryArtifactStore,
) -> None:
    """Security MEDIUM-1: a link on an older revision's report must not outlive a revoke."""
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "revs@example.org")}
    study_id = await _classified_study(integration_client, sessions, csrf)
    old = (
        await integration_client.post(f"/api/v1/studies/{study_id}/report/share", headers=csrf)
    ).json()["token"]
    async with sessions.begin() as session:  # revision 2 is classified later
        first = await session.scalar(select(Report).where(Report.study_id == study_id))
        assert first is not None
        revision = Revision(study_id=study_id, number=2, classification="FAILED", reasons=["x"])
        session.add(revision)
        await session.flush()
        session.add(
            Report(
                study_id=study_id,
                revision_id=revision.id,
                snapshot={
                    **first.snapshot,
                    "revision_id": str(revision.id),
                    "revision_number": 2,
                    "classification": "FAILED",
                },
            )
        )
    view = (await integration_client.get(f"/api/v1/studies/{study_id}/report")).json()
    assert view["shared"] is True  # revision 1's link is still live and the owner is told
    revoked = await integration_client.delete(
        f"/api/v1/studies/{study_id}/report/share", headers=csrf
    )
    assert revoked.status_code == 204
    transport = httpx.ASGITransport(app=integration_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as anonymous:
        gone = await anonymous.get(f"/api/v1/shared/{old}")
    assert gone.status_code == 404
    assert gone.headers["cache-control"] == "no-store"
    assert gone.headers["referrer-policy"] == "no-referrer"
