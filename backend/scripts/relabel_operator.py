"""Stage 7 (the user's U-S6-5 decision): Stage 6's "owner additions" were made by an
automation agent through `modal_dod` on the script account, so they are recorded as the
operator's.

Only rows of Studies owned by the script account change, and only from origin "user" to
"operator" (an authority downgrade, never an upgrade). Each Study gets an audit row. Verdict rows
are never rewritten: they stay as computed; reports read the corrected origin from now on.

    uv --directory backend run python -m scripts.relabel_operator [--apply]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Final

from sqlalchemy import select, update

from app.core.audit import record_audit
from app.core.config import get_settings
from app.db.models import Parameter, ParameterSet, Study, Target, User
from app.db.session import create_engine, create_session_factory
from app.spec.checks import OPERATOR_ADDED, OWNER_ADDED
from scripts.modal_dod import OWNER

ACTOR: Final = "operator-script (modal_dod script, Stage 6)"


def say(text: str) -> None:
    sys.stdout.write(text + "\n")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="write; without it, a dry run")
    args = parser.parse_args()
    engine = create_engine(get_settings())
    sessions = create_session_factory(engine)
    try:
        async with sessions.begin() as session:
            owner = await session.scalar(select(User).where(User.email == OWNER))
            if owner is None:
                say("no script account: nothing to relabel")
                return
            studies = list(
                (await session.scalars(select(Study.id).where(Study.owner_id == owner.id))).all()
            )
            targets = (
                await session.scalars(
                    select(Target).where(Target.study_id.in_(studies), Target.origin == "user")
                )
            ).all()
            sets = select(ParameterSet.id).where(ParameterSet.study_id.in_(studies))
            values = (
                await session.scalars(
                    select(Parameter).where(Parameter.set_id.in_(sets), Parameter.origin == "user")
                )
            ).all()
            confirmed = (
                await session.scalars(
                    select(Target).where(
                        Target.study_id.in_(studies),
                        Target.confirmed_by == owner.id,
                        Target.confirmed_actor.is_(None),
                    )
                )
            ).all()
            say(
                f"script account studies: {len(studies)}; targets user->operator: {len(targets)}; "
                f"values user->operator: {len(values)}; confirmations to attribute: "
                f"{len(confirmed)}"
            )
            if not args.apply:
                say("dry run: nothing written (pass --apply)")
                return
            by_study: dict[str, int] = {}
            for t in targets:
                by_study[str(t.study_id)] = by_study.get(str(t.study_id), 0) + 1
            await session.execute(
                update(Target)
                .where(Target.id.in_([t.id for t in targets]))
                .values(origin="operator")
            )
            await session.execute(
                update(Parameter)
                .where(Parameter.id.in_([p.id for p in values]))
                .values(origin="operator")
            )
            await session.execute(
                update(Parameter)
                .where(Parameter.id.in_([p.id for p in values]), Parameter.rationale == OWNER_ADDED)
                .values(rationale=OPERATOR_ADDED.format(actor=ACTOR))
            )
            await session.execute(
                update(Target)
                .where(Target.id.in_([t.id for t in confirmed]))
                .values(confirmed_actor=ACTOR)
            )
            changed = {t.study_id for t in (*targets, *confirmed)}
            changed |= set(
                (
                    await session.scalars(
                        select(ParameterSet.study_id).where(
                            ParameterSet.id.in_({p.set_id for p in values})
                        )
                    )
                ).all()
            )
            for study_id in sorted(changed):
                record_audit(
                    session,
                    action="study.provenance_relabelled",
                    user_id=None,
                    target=str(study_id),
                    data={
                        "from": "user",
                        "to": "operator",
                        "actor": ACTOR,
                        "targets": by_study.get(str(study_id), 0),
                        "why": "U-S6-5 decision: automation agent additions are the operator's",
                    },
                )
            say("applied")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
