"""Developer-only endpoints. Mounted only when `settings.dev_endpoints_enabled`
(local, test and CI only), so they can never reach the demo or production builds.

    POST /api/v1/dev/fake-runs   {"speed": 1.0}   → 202 {run_id, paper_id, events_path, steps}

Starts the scripted fake run in the background. Connect to `events_path` with a
WebSocket (or poll it with GET) to watch the events arrive.
"""

from __future__ import annotations

import asyncio
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.events import EventStore, get_event_store
from app.core.events.fake import build_fake_run_script, play_fake_run
from app.core.logging import get_logger

router = APIRouter(prefix="/dev", tags=["dev"])
logger = get_logger(__name__)


class FakeRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speed: float = Field(default=1.0, gt=0, le=100, description="2.0 = twice as fast.")


class FakeRunStarted(BaseModel):
    run_id: UUID
    paper_id: UUID
    events_path: str
    steps: int


def _report_failure(task: asyncio.Task[int]) -> None:
    if not task.cancelled() and (exc := task.exception()) is not None:
        logger.error("fake_run_failed", task=task.get_name(), error=repr(exc))


@router.post("/fake-runs", status_code=status.HTTP_202_ACCEPTED, response_model=FakeRunStarted)
async def start_fake_run(
    request: Request,
    store: Annotated[EventStore, Depends(get_event_store)],
    body: FakeRunRequest | None = None,
) -> FakeRunStarted:
    speed = body.speed if body else 1.0
    run_id, paper_id = uuid4(), uuid4()

    # An in-process task: this developer route does not use the job queue. Keep a reference so it
    # is not garbage-collected mid-run, and so shutdown can cancel it.
    task = asyncio.create_task(
        play_fake_run(store, run_id, paper_id, speed=speed), name=f"fake-run-{run_id}"
    )
    tasks: set[asyncio.Task[int]] = request.app.state.background_tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    task.add_done_callback(_report_failure)

    logger.info("fake_run_started", run_id=str(run_id), speed=speed)
    return FakeRunStarted(
        run_id=run_id,
        paper_id=paper_id,
        events_path=f"/api/v1/runs/{run_id}/events",
        steps=len(build_fake_run_script()),
    )
