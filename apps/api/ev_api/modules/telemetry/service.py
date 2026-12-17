import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.telemetry.models import (
    ChargingSession,
    ImportCursor,
    LiveState,
    TeslaMateCarLink,
    Trip,
)
from ev_api.modules.telemetry.schemas import LiveStateOut

# Callers pass only vehicle ids already checked to belong to the user.


class CarAlreadyLinked(Exception):
    pass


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
