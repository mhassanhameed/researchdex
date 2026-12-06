"""Record a paper's overview and the answers to its suggested questions (real API calls).

    make overview-record case=cc1_mlp      # SPENDS MONEY (UI overhaul cap $2.00)

The same requests the worker makes (app/studies/overview.py), so tests, the browser journey and
offline mode replay them. The gateway refuses any call that could pass the caps.
"""

from __future__ import annotations

import argparse
import asyncio
from decimal import Decimal

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated
from app.core.config import LlmModeName, get_settings
from app.core.llm.gateway import build_gateway
from app.core.llm.recordings import SpendLog
from app.db.session import create_engine, create_session_factory
from app.ingest.verify import build_page_index
from app.spec.overview import (
    answer_request,
    check_answer,
    check_overview,
    chunks,
    excerpts_text,
    overview_request,
    retrieve,
)
from scripts.llm_record import _paper_row, load_pdf, say


async def run(case: str) -> None:
    settings = get_settings()
    if settings.llm_mode is not LlmModeName.LIVE or settings.anthropic_api_key is None:
        raise SystemExit("needs LLM_MODE=live and ANTHROPIC_API_KEY")
    log = SpendLog(settings.llm_spend_log)
    before: Decimal = log.cumulative()
    engine = create_engine(settings)
    try:
        sessions = create_session_factory(engine)
        gateway = build_gateway(settings, sessions)
        pdf = await load_pdf(case, settings)
        parsed = await parse_pdf_isolated(pdf, ParserLimits(max_pages=settings.pdf_max_pages))
        pages = {p.number: build_page_index(p) for p in parsed.pages}
        paper_id = await _paper_row(sessions, case, pdf)
        result = await gateway.call(overview_request(parsed, study_id=None, paper_id=paper_id))
        content, quotes = check_overview(result.output, pages, paper_id=paper_id)
        say(f"overview: reused={result.reused} usage={result.usage} verified quotes={len(quotes)}")
        for section in ("summary", "did", "found"):
            for claim in getattr(content, section):
                say(f"  [{section}] {'OK ' if claim.verified else 'NOT'} {claim.text}")
        for term in content.terms:
            say(f"  [term] {'OK ' if term.verified else 'NOT'} {term.term}: {term.meaning}")
        pool = chunks(parsed)
        for question in content.questions:
            selected = retrieve(question, pool)
            if not selected:
                say(f"  [ask] {question!r}: no matching passage (no call)")
                continue
            answer = await gateway.call(
                answer_request(question, excerpts_text(selected), study_id=None, paper_id=paper_id)
            )
            kept, _ = check_answer(answer.output, pages, paper_id=paper_id)
            say(f"  [ask] {question!r}: {len(kept)} verified sentence(s), reused={answer.reused}")
    finally:
        await engine.dispose()
    after = log.cumulative()
    say(f"this session: ${after - before:.4f}; CUMULATIVE: ${after:.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    asyncio.run(run(parser.parse_args().case))
