"""Request and response bodies of the `/api/v1/studies` routes."""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Final
from uuid import UUID

from pydantic import Field, field_validator

from app.contracts.common import Contract
from app.contracts.comparison import StudyClassName

# ASCII digits only, matched with fullmatch: this value ends up in a URL we build.
ARXIV_ID: Final = re.compile(
    r"[0-9]{4}\.[0-9]{4,5}(v[0-9]{1,3})?"  # 2401.01234v2
    r"|[a-z-]{2,20}(\.[A-Z]{2})?/[0-9]{7}(v[0-9]{1,3})?"  # cs.AI/0601001 style ids from before 2007
)


def is_valid_arxiv_id(value: str) -> bool:
    return ARXIV_ID.fullmatch(value) is not None


class ArxivImportRequest(Contract):
    arxiv_id: str = Field(max_length=64)
    title: str | None = Field(default=None, max_length=300)

    @field_validator("arxiv_id")
    @classmethod
    def _valid_id(cls, value: str) -> str:
        if not is_valid_arxiv_id(value):
            raise ValueError("not a valid arXiv identifier")
        return value


class StudyStatus(StrEnum):
    """The states of a Study (ADR 0007; transitions in app/studies/states.py)."""

    CREATED = "CREATED"
    INGESTING = "INGESTING"
    EXTRACTING = "EXTRACTING"
    PLANNING = "PLANNING"
    GENERATING = "GENERATING"
    EXECUTING = "EXECUTING"
    COMPARING = "COMPARING"
    DIAGNOSING = "DIAGNOSING"
    INFERRING = "INFERRING"
    REVISING = "REVISING"
    AWAITING_INPUT = "AWAITING_INPUT"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PAUSED = "PAUSED"
    CLASSIFIED = "CLASSIFIED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


class StudyOut(Contract):
    id: UUID
    title: str
    status: StudyStatus
    is_fake: bool
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime
    # UI round 2 (the studies list). The paper's own title as extracted, when known, and the
    # whole-paper class of the current revision exactly as the verdict rules produced it (never
    # the scoped one: a list row must not read better than the report).
    paper_title: str | None = None
    classification: StudyClassName | None = None


class StudyList(Contract):
    studies: list[StudyOut]


class DeleteOutcome(StrEnum):
    """What happened to one Study in a delete request (UI round 2)."""

    DELETED = "deleted"  # gone now
    STOPPING = "stopping"  # hidden now; removed once its runs have been stopped and settled
    NOT_FOUND = "not_found"  # not this user's Study, or already deleted
    ACTIVE = "active"  # still working and the request did not ask to stop it
    FAILED = "failed"


class StudyDeleteOut(Contract):
    id: UUID
    title: str
    outcome: DeleteOutcome  # deleted or stopping


class BulkDeleteRequest(Contract):
    ids: list[UUID] = Field(min_length=1, max_length=50)
    stop: bool = False  # also stop Studies that are still working


class BulkDeleteItem(Contract):
    id: UUID
    outcome: DeleteOutcome
    title: str | None = None
    message: str | None = None


class BulkDeleteOut(Contract):
    results: list[BulkDeleteItem]  # one per id, in the order given


class StudyTransitionPayload(Contract):
    """One change of a Study's state."""

    from_status: str
    to_status: str
    revision_number: int | None = None
    fake: bool
    reason: str | None = None


class RevisionCreatedPayload(Contract):
    revision_id: UUID
    number: int = Field(ge=1)
    parent_id: UUID | None = None
    reason: str
    fake: bool


class StudyClassifiedPayload(Contract):
    classification: str
    reasons: list[str]
    revision_number: int = Field(ge=1)
    fake: bool
