"""Report a classified Study under both rules (Stage 7): the whole-paper class (policy 1.2 rule,
unchanged in 1.3) and policy 1.3's class within the approved scope. READ-ONLY: it recomputes
from stored records and writes nothing to the database; stored verdicts stay as computed.

    uv --directory backend run python -m scripts.classify_both_rules <study_id> --out <file.json>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app.compare.classify import ScopedClassification
from app.compare.policy import load_policy
from app.core.config import get_settings
from app.db.models import Revision, Study
from app.db.models import Verdict as VerdictRow
from app.db.session import create_engine, create_session_factory
from app.studies.comparison import _judge_all, _load, scoped_class


def say(text: str) -> None:
    sys.stdout.write(text + "\n")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("study", type=UUID)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    engine = create_engine(get_settings())
    sessions = create_session_factory(engine)
    policy = load_policy()
    try:
        async with sessions() as session:
            study = await session.get(Study, args.study)
            if study is None or study.current_revision_id is None:
                raise SystemExit("no classified Study with that id")
            revision = await session.get(Revision, study.current_revision_id)
            assert revision is not None  # noqa: S101
            stored = (
                await session.scalars(
                    select(VerdictRow).where(VerdictRow.revision_id == revision.id)
                )
            ).all()
            loaded = await _load(session, study.id, revision.id)
        result, verdicts, _, _ = _judge_all(loaded, policy, None)
        scoped = scoped_class(loaded, verdicts, policy)
        # The recomputation must give the stored outcomes (no margin changed in 1.3).
        recomputed = {v.target_id: v.outcome.value for v in verdicts}
        mismatch = {
            str(r.target_id): (r.outcome, recomputed.get(str(r.target_id)))
            for r in stored
            if recomputed.get(str(r.target_id)) != r.outcome
        }
        names = {t.id: t.description for t in loaded[0]}
        out = {
            "study_id": str(study.id),
            "revision": revision.number,
            "computed_at": datetime.now(UTC).isoformat(),
            "read_only": True,
            "stored": {
                "classification": revision.classification,
                "policy_versions": sorted({r.policy_version for r in stored}),
            },
            "recomputed_outcomes_match_stored": not mismatch,
            "mismatches": mismatch,
            "whole_paper": {
                "rule": "policy 1.2 classification (unchanged in 1.3)",
                "classification": result.study_class.value,
                "reasons": list(result.reasons),
                "warnings": list(result.warnings),
            },
            "within_approved_scope": (
                {
                    "rule": "policy 1.3, decided by the user after seeing CC4 (disclosed)",
                    "classification": scoped.classification.study_class.value,
                    "label": scoped.label,
                    "reasons": list(scoped.classification.reasons),
                    "excluded": [
                        {
                            "target": names.get(v.target_id, v.target_id),
                            "primary": v.primary,
                            "outcome": v.outcome.value,
                        }
                        for v in scoped.excluded
                    ],
                }
                if isinstance(scoped, ScopedClassification)
                else {"classification": None, "why": scoped}
            ),
        }
        text = json.dumps(out, indent=2)
        say(text)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text + "\n")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
