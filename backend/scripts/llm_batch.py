"""SPENDS MONEY, at Message Batches prices (half): record extractions for several cases at once.

    make llm-batch cases=synth_001,synth_002 [retries=1]

Runs each case's extraction with the gateway in collect mode: every call the recordings cannot
answer is queued, not sent. The queued calls go out as one Message Batch; the answers become
ordinary recordings and spend lines (marked "batch"). Then every case runs again, so a repair
call queued in round 1 goes out in round 2, until nothing is left or MAX_ROUNDS is reached.
The caps hold across the batch: each queued call is checked with every other queued call's
worst case reserved.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated
from app.core.config import LlmModeName, get_settings
from app.core.llm.gateway import (
    BatchCollector,
    PendingBatchCall,
    batch_client_of,
    build_gateway,
    flush_batch,
)
from app.core.llm.recordings import SpendLog
from app.db.session import create_engine, create_session_factory
from app.spec.extractor import extract
from scripts.llm_record import _paper_row, load_pdf, say, summarise

MAX_ROUNDS: Final = 4


def _journal(directory: Path) -> Callable[[str, list[str]], None]:
    """Write the batch id the moment it exists, so paid answers can always be fetched again."""

    def write(batch_id: str, keys: list[str]) -> None:
        line = {"batch_id": batch_id, "at": datetime.now(UTC).isoformat(), "requests": keys}
        with (directory.parent / "batches.jsonl").open("a") as journal:
            journal.write(json.dumps(line) + "\n")
        say(f"submitted batch {batch_id} ({len(keys)} requests); resume with --resume {batch_id}")

    return write


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", help="comma-separated case names")
    parser.add_argument("--retries", type=int, default=0, help="each retry may be another call")
    parser.add_argument("--poll", type=float, default=30.0, help="seconds between status checks")
    parser.add_argument(
        "--resume", default=None, help="a submitted batch id: read its results, send nothing"
    )
    args = parser.parse_args()
    settings = get_settings()
    if settings.llm_mode is not LlmModeName.LIVE or settings.anthropic_api_key is None:
        raise SystemExit("needs LLM_MODE=live and ANTHROPIC_API_KEY")
    cases = [c.strip() for c in args.cases.split(",") if c.strip()]
    log = SpendLog(settings.llm_spend_log, stage=settings.llm_stage)
    before: Decimal = log.cumulative()
    engine = create_engine(settings)
    try:
        sessions = create_session_factory(engine)
        collector = BatchCollector()
        gateway = build_gateway(settings, sessions, collector=collector)
        inputs = {}
        for case in cases:
            pdf = await load_pdf(case, settings)
            paper = await parse_pdf_isolated(pdf, ParserLimits(max_pages=settings.pdf_max_pages))
            inputs[case] = (pdf, paper, await _paper_row(sessions, case, pdf))
        done: set[str] = set()
        for round_no in range(1, MAX_ROUNDS + 1):
            for case in cases:
                if case in done:
                    continue
                pdf, paper, paper_id = inputs[case]
                try:
                    checked, _ = await extract(
                        gateway, pdf, paper, paper_id=paper_id, max_retries=args.retries
                    )
                except PendingBatchCall:
                    continue
                done.add(case)
                say(f"== {case}")
                summarise(case, checked)
            if not collector.pending:
                break
            say(f"round {round_no}: {len(collector.pending)} call(s) go out as one batch")
            report = await flush_batch(
                gateway,
                batch_client_of(gateway),
                poll_s=args.poll,
                on_submit=_journal(settings.llm_recordings_dir),
                resume_batch_id=args.resume,
            )
            args.resume = None  # a resumed batch answers one round only
            if report is not None:
                say(
                    f"batch {report.batch_id}: {report.succeeded} answered, "
                    f"{len(report.failed)} without a recording {sorted(report.failed.values())}, "
                    f"${report.cost_usd:.4f}"
                )
        left = sorted(set(cases) - done)
        if left:
            say(f"NOT RECORDED after {MAX_ROUNDS} rounds: {left}")
        after = log.cumulative()
        say(f"this session: ${after - before:.4f} (batch prices)")
        say(
            f"STAGE {settings.llm_stage}: ${log.stage_total():.4f} "
            f"of ${settings.llm_stage_cap_usd:.2f}"
        )
        say(f"CUMULATIVE SPEND: ${after:.4f} of ${settings.llm_spend_cap_usd:.2f}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
