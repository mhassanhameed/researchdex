from __future__ import annotations

import json

import numpy as np
import pytest

from app.compute.inference_engine import (
    ENGINE_FILES,
    EngineError,
    EngineResult,
    _bundle,
    _command,
    _parse,
    engine_source,
)
from app.inference.engine import FakeEngine


def test_the_engine_files_ship_with_the_backend() -> None:
    source = engine_source()
    assert all((source / name).is_file() for name in ENGINE_FILES)


def test_a_job_is_bundled_with_the_engine_files(tmp_path) -> None:  # type: ignore[no-untyped-def]
    _bundle(tmp_path, {"seed": 1})
    assert sorted(p.name for p in (tmp_path / "rdx_infer").iterdir()) == sorted(ENGINE_FILES)
    assert json.loads((tmp_path / "job.json").read_text()) == {"seed": 1}
    assert _command()[:2] == ("python", "-I")  # isolated mode: no cwd or env on the path


@pytest.mark.parametrize(
    ("stdout", "code"),
    [(b"not json", 0), (b"[1, 2]", 0), (b'{"error": "boom"}', 3), (b'{"training": {}}', 1)],
)
def test_bad_engine_output_is_an_error_never_a_result(stdout: bytes, code: int) -> None:
    with pytest.raises(EngineError):
        _parse(stdout, code)


def test_a_result_with_nonsense_fields_is_refused() -> None:
    with pytest.raises(ValueError):
        EngineResult.model_validate(
            {"training": {}, "posterior": {"samples": [[1.0]], "leakage": 2.0}}
        )
    with pytest.raises(ValueError):
        EngineResult.model_validate(
            {"training": {}, "posterior": {"samples": [[1.0]], "leakage": 0.0}, "extra": 1}
        )


async def test_the_fake_engine_answers_every_task() -> None:
    rng = np.random.default_rng(0)
    theta = rng.uniform(-1, 1, (100, 1))
    x = theta[:, :, None] + rng.normal(0, 0.1, (100, 1, 8))
    job = {
        "seed": 0,
        "params": [{"name": "a", "kind": "continuous", "low": -1, "high": 1}],
        "theta": theta.tolist(),
        "x": x.tolist(),
        "x_o": x[0].tolist(),
        "tasks": {
            "posterior_samples": 200,
            "truncate": {"n": 30},
            "sbc": {"theta": theta[:10].tolist(), "x": x[:10].tolist()},
            "predictive": 20,
        },
    }
    result = await FakeEngine().run(job)
    samples = np.asarray(result.posterior.samples)
    assert samples.shape == (200, 1) and abs(samples.mean() - theta[0, 0]) < 0.3
    assert result.truncated is not None and len(result.truncated.theta) == 30
    assert result.sbc is not None and result.sbc["passed"]
    assert result.predictive is not None and len(result.predictive) == 20
    failing = await FakeEngine(sbc_passes=False).run(job)
    assert failing.sbc is not None and not failing.sbc["passed"]


def test_a_forged_sim_name_is_not_parsed() -> None:
    """Security audit M3: only sim/<digits>/<digits>/<metric> is read, and only for the run's
    own (point, seed) items (checked in the bank)."""
    from app.inference.service import _SIM_NAME

    assert _SIM_NAME.fullmatch("sim/12/100036/loss") is not None
    for forged in ("sim/x/0/loss", "sim/1/-2/loss", "sim/1/2", "simulate/1/2/loss"):
        assert _SIM_NAME.fullmatch(forged) is None


def test_an_unknown_backend_never_gets_the_fake_engine() -> None:
    """Security audit L3: a misconfigured deployment must not produce a fake posterior."""
    from types import SimpleNamespace

    from app.compute.inference_engine import EngineError
    from app.inference.engine import build_engine

    settings = SimpleNamespace(resolved_compute_backend=None)
    with pytest.raises(EngineError):
        build_engine(settings)  # type: ignore[arg-type]


def test_the_pipeline_builds_without_a_compute_backend() -> None:
    """Review R3 / security L-new-1: no backend means INFERRING Studies wait; the worker runs."""
    from types import SimpleNamespace

    from app.studies.pipeline import _inference

    settings = SimpleNamespace(resolved_compute_backend=None)
    assert _inference(None, None, settings) is None  # type: ignore[arg-type]
