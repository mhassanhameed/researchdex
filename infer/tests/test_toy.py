"""Stage 5 DoD: the toy analytic-posterior tests (EVALUATION_PLAN v1.2 item 1).

Gaussian linear model: theta ~ U(box), each of G observations in channel j is theta_j + N(0, s^2).
Inside a wide box the posterior is N(mean of channel j, s^2 / G), so the estimated posterior
can be checked against the exact one; SBC must pass on held-out simulations.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from rdx_infer.diagnostics import sbc
from rdx_infer.npe import ParamSpec, Problem, train, truncated_proposal

S, G, BOX = 0.3, 8, 3.0


def _simulate(theta: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    return theta[:, :, None] + rng.normal(0.0, S, size=(len(theta), theta.shape[1], G))


@pytest.fixture(scope="module")
def gaussian() -> tuple[Problem, object, np.random.Generator]:
    problem = Problem(
        [ParamSpec("a", "continuous", -BOX, BOX), ParamSpec("b", "continuous", -BOX, BOX)],
        seed=1,
    )
    rng = np.random.default_rng(1)
    theta = problem.sample_prior(3000, rng)
    return problem, train(problem, theta, _simulate(theta, rng)), rng


def test_the_posterior_matches_the_analytic_gaussian(gaussian) -> None:  # type: ignore[no-untyped-def]
    _, posterior, rng = gaussian
    exact_sd = S / np.sqrt(G)
    for truth in ([0.5, -1.0], [-2.0, 1.5], [0.0, 0.0]):
        x_o = _simulate(np.array([truth]), rng)[0]
        samples, leaked = posterior.sample(x_o, 4000, rng)
        mean, sd = samples.mean(axis=0), samples.std(axis=0)
        np.testing.assert_allclose(mean, x_o.mean(axis=1), atol=0.06)
        np.testing.assert_allclose(sd, exact_sd, rtol=0.3)
        assert leaked < 0.05


def test_sbc_passes_on_held_out_simulations(gaussian) -> None:  # type: ignore[no-untyped-def]
    problem, posterior, rng = gaussian
    theta = problem.sample_prior(200, rng)
    report = sbc(posterior, theta, _simulate(theta, rng), rng, samples=100)
    assert report["passed"], report


def test_a_wrong_posterior_fails_sbc() -> None:
    """The check has teeth: a posterior trained with the wrong noise level is overconfident."""
    problem = Problem([ParamSpec("a", "continuous", -BOX, BOX)], seed=2)
    rng = np.random.default_rng(2)
    theta = problem.sample_prior(2000, rng)
    x = theta[:, :, None] + rng.normal(0.0, S / 4, size=(len(theta), 1, G))  # too little noise
    posterior = train(problem, theta, x)
    held = problem.sample_prior(200, rng)
    report = sbc(posterior, held, _simulate(held, rng), rng)
    assert not report["passed"]


def test_truncated_proposal_covers_the_posterior_and_is_concentrated(gaussian) -> None:  # type: ignore[no-untyped-def]
    """TSNPE needs the region to contain the posterior; being wider only costs efficiency."""
    _, posterior, rng = gaussian
    x_o = _simulate(np.array([[1.0, -1.0]]), rng)[0]
    proposal, info = truncated_proposal(posterior, x_o, 300, rng)
    assert (
        proposal.shape == (300, 2) and 0 < info["acceptance"] < 0.2
    )  # >= 5x tighter than the prior
    samples, _ = posterior.sample(x_o, 5000, rng)
    inside = posterior.log_prob(samples, x_o) >= info["threshold"]
    assert inside.mean() >= 0.999
    # and the exact posterior's 1 - 1e-4 region (radius 4.3 sd) is inside the proposal's hull
    centre = x_o.mean(axis=1)
    far = np.abs(proposal - centre).max(axis=0)
    assert np.all(far > 4.3 * S / np.sqrt(G))


def test_a_categorical_unknown_is_recovered() -> None:
    """Mixed NPE: category c shifts the mean; p(c | x) must point at the true category."""
    problem = Problem(
        [
            ParamSpec("c", "categorical", categories=("u", "v", "w")),
            ParamSpec("a", "continuous", -1, 1),
        ],
        seed=3,
    )
    rng = np.random.default_rng(3)
    theta = problem.sample_prior(3000, rng)
    shift = np.array([-2.0, 0.0, 2.0])[theta[:, 0].astype(int)]
    x = np.stack(
        [
            shift[:, None] + rng.normal(0, S, (len(theta), G)),
            theta[:, 1:2] + rng.normal(0, S, (len(theta), G)),
        ],
        axis=1,
    )
    posterior = train(problem, theta, x)
    x_o = np.stack([2.0 + rng.normal(0, S, G), 0.4 + rng.normal(0, S, G)])
    probs = posterior.category_probabilities(x_o)
    assert probs is not None and int(np.argmax(probs)) == 2 and probs[2] > 0.9
    samples, _ = posterior.sample(x_o, 2000, rng)
    assert np.all(samples[:, 0] == 2.0) or np.mean(samples[:, 0] == 2.0) > 0.9
    assert abs(samples[:, 1].mean() - x_o[1].mean()) < 0.1


def test_the_command_line_reads_a_job_and_prints_one_result(tmp_path: Path) -> None:
    problem = Problem([ParamSpec("a", "continuous", -BOX, BOX)], seed=4)
    rng = np.random.default_rng(4)
    theta = problem.sample_prior(400, rng)
    x = _simulate(theta, rng)
    job = {
        "seed": 4,
        "params": [{"name": "a", "kind": "continuous", "low": -BOX, "high": BOX}],
        "theta": theta.tolist(),
        "x": x.tolist(),
        "x_o": x[0].tolist(),
        "sigma": None,
        "tasks": {"posterior_samples": 500, "predictive": 20, "truncate": {"n": 50}},
    }
    path = tmp_path / "job.json"
    path.write_text(json.dumps(job))
    main = Path(__file__).parents[1] / "src" / "rdx_infer" / "main.py"
    done = subprocess.run(  # noqa: S603  (our own script, in a test)
        [sys.executable, "-I", str(main), str(path)], capture_output=True, timeout=600, check=False
    )
    assert done.returncode == 0, done.stdout[-500:] + done.stderr[-500:]
    result = json.loads(done.stdout)
    assert len(result["posterior"]["samples"]) == 500 and len(result["predictive"]) == 20
    assert len(result["truncated"]["theta"]) == 50
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({**job, "theta": [[float("nan")]] * 400}).replace("NaN", "null"))
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(main), str(bad)], capture_output=True, timeout=60, check=False
    )
    assert done.returncode == 3 and "error" in json.loads(done.stdout)
