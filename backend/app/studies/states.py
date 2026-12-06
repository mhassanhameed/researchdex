"""The states of a Study and the transitions allowed between them (ADR 0007)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from app.contracts.studies import (
    StudyStatus as StudyStatus,  # re-exported: domain code imports it here
)
from app.core.errors import AppError

S = StudyStatus

TERMINAL: Final = frozenset({S.CLASSIFIED, S.FAILED, S.BLOCKED, S.CANCELLED})
WAITING: Final = frozenset({S.AWAITING_INPUT, S.AWAITING_APPROVAL, S.PAUSED})
ACTIVE: Final = frozenset(StudyStatus) - TERMINAL - WAITING

_ENDED_EARLY: Final = frozenset({S.FAILED, S.BLOCKED, S.CANCELLED})

_PIPELINE: Final[Mapping[StudyStatus, frozenset[StudyStatus]]] = {
    S.CREATED: frozenset({S.INGESTING}),
    S.INGESTING: frozenset({S.EXTRACTING}),
    S.EXTRACTING: frozenset({S.PLANNING}),
    S.PLANNING: frozenset({S.GENERATING}),
    S.GENERATING: frozenset({S.EXECUTING}),
    S.EXECUTING: frozenset({S.COMPARING}),
    S.COMPARING: frozenset({S.DIAGNOSING, S.CLASSIFIED}),
    S.DIAGNOSING: frozenset({S.INFERRING, S.REVISING, S.CLASSIFIED}),
    # Stage 5: an inference ends in Revision n+1 (REVISING) or, when it is rejected, not possible
    # or misspecified, back where it started (CLASSIFIED; BLOCKED is in _ENDED_EARLY).
    S.INFERRING: frozenset({S.REVISING, S.CLASSIFIED}),
    # Revision n+1 reuses the implementation (inferred values are Config inputs): no Coder call.
    S.REVISING: frozenset({S.GENERATING, S.EXECUTING}),
}

TRANSITIONS: Final[Mapping[StudyStatus, frozenset[StudyStatus]]] = {
    **{state: targets | WAITING | _ENDED_EARLY for state, targets in _PIPELINE.items()},
    # A waiting Study resumes in the pipeline state its cause allows, or ends.
    **dict.fromkeys(WAITING, ACTIVE | _ENDED_EARLY),
    **{state: frozenset() for state in TERMINAL},
    # "Infer missing details" / "revise and re-run" (Stage 5): the only exits from an ended
    # Study, taken by an explicit user action, never by the pipeline itself.
    S.CLASSIFIED: frozenset({S.INFERRING}),
    S.BLOCKED: frozenset({S.INFERRING}),
}


class InvalidTransitionError(AppError):
    code = "invalid_transition"


def can_transition(current: StudyStatus, target: StudyStatus) -> bool:
    return target in TRANSITIONS[current]


def assert_transition(current: StudyStatus, target: StudyStatus) -> None:
    if not can_transition(current, target):
        raise InvalidTransitionError(f"a Study cannot go from {current} to {target}")
