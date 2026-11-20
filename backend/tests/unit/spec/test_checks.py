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
from app.contracts.parsed import ParsedPage, ParsedSpan, ParsedTable
from app.ingest.verify import build_page_index
from app.spec.checks import check_proposal, parse_value

PAPER_ID = UUID("00000000-0000-0000-0000-000000000001")
LINES = [
    "We optimise with Adam using a batch size of 64 for 40 epochs in total.",
    "There are 1437 training samples in the digits dataset used here.",
    "The network reaches a test accuracy of 97.50 percent on held out data.",
    "A step size of 0.001 is a good default for most machine learning problems.",
    "The accuracy was 88.25 \u00b1 0.2 across the three seeds, with dropout of 0.5.",
    "Training ran for 40 steps in total, with a duration of 30 seconds.",
    "The full simulation had a duration of 30 minutes on one machine.",
    "The learning rate was 0.5 percent of its initial value after warm up.",
    "The network with 8 units reaches 99.54 percent, and the network with 6 units reaches",
    "96.48 percent. The network with 4 units is not reported here at all.",
    # A table laid out as the SIR SynthPapers print it: each value is the line after its label.
    "Table 1: Summary of the simulated outbreak.",
    "Quantity",
    "Value",
    "Peak infected",
    "784.8",
    "Recovery rate per day",
    "0.15",
    "Attack rate (percent)",
    "96.9",
    "The outbreak peaks with 784.8 people infected.",
]
QUOTE_BATCH = {"quote": "using a batch size of 64", "page": 1}
QUOTE_EPOCHS = {"quote": "of 64 for 40 epochs in total", "page": 1}
QUOTE_TRAIN = {"quote": "There are 1437 training samples", "page": 1}
QUOTE_ACCURACY = {"quote": "a test accuracy of 97.50 percent", "page": 1}
QUOTE_ADVICE = {"quote": "A step size of 0.001 is a good default", "page": 1}
QUOTE_SPREAD = {"quote": "accuracy was 88.25 \u00b1 0.2 across the three seeds", "page": 1}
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


