from typing import Annotated

from fastapi import APIRouter, Cookie, Response

from app.api.deps import CurrentUser, Db
from app.core.config import get_settings
from app.core.security import create_access_token
from app.models import User
from app.schemas.api import AuthStatusOut, LoginIn, RegisterIn, TokenOut, UserOut
from app.services import audit_service, auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "refresh_token"
COOKIE_PATH = "/api/v1/auth"
RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE)]


def _respond(response: Response, user: User, refresh: str) -> TokenOut:
    """The refresh token travels only in an HttpOnly, same-site cookie."""
    cfg = get_settings()
    response.set_cookie(
        COOKIE,
        refresh,
        max_age=cfg.refresh_token_days * 86400,
        path=COOKIE_PATH,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="strict",
    )
    return TokenOut(access_token=create_access_token(user.id), expires_in=cfg.access_token_minutes * 60)


@router.get("/status")
def status(db: Db) -> AuthStatusOut:
    return AuthStatusOut(registration_open=auth_service.registration_open(db))


@router.post("/register", status_code=201)
def register(body: RegisterIn, response: Response, db: Db) -> TokenOut:
    user = auth_service.register(db, body.email, body.password, body.full_name)
    refresh = auth_service.issue_refresh(db, user.id)
    audit_service.record(db, user.id, "auth.register")
    db.commit()
    return _respond(response, user, refresh)


@router.post("/login")
def login(body: LoginIn, response: Response, db: Db) -> TokenOut:
    user = auth_service.authenticate(db, body.email, body.password)
    refresh = auth_service.issue_refresh(db, user.id)
    audit_service.record(db, user.id, "auth.login")
    db.commit()
    return _respond(response, user, refresh)


@router.post("/refresh")
def refresh(response: Response, db: Db, token: RefreshCookie = None) -> TokenOut:
    user, new_token = auth_service.rotate(db, token)
    db.commit()
    return _respond(response, user, new_token)


@router.post("/logout", status_code=204)
def logout(response: Response, db: Db, token: RefreshCookie = None) -> None:
    auth_service.logout(db, token)
    db.commit()
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return user
