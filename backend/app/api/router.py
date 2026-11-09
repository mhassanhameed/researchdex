"""Top-level router composition.

Operational endpoints (health, metrics) live at the root. Every product endpoint
lives under `/api/v1`, and each track mounts its own domain router here:

    api_v1.include_router(papers.router)     # Yousaf
    api_v1.include_router(tools.router)      # Azaan

Developer-only routes (`app/api/dev.py`) are mounted separately in `create_app`,
and only when `settings.dev_endpoints_enabled`.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api import auth, events, health, studies

API_V1_PREFIX = "/api/v1"

api_v1 = APIRouter(prefix=API_V1_PREFIX)
api_v1.include_router(auth.router)
api_v1.include_router(events.router)
api_v1.include_router(studies.router)

root_router = APIRouter()
root_router.include_router(health.router)
root_router.include_router(api_v1)
