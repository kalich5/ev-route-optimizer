from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Response, status

from ev_api.http.deps import SESSION_COOKIE, CurrentUser, Db
from ev_api.modules.users import service
from ev_api.modules.users.models import User
from ev_api.modules.users.schemas import LoginIn, PasswordChange, UserOut
from ev_api.settings import settings

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(service.SESSION_TTL.total_seconds()),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, db: Db, response: Response) -> User:
    try:
        user = service.authenticate(db, body.email, body.password)
    except service.LoginLocked:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed logins, try again later"
        ) from None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    _set_session_cookie(response, service.create_session(db, user))
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    db: Db,
    response: Response,
    ev_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> None:
    if ev_session:
        service.delete_session(db, ev_session)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: PasswordChange, user: CurrentUser, db: Db, response: Response) -> None:
    try:
        token = service.change_password(db, user, body.current_password, body.new_password)
    except service.WrongPassword:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is wrong") from None
    _set_session_cookie(response, token)
