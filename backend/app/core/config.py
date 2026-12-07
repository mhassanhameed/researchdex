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
from typing import Annotated, Final, Literal

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.contracts.execution import ComputeBackendName


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    CI = "ci"
    DEMO = "demo"
    PRODUCTION = "production"


_BACKEND_DIR: Final = Path(__file__).resolve().parents[2]
DEVELOPER_ENVIRONMENTS: Final = frozenset({Environment.LOCAL, Environment.TEST, Environment.CI})

# Production state (30 Nov 2026 incident): the image filesystem is read-only, so every file the
# app writes lives on the worker's named volume. These defaults equal what the VM's env file and
# infra/compose.prod.yml set, so those overrides are redundant rather than conflicting: the
# recordings keep their path after `/app/tests/`; the two spend logs keep the names compose gives
# them (compose's `environment` wins over the env file, so those are the effective values).
PRODUCTION_STATE_DIR: Final = Path("/var/lib/researchdex")
PRODUCTION_PATH_DEFAULTS: Final[dict[str, Path]] = {
    "compute_spend_log": PRODUCTION_STATE_DIR / "modal_spend.jsonl",
    "compute_spend_snapshots": PRODUCTION_STATE_DIR / "recordings",
    "llm_recordings_dir": PRODUCTION_STATE_DIR / "recordings" / "llm",
    "llm_spend_log": PRODUCTION_STATE_DIR / "spend.jsonl",
    "llm_coder_recordings_dir": PRODUCTION_STATE_DIR / "recordings" / "coder",
}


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

    # PDF parsing: `sandbox` (the configured compute backend) or `process` (a restricted child;
    # local, test and ci only). Unset: `process` in test and ci, `sandbox` everywhere else.
    pdf_parser_backend: Literal["sandbox", "process"] | None = None

    # ---- compute (Stage 3, ADR 0012). Unset means `fake` in test/ci and `docker` locally;
    # Modal is used only when set explicitly (`make modal-dod`), never by default.
    compute_backend: ComputeBackendName | None = None
    # Unset: the workspace's default environment (no "dev" environment exists in it).
    modal_environment: str | None = None
    # The LIVE Modal spend log: a runtime file, never tracked by git (Stage 7: a pre-commit stash
    # of the tracked log dropped a line). The Postgres ledger is the figure of record; dated
    # snapshots are committed at stage end (`make spend-snapshot`). When the live log is missing,
    # it is seeded once from the newest committed snapshot, so the stage cap never restarts at $0.
    compute_spend_log: Path = _BACKEND_DIR / "var" / "modal_spend.jsonl"
    compute_spend_snapshots: Path = _BACKEND_DIR / "tests" / "recordings"
    compute_study_budget_usd: Decimal = Field(default=Decimal("2.00"), ge=0)
    # Security L-2: while a run is alive, a newer checkpoint is copied out at most this often.
    checkpoint_copy_interval_s: float = Field(default=300.0, ge=0)
    compute_approval_usd: Decimal = Field(default=Decimal("0.50"), ge=0)
    compute_approval_gpu_min: float = Field(default=30.0, ge=0)
    # Stage 6: GPU types a C2+ plan pilots (L1) before its full runs; the full runs then use the
    # one whose pilot measured the lowest cost per run. Empty: no GPU (CPU sandboxes only).
    compute_gpus: list[str] = Field(default_factory=lambda: ["L4", "T4"], max_length=4)
    # Hard cap on recorded compute spend for this stage (compute_ledger), checked before submit.
    compute_stage: str = "stage-3"
    compute_stage_cap_usd: Decimal = Field(default=Decimal("5.00"), ge=0)
    sandbox_default_cpu: float = Field(default=2.0, gt=0, le=16)
    sandbox_default_memory_mb: int = Field(default=4096, ge=256, le=65536)
    sandbox_l0_timeout_s: int = Field(default=300, ge=10, le=3600)
    sandbox_max_output_mb: int = Field(default=16, ge=1, le=512)
    sandbox_pids_limit: int = Field(default=256, ge=16, le=4096)
    sandbox_work_mb: int = Field(default=1024, ge=16, le=65536)
    artifact_max_files: int = Field(default=64, ge=1, le=10_000)
    artifact_max_total_mb: int = Field(default=64, ge=1, le=4096)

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

    # ---- public deployment (Stage 7): burst limits on Redis, daily quotas in Postgres.
    # 0 turns a limit off. Admins are exempt from the daily quotas, never from the burst limits.
    # Burst limits are on outside local, test and ci unless set; tests turn them on explicitly.
    rate_limits_enabled: bool | None = None
    rate_login_per_15min: int = Field(default=10, ge=0)  # per address, and per address + email
    # Failed logins per account from all addresses (L9): larger, so a stranger cannot lock an
    # owner out with a few tries, but it still caps a distributed guess.
    rate_login_failures_per_email_15min: int = Field(default=50, ge=0)
    rate_register_per_hour: int = Field(default=5, ge=0)  # per client address
    rate_upload_per_hour: int = Field(default=10, ge=0)  # per user, PDF and arXiv together
    rate_package_per_hour: int = Field(default=6, ge=0)  # per user
    rate_share_per_hour: int = Field(default=20, ge=0)  # per user
    rate_lab_per_hour: int = Field(default=20, ge=0)  # per user: Lab runs started
    rate_ask_per_hour: int = Field(default=30, ge=0)  # per user: questions about a paper
    rate_delete_per_hour: int = Field(default=60, ge=0)  # per user: delete requests
    rate_invite_per_hour: int = Field(default=20, ge=0)  # per admin: invite codes created
    quota_studies_per_day: int = Field(default=5, ge=0)
    quota_llm_tokens_per_day: int = Field(default=1_500_000, ge=0)
    quota_compute_usd_per_day: Decimal = Field(default=Decimal("3.00"), ge=0)

    # ---- "Continue with Google" (ADR 0017). Off, and the button hidden, unless both are set.
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    # Default: https://<RDX_HOST>/api/auth/google/callback when deployed; the Vite dev server's
    # http://localhost:5173/api/auth/google/callback on developer machines.
    google_oauth_redirect_uri: str | None = None
    rdx_host: str | None = None  # the public host name (also read by Caddy)
    rate_oidc_per_15min: int = Field(default=30, ge=0)  # per address: start and callback each
    # A fake OpenID provider served by this API, for the browser journey. Developers only.
    oidc_fake_enabled: bool = False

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
    llm_coder_recordings_dir: Path = _BACKEND_DIR / "tests" / "recordings" / "coder"
    coder_max_tokens: int = Field(default=16_000, ge=1000, le=64_000)
    coder_conversation_stop_usd: Decimal = Field(default=Decimal("0.35"), ge=0)
    # Whole-project cap on recorded spend: Stage 2's $2.00 plus Stage 3's $1.50.
    llm_spend_cap_usd: Decimal = Field(default=Decimal("3.50"), ge=0)
    # Each stage has its own approved cap; spend lines are tagged with the stage.
    llm_stage: str = "stage-3"
    llm_stage_cap_usd: Decimal = Field(default=Decimal("1.50"), ge=0)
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
    def rate_limits_active(self) -> bool:
        if self.rate_limits_enabled is not None:
            return self.rate_limits_enabled
        return self.app_env not in DEVELOPER_ENVIRONMENTS

    @property
    def dev_endpoints_enabled(self) -> bool:
        """Developer-only routes (e.g. the fake run) exist only on developer machines and CI."""
        return self.app_env in DEVELOPER_ENVIRONMENTS

    @property
    def google_enabled(self) -> bool:
        return self.oidc_fake_enabled or bool(
            self.google_oauth_client_id and self.google_oauth_client_secret
        )

    @property
    def google_redirect_uri(self) -> str:
        if self.google_oauth_redirect_uri:
            return self.google_oauth_redirect_uri
        if self.app_env in DEVELOPER_ENVIRONMENTS or not self.rdx_host:
            return "http://localhost:5173/api/auth/google/callback"
        return f"https://{self.rdx_host}/api/auth/google/callback"

    @property
    def resolved_compute_backend(self) -> ComputeBackendName | None:
        """Unset: `fake` in test/ci, `docker` locally, and nothing elsewhere. Never Modal."""
        if self.compute_backend is not None:
            return self.compute_backend
        if self.app_env in {Environment.TEST, Environment.CI}:
            return ComputeBackendName.FAKE
        if self.app_env is Environment.LOCAL:
            return ComputeBackendName.DOCKER
        return None  # compute refuses to run until COMPUTE_BACKEND=modal is set

    @property
    def resolved_pdf_parser(self) -> Literal["sandbox", "process"]:
        if self.pdf_parser_backend is not None:
            return self.pdf_parser_backend
        return "process" if self.app_env in {Environment.TEST, Environment.CI} else "sandbox"

    @model_validator(mode="after")
    def _parser_in_sandbox_outside_development(self) -> Settings:
        """ADR 0010 release gate: an untrusted PDF is parsed in the sandbox when deployed."""
        if self.app_env not in DEVELOPER_ENVIRONMENTS and self.resolved_pdf_parser == "process":
            raise ValueError("PDF_PARSER_BACKEND=process is only allowed in local, test and ci")
        return self

    @model_validator(mode="after")
    def _sandbox_backends_by_environment(self) -> Settings:
        """The local Docker runner needs the Docker socket: development only (ADR 0012)."""
        if self.app_env not in DEVELOPER_ENVIRONMENTS and self.compute_backend in {
            ComputeBackendName.DOCKER,
            ComputeBackendName.FAKE,
        }:
            raise ValueError("COMPUTE_BACKEND=docker or fake is only allowed in local, test and ci")
        return self

    @model_validator(mode="after")
    def _cors_explicit_https_when_deployed(self) -> Settings:
        """Stage 7: credentials are allowed cross-origin, so a deployment lists exact HTTPS
        origins (normally none: Caddy serves the app and the API on one origin)."""
        if self.app_env not in DEVELOPER_ENVIRONMENTS:
            if "cors_origins" not in self.model_fields_set:
                self.cors_origins = []  # the dev server's default does not apply when deployed
            for origin in self.cors_origins:
                if origin == "*" or not origin.startswith("https://") or "*" in origin:
                    raise ValueError(
                        f"CORS_ORIGINS outside development must be exact https origins: {origin!r}"
                    )
        return self

    @model_validator(mode="after")
    def _production_paths_outside_the_image(self) -> Settings:
        """Production writes only under PRODUCTION_STATE_DIR; an explicit setting still wins."""
        if self.app_env is Environment.PRODUCTION:
            for name, path in PRODUCTION_PATH_DEFAULTS.items():
                if name not in self.model_fields_set:
                    setattr(self, name, path)
        return self

    @model_validator(mode="after")
    def _google_redirect_explicit_when_deployed(self) -> Settings:
        """Audit L7: deployed with Google on, the redirect URI must not fall back to localhost."""
        configured = bool(self.google_oauth_client_id and self.google_oauth_client_secret)
        if (
            configured
            and self.app_env not in DEVELOPER_ENVIRONMENTS
            and not (self.rdx_host or self.google_oauth_redirect_uri)
        ):
            raise ValueError("Google sign-in needs RDX_HOST or GOOGLE_OAUTH_REDIRECT_URI")
        return self

    @model_validator(mode="after")
    def _fake_oidc_only_for_developers(self) -> Settings:
        """ADR 0017: the fake OpenID provider signs any identity; never outside development."""
        if self.oidc_fake_enabled and self.app_env not in DEVELOPER_ENVIRONMENTS:
            raise ValueError("OIDC_FAKE_ENABLED is only allowed in local, test and ci")
        return self

    @model_validator(mode="after")
    def _fake_pipeline_only_for_developers(self) -> Settings:
        if self.fake_pipeline_enabled and self.app_env not in DEVELOPER_ENVIRONMENTS:
            raise ValueError("FAKE_PIPELINE_ENABLED is only allowed in local, test and ci")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton (FastAPI dependency + plain import)."""
    return Settings()
