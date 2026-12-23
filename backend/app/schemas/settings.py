from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator

ProviderName = Literal["gemini", "grok"]


class ModelPair(BaseModel):
    """`light` handles extraction and metadata; `heavy` writes long-form content."""

    light: str = Field(min_length=1, max_length=100)
    heavy: str = Field(min_length=1, max_length=100)


class SitePage(BaseModel):
    """A page on your website that the AI may suggest linking to."""

    title: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    description: str = Field(default="", max_length=300)


class AutomationConfig(BaseModel):
    """Workspace settings, stored as JSONB. Contains no secrets."""

    primary_provider: ProviderName = "gemini"
    secondary_provider: ProviderName = "grok"
    # Off by default: xAI documents no free tier, so falling back costs money.
    fallback_enabled: bool = False
    gemini_models: ModelPair = ModelPair(light="gemini-3.5-flash-lite", heavy="gemini-3.8-flash")
    grok_models: ModelPair = ModelPair(light="grok-4.3", heavy="grok-4.3")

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

    website_name: str = Field(default="", max_length=200)
    website_url: HttpUrl | None = None
    site_pages: list[SitePage] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _consistent(self) -> "AutomationConfig":
        if self.min_sources > self.max_sources:
            raise ValueError("min_sources cannot exceed max_sources")
        return self


class ProviderStatus(BaseModel):
    name: ProviderName
    configured: bool
    free_tier_note: str


class SettingsOut(BaseModel):
    config: AutomationConfig
    providers: list[ProviderStatus]
    web_search_configured: bool
