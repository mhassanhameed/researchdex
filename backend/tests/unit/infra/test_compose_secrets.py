"""Security audit L2: each production container gets only the secrets it uses.

`.env` reaches every backend container through `env_file`, so compose.prod.yml blanks, per
service, every secret that service does not need (`environment` wins over `env_file`). Every
`SecretStr` setting is checked automatically: a new secret fails here until it is classified.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import SecretStr

from app.core.config import Settings

COMPOSE = Path(__file__).resolve().parents[4] / "infra" / "compose.prod.yml"

# Secrets that are not Settings fields: Modal's own token variables (read by the modal library),
# the offsite backup URL (host only) and the raw database password (DATABASE_URL carries it).
EXTRA_SECRETS = {
    "MODAL_TOKEN_ID",
    "MODAL_TOKEN_SECRET",
    "BACKUP_AZURE_SAS_URL",
    "POSTGRES_PASSWORD",
}
PROVIDER = {"ANTHROPIC_API_KEY", "SHADOW_API_KEY", "MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET"}
NEEDS: dict[str, set[str]] = {
    "migrate": set(),  # (the database through DATABASE_URL)
    "bucket-init": {"S3_SECRET_KEY"},
    "api": {"S3_SECRET_KEY", "GOOGLE_OAUTH_CLIENT_SECRET"},  # ADR 0017: sign-in runs in the API
    "worker": {"S3_SECRET_KEY"} | PROVIDER,
}


def _secret_settings() -> set[str]:
    return {
        name.upper()
        for name, field in Settings.model_fields.items()
        if "SecretStr" in str(field.annotation) or field.annotation is SecretStr
    }


def _services() -> dict[str, Any]:
    data = yaml.safe_load(COMPOSE.read_text())  # SafeLoader resolves the `<<` merge keys
    services: dict[str, Any] = data["services"]
    return services


def _backend_services() -> dict[str, Any]:
    return {
        name: svc
        for name, svc in _services().items()
        if "researchdex-api:" in str(svc.get("image", ""))
    }


def test_every_backend_service_is_classified() -> None:
    assert set(_backend_services()) == set(NEEDS)


def test_the_secret_list_covers_every_secret_setting() -> None:
    assert {"ANTHROPIC_API_KEY", "SHADOW_API_KEY", "S3_SECRET_KEY"} <= _secret_settings()


@pytest.mark.parametrize("service", sorted(NEEDS))
def test_a_service_gets_no_secret_it_does_not_use(service: str) -> None:
    svc = _backend_services()[service]
    env: dict[str, Any] = svc["environment"]
    assert svc.get("env_file"), "the non-secret settings still come from .env"
    for name in (_secret_settings() | EXTRA_SECRETS) - NEEDS[service]:
        assert env.get(name) == "", f"{service} must blank {name}"


@pytest.mark.parametrize("service", sorted(NEEDS))
def test_a_service_keeps_the_secrets_it_uses(service: str) -> None:
    env: dict[str, Any] = _backend_services()[service]["environment"]
    for name in NEEDS[service]:
        assert env.get(name, "<from .env>") != "", f"{service} needs {name}"


@pytest.mark.parametrize(
    ("service", "has_password"),
    [("migrate", True), ("api", True), ("worker", True), ("bucket-init", False)],
)
def test_only_database_users_get_the_database_password(service: str, has_password: bool) -> None:
    url = str(_backend_services()[service]["environment"]["DATABASE_URL"])
    assert ("${POSTGRES_PASSWORD" in url) is has_password


def test_no_container_but_postgres_gets_the_raw_database_password() -> None:
    for name, svc in _services().items():
        env = svc.get("environment") or {}
        if name == "postgres":
            continue
        assert env.get("POSTGRES_PASSWORD", "") == "", name
