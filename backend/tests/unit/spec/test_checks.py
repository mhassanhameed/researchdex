"""Code decides provenance. These tests are the rules a model can never talk its way past."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from app.contracts.extraction import (
    CheckedExtraction,
    DataAvailability,
    ExtractionProposal,
    ProvenanceLabel,
)
from app.contracts.parsed import ParsedPage, ParsedSpan
from app.ingest.verify import build_page_index
from app.spec.checks import check_proposal, parse_value

PAPER_ID = UUID("00000000-0000-0000-0000-000000000001")
LINES = [
    "We optimise with Adam using a batch size of 64 for 40 epochs in total.",
    "There are 1437 training samples in the digits dataset used here.",
    "The network reaches a test accuracy of 97.50 percent on held out data.",
    "A step size of 0.001 is a good default for most machine learning problems.",
]
QUOTE_BATCH = {"quote": "using a batch size of 64", "page": 1}
QUOTE_EPOCHS = {"quote": "of 64 for 40 epochs in total", "page": 1}
QUOTE_TRAIN = {"quote": "There are 1437 training samples", "page": 1}
QUOTE_ACCURACY = {"quote": "a test accuracy of 97.50 percent", "page": 1}
QUOTE_FAKE = {"quote": "a learning rate of 0.0032 was used", "page": 1}


def _pages() -> dict[int, Any]:
    spans = [
        ParsedSpan(text=line, bbox=[72, 100 + 14 * i, 500, 112 + 14 * i], size=10, font="F")
        for i, line in enumerate(LINES)
    ]
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text="\n".join(LINES), spans=spans,
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    return {1: build_page_index(page)}


def _item(evidence: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"text": "something", "evidence": evidence or []}


def _empty() -> dict[str, Any]:
    return {"text": "", "evidence": []}


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _parameter(path: str, value: Any, label: str, *evidence: dict[str, Any], **extra: Any) -> Any:
    return {
        "path": path, "value": _text(value), "label": label, "evidence": list(evidence),
        "default_source": "", "confidence": 0.9, "inferable": False, "alternatives": [],
        "impact": "high", "rationale": "because",
    } | extra  # fmt: skip


def _target(**changes: Any) -> dict[str, Any]:
    return {
        "kind": "scalar", "description": "Accuracy", "metric": "accuracy", "split": "test",
        "value": "97.5", "uncertainty": "", "figure_ref": "", "primary": True,
        "testable": True, "evidence": [QUOTE_ACCURACY],
    } | changes  # fmt: skip


def _check(
    parameters: list[Any] | None = None,
    targets: list[Any] | None = None,
    profile: dict[str, Any] | None = None,
    datasets: list[Any] | None = None,
) -> CheckedExtraction:
    proposal = ExtractionProposal.model_validate(
        {
            "profile": {
                "paper_class": "classical_ml",
                "compute_class": "C0",
                "data_availability": "public_auto",
                "code_availability": "",
                "framework": "sklearn",
                "evidence": [],
            }
            | (profile or {}),
            "method_spec": {
                "objective": _item(),
                "datasets": datasets or [_item()],
                "model": _item(),
                "objective_fn": _item(),
                "optimization": _item(),
                "initialization": _empty(),
                "evaluation": _item(),
                "experiments": [],
                "environment": _empty(),
            },
            "parameters": parameters or [],
            "targets": targets or [],
        }
    )
    return check_proposal(proposal, _pages(), paper_id=PAPER_ID)


def _entry(checked: CheckedExtraction, path: str) -> Any:
    return next(entry for entry in checked.ledger if entry.path == path)


def test_a_stated_value_with_a_verified_quote_stays_stated() -> None:
    entry = _entry(
        _check([_parameter("optimization.batch_size", 64, "STATED", QUOTE_BATCH)]),
        "optimization.batch_size",
    )
    assert entry.label is ProvenanceLabel.STATED
    assert len(entry.evidence_ids) == 1


def test_a_fabricated_quote_cannot_make_a_value_stated() -> None:
    checked = _check([_parameter("optimization.learning_rate", 0.0032, "STATED", QUOTE_FAKE)])
    entry = _entry(checked, "optimization.learning_rate")
    assert entry.label is ProvenanceLabel.ASSUMED
    assert entry.evidence_ids == ()
    assert "no quote could be verified" in entry.rationale
    assert checked.rejected_quotes[0].used_by == "optimization.learning_rate"


def test_a_real_quote_without_the_value_cannot_make_it_stated() -> None:
    entry = _entry(
        _check([_parameter("optimization.batch_size", 128, "STATED", QUOTE_BATCH)]),
        "optimization.batch_size",
    )
    assert entry.label is ProvenanceLabel.ASSUMED
    assert "not in its verified quote" in entry.rationale


def test_stated_with_no_value_is_not_stated() -> None:
    entry = _entry(
        _check([_parameter("optimization.batch_size", None, "STATED", QUOTE_BATCH)]),
        "optimization.batch_size",
    )
    assert entry.label is ProvenanceLabel.ASSUMED


def test_a_quote_on_a_page_that_does_not_exist_is_rejected() -> None:
    checked = _check([_parameter("a.b", 64, "STATED", QUOTE_BATCH | {"page": 9})])
    assert _entry(checked, "a.b").label is ProvenanceLabel.ASSUMED
    assert checked.rejected_quotes[0].reason == "the cited page does not exist"


def test_defaulted_needs_a_source() -> None:
    assert _entry(_check([_parameter("a.b", 1.0, "DEFAULTED")]), "a.b").label is (
        ProvenanceLabel.ASSUMED
    )
    sourced = _parameter("a.b", 1.0, "DEFAULTED", default_source="PyTorch Adam")
    assert _entry(_check([sourced]), "a.b").label is ProvenanceLabel.DEFAULTED


def test_disagreeing_entries_are_flagged_and_lose_stated() -> None:
    checked = _check(
        [
            _parameter("a.b", 64, "STATED", QUOTE_BATCH),
            _parameter("a.b", 40, "STATED", QUOTE_EPOCHS),
        ]
    )
    entry = _entry(checked, "a.b")
    assert entry.label is ProvenanceLabel.ASSUMED
    assert "40" in entry.alternatives[0]
    assert len(checked.conflicts) == 1


def test_total_steps_are_derived_by_code_from_stated_values() -> None:
    checked = _check(
        [
            _parameter("optimization.batch_size", 64, "STATED", QUOTE_BATCH),
            _parameter("optimization.epochs", 40, "STATED", QUOTE_EPOCHS),
            _parameter("dataset.train_size", 1437, "STATED", QUOTE_TRAIN),
        ]
    )
    entry = _entry(checked, "optimization.total_steps")
    assert entry.label is ProvenanceLabel.DERIVED
    assert entry.value == 40 * 23
    assert len(entry.evidence_ids) == 3


def test_nothing_is_derived_from_values_that_are_not_stated() -> None:
    checked = _check(
        [
            _parameter("optimization.batch_size", 64, "ASSUMED"),
            _parameter("optimization.epochs", 40, "STATED", QUOTE_EPOCHS),
            _parameter("dataset.train_size", 1437, "STATED", QUOTE_TRAIN),
        ]
    )
    assert all(entry.path != "optimization.total_steps" for entry in checked.ledger)


def test_a_model_supplied_total_is_replaced_by_the_derived_one() -> None:
    checked = _check(
        [
            _parameter("optimization.total_steps", 7, "ASSUMED"),
            _parameter("optimization.batch_size", 64, "STATED", QUOTE_BATCH),
            _parameter("optimization.epochs", 40, "STATED", QUOTE_EPOCHS),
            _parameter("dataset.train_size", 1437, "STATED", QUOTE_TRAIN),
        ]
    )
    assert _entry(checked, "optimization.total_steps").value == 920


def test_a_target_needs_verified_evidence() -> None:
    checked = _check(targets=[_target(evidence=[QUOTE_FAKE])])
    assert checked.targets == ()
    assert "no quote could be verified" in checked.dropped_targets[0]


def test_a_scalar_target_must_match_its_quote() -> None:
    checked = _check(targets=[_target(value="99.9")])
    assert checked.targets == ()
    assert "not in its verified quote" in checked.dropped_targets[0]


def test_a_scalar_without_reported_error_uses_the_printed_precision() -> None:
    target = _check(targets=[_target()]).targets[0]
    assert target.observed == {"value": 97.5}
    assert target.sigma == {"kind": "rounding", "value": pytest.approx(0.005)}


def test_a_reported_uncertainty_is_kept() -> None:
    target = _check(targets=[_target(uncertainty="0.2")]).targets[0]
    assert target.sigma == {"kind": "reported", "value": 0.2}


def test_a_qualitative_target_is_never_testable_or_primary() -> None:
    target = _check(targets=[_target(kind="qualitative", value="")]).targets[0]
    assert not target.testable
    assert not target.primary


def test_an_absent_optional_section_stays_absent() -> None:
    assert _check().method_spec.initialization is None


def test_an_unknown_dataset_cannot_be_public_auto() -> None:
    checked = _check(datasets=[_item()])
    assert checked.profile.data_availability is DataAvailability.PUBLIC_MANUAL
    assert checked.warnings


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("", None),
        ("  ", None),
        ("64", 64.0),
        ("1e-3", 0.001),
        ("true", True),
        ("Adam", "Adam"),
        ("nan", "nan"),
        ("inf", "inf"),
    ],
)
def test_a_proposed_value_is_read_by_code(text: str, value: Any) -> None:
    assert parse_value(text) == value


def test_a_quote_gets_the_same_id_every_time() -> None:
    first = _check([_parameter("a.b", 64, "STATED", QUOTE_BATCH)])
    second = _check([_parameter("c.d", 64, "STATED", QUOTE_BATCH)])
    assert first.evidence[0].id == second.evidence[0].id
