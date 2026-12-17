"""TeslaMate integration against a fixture database with TeslaMate-shaped tables (SQLite).

The real Raspberry Pi is never reached from tests; the first real import runs on the VM.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, event, func, insert, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from ev_api.adapters.teslamate import mqtt as tm_mqtt
from ev_api.adapters.teslamate.schema import charging_processes, drives, metadata, positions
from ev_api.adapters.teslamate.source import TeslaMateSource, connect_args
from ev_api.modules.telemetry import service
from ev_api.modules.telemetry.importer import run_import
from ev_api.modules.telemetry.live import LiveStateBuffer
from ev_api.modules.telemetry.models import (
    ChargingSession,
    LiveState,
    Quality,
    TeslaMateCarLink,
    Trip,
)
from ev_api.modules.users.models import User
from ev_api.modules.vehicles.models import Vehicle

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
T0 = datetime(2026, 12, 1, 8, 0)  # TeslaMate stores naive UTC


@pytest.fixture
def tm() -> Iterator[tuple[Engine, list[str]]]:
    """TeslaMate fixture DB plus every SQL statement the adapter sends to it."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    metadata.create_all(engine)
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *a: statements.append(a[2]))
    yield engine, statements
    engine.dispose()


def _add(engine: Engine, table: Any, **values: Any) -> None:
    with engine.begin() as conn:
        conn.execute(insert(table).values(**values))


def _drive(engine: Engine, id: int, car_id: int, *, done: bool = True, **extra: Any) -> None:
    _add(engine, positions, id=id * 10, battery_level=80)
    _add(engine, positions, id=id * 10 + 1, battery_level=70)
    values: dict[str, Any] = {
        "id": id,
        "car_id": car_id,
        "start_date": T0 + timedelta(hours=id),
        "end_date": T0 + timedelta(hours=id, minutes=30) if done else None,
        "start_km": 1000.0,
        "end_km": 1042.5,
        "distance": 42.5,
        "duration_min": 30,
        "speed_max": 126,
        "outside_temp_avg": Decimal("4.5"),
        "start_rated_range_km": Decimal("300.0"),
        "end_rated_range_km": Decimal("255.0"),
        "start_position_id": id * 10,
        "end_position_id": id * 10 + 1,
    }
    _add(engine, drives, **(values | extra))


def _charge(engine: Engine, id: int, car_id: int, **extra: Any) -> None:
    _add(engine, positions, id=1000 + id, latitude=Decimal("50.08"), longitude=Decimal("14.42"))
    values: dict[str, Any] = {
        "id": id,
        "car_id": car_id,
        "start_date": T0 + timedelta(hours=id),
        "end_date": T0 + timedelta(hours=id, minutes=40),
        "charge_energy_added": Decimal("30.5"),
        "charge_energy_used": Decimal("33.1"),
        "start_battery_level": 20,
        "end_battery_level": 60,
        "duration_min": 40,
        "position_id": 1000 + id,
    }
    _add(engine, charging_processes, **(values | extra))


def _vehicle(db: Session, owner: User, car_id: int | None, battery: str = "75.0") -> Vehicle:
    vehicle = Vehicle(owner_id=owner.id, name=f"car {car_id}", usable_battery_kwh=Decimal(battery))
    db.add(vehicle)
    db.flush()
    if car_id is not None:
        db.add(TeslaMateCarLink(teslamate_car_id=car_id, vehicle_id=vehicle.id))
    db.commit()
    return vehicle


def test_trip_mapping_converts_units_and_attaches_utc(tm: tuple[Engine, list[str]]) -> None:
    engine, _ = tm
    _drive(engine, 1, car_id=1)
    (trip,) = TeslaMateSource(engine).trips_after(1, 0, 10)
    assert trip.started_at == datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    assert trip.distance_m == 42_500
    assert trip.duration_s == 1800
    assert trip.end_odometer_m == 1_042_500
    assert trip.speed_max_mps == pytest.approx(35.0)
    assert trip.end_rated_range_m == 255_000
    assert (trip.start_soc_pct, trip.end_soc_pct) == (80, 70)
    assert (trip.source_system, trip.source_entity_id) == ("teslamate", "1")


