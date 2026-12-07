"""Stage 7, Slice 1: what a public deployment needs before anyone outside can reach it.

Burst limits (Redis), daily quotas (Postgres), security headers, the admin Ops summary and the
compute kill switch that `ExecutionService._start` honours."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from decimal import Decimal
from typing import Final
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CSRF_HEADER
from app.auth import service as auth
from app.compute.fake import FakeBackend
from app.core.config import Settings
from app.db.models import AuditLog, ComputeLedgerEntry, Paper, Run, Study, User
from app.main import create_app
from app.ops import service as ops
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _approve,
    _billing,
    _drive,
    _get,
    _runs,
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]

PASSWORD: Final = "correct horse battery"
Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def factory(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
async def limited(integration_settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    """An API with the burst limits on (they are off in test by default) and small limits."""
    app: FastAPI = create_app(
        integration_settings.model_copy(
            update={
                "rate_limits_enabled": True,
                "rate_login_per_15min": 2,
                "rate_upload_per_hour": 50,
                "quota_studies_per_day": 2,
            }
        )
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            yield http


async def _account(
    client: httpx.AsyncClient, factory: Sessions, email: str, *, admin: bool = False
) -> str:
    async with factory() as session:
        code = await auth.create_invite(session, valid_for=timedelta(days=1))
    response = await client.post(
        "/api/v1/auth/register", json={"invite_code": code, "email": email, "password": PASSWORD}
    )
    assert response.status_code == 201, response.text
    if admin:
        async with factory() as session:
            await auth.set_role(session, email=email, role="admin")
    return str(response.json()["csrf_token"])


async def _studies_for(factory: Sessions, email: str, count: int) -> None:
    async with factory.begin() as session:
        user = await session.scalar(select(User).where(User.email == email))
        assert user is not None
        paper = Paper(filename="p.pdf", object_key="k" * 64, sha256=email.ljust(64, "0")[:64])
        session.add(paper)
        await session.flush()
        for i in range(count):
            session.add(Study(owner_id=user.id, paper_id=paper.id, title=f"s{i}"))


# ---------------------------------------------------------------- burst limits and quotas
async def test_logins_are_limited_per_account_with_retry_after(
    limited: httpx.AsyncClient, factory: Sessions
) -> None:
    await _account(limited, factory, "rl@example.org")
    wrong = {"email": "rl@example.org", "password": "wrong password!"}
    codes = [(await limited.post("/api/v1/auth/login", json=wrong)).status_code for _ in range(3)]
    assert codes[:2] == [401, 401]
    assert codes[2] == 429
    blocked = await limited.post(
        "/api/v1/auth/login", json={"email": "rl@example.org", "password": PASSWORD}
    )
    assert blocked.status_code == 429  # even the right password, until the window ends
    assert int(blocked.headers["retry-after"]) > 0
    assert blocked.json()["error"]["code"] == "rate_limited"


@pytest.fixture
async def limited_app(integration_settings: Settings) -> AsyncIterator[FastAPI]:
    """Burst limits on, small: 2 attempts per address (and pair), 3 failures per account."""
    app: FastAPI = create_app(
        integration_settings.model_copy(
            update={
                "rate_limits_enabled": True,
                "rate_login_per_15min": 2,
                "rate_login_failures_per_email_15min": 3,
            }
        )
    )
    async with app.router.lifespan_context(app):
        yield app


def _from(app: FastAPI, address: str) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(address, 4242))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


async def test_a_stranger_cannot_lock_an_owner_out_with_a_few_tries(
    limited_app: FastAPI, factory: Sessions
) -> None:
    """Security L9: the per-account limit was keyed by e-mail alone, so 10 wrong passwords from
    anywhere locked the owner out for 15 minutes."""
    async with (
        _from(limited_app, "198.51.100.9") as owner,
        _from(limited_app, "203.0.113.66") as stranger,
    ):
        await _account(owner, factory, "owner@example.org")
        wrong = {"email": "owner@example.org", "password": "wrong password!"}
        codes = [(await stranger.post("/api/v1/auth/login", json=wrong)).status_code for _ in "abc"]
        assert codes == [401, 401, 429]  # the stranger's address and pair are used up
        right = {"email": "owner@example.org", "password": PASSWORD}
        assert (await owner.post("/api/v1/auth/login", json=right)).status_code == 200


async def test_failed_logins_from_many_addresses_are_capped_per_account(
    limited_app: FastAPI, factory: Sessions
) -> None:
    async with _from(limited_app, "198.51.100.10") as first:
        await _account(first, factory, "target@example.org")
    wrong = {"email": "target@example.org", "password": "wrong password!"}
    for i in range(3):
        async with _from(limited_app, f"192.0.2.{i + 1}") as guesser:
            assert (await guesser.post("/api/v1/auth/login", json=wrong)).status_code == 401
    async with _from(limited_app, "192.0.2.200") as guesser:
        response = await guesser.post(
            "/api/v1/auth/login", json={"email": "target@example.org", "password": PASSWORD}
        )
    assert response.status_code == 429
    assert response.json()["error"]["details"]["limit"] == "login_email_failures"


async def test_an_owner_who_logged_in_before_is_not_locked_out_by_strangers(
    limited_app: FastAPI, factory: Sessions
) -> None:
    """Security audit L-a: the per-account cap was checked before the password, so 50 wrong
    passwords from a few addresses locked the owner out. A pair that logged in before skips it."""
    right = {"email": "known@example.org", "password": PASSWORD}
    async with _from(limited_app, "198.51.100.20") as owner:
        await _account(owner, factory, "known@example.org")
        assert (await owner.post("/api/v1/auth/login", json=right)).status_code == 200
    wrong = {"email": "known@example.org", "password": "wrong password!"}
    for i in range(4):
        async with _from(limited_app, f"192.0.2.{50 + i}") as stranger:
            await stranger.post("/api/v1/auth/login", json=wrong)
    async with _from(limited_app, "192.0.2.99") as newcomer:
        assert (await newcomer.post("/api/v1/auth/login", json=right)).status_code == 429
    async with _from(limited_app, "198.51.100.20") as owner:
        assert (await owner.post("/api/v1/auth/login", json=right)).status_code == 200


async def test_an_attempt_is_counted_before_the_password_is_checked(
    limited_app: FastAPI, factory: Sessions, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security audit L-b: the per-account cap was checked, then counted after the (slow)
    password check, so concurrent guesses all passed the check. Now each attempt is counted
    atomically first; the password check sees its own attempt already counted."""
    async with _from(limited_app, "198.51.100.30") as first:
        await _account(first, factory, "race@example.org")
    seen: list[object] = []
    real = auth.login

    async def watched(*args: object, **kwargs: object) -> object:
        seen.append(await limited_app.state.redis.get("rl:login_email_failures:race@example.org"))
        return await real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(auth, "login", watched)
    wrong = {"email": "race@example.org", "password": "wrong password!"}
    async with _from(limited_app, "203.0.113.100") as guesser:
        assert (await guesser.post("/api/v1/auth/login", json=wrong)).status_code == 401
    assert [str(v) for v in seen] == ["1"]


