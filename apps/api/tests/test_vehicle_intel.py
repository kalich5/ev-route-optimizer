import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from ev_api.adapters.teslamate.schema import (
    cars,
    charges,
    charging_processes,
    drives,
    metadata,
    positions,
)
from ev_api.adapters.teslamate.source import TeslaMateSource
from ev_api.modules.telemetry.importer import run_import
from ev_api.modules.telemetry.models import TeslaMateCarLink
from ev_api.modules.telemetry.service import delete_link, set_link
from ev_api.modules.users.models import Role, User
from ev_api.modules.vehicle_intel.consumption import (
    ConsumptionModel,
    Sample,
    error_stats,
    fit,
)
from ev_api.modules.vehicle_intel.curve import fit_curve
from ev_api.modules.vehicle_intel.models import TripEvaluation
from ev_api.modules.vehicle_intel.service import refit
from ev_api.modules.vehicles.models import Vehicle
from tests.conftest import login

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _trip(
    i: int, wh_per_km: float, km: float = 10, temp: float | None = 2, kmh: float = 60
) -> Sample:
    return Sample(
        trip_id=uuid.uuid4(),
        started_at=T0 + timedelta(days=i),
        distance_m=km * 1000,
        duration_s=round(km / kmh * 3600),
        outside_temp_c=temp,
        energy_kwh=wh_per_km * km / 1000,
    )


def test_each_trip_is_predicted_only_from_earlier_trips() -> None:
    trips = [_trip(i, 150) for i in range(3)] + [_trip(3, 180), _trip(4, 180)]
    _, evaluations = fit(trips)

    # Trips 0-2 have no history to predict from (3 trips / 20 km needed per level).
    assert [e.trip_id for e in evaluations] == [trips[3].trip_id, trips[4].trip_id]
    assert evaluations[0].predicted_wh_per_km == pytest.approx(150)  # trip 3 itself not seen
    assert evaluations[0].error_wh_per_km == pytest.approx(30)
    assert evaluations[1].predicted_wh_per_km == pytest.approx(157.5)  # now includes trip 3
    stats = error_stats(evaluations)
    assert (stats.evaluated_trips, stats.bias_wh_per_km) == (2, pytest.approx(26.2, abs=0.1))


def test_consumption_is_weighted_by_distance() -> None:
    model, _ = fit([_trip(0, 300, km=2), _trip(1, 150, km=98), _trip(2, 150, km=20)])
    prediction = model.predict(2, 60)
    assert prediction is not None
    assert prediction.wh_per_km == pytest.approx((0.6 + 14.7 + 3.0) / 120 * 1000)  # not mean


def test_falls_back_to_broader_levels_and_never_invents_a_value() -> None:
    assert ConsumptionModel().predict(2, 60) is None  # no own data: no universal default

    model, _ = fit([_trip(i, 150, temp=2, kmh=60) for i in range(3)])
    exact = model.predict(4, 70)
    assert exact is not None and exact.basis == "temperature_speed"
    other_speed = model.predict(4, 120)
    assert other_speed is not None and other_speed.basis == "temperature"
    unknown_temp = model.predict(None, 60)
    assert unknown_temp is not None and unknown_temp.basis == "overall"
    assert unknown_temp.confidence < other_speed.confidence < exact.confidence

    assert model.predict(-20, 60) is not None  # overall still applies to unseen conditions


def test_short_trips_are_ignored() -> None:
    model, _ = fit([_trip(i, 150, km=0.5) for i in range(10)])
    assert model.overall.trips == 0


def test_model_params_round_trip() -> None:
    model, _ = fit([_trip(i, 150 + i) for i in range(5)] + [_trip(9, 200, temp=None)])
    restored = ConsumptionModel.from_params(model.to_params())
    assert restored.predict(2, 60) == model.predict(2, 60)
    assert restored.predict(None, None) == model.predict(None, None)


