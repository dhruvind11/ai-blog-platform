"""xAI Grok through the Responses API."""

import httpx

from app.services.llm.base import (
    ProviderConfigError,
    ProviderRequest,
    ProviderResponse,
    QuotaExhausted,
    RateLimited,
    TransientError,
)


class GrokProvider:
    name = "grok"

    def __init__(self, api_key: str, base_url: str, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            transport=transport,
        )

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        body = {
            "model": request.model,
            "input": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.prompt},
            ],
            "max_output_tokens": request.max_output_tokens,
            "reasoning": {"effort": "low"},
            "text": {
                "format": {"type": "json_schema", "name": "result", "schema": request.json_schema}
            },
            "store": False,
        }
        try:
            response = self._client.post("/responses", json=body, timeout=request.timeout)
        except httpx.HTTPError as exc:
            raise TransientError(f"Grok request failed: {type(exc).__name__}") from exc
        if response.status_code != 200:
            raise _translate(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise TransientError("Grok returned a non-JSON response") from exc

        text = "".join(
            part.get("text", "")
            for item in data.get("output") or []
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        usage = data.get("usage") or {}
        # xAI's docs show both naming styles, so accept either.
        return ProviderResponse(
            text=text,
            truncated=data.get("status") == "incomplete",
            input_tokens=usage.get("input_tokens", usage.get("prompt_tokens")),
            output_tokens=usage.get("output_tokens", usage.get("completion_tokens")),
            cached_tokens=(usage.get("input_tokens_details") or {}).get("cached_tokens"),
        )


def _translate(response: httpx.Response):
    code = response.status_code
    body = response.text[:400]
    message = f"Grok {code}: {body}"
    out_of_credit = any(word in body.lower() for word in ("credit", "spending limit", "billing"))
    if code == 402 or (code in (403, 429) and out_of_credit):
        return QuotaExhausted(message)
    if code == 429:
        try:
            delay = float(response.headers.get("retry-after", ""))
        except ValueError:
            delay = None
        return RateLimited(message, retry_after=delay)
    if code == 408 or code >= 500:
        return TransientError(message)
    return ProviderConfigError(message)
