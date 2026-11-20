"""Admin-only operations (Stage 7): the Ops summary and the compute kill switch."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CsrfProtectedUser, CurrentUser, DbSession
from app.contracts.ops import ComputePauseOut, ComputePauseRequest, OpsSummaryOut
from app.ops import service

router = APIRouter(prefix="/ops", tags=["ops"])


@router.get("/summary", response_model=OpsSummaryOut)
async def get_summary(principal: CurrentUser, session: DbSession) -> OpsSummaryOut:
    return await service.summary(session, role=principal.role)


@router.put("/compute-pause", response_model=ComputePauseOut)
async def set_compute_pause(
    body: ComputePauseRequest, principal: CsrfProtectedUser, session: DbSession
) -> ComputePauseOut:
    return await service.set_compute_pause(
        session,
        actor_id=principal.user_id,
        role=principal.role,
        paused=body.paused,
        reason=body.reason,
    )
