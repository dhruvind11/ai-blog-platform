import uuid

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session, user_id: uuid.UUID | None, action: str, entity_type: str = "", entity_id="", **detail
) -> None:
    """Adds an audit row to the caller's transaction. Never pass secrets in `detail`."""
    db.add(
        AuditLog(
            user_id=user_id, action=action, entity_type=entity_type, entity_id=str(entity_id), detail=detail
        )
    )
