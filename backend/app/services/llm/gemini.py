import json

import httpx
import httpx2
from google import genai
from google.genai import errors, types

from app.services.llm.base import (
    ProviderConfigError,
    ProviderRequest,
    ProviderResponse,
    QuotaExhausted,
    RateLimited,
    TransientError,
)

_NETWORK_ERRORS = (httpx.HTTPError, httpx2.HTTPError, TimeoutError, ConnectionError)


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str):
        self._client = genai.Client(api_key=api_key)

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        config = types.GenerateContentConfig(
            system_instruction=request.system,
            max_output_tokens=request.max_output_tokens,
            response_mime_type="application/json",
            response_json_schema=request.json_schema,
            # Thinking is billed as output, so keep it at the lowest level that
            # every current Flash model accepts.
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            http_options=types.HttpOptions(timeout=int(request.timeout * 1000)),
        )
        try:
            result = self._client.models.generate_content(
                model=request.model, contents=request.prompt, config=config
            )
        except errors.APIError as exc:
            raise _translate(exc) from exc
        except _NETWORK_ERRORS as exc:
            raise TransientError(f"Gemini request failed: {type(exc).__name__}") from exc

        usage = result.usage_metadata
        output = None
        if usage and usage.candidates_token_count is not None:
            output = usage.candidates_token_count + (usage.thoughts_token_count or 0)
        reason = result.candidates[0].finish_reason if result.candidates else None
        return ProviderResponse(
            text=result.text or "",
            truncated=reason == types.FinishReason.MAX_TOKENS,
            input_tokens=usage.prompt_token_count if usage else None,
            output_tokens=output,
            cached_tokens=usage.cached_content_token_count if usage else None,
        )


def _translate(exc: errors.APIError):
    message = f"Gemini {exc.code} {exc.status}: {exc.message}"[:500]
    if exc.code == 429:
        # Google returns 429 for both cases; a per-day quotaId is the only hint.
        if "perday" in json.dumps(exc.details, default=str).lower():
            return QuotaExhausted(message)
        return RateLimited(message, retry_after=_retry_delay(exc.details))
    if exc.code == 402:
        return QuotaExhausted(message)
    if exc.code == 408 or (exc.code or 0) >= 500:
        return TransientError(message)
    return ProviderConfigError(message)


def _retry_delay(details) -> float | None:
    try:
        for item in details["error"]["details"]:
            if "retryDelay" in item:
                return float(str(item["retryDelay"]).rstrip("s"))
    except (KeyError, TypeError, ValueError):
        pass
    return None
