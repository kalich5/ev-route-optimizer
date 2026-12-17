from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from ev_api.http.routes import routing_provider
from ev_api.main import app
from ev_api.modules.optimizer.plan import Profile, Rules, optimize, profile_weights
from ev_api.modules.stations.models import Station
from ev_api.modules.stations.records import ObservationKind as K
from ev_api.modules.stations.reliability import excess_fail_p, reliability
from ev_api.modules.stations.service import upsert_stations
from ev_api.modules.users.models import Role, User
from tests.conftest import login
from tests.test_optimizer import VEHICLE, _route
from tests.test_optimizer import _station as _candidate
from tests.test_plans import FakeProvider, _body, _station

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)

# --- probabilities ---------------------------------------------------------------------------


def test_no_reports_is_the_prior_and_neutral() -> None:
    rel = reliability([], NOW)
    assert rel.success_probability == 0.9 and rel.free_probability == 0.1
    assert rel.confidence == 0 and rel.reports == 0 and rel.last_report_at is None
    assert excess_fail_p(rel.success_probability) == 0


def test_reports_move_the_estimate_but_never_to_certainty() -> None:
    works = reliability([(K.WORKS, NOW)], NOW)
    assert 0.9 < works.success_probability < 1
    failed = reliability([(K.FAILED, NOW), (K.OFFLINE, NOW)], NOW)
    assert failed.success_probability < 0.7 and failed.last_incident_at == NOW
    assert excess_fail_p(failed.success_probability) > 0.2
    # A free charge still charged: it raises both probabilities.
    free = reliability([(K.FREE, NOW)] * 3, NOW)
    assert free.success_probability > 0.9 and 0.4 < free.free_probability < 1
    # A wrong price says nothing about whether charging works.
    price = reliability([(K.PRICE_INCORRECT, NOW)], NOW)
    assert price.success_probability == 0.9 and price.price_incorrect == 1


def test_old_reports_count_less() -> None:
    fresh = reliability([(K.FAILED, NOW)], NOW)
    old = reliability([(K.FAILED, NOW - timedelta(days=360))], NOW)
    assert fresh.success_probability < old.success_probability < 0.9
    assert old.failed == 1  # counts stay raw; only the estimate decays


# --- optimizer -------------------------------------------------------------------------------


def test_reported_failures_steer_low_risk_away() -> None:
    good = _candidate(150)
    flaky = replace(_candidate(150), fail_p=excess_fail_p(0.5))
    weights = profile_weights(Profile.LOW_RISK, 300)
    result = optimize(_route(300), VEHICLE, [flaky, good], weights, Rules())
    assert [s.candidate.station_id for s in result.stops] == [good.station_id]


# --- API -------------------------------------------------------------------------------------


@pytest.fixture
def family(
    client_factory: Callable[[], TestClient], make_user: Callable[..., User], db: Session
) -> tuple[TestClient, TestClient, str]:
    make_user("anna@example.com")
    make_user("petr@example.com")
    anna, petr = client_factory(), client_factory()
    login(anna, "anna@example.com")
    login(petr, "petr@example.com")
    upsert_stations(db, [_station("mid", 12.8, 150)], "CZ", NOW)
    db.commit()
    station = db.query(Station).one()
    return anna, petr, str(station.id)


def test_reports_are_shared_with_the_family(
    family: tuple[TestClient, TestClient, str], client: TestClient
) -> None:
    anna, petr, sid = family
    url = f"/stations/{sid}/observations"
    assert client.post(url, json={"kind": "FAILED"}).status_code == 401
    created = anna.post(url, json={"kind": "FAILED", "note": "  karta odmítnuta  "})
    assert created.status_code == 201, created.text
    assert created.json()["note"] == "karta odmítnuta" and created.json()["mine"] is True

    (seen,) = petr.get(url).json()
    assert seen["kind"] == "FAILED" and seen["mine"] is False and seen["author"]
    rel = petr.get(f"/stations/{sid}").json()["reliability"]
    assert rel["failed"] == 1 and rel["success_probability"] < 0.9 and rel["last_incident_at"]

    assert anna.post(url, json={"kind": "NONSENSE"}).status_code == 422
    assert anna.post(url, json={"kind": "WORKS", "note": "x" * 501}).status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    assert anna.post(f"/stations/{missing}/observations", json={"kind": "WORKS"}).status_code == 404

    obs_id = seen["id"]
    assert petr.delete(f"{url}/{obs_id}").status_code == 403
    assert anna.delete(f"{url}/{obs_id}").status_code == 204
    assert anna.delete(f"{url}/{obs_id}").status_code == 404
    assert petr.get(url).json() == []


def test_admin_may_delete_any_report(
    family: tuple[TestClient, TestClient, str],
    client_factory: Callable[[], TestClient],
    make_user: Callable[..., User],
) -> None:
    anna, _, sid = family
    make_user("admin@example.com", Role.ADMIN)
    admin = client_factory()
    login(admin, "admin@example.com")
    obs = anna.post(f"/stations/{sid}/observations", json={"kind": "OFFLINE"}).json()
    assert admin.delete(f"/stations/{sid}/observations/{obs['id']}").status_code == 204


def test_plan_avoids_failing_station_and_shows_free_chance(
    family: tuple[TestClient, TestClient, str], db: Session
) -> None:
    anna, petr, mid = family
    vehicle = anna.post("/vehicles", json={"name": "Y", "usable_battery_kwh": "75"})
    upsert_stations(db, [_station("twin", 12.82, 150)], "CZ", NOW)
    db.commit()
    twin = str(db.query(Station).filter(Station.source_entity_id == "twin").one().id)
    for _ in range(3):
        petr.post(f"/stations/{mid}/observations", json={"kind": "FAILED"})
        petr.post(f"/stations/{twin}/observations", json={"kind": "FREE"})
    petr.post(f"/stations/{twin}/observations", json={"kind": "PRICE_INCORRECT"})
    app.dependency_overrides[routing_provider] = lambda: FakeProvider()

    body = _body(vehicle.json()["id"], start_soc_pct=80, wh_per_km=200)
    response = anna.post("/plans", json=body)
    assert response.status_code == 200, response.text
    plan = response.json()["options"][0]["plans"]["low_risk"]
    (stop,) = plan["stops"]
    assert stop["station_id"] == twin and stop["success_probability"] > 0.9
    assert stop["free_probability"] > 0.25
    assert any("možná zdarma" in r and "bez záruky" in r for r in plan["reasons"])
    assert stop["price_incorrect_reports"] == 1
    assert any("jinou cenu" in r for r in plan["reasons"])
