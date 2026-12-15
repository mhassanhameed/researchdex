"""The Study page's data and target confirmation, end to end on a recording."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER, get_artifact_store
from app.compute.parser_runner import ParserLimits
from app.core.artifacts import InMemoryArtifactStore
from app.core.config import LlmModeName
from app.core.events import EventStore
from app.core.llm import LlmGateway
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import AuditLog, ParameterSet, Study, Target
from app.studies.pipeline import Pipeline, due_real_studies
from tests.test_studies import _sign_up, _upload

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[2]
CC1: Final = (ROOT / "eval" / "synthpapers" / "out" / "cc1_mlp.pdf").read_bytes()
RECORDINGS: Final = Path(__file__).parent / "recordings"

type Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
def store(integration_app: FastAPI) -> InMemoryArtifactStore:
    fake = InMemoryArtifactStore()
    integration_app.dependency_overrides[get_artifact_store] = lambda: fake
    return fake


@pytest.fixture
def pipeline(
    sessions: Sessions, store: InMemoryArtifactStore, event_store: EventStore, tmp_path: Path
) -> Pipeline:
    return Pipeline(
        sessions=sessions,
        events=event_store,
        artifacts=store,
        gateway=LlmGateway(
            sessions,
            mode=LlmModeName.REPLAY,
            recordings=RecordingStore(RECORDINGS / "llm"),
            spend_log=SpendLog(tmp_path / "unused.jsonl"),
            spend_cap_usd=Decimal(0),
            study_token_budget=0,
            client=None,
        ),
        limits=ParserLimits(wall_seconds=30, cpu_seconds=20),
        lease=timedelta(minutes=15),
        max_llm_retries=0,
    )


@pytest.fixture
async def csrf(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> dict[str, str]:
    return {CSRF_HEADER: await _sign_up(integration_client, sessions, "ada@example.org")}


@pytest.fixture
async def study_id(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], pipeline: Pipeline
) -> str:
    response = await _upload(integration_client, csrf, CC1, title="CC1")
    assert response.status_code == 201
    identifier = str(response.json()["id"])
    await pipeline.advance(UUID(identifier))
    return identifier


async def _understanding(client: httpx.AsyncClient, study_id: str) -> dict[str, Any]:
    response = await client.get(f"/api/v1/studies/{study_id}/understanding")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


async def test_a_new_study_has_an_empty_understanding(
    integration_client: httpx.AsyncClient, csrf: dict[str, str]
) -> None:
    created = await _upload(integration_client, csrf, b"%PDF-1.7\n")
    body = await _understanding(integration_client, created.json()["id"])
    assert body["profile"] is None
    assert body["parameters"] == []


async def test_every_reference_in_the_understanding_resolves(
    integration_client: httpx.AsyncClient, study_id: str
) -> None:
    body = await _understanding(integration_client, study_id)

    evidence = {item["id"]: item for item in body["evidence"]}
    stated = [p for p in body["parameters"] if p["label"] == "STATED"]
    assert stated
    for parameter in stated:
        assert parameter["evidence_ids"]
        for evidence_id in parameter["evidence_ids"]:
            assert evidence[evidence_id]["verified"]
            assert evidence[evidence_id]["rects"]
    for target in body["targets"]:
        assert target["evidence_id"] in evidence
    assert body["extraction"]["reused"] is True
    assert body["extraction"]["recorded_at"]
    assert body["figures"][0]["series"]


async def test_the_hidden_learning_rate_reaches_the_ui_as_assumed(
    integration_client: httpx.AsyncClient, study_id: str
) -> None:
    body = await _understanding(integration_client, study_id)
    entry = next(p for p in body["parameters"] if p["path"].endswith("learning_rate"))
    assert entry["label"] == "ASSUMED"
    assert entry["value"] is None


async def test_the_pdf_is_served_to_its_owner_with_safe_headers(
    integration_client: httpx.AsyncClient, study_id: str
) -> None:
    response = await integration_client.get(f"/api/v1/studies/{study_id}/pdf")
    assert response.status_code == 200
    assert response.content == CC1
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("suffix", ["understanding", "pdf"])
async def test_a_stranger_gets_404(
    integration_client: httpx.AsyncClient, sessions: Sessions, study_id: str, suffix: str
) -> None:
    await _sign_up(integration_client, sessions, "mallory@example.org")
    response = await integration_client.get(f"/api/v1/studies/{study_id}/{suffix}")
    assert response.status_code == 404


async def _confirm(
    client: httpx.AsyncClient, study_id: str, csrf: dict[str, str], target_ids: list[str]
) -> httpx.Response:
    return await client.post(
        f"/api/v1/studies/{study_id}/targets/confirm",
        headers=csrf,
        json={"target_ids": target_ids},
    )


async def test_confirmation_moves_to_planning_which_is_then_due(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    study_id: str,
    sessions: Sessions,
    pipeline: Pipeline,
) -> None:
    body = await _understanding(integration_client, study_id)
    chosen = [target["id"] for target in body["targets"]][:2]

    response = await _confirm(integration_client, study_id, csrf, chosen)

    assert response.status_code == 200
    assert response.json()["status"] == "PLANNING"
    after = await _understanding(integration_client, study_id)
    confirmed = [t["id"] for t in after["targets"] if t["confirmed_at"]]
    assert sorted(confirmed) == sorted(chosen)
    async with sessions() as session:
        audit = await session.scalar(
            select(AuditLog).where(AuditLog.action == "study.targets_confirmed")
        )
    assert audit is not None
    # Stage 3: PLANNING is a pipeline step now. A pipeline without execution leaves it there.
    assert await due_real_studies(sessions) == [UUID(study_id)]
    await pipeline.advance(UUID(study_id))
    async with sessions() as session:
        study = await session.get(Study, UUID(study_id))
    assert study is not None
    assert study.status == "PLANNING"


async def test_confirmation_needs_csrf(
    integration_client: httpx.AsyncClient, study_id: str
) -> None:
    response = await _confirm(integration_client, study_id, {}, [str(uuid4())])
    assert response.status_code == 403


async def test_another_studys_target_is_refused(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], study_id: str
) -> None:
    response = await _confirm(integration_client, study_id, csrf, [str(uuid4())])
    assert response.status_code == 400
    body = await integration_client.get(f"/api/v1/studies/{study_id}")
    assert body.json()["status"] == "AWAITING_INPUT"


async def test_a_target_that_cannot_be_tested_cannot_be_confirmed(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    study_id: str,
    sessions: Sessions,
) -> None:
    body = await _understanding(integration_client, study_id)
    target_id = body["targets"][0]["id"]
    async with sessions.begin() as session:
        target = await session.get(Target, UUID(target_id))
        assert target is not None
        target.testable = False
    assert (await _confirm(integration_client, study_id, csrf, [target_id])).status_code == 400


async def test_confirming_twice_is_a_conflict(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], study_id: str
) -> None:
    body = await _understanding(integration_client, study_id)
    chosen = [body["targets"][0]["id"]]
    assert (await _confirm(integration_client, study_id, csrf, chosen)).status_code == 200
    assert (await _confirm(integration_client, study_id, csrf, chosen)).status_code == 409


async def test_a_stranger_cannot_confirm(
    integration_client: httpx.AsyncClient, sessions: Sessions, study_id: str
) -> None:
    token = await _sign_up(integration_client, sessions, "mallory@example.org")
    response = await _confirm(integration_client, study_id, {CSRF_HEADER: token}, [str(uuid4())])
    assert response.status_code == 404


# ---------------------------------------------------------------- Stage 6: add a target
async def _add(
    client: httpx.AsyncClient, study_id: str, csrf: dict[str, str], **fields: Any
) -> httpx.Response:
    body = {
        "description": "32-unit network final test accuracy",
        "metric": "test accuracy",
        "value": "66.94",
        "page": 2,
        "quote": "the network with 32 units reaches 66.94 percent",
        **fields,
    }
    return await client.post(f"/api/v1/studies/{study_id}/targets", headers=csrf, json=body)


async def test_an_owner_adds_a_target_whose_quote_and_value_code_verifies(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    study_id: str,
    sessions: Sessions,
    pipeline: Pipeline,
) -> None:
    response = await _add(integration_client, study_id, csrf)
    assert response.status_code == 201, response.text
    added = response.json()
    assert added["origin"] == "user" and added["observed"] == {"value": 66.94}
    body = await _understanding(integration_client, study_id)
    assert added["id"] in {t["id"] for t in body["targets"]}
    evidence = {e["id"]: e for e in body["evidence"]}
    assert evidence[added["evidence_id"]]["verified"] is True
    async with sessions() as session:
        audit = await session.scalar(
            select(AuditLog).where(AuditLog.action == "study.target_added")
        )
    assert audit is not None and audit.data["value"] == "66.94"
    # The Coder sees it next to the Extractor's targets, with its verified evidence.
    checked = await pipeline._checked(UUID(study_id))
    assert checked.targets[-1].description == "32-unit network final test accuracy"
    assert UUID(added["evidence_id"]) in {q.id for q in checked.evidence}


async def test_a_target_whose_quote_or_value_is_not_on_the_page_is_refused(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], study_id: str, sessions: Sessions
) -> None:
    wrong_value = await _add(integration_client, study_id, csrf, value="99.9")
    invented = await _add(
        integration_client, study_id, csrf, quote="the network with 32 units reaches 99.90 percent"
    )
    wrong_page = await _add(integration_client, study_id, csrf, page=1)
    for response in (wrong_value, invented, wrong_page):
        assert response.status_code == 422 or response.status_code == 400, response.text
        assert "not added" in response.text
    async with sessions() as session:
        users = (await session.scalars(select(Target).where(Target.origin == "user"))).all()
    assert users == []


async def test_targets_cannot_be_added_after_confirmation_or_by_a_stranger(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], study_id: str
) -> None:
    body = await _understanding(integration_client, study_id)
    await _confirm(integration_client, study_id, csrf, [body["targets"][0]["id"]])
    late = await _add(integration_client, study_id, csrf)
    assert late.status_code == 409
    assert (await _add(integration_client, study_id, {})).status_code == 403


# ---------------------------------------------------------------- Stage 6: add a ledger value
async def _add_value(
    client: httpx.AsyncClient, study_id: str, csrf: dict[str, str], **fields: Any
) -> httpx.Response:
    body = {
        "path": "optimization.epochs",
        "value": "40",
        "page": 1,
        "quote": "We optimise with Adam using a batch size of 64 for 40 epochs",
        **fields,
    }
    return await client.post(f"/api/v1/studies/{study_id}/parameters", headers=csrf, json=body)


async def test_an_owner_adds_a_stated_value_in_a_new_ledger_set(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    study_id: str,
    sessions: Sessions,
    pipeline: Pipeline,
) -> None:
    response = await _add_value(integration_client, study_id, csrf)
    assert response.status_code == 201, response.text
    added = response.json()
    assert added["label"] == "STATED" and added["value"] == 40
    body = await _understanding(integration_client, study_id)
    assert {p["path"]: p["label"] for p in body["parameters"]}["optimization.epochs"] == "STATED"
    async with sessions() as session:
        sets = (
            await session.scalars(
                select(ParameterSet).where(ParameterSet.study_id == UUID(study_id))
            )
        ).all()
    assert sorted(s.created_reason for s in sets) == ["extraction", "owner added from the paper"]
    checked = await pipeline._checked(UUID(study_id))
    entry = next(e for e in checked.ledger if e.path == "optimization.epochs")
    assert entry.label.value == "STATED" and entry.value == 40.0


async def test_a_value_the_quote_does_not_support_is_refused(
    integration_client: httpx.AsyncClient, csrf: dict[str, str], study_id: str
) -> None:
    for fields in ({"value": "50"}, {"page": 2}, {"path": "Bad Path"}):
        response = await _add_value(integration_client, study_id, csrf, **fields)
        assert response.status_code in {400, 422}, (fields, response.text)


async def test_an_owner_value_never_silently_replaces_a_conflicting_stated_one(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    study_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Science audit M-5: two stated values that disagree are for a person to resolve."""
    from app.spec.checks import check_user_parameter
    from app.studies import understanding

    first = await _add_value(integration_client, study_id, csrf)  # epochs = 40, STATED
    assert first.status_code == 201, first.text

    def disagreeing(*args: Any, **kwargs: Any) -> Any:  # a second quote stating 50 epochs
        result = check_user_parameter(*args, **kwargs)
        assert not isinstance(result, str)
        entry, quotes = result
        return entry.model_copy(update={"value": 50.0}), quotes

    monkeypatch.setattr(understanding, "check_user_parameter", disagreeing)
    second = await _add_value(integration_client, study_id, csrf)
    assert second.status_code in {400, 422} and "conflict" in second.text


