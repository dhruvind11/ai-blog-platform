from fastapi import APIRouter

from app.api.deps import Admin, CurrentUser, Db
from app.schemas.settings import AutomationConfig, SettingsOut
from app.services import audit_service, settings_service

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
def read_settings(_: CurrentUser, db: Db) -> SettingsOut:
    """Says whether each API key is configured, never what it is."""
    return settings_service.describe(db)


@router.put("")
def save_settings(body: AutomationConfig, user: Admin, db: Db) -> SettingsOut:
    settings_service.save_config(db, body, user.id)
    audit_service.record(db, user.id, "settings.updated", "settings")
    db.commit()
    return settings_service.describe(db)
