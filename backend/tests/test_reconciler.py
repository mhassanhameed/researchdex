"""The reconciler, its events, and the Study event routes, on real Postgres and Redis."""

from __future__ import annotations

import asyncio
import itertools
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.api.deps import CSRF_HEADER
from app.auth import service as auth_service
from app.contracts.events import EventType
from app.core.config import Settings
from app.core.events import EventStore
from app.db.models import Paper, Revision, Study, User
from app.db.session import create_session_factory
from app.studies.fake_steps import FAKE_REASON
from app.studies.reconciler import advance_study, tick
from app.studies.states import StudyStatus as S
from tests.integration_support import BACKEND_DIR

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
FAST = 0.001
FAKE_TRANSITIONS = 13  # 6 to COMPARING, 3 to REVISING, 3 back to COMPARING, 1 to CLASSIFIED


@pytest.fixture
def factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(db_engine)


async def _make_study(factory: async_sessionmaker[AsyncSession], *, fake: bool = True) -> UUID:
    async with factory() as session, session.begin():
        user = User(email=f"{os.urandom(6).hex()}@example.org", password_hash="x")
        digest = os.urandom(32).hex()
        paper = Paper(sha256=digest, object_key=f"papers/{digest}.pdf", filename="a.pdf")
        session.add_all([user, paper])
        await session.flush()
        study = Study(
            owner_id=user.id,
            paper_id=paper.id,
            title="t",
            is_fake=fake,
            max_revisions=2,
            next_step_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        session.add(study)
        await session.flush()
        return study.id


async def _status(factory: async_sessionmaker[AsyncSession], study_id: UUID) -> str:
    async with factory() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        return study.status


async def _drain(
    factory: async_sessionmaker[AsyncSession], store: EventStore, study_id: UUID
) -> None:
    for _ in range(FAKE_TRANSITIONS + 2):
        if await _status(factory, study_id) == S.CLASSIFIED:
            return
        await tick(factory, store, step_seconds=FAST)
        await asyncio.sleep(FAST * 2)
    raise AssertionError("study did not finish")


def _chain_is_complete(types_and_payloads: list[tuple[str, dict[str, object]]]) -> list[str]:
    moves = [p for t, p in types_and_payloads if t == EventType.STUDY_TRANSITIONED]
    assert moves[0]["from_status"] == S.CREATED
    for left, right in itertools.pairwise(moves):
        assert left["to_status"] == right["from_status"]
    return [str(move["to_status"]) for move in moves]


async def test_a_full_fake_study(
    factory: async_sessionmaker[AsyncSession], event_store: EventStore
) -> None:
    study_id = await _make_study(factory)
    await _drain(factory, event_store, study_id)

    events = await event_store.read(study_id)
    assert [event.seq for event in events] == list(range(1, len(events) + 1))
    assert all(event.payload["fake"] is True for event in events)
    pairs = [(event.type.value, event.payload) for event in events]
    assert len(_chain_is_complete(pairs)) == FAKE_TRANSITIONS

    classified = [e for e in events if e.type is EventType.STUDY_CLASSIFIED]
    assert len(classified) == 1
    assert classified[0].payload["classification"] == "INCONCLUSIVE"
    assert classified[0].payload["reasons"] == [FAKE_REASON]

    async with factory() as session:
        revisions = list(
            (
                await session.scalars(
                    select(Revision).where(Revision.study_id == study_id).order_by(Revision.number)
                )
            ).all()
        )
        study = await session.get(Study, study_id)
    assert [r.number for r in revisions] == [1, 2]
    assert revisions[0].parent_id is None
    assert revisions[1].parent_id == revisions[0].id
    assert revisions[0].classification is None
    assert revisions[1].classification == "INCONCLUSIVE"
    assert study is not None
    assert study.current_revision_id == revisions[1].id
    assert study.next_step_at is None


async def test_a_tick_moves_a_study_only_one_step(
    factory: async_sessionmaker[AsyncSession], event_store: EventStore
) -> None:
    study_id = await _make_study(factory)
    assert await tick(factory, event_store, step_seconds=FAST) == 1
    assert await _status(factory, study_id) == S.INGESTING


async def test_real_studies_are_left_alone(
    factory: async_sessionmaker[AsyncSession], event_store: EventStore
) -> None:
    study_id = await _make_study(factory, fake=False)
    assert await tick(factory, event_store, step_seconds=FAST) == 0
    assert await _status(factory, study_id) == S.CREATED


async def test_concurrent_ticks_never_double_advance(
    factory: async_sessionmaker[AsyncSession], event_store: EventStore
) -> None:
    ids = [await _make_study(factory) for _ in range(8)]
    counts = await asyncio.gather(*[tick(factory, event_store, step_seconds=60) for _ in range(6)])
    assert sum(counts) == len(ids)
    for study_id in ids:
        assert await _status(factory, study_id) == S.INGESTING
        assert len(await event_store.read(study_id)) == 1


@pytest.mark.parametrize("repeats", [1, 3])
async def test_repeating_a_step_adds_nothing(
    factory: async_sessionmaker[AsyncSession], event_store: EventStore, repeats: int
) -> None:
    study_id = await _make_study(factory)
    args = {"study_id": study_id, "step_seconds": FAST}
    assert await advance_study(factory, event_store, expected=S.CREATED, **args)  # type: ignore[arg-type]
    for _ in range(repeats):
        assert not await advance_study(factory, event_store, expected=S.CREATED, **args)  # type: ignore[arg-type]
    assert len(await event_store.read(study_id)) == 1


@given(repeat_at=st.lists(st.integers(min_value=0, max_value=FAKE_TRANSITIONS - 1), max_size=6))
@hypothesis_settings(
    max_examples=6,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
def test_any_pattern_of_repeated_steps_leaves_the_same_history(
    clean_database: str, redis_client_url: str, repeat_at: list[int]
) -> None:
    async def scenario() -> None:
        engine = create_async_engine(clean_database, poolclass=NullPool)
        from redis.asyncio import Redis

        from app.core.events import EventBus

        redis = Redis.from_url(redis_client_url, decode_responses=True)
        try:
            session_factory = create_session_factory(engine)
            store = EventStore(session_factory, EventBus(redis))
            study_id = await _make_study(session_factory)
            for position in range(FAKE_TRANSITIONS):
                before = S(await _status(session_factory, study_id))
                await advance_study(
                    session_factory, store, study_id=study_id, expected=before, step_seconds=FAST
                )
                if position in repeat_at:
                    await advance_study(
                        session_factory,
                        store,
                        study_id=study_id,
                        expected=before,
                        step_seconds=FAST,
                    )
            events = await store.read(study_id)
            assert len(_chain_is_complete([(e.type.value, e.payload) for e in events])) == (
                FAKE_TRANSITIONS
            )
            async with session_factory() as session:
                rows = await session.scalars(select(Revision).where(Revision.study_id == study_id))
                assert len(list(rows.all())) == 2
        finally:
            await redis.aclose()
            await engine.dispose()

    asyncio.run(scenario())


@pytest.fixture
def redis_client_url(clean_redis: str) -> str:
    return clean_redis


# ------------------------------------------------------------------- routes
async def _login(
    http: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession], email: str
) -> dict[str, str]:
    async with factory() as session:
        code = await auth_service.create_invite(session, valid_for=timedelta(days=1))
    response = await http.post(
        "/api/v1/auth/register",
        json={"invite_code": code, "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201
    return {CSRF_HEADER: str(response.json()["csrf_token"])}


async def _owned_study(factory: async_sessionmaker[AsyncSession], email: str) -> UUID:
    study_id = await _make_study(factory)
    async with factory() as session, session.begin():
        owner = await session.scalar(select(User).where(User.email == email))
        study = await session.get(Study, study_id)
        assert owner is not None
        assert study is not None
        study.owner_id = owner.id
    return study_id


async def test_events_route_enforces_ownership(
    integration_client: httpx.AsyncClient,
    factory: async_sessionmaker[AsyncSession],
    event_store: EventStore,
) -> None:
    await _login(integration_client, factory, "ada@example.org")
    study_id = await _owned_study(factory, "ada@example.org")
    await tick(factory, event_store, step_seconds=FAST)
    path = f"/api/v1/studies/{study_id}/events"

    page = await integration_client.get(path)
    assert page.status_code == 200
    assert [e["seq"] for e in page.json()["events"]] == [1]

    integration_client.cookies.clear()
    assert (await integration_client.get(path)).status_code == 401
    await _login(integration_client, factory, "mallory@example.org")
    assert (await integration_client.get(path)).status_code == 404


async def test_websocket_enforces_ownership_and_streams(
    integration_app: FastAPI,
    integration_settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    event_store: EventStore,
) -> None:
    async with integration_app.router.lifespan_context(integration_app):
        transport = httpx.ASGITransport(app=integration_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            await _login(http, factory, "ada@example.org")
            owner_cookies = dict(http.cookies)
            study_id = await _owned_study(factory, "ada@example.org")
            await tick(factory, event_store, step_seconds=FAST)
            http.cookies.clear()
            await _login(http, factory, "mallory@example.org")
            other_cookies = dict(http.cookies)

    path = f"/api/v1/studies/{study_id}/events"

    def connect(cookies: dict[str, str]) -> list[str]:
        client = TestClient(integration_app)
        client.cookies.update(cookies)
        with client as live, live.websocket_connect(path) as ws:
            return [ws.receive_json()["kind"], ws.receive_json()["kind"]]

    assert await asyncio.to_thread(connect, owner_cookies) == ["event", "replay_complete"]

    def refused(cookies: dict[str, str]) -> bool:
        from starlette.websockets import WebSocketDisconnect

        try:
            connect(cookies)
        except WebSocketDisconnect:
            return True
        return False

    assert await asyncio.to_thread(refused, other_cookies)
    assert await asyncio.to_thread(refused, {})


async def test_runs_routes_are_absent_when_dev_routes_are_off(
    integration_settings: Settings,
) -> None:
    from app.core.config import Environment
    from app.main import create_app

    app = create_app(integration_settings.model_copy(update={"app_env": Environment.DEMO}))
    some_id = "00000000-0000-0000-0000-000000000001"
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            assert (await http.get(f"/api/v1/runs/{some_id}/events")).status_code == 404
            assert (await http.post("/api/v1/dev/fake-runs")).status_code == 404
            assert (await http.get(f"/api/v1/studies/{some_id}/events")).status_code == 401


# ------------------------------------------------------------------- real worker
def _start_worker(settings: Settings) -> subprocess.Popen[bytes]:
    env = {
        **os.environ,
        "APP_ENV": "test",
        "DATABASE_URL": str(settings.database_url),
        "REDIS_URL": str(settings.redis_url),
        "FAKE_PIPELINE_ENABLED": "true",
        "FAKE_STEP_SECONDS": "0.2",
        "RECONCILER_TICK_SECONDS": "1",
        "LOG_LEVEL": "WARNING",
    }
    return subprocess.Popen([sys.executable, "-m", "app.worker"], cwd=BACKEND_DIR, env=env)


@pytest.mark.timeout(120)
async def test_worker_killed_mid_study_finishes_after_restart(
    integration_settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    event_store: EventStore,
) -> None:
    study_id = await _make_study(factory)
    worker = _start_worker(integration_settings)
    try:
        deadline = time.monotonic() + 40
        while len(await event_store.read(study_id)) < 4:
            assert worker.poll() is None, "worker exited early"
            assert time.monotonic() < deadline, "worker never advanced the study"
            await asyncio.sleep(0.1)
        worker.send_signal(signal.SIGKILL)
        worker.wait(timeout=10)
        status_at_kill = await _status(factory, study_id)
        assert status_at_kill != S.CLASSIFIED

        worker = _start_worker(integration_settings)
        deadline = time.monotonic() + 80
        while await _status(factory, study_id) != S.CLASSIFIED:
            assert worker.poll() is None, "restarted worker exited early"
            assert time.monotonic() < deadline, "study did not finish after the restart"
            await asyncio.sleep(0.2)
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=5)

    events = await event_store.read(study_id)
    assert [event.seq for event in events] == list(range(1, len(events) + 1))
    moves = _chain_is_complete([(e.type.value, e.payload) for e in events])
    assert len(moves) == FAKE_TRANSITIONS
    assert sum(e.type is EventType.STUDY_CLASSIFIED for e in events) == 1
