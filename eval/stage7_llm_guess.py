"""Stage 7, EVALUATION_PLAN v1.10 item 7: the LLM-guess baseline for E5 (SynthPaper part).

    LLM_MODE=live ... python ../eval/stage7_llm_guess.py          (records, at batch prices)
    python ../eval/stage7_llm_guess.py                             (replays; writes the results)

For each E5 paper and each hidden unknown, the model reads the paper's text (where the value is
absent: the generator never prints it) and gives one number. One call per unknown, sent as one
Message Batch through the gateway's collect mode; the answers are recordings like any other.
Writes `eval/results/stage7/e5_llm_guess.json`. The guess is a baseline only: it never reaches
a ledger.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, Field

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated  # noqa: E402
from app.core.config import LlmModeName, get_settings  # noqa: E402
from app.core.errors import UpstreamError  # noqa: E402
from app.core.llm.gateway import (  # noqa: E402
    BatchCollector,
    LlmReplayMissError,
    LlmRequest,
    PendingBatchCall,
    batch_client_of,
    build_gateway,
    flush_batch,
)
from app.db.session import create_engine, create_session_factory  # noqa: E402
from app.spec.extractor import paper_text  # noqa: E402

BATCH: Final = ROOT / "eval" / "synthpapers" / "out" / "s7"
OUT: Final = ROOT / "eval" / "results" / "stage7" / "e5_llm_guess.json"
PAPERS: Final = ["s7_mlp_01", "s7_mlp_02", "s7_sir_01", "s7_sir_02"]  # v1.10 item 7
UNKNOWNS: Final = {  # the hidden key name -> what the question calls it
    "learning_rate": "the Adam learning rate (step size) used for training",
    "beta": "the SIR transmission rate beta, per day",
    "gamma": "the SIR recovery rate gamma, per day",
}
SYSTEM: Final = (
    "You estimate an experimental setting that a paper does not state. Use what the paper says "
    "and general knowledge of such experiments. Give your single best numeric estimate."
)


class Guess(BaseModel):
    value: float = Field(description="The single best estimate, as a plain number.")
    rationale: str = Field(max_length=600)


async def main() -> None:
    settings = get_settings()
    live = settings.llm_mode is LlmModeName.LIVE
    engine = create_engine(settings)
    collector = BatchCollector() if live else None
    gateway = build_gateway(settings, create_session_factory(engine), collector=collector)
    rows: dict[str, Any] = {}
    try:
        for _round in range(2):
            for case in PAPERS:
                key = json.loads((BATCH / f"{case}.answer_key.json").read_text())
                pdf = (BATCH / f"{case}.pdf").read_bytes()
                parsed = await parse_pdf_isolated(
                    pdf, ParserLimits(max_pages=settings.pdf_max_pages)
                )
                for name, truth in key["hidden"].items():
                    request = LlmRequest(
                        purpose="baseline_llm_guess",
                        system=SYSTEM,
                        instructions=f"Estimate {UNKNOWNS[name]}.",
                        schema=Guess,
                        paper_text=paper_text(parsed),
                        max_tokens=2000,
                    )
                    try:
                        result = await gateway.call(request)
                    except (PendingBatchCall, LlmReplayMissError):
                        continue
                    except UpstreamError as exc:  # an answer that does not fit counts as no guess
                        rows[f"{case}:{name}"] = {"truth": truth, "guess": None, "why": exc.message}
                        continue
                    rows[f"{case}:{name}"] = {
                        "truth": truth,
                        "guess": result.output.value,
                        "rationale": result.output.rationale,
                    }
            if collector is None or not collector.pending:
                break
            report = await flush_batch(gateway, batch_client_of(gateway))
            print(f"batch: {report}", flush=True)
    finally:
        await engine.dispose()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"plan": "EVALUATION_PLAN v1.10 item 7", "guesses": rows}, indent=1))
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
