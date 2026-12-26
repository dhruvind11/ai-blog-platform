import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import BlogAutomationSettings
from app.schemas.settings import AutomationConfig, SettingsOut
from app.services import provider_service


def get_config(db: Session) -> AutomationConfig:
    stored = db.scalar(
        select(BlogAutomationSettings.config).where(BlogAutomationSettings.key == "default")
    )
    return AutomationConfig.model_validate(stored or {})


def save_config(db: Session, config: AutomationConfig, user_id: uuid.UUID) -> None:
    payload = config.model_dump(mode="json")
    stmt = insert(BlogAutomationSettings).values(
        id=uuid.uuid4(), key="default", config=payload, updated_by=user_id
    )
    db.execute(
        stmt.on_conflict_do_update(index_elements=["key"], set_={"config": payload, "updated_by": user_id})
    )


def describe(db: Session, include_hint: bool = False) -> SettingsOut:
    return SettingsOut(
        config=get_config(db),
        providers=provider_service.describe_all(db, include_hint),
        web_search_configured=get_settings().tavily_api_key is not None,
    )