def _proposal_body(
    parameters: list[Any] | None = None,
    targets: list[Any] | None = None,
    profile: dict[str, Any] | None = None,
    datasets: list[Any] | None = None,
) -> dict[str, Any]:
    return {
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


def _check(
    parameters: list[Any] | None = None,
    targets: list[Any] | None = None,
    profile: dict[str, Any] | None = None,
    datasets: list[Any] | None = None,
    pages: dict[int, Any] | None = None,
) -> CheckedExtraction:
    proposal = ExtractionProposal.model_validate(
        _proposal_body(parameters, targets, profile, datasets)
    )
    return check_proposal(proposal, pages or _pages(), paper_id=PAPER_ID)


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


def test_a_quote_cut_at_a_line_end_is_completed_to_its_sentence_by_code() -> None:
    """CC5 regression: the model stopped its quote at the line break before the number."""
    cut = {"quote": "and the network with 6 units reaches", "page": 1}
    checked = _check(
        targets=[_target(description="Accuracy with 6 units", value="96.48", evidence=[cut])]
    )
    assert checked.dropped_targets == ()
    target = checked.targets[0]
    assert target.observed == {"value": 96.48}
    quote = next(q for q in checked.evidence if q.id == target.evidence_id)
    # The page's own words, up to the end of the sentence and no further.
    assert quote.quote.endswith("6 units reaches 96.48 percent.")
    assert "4 units" not in quote.quote
    assert any("completed to the end of its sentence" in w for w in checked.warnings)


def test_completing_a_quote_never_crosses_into_the_next_sentence() -> None:
    cut = {"quote": "There are 1437 training samples", "page": 1}
    checked = _check(targets=[_target(evidence=[cut])])  # 97.50 is in the next sentence
    assert checked.targets == ()
    assert "not in its verified quote" in checked.dropped_targets[0]


def test_a_scalar_without_reported_error_uses_the_printed_precision() -> None:
    target = _check(targets=[_target()]).targets[0]
    assert target.observed == {"value": 97.5}
    assert target.sigma == {"kind": "rounding", "value": pytest.approx(0.005)}


def test_a_reported_uncertainty_is_kept() -> None:
    target = _check(
        targets=[_target(value="88.25", uncertainty="0.2", evidence=[QUOTE_SPREAD])]
    ).targets[0]
    assert target.sigma == {"kind": "reported", "value": 0.2}


def test_a_reported_uncertainty_no_quote_prints_is_not_believed() -> None:
    checked = _check(targets=[_target(uncertainty="5.0")])
    assert checked.targets[0].sigma == {"kind": "rounding", "value": pytest.approx(0.005)}
    assert any("not printed next to the value" in w for w in checked.warnings)


def test_rounding_uncertainty_uses_the_scale_of_the_value() -> None:
    target = _check(targets=[_target(value="0.975")]).targets[0]
    assert target.sigma == {"kind": "rounding", "value": pytest.approx(0.00005)}


def test_a_value_tied_to_another_word_is_not_stated() -> None:
    quote = {"quote": "a batch size of 64 for 40 epochs", "page": 1}
    entry = _entry(_check([_parameter("o.batch_size", 40, "STATED", quote)]), "o.batch_size")
    assert entry.label is ProvenanceLabel.ASSUMED


def test_a_recommendation_is_not_the_value_used() -> None:
    entry = _entry(
        _check([_parameter("o.step_size", 0.001, "STATED", QUOTE_ADVICE)]), "o.step_size"
    )
    assert entry.label is ProvenanceLabel.ASSUMED
    assert entry.value is None
    assert "0.001" in entry.alternatives


def test_the_paper_cannot_be_its_own_default_source() -> None:
    proposed = _parameter(
        "o.learning_rate", 0.001, "DEFAULTED", default_source="Paper's stated good default"
    )
    entry = _entry(_check([proposed]), "o.learning_rate")
    assert entry.label is ProvenanceLabel.ASSUMED
    assert entry.value is None
    assert entry.default_source is None


def test_an_external_default_keeps_its_source() -> None:
    proposed = _parameter("o.eps", 1e-8, "DEFAULTED", default_source="PyTorch Adam default")
    assert _entry(_check([proposed]), "o.eps").default_source == "PyTorch Adam default"


def test_the_model_cannot_remove_a_target_from_testing() -> None:
    checked = _check(targets=[_target(testable=False)])
    assert checked.targets[0].testable
    assert checked.targets[0].primary
    assert any("doubted" in w for w in checked.warnings)


def test_a_stated_total_that_disagrees_is_a_conflict_and_not_stated() -> None:
    total = {"quote": "ran for 40 steps in total", "page": 1}
    checked = _check(
        [
            _parameter("optimization.total_steps", 40, "STATED", total),
            _parameter("optimization.batch_size", 64, "STATED", QUOTE_BATCH),
            _parameter("optimization.epochs", 40, "STATED", QUOTE_EPOCHS),
            _parameter("dataset.train_size", 1437, "STATED", QUOTE_TRAIN),
        ]
    )
    entry = _entry(checked, "optimization.total_steps")
    assert entry.label is ProvenanceLabel.ASSUMED
    assert "920.0" in entry.alternatives
    assert "computed" in checked.conflicts[0]


def test_nothing_is_derived_across_two_experiments() -> None:
    checked = _check(
        [
            _parameter("a.batch_size", 64, "STATED", QUOTE_BATCH),
            _parameter("b.batch_size", 64, "STATED", QUOTE_BATCH),
            _parameter("a.epochs", 40, "STATED", QUOTE_EPOCHS),
            _parameter("a.train_size", 1437, "STATED", QUOTE_TRAIN),
        ]
    )
    assert all(entry.path != "optimization.total_steps" for entry in checked.ledger)


def test_an_empty_duplicate_is_not_a_conflict() -> None:
    checked = _check(
        [
            _parameter("a.batch_size", 64, "STATED", QUOTE_BATCH),
            _parameter("a.batch_size", None, "ASSUMED"),
        ]
    )
    assert checked.conflicts == ()
    assert _entry(checked, "a.batch_size").label is ProvenanceLabel.STATED


def test_a_qualitative_target_is_not_testable_but_stays_primary() -> None:
    target = _check(targets=[_target(kind="qualitative", value="")]).targets[0]
    assert not target.testable
    assert target.primary  # so classification reports it as "Not testable", never drops it


def test_a_qualitative_label_cannot_hide_a_numeric_claim() -> None:
    checked = _check(targets=[_target(kind="qualitative")])
    assert checked.targets[0].kind.value == "scalar"
    assert checked.targets[0].testable
    assert any("treated as scalar" in w for w in checked.warnings)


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


# ---------------------------------------------------------------- re-audit probes
@pytest.mark.parametrize(
    "line",
    [
        "We tried learning rates between 0.001 and 0.1 and report the best.",
        "A learning rate that works well in practice, e.g. 0.01 for larger models.",
        "Typically a learning rate of 0.9 is used, as is common for SGD.",
    ],
)
def test_ranges_and_advice_never_become_stated(line: str) -> None:
    value = next(token for token in ("0.001", "0.01", "0.9") if token in line)
    span = ParsedSpan(text=line, bbox=[72, 100, 540, 112], size=10, font="F")
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text=line, spans=[span],
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    proposal = ExtractionProposal.model_validate(
        _proposal_body([_parameter("o.learning_rate", value, "STATED", {"quote": line, "page": 1})])
    )
    checked = check_proposal(proposal, {1: build_page_index(page)}, paper_id=PAPER_ID)
    assert checked.ledger[0].label is ProvenanceLabel.ASSUMED


@pytest.mark.parametrize(
    "source",
    ["the original manuscript, Table 3", "Appendix B of this study", "common practice", "here"],
)
def test_a_default_needs_a_framework_or_a_cited_paper(source: str) -> None:
    proposed = _parameter("o.momentum", 0.9, "DEFAULTED", default_source=source)
    assert _entry(_check([proposed]), "o.momentum").label is ProvenanceLabel.ASSUMED


@pytest.mark.parametrize(
    "source", ["PyTorch SGD default", "Kingma et al. (2015)", "scikit-learn 1.5"]
)
def test_framework_and_cited_defaults_are_kept(source: str) -> None:
    proposed = _parameter("o.momentum", 0.9, "DEFAULTED", default_source=source)
    assert _entry(_check([proposed]), "o.momentum").label is ProvenanceLabel.DEFAULTED


def test_a_number_from_another_parameter_is_not_stated() -> None:
    entry = _entry(
        _check([_parameter("optimization.epochs", 64, "STATED", QUOTE_BATCH)]),
        "optimization.epochs",
    )
    assert entry.label is ProvenanceLabel.ASSUMED


def test_a_std_column_in_the_values_table_row_is_used() -> None:
    table = ParsedTable(
        bbox=[0, 0, 1, 1],
        rows=[
            ["Hidden units", "Accuracy", "Std"],
            ["64", "97.50", "0.79"],
            ["32", "97.41", "0.35"],
        ],
    )
    proposal = ExtractionProposal.model_validate(_proposal_body(targets=[_target()]))
    checked = check_proposal(proposal, _pages(), paper_id=PAPER_ID, tables={1: [table]})
    assert checked.targets[0].sigma == {"kind": "reported", "value": 0.79, "source": "table"}


# ---------------------------------------------------------------- units (blueprint §4.1 step 4)
def test_a_unit_that_does_not_fit_the_parameter_is_not_stated() -> None:
    quote = {"quote": "The learning rate was 0.5 percent of its initial value", "page": 1}
    checked = _check([_parameter("optimization.learning_rate", 0.5, "STATED", quote)])
    entry = _entry(checked, "optimization.learning_rate")
    assert entry.label is ProvenanceLabel.ASSUMED
    assert "does not fit optimization.learning_rate" in (entry.rationale or "")


def test_quotes_with_different_units_are_a_flagged_conflict() -> None:
    seconds = {"quote": "with a duration of 30 seconds", "page": 1}
    minutes = {"quote": "had a duration of 30 minutes", "page": 1}
    checked = _check([_parameter("simulation.duration", 30, "STATED", seconds, minutes)])
    entry = _entry(checked, "simulation.duration")
    assert entry.label is ProvenanceLabel.ASSUMED
    assert {"30 min", "30 s"} <= set(entry.alternatives)
    assert any("different units" in c for c in checked.conflicts)


def test_a_fitting_unit_stays_stated() -> None:
    checked = _check([_parameter("optimization.epochs", 40, "STATED", QUOTE_EPOCHS)])
    assert _entry(checked, "optimization.epochs").label is ProvenanceLabel.STATED


# EVALUATION_PLAN v1.11: in 7 of 8 SIR SynthPapers the attack rate (printed only in Table 1, as
# the line after its row label) was dropped because the model quoted the caption or the label.
ATTACK = {"description": "Final attack rate in percent", "metric": "attack rate", "value": "96.9"}
CAPTION = {"quote": "Table 1: Summary of the simulated outbreak.", "page": 1}


@pytest.mark.parametrize(
    "evidence",
    [
        CAPTION,
        {"quote": "Attack rate (percent)", "page": 1},
        # s7_sir_02: lines glued together that are not contiguous page text
        {"quote": "Attack rate (percent)\nValue\nPeak infected", "page": 1},
    ],
)
def test_a_table_value_is_read_from_its_own_row_by_code(evidence: dict[str, Any]) -> None:
    checked = _check(targets=[_target(**ATTACK, evidence=[evidence])])
    assert checked.dropped_targets == ()
    target = checked.targets[0]
    assert target.observed == {"value": 96.9}
    quote = next(q for q in checked.evidence if q.id == target.evidence_id)
    # The page's own text, with the value directly after its row label.
    assert "attack rate (percent) 96.9" in " ".join(quote.quote.lower().split())
    assert any(
        "read from its table row by code" in w or "completed to the end of its sentence" in w
        for w in checked.warnings
    )


def test_a_table_row_must_hold_exactly_the_reported_value() -> None:
    checked = _check(targets=[_target(**(ATTACK | {"value": "97.0"}), evidence=[CAPTION])])
    assert checked.targets == ()
    assert "not in its verified quote" in checked.dropped_targets[0]


def test_a_table_value_is_never_taken_from_a_row_about_something_else() -> None:
    """0.15 is in the table, but on the recovery-rate row, not on an attack-rate row."""
    checked = _check(targets=[_target(**(ATTACK | {"value": "0.15"}), evidence=[CAPTION])])
    assert checked.targets == ()


def _table_page(rows: list[tuple[str, str]]) -> dict[int, Any]:
    lines = ["Table 2: Final sizes.", *[cell for row in rows for cell in row]]
    spans = [
        ParsedSpan(text=line, bbox=[72, 100 + 14 * i, 500, 112 + 14 * i], size=10, font="F")
        for i, line in enumerate(lines)
    ]
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text="\n".join(lines), spans=spans,
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    return {1: build_page_index(page)}


SEIR = {
    "description": "Final attack rate of the SEIR model", "metric": "attack rate",
    "evidence": [{"quote": "Table 2: Final sizes.", "page": 1}],
}  # fmt: skip


def test_a_table_row_about_another_model_is_never_taken() -> None:
    """Science audit (Stage 7): an SEIR target was given the SIR row's value."""
    pages = _table_page([("Attack rate (SIR model)", "62.5")])
    checked = _check(targets=[_target(**SEIR, value="62.5")], pages=pages)
    assert checked.targets == ()


def test_two_rows_that_both_name_the_target_are_ambiguous() -> None:
    pages = _table_page([("Attack rate (percent)", "62.5"), ("Attack rate", "62.5")])
    target = _target(description="Attack rate", metric="attack rate", value="62.5",
                     evidence=[{"quote": "Table 2: Final sizes.", "page": 1}])  # fmt: skip
    assert _check(targets=[target], pages=pages).targets == ()
