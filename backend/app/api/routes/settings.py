from fastapi import APIRouter

from app.api.deps import Admin, CurrentUser, Db
from app.core.errors import LLMUnavailable
from app.models.enums import Role
from app.schemas.settings import AutomationConfig, ProviderCreate, ProviderTest, ProviderUpdate, SettingsOut
from app.services import audit_service, provider_service, settings_service
from app.services.llm import provider_manager
from app.services.llm.base import ProviderError

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
def read_settings(user: CurrentUser, db: Db) -> SettingsOut:
    """Says whether each API key is configured, never what it is."""
    return settings_service.describe(db, include_hint=user.role == Role.admin)


@router.put("")
def save_settings(body: AutomationConfig, user: Admin, db: Db) -> SettingsOut:
    provider_service.check_choices(db, body)
    settings_service.save_config(db, body, user.id)
    audit_service.record(db, user.id, "settings.updated", "settings")
    db.commit()
    return settings_service.describe(db, include_hint=True)


@router.post("/providers", status_code=201)
def add_provider(body: ProviderCreate, user: Admin, db: Db) -> SettingsOut:
    row = provider_service.create(db, body)
    audit_service.record(db, user.id, "provider.created", "provider", row.slug, base_url=row.base_url)
    db.commit()
    return settings_service.describe(db, include_hint=True)


@router.put("/providers/{slug}")
def update_provider(slug: str, body: ProviderUpdate, user: Admin, db: Db) -> SettingsOut:
    provider_service.update(db, slug, body)
    audit_service.record(db, user.id, "provider.updated", "provider", slug, key_changed=body.api_key is not None)
    db.commit()
    if body.api_key:
        provider_manager.clear_cooldown(provider_service.connection(db, slug))
    return settings_service.describe(db, include_hint=True)


@router.delete("/providers/{slug}/key")
def remove_provider_key(slug: str, user: Admin, db: Db) -> SettingsOut:
    """Removes a key saved in the app. A key set in the environment then applies again."""
    provider_service.remove_key(db, slug)
    audit_service.record(db, user.id, "provider.key_removed", "provider", slug)
    db.commit()
    return settings_service.describe(db, include_hint=True)


@router.delete("/providers/{slug}", status_code=204)
def delete_provider(slug: str, user: Admin, db: Db) -> None:
    provider_service.delete(db, slug, settings_service.get_config(db))
    audit_service.record(db, user.id, "provider.deleted", "provider", slug)
    db.commit()


@router.post("/providers/{slug}/test")
def test_provider(slug: str, _: Admin, db: Db) -> ProviderTest:
    """Sends one tiny request per model, which may be billed."""
    connection = provider_service.connection(db, slug)
    if not connection.configured:
        raise LLMUnavailable(f"No API key is set for {connection.name}.")
    try:
        provider_manager.test_connection(connection)
    except ProviderError as exc:
        return ProviderTest(ok=False, message=str(exc))
    return ProviderTest(ok=True, message=f"{connection.name} is working.")
