"""Liveness, readiness and Prometheus scrape endpoints.

- `/health/live`  : the process is up. Never touches dependencies (Docker/K8s
                    restart the container only if this fails).
- `/health/ready` : Postgres and Redis both answer within the timeout. Returns
                    503 otherwise, so load balancers and `docker compose` wait.
- `/metrics`      : Prometheus text format.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.metrics import DEPENDENCY_UP, render_latest
from app.db.redis import ping_redis
from app.db.session import ping_database

router = APIRouter(tags=["health"])
logger = get_logger(__name__)

CheckStatus = Literal["ok", "error"]


class LiveResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str


class DependencyCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: CheckStatus
    latency_ms: float
    error: str | None = None


class ReadyResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: CheckStatus
    checks: dict[str, DependencyCheck]


async def _run_check(
    name: str, probe: Callable[[], Awaitable[None]], timeout_s: float
) -> DependencyCheck:
    start = time.perf_counter()
    try:
        async with asyncio.timeout(timeout_s):
            await probe()
    except Exception as exc:  # a probe may fail in many ways; all mean "not ready"
        DEPENDENCY_UP.labels(name).set(0)
        logger.warning("dependency_unready", dependency=name, error=repr(exc))
        return DependencyCheck(
            status="error",
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
            error=type(exc).__name__,  # class name only: never leak DSNs/hosts
        )
    DEPENDENCY_UP.labels(name).set(1)
    return DependencyCheck(status="ok", latency_ms=round((time.perf_counter() - start) * 1000, 2))


@router.get("/health/live", response_model=LiveResponse)
async def live(request: Request) -> LiveResponse:
    settings: Settings = request.app.state.settings
    return LiveResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env.value,
    )


@router.get(
    "/health/ready",
    response_model=ReadyResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadyResponse}},
)
async def ready(request: Request, response: Response) -> ReadyResponse:
    settings: Settings = request.app.state.settings
    timeout_s = settings.dependency_timeout_s
    engine = request.app.state.engine
    redis = request.app.state.redis

    postgres_check, redis_check = await asyncio.gather(
        _run_check("postgres", lambda: ping_database(engine), timeout_s),
        _run_check("redis", lambda: ping_redis(redis), timeout_s),
    )
    checks = {"postgres": postgres_check, "redis": redis_check}
    healthy = all(check.status == "ok" for check in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ok" if healthy else "error", checks=checks)


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    payload, content_type = render_latest()
    return Response(content=payload, media_type=content_type)
