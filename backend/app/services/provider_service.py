"""AI providers: built-in ones plus any OpenAI-compatible service an administrator adds.

Keys saved in the app are encrypted and win over keys from the environment.
"""

import uuid
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.security import decrypt_secret, encrypt_secret
from app.core.text import slugify
from app.models import AIProvider
from app.schemas.settings import AutomationConfig, ProviderCreate, ProviderOut, ProviderUpdate, is_local_url

BUILTIN = [
    dict(slug="gemini", name="Google Gemini", kind="gemini", light_model="gemini-3.5-flash-lite", heavy_model="gemini-3.8-flash"),
    dict(slug="openai", name="OpenAI GPT", kind="responses", light_model="gpt-6-luna", heavy_model="gpt-6.1-terra"),
    dict(slug="grok", name="xAI Grok", kind="responses", light_model="grok-4.3", heavy_model="grok-4.3"),
]
NOTES = {
    "gemini": "Flash models have a rate-limited free tier. Google may use free-tier content to improve its products.",
    "openai": "API calls are billed to your OpenAI account. A ChatGPT subscription does not include them.",
    "grok": "xAI's documentation lists no free API tier, so calls are normally billed.",
}


@dataclass(frozen=True)
class Connection:
    """Everything needed to call a provider. Never return this from the API."""

    slug: str
    name: str
    kind: str
    base_url: str
    light_model: str
    heavy_model: str
    api_key: str | None = field(repr=False)

    @property
    def configured(self) -> bool:
        # Servers on this machine, such as Ollama, often need no key.
        return bool(self.api_key) or (self.kind == "chat" and is_local_url(self.base_url))


def seed(db: Session) -> None:
    """Adds missing built-in providers without overwriting an administrator's changes."""
    for provider in BUILTIN:
        values = {"id": uuid.uuid4(), "is_builtin": True, **provider}
        db.execute(insert(AIProvider).values(**values).on_conflict_do_nothing(index_elements=["slug"]))


def _environment_key(slug: str) -> str | None:
    env = get_settings()
    key = {"gemini": env.gemini_api_key, "openai": env.openai_api_key, "grok": env.xai_api_key}.get(slug)
    return key.get_secret_value() if key else None


def _connection(row: AIProvider) -> Connection:
    base_url = row.base_url
    if row.is_builtin:
        base_url = {"openai": "https://api.openai.com/v1", "grok": get_settings().xai_base_url}.get(row.slug, "")
    key = decrypt_secret(row.encrypted_key) if row.encrypted_key else _environment_key(row.slug) if row.is_builtin else None
    return Connection(row.slug, row.name, row.kind, base_url, row.light_model, row.heavy_model, key)


def _rows(db: Session) -> list[AIProvider]:
    order = {p["slug"]: i for i, p in enumerate(BUILTIN)}
    return sorted(db.scalars(select(AIProvider)), key=lambda p: (order.get(p.slug, len(order)), p.name.lower()))


def connections(db: Session) -> dict[str, Connection]:
    return {row.slug: _connection(row) for row in _rows(db)}


def _describe(row: AIProvider, include_hint: bool) -> ProviderOut:
    connection = _connection(row)
    if row.encrypted_key:
        source = "saved" if connection.api_key else "unreadable"
    else:
        source = "environment" if connection.api_key else "none"
    return ProviderOut(
        slug=row.slug,
        name=row.name,
        base_url=connection.base_url,
        light_model=row.light_model,
        heavy_model=row.heavy_model,
        is_builtin=row.is_builtin,
        configured=connection.configured,
        key_source=source,
        key_hint=row.key_hint if include_hint and source == "saved" else "",
        note=NOTES.get(row.slug, ""),
    )


def describe_all(db: Session, include_hint: bool = False) -> list[ProviderOut]:
    return [_describe(row, include_hint) for row in _rows(db)]


def _find(db: Session, slug: str) -> AIProvider:
    row = db.scalar(select(AIProvider).where(AIProvider.slug == slug))
    if not row:
        raise NotFound("Provider not found.")
    return row


def connection(db: Session, slug: str) -> Connection:
    return _connection(_find(db, slug))


def _set_key(row: AIProvider, key: str | None) -> None:
    row.encrypted_key = encrypt_secret(key) if key else None
    # Short keys get no hint: four characters would give too much away.
    row.key_hint = key[-4:] if key and len(key) >= 16 else ""


def create(db: Session, body: ProviderCreate) -> AIProvider:
    taken = set(db.scalars(select(AIProvider.slug)))
    base = slugify(body.name, 26).strip("-") or "provider"
    slug = next(s for s in (base, *(f"{base}-{n}" for n in range(2, 1000))) if s not in taken)
    row = AIProvider(
        slug=slug, name=body.name, kind="chat", base_url=body.base_url,
        light_model=body.light_model, heavy_model=body.heavy_model, is_builtin=False,
    )
    _set_key(row, body.api_key.get_secret_value() if body.api_key else None)
    db.add(row)
    db.flush()
    return row


def update(db: Session, slug: str, body: ProviderUpdate) -> AIProvider:
    row = _find(db, slug)
    if not row.is_builtin:
        if body.name:
            row.name = body.name
        if body.base_url and body.base_url != row.base_url:
            old, new = urlsplit(row.base_url), urlsplit(body.base_url)
            # Never send a saved key to a different server than it was entered for.
            if row.encrypted_key and not body.api_key and (old.scheme, old.netloc) != (new.scheme, new.netloc):
                raise Unprocessable("Enter the API key again, because the server address changed.")
            row.base_url = body.base_url
    row.light_model, row.heavy_model = body.light_model, body.heavy_model
    if body.api_key:
        _set_key(row, body.api_key.get_secret_value())
    return row


def remove_key(db: Session, slug: str) -> None:
    _set_key(_find(db, slug), None)


def delete(db: Session, slug: str, config: AutomationConfig) -> None:
    row = _find(db, slug)
    if row.is_builtin:
        raise Conflict("Built-in providers cannot be deleted. Remove the key instead.")
    if slug in (config.primary_provider, config.secondary_provider):
        raise Conflict(f"{row.name} is your primary or fallback provider. Choose another one first.")
    db.delete(row)


def check_choices(db: Session, config: AutomationConfig) -> None:
    known = set(db.scalars(select(AIProvider.slug)))
    for slug in (config.primary_provider, config.secondary_provider):
        if slug not in known:
            raise Unprocessable(f"Unknown provider: {slug}")
