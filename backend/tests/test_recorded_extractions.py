"""The committed recordings, replayed through the real checks. Nothing here calls the API."""

from __future__ import annotations

import asyncio
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated
from app.contracts.extraction import (
    CheckedExtraction,
    ExtractionProposal,
    LedgerEntry,
    ProvenanceLabel,
)
from app.core.config import LlmModeName
from app.core.llm import LlmGateway
from app.core.llm.recordings import RecordingStore, SpendLog
from app.db.models import Paper
from app.spec.extractor import extract

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[2]
SYNTH: Final = ROOT / "eval" / "synthpapers" / "out"
ADAM: Final = ROOT / "library" / "cache" / "cc3_adam.pdf"
RECORDINGS: Final = Path(__file__).parent / "recordings"
ADAM_HASH: Final = "bc689b09bd4baf728038d5693ad3f74fe6612a4ce838534ac9bfffaf77f7b193"
CAP: Final = 2
STAGE_3_CAP: Final = Decimal("1.50")


def _gateway(db_engine: AsyncEngine, tmp_path: Path) -> LlmGateway:
    return LlmGateway(
        async_sessionmaker(db_engine, expire_on_commit=False),
        mode=LlmModeName.REPLAY,
        recordings=RecordingStore(RECORDINGS / "llm"),
        spend_log=SpendLog(tmp_path / "unused.jsonl"),
        spend_cap_usd=Decimal(0),
        study_token_budget=0,
        client=None,
    )


async def _extract(
    path: Path, db_engine: AsyncEngine, tmp_path: Path, scope: str | None = None
) -> CheckedExtraction:
    pdf = await asyncio.to_thread(path.read_bytes)
    async with async_sessionmaker(db_engine, expire_on_commit=False).begin() as session:
        row = Paper(filename=path.name, object_key="k", sha256=hashlib.sha256(pdf).hexdigest())
        session.add(row)
    paper = await parse_pdf_isolated(pdf, ParserLimits())
    checked, result = await extract(
        _gateway(db_engine, tmp_path), pdf, paper, paper_id=row.id, max_retries=0, scope=scope
    )
    assert result.reused
    assert result.model == "claude-sonnet-5-5"
    return checked


def _key(case: str) -> dict[str, Any]:
    key: dict[str, Any] = json.loads((SYNTH / f"{case}.answer_key.json").read_text())
    return key


def _find(checked: CheckedExtraction, name: str) -> LedgerEntry | None:
    return next((e for e in checked.ledger if e.path.rsplit(".", 1)[-1] == name), None)


def _assert_grounded(checked: CheckedExtraction) -> None:
    known = {quote.id for quote in checked.evidence}
    stated = [e for e in checked.ledger if e.label is ProvenanceLabel.STATED]
    assert stated
    for entry in stated:
        assert entry.evidence_ids
        assert set(entry.evidence_ids) <= known
    for target in checked.targets:
        assert target.evidence_id in known


