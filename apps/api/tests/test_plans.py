import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from ev_api.http.routes import routing_provider
from ev_api.main import app
from ev_api.modules.planning import service as planning
from ev_api.modules.planning.schemas import PlanIn
from ev_api.modules.routing.records import LatLng, RouteOption
from ev_api.modules.stations.records import ConnectorRecord, StationRecord, StationStatus
from ev_api.modules.stations.service import upsert_stations
from ev_api.modules.telemetry.models import LiveState, Quality, Trip
from ev_api.modules.users.models import User
from ev_api.modules.vehicle_intel.service import refit
from ev_api.settings import settings
from tests.conftest import login


def _encode(points: list[tuple[float, float]]) -> str:
    """Encoded polyline (inverse of the decoder) for building test routes."""
    out, prev = [], (0, 0)
    for lat, lon in points:
        cur = (round(lat * 1e5), round(lon * 1e5))
        for delta in (cur[0] - prev[0], cur[1] - prev[1]):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        prev = cur
    return "".join(out)


# Straight 400 km route east along latitude 50 (1 degree of longitude ~ 71.5 km).
LINE = [(50.0, 10.0 + i * 0.2) for i in range(29)]  # 10.0 -> 15.6 degrees, ~400 km
ROUTE = RouteOption(400_000, 4 * 3600.0, 3.5 * 3600.0, _encode(LINE), ("DEFAULT_ROUTE",), ())


class FakeProvider:
    def __init__(self, routes: list[RouteOption] | None = None) -> None:
        self.routes = routes or [ROUTE]

    def compute_routes(
        self, origin: LatLng, destination: LatLng, departure: datetime | None
    ) -> list[RouteOption]:
        return self.routes


def _station(
    sid: str,
    lon: float,
    kw: float,
    operator: str = "ČEZ",
    connectors: tuple[ConnectorRecord, ...] | None = None,
    status: StationStatus = StationStatus.UNKNOWN,
) -> StationRecord:
    return StationRecord(
        source_system="ocm",
        source_entity_id=sid,
        name=f"Station {sid}",
        operator=operator,
        address=None,
        country_code="CZ",
        lat=50.01,  # ~1 km north of the route
        lon=lon,
        connectors=connectors or (ConnectorRecord("CCS (Type 2)", "DC", kw, 2),),
        status=status,
        source_status=None,
        data_provider="Open Charge Map",
        licence="CC BY 4.0",
        source_timestamp=None,
    )


@pytest.fixture
def anna(client: TestClient, make_user: Callable[..., User], db: Session) -> tuple[TestClient, str]:
    make_user("anna@example.com")
    login(client, "anna@example.com")
    vehicle = client.post("/vehicles", json={"name": "Model Y", "usable_battery_kwh": "75"})
    upsert_stations(
        db,
        [_station("far", 10.3, 150), _station("mid", 12.8, 150), _station("cheap", 12.9, 50)],
        "CZ",
        datetime.now(UTC),
    )
    db.commit()
    app.dependency_overrides[routing_provider] = lambda: FakeProvider()
    return client, vehicle.json()["id"]


def _body(vehicle_id: str, **extra: object) -> dict[str, object]:
    return {
        "vehicle_id": vehicle_id,
        "origin": {"lat": 50.0, "lon": 10.0},
        "destination": {"lat": 50.0, "lon": 15.6},
        "departures": [(datetime.now(UTC) + timedelta(days=1)).isoformat()],
        **extra,
    }


