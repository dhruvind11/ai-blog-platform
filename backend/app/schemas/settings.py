from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, Field, HttpUrl, SecretStr, StringConstraints, model_validator

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}


def is_local_url(url: str) -> bool:
    return urlsplit(url).hostname in LOCAL_HOSTS


def _check_base_url(url: str) -> str:
    url = url.rstrip("/").removesuffix("/chat/completions")
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises when the port is invalid
    except ValueError as exc:
        raise ValueError("Enter a valid web address") from exc
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Enter a plain address such as https://api.example.com/v1")
    # Plain HTTP would expose the key, so only this machine may use it.
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local_url(url)):
        raise ValueError("The address must start with https://")
    return url


def _check_key(key: SecretStr) -> SecretStr | None:
    value = key.get_secret_value().strip()
    if not value:
        return None  # an empty box means "keep the current key"
    if not value.isascii() or not value.isprintable() or " " in value:
        raise ValueError("The API key contains characters that are not allowed")
    return SecretStr(value)


Trimmed = StringConstraints(strip_whitespace=True, min_length=1)
ProviderLabel = Annotated[str, Trimmed, Field(max_length=60)]
BaseUrl = Annotated[str, Trimmed, Field(max_length=300), AfterValidator(_check_base_url)]
ModelName = Annotated[str, Trimmed, Field(max_length=100)]
ApiKey = Annotated[SecretStr, Field(max_length=500), AfterValidator(_check_key)]


class ProviderUpdate(BaseModel):
    """`light` handles extraction and metadata; `heavy` writes long-form content.

    Name and address are ignored for built-in providers.
    """

    name: ProviderLabel | None = None
    base_url: BaseUrl | None = None
    light_model: ModelName
    heavy_model: ModelName
    api_key: ApiKey | None = None


class ProviderCreate(ProviderUpdate):
    name: ProviderLabel
    base_url: BaseUrl


class SitePage(BaseModel):
    """A page on your website that the AI may suggest linking to."""

    title: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    description: str = Field(default="", max_length=300)


class AutomationConfig(BaseModel):
    """Workspace settings, stored as JSONB. Contains no secrets."""

    # Slugs of rows in ai_providers, where models and keys are kept.
    primary_provider: str = Field(default="gemini", max_length=30)
    secondary_provider: str = Field(default="grok", max_length=30)
    # Off by default: most providers have no free tier, so falling back costs money.
    fallback_enabled: bool = False

    max_output_tokens_light: int = Field(default=3000, ge=256, le=32000)
    max_output_tokens_heavy: int = Field(default=10000, ge=1024, le=64000)
    max_retries: int = Field(default=2, ge=0, le=5)
    timeout_seconds: int = Field(default=90, ge=10, le=300)

    # 0 disables a limit. Counted per UTC day.
    daily_request_limit: int = Field(default=200, ge=0)
    daily_token_limit: int = Field(default=500_000, ge=0)

    research_cache_days: int = Field(default=7, ge=0, le=90)
    response_cache_hours: int = Field(default=72, ge=0, le=720)
    max_sources: int = Field(default=5, ge=1, le=10)
    min_sources: int = Field(default=2, ge=1, le=10)
    min_facts: int = Field(default=4, ge=1, le=20)
    max_research_attempts: int = Field(default=2, ge=1, le=4)
    max_fact_corrections: int = Field(default=1, ge=0, le=3)
    max_quality_fixes: int = Field(default=2, ge=0, le=3)

    website_name: str = Field(default="", max_length=200)
    website_url: HttpUrl | None = None
    site_pages: list[SitePage] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _consistent(self) -> "AutomationConfig":
        if self.min_sources > self.max_sources:
            raise ValueError("min_sources cannot exceed max_sources")
        return self


class ProviderOut(BaseModel):
    slug: str
    name: str
    base_url: str
    light_model: str
    heavy_model: str
    is_builtin: bool
    configured: bool
    # unreadable: saved, but JWT_SECRET has changed since, so it must be entered again.
    key_source: Literal["saved", "environment", "none", "unreadable"]
    key_hint: str
    note: str


class ProviderTest(BaseModel):
    ok: bool
    message: str


class SettingsOut(BaseModel):
    config: AutomationConfig
    providers: list[ProviderOut]
    web_search_configured: bool
