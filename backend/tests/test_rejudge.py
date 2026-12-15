"""A classified Study is judged again from its stored runs after a fix to the rules' code."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update

from app.compute.fake import FakeBackend
from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import Parameter, Report, Revision, Run, Study
from app.db.models import Verdict as VerdictRow
from app.studies.comparison import Comparison, _load
from app.studies.pipeline import Pipeline
from tests.test_scoped_classification import (
    _scoped_study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]


async def test_judging_again_caps_an_assumed_value_and_says_what_it_was(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, _ = await _scoped_study(pipeline, settings, "r1" * 32, confirm_after_runs=False)
    comparison = Comparison(
        pipeline.sessions, pipeline.events, pipeline._commit_events, pipeline._owned
    )
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None and study.current_revision_id is not None
        revision = await session.get(Revision, study.current_revision_id)
        assert revision is not None
        before = (revision.classification, revision.scoped_classification)
        run = await session.scalar(
            select(Run).where(Run.study_id == study_id, Run.fidelity == "L3").limit(1)
        )
        assert run is not None
        recorded = {d["path"] for d in run.config_diff}
        rows = (
            await session.scalars(
                select(Parameter).where(
                    Parameter.set_id == revision.parameter_set_id, Parameter.label == "STATED"
                )
            )
        ).all()
        row = next(
            p
            for p in rows
            if p.path not in recorded and p.path.rsplit(".", 1)[-1] in run.config["params"]
        )
        row.label, row.impact = "ASSUMED", "high"  # what the ledger should have said
        path, revision_id = row.path, revision.id
        runs = await session.scalar(select(func.count()).select_from(Run))
        verdicts = await session.scalar(select(func.count()).select_from(VerdictRow))

    async with pipeline.sessions() as session:
        facts = (await _load(session, study_id, revision_id))[2]
    assert facts["assumed_by_run"] and all(
        any(entry.startswith(path) for entry in entries)
        for entries in facts["assumed_by_run"].values()
    )

    dry = await comparison.rejudge(study_id, "A test fix.", apply=False)
    assert dry["before"] == before
    async with pipeline.sessions() as session:
        stored = await session.get(Revision, revision_id)
        assert stored is not None and not any("judged again" in r for r in stored.reasons)

    done = await comparison.rejudge(study_id, "A test fix.", apply=True)
    assert done == dry and done["verdicts_changed"] == []
    async with pipeline.sessions() as session:
        stored = await session.get(Revision, revision_id)
        report = await session.scalar(select(Report).where(Report.revision_id == revision_id))
        assert stored is not None and report is not None
        said = f"The class was {before[0]}, and {before[1]} within the approved scope."
        assert "judged again" in stored.reasons[-1] and said in stored.reasons[-1]
        assert said in stored.scoped_reasons[-1]
        assert (stored.classification, stored.scoped_classification) == done["after"]
        assert any("judged again" in w for w in report.snapshot["warnings"])
        assert await session.scalar(select(func.count()).select_from(Run)) == runs
        assert await session.scalar(select(func.count()).select_from(VerdictRow)) == verdicts

    async with pipeline.sessions.begin() as session:
        await session.execute(update(Report).values(shared_at=datetime.now(UTC)))
    with pytest.raises(AppError, match="was shared"):
        await comparison.rejudge(study_id, "A test fix.", apply=True)