def test_curve_keeps_vehicle_envelope_despite_slow_chargers() -> None:
    slow = [uuid.uuid4() for _ in range(3)]
    fast = uuid.uuid4()
    points = [(s, 20, 50.0) for s in slow] + [(fast, 20, 250.0), (fast, 80, 70.0)]

    bands = fit_curve(points)

    assert [(b.soc_pct, b.power_kw, b.sessions) for b in bands] == [(20, 250.0, 4), (80, 70.0, 1)]


# --- adapter: trip energy and DC curve points from TeslaMate tables ---------------------------


@pytest.fixture
def tm_engine() -> Any:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    metadata.create_all(engine)
    yield engine
    engine.dispose()


def _seed_teslamate(engine: Any, efficiency: float | None = 0.153) -> None:
    start = datetime(2026, 12, 1, 8, 0)
    with engine.begin() as conn:
        conn.execute(insert(cars).values(id=1, efficiency=efficiency))
        conn.execute(insert(positions).values(id=1, battery_level=80))
        conn.execute(insert(positions).values(id=2, battery_level=70))
        conn.execute(
            insert(drives).values(
                id=1,
                car_id=1,
                start_date=start,
                end_date=start + timedelta(minutes=40),
                distance=45.0,
                duration_min=40,
                start_rated_range_km=Decimal("300.0"),
                end_rated_range_km=Decimal("250.0"),
                outside_temp_avg=Decimal("3.0"),
                start_position_id=1,
                end_position_id=2,
            )
        )
        conn.execute(
            insert(charging_processes).values(
                id=1,
                car_id=1,
                start_date=start + timedelta(hours=1),
                end_date=start + timedelta(hours=2),
                charge_energy_added=Decimal("40"),
                start_battery_level=20,
                end_battery_level=80,
            )
        )
        samples = [
            (20, 150, True),
            (20, 160, True),  # max per SoC wins
            (21, 155, True),
            (50, 11, False),  # AC sample: not part of the DC curve
        ]
        for n, (soc, kw, dc) in enumerate(samples, start=1):
            conn.execute(
                insert(charges).values(
                    id=n,
                    charging_process_id=1,
                    battery_level=soc,
                    charger_power=kw,
                    fast_charger_present=dc,
                )
            )


def test_trip_energy_uses_teslamate_formula(tm_engine: Any) -> None:
    _seed_teslamate(tm_engine)
    (trip,) = TeslaMateSource(tm_engine).trips_after(1, 0, 10)
    assert trip.energy_used_kwh == pytest.approx(50 * 0.153)  # 7.65 kWh


def test_trip_energy_unknown_without_efficiency(tm_engine: Any) -> None:
    _seed_teslamate(tm_engine, efficiency=None)
    (trip,) = TeslaMateSource(tm_engine).trips_after(1, 0, 10)
    assert trip.energy_used_kwh is None


def test_charge_curve_points_are_dc_max_per_soc(tm_engine: Any) -> None:
    _seed_teslamate(tm_engine)
    (charge,) = TeslaMateSource(tm_engine).charges_after(1, 0, 10)
    assert [(p.soc_pct, p.power_kw) for p in charge.curve] == [(20, 160.0), (21, 155.0)]


# --- end to end: import, refit, API -----------------------------------------------------------


