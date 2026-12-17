import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.telemetry.models import (
    ChargeCurvePoint,
    ChargingSession,
    ImportCursor,
    LiveState,
    Quality,
    TeslaMateCarLink,
    Trip,
)
from ev_api.modules.telemetry.schemas import LiveStateOut

# Callers pass only vehicle ids already checked to belong to the user.


class CarAlreadyLinked(Exception):
    pass


@dataclass(frozen=True)
class TripSample:
    """What vehicle_intel learns consumption from (read-only view over imported trips)."""

    trip_id: uuid.UUID
    started_at: datetime
    distance_m: float
    duration_s: int
    outside_temp_c: float | None
    energy_kwh: float


def trip_samples(db: Session, vehicle_id: uuid.UUID) -> list[TripSample]:
    """VALID trips with known energy, distance and duration, oldest first."""
    rows = db.execute(
        select(
            Trip.id,
            Trip.started_at,
            Trip.distance_m,
            Trip.duration_s,
            Trip.outside_temp_avg_c,
            Trip.energy_used_kwh,
        )
        .where(
            Trip.vehicle_id == vehicle_id,
            Trip.quality == Quality.VALID,
            Trip.energy_used_kwh.is_not(None),
            Trip.distance_m > 0,
            Trip.duration_s > 0,
        )
        .order_by(Trip.started_at)
    )
    # The WHERE clause guarantees the nullable columns used here are set.
    return [
        TripSample(trip_id, started, float(dist or 0), int(dur or 0), temp, float(energy or 0))
        for trip_id, started, dist, dur, temp, energy in rows
    ]


def curve_points(db: Session, vehicle_id: uuid.UUID) -> list[tuple[uuid.UUID, int, float]]:
    """(session_id, soc_pct, power_kw) from VALID DC sessions of the vehicle."""
    rows = db.execute(
        select(ChargeCurvePoint.session_id, ChargeCurvePoint.soc_pct, ChargeCurvePoint.power_kw)
        .join(ChargingSession, ChargingSession.id == ChargeCurvePoint.session_id)
        .where(
            ChargingSession.vehicle_id == vehicle_id,
            ChargingSession.quality == Quality.VALID,
        )
    )
    return [(session_id, soc, power) for session_id, soc, power in rows]


def dc_charge_sites(
    db: Session, south: float, west: float, north: float, east: float, min_energy_kwh: float
) -> list[tuple[float, float, datetime]]:
    """(lat, lon, ended_at) of VALID DC sessions (with a curve) of any family car in the box.

    Feeds only anonymous station outcome counts: no vehicle, user or session is returned.
    """
    has_curve = select(ChargeCurvePoint.session_id).where(
        ChargeCurvePoint.session_id == ChargingSession.id
    )
    rows = db.execute(
        select(ChargingSession.latitude, ChargingSession.longitude, ChargingSession.ended_at).where(
            ChargingSession.quality == Quality.VALID,
            ChargingSession.energy_added_kwh >= min_energy_kwh,
            ChargingSession.latitude.between(south, north),
            ChargingSession.longitude.between(west, east),
            has_curve.exists(),
        )
    )
    return [(float(lat or 0), float(lon or 0), ended) for lat, lon, ended in rows]


def linked_vehicle_ids(db: Session) -> list[uuid.UUID]:
    return list(db.scalars(select(TeslaMateCarLink.vehicle_id)))


def live_state(db: Session, vehicle_id: uuid.UUID, stale_after_s: int) -> LiveStateOut | None:
    row = db.get(LiveState, vehicle_id)
    if row is None:
        return None
    stale = utcnow() - row.received_at > timedelta(seconds=stale_after_s)
    fields = {f: getattr(row, f) for f in LiveStateOut.model_fields if f != "stale"}
    return LiveStateOut(**fields, stale=stale)


def trips(db: Session, vehicle_id: uuid.UUID, limit: int) -> list[Trip]:
    return list(
        db.scalars(
            select(Trip)
            .where(Trip.vehicle_id == vehicle_id)
            .order_by(Trip.started_at.desc())
            .limit(limit)
        )
    )


def drives_between(
    db: Session, vehicle_id: uuid.UUID, start: datetime, end: datetime
) -> list[tuple[datetime, float | None, float | None]]:
    """(ended_at, distance_m, energy_kwh) of VALID drives that started in the window."""
    rows = db.execute(
        select(Trip.ended_at, Trip.distance_m, Trip.energy_used_kwh)
        .where(
            Trip.vehicle_id == vehicle_id,
            Trip.quality == Quality.VALID,
            Trip.started_at >= start,
            Trip.started_at <= end,
        )
        .order_by(Trip.started_at)
    )
    return [(ended, dist, energy) for ended, dist, energy in rows]


def charging_sessions(db: Session, vehicle_id: uuid.UUID, limit: int) -> list[ChargingSession]:
    return list(
        db.scalars(
            select(ChargingSession)
            .where(ChargingSession.vehicle_id == vehicle_id)
            .order_by(ChargingSession.started_at.desc())
            .limit(limit)
        )
    )


def get_link(db: Session, vehicle_id: uuid.UUID) -> TeslaMateCarLink | None:
    return db.scalar(select(TeslaMateCarLink).where(TeslaMateCarLink.vehicle_id == vehicle_id))


def set_link(db: Session, vehicle_id: uuid.UUID, car_id: int) -> TeslaMateCarLink:
    existing = db.get(TeslaMateCarLink, car_id)
    if existing is not None and existing.vehicle_id != vehicle_id:
        raise CarAlreadyLinked
    current = get_link(db, vehicle_id)
    if current is not None and current.teslamate_car_id != car_id:
        db.delete(current)
        db.flush()
    link = existing
    if link is None:
        link = TeslaMateCarLink(teslamate_car_id=car_id, vehicle_id=vehicle_id)
        db.add(link)
        # A new link replays the car's whole history: rows already imported (e.g. under a
        # deleted vehicle) are re-imported, and upserts move existing ones to this vehicle.
        db.execute(delete(ImportCursor).where(ImportCursor.source_car_id == car_id))
    try:
        db.commit()
    except IntegrityError as exc:  # concurrent link of the same car
        db.rollback()
        raise CarAlreadyLinked from exc
    return link


def delete_link(db: Session, vehicle_id: uuid.UUID) -> bool:
    link = get_link(db, vehicle_id)
    if link is None:
        return False
    db.delete(link)
    db.commit()
    return True
