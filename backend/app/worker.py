"""The background worker: runs the reconciler tick on a schedule.

python -m app.worker
"""

from __future__ import annotations

import asyncio
from typing import Final
from uuid import UUID

import procrastinate
from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import DeleteJobCondition, Status
from procrastinate.manager import JobManager
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.compute.preflight import check_paths, check_writable, required_paths, writable_paths
from app.core.artifacts import S3ArtifactStore
from app.core.config import Settings, get_settings
from app.core.events import EventBus, EventStore
from app.core.llm.gateway import build_gateway
from app.core.logging import configure_logging, get_logger
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.studies.deletion import Deleter, due_deletions
from app.studies.overview import Assistant, due_overviews, due_questions
from app.studies.pipeline import Pipeline, build_pipeline, due_real_studies
from app.studies.reconciler import tick

logger = get_logger(__name__)

TICK_TASK: Final = "reconciler.tick"
STEP_TASK: Final = "pipeline.advance_study"
CLEANUP_TASK: Final = "reconciler.clear_stalled"
OVERVIEW_TASK: Final = "assist.overview"
QUESTION_TASK: Final = "assist.question"
DELETE_TASK: Final = "studies.delete"
QUEUE: Final = "reconciler"
PIPELINE_QUEUE: Final = "pipeline"
STALLED_AFTER_SECONDS: Final = 60
PIPELINE_CONCURRENCY: Final = 2
type SessionFactory = async_sessionmaker[AsyncSession]


def libpq_url(sqlalchemy_url: str) -> str:
    """Procrastinate uses psycopg, which does not understand SQLAlchemy's `+asyncpg`."""
    return sqlalchemy_url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def reconcile_once(
    settings: Settings, factory: async_sessionmaker[AsyncSession], store: EventStore
) -> int:
    """Advance fake Studies. With the flag off, even a fake Study in the database stays put."""
    if not settings.fake_pipeline_enabled:
        return 0
    return await tick(factory, store, step_seconds=settings.fake_step_seconds)


async def clear_stalled_jobs(manager: JobManager) -> int:
    """A killed worker leaves its job in `doing` forever. These jobs are safe to drop."""
    cleared = 0
    for task_name in (
        TICK_TASK,
        CLEANUP_TASK,
        STEP_TASK,
        OVERVIEW_TASK,
        QUESTION_TASK,
        DELETE_TASK,
    ):
        stalled = await manager.get_stalled_jobs(
            seconds_since_heartbeat=STALLED_AFTER_SECONDS, task_name=task_name
        )
        for job in stalled:
            if job.id is not None:
                await manager.finish_job_by_id_async(job.id, status=Status.FAILED, delete_job=True)
                logger.warning("stalled_job_cleared", job_id=job.id, task=task_name)
                cleared += 1
    return cleared


async def enqueue_due_steps(app: procrastinate.App, factory: SessionFactory) -> int:
    """Queue each real Study that has a step to run. A Study is never queued twice."""
    queued = 0
    for study_id in await due_real_studies(factory):
        try:
            await app.configure_task(
                STEP_TASK, queue=PIPELINE_QUEUE, queueing_lock=f"study:{study_id}"
            ).defer_async(study_id=str(study_id))
        except AlreadyEnqueued:
            continue
        queued += 1
    return queued


async def enqueue_due_assists(app: procrastinate.App, factory: SessionFactory) -> int:
    """Queue pending paper overviews and questions (UI overhaul), each at most once."""
    queued = 0
    for task, ids in (
        (OVERVIEW_TASK, await due_overviews(factory)),
        (QUESTION_TASK, await due_questions(factory)),
    ):
        for item_id in ids:
            try:
                await app.configure_task(
                    task, queue=PIPELINE_QUEUE, queueing_lock=f"{task}:{item_id}"
                ).defer_async(item_id=str(item_id))
            except AlreadyEnqueued:
                continue
            queued += 1
    return queued


