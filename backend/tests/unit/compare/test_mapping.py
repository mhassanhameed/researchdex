"""Target ↔ experiment ↔ metric mapping (Stage 4 decision U1): code decides, never guesses."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.compare.mapping import (
    ExperimentData,
    RunData,
    Series,
    TargetData,
    choose_experiments,
    choose_metric,
    describe,
    experiment_for_label,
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


def _adam(linked: dict[str, set[str]]) -> list[ExperimentData]:
    """Adam Figure 1 as the Coder wrote it: two datasets, the same three optimisers in each."""
    return [
        ExperimentData(f"{data}_{opt}", {"dataset": data, "optimizer": opt},
                       frozenset(linked.get(f"{data}_{opt}", set())), ())
        for data in ("mnist", "imdb")
        for opt in ("adam", "adagrad", "sgd_nesterov")
    ]  # fmt: skip


def test_the_coders_links_come_before_the_text() -> None:
    """15 Dec 2026: "Adam" and "MNIST" name experiments of both datasets; the link decides."""
    target = TargetData("T", "scalar", "MNIST: Adam's final cost", "cost", "train", True, True)
    links = {f"mnist_{o}": {"T"} for o in ("adam", "adagrad", "sgd_nesterov")}
    assert choose_experiments(target, _adam(links)).keys == ("mnist_adam",)
    # Linked nowhere, the text decides only when it names one experiment completely.
    assert choose_experiments(target, _adam({})).keys == ("mnist_adam",)
    vague = replace(target, description="Adam's final cost")
    assert choose_experiments(vague, _adam({})).keys == ()


def test_an_ordering_takes_the_linked_pair_in_the_order_of_the_text() -> None:
    target = TargetData(
        "T", "ordering", "MNIST: Adam is better than Adagrad", "cost", "train", True, True
    )
    experiments = _adam({"mnist_adagrad": {"T"}, "mnist_adam": {"T"}})
    assert choose_experiments(target, experiments, want=2).keys == ("mnist_adam", "mnist_adagrad")


@pytest.mark.parametrize(
    "claim",
    [
        "MNIST logistic regression: Adam converges similarly to SGD with Nesterov momentum, both "
        "faster than Adagrad.",
        "IMDB BoW logistic regression with dropout: Adam converges as fast as Adagrad, both far "
        "better than SGD Nesterov.",
    ],
)
def test_a_three_way_claim_is_never_cut_down_to_a_pair(claim: str) -> None:
    """The text spells only "adam" and "adagrad" like a parameter value. Testing that pair would
    confirm "Adam beats Adagrad" for a paper that says they are equal."""
    data = claim.split()[0].lower()
    links = {f"{data}_{o}": {"T"} for o in ("adam", "adagrad", "sgd_nesterov")}
    target = TargetData("T", "ordering", claim, "training cost", "train", True, True)
    choice = choose_experiments(target, _adam(links), want=2)
    assert choice.keys == () and "compares 3 experiments" in choice.reason
    # One of the three has no usable run: still a claim about three.
    written = replace(target, written=tuple(_adam(links)))
    with_runs = [e for e in _adam(links) if "sgd" not in e.key]
    assert choose_experiments(written, with_runs, want=2).keys == ()


_ALL = ("mnist_adam", "mnist_adagrad", "mnist_sgd_nesterov", "imdb_adam", "imdb_adagrad",
        "imdb_sgd_nesterov")  # fmt: skip


@pytest.mark.parametrize(
    ("text", "want", "linked", "ran"),
    [
        # The link leaves out an optimiser the text names.
        ("MNIST: Adam beats Adagrad", 2, {"mnist_adam", "mnist_sgd_nesterov"}, _ALL),
        ("MNIST: Adam final cost", 1, {"mnist_sgd_nesterov"}, _ALL),
        ("IMDB: Adam final cost", 1, {"mnist_adam"}, _ALL),
        ("IMDB: Adam beats Adagrad", 2, {"mnist_adam", "mnist_adagrad"}, _ALL),
        # The right experiment has no usable run: its sibling never stands in for it.
        ("MNIST: Adam final cost", 1, {"mnist_adam", "mnist_adagrad"}, _ALL[1:]),
        ("Adam final cost", 1, {"mnist_adam"}, _ALL[1:]),
        ("Adam beats Adagrad", 2, {"mnist_adam", "mnist_adagrad"}, ("mnist_adam", *_ALL[3:])),
        ("Adam final cost", 1, {"mnist_adam"}, ("imdb_adam",)),
    ],
)
def test_a_wrong_link_or_a_missing_run_is_never_judged_on_another_experiment(
    text: str, want: int, linked: set[str], ran: tuple[str, ...]
) -> None:
    written = _adam({key: {"T"} for key in linked})
    kind = "ordering" if want == 2 else "scalar"
    target = TargetData("T", kind, text, "cost", "train", True, True, written=tuple(written))
    with_runs = [e for e in written if e.key in ran]
    assert choose_experiments(target, with_runs, want=want).keys == ()


def test_a_series_label_names_one_experiment_that_ran() -> None:
    written = _adam({f"mnist_{o}": {"T"} for o in ("adam", "adagrad", "sgd_nesterov")})
    target = TargetData(
        "T", "curve", "MNIST cost", "cost", "train", True, True, written=tuple(written)
    )
    assert experiment_for_label(target, "MNIST Adam", written) == "mnist_adam"
    assert (
        experiment_for_label(target, "MNIST Adam", [e for e in written if e.key != "mnist_adam"])
        is None
    )


@pytest.mark.parametrize(
    ("description", "label", "key"),
    [
        ("Cost", "IMDB Adam", None),
        ("IMDB training cost", "Adam", None),
        ("Cost", "MNIST Adam", "mnist_adam"),
        ("Cost", "MNIST SGD with Nesterov", "mnist_sgd_nesterov"),
        ("IMDB training cost", "MNIST Adagrad", "mnist_adagrad"),  # the label's own value wins
        ("MNIST training cost", "Adagrad", None),  # the label leaves the dataset open
        ("MNIST: Adam converges faster than the other optimisers", "MNIST NAG", None),
        ("Adam converges fastest on MNIST", "MNIST AdaMax", None),
        ("Cost", "AdaMax", None),
        ("Cost", "MNIST AdaMax", None),
    ],
)
def test_a_series_label_never_accepts_a_link_the_text_contradicts(
    description: str, label: str, key: str | None
) -> None:
    written = _adam({f"mnist_{o}": {"T"} for o in ("adam", "adagrad", "sgd_nesterov")})
    target = TargetData(
        "T", "curve", description, "cost", "train", True, True, written=tuple(written)
    )
    assert experiment_for_label(target, label, written) == key


@pytest.mark.parametrize("label", ["MNIST SGD Nesterov", "MNIST AdaMax"])
def test_an_unknown_name_in_a_label_is_never_filled_in_by_the_link(label: str) -> None:
    written = _adam({"mnist_adam": {"T"}})
    target = TargetData("T", "curve", "Cost", "cost", "train", True, True, written=tuple(written))
    assert experiment_for_label(target, label, written) is None


@pytest.mark.parametrize("momentum", [{}, {"sgd": 0.9}, {"sgd": 0.9, "ada": 0.0}])
@pytest.mark.parametrize("third", ["SGD Nesterov", "the momentum method"])
def test_an_unlinked_claim_is_not_a_pair_when_a_third_experiment_shares_its_setting(
    momentum: dict[str, float], third: str
) -> None:
    text = f"MNIST: Adam beats Adagrad, both better than {third}"
    experiments = []
    for e in _adam({}):
        extra = next((v for k, v in momentum.items() if k in e.key), None)
        own = {} if extra is None else {"momentum": extra}
        experiments.append(replace(e, params={**e.params, **own}))
    target = TargetData("T", "ordering", text, "cost", "train", True, True)
    assert choose_experiments(target, experiments, want=2).keys == ()


def test_a_link_the_text_contradicts_is_undecided() -> None:
    target = TargetData("T", "scalar", "Accuracy with 8 hidden units", "accuracy", None, True, True)
    experiments = [_experiment("hidden_6", 6, {"T"}), _experiment("hidden_8", 8, set())]
    choice = choose_experiments(target, experiments)
    assert choice.keys == () and "cannot tell" in choice.reason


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
    assert policy.version == "1.5" and policy.level == 0.90
    assert policy.scoped_classification
    assert policy.family("test accuracy (percent)")[0].name == "accuracy"
    assert policy.family("training loss")[0].name == "loss"
    family, matched = policy.family("peak infected")
    assert family.name == "default" and not matched


def test_percent_runs_are_scaled_down_to_a_fraction_figure() -> None:
    out, note = to_paper_scale([86.7, 90.0], 0.945, False, True)
    assert out == [0.867, 0.9] and note == "unit conversion percent → fraction (code)"
