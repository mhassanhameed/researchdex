"""The background worker: runs the reconciler tick on a schedule.

python -m app.worker
"""

from __future__ import annotations

import asyncio
from typing import Final

import procrastinate
from procrastinate.jobs import DeleteJobCondition, Status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.events import EventBus, EventStore
from app.core.logging import configure_logging, get_logger
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.studies.reconciler import tick

logger = get_logger(__name__)

TICK_TASK: Final = "reconciler.tick"
CLEANUP_TASK: Final = "reconciler.clear_stalled"
QUEUE: Final = "reconciler"
STALLED_AFTER_SECONDS: Final = 60


def libpq_url(sqlalchemy_url: str) -> str:
    """Procrastinate uses psycopg, which does not understand SQLAlchemy's `+asyncpg`."""
    return sqlalchemy_url.replace("postgresql+asyncpg://", "postgresql://", 1)


def build_app(
    settings: Settings, store: EventStore, factory: async_sessionmaker[AsyncSession]
) -> procrastinate.App:
    connector = procrastinate.PsycopgConnector(conninfo=libpq_url(str(settings.database_url)))
    app = procrastinate.App(connector=connector)

    @app.periodic(cron=f"* * * * * */{settings.reconciler_tick_seconds}")
    @app.task(name=TICK_TASK, queue=QUEUE, queueing_lock=TICK_TASK)
    async def reconciler_tick(timestamp: int) -> None:
        await tick(factory, store, step_seconds=settings.fake_step_seconds)

    @app.periodic(cron="* * * * *")
    @app.task(name=CLEANUP_TASK, queue=QUEUE, queueing_lock=CLEANUP_TASK)
    async def clear_stalled(timestamp: int) -> None:
        """A killed worker leaves its tick job in `doing` forever. Ticks are safe to drop."""
        stalled = await app.job_manager.get_stalled_jobs(
            seconds_since_heartbeat=STALLED_AFTER_SECONDS, task_name=TICK_TASK
        )
        for job in stalled:
            if job.id is not None:
                await app.job_manager.finish_job_by_id_async(
                    job.id, status=Status.FAILED, delete_job=True
                )
                logger.warning("stalled_tick_cleared", job_id=job.id)

    return app


async def run(settings: Settings) -> None:
    engine = create_engine(settings)
    redis = create_redis(settings)
    factory = create_session_factory(engine)
    store = EventStore(factory, EventBus(redis))
    app = build_app(settings, store, factory)
    logger.info("worker_started", fake_pipeline=settings.fake_pipeline_enabled)
    try:
        async with app.open_async():
            await app.run_worker_async(
                queues=[QUEUE], concurrency=1, delete_jobs=DeleteJobCondition.SUCCESSFUL
            )
    finally:
        await redis.aclose()
        await engine.dispose()
        logger.info("worker_stopped")


def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    asyncio.run(run(settings))


if __name__ == "__main__":
    main()
