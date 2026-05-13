"""Application settings sourced from the environment."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["local", "dev", "staging", "production", "test"] = "local"
    # Bind-all is intentional for the containerized API; override per env.
    api_host: str = "0.0.0.0"  # nosec B104
    api_port: int = 8000

    # Persistence and infrastructure
    database_url: str = "sqlite:///./workflow.db"
    redis_url: str = "redis://localhost:6379/0"

    # LLM / RAG configuration
    openai_api_key: str | None = None
    # OpenAI-compatible API base (e.g. Groq: https://api.groq.com/openai/v1). Empty = default OpenAI.
    openai_base_url: str | None = None
    model_name: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    llm_enabled: bool = False
    llm_timeout_seconds: float = 25.0
    llm_max_retries: int = 2

    # Auth
    auth_enabled: bool = True
    auth_dev_token: str = "demo-token"
    auth_default_org: str = "demo-org"
    auth_default_role: str = "admin"

    # Worker / queue
    worker_concurrency: int = 1
    queue_name: str = "workflows"
    queue_visibility_seconds: int = 300
    job_max_attempts: int = 3
    enable_async_execution: bool = True

    # Observability
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"
    enable_metrics_endpoint: bool = True
    eval_dataset_path: str | None = None

    # Frontend / CORS
    web_origin: str = "http://localhost:5173"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    allowed_hosts: list[str] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "testserver", "api"]
    )
    trusted_proxies: list[str] = Field(default_factory=list)

    # Security: API edge
    max_request_body_bytes: int = 1 * 1024 * 1024  # 1 MiB default
    max_knowledge_body_bytes: int = 8 * 1024 * 1024  # 8 MiB for /knowledge/documents
    rate_limit_per_minute: int = 120
    rate_limit_burst: int = 20
    rate_limit_strict_per_minute: int = 30  # writes / decisions
    rate_limit_auth_failures_per_minute: int = 10
    csp_policy: str = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "font-src 'self' data:; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    hsts_max_age_seconds: int = 63072000  # 2 years
    require_idempotency_key: bool = False

    # Security: LLM
    llm_allowed_base_urls: list[str] = Field(
        default_factory=lambda: [
            "https://api.openai.com/v1",
            "https://api.groq.com/openai/v1",
            "https://openrouter.ai/api/v1",
        ]
    )
    llm_allowed_models: list[str] = Field(default_factory=list)
    llm_max_input_chars: int = 12000
    llm_max_output_tokens: int = 1024
    llm_max_temperature: float = 0.7
    llm_daily_token_budget: int = 1_000_000
    llm_daily_usd_budget: float = 25.0
    llm_redact_pii: bool = True
    llm_block_jailbreak: bool = False  # high-recall, prefer escalating to human review

    # Security: connectors / outbound
    secrets_master_key: str | None = None  # base64 urlsafe Fernet key; required in production
    connector_url_allowlist: list[str] = Field(default_factory=list)
    connector_block_private_networks: bool = True
    connector_daily_call_budget: int = 5000

    # Security: anomaly detectors
    auth_failure_burst_threshold: int = 20
    auth_failure_burst_window_seconds: int = 60
    connector_breaker_error_threshold: int = 10
    connector_breaker_window_seconds: int = 300

    # Document storage (S3-backed; optional)
    s3_documents_bucket: str | None = None
    s3_kms_key_id: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None  # for moto/minio tests

    # SSO / OIDC
    oidc_enabled: bool = True
    oidc_session_cookie_name: str = "wf_session"
    oidc_session_lifetime_seconds: int = 8 * 3600
    oidc_state_lifetime_seconds: int = 600
    oidc_discovery_cache_seconds: int = 3600
    oidc_post_login_redirect: str = "/"
    oidc_callback_base_url: str | None = None  # full URL prefix for /auth/oidc/{org}/callback

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    def validate_for_environment(self) -> None:
        """Fail fast in production if required secrets/config are missing."""

        if self.is_production:
            missing: list[str] = []
            if self.database_url.startswith("sqlite"):
                missing.append("DATABASE_URL must point to PostgreSQL in production")
            if self.llm_enabled and not self.openai_api_key:
                missing.append("OPENAI_API_KEY required when LLM_ENABLED=true")
            if not self.auth_enabled:
                missing.append("AUTH_ENABLED must be true in production")
            if self.auth_dev_token in {"demo-token", "dev-token", "auth_dev_token", ""}:
                missing.append(
                    "AUTH_DEV_TOKEN must be replaced with a strong, unique value in production"
                )
            if not self.secrets_master_key:
                missing.append(
                    "SECRETS_MASTER_KEY must be set in production (base64 urlsafe 32 bytes)"
                )
            if missing:
                raise RuntimeError("Invalid production configuration: " + "; ".join(missing))


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_for_environment()
    return settings


def reload_settings() -> Settings:
    """Reset the cached settings (used by tests)."""

    get_settings.cache_clear()
    return get_settings()
