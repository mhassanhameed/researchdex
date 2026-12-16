"""Policy 1.6 (ADR 0019): a claim about several experiments is judged pair by pair, never cut."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.compare.claims import Relation, read_claim
from app.compare.mapping import ExperimentData, RunData, Series, TargetData
from app.compare.policy import load_policy
from app.compare.verdicts import Context, Outcome, Verdict, judge

NAMES = {"a": "adam", "g": "adagrad", "n": "sgd_nesterov"}
COST = frozenset({"training", "cost", "loss"})
ADAM_MNIST = (
    "MNIST logistic regression: Adam converges similarly to SGD with Nesterov momentum, both "
    "faster than Adagrad."
)
ADAM_IMDB = (
    "IMDB BoW logistic regression with dropout: Adam converges as fast as Adagrad, both far "
    "better than SGD Nesterov."
)


def _read(text: str, names: dict[str, str] = NAMES) -> set[tuple[str, str, str]]:
    return {(r.first, r.kind, r.second) for r in read_claim(text, names, COST, False).relations}


@pytest.mark.parametrize(
    ("text", "relations"),
    [
        (ADAM_MNIST, {("a", "similar", "n"), ("a", "better", "g"), ("n", "better", "g")}),
        (ADAM_IMDB, {("a", "at_least", "g"), ("a", "better", "n"), ("g", "better", "n")}),
        ("Adam outperforms Adagrad and SGD Nesterov", {("a", "better", "g"), ("a", "better", "n")}),
        (
            "Adam and SGD Nesterov converge considerably faster than Adagrad",
            {("a", "better", "g"), ("n", "better", "g")},
        ),
        (
            "Adagrad is worse than Adam; Adam and SGD Nesterov perform similarly",
            {("a", "better", "g"), ("a", "similar", "n")},
        ),
        (
            "Adam gives lower training cost than Adagrad and SGD Nesterov",
            {("a", "better", "g"), ("a", "better", "n")},
        ),
    ],
)
def test_a_claim_is_read_as_every_relation_it_states(
    text: str, relations: set[tuple[str, str, str]]
) -> None:
    assert _read(text) == relations


@pytest.mark.parametrize(
    "text",
    [
        "Adam outperforms Adagrad",  # an experiment of the claim is not mentioned
        "Adam outperforms Adagrad, SGD Nesterov and RMSProp",  # RMSProp was never run
        "Adam outperforms Adagrad and SGD Nesterov on all three datasets",
        "Adam does not outperform Adagrad and SGD Nesterov",
        "Adam is outperformed by Adagrad and SGD Nesterov",
        "Adam trains faster than Adagrad and SGD Nesterov",  # may be wall-clock time
        "Adam converges faster than Adagrad and SGD Nesterov in wall-clock time",
        "Adam beats Adagrad: both better than SGD Nesterov",  # a relation before the colon
        "Adam beats Adagrad and SGD",  # plain SGD is not SGD Nesterov
        "Adam beats Adagrad, SGD Nesterov beats",
        "Both better than SGD Nesterov, Adam, Adagrad",
        "Adam beats Adagrad and SGD Nesterov, Adagrad beats Adam",
        "Adam, Adagrad and SGD Nesterov",
        "",
    ],
)
def test_a_claim_that_cannot_be_read_whole_is_not_read_at_all(text: str) -> None:
    reading = read_claim(text, NAMES, COST, False)
    assert reading.relations == () and reading.reason


def test_higher_needs_a_metric_with_a_direction() -> None:
    text = "Adam gives higher training cost than Adagrad and SGD Nesterov"
    assert _read(text) == {("g", "better", "a"), ("n", "better", "a")}
    assert read_claim(text, NAMES, COST, None).relations == ()


@given(st.lists(st.sampled_from([";", ",", ".", ":", *ADAM_MNIST.split(), "not", "RMSProp"])))
def test_whatever_is_read_covers_every_experiment_and_no_unknown_name(words: list[str]) -> None:
    text = " ".join(words)
    reading = read_claim(text, NAMES, COST, False)
    if reading.relations:
        assert {k for r in reading.relations for k in (r.first, r.second)} == set(NAMES)
        assert "RMSProp" not in text.rpartition(":")[2] and "not" not in words
        assert all(isinstance(r, Relation) and r.first != r.second for r in reading.relations)


# ------------------------------------------------------------------------------- the verdict
CLOSE = [0.2500, 0.2502, 0.2498, 0.2501]
CLOSE2 = [0.2503, 0.2501, 0.2499, 0.2502]
HIGH = [0.3000, 0.3003, 0.2998, 0.3001]
NOISY = [0.20, 0.32, 0.24, 0.29]


def _judge(
    adam: list[float], adagrad: list[float], nesterov: list[float], text: str = ADAM_MNIST,
    kind: str = "ordering", linked: int = 3, extra: dict[str, Any] | None = None,
) -> Verdict:  # fmt: skip
    data = {"adam": adam, "adagrad": adagrad, "sgd_nesterov": nesterov}
    experiments = [
        ExperimentData(
            f"mnist_{name}", {"dataset": "mnist", "optimizer": name} | (extra or {}).get(name, {}),
            frozenset({"T"}) if i < linked else frozenset(),
            tuple(
                RunData(f"{name}{s}", s, {("training_cost", "train"): Series((1.0,), (v,))})
                for s, v in enumerate(values)
            ),
        )
        for i, (name, values) in enumerate(data.items())
    ]  # fmt: skip
    ran = [e for e in experiments if e.runs]
    target = TargetData(
        "T", kind, text, "training cost", "train", True, True, written=tuple(experiments)
    )
    return judge(target, Context(load_policy(), ran, [target], None))


def test_a_claim_is_confirmed_only_when_every_part_is() -> None:
    v = _judge(CLOSE, HIGH, CLOSE2)
    assert v.outcome is Outcome.CONFIRMED and len(v.stats["parts"]) == 3 and len(v.run_ids) == 12
    assert v.policy_version == "1.6" and v.stats["n"] == 4


def test_an_undecided_part_leaves_the_claim_undecided() -> None:
    v = _judge(CLOSE, NOISY, CLOSE2)
    assert v.outcome is Outcome.UNDETERMINED
    assert {p["outcome"] for p in v.stats["parts"]} == {"confirmed", "undetermined"}


def test_a_contradicted_part_contradicts_the_claim_even_beside_an_undecided_one() -> None:
    v = _judge(CLOSE, [0.2000, 0.2002, 0.1999, 0.2001], NOISY)
    assert v.outcome is Outcome.CONTRADICTED
    assert "undetermined" in {p["outcome"] for p in v.stats["parts"]}


def test_similar_is_contradicted_by_a_clear_difference_in_either_direction() -> None:
    assert _judge(CLOSE, HIGH, [0.28, 0.2801, 0.2799, 0.28]).outcome is Outcome.CONTRADICTED
    assert _judge([0.28, 0.2801, 0.2799, 0.28], HIGH, CLOSE).outcome is Outcome.CONTRADICTED


def test_as_fast_as_is_not_contradicted_by_being_faster_and_not_confirmed_either() -> None:
    better = _judge([0.20, 0.2001, 0.1999, 0.2], CLOSE, HIGH, ADAM_IMDB.replace("IMDB", "MNIST"))
    assert better.outcome is Outcome.UNDETERMINED
    worse = _judge([0.28, 0.2801, 0.2799, 0.28], CLOSE, HIGH, ADAM_IMDB.replace("IMDB", "MNIST"))
    assert worse.outcome is Outcome.CONTRADICTED


def test_one_quantity_under_two_names_is_one_metric_and_two_quantities_are_not() -> None:
    def judged(other: float) -> Verdict:
        experiments = [
            ExperimentData(
                name, {"optimizer": name}, frozenset({"T"}),
                tuple(
                    RunData(f"{name}{s}", s, {
                        ("training_cost", "train"): Series((1.0,), (v,)),
                        ("loss", "train"): Series((1.0,), (v + other,)),
                    })
                    for s, v in enumerate(values)
                ),
            )
            for name, values in (("adam", CLOSE), ("adagrad", HIGH), ("sgd_nesterov", CLOSE2))
        ]  # fmt: skip
        target = TargetData("T", "ordering", ADAM_MNIST, "training cost", "train", True, True)
        return judge(target, Context(load_policy(), experiments, [target], None))

    assert judged(0.0).outcome is Outcome.CONFIRMED
    assert "several logged metrics" in judged(0.01).reason


def test_a_missing_run_or_a_second_difference_leaves_the_claim_undecided() -> None:
    missing = _judge(CLOSE, HIGH, [])
    assert missing.outcome is Outcome.UNDETERMINED and "no comparable run" in missing.reason
    single = _judge(CLOSE, HIGH, CLOSE2[:1])
    assert single.outcome is Outcome.UNDETERMINED and "fewer than two seeds" in single.reason
    mixed = _judge(CLOSE, HIGH, CLOSE2, extra={"adam": {"dropout": 0.5}})
    assert mixed.outcome is Outcome.UNDETERMINED and "more than one way" in mixed.reason


def test_a_trend_stated_as_a_comparison_is_judged_and_any_other_is_not() -> None:
    assert _judge(CLOSE, HIGH, CLOSE2, kind="trend").outcome is Outcome.CONFIRMED
    other = _judge(CLOSE, HIGH, CLOSE2, "The cost falls as training goes on", kind="trend")
    assert other.outcome is Outcome.UNDETERMINED and "not read whole" in other.reason


def test_contradicting_is_stricter_with_more_parts() -> None:
    """One true claim of three parts must not fail three times as often as a simple one."""
    from app.compare.verdicts import _relation

    policy = load_policy()
    family = policy.by_name("loss")
    values = {"a": [1.00, 1.04, 1.08], "b": [0.95, 0.97, 0.99]}
    one, found = _relation(Relation("a", "b", "better"), values, family, False, policy, 1)
    three, _ = _relation(Relation("a", "b", "better"), values, family, False, policy, 3)
    assert 0.05 / 3 < found["p_claimed"] <= 0.05
    assert one is Outcome.CONTRADICTED and three is Outcome.UNDETERMINED
