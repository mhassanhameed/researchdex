"""The Study state table and the fake route through it."""

from __future__ import annotations

import itertools

import pytest

from app.core.config import Environment, Settings
from app.db.models import STUDY_STATUSES
from app.studies.fake_steps import next_fake_status
from app.studies.states import (
    ACTIVE,
    TERMINAL,
    TRANSITIONS,
    WAITING,
    InvalidTransitionError,
    StudyStatus,
    assert_transition,
    can_transition,
)

S = StudyStatus

ALLOWED_PIPELINE = {
    (S.CREATED, S.INGESTING),
    (S.INGESTING, S.EXTRACTING),
    (S.EXTRACTING, S.PLANNING),
    (S.PLANNING, S.GENERATING),
    (S.GENERATING, S.EXECUTING),
    (S.EXECUTING, S.COMPARING),
    (S.COMPARING, S.DIAGNOSING),
    (S.COMPARING, S.CLASSIFIED),
    (S.DIAGNOSING, S.INFERRING),
    (S.DIAGNOSING, S.REVISING),
    (S.DIAGNOSING, S.CLASSIFIED),
    (S.INFERRING, S.REVISING),
    (S.INFERRING, S.CLASSIFIED),  # Stage 5: rejected, not possible or misspecified
    (S.REVISING, S.GENERATING),
    (S.REVISING, S.EXECUTING),  # Stage 5: Revision n+1 reuses the implementation
    # Stage 5: "infer missing details" / "revise and re-run", a user action on an ended Study.
    (S.CLASSIFIED, S.INFERRING),
    (S.BLOCKED, S.INFERRING),
}
EARLY_END = {S.FAILED, S.BLOCKED, S.CANCELLED}
ALLOWED = (
    ALLOWED_PIPELINE
    | {(state, target) for state in ACTIVE for target in WAITING | EARLY_END}
    | {(state, target) for state in WAITING for target in ACTIVE | EARLY_END}
)
ALL_PAIRS = [(a, b) for a in StudyStatus for b in StudyStatus]


def test_states_match_the_database_constraint() -> None:
    assert {state.value for state in StudyStatus} == set(STUDY_STATUSES)


def test_every_state_is_in_the_table() -> None:
    assert set(TRANSITIONS) == set(StudyStatus)


@pytest.mark.parametrize(("current", "target"), ALL_PAIRS)
def test_every_transition_is_allowed_or_forbidden_as_specified(
    current: StudyStatus, target: StudyStatus
) -> None:
    expected = (current, target) in ALLOWED
    assert can_transition(current, target) is expected
    if expected:
        assert_transition(current, target)
    else:
        with pytest.raises(InvalidTransitionError):
            assert_transition(current, target)


@pytest.mark.parametrize("state", sorted(TERMINAL))
def test_terminal_states_have_no_way_out(state: StudyStatus) -> None:
    """FAILED and CANCELLED are final. CLASSIFIED and BLOCKED reopen only into INFERRING."""
    expected = {S.INFERRING} if state in {S.CLASSIFIED, S.BLOCKED} else set()
    assert TRANSITIONS[state] == frozenset(expected)


def _walk(max_revisions: int) -> list[StudyStatus]:
    state, revision, path = S.CREATED, 0, [S.CREATED]
    while state is not S.CLASSIFIED:
        if state in {S.PLANNING, S.REVISING}:
            revision += 1
        state = next_fake_status(state, revision_number=revision, max_revisions=max_revisions)
        path.append(state)
    return path


@pytest.mark.parametrize("max_revisions", [1, 2, 3, 5])
def test_the_loop_stops_at_max_revisions(max_revisions: int) -> None:
    path = _walk(max_revisions)
    assert path.count(S.COMPARING) == max_revisions
    assert path.count(S.REVISING) == max_revisions - 1
    for current, target in itertools.pairwise(path):
        assert can_transition(current, target)


def test_fake_path_for_two_revisions_visits_every_pipeline_state() -> None:
    assert set(_walk(2)) == (ACTIVE | {S.CLASSIFIED})


@pytest.mark.parametrize("state", sorted(WAITING | EARLY_END))
def test_the_fake_path_never_enters_waiting_or_failure_states(state: StudyStatus) -> None:
    with pytest.raises(KeyError):
        next_fake_status(state, revision_number=1, max_revisions=2)


def _settings(env: Environment, *, fake: bool) -> Settings:
    return Settings(app_env=env, fake_pipeline_enabled=fake, _env_file=None)


@pytest.mark.parametrize("env", [Environment.DEMO, Environment.PRODUCTION])
def test_deployed_environments_refuse_the_fake_pipeline(env: Environment) -> None:
    with pytest.raises(ValueError, match="FAKE_PIPELINE_ENABLED"):
        _settings(env, fake=True)


@pytest.mark.parametrize("env", [Environment.DEMO, Environment.PRODUCTION])
def test_deployed_environments_force_secure_cookies(env: Environment) -> None:
    assert _settings(env, fake=False).session_cookie_secure is True


def test_the_fake_pipeline_is_off_by_default() -> None:
    assert Settings(_env_file=None).fake_pipeline_enabled is False


@pytest.mark.parametrize("env", [Environment.DEMO, Environment.PRODUCTION])
def test_dev_routes_are_off_outside_developer_environments(env: Environment) -> None:
    assert _settings(env, fake=False).dev_endpoints_enabled is False
