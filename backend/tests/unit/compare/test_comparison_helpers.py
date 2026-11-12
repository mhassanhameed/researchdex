"""Pure helpers of the COMPARING step: seed counts, percent quotes, table names, log redaction."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.compare.mapping import TargetData
from app.core.middleware import _loggable
from app.studies.comparison import _printed_as_percent, paper_seed_count, table_locations


def _param(path: str, value: Any, label: str = "STATED") -> Any:
    return SimpleNamespace(path=path, value=value, label=label)


@pytest.mark.parametrize(
    ("path", "value", "label", "expected"),
    [
        ("evaluation.n_seeds", 5, "STATED", 5),
        ("evaluation.seeds", "3", "STATED", 3),
        ("training.seed", 42, "STATED", None),  # a seed value, never a count (reviewer M2)
        ("training.random_seed", 7, "STATED", None),
        ("evaluation.n_seeds", 5, "ASSUMED", None),  # only a STATED count
    ],
)
def test_only_a_stated_count_of_seeds_is_the_papers_seed_count(
    path: str, value: Any, label: str, expected: int | None
) -> None:
    assert paper_seed_count([_param(path, value, label)]) == expected


def test_a_percent_is_read_from_the_quote() -> None:
    assert _printed_as_percent(0.8, "the test error is 0.8% on MNIST")
    assert _printed_as_percent(97.5, "reaches 97.5 percent")
    assert not _printed_as_percent(0.8, "a dropout of 0.8 is used")


def test_a_table_is_named_only_when_its_page_names_exactly_one_table() -> None:
    def paper(text: str) -> Any:
        table = SimpleNamespace(rows=[["width", "acc"], ["8", "99.54"]])
        return SimpleNamespace(pages=[SimpleNamespace(text=text, tables=[table])])

    target = TargetData("T", "scalar", "acc", "test accuracy", "test", True, True, value=99.54)
    assert table_locations(paper("Table 1: results"), [target]) == {"T": "Table 1"}
    assert table_locations(paper("Table 1 and Table 2"), [target]) == {}
    assert table_locations(None, [target]) == {}


def test_share_tokens_never_reach_a_log_line() -> None:
    assert _loggable("/api/v1/shared/abcdefghijklmnopqrstuvwxyz") == "/api/v1/shared/<token>"
    assert _loggable("/api/v1/studies") == "/api/v1/studies"