def test_import_only_reads_teslamate(
    tm: tuple[Engine, list[str]], db: Session, make_user: Any
) -> None:
    engine, statements = tm
    _vehicle(db, make_user("anna@example.com"), car_id=1)
    _drive(engine, 1, car_id=1)
    _charge(engine, 1, car_id=1)
    statements.clear()

    run_import(db, TeslaMateSource(engine), now=NOW)

    assert statements, "importer did not query TeslaMate"
    assert all(s.lstrip().upper().startswith("SELECT") for s in statements), statements


def test_connection_is_forced_read_only() -> None:
    options = connect_args("postgresql+psycopg://ev_reader:x@pi:5432/teslamate")["options"]
    assert "default_transaction_read_only=on" in options
    assert "statement_timeout" in options


def test_cursor_waits_for_drive_in_progress(
    tm: tuple[Engine, list[str]], db: Session, make_user: Any
) -> None:
    engine, _ = tm
    owner = make_user("anna@example.com")
    car1 = _vehicle(db, owner, car_id=1)
    car2 = _vehicle(db, owner, car_id=2)
    _drive(engine, 100, car_id=1, done=False, start_date=datetime(2026, 12, 17, 11, 0))
    _drive(engine, 101, car_id=2)
    source = TeslaMateSource(engine)

    run_import(db, source, now=NOW)
    assert db.scalars(select(Trip.source_entity_id)).all() == ["101"]

    with engine.begin() as conn:
        conn.execute(
            drives.update()
            .where(drives.c.id == 100)
            .values(end_date=datetime(2026, 12, 17, 11, 30))
        )
    run_import(db, source, now=NOW)
    trips = {t.source_entity_id: t.vehicle_id for t in db.scalars(select(Trip))}
    assert trips == {"100": car1.id, "101": car2.id}


def test_import_is_idempotent_and_skips_unlinked_cars(
    tm: tuple[Engine, list[str]], db: Session, make_user: Any
) -> None:
    engine, _ = tm
    _vehicle(db, make_user("anna@example.com"), car_id=1)
    _drive(engine, 1, car_id=1)
    _drive(engine, 2, car_id=9)  # car 9 is not linked: someone else's data stays out
    _charge(engine, 1, car_id=1)
    source = TeslaMateSource(engine)

    for _ in range(3):
        run_import(db, source, now=NOW)

    assert db.scalar(select(func.count()).select_from(Trip)) == 1
    assert db.scalar(select(func.count()).select_from(ChargingSession)) == 1


def test_import_catches_up_in_batches(
    tm: tuple[Engine, list[str]], db: Session, make_user: Any
) -> None:
    engine, _ = tm
    _vehicle(db, make_user("anna@example.com"), car_id=1)
    for i in range(1, 6):
        _drive(engine, i, car_id=1)
    source = TeslaMateSource(engine)

    assert run_import(db, source, batch_size=2, now=NOW).trips == 2
    assert run_import(db, source, batch_size=2, now=NOW).trips == 2
    assert run_import(db, source, batch_size=2, now=NOW).trips == 1
    assert run_import(db, source, batch_size=2, now=NOW).trips == 0


def test_drive_open_for_days_is_skipped(
    tm: tuple[Engine, list[str]], db: Session, make_user: Any
) -> None:
    engine, _ = tm
    _vehicle(db, make_user("anna@example.com"), car_id=1)
    _drive(engine, 1, car_id=1, done=False)  # started 16 days before NOW, never finished
    _drive(engine, 2, car_id=1)

    stats = run_import(db, TeslaMateSource(engine), now=NOW)

    assert (stats.trips, stats.skipped_stuck) == (1, 1)
    assert db.scalars(select(Trip.source_entity_id)).all() == ["2"]


