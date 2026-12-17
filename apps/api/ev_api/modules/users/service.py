import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.users.models import Role, User, UserSession

log = logging.getLogger("ev_api.auth")

SESSION_TTL = timedelta(days=30)
MAX_FAILED_LOGINS = 5
FAILED_LOGIN_WINDOW = timedelta(minutes=15)

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-password")
# shortcut: in-memory per-email lockout, per process and lost on restart; move to Redis/DB
# once ev-api runs more than one process.
_failed_logins: dict[str, list[datetime]] = {}


class LoginLocked(Exception):
    pass


class EmailTaken(Exception):
    pass


class WrongPassword(Exception):
    pass


class SelfLockout(Exception):
    """An admin tried to disable or demote their own account."""


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _record_failure(email: str, recent: list[datetime], now: datetime) -> None:
    _failed_logins[email] = [*recent, now]
    # Drop stale emails so random-email login attempts cannot grow the dict forever.
    for key in [k for k, times in _failed_logins.items() if now - times[-1] >= FAILED_LOGIN_WINDOW]:
        del _failed_logins[key]


def authenticate(db: Session, email: str, password: str) -> User | None:
    email = normalize_email(email)
    now = utcnow()
    recent = [t for t in _failed_logins.get(email, []) if now - t < FAILED_LOGIN_WINDOW]
    if len(recent) >= MAX_FAILED_LOGINS:
        log.warning("login locked email=%s", email)
        raise LoginLocked

    user = db.scalar(select(User).where(User.email == email))
    # Always run argon2 so unknown emails take as long as wrong passwords.
    password_ok = _verify(user.password_hash if user else _DUMMY_HASH, password)
    if user is None or not user.is_active or not password_ok:
        _record_failure(email, recent, now)
        log.warning("login failed email=%s", email)
        return None

    _failed_logins.pop(email, None)
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        db.commit()
    log.info("login ok user=%s", user.id)
    return user


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=_token_hash(token), user_id=user.id, expires_at=utcnow() + SESSION_TTL
        )
    )
    db.commit()
    return token


def user_for_session(db: Session, token: str) -> User | None:
    return db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            UserSession.token_hash == _token_hash(token),
            UserSession.expires_at > utcnow(),
            User.is_active.is_(True),
        )
    )


def delete_session(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == _token_hash(token)))
    db.commit()


def _delete_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))


def create_user(db: Session, email: str, display_name: str, password: str, role: Role) -> User:
    email = normalize_email(email)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise EmailTaken
    user = User(
        email=email, display_name=display_name, password_hash=hash_password(password), role=role
    )
    db.add(user)
    db.commit()
    log.info("user created user=%s role=%s", user.id, role)
    return user


def list_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).order_by(User.created_at)))


def display_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return dict(db.execute(select(User.id, User.display_name).where(User.id.in_(ids))).all())


def update_user(
    db: Session,
    actor: User,
    user_id: uuid.UUID,
    display_name: str | None,
    role: Role | None,
    is_active: bool | None,
) -> User | None:
    if user_id == actor.id and (is_active is False or role not in (None, actor.role)):
        raise SelfLockout
    user = db.get(User, user_id)
    if user is None:
        return None
    if display_name is not None:
        user.display_name = display_name
    if role is not None:
        user.role = role
    if is_active is not None:
        user.is_active = is_active
        if not is_active:
            _delete_all_sessions(db, user.id)
    db.commit()
    log.info("user updated user=%s role=%s active=%s", user.id, user.role, user.is_active)
    return user


def change_password(db: Session, user: User, current: str, new: str) -> str:
    """Sets a new password, ends all the user's sessions and returns a fresh session token."""
    if not _verify(user.password_hash, current):
        raise WrongPassword
    user.password_hash = hash_password(new)
    _delete_all_sessions(db, user.id)
    db.commit()
    log.info("password changed user=%s", user.id)
    return create_session(db, user)
