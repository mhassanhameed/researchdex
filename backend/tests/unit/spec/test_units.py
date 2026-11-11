from __future__ import annotations

import pytest

from app.spec.units import expected_dimensions, unit_after, unit_conflict, unit_mismatch


@pytest.mark.parametrize(
    ("value", "quote", "unit"),
    [
        (40, "trained for 40 epochs", ("epochs", "epoch")),
        (0.2, "hold out 20 percent of the images", ("percent", "%")),
        (64, "a layer of 64 hidden units", ("width", "unit")),
        (160, "simulated for 160 days", ("days", "day")),
        (1e-3, "a learning rate of 0.001 was used", None),
        (5, "5 seeds", ("seeds", "seed")),
        (3, "batch of 64 and 3 frogs", None),
    ],
)
def test_the_unit_after_a_value(value: float, quote: str, unit: tuple[str, str] | None) -> None:
    assert unit_after(value, quote) == unit


@pytest.mark.parametrize(
    ("path", "dims"),
    [
        ("optimization.epochs", {"epochs", "none"}),
        ("simulation.duration_days", {"days", "time", "none"}),
        ("optimization.learning_rate", {"none"}),
        ("dataset.test_fraction", {"percent", "none"}),
        ("model.activation", None),
    ],
)
def test_expected_dimensions_use_whole_words(path: str, dims: set[str] | None) -> None:
    found = expected_dimensions(path)
    assert (set(found) if found is not None else None) == dims


def test_mismatch_and_conflict() -> None:
    assert unit_mismatch("optimization.epochs", 40, "for 40 steps") is not None
    assert unit_mismatch("optimization.epochs", 40, "for 40 epochs") is None
    assert unit_mismatch("model.activation", 40, "for 40 steps") is None
    assert unit_conflict(30, ["30 seconds", "30 minutes"]) == ["min", "s"]
    assert unit_conflict(30, ["30 seconds", "30 s", "30 sec"]) is None
    assert unit_conflict(30, ["30 seconds", "thirty"]) is None
