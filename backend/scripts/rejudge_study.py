"""Judge a classified Study again from its stored runs, after a fix to the verdict rules' code.

Starts no run and spends nothing. Without --apply it only prints the class before and after.

    python -m scripts.rejudge_study <study_id> --note "<why, one sentence>" [--apply]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.events import Event, EventIn
from app.contracts.parsed import ParsedPaper
from app.core.artifacts import S3ArtifactStore
from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.events import EventBus, EventStore
from app.db.models import Paper, Study
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.studies.comparison import Comparison
from app.studies.pipeline import parsed_key


async def _no_lease(*_: Any) -> Study:
    raise RuntimeError("judging again takes no lease")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("study", type=UUID)
    parser.add_argument("--note", required=True)
    parser.add_argument("--apply", action="store_true", help="write; without it, a dry run")
    args = parser.parse_args()
    settings = get_settings()
    engine = create_engine(settings)
    redis = create_redis(settings)
    sessions = create_session_factory(engine)
    events = EventStore(sessions, EventBus(redis))
    artifacts = S3ArtifactStore(settings)

    async def publish(session: AsyncSession, items: list[EventIn]) -> list[Event]:
        record_audit(
            session,
            action="study.rejudged",
            user_id=None,
            target=str(args.study),
            data={"note": args.note, "actor": "operator-script (rejudge_study)"},
        )
        return [await events.append_in_session(session, item) for item in items]

    try:
        async with sessions() as session:
            study = await session.get(Study, args.study)
            paper = await session.get(Paper, study.paper_id) if study is not None else None
            if paper is None:
                raise SystemExit("no such Study")
            key = parsed_key(paper)
        parsed = ParsedPaper.model_validate_json(await artifacts.get_bytes(key))
        comparison = Comparison(sessions, events, publish, _no_lease)
        summary = await comparison.rejudge(args.study, args.note, parsed, apply=args.apply)
        sys.stdout.write(json.dumps({**summary, "written": args.apply}, indent=1) + "\n")
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
