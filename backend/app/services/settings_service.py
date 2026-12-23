import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import BlogAutomationSettings
from app.schemas.settings import AutomationConfig, ProviderStatus, SettingsOut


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


def describe(db: Session) -> SettingsOut:
    env = get_settings()
    return SettingsOut(
        config=get_config(db),
        providers=[
            ProviderStatus(
                name="gemini",
                configured=env.gemini_api_key is not None,
                free_tier_note="Flash models have a rate-limited free tier. Google may use free-tier "
                "content to improve its products.",
            ),
            ProviderStatus(
                name="grok",
                configured=env.xai_api_key is not None,
                free_tier_note="xAI's documentation lists no free API tier, so calls are normally billed.",
            ),
        ],
        web_search_configured=env.tavily_api_key is not None,
    )
