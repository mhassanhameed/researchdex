"""The report's settings line counts each setting once, however many runs used it."""

from __future__ import annotations

from app.studies.comparison import count_settings


def _diff(path: str, label: str | None) -> dict[str, object]:
    return {"path": path, "run_label": label, "run_value": 1}


def test_ten_runs_sharing_three_assumed_settings_count_three() -> None:
    one_run = [
        _diff("optimization.learning_rate", "ASSUMED"),
        _diff("dataset.split_seed", "ASSUMED"),
        _diff("initialization.scheme", "ASSUMED"),
    ]
    assert count_settings([one_run] * 10) == {"ASSUMED": 3}


def test_labels_are_counted_separately_and_arm_values_once() -> None:
    arm_a = [_diff("model.hidden_units", "ASSUMED"), _diff("training.epochs", "REDUCED")]
    arm_b = [_diff("model.hidden_units", "ASSUMED"), _diff("optimization.lr", "DEFAULTED")]
    assert count_settings([arm_a, arm_b]) == {"ASSUMED": 1, "REDUCED": 1, "DEFAULTED": 1}


def test_an_entry_without_a_label_is_never_counted() -> None:
    assert count_settings([[_diff("a.b", None), {"path": "c.d"}], []]) == {}


def test_entries_without_a_path_are_skipped_not_merged() -> None:
    pathless = {"run_label": "ASSUMED", "run_value": 1}
    assert count_settings([[pathless, dict(pathless)]]) == {}


def test_a_setting_labelled_differently_in_two_runs_counts_under_each_label() -> None:
    run_a = [_diff("training.epochs", "ASSUMED")]
    run_b = [_diff("training.epochs", "REDUCED")]
    assert count_settings([run_a, run_b]) == {"ASSUMED": 1, "REDUCED": 1}
