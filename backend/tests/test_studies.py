"""Study creation and ownership against real Postgres; storage and arXiv are fakes."""

from __future__ import annotations

import asyncio
import io
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER, SESSION_COOKIE, get_artifact_store, get_arxiv_fetcher
from app.auth import service as auth_service
from app.core.artifacts import InMemoryArtifactStore
from app.core.config import Settings
from app.db.models import AuditLog, Paper, Study
from app.ingest.arxiv import ArxivFetcher, create_arxiv_http_client
from app.ingest.service import clean_text

pytestmark = pytest.mark.integration

STUDIES: Final = "/api/v1/studies"
UPLOAD: Final = f"{STUDIES}/upload"
ARXIV: Final = f"{STUDIES}/arxiv"
PDF: Final = b"%PDF-1.7\nthis is not a real paper\n"
PASSWORD: Final = "correct horse battery"


@pytest.fixture
def store(integration_app: FastAPI) -> InMemoryArtifactStore:
    memory = InMemoryArtifactStore()
    integration_app.dependency_overrides[get_artifact_store] = lambda: memory
    return memory


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db_engine, expire_on_commit=False)


async def _sign_up(
    client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession], email: str
) -> str:
    """Register `email` on `client`; returns its CSRF token."""
    async with sessions() as session:
        code = await auth_service.create_invite(session, valid_for=timedelta(days=1))
    client.cookies.delete(SESSION_COOKIE)
    response = await client.post(
        "/api/v1/auth/register",
        json={"invite_code": code, "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201
    return str(response.json()["csrf_token"])


@pytest.fixture
async def csrf(
    integration_client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    store: InMemoryArtifactStore,
) -> dict[str, str]:
    return {CSRF_HEADER: await _sign_up(integration_client, sessions, "ada@example.org")}


async def _upload(
    client: httpx.AsyncClient,
    csrf: dict[str, str],
    content: bytes = PDF,
    *,
    filename: str = "adam.pdf",
    title: str | None = None,
) -> httpx.Response:
    return await client.post(
        UPLOAD,
        headers=csrf,
        files={"file": (filename, io.BytesIO(content), "application/pdf")},
        data={"title": title} if title is not None else None,
    )


async def test_upload_creates_a_study_in_created_state(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    store: InMemoryArtifactStore,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    response = await _upload(integration_client, csrf)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "CREATED"
    assert body["title"] == "adam"
    assert list(store.objects.values()) == [PDF]
    async with sessions() as session:
        audit = (
            await session.scalars(select(AuditLog).where(AuditLog.action == "study.created"))
        ).one()
    assert audit.target == body["id"]


async def test_upload_needs_login(integration_client: httpx.AsyncClient) -> None:
    response = await _upload(integration_client, {})
    assert response.status_code == 401


async def test_upload_needs_csrf(
    integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    response = await _upload(integration_client, {CSRF_HEADER: "wrong"})
    assert response.status_code == 403


async def test_a_file_that_is_not_a_pdf_is_refused(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], store: InMemoryArtifactStore
) -> None:
    response = await _upload(integration_client, csrf, b"<html>hello</html>", filename="x.pdf")
    assert response.status_code == 415
    assert store.objects == {}


async def test_pdf_magic_must_be_at_the_start(
    integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    response = await _upload(integration_client, csrf, b"junk%PDF-1.7")
    assert response.status_code == 415


async def test_missing_file_field_is_a_400(
    integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    response = await integration_client.post(UPLOAD, headers=csrf, json={"a": 1})
    assert response.status_code == 400


async def test_oversize_file_is_refused(
    integration_app: FastAPI,
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    store: InMemoryArtifactStore,
    integration_settings: Settings,
) -> None:
    integration_app.state.settings = integration_settings.model_copy(update={"upload_max_mb": 1})
    # Fits inside the multipart allowance, so only the exact size check can catch it.
    response = await _upload(integration_client, csrf, PDF + b"x" * (1024 * 1024))
    assert response.status_code == 413
    assert store.objects == {}


async def test_oversize_body_without_content_length_stops_while_streaming(
    integration_app: FastAPI,
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    integration_settings: Settings,
) -> None:
    integration_app.state.settings = integration_settings.model_copy(update={"upload_max_mb": 1})
    sent = 0

    async def body() -> AsyncIterator[bytes]:
        nonlocal sent
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n%PDF-'
        for _ in range(500):
            sent += 1
            yield b"x" * 64 * 1024

    response = await integration_client.post(
        UPLOAD,
        headers={**csrf, "content-type": "multipart/form-data; boundary=b"},
        content=body(),
    )
    assert response.status_code == 413
    assert sent < 100  # stopped near 1 MiB, instead of reading all 32 MiB


async def test_same_bytes_are_stored_once_but_each_upload_is_its_own_study(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    store: InMemoryArtifactStore,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    first = await _upload(integration_client, csrf, filename="one.pdf")
    second = await _upload(integration_client, csrf, filename="two.pdf")

    assert first.json()["id"] != second.json()["id"]
    assert store.put_count == 1
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Paper)) == 1
        assert await session.scalar(select(func.count()).select_from(Study)) == 2


async def test_concurrent_uploads_of_one_file_make_one_paper(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    responses = await asyncio.gather(*[_upload(integration_client, csrf) for _ in range(5)])

    assert [r.status_code for r in responses] == [201] * 5
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Paper)) == 1


async def test_path_in_filename_is_dropped(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    store: InMemoryArtifactStore,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    response = await _upload(integration_client, csrf, filename="../../etc/passwd.pdf")

    assert response.json()["title"] == "passwd"
    assert all(key.startswith("papers/") and ".." not in key for key in store.objects)
    async with sessions() as session:
        assert (await session.scalars(select(Paper))).one().filename == "passwd.pdf"


def test_clean_text_removes_control_and_bidi_characters() -> None:
    assert clean_text("a\x00b\u202ec  d\n", limit=10) == "abc d"


async def test_another_users_study_is_a_404(
    integration_app: FastAPI,
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    study_id = (await _upload(integration_client, csrf)).json()["id"]
    assert (await integration_client.get(f"{STUDIES}/{study_id}")).status_code == 200

    await _sign_up(integration_client, sessions, "mallory@example.org")

    assert (await integration_client.get(f"{STUDIES}/{study_id}")).status_code == 404
    assert (await integration_client.get(STUDIES)).json() == {"studies": []}


async def test_unknown_study_is_a_404(
    integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    assert (await integration_client.get(f"{STUDIES}/{uuid4()}")).status_code == 404


async def test_list_returns_newest_first(
    integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    await _upload(integration_client, csrf, PDF + b"1", title="first")
    await _upload(integration_client, csrf, PDF + b"2", title="second")

    titles = [s["title"] for s in (await integration_client.get(STUDIES)).json()["studies"]]
    assert titles == ["second", "first"]


async def test_arxiv_import_creates_a_study(
    integration_app: FastAPI,
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=PDF))
    fetcher = ArxivFetcher(create_arxiv_http_client(transport), timeout_s=5)
    integration_app.dependency_overrides[get_arxiv_fetcher] = lambda: fetcher

    response = await integration_client.post(ARXIV, headers=csrf, json={"arxiv_id": "1412.6980"})

    assert response.status_code == 201
    assert response.json()["title"] == "arXiv:1412.6980"
    async with sessions() as session:
        paper = (await session.scalars(select(Paper))).one()
    assert (paper.source, paper.arxiv_id) == ("arxiv", "1412.6980")


async def test_arxiv_response_that_is_not_a_pdf_is_refused(
    integration_app: FastAPI, integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=b"<html>"))
    fetcher = ArxivFetcher(create_arxiv_http_client(transport), timeout_s=5)
    integration_app.dependency_overrides[get_arxiv_fetcher] = lambda: fetcher

    response = await integration_client.post(ARXIV, headers=csrf, json={"arxiv_id": "1412.6980"})
    assert response.status_code == 415


@pytest.mark.parametrize("bad", ["../../admin", "https://evil.example/x.pdf", "1412.6980?a=b"])
async def test_arxiv_route_rejects_injected_ids(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], bad: str
) -> None:
    response = await integration_client.post(ARXIV, headers=csrf, json={"arxiv_id": bad})
    assert response.status_code == 422


async def test_arxiv_import_needs_csrf(
    integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    response = await integration_client.post(ARXIV, json={"arxiv_id": "1412.6980"})
    assert response.status_code == 403


async def test_upload_starts_the_simulated_pipeline_only_when_enabled(
    integration_app: FastAPI,
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    sessions: async_sessionmaker[AsyncSession],
    store: InMemoryArtifactStore,
    integration_settings: Settings,
) -> None:
    off = (await _upload(integration_client, csrf, filename="off.pdf")).json()
    assert off["is_fake"] is False

    integration_app.state.settings = integration_settings.model_copy(
        update={"fake_pipeline_enabled": True}
    )
    on = (await _upload(integration_client, csrf, filename="on.pdf")).json()
    assert on["is_fake"] is True
    async with sessions() as session:
        study = await session.get(Study, UUID(on["id"]))
    assert study is not None
    assert study.max_revisions == 2
    assert study.next_step_at is not None


async def test_a_new_study_takes_its_budget_from_the_setting(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    sessions: async_sessionmaker[AsyncSession],
    integration_settings: Settings,
) -> None:
    """Dec 2026: COMPUTE_STUDY_BUDGET_USD was only the planner's warning; every Study got the
    column default ($2), so raising the setting changed nothing a rule checks."""
    from decimal import Decimal

    integration_settings.compute_study_budget_usd = Decimal("5.00")
    response = await _upload(integration_client, csrf)
    assert response.status_code == 201
    async with sessions() as session:
        study = await session.get(Study, UUID(response.json()["id"]))
    assert study is not None and study.budget_usd == Decimal("5.00")
