import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized
from app.core.security import hash_password, hash_token, new_refresh_token, verify_password
from app.models import RefreshToken, User, UserSettings
from app.models.enums import Role
from app.services import audit_service

# Two tabs can refresh at once. Within this window a just-rotated token is
# accepted again instead of being treated as stolen.
ROTATION_GRACE = timedelta(seconds=20)


def registration_open(db: Session) -> bool:
    return get_settings().allow_registration or db.scalar(select(func.count(User.id))) == 0


def register(db: Session, email: str, password: str, full_name: str) -> User:
    """The first account becomes the administrator. Later sign-ups start read-only."""
    db.execute(text("SELECT pg_advisory_xact_lock(727001)"))  # only one first user
    if not registration_open(db):
        raise Forbidden("Registration is closed. Ask an administrator for an account.")
    first = db.scalar(select(func.count(User.id))) == 0
    return create_user(db, email, password, full_name, Role.admin if first else Role.viewer)


def create_user(db: Session, email: str, password: str, full_name: str, role: str) -> User:
    user = User(
        email=email.lower(),
        password_hash=hash_password(password),
        full_name=full_name,
        role=role,
        settings=UserSettings(),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("An account with this email already exists.") from exc
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if not verify_password(password, user.password_hash if user else None) or not user.is_active:
        audit_service.record(db, None, "auth.login_failed")
        db.commit()
        raise Unauthorized("Incorrect email or password.")
    return user


def issue_refresh(db: Session, user_id: uuid.UUID, family: uuid.UUID | None = None) -> str:
    token = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family or uuid.uuid4(),
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days),
        )
    )
    db.flush()
    return token


def rotate(db: Session, token: str | None) -> tuple[User, str]:
    now = datetime.now(UTC)
    row = token and db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(token)).with_for_update()
    )
    if not row or row.revoked_at or row.expires_at <= now:
        raise Unauthorized("Your session has expired. Sign in again.")
    if row.rotated_at and now - row.rotated_at > ROTATION_GRACE:
        # Reuse of an old token suggests theft, so end every session in the family.
        _revoke_family(db, row.family_id)
        audit_service.record(db, row.user_id, "auth.refresh_reuse_detected")
        db.commit()
        raise Unauthorized("Your session has expired. Sign in again.")
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise Unauthorized("This account is disabled.")
    row.rotated_at = row.rotated_at or now
    return user, issue_refresh(db, user.id, row.family_id)


def logout(db: Session, token: str | None) -> None:
    if token and (row := db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(token)))):
        _revoke_family(db, row.family_id)


def _revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def revoke_all(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def change_password(db: Session, user: User, current: str, new: str) -> None:
    if not verify_password(current, user.password_hash):
        raise Forbidden("Your current password is incorrect.")
    user.password_hash = hash_password(new)
    revoke_all(db, user.id)


def update_user(db: Session, actor: User, user_id: uuid.UUID, changes: dict) -> User:
    user = db.get(User, user_id)
    if not user:
        raise NotFound("User not found")
    demoting = changes.get("role", user.role) != Role.admin or changes.get("is_active") is False
    if user.id == actor.id and demoting:
        raise Conflict("You cannot remove your own administrator access.")
    for key, value in changes.items():
        setattr(user, key, value)
    if changes.get("is_active") is False:
        revoke_all(db, user.id)
    db.flush()
    return user
