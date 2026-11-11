from __future__ import annotations

from itertools import pairwise

import pytest

from app.compute.run_states import (
    TERMINAL,
    TRANSITIONS,
    RunTransitionError,
    assert_transition,
    can_transition,
)
from app.contracts.execution import RunStatus as S
from app.db.models import RUN_STATUSES


def test_every_status_has_a_row_and_matches_the_database() -> None:
    assert set(TRANSITIONS) == set(S)
    assert {s.value for s in S} == set(RUN_STATUSES)


def test_terminal_states_have_no_exit() -> None:
    for status in TERMINAL:
        assert TRANSITIONS[status] == frozenset()


def test_the_happy_path_is_allowed() -> None:
    path = [S.PLANNED, S.QUEUED, S.PREPARING, S.RUNNING, S.COLLECTING, S.DONE]
    for current, target in pairwise(path):
        assert_transition(current, target)


def test_a_cache_hit_goes_straight_to_done() -> None:
    assert can_transition(S.PLANNED, S.DONE)


def test_every_non_terminal_state_can_fail_or_be_cancelled() -> None:
    for status in set(S) - TERMINAL:
        assert can_transition(status, S.FAILED)
        assert can_transition(status, S.CANCELLED)


def test_skipping_execution_is_refused() -> None:
    with pytest.raises(RunTransitionError):
        assert_transition(S.QUEUED, S.DONE)
    with pytest.raises(RunTransitionError):
        assert_transition(S.DONE, S.RUNNING)


def test_the_cache_key_harness_version_matches_the_harness_package() -> None:
    import tomllib
    from pathlib import Path

    from app.compute.backend import HARNESS_VERSION

    pyproject = Path(__file__).resolve().parents[4] / "harness" / "pyproject.toml"
    assert tomllib.loads(pyproject.read_text())["project"]["version"] == HARNESS_VERSION
