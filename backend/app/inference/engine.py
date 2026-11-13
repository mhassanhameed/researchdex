"""The inference engine as the INFERRING step sees it (Stage 5).

Real jobs run in a sandbox started by `app.compute.inference_engine`; tests use `FakeEngine`.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from app.compute.inference_engine import (
    DockerEngine,
    Engine,
    EngineError,
    EngineResult,
    ModalEngine,
)
from app.core.config import Settings

__all__ = ["Engine", "EngineError", "EngineResult", "FakeEngine", "build_engine"]


class FakeEngine:
    """For tests: nearest-neighbour rejection in place of NPE. Never used for a real result.

    The posterior is the theta of the 10% of simulations whose x is closest to x_o, jittered.
    `sbc_passes` lets a test force an SBC failure.
    """

    def __init__(self, *, sbc_passes: bool = True) -> None:
        self.sbc_passes = sbc_passes
        self.jobs: list[dict[str, Any]] = []

    async def run(self, job: dict[str, Any]) -> EngineResult:
        self.jobs.append(job)
        rng = np.random.default_rng(int(job.get("seed", 0)))
        theta = np.asarray(job["theta"], dtype=float)
        x = np.asarray(job["x"], dtype=float)
        x_o = np.asarray(job["x_o"], dtype=float)
        distance = np.sqrt(((x - x_o[None]) ** 2).reshape(len(x), -1).mean(axis=1))
        nearest = theta[np.argsort(distance)[: max(5, len(theta) // 10)]]
        tasks = job.get("tasks", {})
        n = int(tasks.get("posterior_samples", 1000))
        picks = nearest[rng.integers(len(nearest), size=n)].copy()
        continuous = [i for i, p in enumerate(job["params"]) if p["kind"] == "continuous"]
        if continuous:
            spread = np.std(nearest[:, continuous], axis=0) * 0.2 + 1e-6
            picks[:, continuous] += rng.normal(0, spread, size=(n, len(continuous)))
            lows = np.array([job["params"][i]["low"] for i in continuous])
            highs = np.array([job["params"][i]["high"] for i in continuous])
            picks[:, continuous] = np.clip(picks[:, continuous], lows, highs)
        out: dict[str, Any] = {
            "training": {"fake": True, "n_train": len(theta)},
            "posterior": {"samples": picks.tolist(), "leakage": 0.0},
        }
        categorical = [i for i, p in enumerate(job["params"]) if p["kind"] == "categorical"]
        if categorical:
            count = len(job["params"][categorical[0]]["categories"])
            hist = np.bincount(picks[:, categorical[0]].astype(int), minlength=count)
            out["posterior"]["category_probabilities"] = (hist / hist.sum()).tolist()
        if tasks.get("truncate"):
            m = int(tasks["truncate"]["n"])
            out["truncated"] = {
                "theta": nearest[rng.integers(len(nearest), size=m)].tolist(),
                "threshold": 0.0,
                "acceptance": 0.1,
            }
        if tasks.get("sbc"):
            out["sbc"] = {
                "n": len(tasks["sbc"]["theta"]),
                "samples": 100,
                "passed": self.sbc_passes,
                "parameters": [
                    {
                        "name": job["params"][i]["name"],
                        "ks_p": 0.5 if self.sbc_passes else 0.0,
                        "coverage90": 0.9,
                        "coverage50": 0.5,
                        "passed": self.sbc_passes,
                    }
                    for i in continuous
                ],
            }
        if tasks.get("predictive"):
            out["predictive"] = picks[: int(tasks["predictive"])].tolist()
        return EngineResult.model_validate(out)


def build_engine(settings: Settings) -> Engine:
    backend = settings.resolved_compute_backend
    if backend is not None and backend.value == "modal":
        return ModalEngine(settings)
    if backend is not None and backend.value == "docker":
        return DockerEngine(settings)
    if backend is not None and backend.value == "fake":
        return FakeEngine()
    raise EngineError(f"no inference engine for the compute backend {backend}")
