from typing import Annotated

from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models import User
from app.models.enums import Role

_bearer = HTTPBearer(auto_error=False)

Db = Annotated[Session, Depends(get_db)]


def current_user(db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    if not credentials:
        raise Unauthorized("Sign in to continue.")
    user = db.get(User, decode_access_token(credentials.credentials))
    if not user or not user.is_active:
        raise Unauthorized("This account is disabled.")
    return user


def _require(*roles: Role):
    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise Forbidden("You do not have permission to do this.")
        return user

    return check


# Viewers read, editors create and publish, administrators also manage settings.
CurrentUser = Annotated[User, Depends(current_user)]
Editor = Annotated[User, Depends(_require(Role.admin, Role.editor))]
Admin = Annotated[User, Depends(_require(Role.admin))]

PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
