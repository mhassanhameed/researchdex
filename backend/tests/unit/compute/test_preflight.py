"""The worker names every path it cannot see before taking a job (Stage 7 walkthrough)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.compute.preflight import MissingPathsError, check_paths, required_paths
from app.contracts.execution import ComputeBackendName
from app.core.config import Environment, LlmModeName, Settings


def _settings(tmp_path: Path, backend: ComputeBackendName) -> Settings:
    return Settings(
        app_env=Environment.LOCAL,
        compute_backend=backend,
        llm_mode=LlmModeName.REPLAY,
        llm_recordings_dir=tmp_path / "llm",
        llm_coder_recordings_dir=tmp_path / "coder",
        _env_file=None,
    )


def _layout(tmp_path: Path, *, make: set[str]) -> dict[str, Path]:
    paths = {
        "allowlist": tmp_path / "images" / "allowed-packages.txt",
        "base_lock": tmp_path / "images" / "base-cpu" / "requirements.lock",
        "dataset_cache": tmp_path / "datasets",
    }
    for key in make & paths.keys():
        p = paths[key]
        if key == "dataset_cache":
            p.mkdir(parents=True)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x\n")
    for name in make & {"llm", "coder"}:
        (tmp_path / name).mkdir()
    return paths


def test_a_complete_docker_worker_passes(tmp_path: Path) -> None:
    every = {"allowlist", "base_lock", "dataset_cache", "llm", "coder"}
    paths = _layout(tmp_path, make=every)
    checks = required_paths(_settings(tmp_path, ComputeBackendName.DOCKER), **paths)
    assert check_paths(checks) == []


def test_every_missing_required_path_is_named_at_once(tmp_path: Path) -> None:
    paths = _layout(tmp_path, make={"dataset_cache", "llm"})
    checks = required_paths(_settings(tmp_path, ComputeBackendName.DOCKER), **paths)
    with pytest.raises(MissingPathsError) as err:
        check_paths(checks)
    message = err.value.message
    assert str(paths["allowlist"]) in message
    assert str(paths["base_lock"]) in message
    assert str(tmp_path / "coder") in message
    assert "LLM_CODER_RECORDINGS_DIR" in message
    assert str(tmp_path / "llm") not in message
    assert len(err.value.details) == 3


def test_a_missing_dataset_cache_is_a_warning_not_a_stop(tmp_path: Path) -> None:
    paths = _layout(tmp_path, make={"allowlist", "base_lock", "llm", "coder"})
    checks = required_paths(_settings(tmp_path, ComputeBackendName.DOCKER), **paths)
    missing = check_paths(checks)
    assert [c.path for c in missing] == [paths["dataset_cache"]]


def test_a_fake_backend_worker_does_not_need_the_images(tmp_path: Path) -> None:
    paths = _layout(tmp_path, make={"llm", "coder"})
    checks = required_paths(_settings(tmp_path, ComputeBackendName.FAKE), **paths)
    assert check_paths(checks) == []
