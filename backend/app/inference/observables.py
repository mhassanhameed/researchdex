"""Calibration observables (EVALUATION_PLAN v1.2 item 4, blueprint §12.3 step 4).

A channel is one digitised calibration series paired with one experiment's metric. The paper's
series and every simulated point are put on the same 64-point grid over the series' x range:
loss-like values are log-transformed, proportions logit-transformed (on the 0-1 scale),
anything else is left as is (the engine standardises features). Simulated seeds are averaged
first, because the paper's curves are averages over its seeds. The digitisation sigma is carried to
the transformed scale (delta method) so the engine can add it as noise in training.

Only calibration targets ever reach this module; it never sees a validation target.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, Literal

import numpy as np

from app.compare.mapping import (
    ExperimentData,
    FigureLine,
    RunData,
    Series,
    TargetData,
    choose_experiments,
    choose_metric,
    named_experiments,
)
from app.compare.policy import Policy

GRID: Final = 64
_EPS: Final = 1e-6

type Transform = Literal["log", "logit", "identity"]


@dataclass(frozen=True)
class Channel:
    target_id: str
    label: str | None
    experiment: str
    metric: tuple[str, str]  # (name, split) of the run metric
    xs: tuple[float, ...]  # the paper's series, sorted by x
    ys: tuple[float, ...]
    sigma: tuple[float, ...]
    transform: Transform
    percent: bool  # the paper prints this proportion in percent

    @property
    def grid(self) -> np.ndarray:
        return np.linspace(self.xs[0], self.xs[-1], GRID)


def _transform(values: np.ndarray, transform: Transform, percent: bool) -> np.ndarray:
    if transform == "log":
        return np.asarray(np.log(np.maximum(values, _EPS)))
    if transform == "logit":
        p = np.clip(values / (100.0 if percent else 1.0), _EPS, 1 - _EPS)
        return np.log(p / (1 - p))
    return values


def _derivative(values: np.ndarray, transform: Transform, percent: bool) -> np.ndarray:
    """d transform / d value, for carrying sigma to the transformed scale."""
    if transform == "log":
        return np.asarray(1.0 / np.maximum(values, _EPS))
    if transform == "logit":
        scale = 100.0 if percent else 1.0
        p = np.clip(values / scale, _EPS, 1 - _EPS)
        return 1.0 / (p * (1 - p) * scale)
    return np.ones_like(values)


def paper_values(channel: Channel) -> tuple[np.ndarray, np.ndarray]:
    """(x_o, sigma) of one channel on the grid, transformed."""
    xs, ys, sig = (np.asarray(v, dtype=float) for v in (channel.xs, channel.ys, channel.sigma))
    grid = channel.grid
    raw = np.interp(grid, xs, ys)
    raw_sigma = np.interp(grid, xs, sig) if sig.size == xs.size else np.zeros_like(grid)
    observed = _transform(raw, channel.transform, channel.percent)
    sigma = np.abs(_derivative(raw, channel.transform, channel.percent)) * raw_sigma
    return observed, sigma


def simulated_values(channel: Channel, seeds: Sequence[Series]) -> np.ndarray | None:
    """One point's channel: the seed-averaged run series on the grid, transformed, or None."""
    usable = [s for s in seeds if len(s.steps) >= 2 and all(map(math.isfinite, s.values))]
    if not usable:
        return None
    # Epochs counted from 0 by the run and from 1 by the figure: shift by one (as the verdicts do).
    shift = 0.0
    if all(min(s.steps) == 0 for s in usable) and channel.xs[0] >= 1:
        last = max(max(s.steps) for s in usable)
        if abs((last + 1) - channel.xs[-1]) <= 0.5:
            shift = 1.0
    grid = channel.grid
    stacked = []
    for s in usable:
        order = np.argsort(s.steps)
        steps = np.asarray(s.steps, dtype=float)[order] + shift
        values = np.asarray(s.values, dtype=float)[order]
        values = _to_paper_scale(values, channel)
        stacked.append(np.interp(grid, steps, values))
    mean = np.mean(np.vstack(stacked), axis=0)
    return _transform(mean, channel.transform, channel.percent)


