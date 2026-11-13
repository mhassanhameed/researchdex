from __future__ import annotations

import math

import numpy as np

from app.compare.mapping import ExperimentData, FigureLine, RunData, Series, TargetData
from app.compare.policy import load_policy
from app.inference.observables import GRID, build_channels, observed, simulated

EPOCHS = tuple(float(e) for e in range(1, 41))


def _loss(width: int) -> tuple[float, ...]:
    return tuple(2.0 * math.exp(-0.1 * e * width / 32) for e in EPOCHS)


def _target(kind: str = "curve", metric: str = "training loss") -> TargetData:
    lines = tuple(
        FigureLine(f"{w} hidden units", EPOCHS, _loss(w), tuple(0.01 for _ in EPOCHS))
        for w in (32, 64)
    )
    return TargetData(
        id="t-loss", kind=kind, description="Training loss per epoch", metric=metric,
        split="train", primary=False, testable=True, lines=lines,
    )  # fmt: skip


EXPERIMENTS = [
    ExperimentData("mlp_h32", {"hidden_units": 32}, frozenset(), ()),
    ExperimentData("mlp_h64", {"hidden_units": 64}, frozenset(), ()),
]
AVAILABLE = [("loss", "train"), ("test_accuracy", "test"), ("final_test_accuracy", "test")]


def _run(width: int, seed: int, scale: float = 1.0) -> RunData:
    steps = tuple(float(e) for e in range(40))  # the run counts epochs from 0
    values = tuple(v * scale for v in _loss(width))
    return RunData(f"r{width}{seed}", seed, {("loss", "train"): Series(steps, values)})


def test_channels_pair_each_series_with_its_experiment_and_metric() -> None:
    channels, notes = build_channels([_target()], EXPERIMENTS, AVAILABLE, load_policy())
    assert notes == []
    assert [(c.experiment, c.metric, c.transform) for c in channels] == [
        ("mlp_h32", ("loss", "train"), "log"),
        ("mlp_h64", ("loss", "train"), "log"),
    ]


def test_a_faithful_simulation_reproduces_the_observation_on_the_grid() -> None:
    channels, _ = build_channels([_target()], EXPERIMENTS, AVAILABLE, load_policy())
    x_o, sigma = observed(channels)
    assert x_o.shape == (2, GRID) and sigma.shape == (2, GRID)
    runs = {"mlp_h32": [_run(32, 0)], "mlp_h64": [_run(64, 0)]}
    x = simulated(channels, runs)
    assert x is not None
    np.testing.assert_allclose(x, x_o, atol=1e-9)  # epochs from 0 are shifted onto 1..40
    # sigma carried to the log scale: 0.01 / value
    assert math.isclose(sigma[0, -1], 0.01 / _loss(32)[-1], rel_tol=1e-9)


def test_seeds_are_averaged_before_the_transform() -> None:
    channels, _ = build_channels([_target()], EXPERIMENTS, AVAILABLE, load_policy())
    runs = {
        "mlp_h32": [_run(32, 0, 0.5), _run(32, 1, 1.5)],
        "mlp_h64": [_run(64, 0, 1.0)],
    }
    x = simulated(channels, runs)
    x_o, _ = observed(channels)
    assert x is not None
    np.testing.assert_allclose(x[0], x_o[0], atol=1e-9)


def test_a_point_with_a_missing_or_nonfinite_channel_is_unusable() -> None:
    channels, _ = build_channels([_target()], EXPERIMENTS, AVAILABLE, load_policy())
    assert simulated(channels, {"mlp_h32": [_run(32, 0)]}) is None
    broken = RunData("x", 0, {("loss", "train"): Series((0.0, 1.0), (math.nan, 1.0))})
    assert simulated(channels, {"mlp_h32": [broken], "mlp_h64": [_run(64, 0)]}) is None


def test_accuracy_in_percent_is_compared_on_the_fraction_scale() -> None:
    line = FigureLine(None, EPOCHS, tuple(0.5 + e / 100 for e in EPOCHS), ())
    target = TargetData(
        id="t-acc", kind="curve", description="Test accuracy", metric="test accuracy",
        split="test", primary=False, testable=True, lines=(line,),
    )  # fmt: skip
    one = [ExperimentData("only", {}, frozenset(), ())]
    channels, _ = build_channels([target], one, AVAILABLE, load_policy())
    assert channels[0].transform == "logit" and not channels[0].percent
    steps = tuple(float(e) for e in range(40))
    run = RunData("r", 0, {channels[0].metric: Series(steps, tuple(100 * y for y in line.ys))})
    x = simulated(channels, {"only": [run]})
    x_o, _ = observed(channels)
    assert x is not None
    np.testing.assert_allclose(x, x_o, atol=1e-9)


def test_a_curve_without_digitised_series_gives_no_channel() -> None:
    bare = TargetData(
        id="t", kind="curve", description="cost", metric="training cost", split="train",
        primary=True, testable=True, lines=(),
    )  # fmt: skip
    channels, notes = build_channels([bare], EXPERIMENTS, AVAILABLE, load_policy())
    assert channels == [] and "no digitised series" in notes[0]


def test_a_figure_of_several_quantities_is_matched_per_series_label() -> None:
    """Regression (CC2 dry run): Figure 1 shows S, I and R of one run under one generic metric."""
    days = tuple(float(d) for d in range(0, 161, 4))
    lines = tuple(
        FigureLine(label, days, tuple(100.0 + i for i, _ in enumerate(days)), ())
        for label in ("Susceptible", "Infected", "Removed")
    )
    target = TargetData(
        id="sir", kind="curve", description="S, I, R trajectories", split="",
        metric="individuals per compartment", primary=False, testable=True, lines=lines,
    )  # fmt: skip
    one = [ExperimentData("sir_single", {}, frozenset(), ())]
    available = [("susceptible", "train"), ("infected", "train"), ("recovered", "train")]
    channels, notes = build_channels([target], one, available, load_policy())
    assert notes == []
    assert [c.metric[0] for c in channels] == ["susceptible", "infected", "recovered"]
