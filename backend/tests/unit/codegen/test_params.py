"""Reading a ledger alternative into a value the planner can run (Stage 5, Slice 0)."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.codegen.params import alternative_value, resolve_parameters
from app.codegen.prompts import parameter_note
from app.codegen.vocabulary import INIT_SCHEMES, read_init_scheme
from app.contracts.extraction import LedgerEntry, ProvenanceLabel

PAPER = UUID("00000000-0000-0000-0000-000000000001")


def _entry(path: str, *alternatives: str, inferable: bool = True) -> LedgerEntry:
    return LedgerEntry(
        path=path,
        value=None,
        label=ProvenanceLabel.ASSUMED,
        evidence_ids=(),
        confidence=0.5,
        inferable=inferable,
        alternatives=alternatives,
        impact="medium",
        rationale="not stated",
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("sklearn MLP default Glorot uniform", "glorot_uniform"),
        ("Xavier uniform initialisation", "glorot_uniform"),
        ("Glorot normal", "glorot_normal"),
        ("He (Kaiming) normal", "kaiming_normal"),
        ("kaiming uniform", "kaiming_uniform"),
        ("PyTorch default initialization", "pytorch_default"),
        # Ambiguous or unnamed schemes are never guessed.
        ("framework default", None),
        ("Glorot or He uniform", None),
        ("Glorot uniform or normal", None),
        ("random", None),
    ],
)
def test_an_init_phrase_is_read_only_when_it_names_one_scheme(
    text: str, expected: str | None
) -> None:
    assert read_init_scheme(text) == expected


def test_a_scheme_phrase_is_read_only_for_an_initialisation_parameter() -> None:
    phrase = "sklearn MLP default Glorot uniform"
    assert alternative_value(phrase, "initialization.scheme") == "glorot_uniform"
    assert alternative_value(phrase, "model.init") == "glorot_uniform"
    assert alternative_value(phrase, "optimization.optimizer") is None  # not a short token


def test_the_read_alternative_stays_assumed_and_names_its_source_text() -> None:
    (scheme,) = resolve_parameters(
        [_entry("initialization.scheme", "sklearn MLP default Glorot uniform")]
    )
    assert scheme.value == "glorot_uniform"
    assert scheme.label is ProvenanceLabel.ASSUMED  # never upgraded by reading
    assert scheme.source == "first alternative"
    assert scheme.read_from == "sklearn MLP default Glorot uniform"
    diff = scheme.diff()
    assert diff is not None and "sklearn MLP default Glorot uniform" in diff["reason"]
    assert "glorot_uniform" in diff["reason"] and "ASSUMED" in diff["reason"]


def test_a_number_alternative_is_not_marked_as_read() -> None:
    (lr,) = resolve_parameters([_entry("optimization.learning_rate", "0.001", "0.01")])
    assert lr.value == 0.001 and lr.read_from is None


def test_the_coder_is_told_every_scheme_it_must_implement_and_to_refuse_others() -> None:
    (scheme,) = resolve_parameters([_entry("initialization.scheme", "Glorot uniform")])
    note = parameter_note(scheme)
    assert note["required"] is True
    assert set(note["implement_values"]) == set(INIT_SCHEMES)
    assert "scikit-learn" in note["implement_values"]["glorot_uniform"]
    assert "ValueError" in note["note"]


def test_a_numeric_inferable_note_is_unchanged() -> None:
    """Recorded Coder conversations are keyed on the opening: other notes must not move."""
    (lr,) = resolve_parameters([_entry("optimization.learning_rate", "0.001")])
    assert parameter_note(lr) == {
        "required": True,
        "note": "inferable; ResearchDex supplies the value",
    }
