"""Entry point in the sandbox: `python -I main.py job.json` prints one JSON result on stdout.

The job is written by trusted ResearchDex code; it holds numbers only (theta, observables, the
observation and its sigma, and which tasks to run). Nothing here touches the network or reads
anything but the job file. Errors are printed as {"error": ...} with exit code 3; the error
names the task that failed ("training", "posterior at the observation", "truncation", "sbc",
"predictive draws") so a failure is never reported without where it happened.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the copied package root

from rdx_infer.diagnostics import sbc
from rdx_infer.npe import ParamSpec, Problem, train, truncated_proposal

MAX_POINTS = 5000


class TaskError(Exception):
    def __init__(self, task: str, error: Exception) -> None:
        super().__init__(f"{task}: {type(error).__name__}: {error}")


def _task[T](name: str, action: Callable[[], T]) -> T:
    try:
        return action()
    except Exception as error:
        raise TaskError(name, error) from error


def _array(data: Any, ndim: int, name: str) -> np.ndarray:
    array = np.asarray(data, dtype=float)
    if array.ndim != ndim or not np.all(np.isfinite(array)):
        raise ValueError(f"{name} must be a finite {ndim}-d array")
    return array


def run(job: dict[str, Any]) -> dict[str, Any]:
    params = [
        ParamSpec(
            name=str(p["name"]),
            kind=str(p["kind"]),
            low=float(p.get("low", 0.0)),
            high=float(p.get("high", 1.0)),
            categories=tuple(str(c) for c in p.get("categories", [])),
        )
        for p in job["params"]
    ]
    problem = Problem(params=params, seed=int(job.get("seed", 0)))
    theta = _array(job["theta"], 2, "theta")
    x = _array(job["x"], 3, "x")
    if len(theta) > MAX_POINTS or len(theta) != len(x) or len(theta) < 20:
        raise ValueError("theta and x need between 20 and 5000 matching rows")
    x_o = _array(job["x_o"], 2, "x_o")
    sigma = _array(job["sigma"], 2, "sigma") if job.get("sigma") is not None else None
    tasks = job.get("tasks", {})
    rng = np.random.default_rng(problem.seed)
    posterior = _task("training", lambda: train(problem, theta, x, sigma))
    result: dict[str, Any] = {"training": posterior.history}
    n_samples = int(tasks.get("posterior_samples", 2000))
    samples, leaked = _task(
        "posterior at the observation", lambda: posterior.sample(x_o, n_samples, rng)
    )
    result["posterior"] = {"samples": samples.tolist(), "leakage": leaked}
    probs = posterior.category_probabilities(x_o)
    if probs is not None:
        result["posterior"]["category_probabilities"] = probs.tolist()
    if tasks.get("truncate"):
        spec = tasks["truncate"]
        proposal, info = _task(
            "truncation",
            lambda: truncated_proposal(
                posterior, x_o, int(spec["n"]), rng, epsilon=float(spec.get("epsilon", 1e-4))
            ),
        )
        result["truncated"] = {"theta": proposal.tolist(), **info}
    if tasks.get("sbc"):
        spec = tasks["sbc"]
        held_theta = _array(spec["theta"], 2, "sbc theta")
        held_x = _array(spec["x"], 3, "sbc x")
        result["sbc"] = _task(
            "sbc",
            lambda: sbc(posterior, held_theta, held_x, rng, samples=int(spec.get("samples", 100))),
        )
    if tasks.get("predictive"):
        draws, _ = _task(
            "predictive draws", lambda: posterior.sample(x_o, int(tasks["predictive"]), rng)
        )
        result["predictive"] = draws.tolist()
    return result


def main(argv: list[str]) -> int:
    try:
        job = json.loads(Path(argv[1]).read_text())
        result = run(job)
    except TaskError as error:
        sys.stdout.write(json.dumps({"error": str(error)[:500]}))
        return 3
    except Exception as error:
        sys.stdout.write(json.dumps({"error": f"{type(error).__name__}: {str(error)[:500]}"}))
        return 3
    sys.stdout.write(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