def test_plan_with_manual_inputs_and_tariff(anna: tuple[TestClient, str]) -> None:
    client, vehicle_id = anna
    card = client.post("/cards", json={"label": "ČEZ app", "kind": "APP", "currency": "CZK"})
    tariff = {"operator_match": "CEZ", "current": "DC", "price_per_kwh": "9.90"}
    assert client.post(f"/cards/{card.json()['id']}/tariffs", json=tariff).status_code == 201

    response = client.post(
        "/plans", json=_body(vehicle_id, start_soc_pct=80, wh_per_km=200, outside_temp_c=5)
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["soc_source"] == "request"
    option = data["options"][0]
    assert option["consumption_basis"] == "manual"
    assert set(option["plans"]) == {"fastest", "cheapest", "balanced", "low_risk"}

    plan = option["plans"]["cheapest"]
    assert plan["feasible"] and len(plan["stops"]) == 1
    stop = plan["stops"][0]
    assert stop["card_label"] == "ČEZ app" and stop["roaming"] is False
    assert stop["lat"] == pytest.approx(50.01) and 12 < stop["lon"] < 13.5
    assert plan["cost_complete"] is True and float(plan["cost"]) > 0
    # No measured curve: charging time is unknown, never guessed from charger power.
    assert stop["charge_min"] is None and plan["total_min"] is None
    assert any("křivk" in n for n in data["notes"])
    assert data["rankings"]["fastest"][0]["feasible"] is True


def test_unpriced_stop_is_incomplete_not_free(anna: tuple[TestClient, str]) -> None:
    client, vehicle_id = anna
    response = client.post("/plans", json=_body(vehicle_id, start_soc_pct=80, wh_per_km=200))
    plan = response.json()["options"][0]["plans"]["cheapest"]
    assert plan["feasible"] and plan["cost_complete"] is False
    assert plan["stops"][0]["cost"] is None


def test_plan_needs_soc_consumption_and_capacity(
    anna: tuple[TestClient, str], make_user: Callable[..., User]
) -> None:
    client, vehicle_id = anna
    no_soc = client.post("/plans", json=_body(vehicle_id, wh_per_km=200))
    assert no_soc.status_code == 422 and "stav baterie" in no_soc.json()["detail"]
    no_model = client.post("/plans", json=_body(vehicle_id, start_soc_pct=80))
    assert no_model.status_code == 422 and "Wh/km" in no_model.json()["detail"]

    bare = client.post("/vehicles", json={"name": "Bez baterie"}).json()["id"]
    no_capacity = client.post("/plans", json=_body(bare, start_soc_pct=80, wh_per_km=200))
    assert no_capacity.status_code == 422


def test_plan_short_trip_and_unreachable(anna: tuple[TestClient, str]) -> None:
    client, vehicle_id = anna
    full = client.post("/plans", json=_body(vehicle_id, start_soc_pct=100, wh_per_km=150))
    assert full.json()["options"][0]["plans"]["fastest"]["stops"] == []
    hopeless = client.post("/plans", json=_body(vehicle_id, start_soc_pct=5, wh_per_km=200))
    plan = hopeless.json()["options"][0]["plans"]["fastest"]
    assert plan["feasible"] is False and plan["score"] is None and plan["reason"]


def test_plan_access_control(
    client: TestClient, make_user: Callable[..., User], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "google_routes_api_key", "")  # never reach the real Google
    body = _body("00000000-0000-0000-0000-000000000000", start_soc_pct=80, wh_per_km=200)
    assert client.post("/plans", json=body).status_code == 401
    make_user("anna@example.com")
    login(client, "anna@example.com")
    assert client.post("/plans", json=body).status_code == 503  # no Google key
    app.dependency_overrides[routing_provider] = lambda: FakeProvider()
    assert client.post("/plans", json=body).status_code == 404  # not her vehicle


def _stops(response: object, profile: str = "fastest") -> list[dict[str, object]]:
    plan = response.json()["options"][0]["plans"][profile]  # type: ignore[attr-defined]
    assert plan["feasible"], plan
    return plan["stops"]  # type: ignore[no-any-return]


def test_stops_use_road_distance_not_line_length(
    anna: tuple[TestClient, str],
) -> None:
    client, vehicle_id = anna
    winding = RouteOption(480_000, 4.8 * 3600, 4.5 * 3600, ROUTE.polyline, (), ())
    app.dependency_overrides[routing_provider] = lambda: FakeProvider([winding])
    response = client.post("/plans", json=_body(vehicle_id, start_soc_pct=90, wh_per_km=200))
    (stop,) = _stops(response)
    # Station "mid" sits at lon 12.8 = 2.8 degrees along a 5.6 degree line: half the route.
    assert stop["name"] == "Station mid"
    assert stop["along_km"] == pytest.approx(240, abs=3)


def test_later_stops_wait_for_earlier_charging(anna: tuple[TestClient, str], db: Session) -> None:
    client, vehicle_id = anna
    upsert_stations(db, [_station("east", 14.6, 150)], "CZ", datetime.now(UTC))
    db.commit()
    long_route = RouteOption(400_000, 4 * 3600, 4 * 3600, ROUTE.polyline, (), ())
    app.dependency_overrides[routing_provider] = lambda: FakeProvider([long_route])
    # 75 kWh at 330 Wh/km: about 227 km per 100 %, so two stops are needed.
    response = client.post("/plans", json=_body(vehicle_id, start_soc_pct=80, wh_per_km=330))
    first, second = _stops(response)[:2]
    gap_min = (float(second["along_km"]) - float(first["along_km"])) / 100 * 60  # 100 km/h
    eta_gap = datetime.fromisoformat(str(second["eta"])) - datetime.fromisoformat(str(first["eta"]))
    assert eta_gap.total_seconds() / 60 >= gap_min + 3  # + the first stop's wait (time unknown)


def test_connectors_status_and_home_network(anna: tuple[TestClient, str], db: Session) -> None:
    client, vehicle_id = anna
    chademo = (ConnectorRecord("CHAdeMO", "DC", 100, 1),)
    mixed = (ConnectorRecord("CHAdeMO", "DC", 100, 1), ConnectorRecord("CCS (Type 2)", "DC", 50, 1))
    upsert_stations(
        db,
        [
            _station("mid", 12.8, 150, status=StationStatus.OUT_OF_ORDER),
            _station("cheap", 12.9, 50, connectors=chademo),
            _station("mixed", 12.7, 100, operator="Other", connectors=mixed),
        ],
        "CZ",
        datetime.now(UTC),
    )
    db.commit()
    response = client.post("/plans", json=_body(vehicle_id, start_soc_pct=80, wh_per_km=200))
    (stop,) = _stops(response)
    assert stop["name"] == "Station mixed" and stop["max_power_kw"] == 50

    # Two fast unpriced stations and one slow home-network station in the same 20 km stretch:
    # the cheapest plan must still see (and pick) the home network.
    upsert_stations(
        db,
        [
            _station("fast1", 12.75, 300, operator="Ionity"),
            _station("fast2", 12.76, 300, operator="Ionity"),
            _station("home", 12.77, 50, operator="PRE"),
        ],
        "CZ",
        datetime.now(UTC),
    )
    db.commit()
    card = client.post("/cards", json={"label": "PRE", "kind": "RFID", "currency": "CZK"})
    tariff = {"operator_match": "PRE", "current": "DC", "price_per_kwh": "7.50"}
    client.post(f"/cards/{card.json()['id']}/tariffs", json=tariff)
    response = client.post("/plans", json=_body(vehicle_id, start_soc_pct=80, wh_per_km=200))
    (stop,) = _stops(response, "cheapest")
    assert stop["name"] == "Station home" and stop["card_label"] == "PRE"


def test_plan_from_telemetry_and_fitted_model(anna: tuple[TestClient, str], db: Session) -> None:
    client, vehicle_id = anna
    vid = uuid.UUID(vehicle_id)
    now = datetime.now(UTC)
    for i in range(8):
        db.add(
            Trip(
                vehicle_id=vid,
                started_at=now - timedelta(days=10 - i),
                ended_at=now - timedelta(days=10 - i) + timedelta(hours=1),
                distance_m=100_000,
                duration_s=3600,
                outside_temp_avg_c=5,
                energy_used_kwh=19.0,
                source_system="teslamate",
                source_entity_id=str(i),
                source_timestamp=now,
                quality=Quality.VALID,
            )
        )
    db.add(
        LiveState(
            vehicle_id=vid,
            source_system="teslamate",
            received_at=now - timedelta(hours=8),
            soc_pct=85,
            outside_temp_c=4,
        )
    )
    db.commit()
    refit(db, vid)
    db.commit()

    response = client.post("/plans", json=_body(vehicle_id))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["soc_source"] == "telemetry" and data["start_soc_pct"] == 85
    assert any("starý" in n for n in data["notes"])
    option = data["options"][0]
    assert option["consumption_basis"] != "manual"
    assert option["wh_per_km"] == pytest.approx(190, abs=1)


def test_long_trip_plans_quickly(
    anna: tuple[TestClient, str], db: Session, make_user: Callable[..., User]
) -> None:
    client, vehicle_id = anna
    # ~1000 km east-west with a station every ~2.5 km and 3 alternatives x 6 departures.
    line = [(50.0, 5.0 + i * 0.1) for i in range(141)]
    upsert_stations(
        db,
        [_station(f"s{i}", 5.0 + i * 0.035, 50 + (i % 6) * 50) for i in range(400)],
        "CZ",
        datetime.now(UTC),
    )
    db.commit()
    routes = [
        RouteOption(1_000_000 + k * 10_000, 36_000, 34_000, _encode(line), (), ()) for k in range(3)
    ]
    user_id = db.query(User).filter_by(email="anna@example.com").one().id
    departures = [datetime.now(UTC) + timedelta(days=1, hours=h) for h in range(6)]
    body = PlanIn.model_validate(
        _body(vehicle_id, start_soc_pct=90, wh_per_km=200)
        | {"departures": [d.isoformat() for d in departures]}
    )
    started = time.perf_counter()
    result = planning.plan(db, FakeProvider(routes), user_id, body)
    elapsed = time.perf_counter() - started
    assert len(result.options) == 18
    assert all(o.plans["fastest"].feasible for o in result.options)
    assert elapsed < 5, elapsed  # ~1.5 s on a dev laptop
    print(f"long trip planned in {elapsed:.2f} s")
