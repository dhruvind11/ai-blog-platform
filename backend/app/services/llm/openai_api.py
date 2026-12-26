"""Providers that speak OpenAI's HTTP formats.

ResponsesProvider: OpenAI and xAI, through the Responses API.
ChatProvider: any other service with an OpenAI-compatible Chat Completions API.
"""

import json
import re
from typing import Any

import httpx

from app.services.llm.base import (
    ProviderConfigError,
    ProviderError,
    ProviderRequest,
    ProviderResponse,
    QuotaExhausted,
    RateLimited,
    TransientError,
)


class _HttpProvider:
    def __init__(
        self,
        name: str,
        label: str,
        api_key: str | None,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
    ):
        self.name = name
        self._label = label
        self._key = api_key
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            transport=transport,
        )

    def _post(self, path: str, body: dict, timeout: float) -> httpx.Response:
        try:
            return self._client.post(path, json=body, timeout=timeout)
        except httpx.HTTPError as exc:
            raise TransientError(f"{self._label} request failed: {type(exc).__name__}") from exc

    def _json(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            raise self._translate(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise TransientError(f"{self._label} returned a non-JSON response") from exc
        if not isinstance(data, dict):
            raise TransientError(f"{self._label} returned an unexpected response")
        return data

    def _redact(self, text: str) -> str:
        """Error bodies are logged and shown, and some services echo the key."""
        return (text.replace(self._key, "[key]") if self._key else text)[:400]

    def _translate(self, response: httpx.Response) -> ProviderError:
        code = response.status_code
        body = self._redact(response.text)
        message = f"{self._label} {code}: {body}"
        if code == 402 or (code in (403, 429) and _out_of_credit(response)):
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


def _out_of_credit(response: httpx.Response) -> bool:
    try:
        error = response.json()["error"]
        codes = f"{error.get('code')} {error.get('type')}".lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        codes = ""
    # Short-term limits often link to a billing page, so trust the code over the text.
    if "rate_limit" in codes or "slow_down" in codes:
        return False
    if any(word in codes for word in ("insufficient_quota", "credit", "spend_limit", "usage_limit")):
        return True
    return any(word in response.text.lower() for word in ("credit", "spending limit", "billing"))


class ResponsesProvider(_HttpProvider):
    def __init__(self, *args, strict: bool | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._strict = strict
        self._no_reasoning: set[str] = set()  # models that rejected the setting

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        output_format = {"type": "json_schema", "name": "result", "schema": request.json_schema}
        if self._strict is not None:
            output_format["strict"] = self._strict
        body = {
            "model": request.model,
            "input": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.prompt},
            ],
            "max_output_tokens": request.max_output_tokens,
            "text": {"format": output_format},
            "store": False,
        }
        if request.model not in self._no_reasoning:
            body["reasoning"] = {"effort": "low"}
        response = self._post("/responses", body, request.timeout)
        if response.status_code == 400 and "reasoning" in body and "reasoning" in response.text.lower():
            self._no_reasoning.add(request.model)
            del body["reasoning"]
            response = self._post("/responses", body, request.timeout)
        data = self._json(response)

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


# Compatible services differ in how much structured output they support.
_FORMATS = ("json_schema", "json_object", "none")


class ChatProvider(_HttpProvider):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._format: dict[str, int] = {}  # model -> index of the best format it accepted

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        # The schema is also in the prompt, because some services ignore response_format.
        system = (
            f"{request.system}\n\nReply with only a JSON object that matches this JSON schema:\n"
            f"{json.dumps(request.json_schema)}"
        )
        body = {
            "model": request.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": request.prompt}],
            "max_tokens": request.max_output_tokens,
        }
        level = self._format.get(request.model, 0)
        while True:
            body.pop("response_format", None)
            if _FORMATS[level] == "json_schema":
                schema = {"name": "result", "schema": request.json_schema}
                body["response_format"] = {"type": "json_schema", "json_schema": schema}
            elif _FORMATS[level] == "json_object":
                body["response_format"] = {"type": "json_object"}
            response = self._post("/chat/completions", body, request.timeout)
            rejected = response.status_code in (400, 422) and any(
                word in response.text.lower() for word in ("response_format", "json_schema", "json_object", "schema")
            )
            if not rejected or level == len(_FORMATS) - 1:
                break
            level += 1
        data = self._json(response)
        self._format[request.model] = level

        choices = data.get("choices")
        if not choices:  # some gateways report upstream failures with status 200
            raise TransientError(f"{self._label} returned no answer: {self._redact(response.text)}")
        content = (choices[0].get("message") or {}).get("content")
        usage = data.get("usage") or {}
        return ProviderResponse(
            text=_bare_json(content if isinstance(content, str) else ""),
            truncated=choices[0].get("finish_reason") == "length",
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
        )


def _bare_json(text: str) -> str:
    """Removes the reasoning and code fences that some models put around JSON."""
    text = re.sub(r"^\s*<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL)
    return fenced[1] if fenced else text