# ---------------------------------------------------------------- Stage 7: operator additions
async def test_an_operators_additions_and_confirmation_are_never_the_owners(
    study_id: str, sessions: Sessions, pipeline: Pipeline, store: InMemoryArtifactStore
) -> None:
    """U-S6-5 decision: what an automation agent adds or confirms on the owner's account is
    recorded as the operator's (origin "operator", confirmed_actor), stays STATED only with a
    code-verified quote, and is never USER_CONFIRMED."""
    from app.contracts.understanding import AddParameterRequest, AddTargetRequest
    from app.db.models import Parameter
    from app.studies.understanding import add_parameter, add_target, confirm_targets

    operator = "operator-script"
    async with sessions() as session:
        study = await session.get(Study, UUID(study_id))
        assert study is not None
        owner = study.owner_id
        target = await add_target(
            session, store, owner_id=owner, study_id=study.id, actor=operator,
            request=AddTargetRequest.model_validate({
                "description": "32-unit network final test accuracy", "metric": "accuracy",
                "split": "test", "value": "66.94", "page": 2, "primary": True,
                "quote": "the network with 32 units reaches 66.94 percent",
            }),
        )  # fmt: skip
        value = await add_parameter(
            session, store, owner_id=owner, study_id=study.id, actor=operator,
            request=AddParameterRequest.model_validate({
                "path": "optimization.epochs", "value": "40", "page": 1,
                "quote": "We optimise with Adam using a batch size of 64 for 40 epochs",
            }),
        )  # fmt: skip
        assert target.origin == "operator" and value.origin == "operator"
        assert value.label == "STATED" and value.evidence_ids
        assert "operator operator-script" in (value.rationale or "")
        await confirm_targets(
            session, pipeline.events, owner_id=owner, study_id=study.id,
            target_ids=[target.id], actor=operator,
        )  # fmt: skip
    async with sessions() as session:
        stored = await session.get(Target, target.id)
        labels = set((await session.scalars(select(Parameter.label))).all())
        audits = (
            await session.scalars(
                select(AuditLog).where(
                    AuditLog.action.in_(
                        ["study.target_added", "study.parameter_added", "study.targets_confirmed"]
                    )
                )
            )
        ).all()
    assert stored is not None and stored.confirmed_actor == operator
    assert "USER_CONFIRMED" not in labels
    assert {a.data["actor"] for a in audits} == {operator}
    # The Coder still sees the operator's additions (with their verified evidence).
    checked = await pipeline._checked(UUID(study_id))
    assert any(t.description == "32-unit network final test accuracy" for t in checked.targets)
    assert next(e for e in checked.ledger if e.path == "optimization.epochs").value == 40.0


