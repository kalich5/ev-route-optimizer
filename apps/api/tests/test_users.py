from collections.abc import Callable

from fastapi.testclient import TestClient

from ev_api.modules.users.models import Role, User
from tests.conftest import PASSWORD, login

NEW_USER = {"email": "Petr@Example.com", "display_name": "Petr", "password": "x" * 12}


def test_admin_creates_and_lists_users(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("admin@example.com", Role.ADMIN)
    login(client, "admin@example.com")

    created = client.post("/users", json={**NEW_USER, "role": "FAMILY_MEMBER"})
    assert created.status_code == 201
    assert created.json()["email"] == "petr@example.com"
    assert created.json()["role"] == "FAMILY_MEMBER"

    assert client.post("/users", json=NEW_USER).status_code == 409
    assert {u["email"] for u in client.get("/users").json()} == {
        "admin@example.com",
        "petr@example.com",
    }


def test_short_password_rejected(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("admin@example.com", Role.ADMIN)
    login(client, "admin@example.com")
    assert client.post("/users", json={**NEW_USER, "password": "short"}).status_code == 422


def test_non_admin_forbidden(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("member@example.com", Role.FAMILY_MEMBER)
    login(client, "member@example.com")
    assert client.get("/users").status_code == 403
    assert client.post("/users", json=NEW_USER).status_code == 403


def test_unauthenticated_gets_401(client: TestClient) -> None:
    assert client.get("/users").status_code == 401
    assert client.get("/auth/me").status_code == 401


def test_deactivating_user_ends_their_sessions(
    client_factory: Callable[[], TestClient], make_user: Callable[..., User]
) -> None:
    make_user("admin@example.com", Role.ADMIN)
    member = make_user("member@example.com")
    admin_client, member_client = client_factory(), client_factory()
    login(admin_client, "admin@example.com")
    login(member_client, "member@example.com")

    response = admin_client.patch(f"/users/{member.id}", json={"is_active": False})
    assert response.status_code == 200
    assert member_client.get("/auth/me").status_code == 401
    relogin = member_client.post(
        "/auth/login", json={"email": "member@example.com", "password": PASSWORD}
    )
    assert relogin.status_code == 401


def test_admin_cannot_lock_themselves_out(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    admin = make_user("admin@example.com", Role.ADMIN)
    login(client, "admin@example.com")
    assert client.patch(f"/users/{admin.id}", json={"is_active": False}).status_code == 400
    assert client.patch(f"/users/{admin.id}", json={"role": "USER"}).status_code == 400
