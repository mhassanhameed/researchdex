"""Stage 7 (F22): the Lab runs one exploratory run with chosen values; it never touches what the
Study concluded (no verdict, no classification, no ledger, not the Study's plan)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.compute.fake import FakeBackend
from app.contracts.execution import LabRunRequest
from app.core.config import Settings
from app.core.errors import AppError, ConflictError
from app.db.models import ExperimentPlan, InferenceStudy, Report, Run, Study, Verdict
from app.inference.service import _base_entries
from app.ops import service as ops
from app.studies import lab
from app.studies.execution_views import load_execution
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _approve,
    _drive,
    _get,
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]

LR_PRIOR: dict[str, Any] = {
    "low": 1e-05, "high": 0.1, "hard": [1e-06, 1.0], "kind": "log_uniform",
    "name": "learning_rate", "categories": [],
}  # fmt: skip


async def _classified(pipeline: Pipeline, settings: Settings, sha: str) -> tuple[UUID, UUID]:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha=sha)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    assert (await _drive(pipeline, study_id)).status == "CLASSIFIED"
    return study_id, owner


async def _decided_inference(pipeline: Pipeline, study_id: UUID) -> None:
    async with pipeline.sessions.begin() as session:
        study = await session.get(Study, study_id)
        assert study is not None and study.current_revision_id is not None
        session.add(
            InferenceStudy(
                study_id=study_id,
                revision_id=study.current_revision_id,
                status="decided",
                method="npe",
                parameters=[
                    {
                        "path": "optimization.learning_rate",
                        "name": "learning_rate",
                        "prior": LR_PRIOR,
                        "default": 0.001,
                    },
                ],
                decision="rejected",
                decision_reason="test",
                decided_at=datetime.now(UTC),
            )
        )


async def _counts(pipeline: Pipeline, study_id: UUID) -> tuple[int, int, int]:
    async with pipeline.sessions() as session:
        verdicts = await session.scalar(select(func.count()).select_from(Verdict))
        reports = await session.scalar(
            select(func.count()).select_from(Report).where(Report.study_id == study_id)
        )
        plans = await session.scalar(
            select(func.count()).select_from(ExperimentPlan).where(ExperimentPlan.lab.is_(False))
        )
    return int(verdicts or 0), int(reports or 0), int(plans or 0)


async def test_the_lab_needs_a_classified_study_with_an_inference(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _classified(pipeline, settings, "l1" * 32)
    async with pipeline.sessions() as session:
        closed = await lab.view(session, owner_id=owner, study_id=study_id)
        with pytest.raises(ConflictError, match="estimate of the missing values"):
            await lab.start(
                session, settings, owner_id=owner, study_id=study_id,
                request=LabRunRequest(experiment="mlp_h64", values={}),
            )  # fmt: skip
    assert closed.available is False
    assert "Estimate the missing values" in (closed.reason or "")


async def test_a_lab_run_runs_and_changes_nothing_the_study_concluded(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _classified(pipeline, settings, "l2" * 32)
    await _decided_inference(pipeline, study_id)
    async with pipeline.sessions() as session:
        before_plan = (await load_execution(session, owner_id=owner, study_id=study_id)).plan
        opened = await lab.view(session, owner_id=owner, study_id=study_id)
    assert opened.available is True, opened.reason
    assert [p.path for p in opened.parameters] == ["optimization.learning_rate"]
    assert opened.parameters[0].low == 1e-05 and opened.parameters[0].high == 0.1
    experiment = opened.experiments[0].experiment
    before = await _counts(pipeline, study_id)
    submitted = len(backend.submitted)

    async with pipeline.sessions.begin() as session:
        started = await lab.start(
            session, settings, owner_id=owner, study_id=study_id,
            request=LabRunRequest(experiment=experiment,
                                  values={"optimization.learning_rate": 0.003}),
        )  # fmt: skip
    run = started.runs[0]
    assert run.run.purpose == "lab" and run.run.comparable is False
    assert "never compared" in (run.run.comparable_reason or "")
    assert run.values == {"optimization.learning_rate": 0.003}

    row: Run | None = None
    for _ in range(30):
        async with pipeline.sessions() as session:
            row = await session.get(Run, run.run.id)
        assert row is not None
        if row.status == "DONE":
            break
        await pipeline.advance(study_id)
    assert row is not None and row.status == "DONE"
    assert row.config["params"]["learning_rate"] == 0.003
    assert len(backend.submitted) == submitted + 1
    study = await _get(pipeline, study_id)
    assert study.status == "CLASSIFIED"
    assert study.next_step_at is None  # nothing left to poll
    assert await _counts(pipeline, study_id) == before  # no verdict, report or Study plan added
    async with pipeline.sessions() as session:
        after_plan = (await load_execution(session, owner_id=owner, study_id=study_id)).plan
    assert after_plan == before_plan


async def test_lab_values_are_checked_and_one_run_at_a_time(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _classified(pipeline, settings, "l3" * 32)
    await _decided_inference(pipeline, study_id)
    async with pipeline.sessions() as session:
        experiment = (await lab.view(session, owner_id=owner, study_id=study_id)).experiments[0]
    name = experiment.experiment
    cases: list[tuple[dict[str, float | int | str], str]] = [
        ({"optimization.learning_rate": 0.5}, "outside the prior range"),
        ({"optimization.batch_size": 32}, "not an inferred unknown"),
        ({"optimization.learning_rate": "fast"}, "needs a number"),
    ]
    for values, match in cases:
        async with pipeline.sessions() as session:
            with pytest.raises(AppError, match=match):
                await lab.start(
                    session, settings, owner_id=owner, study_id=study_id,
                    request=LabRunRequest(experiment=name, values=values),
                )  # fmt: skip
    async with pipeline.sessions.begin() as session:
        admin = await session.get(Study, study_id)
        assert admin is not None
        await ops.set_compute_pause(
            session, actor_id=owner, role="admin", paused=True, reason="test"
        )
    async with pipeline.sessions.begin() as session:
        await lab.start(
            session, settings, owner_id=owner, study_id=study_id,
            request=LabRunRequest(experiment=name, values={}),
        )  # fmt: skip
    with pytest.raises(ConflictError, match="still running"):
        async with pipeline.sessions() as session:
            await lab.start(
                session, settings, owner_id=owner, study_id=study_id,
                request=LabRunRequest(experiment=name, values={}),
            )  # fmt: skip
    submitted = len(backend.submitted)
    for _ in range(3):
        await pipeline.advance(study_id)
    assert len(backend.submitted) == submitted  # the kill switch holds Lab runs too


async def test_the_lab_shows_what_the_current_revision_runs_not_the_inference_start(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    """Found in the browser (Stage 7): after an accepted inference the Lab said "the current
    revision runs 0.001" (the value inference started from) while Revision 2 ran the inferred
    7.1e-5. The value shown must be the one the current revision's plan runs."""
    study_id, owner = await _classified(pipeline, settings, "l4" * 32)
    await _decided_inference(pipeline, study_id)
    async with pipeline.sessions.begin() as session:
        inference = await session.scalar(
            select(InferenceStudy).where(InferenceStudy.study_id == study_id)
        )
        assert inference is not None
        inference.parameters = [{**inference.parameters[0], "default": 0.05}]  # not what runs
    async with pipeline.sessions() as session:
        view = await lab.view(session, owner_id=owner, study_id=study_id)
        study = await session.get(Study, study_id)
        assert study is not None and study.current_revision_id is not None
        runs = {
            b.params["learning_rate"]
            for b in await _base_entries(session, study.current_revision_id)
        }
    assert len(runs) == 1 and runs != {0.05}
    assert [p.ledger_value for p in view.parameters] == [runs.pop()]
