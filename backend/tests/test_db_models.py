"""The schema enforces its rules: checks, uniqueness, cascades, and vector search."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.models import (
    EMBEDDING_DIM,
    Evidence,
    MethodSpecRecord,
    Paper,
    Parameter,
    ParameterSet,
    Revision,
    Study,
    Target,
    User,
)

pytestmark = pytest.mark.integration


def _paper(name: str = "attention.pdf", **overrides: object) -> Paper:
    fields: dict[str, object] = {
        "filename": name,
        "object_key": f"papers/{name}",
        "sha256": hashlib.sha256(name.encode()).hexdigest(),
    }
    fields.update(overrides)
    return Paper(**fields)


def _unit_vector(index: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIM
    vector[index] = 1.0
    return vector


@pytest.fixture
def sessions(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db_engine, expire_on_commit=False)


async def test_server_defaults_fill_id_status_and_timestamps(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions.begin() as session:
        paper = _paper()
        session.add(paper)
    async with sessions() as session:
        stored = await session.get(Paper, paper.id)

    assert stored is not None
    assert stored.status == "uploaded"
    assert stored.created_at.tzinfo is not None


async def test_invalid_status_is_rejected(sessions: async_sessionmaker[AsyncSession]) -> None:
    with pytest.raises(IntegrityError, match="ck_papers_status"):
        async with sessions.begin() as session:
            session.add(_paper(status="exploded"))


async def test_same_pdf_cannot_be_stored_twice(sessions: async_sessionmaker[AsyncSession]) -> None:
    async with sessions.begin() as session:
        session.add(_paper())
    with pytest.raises(IntegrityError, match="uq_papers_sha256"):
        async with sessions.begin() as session:
            session.add(_paper())


async def test_deleting_a_paper_deletes_its_evidence(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions.begin() as session:
        paper = _paper()
        session.add(paper)
        await session.flush()
        session.add(
            Evidence(
                paper_id=paper.id,
                key="eq1",
                type="equation",
                page=4,
                bbox=[1.0, 2.0, 3.0, 4.0],
                content=r"\frac{QK^T}{\sqrt{d_k}}",
            )
        )

    async with sessions.begin() as session:
        await session.delete(await session.get(Paper, paper.id))

    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Evidence)) == 0


async def _stored_study(session: AsyncSession) -> Study:
    user = User(email="owner@example.org", password_hash="x")
    paper = _paper()
    session.add_all([user, paper])
    await session.flush()
    study = Study(owner_id=user.id, paper_id=paper.id, title="A study")
    session.add(study)
    await session.flush()
    return study


async def _evidence(session: AsyncSession, study: Study) -> Evidence:
    evidence = Evidence(paper_id=study.paper_id, key="q1", type="text", page=1, content="quote")
    session.add(evidence)
    await session.flush()
    return evidence


async def test_deleting_a_study_deletes_its_understanding(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions.begin() as session:
        study = await _stored_study(session)
        evidence = await _evidence(session, study)
        ledger = ParameterSet(study_id=study.id, created_reason="extraction")
        session.add(ledger)
        await session.flush()
        session.add_all(
            [
                MethodSpecRecord(
                    study_id=study.id,
                    version=1,
                    spec={"objective": "x"},
                    schema_version="0.6.0",
                    created_by="llm",
                ),
                Parameter(set_id=ledger.id, path="optimizer.lr", value=0.1, label="STATED"),
                Target(
                    study_id=study.id,
                    evidence_id=evidence.id,
                    kind="scalar",
                    description="Test accuracy",
                ),
            ]
        )

    async with sessions.begin() as session:
        await session.delete(await session.get(Study, study.id))

    async with sessions() as session:
        for table in (MethodSpecRecord, ParameterSet, Parameter, Target):
            assert await session.scalar(select(func.count()).select_from(table)) == 0


@pytest.mark.parametrize("label", ["GUESSED", "stated", ""])
async def test_a_parameter_needs_one_of_the_seven_labels(
    sessions: async_sessionmaker[AsyncSession], label: str
) -> None:
    async with sessions.begin() as session:
        study = await _stored_study(session)
        ledger = ParameterSet(study_id=study.id, created_reason="extraction")
        session.add(ledger)
        await session.flush()
        ledger_id = ledger.id
    with pytest.raises(IntegrityError, match="ck_parameters_label"):
        async with sessions.begin() as session:
            session.add(Parameter(set_id=ledger_id, path="a", value=1, label=label))


async def test_a_path_appears_once_per_ledger_snapshot(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions.begin() as session:
        study = await _stored_study(session)
        ledger = ParameterSet(study_id=study.id, created_reason="extraction")
        session.add(ledger)
        await session.flush()
        ledger_id = ledger.id
        session.add(Parameter(set_id=ledger_id, path="a", value=1, label="STATED"))
    with pytest.raises(IntegrityError, match="uq_parameters_set_id_path"):
        async with sessions.begin() as session:
            session.add(Parameter(set_id=ledger_id, path="a", value=2, label="ASSUMED"))


async def test_bbox_must_have_four_numbers(sessions: async_sessionmaker[AsyncSession]) -> None:
    async with sessions.begin() as session:
        paper = _paper()
        session.add(paper)
    with pytest.raises(IntegrityError, match="ck_evidence_bbox_has_four_numbers"):
        async with sessions.begin() as session:
            session.add(
                Evidence(
                    paper_id=paper.id,
                    key="eq1",
                    type="equation",
                    page=4,
                    bbox=[1.0, 2.0],
                    content="x",
                )
            )


async def test_nearest_evidence_by_meaning(sessions: async_sessionmaker[AsyncSession]) -> None:
    """pgvector works end to end: store embeddings, find the closest by cosine distance."""
    async with sessions.begin() as session:
        paper = _paper()
        session.add(paper)
        await session.flush()
        for index, key in enumerate(("p1", "p2", "p3")):
            session.add(
                Evidence(
                    paper_id=paper.id,
                    key=key,
                    type="text",
                    page=1,
                    content=f"chunk {key}",
                    embedding=_unit_vector(index),
                )
            )

    query_vector = _unit_vector(1)
    query_vector[0] = 0.2  # mostly like p2, a little like p1
    async with sessions() as session:
        keys = (
            await session.scalars(
                select(Evidence.key)
                .order_by(Evidence.embedding.cosine_distance(query_vector))
                .limit(2)
            )
        ).all()

    assert list(keys) == ["p2", "p1"]


async def _study(session: AsyncSession, **overrides: object) -> Study:
    user = User(email="a@example.org", password_hash="x")
    paper = _paper()
    session.add_all([user, paper])
    await session.flush()
    fields: dict[str, object] = {"owner_id": user.id, "paper_id": paper.id, "title": "Adam"}
    fields.update(overrides)
    study = Study(**fields)
    session.add(study)
    await session.flush()
    return study


async def test_study_defaults(sessions: async_sessionmaker[AsyncSession]) -> None:
    async with sessions.begin() as session:
        study = await _study(session)
    async with sessions() as session:
        stored = await session.get(Study, study.id)

    assert stored is not None
    assert (stored.status, stored.is_fake, stored.max_revisions) == ("CREATED", False, 3)


async def test_invalid_study_status_is_rejected(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    with pytest.raises(IntegrityError, match="ck_studies_status"):
        async with sessions.begin() as session:
            await _study(session, status="REPRODUCED")


async def test_max_revisions_must_be_positive(sessions: async_sessionmaker[AsyncSession]) -> None:
    with pytest.raises(IntegrityError, match="ck_studies_max_revisions_positive"):
        async with sessions.begin() as session:
            await _study(session, max_revisions=0)


async def test_invalid_classification_is_rejected(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    with pytest.raises(IntegrityError, match="ck_revisions_classification"):
        async with sessions.begin() as session:
            study = await _study(session)
            session.add(Revision(study_id=study.id, number=1, classification="reproduced"))


async def test_revision_number_is_unique_within_a_study(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    with pytest.raises(IntegrityError, match="uq_revisions_study_id_number"):
        async with sessions.begin() as session:
            study = await _study(session)
            session.add_all(
                [Revision(study_id=study.id, number=1), Revision(study_id=study.id, number=1)]
            )


async def test_deleting_a_study_with_a_current_revision_removes_revisions(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions.begin() as session:
        study = await _study(session)
        revision = Revision(study_id=study.id, number=1)
        session.add(revision)
        await session.flush()
        study.current_revision_id = revision.id

    async with sessions.begin() as session:
        await session.delete(await session.get(Study, study.id))

    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Revision)) == 0


async def test_paper_used_by_a_study_cannot_be_deleted(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions.begin() as session:
        study = await _study(session)
    with pytest.raises(IntegrityError, match="fk_studies_paper_id_papers"):
        async with sessions.begin() as session:
            await session.delete(await session.get(Paper, study.paper_id))
