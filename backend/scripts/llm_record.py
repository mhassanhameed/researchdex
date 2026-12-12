"""Create a committed recording with real API calls: `make llm-record case=cc1_mlp`.

This is the only command that spends money (ADR 0009). The gateway's pre-flight check refuses any
call that could take cumulative spend past the cap.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.codegen.scopes import SCOPES
from app.compute.parser_runner import ParserLimits, parse_pdf_isolated
from app.contracts.extraction import CheckedExtraction, ProvenanceLabel
from app.core.config import LlmModeName, Settings, get_settings
from app.core.llm.gateway import build_gateway
from app.core.llm.recordings import SpendLog
from app.db.models import Paper
from app.db.session import create_engine, create_session_factory
from app.ingest.arxiv import ArxivFetcher, create_arxiv_http_client
from app.spec.extractor import extract

ROOT: Final = Path(__file__).resolve().parents[2]
SYNTH: Final = ROOT / "eval" / "synthpapers" / "out"
CACHE: Final = ROOT / "library" / "cache"  # git-ignored: arXiv PDFs are not committed
ARXIV_CASES: Final = {
    "cc3_adam": "1412.6980",
    "cc4_resnet": "1512.03385",
    "cc7_gcn": "1609.02907",  # repository mode (EVALUATION_PLAN v1.8)
}
# The real papers of EVALUATION_PLAN v1.13 (docs/history/real-papers-checklist.md). Git-ignored;
# a file whose sha256 differs from the one the user's marks were read from is refused.
REAL: Final = CACHE / "real"
REAL_CASES: Final = {
    "ba1999": "ed152b0a089b3de4a0534f2ec60c8e4335105297acbbe9e8d1e45581dc1ba535",
    "vicsek1995": "39c2bdc4f073b85c137b487bf69dbf21b843d6b07d32c722cda85817ca755bd5",
    "ps2001": "18db063e917e12b6cef03b03289b55a698570a4108f9d6b1f4c9c6b270edf96c",
    "sgld2011": "c8e3ad641240508633dd78151b2c7558817cd6c31c2275cb8b6f8366cb2665c4",
}


# EVALUATION_PLAN v1.15: the edited (E7) and masked (E5) copies built by
# eval/stage7_real_variants.py, loaded only by these sha256 values.
REAL_VARIANTS: Final = {
    "ba1999_edit": "8bf41ec58e4344461002aeca98c3f93040c2af0d7188ea15e78b2f0002fbab58",
    "ba1999_mask": "cd7a5a424b613a7e07f347e32d5194b0273005aa1a9b4c495ffbfec61c51a8fa",
    "vicsek1995_edit": "b5cc7129bee1f82685f82561542127d0cd8e51ff30bb2c49f94a1eb439e08a92",
    "vicsek1995_mask": "53aa01294dd6d9145d1aea4501411b9f94590ddf67111b9142486f93c37026e5",
    "ps2001_edit": "dd35526620f5b740b37f1ff8658247a49af58c5ae3feb2151aff43f5f3a561b2",
    "ps2001_mask": "d9f9c12277aa170f620cb52f15d820c6552a0c71f266826c67693a6685659521",
    "sgld2011_edit": "f81d51a1f721f8bdff76d61c21dfd4253e0ee9ead4f85a4189e3d39292f62d27",
    "sgld2011_mask": "cb74e83244ed67171222b9ad3771a887da714661fd431fb95c730463bbb993df",
}


def say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def load_real_pdf(case: str, directory: Path = REAL) -> bytes:
    pdf = (directory / f"{case}.pdf").read_bytes()
    digest = hashlib.sha256(pdf).hexdigest()
    want = REAL_CASES.get(case) or REAL_VARIANTS[case]
    if digest != want:
        raise SystemExit(f"{case}.pdf: sha256 {digest} is not the checked {want}")
    return pdf


async def load_pdf(case: str, settings: Settings) -> bytes:
    if case in REAL_CASES or case in REAL_VARIANTS:
        return load_real_pdf(case)
    if case not in ARXIV_CASES:
        batch = SYNTH / "s7" / f"{case}.pdf"  # the Stage 7 batch (EVALUATION_PLAN v1.10)
        return (batch if batch.is_file() else SYNTH / f"{case}.pdf").read_bytes()
    cached = CACHE / f"{case}.pdf"
    if cached.is_file():
        return cached.read_bytes()
    async with create_arxiv_http_client() as http:
        fetcher = ArxivFetcher(http, timeout_s=settings.arxiv_timeout_s)
        spool = await fetcher.fetch(ARXIV_CASES[case], max_bytes=settings.upload_max_mb * 1024**2)
    with spool:
        pdf = spool.read()
    CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(pdf)
    return pdf


def summarise(case: str, checked: CheckedExtraction) -> None:
    labels: dict[str, int] = {}
    for entry in checked.ledger:
        labels[entry.label.value] = labels.get(entry.label.value, 0) + 1
    say(f"labels: {labels}")
    say(f"targets kept: {len(checked.targets)}, dropped: {len(checked.dropped_targets)}")
    say(f"quotes verified: {len(checked.evidence)}, rejected: {len(checked.rejected_quotes)}")
    for item in checked.rejected_quotes[:10]:
        say(f"  rejected p{item.page} [{item.used_by}] {item.reason}: {item.quote[:70]!r}")
    for text in (*checked.dropped_targets[:10], *checked.conflicts, *checked.warnings):
        say(f"  note: {text}")
    for entry in checked.ledger:
        say(f"  {entry.label.value:<10} {entry.path} = {entry.value!r}")
    unsupported = [
        entry.path
        for entry in checked.ledger
        if entry.label is ProvenanceLabel.STATED and not entry.evidence_ids
    ]
    say(f"STATED without verified evidence: {unsupported}")
    key_path = SYNTH / f"{case}.answer_key.json"
    if key_path.is_file():
        key: dict[str, Any] = json.loads(key_path.read_text())
        say(f"answer key hidden: {key['hidden']}; stated: {key['stated']}")


async def _paper_row(sessions: async_sessionmaker[AsyncSession], case: str, pdf: bytes) -> UUID:
    """The cost ledger links to a paper, so a recording needs a real row. Its key is the one
    an upload of the same bytes uses, so a later upload finds the PDF."""
    digest = hashlib.sha256(pdf).hexdigest()
    async with sessions.begin() as session:
        paper = await session.scalar(select(Paper).where(Paper.sha256 == digest))
        if paper is None:
            paper = Paper(filename=f"{case}.pdf", object_key=f"papers/{digest}.pdf", sha256=digest)
            session.add(paper)
            await session.flush()
        return paper.id


async def run(
    case: str, retries: int, settings: Settings, engine: AsyncEngine, *, no_scope: bool = False
) -> None:
    log = SpendLog(settings.llm_spend_log)
    before: Decimal = log.cumulative()
    pdf = await load_pdf(case, settings)
    paper = await parse_pdf_isolated(pdf, ParserLimits(max_pages=settings.pdf_max_pages))
    sessions = create_session_factory(engine)
    gateway = build_gateway(settings, sessions)
    paper_id = await _paper_row(sessions, case, pdf)
    scope = None if no_scope else SCOPES.get(case)  # what the pipeline sends (Stage 7)
    say(f"approved scope sent: {scope!r}")
    checked, result = await extract(
        gateway, pdf, paper, paper_id=paper_id, max_retries=retries, scope=scope
    )
    say(f"case: {case}, pages: {paper.page_count}, model: {result.model}, reused: {result.reused}")
    say(f"last call usage: {result.usage}")
    summarise(case, checked)
    after = log.cumulative()
    say(f"this session: ${after - before:.4f}")
    say(f"CUMULATIVE SPEND: ${after:.4f} of ${settings.llm_spend_cap_usd:.2f}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    parser.add_argument("--retries", type=int, default=0, help="each retry is another paid call")
    parser.add_argument(
        "--no-scope", action="store_true", help="the unscoped (pre-Stage 7) request"
    )
    arguments = parser.parse_args()
    settings = get_settings()
    if settings.llm_mode is not LlmModeName.LIVE or settings.anthropic_api_key is None:
        raise SystemExit("needs LLM_MODE=live and ANTHROPIC_API_KEY")
    engine = create_engine(settings)
    try:
        await run(arguments.case, arguments.retries, settings, engine, no_scope=arguments.no_scope)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
