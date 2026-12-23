import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import Admin, CurrentUser, Db, PageNumber, PageSize
from app.models import AuditLog, User
from app.schemas.api import (
    AuditOut,
    Page,
    PasswordIn,
    Preferences,
    ProfileIn,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import audit_service, auth_service
from app.services.article_service import paginate

router = APIRouter(prefix="/users", tags=["users"])


@router.put("/me")
def update_profile(body: ProfileIn, user: CurrentUser, db: Db) -> UserOut:
    user.full_name = body.full_name
    db.commit()
    return user


@router.post("/me/password", status_code=204)
def change_password(body: PasswordIn, user: CurrentUser, db: Db) -> None:
    """Signs out every session, including this one once its access token expires."""
    auth_service.change_password(db, user, body.current_password, body.new_password)
    audit_service.record(db, user.id, "user.password_changed")
    db.commit()


@router.get("/me/preferences")
def get_preferences(user: CurrentUser) -> Preferences:
    return user.settings


@router.put("/me/preferences")
def save_preferences(body: Preferences, user: CurrentUser, db: Db) -> Preferences:
    for key, value in body.model_dump().items():
        setattr(user.settings, key, value)
    db.commit()
    return user.settings


@router.get("")
def list_users(_: Admin, db: Db) -> list[UserOut]:
    return list(db.scalars(select(User).order_by(User.created_at)))


@router.post("", status_code=201)
def create_user(body: UserCreate, admin: Admin, db: Db) -> UserOut:
    user = auth_service.create_user(db, body.email, body.password, body.full_name, body.role)
    audit_service.record(db, admin.id, "user.created", "user", user.id, role=body.role)
    db.commit()
    return user


@router.patch("/{user_id}")
def update_user(user_id: uuid.UUID, body: UserUpdate, admin: Admin, db: Db) -> UserOut:
    changes = body.model_dump(exclude_none=True)
    user = auth_service.update_user(db, admin, user_id, changes)
    audit_service.record(db, admin.id, "user.updated", "user", user.id, **changes)
    db.commit()
    return user


@router.get("/audit-log")
def audit_log(_: Admin, db: Db, page: PageNumber = 1, size: PageSize = 25) -> Page[AuditOut]:
    return paginate(db, select(AuditLog).order_by(AuditLog.created_at.desc()), page, size)