def test_import_refit_and_api(
    tm_engine: Any,
    db: Session,
    client_factory: Callable[[], TestClient],
    make_user: Callable[..., User],
) -> None:
    owner = make_user("anna@example.com", Role.ADMIN)
    make_user("petr@example.com")
    vehicle = Vehicle(owner_id=owner.id, name="Y", usable_battery_kwh=Decimal("75"))
    db.add(vehicle)
    db.flush()
    db.add(TeslaMateCarLink(teslamate_car_id=1, vehicle_id=vehicle.id))
    db.commit()
    _seed_teslamate(tm_engine)
    with tm_engine.begin() as conn:  # three more similar drives so a prediction exists
        for i in range(2, 5):
            day = datetime(2026, 12, i, 8, 0)
            conn.execute(
                insert(drives).values(
                    id=i,
                    car_id=1,
                    start_date=day,
                    end_date=day + timedelta(minutes=40),
                    distance=45.0,
                    duration_min=40,
                    start_rated_range_km=Decimal("300.0"),
                    end_rated_range_km=Decimal("250.0"),
                    outside_temp_avg=Decimal("3.0"),
                )
            )

    run_import(db, TeslaMateSource(tm_engine), now=datetime(2026, 12, 17, tzinfo=UTC))
    snapshot = refit(db, vehicle.id)
    assert snapshot.trips_used == 4
    assert db.scalars(select(TripEvaluation.error_wh_per_km)).all() == [pytest.approx(0)]

    anna, petr = client_factory(), client_factory()
    login(anna, "anna@example.com")
    login(petr, "petr@example.com")
    url = f"/vehicles/{vehicle.id}"

    body = anna.get(f"{url}/consumption", params={"temp_c": 3, "speed_kmh": 67}).json()
    assert body["wh_per_km"] == pytest.approx(50 * 0.153 / 45 * 1000, abs=0.1)
    assert body["basis"] == "temperature_speed"
    assert body["model_version"] == "binned-v2"
    assert body["calibration"]["applied"] is False  # 1 evaluated trip: too little history
    assert body["trips"] == 4 and 0 < body["confidence"] <= 1
    assert body["errors"]["evaluated_trips"] == 1

    curve = anna.get(f"{url}/charging-curve").json()
    assert curve["sessions"] == 1
    assert [(b["soc_pct"], b["power_kw"]) for b in curve["bands"]] == [(20, 160.0), (21, 155.0)]

    assert petr.get(f"{url}/consumption").status_code == 404
    assert petr.get(f"{url}/charging-curve").status_code == 404
    assert anna.get(f"{url}/consumption", params={"temp_c": 99}).status_code == 422


def test_no_model_yet_is_404(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user("anna@example.com")
    login(client, "anna@example.com")
    vehicle = client.post("/vehicles", json={"name": "Y"}).json()["id"]
    assert client.get(f"/vehicles/{vehicle}/consumption").status_code == 404


def test_refit_after_relinking_a_car_moves_its_evaluations(
    tm_engine: Any, db: Session, make_user: Callable[..., User]
) -> None:
    owner = make_user("anna@example.com", Role.ADMIN)
    a, b = Vehicle(owner_id=owner.id, name="A"), Vehicle(owner_id=owner.id, name="B")
    db.add_all([a, b])
    db.commit()
    with tm_engine.begin() as conn:
        conn.execute(insert(cars).values(id=1, efficiency=0.153))
        for i in range(1, 6):
            day = datetime(2026, 12, i, 8, 0)
            conn.execute(
                insert(drives).values(
                    id=i,
                    car_id=1,
                    start_date=day,
                    end_date=day + timedelta(minutes=40),
                    distance=45.0,
                    duration_min=40,
                    start_rated_range_km=Decimal("300.0"),
                    end_rated_range_km=Decimal("250.0"),
                    outside_temp_avg=Decimal("3.0"),
                )
            )
    source, now = TeslaMateSource(tm_engine), datetime(2026, 12, 17, tzinfo=UTC)

    set_link(db, a.id, 1)
    run_import(db, source, now=now)
    refit(db, a.id)
    delete_link(db, a.id)
    set_link(db, b.id, 1)
    run_import(db, source, now=now)
    refit(db, b.id)  # used to fail: A's evaluation rows still held these trip ids

    rows = db.scalars(select(TripEvaluation)).all()
    assert len(rows) == 2
    assert {r.vehicle_id for r in rows} == {b.id}
    assert [r.sample_trips for r in rows] == [3, 4]
