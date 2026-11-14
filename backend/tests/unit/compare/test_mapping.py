"""Target ↔ experiment ↔ metric mapping (Stage 4 decision U1): code decides, never guesses."""

from __future__ import annotations

import pytest

from app.compare.mapping import (
    ExperimentData,
    RunData,
    Series,
    TargetData,
    choose_experiments,
    choose_metric,
    describe,
    to_paper_scale,
)
from app.compare.policy import load_policy

CC5_LOGGED = [
    ("loss", "train"),
    ("accuracy", "train"),
    ("test_accuracy", "test"),
    ("final_test_accuracy", "test"),
]


def _target(kind: str, description: str, metric: str, split: str | None = "test") -> TargetData:
    return TargetData("T", kind, description, metric, split, True, True)


def _experiment(key: str, width: int, linked: set[str]) -> ExperimentData:
    run = RunData("r", 0, {("final_test_accuracy", "test"): Series((9,), (0.9,))})
    return ExperimentData(key, {"hidden_units": width}, frozenset(linked), (run,))


def test_a_scalar_is_read_from_the_final_value_metric() -> None:
    choice = choose_metric(_target("scalar", "x", "test accuracy (percent)"), CC5_LOGGED)
    assert (choice.name, choice.split) == ("final_test_accuracy", "test")


def test_a_curve_is_read_from_the_per_step_metric() -> None:
    choice = choose_metric(_target("curve", "x", "test accuracy"), CC5_LOGGED)
    assert choice.name == "test_accuracy"
    loss = choose_metric(_target("curve", "x", "training loss", "train"), CC5_LOGGED)
    assert loss.name == "loss"


def test_a_missing_or_ambiguous_metric_is_never_guessed() -> None:
    missing = choose_metric(_target("scalar", "x", "BLEU score"), CC5_LOGGED)
    assert missing.name is None and "no logged metric" in missing.reason
    ambiguous = choose_metric(
        _target("scalar", "x", "accuracy", None), [("accuracy", "train"), ("accuracy", "test")]
    )
    assert ambiguous.name is None and "several" in ambiguous.reason


def test_the_split_must_agree() -> None:
    choice = choose_metric(_target("scalar", "x", "training accuracy", "train"), CC5_LOGGED)
    assert choice.name == "accuracy" and choice.split == "train"


def test_percent_hints_and_splits_are_read_from_the_metric_text() -> None:
    core, split, percent = describe("test accuracy (percent)", None)
    assert core == {"accuracy"} and split == "test" and percent


@pytest.mark.parametrize("metric", ["accuracy %", "accuracy percent", "accuracy (%)"])
def test_a_percent_unit_is_never_part_of_what_a_metric_measures(metric: str) -> None:
    """Stage 6 (CC7, Kipf & Welling Table 2): "accuracy %" never matched a logged accuracy."""
    core, _, percent = describe(metric, "Planetoid test")
    assert core == {"accuracy"} and percent
    choice = choose_metric(_target("scalar", "GCN on Cora", metric, "test"), [("accuracy", "test")])
    assert choice.name == "accuracy"


def test_a_split_text_of_several_words_names_its_split() -> None:
    """Stage 6 (CC7): "Planetoid test" is the test split, so validation accuracy is not a match."""
    target = _target("scalar", "GCN accuracy on Cora", "accuracy %", "Planetoid test")
    choice = choose_metric(target, [("accuracy", "val"), ("accuracy", "test")])
    assert (choice.name, choice.split) == ("accuracy", "test")


def test_the_text_beats_a_wrong_coder_link() -> None:
    # Seen in the CC5 recording: the Coder linked the 8-unit scalar to the 6-unit experiment too.
    target = TargetData(
        "T3",
        "scalar",
        "Final test accuracy with 8 hidden units",
        "test accuracy",
        "test",
        True,
        True,
    )
    experiments = [_experiment("hidden_6", 6, {"T3"}), _experiment("hidden_8", 8, {"T3"})]
    choice = choose_experiments(target, experiments)
    assert choice.keys == ("hidden_8",)


def test_an_ordering_names_two_experiments_in_order() -> None:
    target = TargetData(
        "T1",
        "ordering",
        "8 hidden units more accurate than 6 hidden units",
        "test accuracy",
        "test",
        True,
        True,
    )
    experiments = [_experiment("hidden_6", 6, set()), _experiment("hidden_8", 8, set())]
    assert choose_experiments(target, experiments, want=2).keys == ("hidden_8", "hidden_6")


def test_without_text_or_a_unique_link_the_experiment_is_undecided() -> None:
    target = TargetData("T9", "scalar", "Final test accuracy", "test accuracy", "test", True, True)
    experiments = [_experiment("a", 6, {"T9"}), _experiment("b", 8, {"T9"})]
    choice = choose_experiments(target, experiments)
    assert choice.keys == () and "cannot tell" in choice.reason
    single = choose_experiments(target, [_experiment("a", 6, {"T9"})])
    assert single.keys == ("a",)


@pytest.mark.parametrize(
    ("values", "paper", "percent", "family", "scaled"),
    [
        ([0.95, 0.96], 99.54, True, "accuracy", True),
        ([0.95, 0.96], 99.54, False, "accuracy", True),  # the paper's value is above 1.5
        ([0.95, 0.96], 0.97, False, "accuracy", False),  # both are fractions
        ([95.0, 96.0], 99.54, True, "accuracy", False),  # already percent
        ([0.2, 0.3], 25.0, True, "loss", False),  # never for a loss
    ],
)
def test_only_fraction_to_percent_is_converted(
    values: list[float], paper: float, percent: bool, family: str, scaled: bool
) -> None:
    out, note = to_paper_scale(values, paper, percent, family in {"accuracy", "error"})
    assert (note is not None) is scaled
    assert out == ([v * 100 for v in values] if scaled else values)


def test_the_policy_loads_and_picks_families_by_name() -> None:
    policy = load_policy()
    assert policy.version == "1.3" and policy.level == 0.90
    assert policy.scoped_classification
    assert policy.family("test accuracy (percent)")[0].name == "accuracy"
    assert policy.family("training loss")[0].name == "loss"
    family, matched = policy.family("peak infected")
    assert family.name == "default" and not matched


def test_percent_runs_are_scaled_down_to_a_fraction_figure() -> None:
    out, note = to_paper_scale([86.7, 90.0], 0.945, False, True)
    assert out == [0.867, 0.9] and note == "unit conversion percent → fraction (code)"
