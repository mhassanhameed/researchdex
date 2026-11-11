"""A real Study runs on recordings, fails with a reason, and survives a dead worker."""

from __future__ import annotations

import asyncio
import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pymupdf
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.compute.parser_runner import ParserLimits
from app.contracts.events import Event, EventType
from app.core.artifacts import InMemoryArtifactStore
from app.core.config import LlmModeName
from app.core.events import EventStore
from app.core.llm import LlmGateway
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import (
    Evidence,
    Figure,
    FigureSeries,
    MethodSpecRecord,
    Paper,
    Parameter,
    Study,
    Target,
    User,
)
from app.studies.leases import LeaseLostError
from app.studies.pipeline import Pipeline, due_real_studies

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[2]
CC1: Final = ROOT / "eval" / "synthpapers" / "out" / "cc1_mlp.pdf"
RECORDINGS: Final = Path(__file__).parent / "recordings"

type Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
def pipeline(sessions: Sessions, tmp_path: Path, event_store: EventStore) -> Pipeline:
    gateway = LlmGateway(
        sessions,
        mode=LlmModeName.REPLAY,
        recordings=RecordingStore(RECORDINGS / "llm"),
        spend_log=SpendLog(tmp_path / "unused.jsonl"),
        spend_cap_usd=Decimal(0),
        study_token_budget=0,
        client=None,
    )
    return Pipeline(
        sessions=sessions,
        events=event_store,
        artifacts=InMemoryArtifactStore(),
        gateway=gateway,
        limits=ParserLimits(wall_seconds=30, cpu_seconds=20),
        lease=timedelta(minutes=15),
        max_llm_retries=0,
    )


async def _study(pipeline: Pipeline, pdf: bytes, *, sha: str, email: str = "o@x.org") -> UUID:
    await pipeline.artifacts.put_file(sha, io.BytesIO(pdf), content_type="application/pdf")
    async with pipeline.sessions.begin() as session:
        user = await session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash="x")
            session.add(user)
            await session.flush()
        paper = await session.scalar(select(Paper).where(Paper.sha256 == sha))
        if paper is None:
            paper = Paper(filename="p.pdf", object_key=sha, sha256=sha)
            session.add(paper)
            await session.flush()
        study = Study(owner_id=user.id, paper_id=paper.id, title="t")
        session.add(study)
    return study.id


async def _get(pipeline: Pipeline, study_id: UUID) -> Study:
    async with pipeline.sessions() as session:
        study = await session.get(Study, study_id)
    assert study is not None
    return study


async def _count(pipeline: Pipeline, table: type) -> int:
    async with pipeline.sessions() as session:
        return await session.scalar(select(func.count()).select_from(table)) or 0


async def _events(pipeline: Pipeline, study_id: UUID) -> list[Event]:
    return await pipeline.events.read(study_id, after_seq=0, limit=100)


def _statuses(events: list[Event]) -> list[str]:
    return [e.payload["to_status"] for e in events if e.type is EventType.STUDY_TRANSITIONED]


def _other_pdf() -> bytes:
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "A paper with no recorded extraction.")
    data: bytes = document.tobytes()
    return data


async def test_a_real_study_reaches_target_confirmation(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)

    await pipeline.advance(study_id)

    study = await _get(pipeline, study_id)
    assert study.status == "AWAITING_INPUT"
    assert study.lease_expires_at is None
    assert study.profile is not None
    assert study.profile["profile"]["paper_class"] == "ml_training"
    assert study.profile["extraction"]["reused"] is True
    assert study.profile["extraction"]["model"] == "claude-sonnet-5-5"
    assert await _count(pipeline, MethodSpecRecord) == 1
    assert await _count(pipeline, Parameter) > 0
    assert await _count(pipeline, Target) > 0
    assert await _count(pipeline, Figure) == 2
    assert await _count(pipeline, FigureSeries) == 4

    events = await _events(pipeline, study_id)
    assert _statuses(events) == ["INGESTING", "EXTRACTING", "AWAITING_INPUT"]
    assert all(not e.payload.get("fake") for e in events)


async def test_every_stored_stated_parameter_points_at_verified_evidence(
    pipeline: Pipeline,
) -> None:
    await pipeline.advance(await _study(pipeline, CC1.read_bytes(), sha="a" * 64))

    async with pipeline.sessions() as session:
        stated = (await session.scalars(select(Parameter).where(Parameter.label == "STATED"))).all()
        assert stated
        for entry in stated:
            assert entry.evidence_ids
            rows = (
                await session.scalars(select(Evidence).where(Evidence.id.in_(entry.evidence_ids)))
            ).all()
            assert len(rows) == len(entry.evidence_ids)
            assert all(row.verified and row.quote and row.bbox for row in rows)


async def test_a_curve_target_links_to_its_digitised_figure(pipeline: Pipeline) -> None:
    await pipeline.advance(await _study(pipeline, CC1.read_bytes(), sha="a" * 64))
    async with pipeline.sessions() as session:
        curves = (await session.scalars(select(Target).where(Target.kind == "curve"))).all()
    assert curves
    assert all(curve.observed["figure_id"] for curve in curves)


