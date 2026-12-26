"""Environment configuration. Secrets never reach the API. AI keys can also be saved, encrypted, in the app."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_SECRET = "change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://blog:blog@localhost:5432/blog"
    redis_url: str = "redis://localhost:6379/0"

    # celery: Redis-backed workers (production). thread: in-process, for local
    # development without Redis. Thread jobs are lost if the API restarts.
    task_backend: Literal["celery", "thread"] = "celery"

    jwt_secret: SecretStr = SecretStr(INSECURE_SECRET)
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = True
    allow_registration: bool = False
    cors_origins: list[str] = []

    gemini_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    xai_api_key: SecretStr | None = None
    xai_base_url: str = "https://api.grok.com/v1"
    tavily_api_key: SecretStr | None = None

    storage_dir: Path = Path("storage")
    max_upload_mb: int = 10
    rate_limit_per_minute: int = 240
    auth_rate_limit_per_minute: int = 10

    # Public contact (URL or email) sent in the User-Agent when fetching pages.
    # Wikimedia refuses bots without one, so Wikipedia is skipped until it is set.
    http_contact: str = ""
    fetch_timeout_seconds: float = 15.0
    fetch_max_bytes: int = 3_000_000

    @model_validator(mode="after")
    def _require_real_secret(self) -> "Settings":
        secret = self.jwt_secret.get_secret_value()
        if self.environment == "production" and (secret == INSECURE_SECRET or len(secret) < 32):
            raise ValueError("JWT_SECRET must be set to at least 32 random characters in production")
        return self

    @property
    def http_user_agent(self) -> str:
        return f"BlogResearchBot/1.0 (+{self.http_contact})" if self.http_contact else "BlogResearchBot/1.0"

    @property
    def psycopg_url(self) -> str:
        """Plain libpq URL, as the LangGraph checkpointer expects."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
