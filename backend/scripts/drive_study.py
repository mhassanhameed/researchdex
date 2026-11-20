"""Drive an existing DoD Study to its end (Stage 6).

`uv run python -m scripts.drive_study <id> --approve-basis "<why>" --max-budget-usd <usd>
[--max-approvals 1] --yes-spend`

SPENDS MODAL CREDIT when the Study runs on Modal (the stage cap is still checked before every
sandbox). Used when a DoD driver stopped while runs were already in flight. A script never
approves silently (security audit R2-M2):
- a person must pass `--yes-spend`;
- a budget ceiling is required;
- the number of approvals is limited, and an approval that changes nothing stops the script;
- every decision records the script as its actor, with the basis.
"""

from __future__ import annotations

import argparse
import asyncio
import time
from decimal import Decimal
from uuid import UUID

from app.core.artifacts import S3ArtifactStore
from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.events import EventBus, EventStore
from app.core.llm.gateway import build_gateway
from app.db.models import Study
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.studies.execution import decide_plan
from app.studies.pipeline import build_pipeline
from scripts.modal_dod import say


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("study", type=UUID)
    parser.add_argument("--approve-basis", required=True)
    parser.add_argument("--max-budget-usd", type=Decimal, required=True)
    parser.add_argument("--max-approvals", type=int, default=1)
    parser.add_argument("--yes-spend", action="store_true", help="a person's consent to spend")
    args = parser.parse_args()
    if not (args.max_budget_usd.is_finite() and args.max_budget_usd >= 0):  # re-audit N-3
        raise SystemExit("--max-budget-usd must be a finite amount of at least 0")
    settings = get_settings()
    engine, redis = create_engine(settings), create_redis(settings)
    sessions = create_session_factory(engine)
    events = EventStore(sessions, EventBus(redis))
    pipeline = build_pipeline(
        settings, sessions, events, S3ArtifactStore(settings), build_gateway(settings, sessions)
    )
    approvals = 0
    try:
        deadline = time.monotonic() + 4 * 3600
        while time.monotonic() < deadline:
            async with sessions() as session:
                study = await session.get(Study, args.study)
            if study is None:
                raise SystemExit("no such Study")
            if study.status == "AWAITING_APPROVAL":
                if not args.yes_spend:
                    raise SystemExit("refused: approving spends money; a person passes --yes-spend")
                if approvals >= args.max_approvals:
                    raise SystemExit(f"stopped: {approvals} approval(s) given, the limit")
                before = Decimal(study.budget_usd)
                actor = f"drive_study script: {args.approve_basis}"[:500]
                async with sessions() as session:
                    record_audit(
                        session,
                        action="plan.approval_note",
                        user_id=study.owner_id,
                        target=str(study.id),
                        data={"by": "drive_study script", "basis": args.approve_basis},
                    )
                    await decide_plan(
                        session,
                        events,
                        settings,
                        owner_id=study.owner_id,
                        study_id=study.id,
                        approve=True,
                        actor=actor,
                        max_budget_usd=args.max_budget_usd,  # refused before anything is saved
                    )
                async with sessions() as session:
                    after_row = await session.get(Study, args.study)
                after = Decimal(after_row.budget_usd) if after_row else before
                approvals += 1
                if approvals > 1 and after == before:
                    raise SystemExit("stopped: an approval changed nothing (it would loop)")
                say(f"approved ({approvals}/{args.max_approvals}): {args.approve_basis}")
                continue
            if study.status in {"CLASSIFIED", "FAILED", "BLOCKED", "CANCELLED"}:
                say(f"study ended {study.status}")
                break
            await pipeline.advance(study.id)
            await asyncio.sleep(2)
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
