"""Stage 7: a known deviation of the reproduction is recorded as ASSUMED, with its reason, and
reaches the Coder with the ledger; it never becomes STATED and never replaces stated text."""

from __future__ import annotations

from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.compute.fake import FakeBackend
from app.contracts.understanding import AddDeviationRequest
from app.core.config import Settings
from app.core.errors import ConflictError
from app.db.models import AuditLog, Parameter, ParameterSet, Study
from app.studies.pipeline import Pipeline
from app.studies.understanding import add_deviation
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _get,
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]

BATCH_NORM = AddDeviationRequest(
    path="deviation.batch_norm.devices",
    value="1 GPU (the paper: 2 GPUs)",
    rationale="The reproduction trains on one GPU, so batch-norm statistics cover the whole "
    "mini-batch of 128, where the paper's two GPUs each normalised 64 images.",
)


async def _waiting(pipeline: Pipeline, sha: str) -> tuple[Study, UUID]:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha=sha)
    async with pipeline.sessions.begin() as session:  # _study skips confirmation; undo that
        row = await session.get(Study, study_id)
        assert row is not None
        row.status = "AWAITING_INPUT"
    study = await _get(pipeline, study_id)
    assert study.status == "AWAITING_INPUT"
    return study, owner


async def test_a_deviation_is_assumed_with_its_reason_and_attributed(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    study, owner = await _waiting(pipeline, "v1" * 32)
    async with pipeline.sessions() as session:
        row = await add_deviation(
            session, owner_id=owner, study_id=study.id, request=BATCH_NORM,
            actor="modal_dod script (operator: operator-script)",
        )  # fmt: skip
    assert row.label == "ASSUMED" and row.evidence_ids == []
    assert row.origin == "operator"
    assert (row.rationale or "").startswith("Deviation from the paper: The reproduction")
    async with pipeline.sessions() as session:
        sets = (
            await session.scalars(
                select(ParameterSet).where(ParameterSet.study_id == study.id)
                .order_by(ParameterSet.created_at)
            )
        ).all()  # fmt: skip
        latest = (
            await session.scalars(select(Parameter).where(Parameter.set_id == sets[-1].id))
        ).all()
        audit = await session.scalar(
            select(AuditLog).where(AuditLog.action == "study.deviation_recorded")
        )
    assert len(sets) == 2 and sets[-1].parent_id == sets[0].id  # history kept, nothing edited
    assert sum(p.path == BATCH_NORM.path for p in latest) == 1
    assert len(latest) > 1  # the rest of the ledger carried over
    assert audit is not None and "operator" in audit.data["actor"]


async def test_a_deviation_needs_a_reason_its_own_path_and_a_waiting_study(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend
) -> None:
    with pytest.raises(ValidationError):
        AddDeviationRequest(path="optimization.learning_rate", value="0.1", rationale="x" * 30)
    with pytest.raises(ValidationError):
        AddDeviationRequest(path="deviation.x", value="1", rationale="too short")
    study, owner = await _waiting(pipeline, "v2" * 32)
    async with pipeline.sessions.begin() as session:
        row = await session.get(Study, study.id)
        assert row is not None
        row.status = "PLANNING"
    async with pipeline.sessions() as session:
        with pytest.raises(ConflictError, match="waits for input"):
            await add_deviation(
                session,
                owner_id=owner,
                study_id=study.id,
                request=BATCH_NORM,
            )


def test_a_reports_warning_calls_a_deviation_a_deviation() -> None:
    """The clean CC4 report said the deviation was 'added from the paper by the operator'. It is
    a decision about the reproduction, and the report now says so."""
    from app.studies.comparison import deviation_warning

    note = deviation_warning(
        {"deviation.batch_norm.devices": "operator", "optimization.lr": "extractor"}
    )
    assert note is not None
    assert "knowingly deviates" in note and "deviation.batch_norm.devices" in note
    assert "operator, an automation agent" in note and "optimization.lr" not in note
    assert "from the paper by" not in note
    assert deviation_warning({"optimization.lr": "operator"}) is None
