import base64
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.core.errors import Unauthorized

_hasher = PasswordHash.recommended()
# Verified when the email is unknown, so login timing does not reveal accounts.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    ok = _hasher.verify(password, hashed or _DUMMY_HASH)
    return ok and hashed is not None


def create_access_token(user_id: uuid.UUID) -> str:
    cfg = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=cfg.access_token_minutes),
    }
    return jwt.encode(payload, cfg.jwt_secret.get_secret_value(), algorithm="HS256")


def decode_access_token(token: str) -> uuid.UUID:
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
        if payload.get("type") != "access":
            raise Unauthorized("Invalid token")
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise Unauthorized("Invalid or expired token") from exc


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _cipher() -> Fernet:
    """Derived from JWT_SECRET, so a leaked database alone does not reveal saved keys."""
    kdf = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"ai-provider-keys")
    return Fernet(base64.urlsafe_b64encode(kdf.derive(get_settings().jwt_secret.get_secret_value().encode())))


def encrypt_secret(value: str) -> str:
    return _cipher().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str | None:
    """None when JWT_SECRET changed since the value was saved."""
    try:
        return _cipher().decrypt(token.encode()).decode()
    except InvalidToken:
        return None