def test_suspicious_records_are_kept_and_flagged(
    tm: tuple[Engine, list[str]], db: Session, make_user: Any
) -> None:
    engine, _ = tm
    _vehicle(db, make_user("anna@example.com"), car_id=1, battery="75.0")
    _drive(engine, 1, car_id=1, end_km=990.0)  # odometer went backwards
    _charge(engine, 1, car_id=1, charge_energy_added=Decimal("120"))  # > 75 kWh battery

    run_import(db, TeslaMateSource(engine), now=NOW)

    trip = db.scalars(select(Trip)).one()
    assert trip.quality == Quality.INVALID
    assert trip.quality_reason == "odometer decreased"
    charge = db.scalars(select(ChargingSession)).one()
    assert charge.quality == Quality.SUSPICIOUS
    assert charge.quality_reason == "more energy than battery capacity"
    assert (charge.latitude, charge.longitude) == (50.08, 14.42)


@pytest.mark.parametrize(
    ("topic", "payload", "expected"),
    [
        ("teslamate/cars/1/battery_level", b"88", (1, {"soc_pct": 88})),
        ("teslamate/cars/2/est_battery_range_km", b"372.5", (2, {"est_range_m": 372_500.0})),
        ("teslamate/cars/1/speed", b"36", (1, {"speed_mps": 10.0})),
        ("teslamate/cars/1/plugged_in", b"true", (1, {"plugged_in": True})),
        ("teslamate/cars/1/charger_power", b"", (1, {"charger_power_kw": None})),
        ("teslamate/cars/1/state", b"asleep", (1, {"state": "asleep"})),
        ("teslamate/cars/1/sentry_mode", b"false", None),  # not used by this app
        ("teslamate/cars/1/battery_level", b"garbage", None),
        ("other/cars/1/battery_level", b"88", None),
    ],
)
def test_mqtt_parse(topic: str, payload: bytes, expected: object) -> None:
    assert tm_mqtt.parse(topic, payload) == expected


def test_live_buffer_merges_and_writes_only_linked_cars(db: Session, make_user: Any) -> None:
    vehicle = _vehicle(db, make_user("anna@example.com"), car_id=1)
    buffer = LiveStateBuffer("teslamate")
    buffer.update(1, {"soc_pct": 80}, at=NOW)
    buffer.update(1, {"state": "driving"}, at=NOW + timedelta(seconds=5))
    buffer.update(7, {"soc_pct": 10})  # unlinked

    assert buffer.flush(db) == 1
    assert buffer.flush(db) == 0  # nothing new

    row = db.get(LiveState, vehicle.id)
    assert row is not None
    assert (row.soc_pct, row.state, row.received_at) == (80, "driving", NOW + timedelta(seconds=5))

    buffer.update(1, {"soc_pct": 79})
    buffer.flush(db)
    db.refresh(row)
    assert (row.soc_pct, row.state) == (79, "driving")


def test_live_buffer_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError):
        LiveStateBuffer("teslamate").update(1, {"vehicle_id": "x"})


def test_relinking_a_car_replays_its_history(
    tm: tuple[Engine, list[str]], db: Session, make_user: Any
) -> None:
    engine, _ = tm
    owner = make_user("anna@example.com")
    old = _vehicle(db, owner, car_id=1)
    _drive(engine, 1, car_id=1)
    source = TeslaMateSource(engine)
    run_import(db, source, now=NOW)

    db.delete(old)  # cascades link and trips; the cursor would otherwise stay at drive 1
    db.commit()
    new = _vehicle(db, owner, car_id=None)
    service.set_link(db, new.id, 1)
    run_import(db, source, now=NOW)

    assert [t.vehicle_id for t in db.scalars(select(Trip))] == [new.id]
