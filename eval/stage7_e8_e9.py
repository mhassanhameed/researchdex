"""Stage 7: E8 (cost, latency) and E9 (human effort); reported, no threshold (EVALUATION_PLAN v1).

    uv --directory backend run python ../eval/stage7_e8_e9.py

Read-only over the local database and the committed spend log. Per real Study that ended:
- E8: wall time from the first event to the first classification; model cost of the calls the
  Study used, at the price they were recorded at (a replayed call still cost money once); compute
  cost from the compute ledger; where it ran.
- E9: every audited action on the Study, split into a person's and the operator's (a script
  or automation acting for the owner). Operator actions are never counted as human effort.
Writes `eval/results/stage7/e8_e9.json`.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import func, select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.models import (  # noqa: E402
    AuditLog,
    ComputeLedgerEntry,
    EventRecord,
    ModelCall,
    Run,
    Study,
)
from app.db.session import create_engine, create_session_factory  # noqa: E402

OUT: Final = ROOT / "eval" / "results" / "stage7" / "e8_e9.json"
SPEND: Final = ROOT / "backend" / "tests" / "recordings" / "spend.jsonl"
OPERATOR_MARKERS: Final = ("script", "operator", "automation")


def recorded_costs() -> dict[str, Decimal]:
    costs: dict[str, Decimal] = {}
    for line in SPEND.read_text().splitlines():
        entry = json.loads(line)
        key = entry["request_hash"]
        costs[key] = costs.get(key, Decimal(0)) + Decimal(entry["cost_usd"])
    return costs


def is_operator(data: dict[str, Any]) -> bool:
    who = " ".join(str(data.get(k, "")) for k in ("actor", "by")).lower()
    return any(marker in who for marker in OPERATOR_MARKERS)


async def main() -> None:
    settings = get_settings()
    engine = create_engine(settings)
    costs = recorded_costs()
    rows: dict[str, Any] = {}
    async with create_session_factory(engine)() as session:
        studies = (
            await session.scalars(
                select(Study).where(
                    Study.is_fake.is_(False),
                    Study.status.in_(["CLASSIFIED", "FAILED", "BLOCKED", "CANCELLED"]),
                )
            )
        ).all()
        for study in studies:
            events = (
                await session.execute(
                    select(EventRecord.type, EventRecord.ts)
                    .where(EventRecord.run_id == study.id)
                    .order_by(EventRecord.seq)
                )
            ).all()
            first = events[0][1] if events else None
            classified = next((ts for kind, ts in events if kind == "study.classified"), None)
            hashes = (
                await session.scalars(
                    select(ModelCall.prompt_hash).where(ModelCall.study_id == study.id)
                )
            ).all()
            compute = await session.scalar(
                select(func.coalesce(func.sum(ComputeLedgerEntry.usd), 0)).where(
                    ComputeLedgerEntry.study_id == study.id
                )
            )
            backends = sorted(
                {
                    b
                    for b in (
                        await session.scalars(
                            select(Run.backend).where(Run.study_id == study.id).distinct()
                        )
                    ).all()
                    if b
                }
            )
            audit = (
                await session.scalars(select(AuditLog).where(AuditLog.target == str(study.id)))
            ).all()
            person, operator = Counter[str](), Counter[str]()
            for row in audit:
                (operator if is_operator(row.data or {}) else person)[row.action] += 1
            rows[str(study.id)] = {
                "title": study.title,
                "status": study.status,
                "backends": backends,
                "wall_min_to_class": (
                    round((classified - first).total_seconds() / 60, 1)
                    if classified and first
                    else None
                ),
                "llm_usd_recorded": str(
                    sum((costs.get(h, Decimal(0)) for h in set(hashes)), Decimal(0))
                ),
                "compute_usd": str(Decimal(compute or 0)),
                "e9_person": dict(person),
                "e9_operator": dict(operator),
            }
    await engine.dispose()

    def med(values: list[float]) -> float | None:
        return round(statistics.median(values), 3) if values else None

    classified_rows = [r for r in rows.values() if r["status"] == "CLASSIFIED"]
    summary = {
        "studies": len(rows),
        "classified": len(classified_rows),
        "E8": {
            "median_wall_min_to_class": med(
                [r["wall_min_to_class"] for r in classified_rows if r["wall_min_to_class"]]
            ),
            "median_llm_usd": med([float(r["llm_usd_recorded"]) for r in classified_rows]),
            "median_compute_usd": med([float(r["compute_usd"]) for r in classified_rows]),
            "by_backend": {
                b: med(
                    [
                        r["wall_min_to_class"]
                        for r in classified_rows
                        if r["backends"] == [b] and r["wall_min_to_class"]
                    ]
                )
                for b in ("docker", "modal", "fake")
            },
        },
        "E9": {
            "person_actions_per_study_median": med(
                [float(sum(r["e9_person"].values())) for r in classified_rows]
            ),
            "operator_actions_total": sum(sum(r["e9_operator"].values()) for r in rows.values()),
            "note": "operator = a script or automation acting for the owner; never human effort",
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"summary": summary, "studies": rows}, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
