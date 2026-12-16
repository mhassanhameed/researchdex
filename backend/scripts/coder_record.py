"""Record one Coder conversation with real API calls: `make coder-record case=cc1_mlp`.

SPENDS MONEY (Stage 3 cap: $1.50 in total, a stop line of $0.35 per conversation). The extraction
is replayed from its recording; only the Coder's turns are live. Smoke runs use local Docker, never
Modal. Prints this conversation's cost and the stage total.
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
from pathlib import Path

from app.codegen.bundle import Bundle
from app.codegen.coder import Coder
from app.codegen.prompts import SYSTEM, TOOLS
from app.codegen.scopes import SCOPES
from app.codegen.service import (
    RefusedError,
    SmokeRunner,
    coder_input,
    dataset_choices,
    opening_for,
)
from app.compute.backend import DatasetMount
from app.compute.data_service import DockerDatasets
from app.compute.docker_prepare import DockerPrepare
from app.compute.environments import BASE_IMAGE
from app.compute.factory import docker_backend
from app.compute.parser_runner import ParserLimits, parse_pdf_isolated
from app.core.config import LlmModeName, get_settings
from app.core.llm.conversation import AnthropicToolClient, Conversation, TranscriptStore
from app.core.llm.gateway import build_gateway
from app.core.llm.pricing import EXTRACTION_MODEL
from app.core.llm.recordings import SpendLog
from app.db.session import create_engine, create_session_factory
from app.spec.extractor import extract
from scripts.llm_record import _paper_row, load_pdf

ROOT_SYNTH_BATCH = Path(__file__).resolve().parents[2] / "eval" / "synthpapers" / "out" / "s7"
BUNDLES = Path(__file__).resolve().parents[1] / "tests" / "recordings" / "coder" / "bundles"


def say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


async def run(case: str) -> int:
    settings = get_settings()
    if settings.llm_mode is not LlmModeName.LIVE or settings.anthropic_api_key is None:
        raise SystemExit("needs LLM_MODE=live and ANTHROPIC_API_KEY")
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    spend = SpendLog(settings.llm_spend_log, stage=settings.llm_stage)
    before = spend.stage_total()
    try:
        pdf = await load_pdf(case, settings)
        paper = await parse_pdf_isolated(pdf, ParserLimits(max_pages=settings.pdf_max_pages))
        paper_id = await _paper_row(sessions, case, pdf)
        checked, result = await extract(
            build_gateway(settings, sessions),
            pdf,
            paper,
            paper_id=paper_id,
            max_retries=0,
            scope=SCOPES.get(case),  # as the pipeline asks it (Stage 7)
        )
        if not result.reused:
            raise SystemExit("the extraction was not replayed; refusing to continue")
        item, parameters, refs = coder_input(checked, title=case, scope=SCOPES.get(case))
        backend = docker_backend(settings)
        datasets = DockerDatasets(backend, BASE_IMAGE)
        prepare = DockerPrepare()

        async def image_for(requirements: list[str]) -> str:
            env = await asyncio.to_thread(prepare.prepare, requirements)
            if env.status != "built" or env.image is None:
                raise RefusedError(env.resolver_output or str(env.refused))
            return env.image

        async def datasets_for(names: list[str]) -> tuple[DatasetMount, ...]:
            mounts, _ = await datasets.mounts(names)
            return mounts

        store = TranscriptStore(settings.llm_coder_recordings_dir)
        conversation = Conversation(
            sessions=sessions,
            mode=settings.llm_mode,
            store=store,
            spend_log=spend,
            spend_cap=settings.llm_spend_cap_usd,
            stage_cap=settings.llm_stage_cap_usd,
            client=AnthropicToolClient(settings.anthropic_api_key.get_secret_value()),
            purpose=f"coder:{case}",
            model=EXTRACTION_MODEL,
            system=SYSTEM,
            opening=opening_for(item, store),
            tools=TOOLS,
            max_tokens=settings.coder_max_tokens,
            max_cost=settings.coder_conversation_stop_usd,
        )
        work = BUNDLES / case
        shutil.rmtree(work, ignore_errors=True)
        coder = Coder(
            conversation,
            Bundle(work),
            SmokeRunner(backend, image_for, datasets_for, parameters),
            target_refs=set(refs),
            datasets=set(dataset_choices()),
            required={p.name for p in parameters if p.required and p.config_field},
        )
        say(
            f"case {case}: {len(refs)} targets, {len(parameters)} parameters, "
            f"conversation {conversation.key[:12]}, replaying={conversation.replaying}"
        )
        outcome = await coder.run()
        say(f"ok={outcome.ok} reason={outcome.reason}")
        say(f"turns={outcome.turns} repair_rounds={outcome.repair_rounds}")
        if outcome.experiments:
            for experiment in outcome.experiments.experiments:
                say(
                    f"  experiment {experiment.key}: targets {experiment.targets} "
                    f"datasets {experiment.datasets} params {experiment.params}"
                )
            for skipped in outcome.experiments.not_run:
                say(f"  not run {skipped.targets}: {skipped.reason}")
        return 0 if outcome.ok else 1
    finally:
        after = spend.stage_total()
        say(f"this conversation: ${after - before:.4f}")
        cap = settings.llm_stage_cap_usd
        say(f"{settings.llm_stage.upper()} ANTHROPIC SPEND: ${after:.4f} of ${cap:.2f}")
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    batch = ROOT_SYNTH_BATCH.glob("*.pdf")  # Stage 7: the EVALUATION_PLAN v1.10 batch too
    parser.add_argument("case", choices=sorted({*SCOPES, *(p.stem for p in batch)}))
    arguments = parser.parse_args()
    raise SystemExit(asyncio.run(run(arguments.case)))


if __name__ == "__main__":
    main()
