"""Dec 2026, end to end on replay and the FakeBackend: the owner confirms one of a paper's
targets, so the confirmed target defines the run scope. The Coder sees only that target (and the
selected-targets rules), the other targets are listed as "not selected by the user", the runs go
ahead, and the Study gets both the whole-paper class and the class within the approved scope.

The Coder transcript replayed here is HAND-WRITTEN (a test double), not a model recording: a
generated scope changes the Coder's opening, so no recorded conversation can match it. It is
written to a temporary directory and keyed exactly as the pipeline keys a real conversation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from app.codegen.prompts import SELECTED_RULES, SYSTEM, TOOLS, opening
from app.codegen.scopes import NOT_SELECTED, is_generated
from app.codegen.service import coder_input
from app.compute.fake import FakeBackend
from app.core.config import Environment, LlmModeName, Settings
from app.core.llm.conversation import conversation_hash
from app.core.llm.pricing import EXTRACTION_MODEL
from app.db.models import ExperimentPlan, Implementation, Revision, Study, Target
from app.studies.comparison import build_report
from app.studies.pipeline import Pipeline
from app.studies.understanding import confirm_targets
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    SYNTH,
    _approve,
    _drive,
    backend,
    pipeline,
    sessions,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions"]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env=Environment.TEST,
        llm_mode=LlmModeName.REPLAY,
        llm_coder_recordings_dir=tmp_path / "coder",
        _env_file=None,
    )


def _bundle(parameters: list[Any]) -> tuple[str, dict[str, Any]]:
    """experiment.py and experiments.json for one experiment serving T1 (the confirmed target)."""
    config = [p for p in parameters if p.config_field and (p.required or p.choices)]
    fields = "\n".join(f"        {p.name}: object" for p in config) or "        pass"
    reads = " + ".join(f"len(str(cfg.{p.name}))" for p in config) or "1"
    code = (
        "from pydantic import BaseModel\n\n\nclass Experiment:\n"
        f"    class Config(BaseModel):\n{fields}\n\n"
        "    def run(self, cfg, ctx):\n"
        f"        size = {reads}\n"
        "        for step in range(3):\n"
        "            ctx.log('loss', size / (step + 1.0 + ctx.seed), step)\n"
        "        ctx.log('accuracy', 1.0 - 1.0 / (size + ctx.seed + 2.0), 3, split='test')\n"
    )
    params = {p.name: p.choices[0] for p in config if p.choices}
    choices = {p.name: "pytorch_default" for p in config if p.unstated_detail}
    experiments = {
        "experiments": [
            {
                "key": "selected",
                "description": "the confirmed target only",
                "params": params,
                "datasets": [],
                "targets": ["T1"],
                "metrics": ["loss", "accuracy"],
                "implementation_choices": choices,
            }
        ],
        "not_run": [],
    }
    return code, experiments


def _transcript(key: str, code: str, experiments: dict[str, Any]) -> dict[str, Any]:
    usage = {"input_tokens": 1, "output_tokens": 1}
    calls = [
        {"type": "tool_use", "id": "toolu_w1", "name": "write_file",
         "input": {"path": "experiment.py", "content": code}},
        {"type": "tool_use", "id": "toolu_w2", "name": "write_file",
         "input": {"path": "experiments.json", "content": json.dumps(experiments)}},
        {"type": "tool_use", "id": "toolu_s1", "name": "run_smoke", "input": {}},
    ]  # fmt: skip
    return {
        "key": key,
        "model": EXTRACTION_MODEL,
        "purpose": "coder:hand-written test double",
        "recorded_at": "",
        "turns": [
            {"assistant": calls, "stop_reason": "tool_use", "usage": usage},
            {
                "assistant": [{"type": "text", "text": "Bundle written; smoke passed."}],
                "stop_reason": "end_turn",
                "usage": usage,
            },
        ],
        "tool_results": [
            [
                {"type": "tool_result", "tool_use_id": "toolu_w1", "content": "wrote",
                 "is_error": False},
                {"type": "tool_result", "tool_use_id": "toolu_w2", "content": "wrote",
                 "is_error": False},
                {"type": "tool_result", "tool_use_id": "toolu_s1", "content": "PASS",
                 "is_error": False},
            ]
        ],
    }  # fmt: skip


async def test_confirmed_targets_define_the_scope_from_coder_to_classification(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    from app.db.models import Paper, User

    pdf = (SYNTH / "cc1_mlp.pdf").read_bytes()
    sha = "5e" * 32
    import io

    await pipeline.artifacts.put_file(sha, io.BytesIO(pdf), content_type="application/pdf")
    async with pipeline.sessions.begin() as session:
        user = User(email="scope@x.org", password_hash="x")
        paper = Paper(filename="cc1_mlp.pdf", object_key=sha, sha256=sha)
        session.add_all([user, paper])
        await session.flush()
        study = Study(owner_id=user.id, paper_id=paper.id, title="selected")
        session.add(study)
    study_id, owner = study.id, user.id
    await pipeline.advance(study_id)  # INGESTING, EXTRACTING -> AWAITING_INPUT

    async with pipeline.sessions() as session:
        targets = list(
            (await session.scalars(select(Target).where(Target.study_id == study_id))).all()
        )
        testable = sorted((t for t in targets if t.testable), key=lambda t: t.description)
        assert len(testable) >= 2
        # A scope is generated only when the user leaves out a testable primary target.
        left_out = next(t for t in testable if t.primary)
        chosen = next(t for t in testable if t.id != left_out.id)
        others = [t for t in testable if t.id != chosen.id]
        await confirm_targets(
            session, pipeline.events, owner_id=owner, study_id=study_id, target_ids=[chosen.id]
        )
    async with pipeline.sessions() as session:
        stored = await session.get(Study, study_id)
    assert stored is not None and is_generated(stored.run_scope)

    # The Coder's opening: only the confirmed target, and the selected-targets rules.
    checked = await pipeline._checked(study_id)
    selected = checked.model_copy(
        update={"targets": tuple(t for t in checked.targets if t.description == chosen.description)}
    )
    item, parameters, refs = coder_input(
        selected, title="", scope=stored.run_scope, selected_only=True
    )
    text = opening(item)
    assert list(refs) == ["T1"] and chosen.description in text
    assert all(o.description not in text for o in others)
    assert all(rule in text for rule in SELECTED_RULES)
    assert "- mnist: the four gzip files, not unpacked" in text  # wired from the registry
    key = conversation_hash(EXTRACTION_MODEL, SYSTEM, text, TOOLS)
    code, experiments = _bundle(parameters)
    settings.llm_coder_recordings_dir.mkdir(parents=True)
    (settings.llm_coder_recordings_dir / f"{key}.json").write_text(
        json.dumps(_transcript(key, code, experiments))
    )

    await pipeline.advance(study_id)  # PLANNING -> GENERATING -> plan
    async with pipeline.sessions() as session:
        study_row = await session.get(Study, study_id)
        implementation = await session.scalar(
            select(Implementation).where(Implementation.study_id == study_id)
        )
        plan = await session.scalar(
            select(ExperimentPlan)
            .join(Revision, Revision.id == ExperimentPlan.revision_id)
            .where(Revision.study_id == study_id)
        )
    assert study_row is not None, "study vanished"
    assert implementation is not None, study_row.failure_reason
    assert implementation.generator["replayed"] is True
    assert implementation.generator["scope_rule"].startswith("none")
    planning = implementation.experiments
    assert planning["measure_full"] is True
    assert planning["unselected"] == sorted(str(o.id) for o in others)
    assert plan is not None
    unselected = [n for n in plan.not_run if n["reason"] == NOT_SELECTED]
    assert len(unselected) == 1
    assert sorted(unselected[0]["target_ids"]) == sorted(str(o.id) for o in others)
    reproduce = [e for e in plan.entries if e["purpose"] == "reproduce"]
    assert reproduce and all(e["target_ids"] == [str(chosen.id)] for e in reproduce)

    if study_row.status == "AWAITING_APPROVAL":
        await _approve(pipeline, settings, study_id, owner)
    final = await _drive(pipeline, study_id, ticks=120)
    assert final.status == "CLASSIFIED", final.failure_reason
    async with pipeline.sessions() as session:
        revision = await session.scalar(select(Revision).where(Revision.study_id == study_id))
        assert revision is not None
        report = await build_report(session, final, revision)
    assert revision.classification is not None  # the whole-paper class is still computed
    assert revision.scoped_classification is not None
    excluded = {UUID(e["target_id"]) for e in revision.scope_excluded}
    assert chosen.id not in excluded and {o.id for o in others} <= excluded
    assert report.scoped is not None
    assert report.scoped.label == f"{revision.scoped_classification} within approved scope"