async def enqueue_due_deletions(app: procrastinate.App, factory: SessionFactory) -> int:
    """Queue each Study whose owner deleted it while it was working (UI round 2)."""
    queued = 0
    for study_id in await due_deletions(factory):
        try:
            await app.configure_task(
                DELETE_TASK, queue=PIPELINE_QUEUE, queueing_lock=f"delete:{study_id}"
            ).defer_async(study_id=str(study_id))
        except AlreadyEnqueued:
            continue
        queued += 1
    return queued


def build_app(
    settings: Settings,
    store: EventStore,
    factory: SessionFactory,
    pipeline: Pipeline,
    assistant: Assistant | None = None,
    deleter: Deleter | None = None,
) -> procrastinate.App:
    connector = procrastinate.PsycopgConnector(conninfo=libpq_url(str(settings.database_url)))
    app = procrastinate.App(connector=connector)

    @app.periodic(cron=f"* * * * * */{settings.reconciler_tick_seconds}")
    @app.task(name=TICK_TASK, queue=QUEUE, queueing_lock=TICK_TASK)
    async def reconciler_tick(timestamp: int) -> None:
        await reconcile_once(settings, factory, store)
        await enqueue_due_steps(app, factory)
        if assistant is not None:
            await enqueue_due_assists(app, factory)
        if deleter is not None:
            await enqueue_due_deletions(app, factory)

    @app.task(name=DELETE_TASK, queue=PIPELINE_QUEUE)
    async def delete_study(study_id: str) -> None:
        if deleter is not None:
            await deleter.run(UUID(study_id))

    @app.task(name=STEP_TASK, queue=PIPELINE_QUEUE)
    async def advance_study(study_id: str) -> None:
        await pipeline.advance(UUID(study_id))

    @app.task(name=OVERVIEW_TASK, queue=PIPELINE_QUEUE)
    async def write_overview(item_id: str) -> None:
        if assistant is not None:
            await assistant.overview(UUID(item_id))

    @app.task(name=QUESTION_TASK, queue=PIPELINE_QUEUE)
    async def answer_question(item_id: str) -> None:
        if assistant is not None:
            await assistant.answer(UUID(item_id))

    @app.periodic(cron="* * * * *")
    @app.task(name=CLEANUP_TASK, queue=QUEUE, queueing_lock=CLEANUP_TASK)
    async def clear_stalled(timestamp: int) -> None:
        await clear_stalled_jobs(app.job_manager)

    return app


async def run(settings: Settings) -> None:
    engine = create_engine(settings)
    redis = create_redis(settings)
    factory = create_session_factory(engine)
    store = EventStore(factory, EventBus(redis))
    artifacts = S3ArtifactStore(settings)
    gateway = build_gateway(settings, factory)
    pipeline = build_pipeline(settings, factory, store, artifacts, gateway)
    deleter = Deleter(
        sessions=factory,
        artifacts=artifacts,
        execution=pipeline.execution,
        inference=pipeline.inference,
        lease=pipeline.lease,
    )
    app = build_app(
        settings, store, factory, pipeline, Assistant(factory, artifacts, gateway), deleter
    )
    logger.info("worker_started", fake_pipeline=settings.fake_pipeline_enabled)
    try:
        async with app.open_async():
            # Separate workers: long pipeline steps must never hold up the tick.
            await asyncio.gather(
                app.run_worker_async(
                    name="tick",
                    queues=[QUEUE],
                    concurrency=1,
                    delete_jobs=DeleteJobCondition.SUCCESSFUL,
                ),
                app.run_worker_async(
                    name="pipeline",
                    queues=[PIPELINE_QUEUE],
                    concurrency=PIPELINE_CONCURRENCY,
                    delete_jobs=DeleteJobCondition.SUCCESSFUL,
                ),
            )
    finally:
        await redis.aclose()
        await engine.dispose()
        logger.info("worker_stopped")


def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    preflight(settings)
    asyncio.run(run(settings))


def preflight(settings: Settings) -> None:
    """Stop before taking any job if a path the pipeline reads is not visible here, or a
    directory it writes (the spend logs) is not writable."""
    check_writable(writable_paths(settings))
    for check in check_paths(required_paths(settings)):
        logger.warning("worker_optional_path_missing", purpose=check.purpose, path=str(check.path))


if __name__ == "__main__":
    main()
