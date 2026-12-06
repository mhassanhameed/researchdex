"""The worker names every path it cannot see before taking a job (Stage 7 walkthrough)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.compute.preflight import (
    VOLUME_FIX_HINT,
    MissingPathsError,
    UnwritablePathsError,
    check_paths,
    check_writable,
    required_paths,
    writable_paths,
)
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


def test_a_modal_worker_needs_the_locks_the_wheel_and_the_parser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stage 7 Slice 2: in the API image the repository root is "/", where none of these were."""
    from app.compute import modal_backend as modal

    images = tmp_path / "images"
    monkeypatch.setattr(modal, "IMAGES", images)
    monkeypatch.setattr(modal, "HARNESS_WHEEL_DIR", images / "base-cpu" / "dist")
    monkeypatch.setattr(modal, "PARSER_SCRIPT", tmp_path / "parse.py")
    settings = Settings(
        app_env=Environment.LOCAL,
        compute_backend=ComputeBackendName.MODAL,
        pdf_parser_backend="sandbox",
        llm_mode=LlmModeName.LIVE,
        _env_file=None,
    )
    allowlist = images / "allowed-packages.txt"
    checks = required_paths(settings, allowlist=allowlist)
    with pytest.raises(MissingPathsError) as err:
        check_paths(checks)
    assert len(err.value.details) == 6  # both locks, allow-list, wheel, parser lock, script

    for rel in ("base-cpu/requirements.lock", "base-gpu/requirements.lock",
                "parser/requirements.lock", "allowed-packages.txt"):  # fmt: skip
        (images / rel).parent.mkdir(parents=True, exist_ok=True)
        (images / rel).write_text("x\n")
    (tmp_path / "parse.py").write_text("")
    (images / "base-cpu" / "dist").mkdir()
    with pytest.raises(MissingPathsError, match="harness wheel"):
        check_paths(checks)  # an empty dist folder is not a wheel
    (images / "base-cpu" / "dist" / "rdx_harness-0.2.0-py3-none-any.whl").write_bytes(b"w")
    assert check_paths(checks) == []
    assert modal.PARSER_SCRIPT.name == "parse.py"


def test_the_real_parser_script_path_exists_without_a_repository_root() -> None:
    from app.compute.modal_backend import PARSER_SCRIPT

    assert PARSER_SCRIPT.is_file()
    assert PARSER_SCRIPT.parent.name == "ingest"


# ---- writable state (30 Nov 2026 incident: root-owned worker volume)


def _writable_settings(
    tmp_path: Path, mode: LlmModeName, backend: ComputeBackendName = ComputeBackendName.MODAL
) -> Settings:
    return Settings(
        app_env=Environment.LOCAL,
        llm_mode=mode,
        compute_backend=backend,
        llm_spend_log=tmp_path / "state" / "spend.jsonl",
        compute_spend_log=tmp_path / "state" / "modal_spend.jsonl",
        llm_recordings_dir=tmp_path / "rec" / "llm",
        llm_coder_recordings_dir=tmp_path / "rec" / "coder",
        _env_file=None,
    )


def test_writable_state_passes_and_creates_missing_dirs(tmp_path: Path) -> None:
    check_writable(writable_paths(_writable_settings(tmp_path, LlmModeName.LIVE)))
    assert (tmp_path / "state").is_dir()
    assert (tmp_path / "rec" / "coder").is_dir()
    assert list((tmp_path / "state").iterdir()) == []  # the probe file is removed


def test_an_unwritable_state_dir_stops_the_worker_with_the_fix(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    state.chmod(0o500)
    try:
        if os.access(state, os.W_OK):  # running as root: permissions do not apply
            pytest.skip("permission bits are not enforced for this user")
        with pytest.raises(UnwritablePathsError) as err:
            check_writable(writable_paths(_writable_settings(tmp_path, LlmModeName.LIVE)))
        assert "LLM_SPEND_LOG" in err.value.message
        assert "COMPUTE_SPEND_LOG" in err.value.message
        assert VOLUME_FIX_HINT in err.value.message
    finally:
        state.chmod(0o700)


def test_replay_mode_does_not_require_writable_recordings(tmp_path: Path) -> None:
    purposes = [c.purpose for c in writable_paths(_writable_settings(tmp_path, LlmModeName.REPLAY))]
    assert not any("recordings" in p or "LLM spend" in p for p in purposes)


def test_a_local_docker_worker_on_replay_writes_nothing_it_must_check(tmp_path: Path) -> None:
    settings = _writable_settings(tmp_path, LlmModeName.REPLAY, ComputeBackendName.DOCKER)
    assert writable_paths(settings) == []


def test_production_checks_both_spend_logs() -> None:
    settings = Settings(
        app_env=Environment.PRODUCTION,
        llm_mode=LlmModeName.LIVE,
        compute_backend=ComputeBackendName.MODAL,
        _env_file=None,
    )
    purposes = " ".join(c.purpose for c in writable_paths(settings))
    assert "LLM_SPEND_LOG" in purposes and "COMPUTE_SPEND_LOG" in purposes


def test_the_image_creates_the_state_dir_owned_by_the_app_user() -> None:
    dockerfile = Path(__file__).resolve().parents[3] / "Dockerfile"
    text = dockerfile.read_text()
    assert "install -d -o ${APP_UID} -g ${APP_UID}" in text
    assert "/var/lib/researchdex" in text
    assert text.index("/var/lib/researchdex") < text.index("USER researchdex")
