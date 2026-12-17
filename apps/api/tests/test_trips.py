"""Phase 12: active trip — start from a plan, live progress, stale safety, replan, history."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from ev_api.http.routes import routing_provider
from ev_api.main import app
from ev_api.modules.routing.records import LatLng, RouteOption
from ev_api.modules.telemetry.models import LiveState, Quality, Trip
from ev_api.modules.users.models import User
from tests.conftest import login
from tests.test_plans import FakeProvider, _body, anna  # noqa: F401  (fixture)


class CountingProvider(FakeProvider):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def compute_routes(
        self, origin: LatLng, destination: LatLng, departure: datetime | None
    ) -> list[RouteOption]:
        self.calls += 1
        return super().compute_routes(origin, destination, departure)


@pytest.fixture
def trip(
    anna: tuple[TestClient, str],  # noqa: F811
) -> tuple[TestClient, str, dict[str, Any], CountingProvider]:
    client, vehicle_id = anna
    provider = CountingProvider()
    app.dependency_overrides[routing_provider] = lambda: provider
    body = _body(vehicle_id, start_soc_pct=80, wh_per_km=200, outside_temp_c=5)
    option = client.post("/plans", json=body).json()["options"][0]
    response = client.post("/trips", json={"plan": body, "profile": "fastest", "option": option})
    assert response.status_code == 201, response.text
    provider.calls = 0
    return client, vehicle_id, response.json(), provider


def _live(db: Session, vehicle_id: str, lat: float, lon: float, soc: int, age_s: float) -> None:
    vid = uuid.UUID(vehicle_id)
    row = db.get(LiveState, vid) or LiveState(vehicle_id=vid)
    row.source_system = "teslamate"
    row.received_at = datetime.now(UTC) - timedelta(seconds=age_s)
    row.latitude, row.longitude, row.soc_pct = lat, lon, soc
    db.add(row)
    db.commit()


def test_start_trip_and_follow_it_live(trip: Any, db: Session) -> None:
    client, vehicle_id, started, provider = trip
    assert started["status"] == "ACTIVE" and started["polyline"]
    (stop,) = started["stops"]
    _live(db, vehicle_id, 50.0, 11.0, 60, age_s=30)  # ~71 km along the line

    s = client.get(f"/trips/{started['id']}/status").json()
    assert s["live"] is True and s["soc_pct"] == 60 and s["off_route"] is False
    assert s["remaining_km"] == pytest.approx(400 - 71.5, abs=2)
    assert s["next_stop"]["station_id"] == stop["station_id"]
    to_stop = stop["along_km"] - (400 - s["remaining_km"])
    assert s["km_to_next_stop"] == pytest.approx(to_stop, abs=0.2)
    # SoC - km x Wh/km / capacity: 60 % - km x 200 / 10 / 75
    assert s["expected_soc_pct"] == pytest.approx(60 - to_stop * 200 / 750, abs=0.2)
    assert s["expected_at"] == "stop"
    # No measured charging curve here: ETA unknown, said so instead of guessed.
    assert s["eta"] is None and any("nabíjení neznámá" in w for w in s["warnings"])
    assert provider.calls == 0  # following a trip never calls the routing provider

    assert [t["id"] for t in client.get("/trips", params={"active": True}).json()] == [
        started["id"]
    ]


def test_stale_or_missing_live_data_derives_nothing(trip: Any, db: Session) -> None:
    client, vehicle_id, started, _ = trip
    url = f"/trips/{started['id']}/status"

    s = client.get(url).json()
    assert s["live"] is False and "Žádná živá data" in s["recommendation"]

    _live(db, vehicle_id, 50.3, 11.0, 5, age_s=600)  # 10 min old, far off route, nearly empty
    s = client.get(url).json()
    assert s["live"] is False and s["data_age_min"] == pytest.approx(10, abs=0.2)
    assert s["soc_pct"] == 5  # shown as last known, with its age
    for derived in ("remaining_km", "expected_soc_pct", "next_stop", "eta", "off_route_km"):
        assert s[derived] is None
    assert s["off_route"] is False and "stará 10 min" in s["recommendation"]


def test_off_route_but_not_at_a_planned_charger(trip: Any, db: Session) -> None:
    client, vehicle_id, started, _ = trip
    url = f"/trips/{started['id']}/status"
    _live(db, vehicle_id, 50.05, 11.0, 60, age_s=10)  # ~5.5 km north of the line
    s = client.get(url).json()
    assert s["off_route"] is True and "mimo" in s["recommendation"]

    stop = started["stops"][0]  # stations sit ~1.1 km off the line: farther than OFF_ROUTE_KM
    _live(db, vehicle_id, stop["lat"], stop["lon"], 20, age_s=10)
    s = client.get(url).json()
    assert s["off_route_km"] > 1.0
    assert s["off_route"] is False and s["at_stop"]["station_id"] == stop["station_id"]
    assert s["recommendation"].startswith("Nabíjejte na")
    # Arrival is judged from the SoC the car will leave this charger with, not from 20 %.
    left_km = started["distance_km"] - stop["along_km"]
    assert s["expected_at"] == "destination"
    assert s["expected_soc_pct"] == pytest.approx(
        stop["depart_soc_pct"] - left_km * 200 / 750, abs=0.5
    )


def test_low_expected_soc_asks_to_replan(trip: Any, db: Session) -> None:
    client, vehicle_id, started, _ = trip
    _live(db, vehicle_id, 50.0, 10.2, 12, age_s=10)
    s = client.get(f"/trips/{started['id']}/status").json()
    assert s["expected_soc_pct"] < 10 and "přepočítejte" in s["recommendation"]


def test_replan_needs_fresh_data(trip: Any, db: Session) -> None:
    client, vehicle_id, started, provider = trip
    url = f"/trips/{started['id']}/replan"

    _live(db, vehicle_id, 50.0, 11.0, 70, age_s=900)
    response = client.post(url)
    assert response.status_code == 422 and provider.calls == 0

    _live(db, vehicle_id, 50.0, 11.0, 70, age_s=5)
    response = client.post(url)
    assert response.status_code == 200, response.text
    assert provider.calls == 1
    assert response.json()["trip"]["replanned_at"] is not None


def test_trips_are_private_and_one_per_vehicle(
    trip: Any, client_factory: Callable[[], TestClient], make_user: Callable[..., User]
) -> None:
    client, vehicle_id, started, _ = trip
    make_user("petr@example.com")
    petr = client_factory()
    login(petr, "petr@example.com")
    for path in ("status", "replan", "finish", "cancel"):
        method = petr.get if path == "status" else petr.post
        assert method(f"/trips/{started['id']}/{path}").status_code == 404
    assert petr.get("/trips").json() == []

    body = _body(vehicle_id, start_soc_pct=80, wh_per_km=200, outside_temp_c=5)
    option = client.post("/plans", json=body).json()["options"][0]
    second = client.post("/trips", json={"plan": body, "profile": "fastest", "option": option})
    assert second.status_code == 201
    trips = {t["id"]: t for t in client.get("/trips").json()}
    assert trips[started["id"]]["status"] == "CANCELLED"
    assert trips[started["id"]]["polyline"] is None  # route line not kept after the trip
    assert client.get(f"/trips/{started['id']}/status").status_code == 409

    bad = {**option, "plans": {}}
    response = client.post("/trips", json={"plan": body, "profile": "fastest", "option": bad})
    assert response.status_code == 422


def test_finish_compares_planned_with_actual(trip: Any, db: Session) -> None:
    client, vehicle_id, started, _ = trip
    finished = client.post(f"/trips/{started['id']}/finish").json()
    assert finished["status"] == "FINISHED" and finished["polyline"] is None
    assert finished["actual"]["drives"] == 0 and finished["actual"]["wh_per_km"] is None

    # The hourly import brings the drives later; planned vs actual is computed when read.
    t0 = datetime.fromisoformat(started["started_at"])
    for i, (km, kwh) in enumerate([(200, 44.0), (200, 40.0)]):
        db.add(
            Trip(
                vehicle_id=uuid.UUID(vehicle_id),
                started_at=t0,  # inside the window: the finish came right after the start
                ended_at=t0 + timedelta(seconds=2 + i),
                distance_m=km * 1000,
                duration_s=7200,
                energy_used_kwh=kwh,
                source_system="teslamate",
                source_entity_id=f"d{i}",
                source_timestamp=t0,
                quality=Quality.VALID,
            )
        )
    db.commit()
    (row,) = [t for t in client.get("/trips").json() if t["id"] == started["id"]]
    actual = row["actual"]
    assert actual["drives"] == 2 and actual["distance_km"] == 400
    assert actual["wh_per_km"] == pytest.approx(210) and actual["wh_per_km_error"] == 10
    assert client.post(f"/trips/{started['id']}/finish").status_code == 409
