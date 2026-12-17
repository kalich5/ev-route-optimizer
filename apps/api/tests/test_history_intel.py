"""Phase 11: consumption calibration from history and station outcomes from TeslaMate."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from ev_api.modules.stations.models import Station
from ev_api.modules.stations.service import upsert_stations
from ev_api.modules.telemetry.models import ChargeCurvePoint, ChargingSession, Quality, Trip
from ev_api.modules.vehicle_intel.consumption import calibrate, fit
from ev_api.modules.vehicle_intel.service import refit
from tests.test_plans import _body, _station, anna  # noqa: F401  (fixture)
from tests.test_vehicle_intel import _trip

# --- calibration ------------------------------------------------------------------------------


def test_calibration_learns_drift_out_of_sample() -> None:
    # Consumption creeps up 2 Wh/km per trip (ageing, tyres): the binned mean lags behind.
    _, raw = fit([_trip(i, 150 + 2 * i) for i in range(40)])
    used, cal = calibrate(raw)

    assert cal.applied and cal.from_trips == len(raw)
    assert cal.mae_corrected_wh_per_km < cal.mae_uncorrected_wh_per_km  # type: ignore[operator]
    assert cal.correction_wh_per_km > 0  # the model under-predicts
    # The first evaluated trip has no earlier errors, so it cannot be corrected.
    assert used[0].predicted_wh_per_km == raw[0].predicted_wh_per_km
    assert [e.trip_id for e in used] == [e.trip_id for e in raw]


def test_calibration_stays_off_when_it_does_not_help() -> None:
    # Stationary noise: correcting by past errors only chases noise.
    _, raw = fit([_trip(i, 150 + (15 if i % 2 else -15)) for i in range(40)])
    used, cal = calibrate(raw)
    assert not cal.applied and used == raw

    _, few = fit([_trip(i, 150 + 5 * i) for i in range(8)])
    assert not calibrate(few)[1].applied  # too little history to trust


def test_plan_says_consumption_was_calibrated(
    anna: tuple[TestClient, str],  # noqa: F811
    db: Session,
) -> None:
    client, vehicle_id = anna
    vid = uuid.UUID(vehicle_id)
    now = datetime.now(UTC)
    for i in range(30):
        start = now - timedelta(days=40 - i)
        db.add(
            Trip(
                vehicle_id=vid,
                started_at=start,
                ended_at=start + timedelta(hours=1),
                distance_m=100_000,
                duration_s=3600,
                outside_temp_avg_c=5,
                energy_used_kwh=15.0 + 0.3 * i,
                source_system="teslamate",
                source_entity_id=str(i),
                source_timestamp=now,
                quality=Quality.VALID,
            )
        )
    db.commit()
    refit(db, vid)
    db.commit()

    cons = client.get(f"/vehicles/{vehicle_id}/consumption", params={"temp_c": 5}).json()
    assert cons["calibration"]["applied"] is True
    raw_mean = sum(15.0 + 0.3 * i for i in range(30)) / 30 * 10  # Wh/km of the plain bucket
    assert cons["wh_per_km"] == pytest.approx(
        raw_mean + cons["calibration"]["correction_wh_per_km"], abs=0.2
    )

    response = client.post("/plans", json=_body(vehicle_id, start_soc_pct=90))
    assert response.status_code == 200, response.text
    assert any("kalibrovaná" in n for n in response.json()["notes"])


# --- station outcomes inferred from TeslaMate -------------------------------------------------


def _session(db: Session, vid: uuid.UUID, lat: float, lon: float, kwh: float, curve: bool) -> None:
    now = datetime.now(UTC)
    session = ChargingSession(
        vehicle_id=vid,
        started_at=now - timedelta(days=3, minutes=30),
        ended_at=now - timedelta(days=3),
        energy_added_kwh=kwh,
        latitude=lat,
        longitude=lon,
        source_system="teslamate",
        source_entity_id=str(uuid.uuid4()),
        source_timestamp=now,
        quality=Quality.VALID,
    )
    db.add(session)
    db.flush()
    if curve:  # only DC sessions have a curve
        db.add(ChargeCurvePoint(session_id=session.id, soc_pct=30, power_kw=120.0))


def test_family_dc_sessions_count_as_anonymous_successes(
    anna: tuple[TestClient, str],  # noqa: F811
    db: Session,
) -> None:
    client, vehicle_id = anna
    vid = uuid.UUID(vehicle_id)
    mid = db.query(Station).filter_by(source_entity_id="mid").one()  # lat 50.01, lon 12.8
    _session(db, vid, 50.0104, 12.8, 30.0, curve=True)  # ~45 m away: counts
    _session(db, vid, 50.0104, 12.8, 30.0, curve=False)  # AC (no curve): ignored
    _session(db, vid, 50.0104, 12.8, 0.5, curve=True)  # aborted attempt: ignored
    _session(db, vid, 50.0150, 12.8, 30.0, curve=True)  # ~550 m away: other place
    db.commit()

    rel = client.get(f"/stations/{mid.id}").json()["reliability"]
    assert rel["inferred_successes"] == 1
    assert rel["success_probability"] > 0.9 and rel["confidence"] > 0
    # Anonymous: no report, no time, no change to the free-charging estimate.
    assert rel["reports"] == 0 and rel["last_report_at"] is None
    assert rel["free_probability"] == 0.1

    far = db.query(Station).filter_by(source_entity_id="far").one()
    assert client.get(f"/stations/{far.id}").json()["reliability"]["inferred_successes"] == 0


def test_session_goes_to_the_nearest_station_whoever_asks(
    anna: tuple[TestClient, str],  # noqa: F811
    db: Session,
) -> None:
    client, vehicle_id = anna
    upsert_stations(
        db, [_station("sc", 12.8011, 250, operator="Tesla")], "CZ", datetime.now(UTC)
    )  # ~80 m east of "mid"
    db.commit()
    mid = db.query(Station).filter_by(source_entity_id="mid").one()
    sc = db.query(Station).filter_by(source_entity_id="sc").one()
    _session(db, uuid.UUID(vehicle_id), 50.01, 12.8008, 40.0, curve=True)  # ~20 m from "sc"
    db.commit()

    def counts(stations: list[dict[str, Any]]) -> dict[str, int]:
        return {s["id"]: s["reliability"]["inferred_successes"] for s in stations}

    one_by_one = counts([client.get(f"/stations/{s.id}").json() for s in (mid, sc)])
    assert one_by_one == {str(mid.id): 0, str(sc.id): 1}
    box = {"south": 49.9, "west": 12.7, "north": 50.1, "east": 12.85}
    listed = counts(client.get("/stations", params=box).json()["stations"])
    assert listed == one_by_one
