"""ResearchDex API entrypoint.

`create_app()` is a factory (not a module-level singleton) so tests can build an
app with overridden settings. Uvicorn runs it with `--factory`:

    uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import dev, events
from app.api.router import API_V1_PREFIX, root_router
from app.auth.fake_oidc import FakeOidc
from app.core.artifacts import S3ArtifactStore
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.events import EventBus, EventStore
from app.core.logging import configure_logging, get_logger
from app.core.middleware import (
    DemoModeMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.ingest.arxiv import ArxivFetcher, create_arxiv_http_client

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open shared clients on startup, close them on shutdown.

    Clients connect lazily, so the API starts even if Postgres/Redis are still
    booting; `/health/ready` reports 503 until they answer.
    """
    settings: Settings = app.state.settings
    engine = create_engine(settings)
    redis = create_redis(settings)
    session_factory = create_session_factory(engine)
    bus = EventBus(redis)
    arxiv_http = create_arxiv_http_client()
    # ADR 0017: the OpenID token and key endpoints (Google, or the developers' fake provider).
    oidc_http = httpx.AsyncClient(follow_redirects=False, timeout=15)

    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.redis = redis
    app.state.event_bus = bus
    app.state.event_store = EventStore(session_factory, bus)
    app.state.artifact_store = S3ArtifactStore(settings)
    app.state.arxiv_fetcher = ArxivFetcher(arxiv_http, timeout_s=settings.arxiv_timeout_s)
    app.state.oidc_http = oidc_http
    app.state.fake_oidc = FakeOidc() if settings.oidc_fake_enabled else None
    app.state.background_tasks = set()  # in-process tasks (e.g. fake runs), cancelled below
    logger.info("startup", env=settings.app_env.value, version=settings.app_version)
    try:
        yield
    finally:
        await _cancel_background_tasks(app.state.background_tasks)
        await arxiv_http.aclose()
        await oidc_http.aclose()
        await redis.aclose()
        await engine.dispose()
        logger.info("shutdown")


async def _cancel_background_tasks(tasks: set[asyncio.Task[object]]) -> None:
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title="ResearchDex API",
        version=settings.app_version,
        summary="Turn research papers into verified, runnable, explorable labs.",
        lifespan=lifespan,
        # Interactive docs are a dev convenience, not a production surface.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.state.settings = settings

    # Order: the last added middleware runs first. CORS must wrap everything so
    # even error responses carry CORS headers; request context sits inside it.
    if settings.demo_mode:
        app.add_middleware(DemoModeMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.session_cookie_secure)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["x-request-id"],
    )

    register_exception_handlers(app)
    app.include_router(root_router)
    if settings.dev_endpoints_enabled:
        app.include_router(dev.router, prefix=API_V1_PREFIX)
        app.include_router(events.router, prefix=API_V1_PREFIX)
    return app
