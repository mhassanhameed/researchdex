"""Paper overview and questions, end to end on recordings (UI overhaul Phase 4).

Upload CC1 → extraction (replay) → the worker writes the overview from the recording, checked by
code → a suggested question is answered with verified sentences → an unrelated question gets
"not found" without any model call.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Final
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import LlmModeName
from app.core.llm import LlmGateway
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import ModelCall, PaperOverview
from app.studies.overview import Assistant, due_overviews, due_questions
from app.studies.pipeline import Pipeline
from tests.test_studies import _sign_up, _upload
from tests.test_understanding_api import CC1, Sessions, pipeline, sessions, store  # noqa: F401

pytestmark = pytest.mark.integration

RECORDINGS: Final = Path(__file__).parent / "recordings"


@pytest.fixture
def assistant(sessions: Sessions, pipeline: Pipeline, tmp_path: Path) -> Assistant:  # noqa: F811
    gateway = LlmGateway(
        sessions,
        mode=LlmModeName.REPLAY,
        recordings=RecordingStore(RECORDINGS / "llm"),
        spend_log=SpendLog(tmp_path / "unused.jsonl"),
        spend_cap_usd=Decimal(0),
        study_token_budget=10_000_000,
        client=None,
    )
    return Assistant(sessions, pipeline.artifacts, gateway)


async def test_overview_and_questions_come_only_from_the_paper(
    integration_client: httpx.AsyncClient,
    sessions: Sessions,  # noqa: F811
    pipeline: Pipeline,  # noqa: F811
    assistant: Assistant,
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "ada@example.org")}
    study_id = (await _upload(integration_client, csrf, CC1, title="CC1")).json()["id"]
    await pipeline.advance(UUID(study_id))  # ingest + extraction (replay)

    pending = (await integration_client.get(f"/api/v1/studies/{study_id}/overview")).json()
    assert pending["status"] == "pending"
    for overview_id in await due_overviews(sessions):
        await assistant.overview(overview_id)

    body = (await integration_client.get(f"/api/v1/studies/{study_id}/overview")).json()
    assert body["status"] == "ready"
    content = body["content"]
    claims = content["summary"] + content["did"] + content["found"]
    assert any(c["verified"] for c in claims)
    for claim in claims:
        # verified ⇔ a page quote and an evidence id; never a model-written quote
        assert claim["verified"] == (claim["evidence_id"] is not None)
        assert claim["verified"] == (claim["quote"] is not None)
    found = next(c for c in content["found"] if "84.91" in c["text"])
    assert found["verified"] and "84.91" in found["quote"]
    assert content["questions"]

    # the cited evidence resolves on the understanding endpoint (page links work)
    understanding = (
        await integration_client.get(f"/api/v1/studies/{study_id}/understanding")
    ).json()
    known = {e["id"] for e in understanding["evidence"]}
    assert found["evidence_id"] in known

    question = "How many random seeds were used for each configuration?"
    assert question in content["questions"]
    asked = await integration_client.post(
        f"/api/v1/studies/{study_id}/questions", headers=csrf, json={"question": question}
    )
    assert asked.status_code == 202 and asked.json()["status"] == "pending"
    unrelated = await integration_client.post(
        f"/api/v1/studies/{study_id}/questions",
        headers=csrf,
        json={"question": "quantum chromodynamics lattice gauge"},
    )
    async with sessions() as session:
        calls_before = len((await session.scalars(select(ModelCall))).all())
    for question_id in await due_questions(sessions):
        await assistant.answer(question_id)

    answered = (
        await integration_client.get(f"/api/v1/studies/{study_id}/questions/{asked.json()['id']}")
    ).json()
    assert answered["status"] == "answered" and answered["found"] is True
    assert answered["answer"] and all(
        s["verified"] and s["evidence_id"] for s in answered["answer"]
    )
    assert any("3" in s["quote"] for s in answered["answer"])

    refused = (
        await integration_client.get(
            f"/api/v1/studies/{study_id}/questions/{unrelated.json()['id']}"
        )
    ).json()
    assert refused["status"] == "answered" and refused["found"] is False and refused["answer"] == []
    async with sessions() as session:
        calls_after = len((await session.scalars(select(ModelCall))).all())
    assert calls_after == calls_before + 1  # only the related question reached the gateway

    # a stranger sees nothing
    await _sign_up(integration_client, sessions, "mallory@example.org")
    for path in ("overview", "questions"):
        stranger = await integration_client.get(f"/api/v1/studies/{study_id}/{path}")
        assert stranger.status_code == 404


async def test_the_overview_is_stored_once_per_paper(
    integration_client: httpx.AsyncClient,
    sessions: Sessions,  # noqa: F811
    pipeline: Pipeline,  # noqa: F811
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "bob@example.org")}
    for title in ("one", "two"):
        study_id = (await _upload(integration_client, csrf, CC1, title=title)).json()["id"]
        await pipeline.advance(UUID(study_id))
    async with sessions() as session:
        rows = (await session.scalars(select(PaperOverview))).all()
    assert len(rows) == 1


async def test_queueing_an_overview_twice_never_fails(
    sessions: Sessions,  # noqa: F811
    integration_client: httpx.AsyncClient,
    pipeline: Pipeline,  # noqa: F811
) -> None:
    """Review M1: papers are shared, so two Studies may queue the same overview at once."""
    from app.db.models import Study
    from app.studies.overview import ensure_overview

    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "cy@example.org")}
    study_id = (await _upload(integration_client, csrf, CC1, title="x")).json()["id"]
    async with sessions.begin() as session:
        study = await session.get(Study, UUID(study_id))
        assert study is not None
        await ensure_overview(session, study)
        await ensure_overview(session, study)
    async with sessions.begin() as session:
        study = await session.get(Study, UUID(study_id))
        assert study is not None
        await ensure_overview(session, study)
    async with sessions() as session:
        assert len((await session.scalars(select(PaperOverview))).all()) == 1
