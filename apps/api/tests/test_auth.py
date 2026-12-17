from collections.abc import Callable
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.users.models import User, UserSession
from ev_api.modules.users.service import FAILED_LOGIN_WINDOW, MAX_FAILED_LOGINS, _failed_logins
from tests.conftest import PASSWORD, login


def test_login_me_logout(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("anna@example.com")

    body = {"email": " Anna@Example.com ", "password": PASSWORD}
    response = client.post("/auth/login", json=body)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie

    assert client.get("/auth/me").json()["email"] == "anna@example.com"
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401


def test_logout_invalidates_session_server_side(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user("anna@example.com")
    login(client, "anna@example.com")
    token = client.cookies["ev_session"]
    client.post("/auth/logout")

    client.cookies.set("ev_session", token)  # replaying the old cookie must not work
    assert client.get("/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_look_the_same(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user("anna@example.com")
    wrong = client.post("/auth/login", json={"email": "anna@example.com", "password": "nope"})
    unknown = client.post("/auth/login", json={"email": "who@example.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


def test_lockout_after_repeated_failures(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user("anna@example.com")
    for _ in range(MAX_FAILED_LOGINS):
        client.post("/auth/login", json={"email": "anna@example.com", "password": "nope"})

    locked = client.post("/auth/login", json={"email": "anna@example.com", "password": PASSWORD})
    assert locked.status_code == 429


def test_expired_session_rejected(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    make_user("anna@example.com")
    login(client, "anna@example.com")
    db.execute(update(UserSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert client.get("/auth/me").status_code == 401


def test_inactive_user_cannot_log_in(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    user = make_user("anna@example.com")
    user.is_active = False
    db.commit()
    response = client.post("/auth/login", json={"email": "anna@example.com", "password": PASSWORD})
    assert response.status_code == 401


def test_change_password_signs_out_other_sessions(
    client_factory: Callable[[], TestClient], make_user: Callable[..., User], db: Session
) -> None:
    make_user("anna@example.com")
    phone, laptop = client_factory(), client_factory()
    login(phone, "anna@example.com")
    login(laptop, "anna@example.com")

    bad = laptop.post("/auth/password", json={"current_password": "nope", "new_password": "x" * 12})
    assert bad.status_code == 400

    new_password = "a much better password"
    response = laptop.post(
        "/auth/password", json={"current_password": PASSWORD, "new_password": new_password}
    )
    assert response.status_code == 204
    assert laptop.get("/auth/me").status_code == 200  # fresh cookie issued
    assert phone.get("/auth/me").status_code == 401
    assert len(db.scalars(select(UserSession)).all()) == 1
    login(phone, "anna@example.com", new_password)


def test_password_hash_never_returned(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("admin@example.com", role="ADMIN")
    login(client, "admin@example.com")
    for path in ("/auth/me", "/users"):
        assert "password" not in client.get(path).text


def test_foreign_origin_rejected(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("anna@example.com")
    response = client.post(
        "/auth/login",
        json={"email": "anna@example.com", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_stale_failed_logins_are_pruned(client: TestClient) -> None:
    stale = utcnow() - FAILED_LOGIN_WINDOW - timedelta(seconds=1)
    _failed_logins["old@example.com"] = [stale]
    client.post("/auth/login", json={"email": "new@example.com", "password": "nope"})
    assert set(_failed_logins) == {"new@example.com"}
