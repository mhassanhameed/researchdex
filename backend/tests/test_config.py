"""Settings parsing and validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Environment, Settings


def test_cors_origins_accept_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, https://demo.researchdex.dev")

    settings = Settings(_env_file=None)

    assert settings.cors_origins == ["http://localhost:5173", "https://demo.researchdex.dev"]


def test_invalid_log_level_fails_fast() -> None:
    with pytest.raises(ValidationError, match="invalid log level"):
        Settings(log_level="LOUD", _env_file=None)


def test_log_level_is_normalised() -> None:
    assert Settings(log_level="debug", _env_file=None).log_level == "DEBUG"


def test_api_key_is_never_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-very-secret")

    settings = Settings(_env_file=None)

    assert settings.anthropic_api_key is not None
    assert "very-secret" not in repr(settings)
    assert settings.anthropic_api_key.get_secret_value() == "sk-ant-very-secret"


def test_production_flag() -> None:
    settings = Settings(app_env=Environment.PRODUCTION, _env_file=None)
    assert settings.is_production


def test_production_always_uses_secure_cookies() -> None:
    settings = Settings(app_env=Environment.PRODUCTION, cookie_secure=False, _env_file=None)

    assert settings.session_cookie_secure is True


def test_local_cookie_security_follows_the_setting() -> None:
    assert Settings(cookie_secure=False, _env_file=None).session_cookie_secure is False
    assert Settings(cookie_secure=True, _env_file=None).session_cookie_secure is True


def test_a_deployment_has_no_cross_origin_access_unless_configured() -> None:
    assert Settings(app_env=Environment.PRODUCTION, _env_file=None).cors_origins == []
    assert Settings(_env_file=None).cors_origins == ["http://localhost:5173"]
