"""Typed application settings, loaded once from environment variables / `.env`.

Every tunable value in ResearchDex lives here. Nothing else in the codebase reads
`os.environ` directly, so configuration is discoverable, validated at startup and
easy to override in tests.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Final

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    CI = "ci"
    DEMO = "demo"
    PRODUCTION = "production"


_BACKEND_DIR: Final = Path(__file__).resolve().parents[2]
DEVELOPER_ENVIRONMENTS: Final = frozenset({Environment.LOCAL, Environment.TEST, Environment.CI})


class LlmModeName(StrEnum):
    REPLAY = "replay"
    LIVE = "live"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


class Settings(BaseSettings):
    """All runtime configuration. Field names map 1:1 to upper-case env vars."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- service identity
    app_name: str = "researchdex-api"
    app_env: Environment = Environment.LOCAL
    app_version: str = "0.1.0"

    # ---- logging / observability
    log_level: str = "INFO"
    log_format: LogFormat = LogFormat.CONSOLE

    # ---- infrastructure
    database_url: PostgresDsn = Field(
        default=PostgresDsn(
            "postgresql+asyncpg://researchdex:researchdex@localhost:5432/researchdex"
        ),
    )
    redis_url: RedisDsn = Field(default=RedisDsn("redis://localhost:6379/0"))
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    dependency_timeout_s: float = Field(default=2.0, gt=0, le=30)

    # ---- HTTP
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    upload_max_mb: int = Field(default=50, ge=1, le=500)

    # ---- artifact store (S3 API: SeaweedFS locally, R2 in production).
    # The defaults only match local compose.
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = "researchdex"
    s3_secret_key: SecretStr = SecretStr("researchdex-dev-secret")
    s3_bucket: str = "researchdex"
    s3_region: str = "us-east-1"

    # ---- PDF parsing, in a restricted child process (ADR 0010)
    pdf_max_pages: int = Field(default=100, ge=1, le=2000)
    pdf_parse_timeout_s: float = Field(default=120.0, gt=0, le=1800)
    pdf_parse_cpu_s: int = Field(default=90, ge=1, le=1800)
    pdf_parse_memory_mb: int = Field(default=2048, ge=256, le=16384)
    pipeline_lease_seconds: int = Field(default=900, ge=1, le=7200)

    # ---- arXiv import
    arxiv_timeout_s: float = Field(default=60.0, gt=0, le=300)

    # ---- fake pipeline and reconciler (Stage 1). Only local, test and ci allow the fake.
    fake_pipeline_enabled: bool = False
    fake_step_seconds: float = Field(default=2.0, gt=0, le=3600)
    reconciler_tick_seconds: int = Field(default=2, ge=1, le=59)

    # ---- sessions
    session_ttl_hours: int = Field(default=168, ge=1, le=2160)
    cookie_secure: bool = (
        False  # off for plain HTTP on a LAN; outside local, test and ci it is always on
    )

    # ---- event streaming
    ws_heartbeat_s: float = Field(default=15.0, gt=0, le=120)
    event_page_size: int = Field(default=500, ge=1, le=1000)

    # ---- model providers (used from Week 1 Wed onwards by app/core/llm.py)
    anthropic_api_key: SecretStr | None = None
    shadow_api_key: SecretStr | None = None
    llm_session_budget_usd: float = Field(default=5.0, ge=0)
    # `live` is set only by `make llm-record`. Anything else can only replay (ADR 0009).
    llm_mode: LlmModeName = LlmModeName.REPLAY
    llm_recordings_dir: Path = _BACKEND_DIR / "tests" / "recordings" / "llm"
    llm_spend_log: Path = _BACKEND_DIR / "tests" / "recordings" / "spend.jsonl"
    llm_spend_cap_usd: Decimal = Field(default=Decimal("2.00"), ge=0)
    llm_study_token_budget: int = Field(default=400_000, ge=0)

    # ---- offline demo mode (final week): replay stored runs, no network calls
    demo_mode: bool = False

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Allow CORS_ORIGINS="http://a,http://b" in env files."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("log_level")
    @classmethod
    def _valid_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"invalid log level: {value}")
        return level

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def session_cookie_secure(self) -> bool:
        return self.cookie_secure or self.app_env not in DEVELOPER_ENVIRONMENTS

    @property
    def dev_endpoints_enabled(self) -> bool:
        """Developer-only routes (e.g. the fake run) exist only on developer machines and CI."""
        return self.app_env in DEVELOPER_ENVIRONMENTS

    @model_validator(mode="after")
    def _fake_pipeline_only_for_developers(self) -> Settings:
        if self.fake_pipeline_enabled and self.app_env not in DEVELOPER_ENVIRONMENTS:
            raise ValueError("FAKE_PIPELINE_ENABLED is only allowed in local, test and ci")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton (FastAPI dependency + plain import)."""
    return Settings()
