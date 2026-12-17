import uuid
from collections.abc import Callable
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.telemetry.live import LiveStateBuffer
from ev_api.modules.telemetry.models import Quality, Trip
from ev_api.modules.users.models import Role, User
from tests.conftest import login


def _vehicle(client: TestClient) -> str:
    response = client.post("/vehicles", json={"name": "Y", "usable_battery_kwh": "75.0"})
    assert response.status_code == 201
    return str(response.json()["id"])


def test_only_admin_links_and_a_car_links_once(
    client_factory: Callable[[], TestClient], make_user: Callable[..., User]
) -> None:
    make_user("admin@example.com", Role.ADMIN)
    make_user("anna@example.com")
    admin, anna = client_factory(), client_factory()
    login(admin, "admin@example.com")
    login(anna, "anna@example.com")
    first, second = _vehicle(admin), _vehicle(admin)
    annas = _vehicle(anna)

    assert anna.put(f"/vehicles/{annas}/teslamate-link", json={"car_id": 1}).status_code == 403
    assert admin.put(f"/vehicles/{first}/teslamate-link", json={"car_id": 1}).status_code == 200
    assert admin.get(f"/vehicles/{first}/teslamate-link").json() == {"car_id": 1}
    assert admin.put(f"/vehicles/{second}/teslamate-link", json={"car_id": 1}).status_code == 409
    # Admin cannot reach another user's vehicle either (same 404 as missing).
    assert admin.put(f"/vehicles/{annas}/teslamate-link", json={"car_id": 2}).status_code == 404

    # Relinking the same vehicle to another car replaces the link.
    assert admin.put(f"/vehicles/{first}/teslamate-link", json={"car_id": 3}).status_code == 200
    assert admin.put(f"/vehicles/{second}/teslamate-link", json={"car_id": 1}).status_code == 200
    assert admin.delete(f"/vehicles/{first}/teslamate-link").status_code == 204
    assert admin.get(f"/vehicles/{first}/teslamate-link").status_code == 404


def test_live_state_with_stale_flag(
    client: TestClient, db: Session, make_user: Callable[..., User]
) -> None:
    make_user("admin@example.com", Role.ADMIN)
    login(client, "admin@example.com")
    vehicle = _vehicle(client)
    assert client.get(f"/vehicles/{vehicle}/live").status_code == 404
    client.put(f"/vehicles/{vehicle}/teslamate-link", json={"car_id": 1})

    buffer = LiveStateBuffer("teslamate")
    buffer.update(1, {"soc_pct": 64, "state": "online"})
    buffer.flush(db)
    live = client.get(f"/vehicles/{vehicle}/live").json()
    assert (live["soc_pct"], live["state"], live["stale"]) == (64, "online", False)

    buffer.update(1, {"soc_pct": 63}, at=utcnow() - timedelta(days=2))
    buffer.flush(db)
    assert client.get(f"/vehicles/{vehicle}/live").json()["stale"] is True


def test_trips_are_private_to_the_owner(
    client_factory: Callable[[], TestClient], db: Session, make_user: Callable[..., User]
) -> None:
    make_user("anna@example.com")
    make_user("petr@example.com")
    anna, petr = client_factory(), client_factory()
    login(anna, "anna@example.com")
    login(petr, "petr@example.com")
    vehicle = _vehicle(anna)
    now = utcnow()
    db.add(
        Trip(
            vehicle_id=uuid.UUID(vehicle),
            started_at=now - timedelta(hours=1),
            ended_at=now,
            distance_m=42_500,
            source_system="teslamate",
            source_entity_id="1",
            source_timestamp=now,
            quality=Quality.VALID,
        )
    )
    db.commit()

    trips = anna.get(f"/vehicles/{vehicle}/trips").json()
    assert [t["distance_m"] for t in trips] == [42_500]
    assert petr.get(f"/vehicles/{vehicle}/trips").status_code == 404
    assert petr.get(f"/vehicles/{vehicle}/charging-sessions").status_code == 404
    assert petr.get(f"/vehicles/{vehicle}/live").status_code == 404
    assert anna.get(f"/vehicles/{vehicle}/trips?limit=0").status_code == 422
