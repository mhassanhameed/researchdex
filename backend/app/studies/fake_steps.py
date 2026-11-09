"""The route a simulated Study takes. No paper is analysed and nothing is executed.

The classification here is the one exception to "classifications come only from the verdict
engine" (ADR 0003): it is always INCONCLUSIVE, states why, and every event says `fake: true`.
"""

from __future__ import annotations

from typing import Final

from app.studies.states import StudyStatus as S

FAKE_MAX_REVISIONS: Final = 2
FAKE_CLASSIFICATION: Final = "INCONCLUSIVE"
FAKE_REASON: Final = "fake pipeline: no paper analysed, no experiment executed"

_NEXT: Final = {
    S.CREATED: S.INGESTING,
    S.INGESTING: S.EXTRACTING,
    S.EXTRACTING: S.PLANNING,
    S.PLANNING: S.GENERATING,
    S.GENERATING: S.EXECUTING,
    S.EXECUTING: S.COMPARING,
    S.DIAGNOSING: S.INFERRING,
    S.INFERRING: S.REVISING,
    S.REVISING: S.GENERATING,
}


def next_fake_status(current: S, *, revision_number: int, max_revisions: int) -> S:
    """The state after `current`. Raises KeyError for a state the fake path never enters."""
    if current is S.COMPARING:
        return S.CLASSIFIED if revision_number >= max_revisions else S.DIAGNOSING
    return _NEXT[current]