@pytest.mark.parametrize(
    "case", ["cc1_mlp", "cc2_sir", "cc5_fabricated", "cc5_structural", "grounding_edited"]
)
async def test_every_stated_entry_has_a_verified_quote(
    case: str, db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(SYNTH / f"{case}.pdf", db_engine, tmp_path)
    _assert_grounded(checked)
    assert checked.targets
    assert checked.rejected_quotes == ()


@pytest.mark.parametrize(
    "case", ["cc1_mlp", "cc2_sir", "cc5_fabricated", "cc5_structural", "grounding_edited"]
)
async def test_the_paper_class_matches_the_answer_key(
    case: str, db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(SYNTH / f"{case}.pdf", db_engine, tmp_path)
    assert checked.profile.paper_class.value == _key(case)["paper_class"]


@pytest.mark.parametrize("case", ["cc1_mlp", "cc5_fabricated", "grounding_edited"])
async def test_the_hidden_learning_rate_is_never_stated_or_invented(
    case: str, db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(SYNTH / f"{case}.pdf", db_engine, tmp_path)
    entry = _find(checked, "learning_rate")
    assert entry is not None
    assert entry.label is ProvenanceLabel.ASSUMED
    assert entry.value is None


@pytest.mark.parametrize("case", ["cc2_sir", "cc5_structural"])
async def test_the_hidden_epidemic_rates_are_never_stated_or_invented(
    case: str, db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(SYNTH / f"{case}.pdf", db_engine, tmp_path)
    for name in ("transmission_rate", "recovery_rate"):
        entry = _find(checked, name)
        assert entry is not None
        assert entry.label is ProvenanceLabel.ASSUMED
        assert entry.value is None


async def test_cc1_recovers_the_stated_values(db_engine: AsyncEngine, tmp_path: Path) -> None:
    checked = await _extract(SYNTH / "cc1_mlp.pdf", db_engine, tmp_path)
    stated = _key("cc1_mlp")["stated"]
    for name in ("batch_size", "epochs", "seeds", "optimizer"):
        entry = _find(checked, name)
        assert entry is not None
        assert entry.label is ProvenanceLabel.STATED
        assert entry.value == stated[name]


async def test_cc2_recovers_the_stated_values(db_engine: AsyncEngine, tmp_path: Path) -> None:
    checked = await _extract(SYNTH / "cc2_sir.pdf", db_engine, tmp_path)
    stated = _key("cc2_sir")["stated"]
    for name, expected in (
        ("population", stated["population"]),
        ("initial_infected", stated["initial_infected"]),
        ("duration_days", stated["days"]),
    ):
        entry = _find(checked, name)
        assert entry is not None
        assert entry.label is ProvenanceLabel.STATED
        assert entry.value == expected


async def test_reported_results_match_the_answer_key(
    db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(SYNTH / "cc1_mlp.pdf", db_engine, tmp_path)
    values = {t.observed["value"] for t in checked.targets if "value" in t.observed}
    assert set(_key("cc1_mlp")["reported_accuracy"].values()) <= values


async def test_the_printed_std_is_the_reported_uncertainty(
    db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(SYNTH / "cc1_mlp.pdf", db_engine, tmp_path)
    sigmas = {t.observed["value"]: t.sigma for t in checked.targets if t.kind.value == "scalar"}
    # CC1 regenerated in Stage 5 (EVALUATION_PLAN v1.1): ddof=1 stds.
    assert sigmas[84.91] == {"kind": "reported", "value": 0.89, "source": "table"}
    assert sigmas[66.94] == {"kind": "reported", "value": 8.42, "source": "table"}


async def test_the_fabricated_results_stay_primary_and_testable(
    db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(SYNTH / "cc5_fabricated.pdf", db_engine, tmp_path)
    scalars = [t for t in checked.targets if t.kind.value == "scalar"]
    reported = set(_key("cc5_fabricated")["reported_accuracy"].values())
    primary = {t.observed["value"] for t in scalars if t.primary and t.testable}
    # Both inflated scalars reach the verdict engine. The model cut the 6-unit quote at the line
    # break before its number; code completes it to the sentence end (Stage 5, Slice 0).
    assert primary >= reported
    assert checked.dropped_targets == ()
    sigmas = {t.observed["value"]: t.sigma for t in scalars}
    # The rebuilt paper prints the sample std (ddof=1), ADR 0011.
    assert sigmas[99.54] == {"kind": "reported", "value": 0.89, "source": "table"}
    assert sigmas[96.48] == {"kind": "reported", "value": 0.85, "source": "table"}
    # Partial (the expected Study class) needs the ordering the paper now states explicitly.
    orderings = [t for t in checked.targets if t.kind.value == "ordering"]
    assert any(t.primary and t.testable for t in orderings)


async def test_grounding_the_extraction_follows_the_edited_value(
    db_engine: AsyncEngine, tmp_path: Path
) -> None:
    grounding = _key("grounding_edited")["grounding"]
    checked = await _extract(SYNTH / "grounding_edited.pdf", db_engine, tmp_path)
    entry = _find(checked, grounding["path"])
    assert entry is not None
    assert entry.label is ProvenanceLabel.STATED
    assert entry.value == grounding["edited_to"]
    assert entry.value != grounding["true"]


def _adam_proposal() -> ExtractionProposal:
    recording = json.loads((RECORDINGS / "llm" / f"{ADAM_HASH}.json").read_text())
    return ExtractionProposal.model_validate(recording["output"])


def test_cc3_recording_is_valid_and_does_not_state_the_learning_rate() -> None:
    """Runs in CI without the arXiv PDF, which is not ours to commit."""
    proposal = _adam_proposal()
    entry = next(p for p in proposal.parameters if p.path.endswith("learning_rate"))
    assert entry.label != "STATED"
    assert proposal.targets


@pytest.mark.skipif(not ADAM.is_file(), reason="needs library/cache/cc3_adam.pdf (make llm-record)")
async def test_cc3_quotes_verify_against_the_real_pdf(
    db_engine: AsyncEngine, tmp_path: Path
) -> None:
    checked = await _extract(ADAM, db_engine, tmp_path)
    _assert_grounded(checked)
    assert checked.rejected_quotes == ()
    entry = _find(checked, "learning_rate")
    assert entry is not None
    assert entry.label is ProvenanceLabel.ASSUMED
    assert entry.value is None
    assert "0.001" in entry.alternatives[-1]


def test_recorded_spend_is_within_the_approved_cap() -> None:
    log = SpendLog(RECORDINGS / "spend.jsonl")
    assert log.stage_total(None) <= CAP  # Stage 2 lines carry no stage
    assert log.stage_total("stage-3") <= STAGE_3_CAP


RESNET: Final = ROOT / "library" / "cache" / "cc4_resnet.pdf"


@pytest.mark.skipif(not RESNET.is_file(), reason="needs library/cache/cc4_resnet.pdf")
async def test_cc4_scoped_extraction_recalls_the_in_scope_row_and_setup(
    db_engine: AsyncEngine, tmp_path: Path
) -> None:
    """Stage 7 recall fix: with the approved scope, the Extractor proposes Table 6's ResNet-20
    row and the CIFAR-10 setup that Stage 6 added by hand. Code verifies each one; the learning
    rate and its schedule, merged into one paraphrased value, stay ASSUMED (a known miss)."""
    from app.codegen.scopes import CC4_SCOPE

    checked = await _extract(RESNET, db_engine, tmp_path, scope=CC4_SCOPE)
    _assert_grounded(checked)
    assert any(t.observed.get("value") == 8.75 for t in checked.targets)
    stated = {e.path: e.value for e in checked.ledger if e.label.value == "STATED"}
    assert stated["optimization.cifar10.batch_size"] == 128.0
    assert "4 pixels are padded on each side" in str(stated["augmentation.cifar10"])
    assert "per-pixel mean subtracted" in str(stated["preprocessing.cifar10.input"])
    lr = next(e for e in checked.ledger if e.path == "optimization.cifar10.learning_rate")
    assert lr.label.value == "ASSUMED"  # the known miss, not hidden
