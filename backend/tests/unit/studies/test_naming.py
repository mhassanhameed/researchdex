from app.compare.mapping import TargetData
from app.studies.naming import experiment_names, experiment_of, metric_labels


def _entry(experiment: str, **params: object) -> dict[str, object]:
    return {"experiment": experiment, "params": params, "purpose": "reproduce", "fidelity": "L3"}


def test_an_experiment_is_named_by_what_sets_it_apart() -> None:
    entries = [
        # A smaller pilot run comes first in a plan: its values are never the name.
        {
            **_entry("mlp_h32", hidden_units=32, epochs=4, optimizer="Adam"),
            "fidelity": "L1",
            "purpose": "pilot",
        },
        _entry("mlp_h32", hidden_units=32, epochs=40, optimizer="Adam"),
        _entry("mlp_h64", hidden_units=64, epochs=40, optimizer="Adam"),
    ]
    assert experiment_names(entries) == {"mlp_h32": "32 hidden units", "mlp_h64": "64 hidden units"}


def test_text_decimal_and_yes_no_values_read_naturally() -> None:
    names = experiment_names(
        [
            _entry("a", optimizer="SGD", learning_rate=0.1),
            _entry("b", optimizer="Adam", learning_rate=0.001),
        ]
    )
    assert names == {
        "a": "optimizer SGD, learning rate 0.1",
        "b": "optimizer Adam, learning rate 0.001",
    }
    assert experiment_names([_entry("a", dropout=True), _entry("b", dropout=False)]) == {
        "a": "with dropout",
        "b": "without dropout",
    }


def test_nothing_is_invented_when_no_value_tells_them_apart() -> None:
    same = [_entry("gcn_cora", layers=2), _entry("gcn_citeseer", layers=2)]
    assert experiment_names(same) == {"gcn_cora": "experiment 1", "gcn_citeseer": "experiment 2"}
    # A value that is not a plain number or word (a list) is not turned into a name either.
    lists = [_entry("a", widths=[32, 32]), _entry("b", widths=[64, 64])]
    assert experiment_names(lists) == {"a": "experiment 1", "b": "experiment 2"}


def test_one_experiment_and_none() -> None:
    assert experiment_names([_entry("resnet20", depth=20)]) == {"resnet20": "the experiment"}
    assert experiment_names([]) == {}
    assert experiment_names([{"params": {}}, {"experiment": ""}]) == {}


def test_no_name_ever_contains_an_experiment_id() -> None:
    entries = [_entry("mlp_h32", hidden_units=32), _entry("mlp_h64", hidden_units=64)]
    for name in experiment_names(entries).values():
        assert "_" not in name


def test_experiment_of_an_entry_key() -> None:
    assert experiment_of("mlp_h64:L3:reproduce") == "mlp_h64"
    assert experiment_of(None) is None
    assert experiment_of("") is None


def _target(metric: str, kind: str = "scalar", split: str | None = "test") -> TargetData:
    return TargetData("t", kind, "d", metric, split, True, True)


def test_a_logged_metric_takes_the_papers_words_through_the_comparisons_own_mapping() -> None:
    series = [("loss", "train"), ("test_accuracy", "test"), ("final_test_accuracy", "test")]
    labels = metric_labels(
        series,
        [
            _target("test accuracy (percent)"),
            _target("test accuracy (percent)", kind="curve"),
        ],
    )
    # The unit is dropped: the logged values may be fractions where the paper prints percent.
    assert labels == {
        ("final_test_accuracy", "test"): "Test accuracy, final value",
        ("test_accuracy", "test"): "Test accuracy",
    }


def test_a_metric_no_target_is_read_from_gets_no_label() -> None:
    assert metric_labels([("loss", "train")], [_target("test accuracy")]) == {}
    assert metric_labels([("loss", "train")], []) == {}
    assert metric_labels([], [_target("test accuracy")]) == {}


def test_a_reduced_or_probe_value_is_never_a_name() -> None:
    """Science review: "10 epochs beats 20 epochs" when the paper said 100 and 200."""
    reduced = [
        {**_entry("short", epochs=10), "fidelity": "L2", "manifest": {"reductions": []}},
        {**_entry("long", epochs=20), "fidelity": "L2", "manifest": {"reductions": []}},
    ]
    assert experiment_names(reduced) == {"short": "experiment 1", "long": "experiment 2"}
    probe = [
        _entry("a", beta=0.2),
        {
            **_entry("b", beta=0.3),
            "config_diff": [{"path": "model.beta", "run_label": "SIMULATE_PROBE"}],
        },
    ]
    assert experiment_names(probe) == {"a": "experiment 1", "b": "experiment 2"}
    # An experiment with no full-size reproduction entry at all (blocked, simulated only).
    blocked = [_entry("a", beta=0.2), {**_entry("b", beta=0.3), "purpose": "simulate"}]
    assert experiment_names(blocked) == {"a": "experiment 1", "b": "experiment 2"}


def test_a_name_never_leaves_a_difference_out() -> None:
    three = [
        _entry("a", hidden_units=32, learning_rate=0.1, batch_size=16),
        _entry("b", hidden_units=64, learning_rate=0.01, batch_size=32),
    ]
    assert experiment_names(three) == {"a": "experiment 1", "b": "experiment 2"}
    # Two different settings that would read the same ("lr").
    same_words = [
        _entry("a", **{"optimizer.lr": 0.1, "scheduler.lr": 0.5}),
        _entry("b", **{"optimizer.lr": 0.2, "scheduler.lr": 0.6}),
    ]
    assert experiment_names(same_words) == {"a": "experiment 1", "b": "experiment 2"}


def test_a_value_with_control_or_direction_characters_is_not_shown() -> None:
    odd = [_entry("a", optimizer="SGD\u202eevil"), _entry("b", optimizer="Adam")]
    assert experiment_names(odd) == {"a": "experiment 1", "b": "experiment 2"}


def test_a_target_the_comparison_never_reads_lends_no_words() -> None:
    untestable = TargetData("t", "scalar", "d", "test accuracy", "test", True, False)
    assert metric_labels([("test_accuracy", "test")], [untestable]) == {}
