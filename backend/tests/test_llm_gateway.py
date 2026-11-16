"""The gateway's spending rules, against a fake provider. No test here touches the network."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import LlmModeName
from app.core.errors import AppError, BudgetExceededError, QuotaExceededError
from app.core.llm import (
    LlmGateway,
    LlmRefusedError,
    LlmReplayMissError,
    LlmRequest,
    LlmTruncatedError,
    SpendCapExceededError,
)
from app.core.llm.client import ProviderResponse
from app.core.llm.pricing import Usage
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import ModelCall, Paper, Study, User

pytestmark = pytest.mark.integration


class Answer(BaseModel):
    value: int


class FakeClient:
    def __init__(self, stop_reason: str = "end_turn", input_tokens: int = 1000) -> None:
        self.stop_reason = stop_reason
        self.input_tokens = input_tokens
        self.parse_calls = 0

    async def count_tokens(self, **_: Any) -> int:
        return self.input_tokens

    async def parse(self, **_: Any) -> ProviderResponse:
        self.parse_calls += 1
        return ProviderResponse({"value": 7}, Usage(100, 1000, 900, 0), self.stop_reason)


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db_engine, expire_on_commit=False)


def _gateway(
    sessions: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    client: FakeClient | None,
    *,
    mode: LlmModeName = LlmModeName.LIVE,
    cap: str = "2.00",
    budget: int = 1_000_000,
) -> LlmGateway:
    return LlmGateway(
        sessions,
        mode=mode,
        recordings=RecordingStore(tmp_path / "llm"),
        spend_log=SpendLog(tmp_path / "spend.jsonl"),
        spend_cap_usd=Decimal(cap),
        study_token_budget=budget,
        client=client,
    )


def _request(**changes: Any) -> LlmRequest[Answer]:
    fields: dict[str, Any] = {
        "purpose": "extract",
        "system": "s",
        "instructions": "i",
        "schema": Answer,
        "paper_text": "text",
        "pdf": b"%PDF secret-bytes",
    }
    return LlmRequest(**(fields | changes))


async def _rows(sessions: async_sessionmaker[AsyncSession]) -> list[ModelCall]:
    async with sessions() as session:
        return list((await session.scalars(select(ModelCall))).all())


async def test_replay_mode_fails_visibly_and_never_calls_the_provider(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    client = FakeClient()
    gateway = _gateway(sessions, tmp_path, client, mode=LlmModeName.REPLAY)

    with pytest.raises(LlmReplayMissError):
        await gateway.call(_request())

    assert client.parse_calls == 0


async def test_a_live_call_is_costed_logged_and_recorded_without_the_pdf(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    gateway = _gateway(sessions, tmp_path, FakeClient())

    result = await gateway.call(_request())

    assert result.output.value == 7
    assert not result.reused
    row = (await _rows(sessions))[0]
    # 100 x $2 + 900 x $2.50 + 1000 x $10 per MTok.
    assert row.cost_usd == Decimal("0.01245")
    assert row.cache_creation_input_tokens == 900
    assert SpendLog(tmp_path / "spend.jsonl").cumulative() == Decimal("0.012450")
    recording = next((tmp_path / "llm").glob("*.json")).read_text()
    assert "secret-bytes" not in recording


async def test_a_paid_answer_survives_a_failed_database_write(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    client = FakeClient()
    no_such_paper = UUID("00000000-0000-0000-0000-00000000dead")

    with pytest.raises(IntegrityError):
        await _gateway(sessions, tmp_path, client).call(_request(paper_id=no_such_paper))

    replay = _gateway(sessions, tmp_path, client, mode=LlmModeName.REPLAY)
    result = await replay.call(_request())
    assert result.output.value == 7
    assert client.parse_calls == 1


async def test_a_repeat_is_served_from_the_cache_and_labelled_as_reused(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    client = FakeClient()
    gateway = _gateway(sessions, tmp_path, client)

    first = await gateway.call(_request())
    second = await gateway.call(_request())

    assert client.parse_calls == 1
    assert second.reused
    original = next(row for row in await _rows(sessions) if not row.cached)
    assert second.recorded_at == original.created_at
    assert first.output == second.output
    assert SpendLog(tmp_path / "spend.jsonl").cumulative() == Decimal("0.012450")


async def test_a_recording_replays_with_no_provider_at_all(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path, db_engine: AsyncEngine
) -> None:
    await _gateway(sessions, tmp_path, FakeClient()).call(_request())
    async with sessions.begin() as session:
        for row in (await session.scalars(select(ModelCall))).all():
            await session.delete(row)

    result = await _gateway(sessions, tmp_path, None, mode=LlmModeName.REPLAY).call(_request())

    assert result.reused
    assert result.output.value == 7


async def test_the_cap_refuses_before_any_money_is_spent(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    client = FakeClient(input_tokens=100_000)
    # Worst case: 100k x $2.50 + 16k x $10 per MTok = $0.41.
    gateway = _gateway(sessions, tmp_path, client, cap="0.40")

    with pytest.raises(SpendCapExceededError, match="the cap is"):
        await gateway.call(_request())

    assert client.parse_calls == 0


async def test_the_cap_counts_what_has_already_been_spent(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    SpendLog(tmp_path / "spend.jsonl").append(
        request_hash="x", purpose="earlier", at="2026-11-09", cost=Decimal("1.90")
    )
    client = FakeClient(input_tokens=100_000)

    with pytest.raises(SpendCapExceededError):
        await _gateway(sessions, tmp_path, client).call(_request())

    assert client.parse_calls == 0


async def test_the_stage_cap_counts_only_this_stages_spend(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    log = tmp_path / "spend.jsonl"
    SpendLog(log).append(request_hash="a", purpose="stage 2", at="2026-11-09", cost=Decimal("1.90"))
    SpendLog(log, stage="stage-3").append(
        request_hash="b", purpose="coder", at="2026-11-11", cost=Decimal("1.45")
    )
    client = FakeClient(input_tokens=10_000)
    gateway = LlmGateway(
        sessions,
        mode=LlmModeName.LIVE,
        recordings=RecordingStore(tmp_path / "llm"),
        spend_log=SpendLog(log, stage="stage-3"),
        spend_cap_usd=Decimal("100"),
        study_token_budget=10_000_000,
        client=client,
        stage_cap_usd=Decimal("1.50"),
    )

    with pytest.raises(SpendCapExceededError, match="stage cap"):
        await gateway.call(_request())

    assert client.parse_calls == 0
    assert SpendLog(log, stage="stage-3").stage_total() == Decimal("1.45")


async def test_spend_is_tagged_with_the_stage(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    log = tmp_path / "spend.jsonl"
    gateway = LlmGateway(
        sessions,
        mode=LlmModeName.LIVE,
        recordings=RecordingStore(tmp_path / "llm"),
        spend_log=SpendLog(log, stage="stage-3"),
        spend_cap_usd=Decimal("100"),
        study_token_budget=10_000_000,
        client=FakeClient(),
        stage_cap_usd=Decimal("1.50"),
    )

    await gateway.call(_request())

    assert '"stage": "stage-3"' in log.read_text()
    assert SpendLog(log).stage_total("stage-3") == Decimal("0.012450")


async def test_only_the_approved_model_can_be_called(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    client = FakeClient()
    with pytest.raises(AppError, match="not allowed"):
        await _gateway(sessions, tmp_path, client).call(_request(model="claude-opus-5-5"))
    assert client.parse_calls == 0


@pytest.mark.parametrize(
    ("stop_reason", "error"),
    [("refusal", LlmRefusedError), ("max_tokens", LlmTruncatedError)],
)
async def test_a_failed_answer_still_counts_as_spend_but_is_never_reused(
    sessions: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    stop_reason: str,
    error: type[Exception],
) -> None:
    client = FakeClient(stop_reason=stop_reason)
    gateway = _gateway(sessions, tmp_path, client)

    with pytest.raises(error):
        await gateway.call(_request())
    with pytest.raises(error):
        await gateway.call(_request())

    assert client.parse_calls == 2
    assert SpendLog(tmp_path / "spend.jsonl").cumulative() == Decimal("0.024900")
    assert not list((tmp_path / "llm").glob("*.json"))


async def test_a_study_cannot_pass_its_token_budget(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    async with sessions.begin() as session:
        user = User(email="o@example.org", password_hash="x")
        paper = Paper(filename="p.pdf", object_key="k", sha256="a" * 64)
        session.add_all([user, paper])
        await session.flush()
        study = Study(owner_id=user.id, paper_id=paper.id, title="t")
        session.add(study)
    study_id: UUID = study.id
    client = FakeClient()
    gateway = _gateway(sessions, tmp_path, client, budget=17_500)

    await gateway.call(_request(study_id=study_id))
    with pytest.raises(BudgetExceededError, match="token budget"):
        await gateway.call(_request(study_id=study_id, feedback="again"))

    assert client.parse_calls == 1


async def test_an_owner_cannot_pass_the_daily_token_quota_across_studies(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """Stage 7: the quota counts every Study of the owner over 24 hours; admins are exempt."""
    async with sessions.begin() as session:
        user = User(email="q@example.org", password_hash="x")
        admin = User(email="a@example.org", password_hash="x", role="admin")
        paper = Paper(filename="p.pdf", object_key="k", sha256="q" * 64)
        session.add_all([user, admin, paper])
        await session.flush()
        first = Study(owner_id=user.id, paper_id=paper.id, title="one")
        second = Study(owner_id=user.id, paper_id=paper.id, title="two")
        theirs = Study(owner_id=admin.id, paper_id=paper.id, title="admin")
        session.add_all([first, second, theirs])
    client = FakeClient()
    gateway = _gateway(sessions, tmp_path, client)
    gateway._owner_tokens_per_day = 17_500  # one call fits, a second one does not

    await gateway.call(_request(study_id=first.id))
    with pytest.raises(QuotaExceededError, match="daily model token quota") as refused:
        await gateway.call(_request(study_id=second.id, feedback="other study"))
    assert refused.value.status_code == 429
    await gateway.call(_request(study_id=theirs.id, feedback="admin"))
    await gateway.call(_request(study_id=theirs.id, feedback="admin again"))
    assert client.parse_calls == 3
