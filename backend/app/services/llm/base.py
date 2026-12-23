"""Provider-neutral LLM contract."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel

Tier = Literal["light", "heavy"]


class ProviderError(Exception):
    """Base provider failure. `status` is stored in llm_usage_logs."""

    status = "error"
    retryable = False

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class TransientError(ProviderError):
    status = "transient_error"
    retryable = True


class RateLimited(ProviderError):
    status = "rate_limited"
    retryable = True


class QuotaExhausted(ProviderError):
    """Daily quota or credit is used up: waiting a few seconds will not help."""

    status = "quota_exhausted"


class ProviderConfigError(ProviderError):
    """Bad key, unknown model or rejected request."""

    status = "config_error"


@dataclass(frozen=True)
class ProviderRequest:
    model: str
    system: str
    prompt: str
    json_schema: dict[str, Any]
    max_output_tokens: int
    timeout: float


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    truncated: bool = False
    # None means the provider did not report it. Never estimate these.
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None


class LLMProvider(Protocol):
    name: str

    def generate(self, request: ProviderRequest) -> ProviderResponse: ...


# Validation-only keywords: dropped to save prompt tokens and avoid provider
# rejections. Pydantic still enforces them on the response.
_DROP = {"title", "default", "minLength", "maxLength", "pattern", "format"}


def compact_schema(model: type[BaseModel]) -> dict[str, Any]:
    def clean(node: Any) -> Any:
        if isinstance(node, list):
            return [clean(n) for n in node]
        if not isinstance(node, dict):
            return node
        out = {}
        for key, value in node.items():
            if key in ("properties", "$defs"):  # keys here are names, not keywords
                out[key] = {name: clean(sub) for name, sub in value.items()}
            elif key not in _DROP:
                out[key] = clean(value)
        return out

    return clean(model.model_json_schema())