def _to_paper_scale(values: np.ndarray, channel: Channel) -> np.ndarray:
    if channel.transform != "logit":
        return values
    run_percent = float(np.nanmax(np.abs(values))) > 1.5
    if run_percent and not channel.percent:
        return values / 100.0
    if not run_percent and channel.percent:
        return values * 100.0
    return values


def build_channels(
    targets: Sequence[TargetData],
    experiments: Sequence[ExperimentData],
    available: Sequence[tuple[str, str]],
    policy: Policy,
) -> tuple[list[Channel], list[str]]:
    """Channels for calibration targets (and the reasons any series was left out).

    `available` is the (metric, split) pairs a simulation logged; `experiments` carry no runs.
    """
    channels: list[Channel] = []
    notes: list[str] = []
    for target in targets:
        if target.kind != "curve" or not target.lines:
            notes.append(f"{target.description}: no digitised series to observe")
            continue
        pairs = _pairs(target, experiments)
        if not pairs:
            notes.append(f"{target.description}: no series names an experiment")
            continue
        target_choice = choose_metric(target, available)
        for line, key in pairs:
            # A figure whose series are different quantities of one run (S, I and R) names each
            # quantity in its series label, not in the target's metric (EVALUATION_PLAN v1.4).
            choice = target_choice
            metric_text = target.metric
            if choice.name is None and line.label:
                choice = choose_metric(replace(target, metric=line.label), available)
                metric_text = line.label
            if choice.name is None:
                notes.append(f"{target.description} ({line.label or 'series'}): {choice.reason}")
                continue
            family, _ = policy.family(metric_text)
            transform: Transform = (
                "log" if family.name == "loss" else "logit" if family.proportion else "identity"
            )
            order = np.argsort(line.xs)
            xs = tuple(float(line.xs[i]) for i in order)
            ys = tuple(float(line.ys[i]) for i in order)
            sigma = (
                tuple(float(line.sigma[i]) for i in order)
                if len(line.sigma) == len(line.xs)
                else tuple(0.0 for _ in order)
            )
            if len(xs) < 2 or xs[-1] <= xs[0]:
                notes.append(f"{target.description}: a series has fewer than two x values")
                continue
            percent = transform == "logit" and max(abs(y) for y in ys) > 1.5
            channels.append(
                Channel(
                    target_id=target.id,
                    label=line.label,
                    experiment=key,
                    metric=(choice.name, choice.split or ""),
                    xs=xs,
                    ys=ys,
                    sigma=sigma,
                    transform=transform,
                    percent=percent,
                )
            )
    return channels, notes


def _pairs(
    target: TargetData, experiments: Sequence[ExperimentData]
) -> list[tuple[FigureLine, str]]:
    lines = list(target.lines)
    if len(lines) == 1:
        picked = choose_experiments(target, experiments)
        if picked.keys:
            return [(lines[0], picked.keys[0])]
        if len(experiments) == 1:
            return [(lines[0], experiments[0].key)]
        return []
    pairs = []
    for line in lines:
        named = named_experiments(line.label or "", experiments)
        if len(named) == 1:
            pairs.append((line, named[0]))
        elif len(experiments) == 1:
            pairs.append((line, experiments[0].key))  # one experiment logs several series
    return pairs


def observed(channels: Sequence[Channel]) -> tuple[np.ndarray, np.ndarray]:
    """(x_o, sigma) with shape (channels, GRID)."""
    pairs = [paper_values(c) for c in channels]
    return np.vstack([p[0] for p in pairs]), np.vstack([p[1] for p in pairs])


def simulated(
    channels: Sequence[Channel], runs_by_experiment: Mapping[str, Sequence[RunData]]
) -> np.ndarray | None:
    """One point's observables (channels, GRID), or None when any channel has no usable run."""
    rows = []
    for channel in channels:
        seeds = [
            r.series[channel.metric]
            for r in runs_by_experiment.get(channel.experiment, ())
            if channel.metric in r.series
        ]
        row = simulated_values(channel, seeds)
        if row is None or not np.all(np.isfinite(row)):
            return None
        rows.append(row)
    return np.vstack(rows)
