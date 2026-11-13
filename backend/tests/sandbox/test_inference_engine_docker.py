"""The NPE engine in a real Docker sandbox (security audit L6): a result, and errors as errors.

Isolation (no network, read-only root, uid 65534, limits) comes from LocalDockerBackend, which the
sandbox security suite covers for fixed commands too."""

from __future__ import annotations

import numpy as np
import pytest

from app.compute.inference_engine import DockerEngine, EngineError
from app.contracts.execution import ComputeBackendName
from app.core.config import Environment, Settings

pytestmark = pytest.mark.sandbox


def _settings() -> Settings:
    return Settings(
        app_env=Environment.TEST, compute_backend=ComputeBackendName.DOCKER, _env_file=None
    )


def _job(n: int = 200) -> dict[str, object]:
    rng = np.random.default_rng(0)
    theta = rng.uniform(-3, 3, (n, 1))
    x = theta[:, :, None] + rng.normal(0, 0.3, (n, 1, 8))
    return {
        "seed": 0,
        "params": [{"name": "a", "kind": "continuous", "low": -3, "high": 3}],
        "theta": theta.tolist(),
        "x": x.tolist(),
        "x_o": x[0].tolist(),
        "sigma": None,
        "tasks": {"posterior_samples": 200, "predictive": 5},
    }


async def test_the_engine_returns_a_posterior_from_its_sandbox() -> None:
    result = await DockerEngine(_settings()).run(_job())
    assert len(result.posterior.samples) == 200 and len(result.predictive or []) == 5


async def test_a_bad_job_is_an_engine_error_not_a_crash() -> None:
    bad = _job()
    bad["theta"] = [[1.0]] * 3  # too few rows
    with pytest.raises(EngineError):
        await DockerEngine(_settings()).run(bad)