async def test_one_ipv6_48_has_one_coarse_login_budget(limited_app: FastAPI) -> None:
    """Security audit L-c: each /64 of a /48 had its own budget for spraying accounts."""
    codes = []
    for i in range(21):  # 2 per address x 10 per /48 = 20
        async with _from(limited_app, f"2001:db8:7:{i:x}::1") as client:
            body = {"email": f"nobody{i}@example.org", "password": "wrong password!"}
            codes.append((await client.post("/api/v1/auth/login", json=body)).status_code)
    assert codes[:20] == [401] * 20
    assert codes[20] == 429


async def test_one_ipv6_64_is_one_login_budget(limited_app: FastAPI, factory: Sessions) -> None:
    async with _from(limited_app, "198.51.100.11") as first:
        await _account(first, factory, "v6@example.org")
    wrong = {"email": "v6@example.org", "password": "wrong password!"}
    codes = []
    for host in ("2001:db8:5::1", "2001:db8:5::2", "2001:db8:5::3"):
        async with _from(limited_app, host) as client:
            codes.append((await client.post("/api/v1/auth/login", json=wrong)).status_code)
    assert codes == [401, 401, 429]


async def test_a_user_past_the_daily_study_quota_is_refused_before_the_upload_is_read(
    limited: httpx.AsyncClient, factory: Sessions
) -> None:
    csrf = await _account(limited, factory, "quota@example.org")
    await _studies_for(factory, "quota@example.org", 2)
    response = await limited.post(
        "/api/v1/studies/upload",
        headers={CSRF_HEADER: csrf},
        files={"file": ("p.pdf", b"%PDF-1.4 not read", "application/pdf")},
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "quota_exceeded"
    assert int(response.headers["retry-after"]) > 0
    arxiv = await limited.post(
        "/api/v1/studies/arxiv", headers={CSRF_HEADER: csrf}, json={"arxiv_id": "2401.01234"}
    )
    assert arxiv.json()["error"]["code"] == "quota_exceeded"


async def test_admins_are_exempt_from_the_study_quota(
    limited: httpx.AsyncClient, factory: Sessions
) -> None:
    csrf = await _account(limited, factory, "boss@example.org", admin=True)
    await _studies_for(factory, "boss@example.org", 2)
    response = await limited.post(
        "/api/v1/studies/upload",
        headers={CSRF_HEADER: csrf},
        files={"file": ("p.pdf", b"not a pdf", "application/pdf")},
    )
    assert response.status_code != 429  # it goes on to the upload checks


# ---------------------------------------------------------------- headers
async def test_every_api_response_carries_the_security_headers(
    integration_client: httpx.AsyncClient,
) -> None:
    for response in (
        await integration_client.get("/api/v1/auth/me"),  # an error response too
        await integration_client.get("/health/live"),
    ):
        h = response.headers
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer"
        assert "default-src 'none'" in h["content-security-policy"]
        assert h["cache-control"] == "no-store"
        assert "strict-transport-security" not in h  # plain HTTP in test


def test_a_deployment_refuses_wildcard_or_plain_http_cors_origins() -> None:
    from app.core.config import Environment

    for origins in ("*", "http://example.org", "https://*.example.org"):
        with pytest.raises(ValueError, match="CORS_ORIGINS"):
            Settings(
                app_env=Environment.PRODUCTION,
                cors_origins=origins,  # type: ignore[arg-type]
                compute_backend="modal",  # type: ignore[arg-type]
                pdf_parser_backend="sandbox",
                _env_file=None,
            )


# ---------------------------------------------------------------- Ops and the kill switch
async def test_the_ops_page_is_admin_only_and_the_switch_is_audited(
    integration_client: httpx.AsyncClient, factory: Sessions
) -> None:
    csrf = await _account(integration_client, factory, "user@example.org")
    assert (await integration_client.get("/api/v1/ops/summary")).status_code == 403
    body = {"paused": True, "reason": "testing"}
    refused = await integration_client.put(
        "/api/v1/ops/compute-pause", json=body, headers={CSRF_HEADER: csrf}
    )
    assert refused.status_code == 403
    async with factory() as session:
        await auth.set_role(session, email="user@example.org", role="admin")
    paused = await integration_client.put(
        "/api/v1/ops/compute-pause", json=body, headers={CSRF_HEADER: csrf}
    )
    assert paused.status_code == 200
    assert paused.json()["paused"] is True
    assert paused.json()["updated_by"] == "user@example.org"
    summary = (await integration_client.get("/api/v1/ops/summary")).json()
    assert summary["pause"]["paused"] is True
    assert len(summary["spend_by_day"]) == 7
    async with factory() as session:
        actions = (await session.scalars(select(AuditLog.action))).all()
    assert "ops.compute_paused" in actions


async def _pause(pipeline: Pipeline, owner: UUID, paused: bool) -> None:
    async with pipeline.sessions.begin() as session:
        await ops.set_compute_pause(
            session,
            actor_id=owner,
            role="admin",
            paused=paused,
            reason="test",
        )


async def test_paused_compute_submits_nothing_and_resumes_where_it_stopped(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="k1" * 32)
    await pipeline.advance(study_id)
    await _pause(pipeline, owner, True)
    before = len(backend.submitted)
    await _approve(pipeline, settings, study_id, owner)
    for _ in range(5):
        await pipeline.advance(study_id)
    assert len(backend.submitted) == before  # not one run reached the backend
    assert (await _get(pipeline, study_id)).status == "EXECUTING"
    assert {r.status for r in await _runs(pipeline, study_id)} == {"PLANNED"}

    await _pause(pipeline, owner, False)
    study = await _drive(pipeline, study_id)
    assert len(backend.submitted) > before
    assert study.status == "CLASSIFIED"


async def test_paused_compute_still_reconciles_a_creation_already_in_flight(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Security review M2 (Stage 7): the kill switch starts nothing new, but a sandbox already
    being created is still picked up and watched, never left to run unpolled."""
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="k3" * 32)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    backend.pending_submits = 2
    await pipeline.advance(study_id)  # one run's creation is in flight
    queued = [r for r in await _runs(pipeline, study_id) if r.status == "QUEUED"]
    assert len(queued) == 1 and queued[0].sandbox_ref is None
    planned = {r.id for r in await _runs(pipeline, study_id) if r.status == "PLANNED"}
    before = len(backend.submitted)
    await _pause(pipeline, owner, True)
    for _ in range(4):
        await pipeline.advance(study_id)
    runs = {r.id: r for r in await _runs(pipeline, study_id)}
    assert len(backend.submitted) == before + 1  # only the in-flight one, nothing new
    assert runs[queued[0].id].sandbox_ref is not None  # picked up and watched
    assert all(runs[i].status == "PLANNED" for i in planned)  # nothing new started
    await _pause(pipeline, owner, False)


async def test_the_daily_compute_quota_holds_billed_runs_for_approval(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="k2" * 32)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    async with pipeline.sessions.begin() as session:
        # Spend from another of the owner's Studies today, just under the $3.00 default quota.
        session.add(
            ComputeLedgerEntry(
                study_id=study_id, provider="modal", usd=Decimal("2.9999"), basis="t"
            )
        )
    await _approve(pipeline, settings, study_id, owner)
    for _ in range(5):
        await pipeline.advance(study_id)
    study = await _get(pipeline, study_id)
    assert study.status == "AWAITING_APPROVAL"
    runs: list[Run] = await _runs(pipeline, study_id)
    assert all(r.status == "PLANNED" for r in runs)
    async with pipeline.sessions() as session:
        from app.db.models import ExperimentPlan

        plan = await session.scalar(
            select(ExperimentPlan).where(ExperimentPlan.revision_id == study.current_revision_id)
        )
    assert plan is not None
    assert "daily compute quota" in str(plan.approval_reasons)


async def _queued_elsewhere(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend, usd: str
) -> None:
    """Another of the same owner's Studies with one run queued (not charged yet) worth `usd`."""
    other, owner = await _study(pipeline, "cc1_mlp", sha="q0" * 32)
    await pipeline.advance(other)
    await _approve(pipeline, settings, other, owner)
    backend.pending_submits = 1
    await pipeline.advance(other)  # one run's creation is in flight: QUEUED, not charged
    backend.pending_submits = 0
    async with pipeline.sessions.begin() as session:
        queued = (
            await session.scalars(select(Run).where(Run.study_id == other, Run.status == "QUEUED"))
        ).all()
        assert len(queued) == 1
        queued[0].est_cost_usd = Decimal(usd)


async def _held_by_quota(pipeline: Pipeline, study_id: UUID) -> str:
    study = await _get(pipeline, study_id)
    assert study.status == "AWAITING_APPROVAL", study.status
    assert all(r.status == "PLANNED" for r in await _runs(pipeline, study_id))
    async with pipeline.sessions() as session:
        from app.db.models import ExperimentPlan

        plan = await session.scalar(
            select(ExperimentPlan).where(ExperimentPlan.revision_id == study.current_revision_id)
        )
    assert plan is not None
    return str(plan.approval_reasons)


async def test_the_daily_compute_quota_counts_runs_in_flight_in_the_owners_other_studies(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Security audit M2 (Stage 7): the quota is a ceiling per owner. A run queued in another
    of the owner's Studies (not charged yet) holds its worst case against this Study's runs."""
    await _queued_elsewhere(pipeline, settings, backend, "2.9999")
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="q1" * 32)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    for _ in range(5):
        await pipeline.advance(study_id)
    reasons = await _held_by_quota(pipeline, study_id)
    assert "across all your Studies" in reasons and "reserved by runs in flight" in reasons


async def test_the_claim_rechecks_the_quota_under_the_owners_lock(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security audit M2 (Stage 7): check-then-claim raced. The early check is unlocked, so the
    claim checks again under the owner's advisory lock in the transaction that queues the run:
    even when the early check saw headroom (another claim not yet committed), nothing passes."""
    await _queued_elsewhere(pipeline, settings, backend, "2.9999")
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="q2" * 32)
    await pipeline.advance(study_id)
    _billing(pipeline, backend)
    await _approve(pipeline, settings, study_id, owner)
    execution = pipeline.execution
    assert execution is not None

    async def stale(study: UUID, run: Run) -> tuple[bool, str, bool]:
        return True, "", False  # what an unlocked check sees before a parallel claim commits

    monkeypatch.setattr(execution, "_affordable", stale)
    before = len(backend.submitted)
    for _ in range(5):
        await pipeline.advance(study_id)
    assert len(backend.submitted) == before
    assert "daily compute quota" in await _held_by_quota(pipeline, study_id)


async def test_a_burst_limit_fails_open_when_redis_is_down() -> None:
    """Burst limits guard against abuse; money is guarded by Postgres quotas (fail closed)."""
    from redis.asyncio import Redis

    from app.core.ratelimit import Limit, hit

    down = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    try:
        await hit(down, Limit("t", 1, 60), "x")
        await hit(down, Limit("t", 1, 60), "x")
    finally:
        await down.aclose()


# ---------------------------------------------------------------- DEMO_MODE (Slice 4)
async def test_demo_mode_refuses_every_write_except_logging_in(
    integration_settings: Settings, factory: Sessions
) -> None:
    app = create_app(integration_settings.model_copy(update={"demo_mode": True}))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            async with factory() as session:
                code = await auth.create_invite(session, valid_for=timedelta(days=1))
            register = await http.post(
                "/api/v1/auth/register",
                json={"invite_code": code, "email": "d@example.org", "password": PASSWORD},
            )
            assert register.status_code == 503
            assert register.json()["error"]["code"] == "demo_mode"
            assert register.headers["x-frame-options"] == "DENY"
            for path in ("/api/v1/studies/upload", "/api/v1/studies/x/plan/approve"):
                assert (await http.post(path)).status_code == 503
            login = await http.post(
                "/api/v1/auth/login", json={"email": "d@example.org", "password": PASSWORD}
            )
            assert login.status_code == 401  # reached the route: no such account
            assert (await http.get("/api/v1/studies")).status_code == 401  # reads pass through


def test_demo_mode_never_builds_a_provider_client(factory: Sessions) -> None:
    from pydantic import SecretStr

    from app.core.config import Environment, LlmModeName
    from app.core.llm.gateway import build_gateway

    settings = Settings(
        app_env=Environment.LOCAL,
        llm_mode=LlmModeName.LIVE,
        anthropic_api_key=SecretStr("not-a-real-key"),
        demo_mode=True,
        _env_file=None,
    )
    gateway = build_gateway(settings, factory)
    assert gateway._client is None
    assert gateway._mode is LlmModeName.REPLAY


async def test_demo_mode_submits_no_run(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="k3" * 32)
    await pipeline.advance(study_id)
    assert pipeline.execution is not None
    pipeline.execution.settings = settings.model_copy(update={"demo_mode": True})
    before = len(backend.submitted)
    await _approve(pipeline, settings, study_id, owner)
    for _ in range(3):
        await pipeline.advance(study_id)
    assert len(backend.submitted) == before


async def test_paused_compute_holds_parsing_and_code_generation_too(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Security audit M1 (Stage 7): the kill switch also stops the steps that start compute
    outside a run (sandbox parsing, the Coder's smoke runs); they resume where they stopped."""
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="k3" * 32)
    before = (await _get(pipeline, study_id)).status
    await _pause(pipeline, owner, True)
    for _ in range(3):
        await pipeline.advance(study_id)
    held = await _get(pipeline, study_id)
    assert held.status == before and held.failure_reason is None
    assert backend.submitted == []
    await _pause(pipeline, owner, False)
    await pipeline.advance(study_id)
    assert (await _get(pipeline, study_id)).status == "AWAITING_APPROVAL"


# ---------------------------------------------------------------- invites on the Ops page
async def test_an_admin_creates_lists_and_revokes_invites_and_each_step_is_audited(
    integration_client: httpx.AsyncClient, factory: Sessions
) -> None:
    csrf = {CSRF_HEADER: await _account(integration_client, factory, "user@example.org")}
    assert (await integration_client.get("/api/v1/ops/invites")).status_code == 403
    refused = await integration_client.post("/api/v1/ops/invites", json={"days": 3}, headers=csrf)
    assert refused.status_code == 403
    async with factory() as session:
        await auth.set_role(session, email="user@example.org", role="admin")

    no_csrf = await integration_client.post("/api/v1/ops/invites", json={"days": 3})
    assert no_csrf.status_code == 403
    too_long = await integration_client.post("/api/v1/ops/invites", json={"days": 31}, headers=csrf)
    assert too_long.status_code == 422
    made = await integration_client.post("/api/v1/ops/invites", json={"days": 3}, headers=csrf)
    assert made.status_code == 201, made.text
    code, invite = made.json()["code"], made.json()["invite"]
    assert invite["created_by"] == "user@example.org" and code.startswith(invite["hint"])
    other = (await integration_client.post("/api/v1/ops/invites", json={}, headers=csrf)).json()

    listed = (await integration_client.get("/api/v1/ops/invites")).json()["invites"]
    assert [row["id"] for row in listed] == [other["invite"]["id"], invite["id"]]
    assert code not in str(listed)  # a code is shown once, when it is made

    gone = await integration_client.delete(f"/api/v1/ops/invites/{invite['id']}", headers=csrf)
    assert gone.status_code == 204
    again = await integration_client.delete(f"/api/v1/ops/invites/{invite['id']}", headers=csrf)
    assert again.status_code == 404
    listed = (await integration_client.get("/api/v1/ops/invites")).json()["invites"]
    assert [row["id"] for row in listed] == [other["invite"]["id"]]

    # The revoked code no longer registers anyone; the other one does, and then leaves the list.
    integration_client.cookies.clear()
    body = {"email": "new@example.org", "password": PASSWORD}
    dead = await integration_client.post(
        "/api/v1/auth/register", json={**body, "invite_code": code}
    )
    assert dead.status_code == 400
    alive = await integration_client.post(
        "/api/v1/auth/register", json={**body, "invite_code": other["code"]}
    )
    assert alive.status_code == 201
    async with factory() as session:
        assert await auth.active_invites(session) == []
        actions = (await session.scalars(select(AuditLog.action))).all()
    assert actions.count("auth.invite_created") >= 2 and "auth.invite_revoked" in actions


async def test_creating_invites_is_rate_limited(
    integration_settings: Settings, factory: Sessions
) -> None:
    app: FastAPI = create_app(
        integration_settings.model_copy(
            update={"rate_limits_enabled": True, "rate_invite_per_hour": 2}
        )
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            csrf = {CSRF_HEADER: await _account(http, factory, "boss@example.org", admin=True)}
            codes = [
                (await http.post("/api/v1/ops/invites", json={}, headers=csrf)).status_code
                for _ in range(3)
            ]
    assert codes == [201, 201, 429]
