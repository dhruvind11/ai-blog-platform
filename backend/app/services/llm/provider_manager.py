"""The only way agents reach an LLM.

Handles provider and model selection, response caching, daily limits, bounded
retries, quota cooldowns, opt-in fallback, output validation and usage logging.
"""

import hashlib
import json
import logging
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.errors import LLMUnavailable, UsageLimitReached
from app.database.session import session_scope
from app.models import LLMUsageLog
from app.schemas.settings import AutomationConfig
from app.services import cache_service, settings_service
from app.services.llm.base import (
    LLMProvider,
    ProviderError,
    ProviderRequest,
    ProviderResponse,
    QuotaExhausted,
    RateLimited,
    Tier,
    compact_schema,
)
from app.services.llm.gemini import GeminiProvider
from app.services.llm.grok import GrokProvider
from app.services.llm.pricing import estimate_cost

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

# Set by the workflow runner so usage is attributed without threading an id
# through every agent. Unset means an interactive request: keep waits short.
current_workflow: ContextVar[uuid.UUID | None] = ContextVar("current_workflow", default=None)

QUOTA_COOLDOWN_SECONDS = 3600
MAX_WAIT_BACKGROUND = 65.0
MAX_WAIT_INTERACTIVE = 8.0


class InvalidOutput(ProviderError):
    status = "invalid_output"
    retryable = True


class ProviderManager:
    def __init__(self, providers: dict[str, LLMProvider] | None = None):
        self._providers = providers if providers is not None else _providers_from_env()

    def generate(
        self,
        *,
        agent: str,
        system: str,
        prompt: str,
        schema: type[T],
        tier: Tier = "light",
        max_output_tokens: int | None = None,
        use_cache: bool = True,
    ) -> T:
        with session_scope() as db:
            cfg = settings_service.get_config(db)

        candidates = self._candidates(cfg, tier)
        json_schema = compact_schema(schema)
        default_max = cfg.max_output_tokens_heavy if tier == "heavy" else cfg.max_output_tokens_light
        max_tokens = min(max_output_tokens or default_max, default_max)
        cache_key = _cache_key(candidates[0][1], system, prompt, json_schema)

        if use_cache and (hit := cache_service.get(cache_key)) is not None:
            _record(candidates[0][0].name, candidates[0][1], agent, "cache_hit")
            return schema.model_validate(hit)

        failures: list[str] = []
        for provider, model in candidates:
            if cache_service.get(_cooldown_key(provider.name, model)):
                failures.append(f"{provider.name}: quota exhausted recently, cooling down")
                continue
            request = ProviderRequest(
                model, system, prompt, json_schema, max_tokens, float(cfg.timeout_seconds)
            )
            try:
                result = self._attempt(provider, request, schema, agent, cfg)
            except ProviderError as exc:
                failures.append(f"{provider.name}: {exc}")
                continue
            cache_service.put(
                cache_key, result.model_dump(mode="json"), cfg.response_cache_hours * 3600
            )
            return result
        raise LLMUnavailable("No AI provider could complete this request. " + " | ".join(failures))

    def _candidates(self, cfg: AutomationConfig, tier: Tier) -> list[tuple[LLMProvider, str]]:
        order = [cfg.primary_provider]
        if cfg.fallback_enabled and cfg.secondary_provider != cfg.primary_provider:
            order.append(cfg.secondary_provider)
        models = {"gemini": cfg.gemini_models, "grok": cfg.grok_models}
        found = [
            (self._providers[name], getattr(models[name], tier))
            for name in order
            if name in self._providers
        ]
        if not found:
            raise LLMUnavailable(
                f"No API key is configured for {' or '.join(order)}. "
                "Set GEMINI_API_KEY (or XAI_API_KEY) on the backend."
            )
        return found

    def _attempt(
        self,
        provider: LLMProvider,
        request: ProviderRequest,
        schema: type[T],
        agent: str,
        cfg: AutomationConfig,
    ) -> T:
        max_wait = MAX_WAIT_BACKGROUND if current_workflow.get() else MAX_WAIT_INTERACTIVE
        for attempt in range(cfg.max_retries + 1):
            _enforce_limits(cfg)
            started = time.monotonic()
            response: ProviderResponse | None = None
            try:
                response = provider.generate(request)
                result = _parse(response, schema)
            except ProviderError as exc:
                latency = int((time.monotonic() - started) * 1000)
                _record(provider.name, request.model, agent, exc.status, response, latency, attempt, str(exc))
                if isinstance(exc, QuotaExhausted):
                    cache_service.put(
                        _cooldown_key(provider.name, request.model), True, QUOTA_COOLDOWN_SECONDS
                    )
                if not exc.retryable or attempt == cfg.max_retries:
                    raise
                if isinstance(exc, InvalidOutput):
                    request = _repair(request, exc, response, cfg)
                    continue
                wait = exc.retry_after or 2.0 * 2**attempt
                if wait > max_wait:
                    if isinstance(exc, RateLimited):
                        raise  # the provider asked for longer than we can wait
                    wait = max_wait
                time.sleep(wait)
            else:
                latency = int((time.monotonic() - started) * 1000)
                _record(provider.name, request.model, agent, "success", response, latency, attempt)
                return result
        raise AssertionError("unreachable")


