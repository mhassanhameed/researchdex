"""CC1 end to end on real containers, with a worker restart during EXECUTING."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.compute.parser_runner import ParserLimits
from app.compute.runtime import DockerRuntime
from app.contracts.events import EventType
from app.core.artifacts import InMemoryArtifactStore
from app.core.config import Environment, LlmModeName, Settings
from app.core.events import EventStore
from app.core.llm import LlmGateway
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import Environment as EnvironmentRow
from app.db.models import MetricSeries
from app.studies.execution import Execution
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import RECORDINGS, _approve, _drive, _get, _runs, _study

pytestmark = [pytest.mark.sandbox, pytest.mark.integration]


def _pipeline(
    engine: AsyncEngine,
    store: EventStore,
    tmp: Path,
    artifacts: InMemoryArtifactStore,
    settings: Settings,
) -> Pipeline:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    gateway = LlmGateway(
        sessions,
        mode=LlmModeName.REPLAY,
        recordings=RecordingStore(RECORDINGS / "llm"),
        spend_log=SpendLog(tmp / "unused.jsonl"),
        spend_cap_usd=Decimal(0),
        study_token_budget=10**9,
        client=None,
    )
    from app.compute.factory import docker_backend

    runtime = DockerRuntime(docker_backend(settings))  # a fresh runtime: a restarted worker
    return Pipeline(
        sessions=sessions,
        events=store,
        artifacts=artifacts,
        gateway=gateway,
        limits=ParserLimits(wall_seconds=30, cpu_seconds=20),
        lease=timedelta(minutes=15),
        max_llm_retries=0,
        execution=Execution(
            sessions=sessions,
            events=store,
            artifacts=artifacts,
            settings=settings,
            runtime_factory=lambda: runtime,
            owned=Pipeline._owned,
        ),
    )


@pytest.mark.timeout(1800)
async def test_cc1_runs_in_real_containers_and_survives_a_worker_restart(
    db_engine: AsyncEngine, event_store: EventStore, tmp_path: Path
) -> None:
    settings = Settings(app_env=Environment.TEST, llm_mode=LlmModeName.REPLAY, _env_file=None)
    artifacts = InMemoryArtifactStore()
    first = _pipeline(db_engine, event_store, tmp_path, artifacts, settings)
    study_id, owner = await _study(first, "cc1_mlp", sha="h" * 64)
    await first.advance(study_id)
    assert (await _get(first, study_id)).status == "AWAITING_APPROVAL"
    await _approve(first, settings, study_id, owner)
    await first.advance(study_id)  # submits the first runs, then the "worker" dies

    second = _pipeline(db_engine, event_store, tmp_path, artifacts, settings)
    study = await _drive(second, study_id, ticks=2000)
    assert study.execution_complete

    runs = await _runs(second, study_id)
    assert len(runs) == 10 and all(r.status == "DONE" for r in runs), [
        (r.status, r.failure_class, r.failure_detail) for r in runs
    ]
    assert len({r.sandbox_ref for r in runs}) == 10
    events = await event_store.read(study_id, after_seq=0, limit=5000)
    assert [e.type for e in events].count(EventType.STUDY_RUN_STARTED) == 10  # no duplicate
    run = runs[0]
    assert run.backend == "docker" and run.hardware.get("host_cpus")
    assert run.limits["network"] == "none" and run.image_digest
    assert "sklearn_digits" in run.dataset_checksums
    async with second.sessions() as session:
        environment = await session.get(EnvironmentRow, run.environment_id)
        losses = (
            await session.scalars(
                select(MetricSeries).where(
                    MetricSeries.run_id == run.id, MetricSeries.name == "loss"
                )
            )
        ).all()
    assert environment is not None and any(p["name"] == "torch" for p in environment.packages)
    assert losses and len(losses[0].values) == 40  # L3: the paper's 40 epochs
