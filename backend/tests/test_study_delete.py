"""Deleting Studies (UI round 2): ownership, stop-and-delete, shared objects, quotas, bulk."""

from __future__ import annotations

import io
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER
from app.compute.fake import FakeBackend
from app.core.artifacts import InMemoryArtifactStore
from app.core.config import Settings
from app.core.errors import NotFoundError, QuotaExceededError
from app.db.models import (
    AuditLog,
    ComputeLedgerEntry,
    DeletedStudy,
    EventRecord,
    Implementation,
    ModelCall,
    Paper,
    PaperOverview,
    Report,
    Revision,
    Run,
    Study,
    User,
)
from app.main import create_app
from app.studies import deletion
from app.studies.deletion import Deleter, StudyActiveError, due_deletions
from app.studies.execution import owner_quota_refusal
from app.studies.pipeline import Pipeline, due_real_studies
from app.studies.service import get_study
from tests.test_execution_pipeline import (
    _approve,
    _billing,
    _runs,
    _study,
    backend,
    pipeline,
    settings,
)
from tests.test_llm_gateway import FakeClient, _gateway, _request
from tests.test_reports_api import _classified_study
from tests.test_studies import PDF, STUDIES, _sign_up, _upload, sessions, store

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings", "store"]

type Sessions = async_sessionmaker[AsyncSession]
OTHER_PDF = b"%PDF-1.7\nanother paper entirely\n"


async def _count(sessions: Sessions, model: type) -> int:
    async with sessions() as session:
        return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def _new(
    client: httpx.AsyncClient,
    csrf: dict[str, str],
    content: bytes = PDF,
    *,
    sessions: Sessions | None = None,
) -> UUID:
    """A new Study. With `sessions` it is made quiet (a new one is CREATED: about to be read)."""
    response = await _upload(client, csrf, content)
    assert response.status_code == 201, response.text
    study_id = UUID(response.json()["id"])
    if sessions is not None:
        async with sessions.begin() as session:
            row = await session.get(Study, study_id)
            assert row is not None
            row.status = "FAILED"
    return study_id


# ---------------------------------------------------------------- owner, stranger, CSRF
async def test_only_the_owner_deletes_and_the_study_is_gone_with_an_audit_record(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    owner = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    study_id = await _new(integration_client, owner, sessions=sessions)
    async with sessions.begin() as session:
        session.add(Revision(study_id=study_id, number=1))

    no_csrf = await integration_client.delete(f"{STUDIES}/{study_id}")
    assert no_csrf.status_code == 403

    stranger = {CSRF_HEADER: await _sign_up(integration_client, sessions, "other@example.org")}
    refused = await integration_client.delete(f"{STUDIES}/{study_id}", headers=stranger)
    assert refused.status_code == 404
    assert await _count(sessions, Study) == 1

    # back to the owner's session
    login = await integration_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.org", "password": "correct horse battery"},
    )
    owner = {CSRF_HEADER: login.json()["csrf_token"]}
    done = await integration_client.delete(f"{STUDIES}/{study_id}", headers=owner)
    assert done.status_code == 200, done.text
    assert done.json() == {"id": str(study_id), "title": "adam", "outcome": "deleted"}

    assert (await integration_client.get(f"{STUDIES}/{study_id}")).status_code == 404
    assert (await integration_client.get(STUDIES)).json() == {"studies": []}
    again = await integration_client.delete(f"{STUDIES}/{study_id}", headers=owner)
    assert again.status_code == 404
    assert await _count(sessions, Study) == 0
    assert await _count(sessions, Revision) == 0
    assert await _count(sessions, Paper) == 0  # nothing else used the paper
    assert store.objects == {}
    async with sessions() as session:
        audit = (
            await session.scalars(select(AuditLog).where(AuditLog.action == "study.deleted"))
        ).one()
        user = await session.scalar(select(User).where(User.email == "owner@example.org"))
        tombstone = await session.get(DeletedStudy, study_id)
    assert user is not None and audit.user_id == user.id and audit.target == str(study_id)
    assert audit.data["title"] == "adam"
    assert audit.data["removed"]["revisions"] == 1
    assert audit.data["paper_removed"] is True
    assert tombstone is not None and tombstone.owner_id == user.id


