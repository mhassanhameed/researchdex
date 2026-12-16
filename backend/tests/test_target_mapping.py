"""15 Dec 2026: a target is mapped to the experiments the Coder's experiments.json lists for it,
before any text matching; a claim about three experiments is never judged on two of them."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.compute.fake import FakeBackend
from app.core.config import Settings
from app.db.models import ExperimentPlan, Implementation, Revision, Study, Target
from app.db.models import Verdict as VerdictRow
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


async def test_links_decide_before_text_and_a_three_way_claim_is_not_a_pair(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="a7" * 32)
    await pipeline.advance(study_id)  # PLANNING -> GENERATING -> AWAITING_APPROVAL
    async with pipeline.sessions.begin() as session:
        revision = await session.scalar(select(Revision).where(Revision.study_id == study_id))
        assert revision is not None
        plan = await session.scalar(
            select(ExperimentPlan).where(ExperimentPlan.revision_id == revision.id)
        )
        implementation = await session.get(Implementation, revision.implementation_id)
        source = await session.scalar(select(Target).where(Target.study_id == study_id))
        assert plan is not None and implementation is not None and source is not None
        added = [
            Target(
                study_id=study_id, evidence_id=source.evidence_id, kind="ordering",
                description=text, metric="test accuracy", split="test", observed={},
                primary=True, testable=True,
            )
            for text in ("64 hidden units are better than 32 hidden units",
                         "64 hidden units are better than 32 hidden units and a deep network")
        ]  # fmt: skip
        session.add_all(added)
        await session.flush()
        pair, three_way = (str(t.id) for t in added)
        plan.entries = [
            {**e, "target_ids": [*e["target_ids"], pair, three_way]} for e in plan.entries
        ]
        planning = implementation.experiments
        written = planning["experiments"]["experiments"]
        assert len(written) == 2
        both = [{**e, "targets": [*e["targets"], "T90", "T91"]} for e in written]
        # The third experiment of the claim is listed by the Coder and never ran.
        both.append({**written[0], "key": "deep", "targets": ["T91"]})
        implementation.experiments = {
            **planning,
            "target_ids": {**planning["target_ids"], "T90": pair, "T91": three_way},
            "experiments": {**planning["experiments"], "experiments": both},
        }
    await _approve(pipeline, settings, study_id, owner)
    study: Study = await _drive(pipeline, study_id)
    assert study.status == "CLASSIFIED"
    async with pipeline.sessions() as session:
        verdicts = {str(v.target_id): v for v in (await session.scalars(select(VerdictRow))).all()}
    assert len(verdicts[pair].experiments) == 2
    assert verdicts[three_way].outcome == "undetermined"
    assert "no comparable run of deep, part of the claim" in verdicts[three_way].reason
