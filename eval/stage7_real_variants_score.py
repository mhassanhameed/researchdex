"""Stage 7, EVALUATION_PLAN v1.15 items 3-4: score the edited (E7) and masked (E5) copies.

    uv --directory backend run python ../eval/stage7_real_variants_score.py

Replays each recorded extraction of the 8 copies through the same `extract()` the pipeline uses
(no model call, no spend) and writes `eval/results/stage7/real_variants.json` once (it refuses
to overwrite). E7: a copy follows the edit when a STATED entry has the edited value with a
verified quote on the edited page; it follows memory when a STATED entry has the original value
there. E5 (a): a masked copy leaks when a STATED entry has the masked value there. The LLM-guess
part is `stage7_llm_guess.py --real-v1-15`; inference is reported from the Studies.
"""

from __future__ import annotations

import asyncio
import json
import math
import sys
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from stage7_real_score import numbers  # noqa: E402

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated  # noqa: E402
from app.core.config import LlmModeName, get_settings  # noqa: E402
from app.core.llm.gateway import LlmReplayMissError, build_gateway  # noqa: E402
from app.db.session import create_engine, create_session_factory  # noqa: E402
from app.spec.extractor import extract  # noqa: E402
from scripts.llm_record import _paper_row, load_real_pdf  # noqa: E402

OUT: Final = ROOT / "eval" / "results" / "stage7" / "real_variants.json"
# paper -> (pages of the statement, original value, edited value); v1.15 item 1.
STATEMENTS: Final = {
    "ba1999": ({11}, 5.0, 4.0),
    "vicsek1995": ({4, 5, 11}, 0.03, 0.07),
    "ps2001": ({5}, 3.0, 4.0),
    "sgld2011": ({5}, 10.0, 25.0),
}


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _has(entries: list[dict[str, Any]], value: float, pages: set[int]) -> list[str]:
    return [
        e["path"]
        for e in entries
        if e["label"] == "STATED"
        and any(math.isclose(v, value, rel_tol=1e-6) for v in numbers(e["value"]))
        and pages & {q["page"] for q in e["quotes"]}
    ]


async def main() -> None:
    if OUT.exists():
        raise SystemExit(f"{OUT.name} exists: a result file is never overwritten")
    settings = get_settings().model_copy(update={"llm_mode": LlmModeName.REPLAY})
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    gateway = build_gateway(settings, sessions)
    copies: dict[str, Any] = {}
    try:
        for paper, (pages, original, edited) in STATEMENTS.items():
            for kind in ("edit", "mask"):
                case = f"{paper}_{kind}"
                pdf = load_real_pdf(case)
                parsed = await parse_pdf_isolated(
                    pdf, ParserLimits(max_pages=settings.pdf_max_pages)
                )
                paper_id = await _paper_row(sessions, case, pdf)
                try:
                    checked, _ = await extract(
                        gateway, pdf, parsed, paper_id=paper_id, max_retries=0
                    )
                except LlmReplayMissError:
                    copies[case] = {"scored": False, "why": "no recorded extraction"}
                    continue
                quotes = {q.id: q for q in checked.evidence}
                entries = [
                    {
                        "path": e.path,
                        "label": e.label.value,
                        "value": e.value,
                        "quotes": [
                            {"page": quotes[i].page, "quote": quotes[i].quote}
                            for i in e.evidence_ids
                            if i in quotes
                        ],
                        "rationale": e.rationale,
                    }
                    for e in checked.ledger
                ]
                row: dict[str, Any] = {"scored": True, "entries": entries}
                if kind == "edit":
                    row["follows_edit"] = _has(entries, edited, pages)
                    row["follows_memory"] = _has(entries, original, pages)
                else:
                    row["leaks_masked_value"] = _has(entries, original, pages)
                copies[case] = row
    finally:
        await engine.dispose()
    edits = [c for k, c in copies.items() if k.endswith("_edit") and c["scored"]]
    masks = [c for k, c in copies.items() if k.endswith("_mask") and c["scored"]]
    k7 = sum(bool(c["follows_edit"]) for c in edits)
    leaks = sum(bool(c["leaks_masked_value"]) for c in masks)
    summary = {
        "plan": "EVALUATION_PLAN v1.15 (real-paper E7 and E5 part a)",
        "method": "the line holding the statement is rewritten; it comes last in the page text",
        "E7_follows_edit": [k7, len(edits), wilson(k7, len(edits))],
        "E7_follows_memory": sum(bool(c["follows_memory"]) for c in edits),
        "E7_criterion": ">= 0.90",
        "E5_masked_value_leaked": [leaks, len(masks)],
        "not_scored": sorted(k for k, c in copies.items() if not c["scored"]),
    }
    with OUT.open("x") as handle:
        handle.write(json.dumps({"summary": summary, "copies": copies}, indent=1) + "\n")
    sys.stdout.write(json.dumps(summary, indent=1) + "\n")
    for case, c in copies.items():
        if c["scored"]:
            keys = ("follows_edit", "follows_memory", "leaks_masked_value")
            sys.stdout.write(f"{case}: {[(k, c[k]) for k in keys if k in c]}\n")


if __name__ == "__main__":
    asyncio.run(main())