# ---------------------------------------------------------------- shared objects
async def test_a_paper_shared_with_another_study_is_kept_until_the_last_one_goes(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    first = await _new(integration_client, csrf, sessions=sessions)
    second = await _new(
        integration_client, csrf, sessions=sessions
    )  # the same PDF: one paper row, one object
    async with sessions.begin() as session:
        paper = (await session.scalars(select(Paper))).one()
        session.add(PaperOverview(paper_id=paper.id, study_id=first, status="ready"))
        session.add(
            ModelCall(
                purpose="extract",
                provider="anthropic",
                model="m",
                prompt_hash="h" * 64,
                response={"answer": "from the paper"},
                study_id=first,
                paper_id=paper.id,
            )
        )
    await store.put_file(f"parsed/{paper.sha256}.v1.json", io.BytesIO(b"{}"), content_type="x")

    assert (await integration_client.delete(f"{STUDIES}/{first}", headers=csrf)).status_code == 200
    assert await _count(sessions, Paper) == 1
    assert await _count(sessions, PaperOverview) == 1
    assert paper.object_key in store.objects
    assert (await integration_client.get(f"{STUDIES}/{second}/pdf")).content == PDF
    async with sessions() as session:
        call = (await session.scalars(select(ModelCall))).one()
    assert call.response == {"answer": "from the paper"}  # still the cache for `second`

    assert (await integration_client.delete(f"{STUDIES}/{second}", headers=csrf)).status_code == 200
    assert await _count(sessions, Paper) == 0
    assert await _count(sessions, PaperOverview) == 0
    assert store.objects == {}
    async with sessions() as session:
        call = (await session.scalars(select(ModelCall))).one()
    assert call.response is None and call.study_id is None  # the cost row stays, not the content


async def test_cached_objects_are_kept_while_another_study_refers_to_them(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    first = await _new(integration_client, csrf, sessions=sessions)
    second = await _new(integration_client, csrf, OTHER_PDF, sessions=sessions)
    code = "implementations/samehash.tar"
    async with sessions.begin() as session:
        revisions = [Revision(study_id=first, number=1), Revision(study_id=second, number=1)]
        session.add_all(revisions)
        for study_id in (first, second):
            session.add(Implementation(study_id=study_id, content_hash="samehash", object_key=code))
        await session.flush()
        origin = Run(
            revision_id=revisions[0].id,
            study_id=first,
            status="DONE",
            backend="docker",
            hardware={"cpu": 2},
            ended_at=datetime(2026, 11, 13, 12, 50, tzinfo=UTC),
        )
        session.add(origin)
        await session.flush()
        origin.log_object_key = f"runs/{origin.id}/log/"
        reuse = Run(
            revision_id=revisions[1].id,
            study_id=second,
            status="DONE",
            reused_from_run_id=origin.id,
            log_object_key=origin.log_object_key,
        )
        own = Run(revision_id=revisions[0].id, study_id=first, status="DONE")
        session.add_all([reuse, own])
    shared_log = f"runs/{origin.id}/log/stdout.txt"
    own_log = f"runs/{own.id}/artifacts/abc"
    package = f"packages/{revisions[0].id}/digest.tar.gz"
    for key in (code, shared_log, own_log, package):
        await store.put_file(key, io.BytesIO(b"x"), content_type="x")

    assert (await integration_client.delete(f"{STUDIES}/{first}", headers=csrf)).status_code == 200
    assert code in store.objects  # the other Study's code is the same archive
    assert shared_log in store.objects  # the other Study's reused run reads this log
    assert own_log not in store.objects
    assert package not in store.objects

    # Non-negotiable 7: the reused run still says where its result came from, with the source
    # run's own date and hardware, though the source run is gone with its Study.
    async with sessions() as session:
        kept = await session.get(Run, reuse.id)
        assert kept is not None and kept.reused_from_run_id is None
        assert kept.reuse_origin == {
            "run_id": str(origin.id),
            "ended_at": "2026-11-13T12:50:00+00:00",
            "hardware": {"cpu": 2},
            "backend": "docker",
        }
    shown = (await integration_client.get(f"{STUDIES}/{second}/runs/{reuse.id}")).json()
    assert shown["reused_from"]["run_id"] == str(origin.id)
    assert shown["reused_from"]["label"] == (
        f"reused from run {str(origin.id)[:8]}, since deleted (2026-11-13 12:50 UTC, docker, 2 CPU)"
    )

    assert (await integration_client.delete(f"{STUDIES}/{second}", headers=csrf)).status_code == 200
    assert store.objects == {}


# ---------------------------------------------------------------- share links
async def test_a_share_link_stops_working_when_its_study_is_deleted(
    integration_client: httpx.AsyncClient,
    integration_app: FastAPI,
    sessions: Sessions,
    store: InMemoryArtifactStore,
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    study_id = await _classified_study(integration_client, sessions, csrf)
    shared = await integration_client.post(f"{STUDIES}/{study_id}/report/share", headers=csrf)
    token = shared.json()["token"]
    assert (await integration_client.get(f"/api/v1/shared/{token}")).status_code == 200

    gone = await integration_client.delete(f"{STUDIES}/{study_id}?stop=true", headers=csrf)
    assert gone.status_code == 200
    assert (await integration_client.get(f"/api/v1/shared/{token}")).status_code == 404
    assert await _count(sessions, Report) == 0


# ---------------------------------------------------------------- active Studies
async def test_a_working_study_needs_stop_and_a_quiet_one_does_not(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    study_id = await _new(integration_client, csrf, sessions=sessions)
    async with sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.status = "EXTRACTING"

    refused = await integration_client.delete(f"{STUDIES}/{study_id}", headers=csrf)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "study_active"
    assert await _count(sessions, Study) == 1

    # No sandbox and no worker lease: nothing to stop, so it goes at once.
    done = await integration_client.delete(f"{STUDIES}/{study_id}?stop=true", headers=csrf)
    assert done.status_code == 200 and done.json()["outcome"] == "deleted"
    async with sessions() as session:
        audit = (
            await session.scalars(select(AuditLog).where(AuditLog.action == "study.deleted"))
        ).one()
    assert audit.data["stopped"] is True


async def test_a_step_in_flight_finishes_before_the_study_is_removed(
    integration_client: httpx.AsyncClient,
    integration_app: FastAPI,
    sessions: Sessions,
    store: InMemoryArtifactStore,
) -> None:
    """A worker holds the lease (a model call may be in flight): the Study is hidden at once,
    its share link dies at once, and it is removed only when the lease is free."""
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    study_id = await _classified_study(integration_client, sessions, csrf)
    token = (
        await integration_client.post(f"{STUDIES}/{study_id}/report/share", headers=csrf)
    ).json()["token"]
    async with sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.status = "GENERATING"
        row.lease_expires_at = datetime(2999, 1, 1, tzinfo=UTC)
        row.lease_token = uuid4()

    done = await integration_client.delete(f"{STUDIES}/{study_id}?stop=true", headers=csrf)
    assert done.status_code == 200 and done.json()["outcome"] == "stopping"
    assert (await integration_client.get(f"{STUDIES}/{study_id}")).status_code == 404
    assert (await integration_client.get(STUDIES)).json() == {"studies": []}
    assert (await integration_client.get(f"{STUDIES}/{study_id}/report")).status_code == 404
    assert (await integration_client.get(f"/api/v1/shared/{token}")).status_code == 404
    async with sessions() as session:
        row = await session.get(Study, study_id)
        assert row is not None and row.status == "CANCELLED"
        assert row.delete_requested_at is not None
    assert await due_deletions(sessions) == []  # the lease is live
    assert await due_real_studies(sessions) == []

    deleter = Deleter(
        sessions=sessions,
        artifacts=store,
        execution=None,
        inference=None,
        lease=deletion.RETRY,
    )
    assert await deleter.run(study_id) is False  # still leased: nothing happens
    async with sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.lease_expires_at = datetime(2000, 1, 1, tzinfo=UTC)
    assert await due_deletions(sessions) == [study_id]
    assert await deleter.run(study_id) is True
    assert await _count(sessions, Study) == 0
    assert await _count(sessions, EventRecord) == 0


async def test_stop_and_delete_cancels_the_runs_settles_their_cost_and_then_removes_the_study(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc5_fabricated", sha="d" * 64)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    backend.pending_submits = 4  # the first run's sandbox is still being created
    await pipeline.advance(study_id)
    queued = [r for r in await _runs(pipeline, study_id) if r.status == "QUEUED"]
    assert queued and queued[0].sandbox_ref is None
    async with pipeline.sessions.begin() as session:  # the step above ended: no live lease
        row = await session.get(Study, study_id)
        assert row is not None
        row.lease_expires_at = row.lease_token = None

    async with pipeline.sessions() as session:
        with pytest.raises(StudyActiveError):
            await deletion.request_delete(
                session,
                pipeline.events,
                pipeline.artifacts,
                owner_id=owner,
                study_id=study_id,
                stop=False,
            )
    async with pipeline.sessions() as session:
        asked = await deletion.request_delete(
            session,
            pipeline.events,
            pipeline.artifacts,
            owner_id=owner,
            study_id=study_id,
            stop=True,
        )
    assert asked.outcome.value == "stopping"
    async with pipeline.sessions() as session:
        with pytest.raises(NotFoundError):
            await get_study(session, owner_id=owner, study_id=study_id)

    await pipeline.advance(study_id)  # the pipeline no longer touches it
    assert [r.status for r in await _runs(pipeline, study_id) if r.id == queued[0].id] == ["QUEUED"]

    assert pipeline.execution is not None
    deleter = Deleter(
        sessions=pipeline.sessions,
        artifacts=pipeline.artifacts,
        execution=pipeline.execution,
        inference=None,
        lease=pipeline.lease,
    )
    assert await deleter.run(study_id) is False  # the sandbox may still appear: not removed yet
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.next_step_at = None  # the retry delay
    gone = False
    for _ in range(8):
        gone = await deleter.run(study_id)
        if gone:
            break
        async with pipeline.sessions.begin() as session:
            row = await session.get(Study, study_id)
            assert row is not None
            row.next_step_at = None
    assert gone

    # The sandbox that was being created was handed back and stopped; none is left running.
    assert not backend.creating(str(queued[0].id))
    assert not [box for box in backend.sandboxes.values() if not box.cancelled and not box.cleaned]
    async with pipeline.sessions() as session:
        assert await session.get(Study, study_id) is None
        assert not (await session.scalars(select(Run))).all()
        ledger = (await session.scalars(select(ComputeLedgerEntry))).all()
        audit = (
            await session.scalars(select(AuditLog).where(AuditLog.action == "study.deleted"))
        ).one()
    # The sandbox it had is charged, and the charge stays with its owner after the delete.
    charged = [row for row in ledger if row.usd > 0]
    assert charged and all(row.study_id is None and row.owner_id == owner for row in ledger)
    assert backend.reaped_wall_s in [row.detail.get("wall_s") for row in charged]
    assert audit.data["stopped"] is True and audit.data["removed"]["runs"] >= 1


# ---------------------------------------------------------------- quotas
@pytest.fixture
async def limited(integration_settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app: FastAPI = create_app(integration_settings.model_copy(update={"quota_studies_per_day": 2}))
    memory = InMemoryArtifactStore()
    from app.api.deps import get_artifact_store

    app.dependency_overrides[get_artifact_store] = lambda: memory
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            yield http


async def test_deleting_a_study_does_not_give_back_the_new_study_quota(
    limited: httpx.AsyncClient, sessions: Sessions
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(limited, sessions, "quota@example.org")}
    first = await _new(limited, csrf, sessions=sessions)
    await _new(limited, csrf, OTHER_PDF)
    assert (await _upload(limited, csrf)).status_code == 429

    assert (await limited.delete(f"{STUDIES}/{first}", headers=csrf)).status_code == 200
    still = await _upload(limited, csrf)
    assert still.status_code == 429
    assert still.json()["error"]["code"] == "quota_exceeded"


async def test_deleting_a_study_does_not_give_back_compute_or_token_quota(
    integration_client: httpx.AsyncClient,
    sessions: Sessions,
    store: InMemoryArtifactStore,
    tmp_path: Path,
) -> None:
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    spent = await _new(integration_client, csrf, sessions=sessions)
    other = await _new(integration_client, csrf, OTHER_PDF, sessions=sessions)
    async with sessions() as session:
        owner = await session.scalar(select(User.id).where(User.email == "owner@example.org"))
    assert owner is not None
    gateway = _gateway(sessions, tmp_path, FakeClient())
    gateway._owner_tokens_per_day = 17_500  # one call fits, a second one does not
    await gateway.call(_request(study_id=spent))
    async with sessions.begin() as session:
        session.add(
            ComputeLedgerEntry(study_id=spent, provider="modal", usd=Decimal("2.90"), basis="t")
        )

    async def compute_refusal() -> str | None:
        async with sessions() as session:
            return await owner_quota_refusal(session, owner, Decimal("0.50"), limit=Decimal("3"))

    assert "daily compute quota" in (await compute_refusal() or "")
    assert (await integration_client.delete(f"{STUDIES}/{spent}", headers=csrf)).status_code == 200

    assert "daily compute quota" in (await compute_refusal() or "")
    with pytest.raises(QuotaExceededError, match="daily model token quota"):
        await gateway.call(_request(study_id=other, feedback="another study"))
    async with sessions() as session:
        calls = (await session.scalars(select(ModelCall).where(ModelCall.cached.is_(False)))).all()
        ledger = (await session.scalars(select(ComputeLedgerEntry))).one()
    assert [(c.study_id, c.owner_id) for c in calls] == [(None, owner)]
    assert calls[0].cost_usd > 0
    assert (ledger.study_id, ledger.owner_id, ledger.usd) == (None, owner, Decimal("2.90"))


# ---------------------------------------------------------------- bulk
async def test_a_bulk_delete_reports_each_study_and_one_failure_does_not_stop_the_rest(
    integration_client: httpx.AsyncClient, sessions: Sessions, store: InMemoryArtifactStore
) -> None:
    theirs_csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "them@example.org")}
    theirs = await _new(integration_client, theirs_csrf, OTHER_PDF, sessions=sessions)
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    quiet = await _new(integration_client, csrf, sessions=sessions)
    working = await _new(integration_client, csrf, sessions=sessions)
    async with sessions.begin() as session:
        row = await session.get(Study, working)
        assert row is not None
        row.status = "EXECUTING"
    unknown = uuid4()

    response = await integration_client.post(
        f"{STUDIES}/delete",
        headers=csrf,
        json={"ids": [str(quiet), str(theirs), str(working), str(unknown), str(quiet)]},
    )
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [(r["id"], r["outcome"]) for r in results] == [
        (str(quiet), "deleted"),
        (str(theirs), "not_found"),
        (str(working), "active"),
        (str(unknown), "not_found"),
    ]
    assert results[0]["title"] == "adam" and results[1]["title"] is None
    async with sessions() as session:
        left = set((await session.scalars(select(Study.id))).all())
    assert left == {theirs, working}

    stopped = await integration_client.post(
        f"{STUDIES}/delete", headers=csrf, json={"ids": [str(working)], "stop": True}
    )
    assert [r["outcome"] for r in stopped.json()["results"]] == ["deleted"]

    too_many = await integration_client.post(
        f"{STUDIES}/delete", headers=csrf, json={"ids": [str(uuid4()) for _ in range(51)]}
    )
    assert too_many.status_code == 422
    no_csrf = await integration_client.post(f"{STUDIES}/delete", json={"ids": [str(theirs)]})
    assert no_csrf.status_code == 403


async def test_a_model_call_that_ends_after_its_study_was_deleted_is_still_recorded(
    integration_client: httpx.AsyncClient,
    sessions: Sessions,
    store: InMemoryArtifactStore,
    tmp_path: Path,
) -> None:
    """A question may be being answered while the owner deletes: the paid call keeps its row,
    without the Study, counted against the same owner."""
    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    study_id = await _new(integration_client, csrf, sessions=sessions)
    async with sessions() as session:
        owner = await session.scalar(select(User.id).where(User.email == "owner@example.org"))
    gateway = _gateway(sessions, tmp_path, FakeClient())
    request = _request(study_id=study_id)
    assert (
        await integration_client.delete(f"{STUDIES}/{study_id}", headers=csrf)
    ).status_code == 200

    await gateway.call(request)  # in flight when the Study went
    async with sessions() as session:
        call = (await session.scalars(select(ModelCall))).one()
    assert (call.study_id, call.owner_id) == (None, owner)
    assert call.cost_usd > 0


async def test_a_deleted_study_ends_its_running_step_and_shares_nothing(
    integration_client: httpx.AsyncClient,
    integration_app: FastAPI,
    sessions: Sessions,
    store: InMemoryArtifactStore,
) -> None:
    """Security review: a step already running must not go on changing a Study its owner
    deleted, and no share link may be made or read once the delete is requested."""
    from app.studies.leases import LeaseLostError

    csrf = {CSRF_HEADER: await _sign_up(integration_client, sessions, "owner@example.org")}
    study_id = await _classified_study(integration_client, sessions, csrf)
    token = (
        await integration_client.post(f"{STUDIES}/{study_id}/report/share", headers=csrf)
    ).json()["token"]
    lease = uuid4()
    async with sessions.begin() as session:
        row = await session.get(Study, study_id)
        assert row is not None
        row.lease_token = lease
        row.lease_expires_at = datetime.now(UTC) + timedelta(minutes=10)
    async with sessions() as session:  # the step owns the Study before the delete
        assert (await Pipeline._owned(session, study_id, lease)).id == study_id
        await session.rollback()

    gone = await integration_client.delete(f"{STUDIES}/{study_id}?stop=true", headers=csrf)
    assert gone.json()["outcome"] == "stopping"
    async with sessions() as session:
        with pytest.raises(LeaseLostError):
            await Pipeline._owned(session, study_id, lease)
        await session.rollback()
    assert (await integration_client.get(f"/api/v1/shared/{token}")).status_code == 404
    again = await integration_client.post(f"{STUDIES}/{study_id}/report/share", headers=csrf)
    assert again.status_code == 404
    # Even a link written behind the request's back is not served while the delete is pending.
    from app.studies.reports import token_hash

    async with sessions.begin() as session:
        report = (await session.scalars(select(Report))).one()
        report.share_token_hash, report.revoked_at = token_hash("x" * 40), None
    assert (await integration_client.get(f"/api/v1/shared/{'x' * 40}")).status_code == 404
