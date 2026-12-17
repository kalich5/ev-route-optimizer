import uuid

from fastapi import APIRouter, HTTPException, status

from ev_api.http.deps import AdminUser, Db
from ev_api.modules.users import service
from ev_api.modules.users.models import User
from ev_api.modules.users.schemas import UserCreate, UserOut, UserUpdate

# Admin-only user management; there is no public signup.
router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(_: AdminUser, db: Db) -> list[User]:
    return service.list_users(db)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, _: AdminUser, db: Db) -> User:
    try:
        return service.create_user(db, body.email, body.display_name, body.password, body.role)
    except service.EmailTaken:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, admin: AdminUser, db: Db) -> User:
    try:
        user = service.update_user(db, admin, user_id, body.display_name, body.role, body.is_active)
    except service.SelfLockout:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Admins cannot demote or disable themselves"
        ) from None
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user
