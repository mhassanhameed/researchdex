"""Stage 7, EVALUATION_PLAN v1.15 item 4 (c) and (b): record what the masked-copy Studies reached.

    uv --directory backend run python ../eval/stage7_e5_real_record.py

The inference summaries of R1 and R2 are written by `scripts.infer_dod`. R3's and R4's Studies
never reached an inference, so this script writes their record from the database (Study id,
status, failure reason, spend, time), with no model call. It also writes the LLM guess's log
error with the natural log, as the SynthPaper E5 scorer does (`stage7_e5_score.py`), into its own
file; `e5_real_llm_guess.json` stays as recorded. Files are written once, never overwritten.
"""

from __future__ import annotations

import asyncio
import json
import math
import sys
from pathlib import Path
from typing import Final
from uuid import UUID

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.db.models import Study  # noqa: E402
from app.db.session import create_engine, create_session_factory  # noqa: E402

OUT: Final = ROOT / "eval" / "results" / "stage7" / "e5_real_v1_15"
NOT_REACHED: Final = {  # masked copy -> its Study (v1.15 item 4 c)
    "ps2001_mask": UUID("61305847-f469-476a-8519-b4d6082fae04"),
    "sgld2011_mask": UUID("e3ad7eb3-4f00-414c-934e-21919911e5d4"),
}


def _write(path: Path, body: object) -> None:
    with path.open("x") as handle:  # never overwritten
        handle.write(json.dumps(body, indent=1, default=str) + "\n")


async def main() -> None:
    engine = create_engine(get_settings())
    sessions = create_session_factory(engine)
    try:
        for case, study_id in NOT_REACHED.items():
            async with sessions() as session:
                study = await session.get(Study, study_id)
            if study is None:
                raise SystemExit(f"{case}: Study {study_id} not found")
            _write(
                OUT / f"{case}.json",
                {
                    "plan": "EVALUATION_PLAN v1.15 item 4 (c)",
                    "case": case,
                    "study_id": str(study.id),
                    "outcome": "not reached: the pipeline failed before any inference",
                    "status": study.status,
                    "failure_reason": study.failure_reason,
                    "spent_usd": str(study.spent_usd),
                    "created_at": study.created_at,
                    "updated_at": study.updated_at,
                },
            )
    finally:
        await engine.dispose()
    guesses = json.loads((OUT.parent / "e5_real_llm_guess.json").read_text())["guesses"]
    _write(
        OUT / "llm_guess_log_error.json",
        {
            "plan": "EVALUATION_PLAN v1.15 item 4 (b)",
            "rule": "abs(ln(guess / truth)), the SynthPaper E5 scorer's log error",
            "log_error": {
                case: round(abs(math.log(g["guess"] / g["truth"])), 4)
                for case, g in guesses.items()
                if g.get("guess")
            },
        },
    )
    sys.stdout.write("written\n")


if __name__ == "__main__":
    asyncio.run(main())
