"""Bodies of the admin-only `/api/v1/ops` routes (Stage 7, F23 minimal Ops page)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.contracts.common import Contract


class ComputePauseOut(Contract):
    """The kill switch. While paused, no new run is submitted; runs already in flight finish."""

    paused: bool
    reason: str | None = None
    updated_at: datetime | None = None
    updated_by: str | None = None  # the admin's email


class ComputePauseRequest(Contract):
    paused: bool
    reason: str = Field(min_length=3, max_length=300)


class DaySpend(Contract):
    day: date
    llm_usd: Decimal
    compute_usd: Decimal


class StudySpend(Contract):
    study_id: UUID
    title: str
    owner: str
    llm_usd: Decimal
    compute_usd: Decimal


class Failure(Contract):
    kind: str  # "study" or "run"
    id: UUID
    study_id: UUID
    at: datetime
    reason: str | None


class OpsSummaryOut(Contract):
    pause: ComputePauseOut
    runs_by_status: dict[str, int]
    studies_by_status: dict[str, int]
    queued_jobs: int  # pipeline jobs waiting in the worker queue
    spend_by_day: list[DaySpend]  # the last 7 days, newest first, days with no spend included
    spend_by_study: list[StudySpend]  # the 20 most expensive Studies over the same 7 days
    failures: list[Failure]  # the 20 most recent, last 7 days


class InviteCreateRequest(Contract):
    """An admin asks for a new single-use invite code (UI round 2)."""

    days: int = Field(default=7, ge=1, le=30)  # until it expires


class InviteOut(Contract):
    """An invite code that can still be used. The code itself is shown once, when created."""

    id: str  # SHA-256 of the code: names it without revealing it
    hint: str  # its first characters, to tell codes apart
    created_at: datetime
    expires_at: datetime
    created_by: str | None  # the admin's email; None for `make invite`


class InviteCreatedOut(Contract):
    code: str  # shown once
    invite: InviteOut


class InviteList(Contract):
    invites: list[InviteOut]  # unused and not expired, newest first
