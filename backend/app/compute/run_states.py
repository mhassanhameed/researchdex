"""Run lifecycle (blueprint §9.2) as data: which status may follow which."""

from __future__ import annotations

from typing import Final

from app.contracts.execution import RunStatus
from app.core.errors import AppError

S = RunStatus
TERMINAL: Final = frozenset({S.DONE, S.FAILED, S.CANCELLED})
ACTIVE: Final = frozenset({S.QUEUED, S.PREPARING, S.RUNNING, S.COLLECTING})

_ENDINGS: Final = {S.FAILED, S.CANCELLED}
TRANSITIONS: Final[dict[RunStatus, frozenset[RunStatus]]] = {
    S.PLANNED: frozenset({S.AWAITING_APPROVAL, S.QUEUED, S.DONE, *_ENDINGS}),  # DONE: cache hit
    S.AWAITING_APPROVAL: frozenset({S.QUEUED, *_ENDINGS}),
    # QUEUED: claimed under the Study's lease, before a submit that is idempotent by run id.
    # PREPARING (image build, data) happens inside the backend's submit.
    S.QUEUED: frozenset({S.PREPARING, S.RUNNING, S.PAUSED, *_ENDINGS}),
    S.PREPARING: frozenset({S.RUNNING, S.PAUSED, *_ENDINGS}),
    S.RUNNING: frozenset({S.COLLECTING, S.DONE, S.PAUSED, *_ENDINGS}),
    S.COLLECTING: frozenset({S.DONE, *_ENDINGS}),
    S.PAUSED: frozenset({S.QUEUED, *_ENDINGS}),
    S.DONE: frozenset(),
    S.FAILED: frozenset(),
    S.CANCELLED: frozenset(),
}


class RunTransitionError(AppError):
    status_code = 409
    code = "run_transition"


def can_transition(current: RunStatus, target: RunStatus) -> bool:
    return target in TRANSITIONS[current]


def assert_transition(current: RunStatus, target: RunStatus) -> None:
    if not can_transition(current, target):
        raise RunTransitionError(f"a run cannot go from {current} to {target}")
