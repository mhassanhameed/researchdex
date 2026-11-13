"""Simulation-based calibration on held-out simulations (EVALUATION_PLAN v1.2 item 7).

For each held-out (theta_i, x_i): draw L posterior samples given x_i; the rank of theta_i among
them must be uniform, and the central 50%/90% intervals must cover theta_i about 50%/90% of the
time. Only continuous unknowns are ranked; a categorical unknown reports how often its true
category is the most probable one.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import stats

from rdx_infer.npe import Posterior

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
    for i in range(len(theta)):
        draws, _ = posterior.sample(x[i], samples, rng)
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
    per_param = []
    passed = True
    for j, index in enumerate(cont):
        # Ranks are 0..samples; jitter-free KS against the discrete uniform's continuous limit.
        u = (ranks[:, j] + rng.uniform(size=len(theta))) / (samples + 1)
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
        "samples": samples,
        "parameters": per_param,
        "passed": passed,
        "thresholds": {"ks_p_min": KS_P_MIN, "coverage90": list(COVERAGE_90)},
    }
    if hits:
        out["categorical_accuracy"] = float(np.mean(hits))
    return out
