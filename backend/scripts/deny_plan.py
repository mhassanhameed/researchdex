"""Deny a Study's waiting plan as the operator, as a person would when the plan runs nothing.

    uv run python -m scripts.deny_plan <study_id> --reason "..."

Code refuses to approve a plan that runs nothing (`aded752`); denying it is what a person can
do, as was done for the SIR SynthPapers under v1.10. Used for the v1.15 masked copies, where it
is disclosed as a deviation from v1.15 item 4 ("the plan approved as proposed"). The decision
and the reason are in the audit log.
"""

from __future__ import annotations

import argparse
import asyncio
from uuid import UUID

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.events import EventBus, EventStore
from app.db.models import Study
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.studies.execution import decide_plan
from scripts.modal_dod import OPERATOR, say


async def run(study_id: UUID, reason: str) -> None:
    settings = get_settings()
    engine = create_engine(settings)
    redis = create_redis(settings)
    sessions = create_session_factory(engine)
    events = EventStore(sessions, EventBus(redis))
    try:
        async with sessions() as session:
            study = await session.get(Study, study_id)
            if study is None or study.status != "AWAITING_APPROVAL":
                raise SystemExit(f"study {study_id} is not waiting for an approval")
            record_audit(
                session,
                action="plan.approval_note",
                user_id=study.owner_id,
                target=str(study_id),
                data={"by": OPERATOR, "basis": reason},
            )
            await decide_plan(
                session,
                events,
                settings,
                owner_id=study.owner_id,
                study_id=study_id,
                approve=False,
                actor=OPERATOR,
            )
        async with sessions() as session:
            after = await session.get(Study, study_id)
        say(f"plan denied; study {study_id} is {after.status if after else '?'}")
    finally:
        await redis.aclose()
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("study", type=UUID)
    parser.add_argument("--reason", required=True)
    args = parser.parse_args()
    asyncio.run(run(args.study, args.reason))


if __name__ == "__main__":
    main()
