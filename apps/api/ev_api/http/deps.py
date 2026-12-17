from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ev_api.db import get_db
from ev_api.modules.users import service
from ev_api.modules.users.models import Role, User

SESSION_COOKIE = "ev_session"

Db = Annotated[Session, Depends(get_db)]


def current_user(
    db: Db, ev_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None
) -> User:
    user = service.user_for_session(db, ev_session) if ev_session else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def admin_user(user: CurrentUser) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin only")
    return user


AdminUser = Annotated[User, Depends(admin_user)]
