"""Admin-only operations (Stage 7): the Ops summary and the compute kill switch."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Request, Response, status
from fastapi import Path as FastApiPath

from app.api.deps import AppSettings, CsrfProtectedUser, CurrentUser, DbSession, rate_limit
from app.contracts.ops import (
    ComputePauseOut,
    ComputePauseRequest,
    InviteCreatedOut,
    InviteCreateRequest,
    InviteList,
    OpsSummaryOut,
)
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


# ---------------------------------------------------------------- invites (UI round 2)
@router.get("/invites", response_model=InviteList)
async def list_invites(principal: CurrentUser, session: DbSession) -> InviteList:
    return await service.list_invites(session, role=principal.role)


@router.post("/invites", response_model=InviteCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_invite(
    body: InviteCreateRequest,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    settings: AppSettings,
) -> InviteCreatedOut:
    service.require_admin(principal.role)
    await rate_limit(
        request,
        name="invite",
        max_hits=settings.rate_invite_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    return await service.create_invite(
        session,
        actor_id=principal.user_id,
        role=principal.role,
        valid_for=timedelta(days=body.days),
    )


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invite(
    invite_id: Annotated[str, FastApiPath(pattern="^[0-9a-f]{64}$")],
    principal: CsrfProtectedUser,
    session: DbSession,
) -> Response:
    await service.revoke_invite(
        session, actor_id=principal.user_id, role=principal.role, invite=invite_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
