"""The committed Coder transcripts replay without the API and rebuild the committed bundles.

The extraction is replayed too, so the whole chain paper -> extraction -> Coder input -> recorded
conversation is checked. The final L0 check here runs on FakeBackend; the sandbox tier runs it in
real containers (tests/sandbox/test_recorded_coder_docker.py).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.codegen.bundle import Bundle, check_sources
from app.codegen.coder import Coder
from app.codegen.prompts import SYSTEM, TOOLS
from app.codegen.scopes import SCOPES
from app.codegen.service import SmokeRunner, coder_input, dataset_choices, opening_for
from app.compute.backend import DatasetMount
from app.compute.fake import FakeBackend
from app.core.config import LlmModeName
from app.core.llm.conversation import Conversation, TranscriptStore
from app.core.llm.recordings import SpendLog
from tests.test_recorded_extractions import ADAM, RECORDINGS, SYNTH, _extract

pytestmark = pytest.mark.integration

CODER: Final = RECORDINGS / "coder"
CASES: Final = {
    "cc1_mlp": SYNTH / "cc1_mlp.pdf",
    "cc2_sir": SYNTH / "cc2_sir.pdf",
    "cc3_adam": ADAM,
    "cc5_fabricated": SYNTH / "cc5_fabricated.pdf",
    "cc5_structural": SYNTH / "cc5_structural.pdf",
}


async def _replay(
    case: str, db_engine: AsyncEngine, tmp_path: Path
) -> tuple[Coder, Bundle, set[str]]:
    pdf = CASES[case]
    if not pdf.is_file():
        pytest.skip(f"{pdf.name} is not committed (arXiv PDFs are cached locally only)")
    checked = await _extract(pdf, db_engine, tmp_path)
    item, parameters, refs = coder_input(checked, title=case, scope=SCOPES[case])
    store = TranscriptStore(CODER)
    conversation = Conversation(
        sessions=None,
        mode=LlmModeName.REPLAY,
        store=store,
        spend_log=SpendLog(tmp_path / "unused.jsonl"),
        spend_cap=Decimal(0),
        stage_cap=Decimal(0),
        client=None,
        purpose=f"coder:{case}",
        model="claude-sonnet-5-5",
        system=SYSTEM,
        opening=opening_for(item, store),
        tools=TOOLS,
        max_tokens=16_000,
        max_cost=Decimal(0),
    )
    assert conversation.replaying, f"no recorded conversation for {case}"

    async def image_for(requirements: list[str]) -> str:
        return "fake"

    async def datasets_for(names: list[str]) -> tuple[DatasetMount, ...]:
        return ()

    required = {p.name for p in parameters if p.required and p.config_field}
    bundle = Bundle(tmp_path / "bundle")
    coder = Coder(
        conversation,
        bundle,
        SmokeRunner(FakeBackend(), image_for, datasets_for, parameters),
        target_refs=set(refs),
        datasets=set(dataset_choices()),
        required=required,
    )
    return coder, bundle, required


@pytest.mark.parametrize("case", sorted(CASES))
async def test_a_recorded_coder_conversation_replays_into_its_bundle(
    case: str, db_engine: AsyncEngine, tmp_path: Path
) -> None:
    coder, bundle, required = await _replay(case, db_engine, tmp_path)
    result = await coder.run()
    assert result.ok, result.reason
    assert result.replayed and result.cost_usd == 0
    assert result.repair_rounds <= 4
    committed = CODER / "bundles" / case
    for item in bundle.files():
        assert (committed / item.name).read_bytes() == (bundle.directory / item.name).read_bytes()
    assert check_sources(bundle, required) == []


def test_the_recorded_spend_stays_under_the_stage_cap() -> None:
    log = SpendLog(RECORDINGS / "spend.jsonl")
    coder = [json.loads(line) for line in (RECORDINGS / "spend.jsonl").read_text().splitlines()]
    # Stage 7: the user raised the caps on 16 Nov (stage $3.50, all stages $8.50; stage-7-plan.md).
    stages = {
        "stage-3": Decimal("1.50"),
        "stage-5": Decimal("1.00"),
        "stage-6": Decimal("1.00"),
        "stage-7": Decimal("3.50"),
    }
    assert all(entry.get("stage") in stages for entry in coder if "coder" in entry["purpose"])
    for stage, cap in stages.items():
        assert log.stage_total(stage) <= cap
    assert log.cumulative() < Decimal("8.50")  # the all-stage limit


def test_cc2_keeps_its_hidden_rates_required_and_never_defaulted() -> None:
    source = (CODER / "bundles" / "cc2_sir" / "experiment.py").read_text()
    assert "transmission_rate: float\n" in source and "recovery_rate: float\n" in source
    assert "0.31" not in source and "0.12" not in source  # the hidden truth never leaks in
