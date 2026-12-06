"""Write the plain-language overview for existing Studies (made before overviews existed).

    uv run python -m scripts.assist_backfill <study id>[,<study id>...] [--ask-suggested]

Runs the worker's own code (app/studies/overview.py) through the configured gateway: replay
locally (recordings), live in production (spend caps and the Study budget apply).
`--ask-suggested` also asks each suggested question as the Study's owner, so offline mode can
show answered questions.
"""

from __future__ import annotations

import argparse
import asyncio
from uuid import UUID

from sqlalchemy import select

from app.core.artifacts import S3ArtifactStore
from app.core.config import get_settings
from app.core.llm.gateway import build_gateway
from app.db.models import PaperOverview, PaperQuestion, Study
from app.db.session import create_engine, create_session_factory
from app.studies.overview import Assistant, ensure_overview


async def run(study_ids: list[UUID], ask: bool) -> None:
    settings = get_settings()
    engine = create_engine(settings)
    try:
        sessions = create_session_factory(engine)
        assistant = Assistant(
            sessions, S3ArtifactStore(settings), build_gateway(settings, sessions)
        )
        for study_id in study_ids:
            async with sessions.begin() as session:
                study = await session.get(Study, study_id)
                if study is None:
                    raise SystemExit(f"no such Study: {study_id}")
                await ensure_overview(session, study)
            async with sessions() as session:
                overview = await session.scalar(
                    select(PaperOverview).where(PaperOverview.paper_id == study.paper_id)
                )
            if overview is None:
                raise SystemExit(f"no overview row for {study_id}")
            await assistant.overview(overview.id)
            async with sessions() as session:
                overview = await session.get(PaperOverview, overview.id)
            print(f"{study_id}: overview {overview.status if overview else '?'}")
            if not ask or overview is None or overview.status != "ready":
                continue
            for question in overview.content.get("questions", []):
                async with sessions.begin() as session:
                    row = PaperQuestion(
                        study_id=study.id, user_id=study.owner_id, question=question
                    )
                    session.add(row)
                    await session.flush()
                    question_id = row.id
                await assistant.answer(question_id)
                async with sessions() as session:
                    done = await session.get(PaperQuestion, question_id)
                found = bool(done and done.answer.get("found"))
                print(f"  {question!r}: {'answered' if found else 'not found in the paper'}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("studies")
    parser.add_argument("--ask-suggested", action="store_true")
    args = parser.parse_args()
    asyncio.run(run([UUID(s) for s in args.studies.split(",")], args.ask_suggested))
