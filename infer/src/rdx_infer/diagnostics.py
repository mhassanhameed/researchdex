"""Simulation-based calibration on held-out simulations (EVALUATION_PLAN v1.2 item 7).

For each held-out (theta_i, x_i): draw L posterior samples given x_i; the rank of theta_i among
them must be uniform, and the central 50%/90% intervals must cover theta_i about 50%/90% of the
time. Only continuous unknowns are ranked; a categorical unknown reports how often its true
category is the most probable one.

A held-out simulation whose posterior cannot be sampled inside the prior box has no rank. It is
counted (`unsampled`) and SBC then fails: calibration was not shown on the whole held-out set.
This can only disqualify a posterior, never accept one (ADR 0006).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import stats

from rdx_infer.npe import Posterior, SamplingError

KS_P_MIN = 0.01
COVERAGE_90 = (0.80, 0.97)


def sbc(
    posterior: Posterior,
    theta: np.ndarray,
    x: np.ndarray,
    rng: np.random.Generator,
    *,
    samples: int = 100,
) -> dict[str, Any]:
    problem = posterior.problem
    cont = problem.continuous
    ranks = np.zeros((len(theta), len(cont)), dtype=int)
    cover50 = np.zeros((len(theta), len(cont)), dtype=bool)
    cover90 = np.zeros((len(theta), len(cont)), dtype=bool)
    hits = []
    sampled = np.ones(len(theta), dtype=bool)
    for i in range(len(theta)):
        try:
            draws, _ = posterior.sample(x[i], samples, rng)
        except SamplingError:
            sampled[i] = False
            continue
        for j, index in enumerate(cont):
            column = draws[:, index]
            ranks[i, j] = int(np.sum(column < theta[i, index]))
            lo50, hi50, lo90, hi90 = np.quantile(column, [0.25, 0.75, 0.05, 0.95])
            cover50[i, j] = lo50 <= theta[i, index] <= hi50
            cover90[i, j] = lo90 <= theta[i, index] <= hi90
        if problem.categorical is not None:
            probs = posterior.category_probabilities(x[i])
            if probs is not None:
                hits.append(int(np.argmax(probs)) == int(theta[i, problem.categorical]))
    unsampled = int((~sampled).sum())
    ranks, cover50, cover90 = ranks[sampled], cover50[sampled], cover90[sampled]
    per_param = []
    passed = unsampled == 0 and len(ranks) > 0
    for j, index in enumerate(cont):
        if len(ranks) == 0:
            break
        # Ranks are 0..samples; jitter-free KS against the discrete uniform's continuous limit.
        u = (ranks[:, j] + rng.uniform(size=len(ranks))) / (samples + 1)
        p_value = float(stats.kstest(u, "uniform").pvalue)
        c90 = float(cover90[:, j].mean())
        ok = p_value >= KS_P_MIN and COVERAGE_90[0] <= c90 <= COVERAGE_90[1]
        passed = passed and ok
        per_param.append(
            {
                "name": problem.params[index].name,
                "ks_p": p_value,
                "coverage50": float(cover50[:, j].mean()),
                "coverage90": c90,
                "passed": ok,
                "rank_histogram": np.histogram(ranks[:, j], bins=10, range=(0, samples + 1))[0]
                .astype(int)
                .tolist(),
            }
        )
    out: dict[str, Any] = {
        "n": len(theta),
        "unsampled": unsampled,
        "samples": samples,
        "parameters": per_param,
        "passed": passed,
        "thresholds": {"ks_p_min": KS_P_MIN, "coverage90": list(COVERAGE_90)},
    }
    if unsampled:
        out["reason"] = (
            f"{unsampled} of {len(theta)} held-out simulations have no posterior mass inside the "
            "prior box, so they could not be ranked"
        )
    if hits:
        out["categorical_accuracy"] = float(np.mean(hits))
    return out


DISCREPANCY_ALPHA = 0.01  # EVALUATION_PLAN v2
EMULATOR_K = 5


def _emulator(problem: Any, theta: np.ndarray, x: np.ndarray) -> Any:
    """k-nearest-neighbour mean of the training simulations, in the standardised box."""
    lows, highs = problem.lows_highs()
    cont = problem.continuous
    span = np.where(highs > lows, highs - lows, 1.0)
    keys = (theta[:, cont] - lows) / span if cont else np.zeros((len(theta), 0))
    cat = problem.categorical

    def predict(points: np.ndarray) -> np.ndarray:
        query = (points[:, cont] - lows) / span if cont else np.zeros((len(points), 0))
        distance = ((query[:, None, :] - keys[None, :, :]) ** 2).sum(axis=2)
        if cat is not None:  # another category is never a neighbour
            distance = distance + 1e6 * (points[:, None, cat] != theta[None, :, cat])
        nearest = np.argsort(distance, axis=1)[:, :EMULATOR_K]
        return np.asarray(x[nearest].mean(axis=1))

    return predict


def discrepancy(
    posterior: Posterior,
    theta: np.ndarray,
    x: np.ndarray,
    sigma: np.ndarray | None,
    x_o: np.ndarray,
    held_x: np.ndarray,
    rng: np.random.Generator,
    *,
    samples: int = 50,
) -> dict[str, Any]:
    """The v2 misspecification test: is x_o farther from what the model produces at its own
    posterior than the held-out simulations are from theirs? (EVALUATION_PLAN v2.)

    D(x) = median over posterior samples of the RMS standardised difference between x and the
    emulator's prediction there. p = (1 + #{held-out D >= D(x_o)}) / (1 + n). Misspecified iff
    p < DISCREPANCY_ALPHA. A held-out simulation that cannot be sampled is left out (counted)."""
    emulate = _emulator(posterior.problem, theta, x)
    noise = np.zeros_like(x[0]) if sigma is None else np.asarray(sigma, dtype=float)
    scale = x.std(axis=0) + noise + 1e-9

    def distance(observation: np.ndarray) -> float:
        draws, _ = posterior.sample(observation, samples, rng)
        predicted = emulate(draws)
        rms = np.sqrt((((predicted - observation[None]) / scale[None]) ** 2).mean(axis=(1, 2)))
        return float(np.median(rms))

    observed = distance(x_o)
    held: list[float] = []
    skipped = 0
    for row in held_x:
        try:
            held.append(distance(row))
        except SamplingError:
            skipped += 1
    reference = np.asarray(held)
    p_value = float((1 + np.sum(reference >= observed)) / (1 + len(reference)))
    return {
        "d_observed": observed,
        "d_held_out": {
            "n": len(held),
            "median": float(np.median(reference)) if held else None,
            "q95": float(np.quantile(reference, 0.95)) if held else None,
            "q99": float(np.quantile(reference, 0.99)) if held else None,
        },
        "unsampled": skipped,
        "p_value": p_value,
        "alpha": DISCREPANCY_ALPHA,
        "misspecified": bool(held) and p_value < DISCREPANCY_ALPHA,
    }