async def test_confirming_some_targets_stores_a_generated_run_scope(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    study_id: str,
    sessions: Sessions,
) -> None:
    """Dec 2026: confirmed targets define the run scope when a testable primary is left out."""
    from app.codegen.scopes import NOT_SELECTED, is_generated

    body = await _understanding(integration_client, study_id)
    testable = [t for t in body["targets"] if t["testable"]]
    assert len(testable) >= 2
    left_out = next(t for t in testable if t["primary"])
    chosen = next(t for t in testable if t["id"] != left_out["id"])
    testable = [chosen, *(t for t in testable if t["id"] != chosen["id"])]
    response = await _confirm(integration_client, study_id, csrf, [chosen["id"]])
    assert response.status_code == 200
    async with sessions() as session:
        study = await session.get(Study, UUID(study_id))
        audit = await session.scalar(
            select(AuditLog).where(AuditLog.action == "study.targets_confirmed")
        )
    assert study is not None and is_generated(study.run_scope)
    assert study.run_scope is not None
    assert chosen["description"].rstrip(".") in study.run_scope
    assert all(t["description"].rstrip(".") not in study.run_scope for t in testable[1:])
    assert NOT_SELECTED in study.run_scope
    assert audit is not None and audit.data["run_scope"] == study.run_scope


async def test_keeping_the_default_selection_sets_no_run_scope(
    integration_client: httpx.AsyncClient,
    csrf: dict[str, str],
    study_id: str,
    sessions: Sessions,
) -> None:
    """CI, 15 Dec 2026: the form ticks every testable primary target; confirming exactly those
    is not a selection, so no scope is generated (and recorded Coder conversations replay)."""
    body = await _understanding(integration_client, study_id)
    primaries = [t["id"] for t in body["targets"] if t["testable"] and t["primary"]]
    assert primaries and len(primaries) < len([t for t in body["targets"] if t["testable"]])
    response = await _confirm(integration_client, study_id, csrf, primaries)
    assert response.status_code == 200
    async with sessions() as session:
        study = await session.get(Study, UUID(study_id))
    assert study is not None and study.run_scope is None