@pytest.mark.parametrize("bad", [b"not a pdf", b"%PDF-1.7\n"])
async def test_a_bad_pdf_fails_with_a_reason_and_does_not_crash(
    pipeline: Pipeline, bad: bytes
) -> None:
    study_id = await _study(pipeline, bad, sha="b" * 64)

    await pipeline.advance(study_id)

    study = await _get(pipeline, study_id)
    assert study.status == "FAILED"
    assert study.failure_reason == "the file could not be read as a PDF"
    assert study.lease_expires_at is None
    last = (await _events(pipeline, study_id))[-1]
    assert last.payload["reason"] == study.failure_reason


async def test_no_recording_is_a_visible_failure_not_a_fake_result(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, _other_pdf(), sha="c" * 64)

    await pipeline.advance(study_id)

    study = await _get(pipeline, study_id)
    assert study.status == "FAILED"
    assert "no recorded extraction" in (study.failure_reason or "")
    assert await _count(pipeline, Parameter) == 0


async def test_an_unexpected_crash_does_not_leak_internals(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)

    class Broken(InMemoryArtifactStore):
        async def get_bytes(self, key: str) -> bytes:
            raise RuntimeError("s3 password is hunter2")

    broken = replace(pipeline, artifacts=Broken())
    await broken.advance(study_id)

    study = await _get(pipeline, study_id)
    assert study.status == "FAILED"
    assert "hunter2" not in (study.failure_reason or "")


async def _kill_mid_step(pipeline: Pipeline, study_id: UUID, status: str, *, expired: bool) -> None:
    """The database state a worker leaves when it dies during a step."""
    now = datetime.now(UTC)
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id, with_for_update=True)
        assert study is not None
        study.status = status
        study.lease_expires_at = now - timedelta(seconds=1) if expired else now + timedelta(hours=1)


async def test_a_step_with_a_live_lease_is_left_alone(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)
    await _kill_mid_step(pipeline, study_id, "INGESTING", expired=False)

    assert await due_real_studies(pipeline.sessions) == []
    await pipeline.advance(study_id)

    assert (await _get(pipeline, study_id)).status == "INGESTING"


async def test_a_dead_workers_step_resumes_without_duplicates(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)
    await _kill_mid_step(pipeline, study_id, "INGESTING", expired=True)

    assert await due_real_studies(pipeline.sessions) == [study_id]
    await pipeline.advance(study_id)
    await pipeline.advance(study_id)

    assert (await _get(pipeline, study_id)).status == "AWAITING_INPUT"
    assert await _count(pipeline, MethodSpecRecord) == 1
    assert await _count(pipeline, Figure) == 2


async def test_a_second_study_of_a_paper_reuses_its_figures(pipeline: Pipeline) -> None:
    first = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)
    second = await _study(pipeline, CC1.read_bytes(), sha="a" * 64, email="p@x.org")

    await pipeline.advance(first)
    await pipeline.advance(second)

    assert (await _get(pipeline, second)).status == "AWAITING_INPUT"
    assert await _count(pipeline, Figure) == 2
    assert await _count(pipeline, MethodSpecRecord) == 2


async def test_a_stale_worker_cannot_overwrite_or_fail_the_new_owner(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)
    claim = await pipeline._claim(study_id)
    assert claim is not None
    stale_token = claim[1]
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id, with_for_update=True)
        assert study is not None
        study.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert await pipeline._claim(study_id) is not None

    await pipeline._fail(study_id, stale_token, "stale failure")

    study = await _get(pipeline, study_id)
    assert study.status == "INGESTING"
    assert study.failure_reason is None


async def test_a_stale_extraction_writes_nothing(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)
    claim = await pipeline._claim(study_id)
    assert claim is not None
    await pipeline._ingest(study_id, claim[1])
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id, with_for_update=True)
        assert study is not None
        study.lease_token = uuid4()  # another worker took the step over

    with pytest.raises(LeaseLostError):
        await pipeline._extract(study_id, claim[1])

    assert await _count(pipeline, MethodSpecRecord) == 0
    assert (await _get(pipeline, study_id)).status == "EXTRACTING"


async def test_the_lease_is_renewed_while_a_step_runs(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)
    quick = replace(pipeline, lease=timedelta(seconds=0.3))
    claim = await quick._claim(study_id)
    assert claim is not None
    first = (await _get(pipeline, study_id)).lease_expires_at
    assert first is not None

    async with quick._keeping_lease(study_id, claim[1]):
        await asyncio.sleep(0.5)

    renewed = (await _get(pipeline, study_id)).lease_expires_at
    assert renewed is not None
    assert renewed > first


async def test_no_testable_target_blocks_the_study_with_a_reason(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def nothing_testable(*_: object, **__: object) -> int:
        return 0

    monkeypatch.setattr("app.studies.pipeline.store_extraction", nothing_testable)
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)

    await pipeline.advance(study_id)

    study = await _get(pipeline, study_id)
    assert study.status == "BLOCKED"
    assert "no target" in (study.failure_reason or "")


async def test_fake_studies_are_never_picked_up(pipeline: Pipeline) -> None:
    study_id = await _study(pipeline, CC1.read_bytes(), sha="a" * 64)
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        study.is_fake = True

    assert await due_real_studies(pipeline.sessions) == []
    await pipeline.advance(study_id)
    assert (await _get(pipeline, study_id)).status == "CREATED"
