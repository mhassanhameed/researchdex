"""Verdict policy 1.3 end to end: a Study whose in-scope targets were confirmed before any run
gets a second class "within approved scope" next to the whole-paper class; confirming after the
first run started gives no scoped class, with the reason."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select

from app.compute.fake import FakeBackend
from app.core.config import Settings
from app.db.models import Revision, Run, Study, Target
from app.db.models import Verdict as VerdictRow
from app.studies.comparison import build_report
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _approve,
    _drive,
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]

SCOPE = "The 32-unit network only (test scope)."


async def _scoped_study(
    pipeline: Pipeline, settings: Settings, sha: str, *, confirm_after_runs: bool
) -> tuple[UUID, UUID]:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha=sha)
    await pipeline.advance(study_id)  # PLANNING -> GENERATING -> AWAITING_APPROVAL
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None
        study.run_scope = SCOPE  # after the Coder ran: its recorded opening is unchanged
        targets = (await session.scalars(select(Target).where(Target.study_id == study_id))).all()
        chosen = next(t for t in targets if "32" in t.description)
        when = datetime.now(UTC) + (timedelta(days=1) if confirm_after_runs else timedelta(0))
        chosen.confirmed_by, chosen.confirmed_at = owner, when
        chosen.confirmed_actor = "operator-script"
    await _approve(pipeline, settings, study_id, owner)
    study = await _drive(pipeline, study_id)
    assert study.status == "CLASSIFIED"
    return study_id, chosen.id


async def test_a_scope_confirmed_before_runs_gets_a_class_within_it(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, chosen = await _scoped_study(pipeline, settings, "s1" * 32, confirm_after_runs=False)
    async with pipeline.sessions() as session:
        revision = await session.scalar(select(Revision).where(Revision.study_id == study_id))
        verdicts = (await session.scalars(select(VerdictRow))).all()
        study = await session.get(Study, study_id)
        assert revision is not None and study is not None
        report = await build_report(session, study, revision)
    assert revision.classification is not None  # the whole-paper class is still computed
    assert revision.scoped_classification is not None
    excluded = {UUID(e["target_id"]) for e in revision.scope_excluded}
    assert chosen not in excluded
    assert excluded == {v.target_id for v in verdicts} - {chosen}
    assert revision.scoped_reasons[0].endswith("(within approved scope)")
    assert any(SCOPE in r for r in revision.scoped_reasons)
    assert any("the operator operator-script" in r for r in revision.scoped_reasons)
    assert report.scoped is not None and report.scoped.label == (
        f"{revision.scoped_classification} within approved scope"
    )
    assert {e.target_id for e in report.scoped.excluded} == excluded
    assert all(v.policy_version == "1.4" for v in verdicts)


async def test_a_scope_confirmed_after_the_first_run_gets_no_scoped_class(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, _ = await _scoped_study(pipeline, settings, "s2" * 32, confirm_after_runs=True)
    async with pipeline.sessions() as session:
        revision = await session.scalar(select(Revision).where(Revision.study_id == study_id))
        first = await session.scalar(select(Run.started_at).order_by(Run.started_at).limit(1))
    assert revision is not None and first is not None
    assert revision.classification is not None and revision.scoped_classification is None
    assert revision.scoped_reasons and revision.scoped_reasons[0].startswith(
        "no scoped class: a target was confirmed into the scope after the first run started"
    )
