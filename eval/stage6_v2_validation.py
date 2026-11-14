"""EVALUATION_PLAN v2 validation: false misspecification and detection rates on fresh cases.

`uv --directory infer run python ../eval/stage6_v2_validation.py` (local CPU, $0). Trusted
numpy/scipy simulators only; never CC2 or CC5. Per family: one amortised posterior (450 prior
simulations, 100 held out), then 25 cases with hidden values drawn from the prior (seed fixed in
the plan). Each case is decided by v1 (20 posterior draws simulated; < 80% of x_o inside the
band -> misspecified) and by v2 (SBC failure -> rejected; else the calibrated discrepancy test).
Writes eval/results/stage6/v2_validation.json.
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from scipy import stats
from scipy.integrate import solve_ivp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "infer" / "src"))

from rdx_infer.diagnostics import discrepancy, sbc
from rdx_infer.npe import ParamSpec, Problem, SamplingError, train

SEED = 2026111401
GRID = 64
N_TRAIN, N_HELD, N_CASES, DRAWS = 450, 100, 25, 20
OUT = Path(__file__).resolve().parent / "results" / "stage6" / "v2_validation.json"

Sim = Callable[[np.ndarray], np.ndarray]  # theta (natural scale) -> (channels, GRID)


def sir(theta: np.ndarray, latent: float | None = None) -> np.ndarray:
    beta, gamma = theta
    t = np.linspace(0, 160, GRID)

    def f(_: float, y: np.ndarray) -> list[float]:
        if latent is None:
            s, i, _r = y
            new = beta * s * i / 1000
            return [-new, new - gamma * i, gamma * i]
        s, e, i, _r = y
        new = beta * s * i / 1000
        return [-new, new - latent * e, latent * e - gamma * i, gamma * i]

    start = [995.0, 5.0, 0.0] if latent is None else [995.0, 0.0, 5.0, 0.0]
    y = solve_ivp(f, (0, 160), start, t_eval=t, rtol=1e-6, atol=1e-6).y
    return np.vstack([y[0], y[-2], y[-1]])


def logistic(theta: np.ndarray, gompertz: bool = False) -> np.ndarray:
    r, k = theta
    t = np.linspace(0, 60, GRID)
    n0 = 5.0
    if gompertz:
        return (k * np.exp(np.log(n0 / k) * np.exp(-r * t)))[None]
    return (k / (1 + (k / n0 - 1) * np.exp(-r * t)))[None]


def oscillator(theta: np.ndarray, delay: float = 0.0) -> np.ndarray:
    omega, zeta = theta
    t = np.linspace(0, 20, GRID) - delay
    wd = omega * np.sqrt(max(1 - zeta**2, 1e-6))
    x = np.exp(-zeta * omega * t) * np.cos(wd * t)
    return np.where(t < 0, 1.0, x)[None]


def learning_curve(theta: np.ndarray) -> np.ndarray:
    a, b = theta
    t = np.linspace(1, 100, GRID)
    return np.log(a * np.exp(-b * t) + 0.05)[None]


# name, model simulator, data simulator, priors (low, high, log?)
FAMILIES: list[tuple[str, bool, Sim, Sim, list[tuple[float, float, bool]]]] = [
    ("sir", True, sir, sir, [(0.1, 1.0, True), (0.03, 0.3, True)]),
    ("logistic", True, logistic, logistic, [(0.05, 1.0, True), (50, 500, True)]),
    ("oscillator", True, oscillator, oscillator, [(0.5, 3.0, False), (0.05, 0.5, False)]),
    ("learning_curve", True, learning_curve, learning_curve, [(0.5, 5.0, True), (0.01, 0.3, True)]),
    (
        "seir_as_sir",
        False,
        sir,
        lambda th: sir(th, latent=0.2),
        [(0.1, 1.0, True), (0.03, 0.3, True)],
    ),
    (
        "gompertz_as_logistic",
        False,
        logistic,
        lambda th: logistic(th, gompertz=True),
        [(0.05, 1.0, True), (50, 500, True)],
    ),
    (
        "delayed_oscillator",
        False,
        oscillator,
        lambda th: oscillator(th, delay=2.0),
        [(0.5, 3.0, False), (0.05, 0.5, False)],
    ),
]


def natural(z: np.ndarray, prior: list[tuple[float, float, bool]]) -> np.ndarray:
    return np.array([np.exp(v) if log else v for v, (_, _, log) in zip(z, prior, strict=True)])


def clopper_pearson(k: int, n: int) -> list[float]:
    low = 0.0 if k == 0 else float(stats.beta.ppf(0.025, k, n - k + 1))
    high = 1.0 if k == n else float(stats.beta.ppf(0.975, k + 1, n - k))
    return [round(low, 3), round(high, 3)]


def main() -> None:
    rng = np.random.default_rng(SEED)
    results = []
    for name, well, model, data, prior in FAMILIES:
        started = time.monotonic()
        params = [
            ParamSpec(
                f"p{j}",
                "continuous",
                float(np.log(lo) if log else lo),
                float(np.log(hi) if log else hi),
            )
            for j, (lo, hi, log) in enumerate(prior)
        ]
        problem = Problem(params, seed=SEED % 2**31)
        theta = problem.sample_prior(N_TRAIN + N_HELD, rng)
        x = np.stack([model(natural(z, prior)) for z in theta])
        span = x.max(axis=(0, 2)) - x.min(axis=(0, 2))
        sigma = np.broadcast_to((0.005 * span)[:, None], x.shape[1:]).copy()
        x_noisy = x + rng.normal(size=x.shape) * sigma
        tr_t, tr_x = theta[:N_TRAIN], x_noisy[:N_TRAIN]
        he_t, he_x = theta[N_TRAIN:], x_noisy[N_TRAIN:]
        posterior = train(problem, tr_t, tr_x, sigma)
        calibration = sbc(posterior, he_t, he_x, rng, samples=100)
        cases = []
        for _ in range(N_CASES):
            hidden = problem.sample_prior(1, rng)[0]
            x_o = data(natural(hidden, prior))
            x_o = x_o + rng.normal(size=x_o.shape) * sigma
            try:
                draws, _ = posterior.sample(x_o, DRAWS, rng)
            except SamplingError:
                # Not pre-registered (found while running): the engine cannot sample this x_o.
                # Neither rule flags it; it is counted and reported on its own.
                cases.append({"v1": "engine_failed", "v2": "engine_failed"})
                continue
            simulated = np.stack([model(natural(z, prior)) for z in draws])
            low = np.quantile(simulated, 0.05, axis=0) - 1.645 * sigma
            high = np.quantile(simulated, 0.95, axis=0) + 1.645 * sigma
            coverage = float(((x_o >= low) & (x_o <= high)).mean())
            test = discrepancy(posterior, tr_t, tr_x, sigma, x_o, he_x, rng)
            v2 = (
                "rejected_sbc"
                if not calibration["passed"]
                else ("misspecified" if test["misspecified"] else "not_flagged")
            )
            cases.append(
                {
                    "v1_coverage": round(coverage, 3),
                    "v1": "misspecified" if coverage < 0.8 else "not_flagged",
                    "v2_p": round(test["p_value"], 4),
                    "v2": v2,
                }
            )
        v1_flags = sum(c["v1"] == "misspecified" for c in cases)
        v2_flags = sum(c["v2"] == "misspecified" for c in cases)
        results.append(
            {
                "family": name,
                "well_specified": well,
                "sbc_passed": calibration["passed"],
                "sbc": [
                    (p["name"], round(p["ks_p"], 4), p["coverage90"])
                    for p in calibration["parameters"]
                ],
                "v1_flagged": v1_flags,
                "v2_flagged": v2_flags,
                "v2_rejected_sbc": sum(c["v2"] == "rejected_sbc" for c in cases),
            "engine_failed": sum(c["v1"] == "engine_failed" for c in cases),
                "n": len(cases),
                "seconds": round(time.monotonic() - started, 1),
                "cases": cases,
            }
        )
        print(
            name,
            "well" if well else "MIS",
            "sbc",
            calibration["passed"],
            "v1",
            v1_flags,
            "v2",
            v2_flags,
            f"{time.monotonic() - started:.0f}s",
            flush=True,
        )

    def rate(rows: list[dict], key: str) -> dict:
        k = sum(r[key] for r in rows)
        n = sum(r["n"] for r in rows)
        return {"k": k, "n": n, "rate": round(k / n, 3), "ci95": clopper_pearson(k, n)}

    well = [r for r in results if r["well_specified"]]
    mis = [r for r in results if not r["well_specified"]]
    summary = {
        "plan": "EVALUATION_PLAN v2 (pre-registered 2026-11-14)",
        "targets": {"false_misspecification_max": 0.10, "detection_min": 0.80},
        "v1": {
            "false_misspecification": rate(well, "v1_flagged"),
            "detection": rate(mis, "v1_flagged"),
        },
        "v2": {
            "false_misspecification": rate(well, "v2_flagged"),
            "detection": rate(mis, "v2_flagged"),
        },
        "families": results,
    }
    v2 = summary["v2"]
    summary["v2_meets_targets"] = (
        v2["false_misspecification"]["rate"] <= 0.10 and v2["detection"]["rate"] >= 0.80
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "families"}, indent=1))


if __name__ == "__main__":
    main()
