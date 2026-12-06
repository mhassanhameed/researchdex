"""Production writes nothing under /app (30 Nov 2026 incident: read-only image filesystem)."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any

from app.contracts.execution import ComputeBackendName
from app.core.config import PRODUCTION_PATH_DEFAULTS, PRODUCTION_STATE_DIR, Environment, Settings

COMPOSE = Path(__file__).resolve().parents[4] / "infra" / "compose.prod.yml"


def _path_fields() -> list[str]:
    return [name for name, f in Settings.model_fields.items() if f.annotation is Path]


def _production(**overrides: Any) -> Settings:
    return Settings(
        app_env=Environment.PRODUCTION,
        compute_backend=ComputeBackendName.MODAL,
        _env_file=None,
        **overrides,
    )


def test_every_path_setting_has_a_production_default() -> None:
    assert set(_path_fields()) == set(PRODUCTION_PATH_DEFAULTS)


def test_in_production_every_writable_path_is_outside_the_image() -> None:
    settings = _production()
    for name in _path_fields():
        value = PurePosixPath(getattr(settings, name))
        assert not value.is_relative_to("/app"), f"{name} = {value} is inside the image"
        assert value.is_relative_to(PRODUCTION_STATE_DIR), f"{name} = {value}"


def test_development_defaults_are_unchanged() -> None:
    settings = Settings(app_env=Environment.TEST, _env_file=None)
    assert settings.llm_recordings_dir.parts[-3:] == ("tests", "recordings", "llm")
    assert settings.compute_spend_log.parts[-2:] == ("var", "modal_spend.jsonl")


def test_an_explicit_production_setting_still_wins(tmp_path: Path) -> None:
    settings = _production(llm_spend_log=tmp_path / "x.jsonl")
    assert settings.llm_spend_log == tmp_path / "x.jsonl"


def test_defaults_equal_the_compose_overrides() -> None:
    """compose.prod.yml's values are the effective ones; the defaults must not disagree."""
    text = COMPOSE.read_text()
    assert f"LLM_SPEND_LOG: {PRODUCTION_PATH_DEFAULTS['llm_spend_log']}" in text
    assert f"COMPUTE_SPEND_LOG: {PRODUCTION_PATH_DEFAULTS['compute_spend_log']}" in text
