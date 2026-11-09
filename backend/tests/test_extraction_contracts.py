"""The Extractor's proposal schema keeps provenance claims out of the model's reach."""

from __future__ import annotations

from typing import Any, get_args

import pytest
from pydantic import ValidationError

from app.contracts.extraction import LedgerEntry, ProposedParameter, ProvenanceLabel
from app.db.models import PROVENANCE_LABELS


def _proposed(label: str) -> dict[str, Any]:
    return {
        "path": "optimization.learning_rate",
        "value": None,
        "label": label,
        "evidence": [],
        "default_source": None,
        "confidence": 0.5,
        "inferable": True,
        "alternatives": [],
        "impact": "high",
        "rationale": "not given",
    }


def test_the_contract_and_the_database_list_the_same_seven_labels() -> None:
    assert {label.value for label in ProvenanceLabel} == set(PROVENANCE_LABELS)
    assert len(PROVENANCE_LABELS) == 7


@pytest.mark.parametrize("label", ["DERIVED", "INFERRED", "USER_CONFIRMED", "REDUCED"])
def test_a_model_cannot_propose_a_label_only_code_may_assign(label: str) -> None:
    with pytest.raises(ValidationError):
        ProposedParameter.model_validate(_proposed(label))


def test_a_model_may_propose_stated_defaulted_or_assumed() -> None:
    allowed = get_args(ProposedParameter.model_fields["label"].annotation.__value__)  # type: ignore[union-attr]
    assert set(allowed) == {"STATED", "DEFAULTED", "ASSUMED"}


def test_ledger_confidence_is_bounded() -> None:
    with pytest.raises(ValidationError):
        LedgerEntry(
            path="a",
            value=1.0,
            label=ProvenanceLabel.ASSUMED,
            evidence_ids=(),
            confidence=1.5,
            inferable=False,
            alternatives=(),
            impact=None,
            rationale=None,
        )
