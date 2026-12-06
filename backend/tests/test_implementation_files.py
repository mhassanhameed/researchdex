"""The Code tab's read path (UI overhaul defect 1): a Study's generated files, served as text.

Only names in the stored manifest are served, only to the owner, only as text/plain with nosniff.
"""

from __future__ import annotations

import hashlib
import io
import tarfile
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER, get_artifact_store
from app.core.artifacts import InMemoryArtifactStore
from app.db.models import Implementation
from app.studies.execution import split_artifacts_note
from app.studies.implementation_files import MAX_FILE_BYTES
from tests.test_studies import _sign_up, _upload

pytestmark = pytest.mark.integration

type Sessions = async_sessionmaker[AsyncSession]

CODE = "import json\n\n\ndef main(ctx):\n    ctx.log(accuracy=0.97)\n"
EXPERIMENTS = '{"experiments": []}\n'


def _tar(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _manifest(files: dict[str, bytes]) -> list[dict[str, object]]:
    return [
        {"name": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()}
        for n, d in files.items()
    ]


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
def store(integration_app: FastAPI) -> InMemoryArtifactStore:
    fake = InMemoryArtifactStore()
    integration_app.dependency_overrides[get_artifact_store] = lambda: fake
    return fake


@pytest.fixture
async def study(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> tuple[str, str]:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "ada@example.org")}
    created = await _upload(integration_client, csrf, b"%PDF-1.7\n", title="CC1")
    assert created.status_code == 201
    study_id = str(created.json()["id"])
    served = {
        "experiment.py": CODE.encode(),
        "experiments.json": EXPERIMENTS.encode(),
        "weights.bin": b"\x00\xff\xfe binary",
    }
    smuggled = {**served, "secret.py": b"not in the manifest"}
    await store.put_file(
        "bundles/test.tar", io.BytesIO(_tar(smuggled)), content_type="application/x-tar"
    )
    async with sessions.begin() as session:
        row = Implementation(
            study_id=UUID(study_id),
            content_hash="abc",
            object_key="bundles/test.tar",
            files=[
                *_manifest(served),
                {"name": "huge.py", "bytes": MAX_FILE_BYTES + 1, "sha256": "x"},
            ],
            l0_status="passed",
            repair_rounds=0,
        )
        session.add(row)
        await session.flush()
        implementation_id = str(row.id)
    return study_id, implementation_id


def _file(study_id: str, implementation_id: str, name: str) -> str:
    return f"/api/v1/studies/{study_id}/implementation/{implementation_id}/files/{name}"


async def test_the_owner_sees_the_files_and_their_text(
    integration_client: httpx.AsyncClient, study: tuple[str, str]
) -> None:
    study_id, implementation_id = study
    view = await integration_client.get(f"/api/v1/studies/{study_id}/implementation")
    assert view.status_code == 200
    body = view.json()
    assert body["current"]["id"] == implementation_id
    assert {f["name"] for f in body["current"]["files"]} >= {"experiment.py", "experiments.json"}
    assert body["versions"][0]["id"] == implementation_id

    response = await integration_client.get(_file(study_id, implementation_id, "experiment.py"))
    assert response.status_code == 200
    assert response.text == CODE
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]


@pytest.mark.parametrize(
    ("name", "status"),
    [
        ("secret.py", 404),  # in the tar, not in the manifest
        ("..%2Fsecret.py", 404),
        (".hidden", 404),
        ("missing.py", 404),
        ("huge.py", 413),
        ("weights.bin", 415),
    ],
)
async def test_only_manifest_text_files_within_the_cap_are_served(
    integration_client: httpx.AsyncClient, study: tuple[str, str], name: str, status: int
) -> None:
    study_id, implementation_id = study
    response = await integration_client.get(_file(study_id, implementation_id, name))
    assert response.status_code == status


async def test_a_stranger_gets_404(
    integration_client: httpx.AsyncClient, sessions: Sessions, study: tuple[str, str]
) -> None:
    study_id, implementation_id = study
    await _sign_up(integration_client, sessions, "mallory@example.org")
    assert (
        await integration_client.get(f"/api/v1/studies/{study_id}/implementation")
    ).status_code == 404
    response = await integration_client.get(_file(study_id, implementation_id, "experiment.py"))
    assert response.status_code == 404


async def test_a_study_without_code_has_no_current_implementation(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "bob@example.org")}
    created = await _upload(integration_client, csrf, b"%PDF-1.7\n")
    view = await integration_client.get(f"/api/v1/studies/{created.json()['id']}/implementation")
    assert view.json() == {"current": None, "versions": []}


def test_the_artifacts_note_is_split_from_a_real_failure() -> None:
    note = "artifacts: not collected on Modal (the sandbox filesystem ends with its program)"
    assert split_artifacts_note(f"artifacts skipped: {note}") == (None, note)
    assert split_artifacts_note(f"crash: boom | artifacts skipped: {note}") == ("crash: boom", note)
    assert split_artifacts_note("crash: boom") == ("crash: boom", None)
    assert split_artifacts_note(None) == (None, None)
