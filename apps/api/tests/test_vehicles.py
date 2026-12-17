from collections.abc import Callable

from fastapi.testclient import TestClient

from ev_api.modules.users.models import User
from tests.conftest import login

MODEL_Y = {
    "name": "Rodinná Y",
    "make": "Tesla",
    "model": "Model Y",
    "model_year": 2023,
    "usable_battery_kwh": "75.0",
}


def test_vehicle_crud(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("anna@example.com")
    login(client, "anna@example.com")

    created = client.post("/vehicles", json=MODEL_Y)
    assert created.status_code == 201
    vehicle = created.json()
    assert vehicle["usable_battery_kwh"] == "75.0"

    assert client.get("/vehicles").json() == [vehicle]
    assert client.get(f"/vehicles/{vehicle['id']}").json() == vehicle

    updated = client.put(f"/vehicles/{vehicle['id']}", json={**MODEL_Y, "name": "Y"})
    assert updated.json()["name"] == "Y"

    assert client.delete(f"/vehicles/{vehicle['id']}").status_code == 204
    assert client.get("/vehicles").json() == []


def test_invalid_vehicle_rejected(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("anna@example.com")
    login(client, "anna@example.com")
    assert client.post("/vehicles", json={**MODEL_Y, "usable_battery_kwh": "-1"}).status_code == 422
    assert client.post("/vehicles", json={**MODEL_Y, "name": ""}).status_code == 422


def test_other_users_vehicle_is_invisible(
    client_factory: Callable[[], TestClient], make_user: Callable[..., User]
) -> None:
    make_user("anna@example.com")
    make_user("petr@example.com")
    anna, petr = client_factory(), client_factory()
    login(anna, "anna@example.com")
    login(petr, "petr@example.com")
    vehicle_id = anna.post("/vehicles", json=MODEL_Y).json()["id"]

    assert petr.get("/vehicles").json() == []
    assert petr.get(f"/vehicles/{vehicle_id}").status_code == 404
    assert petr.put(f"/vehicles/{vehicle_id}", json=MODEL_Y).status_code == 404
    assert petr.delete(f"/vehicles/{vehicle_id}").status_code == 404
    assert anna.get(f"/vehicles/{vehicle_id}").status_code == 200


def test_vehicles_require_login(client: TestClient) -> None:
    assert client.get("/vehicles").status_code == 401
    assert client.post("/vehicles", json=MODEL_Y).status_code == 401
