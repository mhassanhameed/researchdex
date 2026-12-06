"""The paper overview and questions about the paper (UI overhaul Phase 4).

The model proposes sentences, each with a quote and page; code verifies every quote with the
Method Spec's verifier and checks that every number in a sentence is in its quote. Unverified
overview sentences are kept only labelled `verified=False`; unverified answer sentences are dropped.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.contracts.common import Contract


class ProposedClaim(Contract):
    text: str = Field(min_length=1, max_length=500)
    quote: str = Field(max_length=800)
    page: int = Field(ge=1)


class ProposedTerm(Contract):
    term: str = Field(min_length=1, max_length=80)
    meaning: str = Field(min_length=1, max_length=300)
    quote: str = Field(max_length=800)
    page: int = Field(ge=1)


class OverviewProposal(Contract):
    """What the model returns for a paper overview."""

    summary: list[ProposedClaim] = Field(max_length=3)
    did: list[ProposedClaim] = Field(max_length=6)
    found: list[ProposedClaim] = Field(max_length=6)
    terms: list[ProposedTerm] = Field(max_length=8)
    questions: list[str] = Field(max_length=5)


class AnswerProposal(Contract):
    """What the model returns for a question: sentences with quotes, or found=false."""

    found: bool
    sentences: list[ProposedClaim] = Field(max_length=6)


class CheckedClaim(Contract):
    text: str
    page: int
    quote: str | None  # the page's own words when verified
    evidence_id: UUID | None
    verified: bool


class CheckedTerm(Contract):
    term: str
    meaning: str
    page: int
    evidence_id: UUID | None
    verified: bool


class PaperOverviewContent(Contract):
    """Stored in `paper_overviews.content`."""

    summary: list[CheckedClaim]
    did: list[CheckedClaim]
    found: list[CheckedClaim]
    terms: list[CheckedTerm]
    questions: list[str]


class PaperOverviewOut(Contract):
    status: Literal["missing", "pending", "ready", "failed"]
    content: PaperOverviewContent | None
    model: str | None
    generated_at: datetime | None
    # Shown when the model gave no suggested questions or there is no overview yet.
    fallback_questions: list[str]


class AskRequest(Contract):
    question: str = Field(min_length=3, max_length=500)


class QuestionOut(Contract):
    id: UUID
    question: str
    status: Literal["pending", "answered", "failed"]
    found: bool | None
    answer: list[CheckedClaim]
    created_at: datetime
    answered_at: datetime | None