def _parse(response: ProviderResponse, schema: type[T]) -> T:
    if response.truncated:
        raise InvalidOutput("Output was cut off at the token limit")
    try:
        return schema.model_validate_json(response.text)
    except ValidationError as exc:
        issues = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'root'}: {e['msg']}" for e in exc.errors()[:5]
        )
        raise InvalidOutput(f"Output did not match the schema ({issues})") from exc


def _repair(
    request: ProviderRequest, exc: InvalidOutput, response: ProviderResponse | None, cfg: AutomationConfig
) -> ProviderRequest:
    max_tokens, prompt = request.max_output_tokens, request.prompt
    if response and response.truncated:
        max_tokens = min(max_tokens * 2, cfg.max_output_tokens_heavy * 2)
    elif "\n\nPrevious attempt failed:" not in prompt:
        prompt += f"\n\nPrevious attempt failed: {exc}. Return valid JSON matching the schema."
    return ProviderRequest(
        request.model, request.system, prompt, request.json_schema, max_tokens, request.timeout
    )


def _enforce_limits(cfg: AutomationConfig) -> None:
    if not cfg.daily_request_limit and not cfg.daily_token_limit:
        return
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    tokens = func.coalesce(LLMUsageLog.input_tokens, 0) + func.coalesce(LLMUsageLog.output_tokens, 0)
    with session_scope() as db:
        requests, used = db.execute(
            select(func.count(), func.coalesce(func.sum(tokens), 0)).where(
                LLMUsageLog.created_at >= midnight, LLMUsageLog.status != "cache_hit"
            )
        ).one()
    if cfg.daily_request_limit and requests >= cfg.daily_request_limit:
        raise UsageLimitReached(f"Daily AI request limit reached ({cfg.daily_request_limit}).")
    if cfg.daily_token_limit and used >= cfg.daily_token_limit:
        raise UsageLimitReached(f"Daily AI token limit reached ({cfg.daily_token_limit:,}).")


def _record(
    provider: str,
    model: str,
    agent: str,
    status: str,
    response: ProviderResponse | None = None,
    latency_ms: int = 0,
    retry_count: int = 0,
    error: str = "",
) -> None:
    """Uses its own transaction, so usage survives a rollback in the caller."""
    tokens_in = response.input_tokens if response else None
    tokens_out = response.output_tokens if response else None
    try:
        with session_scope() as db:
            db.add(
                LLMUsageLog(
                    provider=provider,
                    model=model,
                    agent=agent,
                    workflow_id=current_workflow.get(),
                    input_tokens=tokens_in,
                    output_tokens=tokens_out,
                    cached_tokens=response.cached_tokens if response else None,
                    estimated_cost_usd=estimate_cost(model, tokens_in, tokens_out),
                    latency_ms=latency_ms,
                    retry_count=retry_count,
                    status=status,
                    error=error[:1000],
                )
            )
    except Exception:
        log.exception("Could not record LLM usage")


def _cache_key(model: str, system: str, prompt: str, schema: dict) -> str:
    raw = json.dumps([model, system, prompt, schema], sort_keys=True)
    return "llm:resp:" + hashlib.sha256(raw.encode()).hexdigest()


def _cooldown_key(provider: str, model: str) -> str:
    return f"llm:cooldown:{provider}:{model}"


def _providers_from_env() -> dict[str, LLMProvider]:
    env = get_settings()
    providers: dict[str, LLMProvider] = {}
    if env.gemini_api_key:
        providers["gemini"] = GeminiProvider(env.gemini_api_key.get_secret_value())
    if env.xai_api_key:
        providers["grok"] = GrokProvider(env.xai_api_key.get_secret_value(), env.xai_base_url)
    return providers


_manager: ProviderManager | None = None


def get_llm() -> ProviderManager:
    global _manager
    if _manager is None:
        _manager = ProviderManager()
    return _manager


def set_llm(manager: ProviderManager | None) -> None:
    """Swap the manager, for tests."""
    global _manager
    _manager = manager
