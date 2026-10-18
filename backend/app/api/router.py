"""Top-level router composition.

Operational endpoints (health, metrics) live at the root. Every product endpoint
lives under `/api/v1`, and each track mounts its own domain router here:

    api_v1.include_router(papers.router)     # Yousaf, Week 1 Wed
    api_v1.include_router(runs.router)       # Azaan
    api_v1.include_router(events.router)     # Hassan, Week 1 Wed (WebSocket)
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api import health

API_V1_PREFIX = "/api/v1"

api_v1 = APIRouter(prefix=API_V1_PREFIX)

root_router = APIRouter()
root_router.include_router(health.router)
root_router.include_router(api_v1)
