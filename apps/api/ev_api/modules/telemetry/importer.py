"""Incremental historical import from a TelemetrySource into normalized tables.

Cursor rule: per source car and entity, the cursor only advances over finished records. An
in-progress record (no end yet) stops the batch, so it is imported once it finishes. A record
still open after STUCK_AFTER is treated as abandoned by the source and skipped (logged).
"""

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.telemetry.models import (
    ChargeCurvePoint,
    ChargingSession,
    ImportCursor,
    Quality,
    TeslaMateCarLink,
    Trip,
)
from ev_api.modules.telemetry.quality import assess_charge, assess_trip
from ev_api.modules.telemetry.records import ChargeRecord, TelemetrySource, TripRecord
from ev_api.modules.vehicles.models import Vehicle

log = logging.getLogger(__name__)

STUCK_AFTER = timedelta(hours=48)
_NOT_COLUMNS = {"source_car_id", "curve"}


@dataclass
class ImportStats:
    trips: int = 0
    charges: int = 0
    skipped_stuck: int = 0


def _cursor(db: Session, source: str, entity: str, car_id: int) -> ImportCursor:
    cursor = db.get(ImportCursor, (source, entity, car_id))
    if cursor is None:
        cursor = ImportCursor(source_system=source, entity=entity, source_car_id=car_id)
        cursor.last_source_id = 0
        db.add(cursor)
    return cursor


def _upsert(
    db: Session,
    model: type[Trip] | type[ChargingSession],
    record: TripRecord | ChargeRecord,
    vehicle_id: uuid.UUID,
    quality: tuple[Quality, str | None],
) -> Trip | ChargingSession:
    values = {k: v for k, v in asdict(record).items() if k not in _NOT_COLUMNS}
    values |= {
        "vehicle_id": vehicle_id,
        "source_timestamp": record.ended_at,
        "quality": quality[0],
        "quality_reason": quality[1],
    }
    # select(model) is typed as Base by SQLAlchemy; it is always `model` here.
    row = cast(
        Trip | ChargingSession | None,
        db.scalar(
            select(model).where(
                model.source_system == record.source_system,
                model.source_entity_id == record.source_entity_id,
            )
        ),
    )
    if row is None:
        created: Trip | ChargingSession = model(**values)
        db.add(created)
        return created
    else:
        for key, value in values.items():
            setattr(row, key, value)
    return row


def _import_batch[R: (TripRecord, ChargeRecord)](
    db: Session,
    records: Sequence[R],
    cursor: ImportCursor,
    now: datetime,
    store: Callable[[R], None],
) -> tuple[int, int]:
    imported = skipped = 0
    for record in records:
        if record.ended_at is None:
            if now - record.started_at < STUCK_AFTER:
                break  # still in progress: keep the cursor in front of it
            log.warning("Skipping record open since %s: %s", record.started_at, record)
            skipped += 1
        else:
            store(record)
            imported += 1
        cursor.last_source_id = int(record.source_entity_id)
    db.commit()
    return imported, skipped


def _import_car(
    db: Session,
    source: TelemetrySource,
    car_id: int,
    vehicle_id: uuid.UUID,
    battery_kwh: float | None,
    batch_size: int,
    now: datetime,
    stats: ImportStats,
) -> None:
    def store_trip(trip: TripRecord) -> None:
        _upsert(db, Trip, trip, vehicle_id, assess_trip(trip))

    def store_charge(charge: ChargeRecord) -> None:
        row = _upsert(db, ChargingSession, charge, vehicle_id, assess_charge(charge, battery_kwh))
        db.flush()
        db.execute(delete(ChargeCurvePoint).where(ChargeCurvePoint.session_id == row.id))
        db.add_all(
            ChargeCurvePoint(session_id=row.id, soc_pct=p.soc_pct, power_kw=p.power_kw)
            for p in charge.curve
        )

    cursor = _cursor(db, source.source_system, "trips", car_id)
    trips = source.trips_after(car_id, cursor.last_source_id, batch_size)
    done, stuck = _import_batch(db, trips, cursor, now, store_trip)
    stats.trips += done
    stats.skipped_stuck += stuck

    cursor = _cursor(db, source.source_system, "charging_sessions", car_id)
    charges = source.charges_after(car_id, cursor.last_source_id, batch_size)
    done, stuck = _import_batch(db, charges, cursor, now, store_charge)
    stats.charges += done
    stats.skipped_stuck += stuck


def run_import(
    db: Session, source: TelemetrySource, batch_size: int = 200, now: datetime | None = None
) -> ImportStats:
    """Imports up to one batch per linked car and entity; call repeatedly to catch up."""
    now = now or utcnow()
    stats = ImportStats()
    links = db.execute(
        select(TeslaMateCarLink.teslamate_car_id, Vehicle.id, Vehicle.usable_battery_kwh).join(
            Vehicle, Vehicle.id == TeslaMateCarLink.vehicle_id
        )
    ).all()
    for car_id, vehicle_id, battery in links:
        battery_kwh = float(battery) if battery is not None else None
        _import_car(db, source, car_id, vehicle_id, battery_kwh, batch_size, now, stats)
    return stats
