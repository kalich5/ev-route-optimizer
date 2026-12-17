import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ev_api.modules.vehicles.models import Vehicle
from ev_api.modules.vehicles.schemas import VehicleIn

# Every function is scoped by owner: another user's vehicle behaves as if it did not exist.


def list_for(db: Session, owner_id: uuid.UUID) -> list[Vehicle]:
    return list(
        db.scalars(select(Vehicle).where(Vehicle.owner_id == owner_id).order_by(Vehicle.created_at))
    )


def get_for(db: Session, owner_id: uuid.UUID, vehicle_id: uuid.UUID) -> Vehicle | None:
    return db.scalar(select(Vehicle).where(Vehicle.id == vehicle_id, Vehicle.owner_id == owner_id))


def create(db: Session, owner_id: uuid.UUID, data: VehicleIn) -> Vehicle:
    vehicle = Vehicle(owner_id=owner_id, **data.model_dump())
    db.add(vehicle)
    db.commit()
    return vehicle


def replace(
    db: Session, owner_id: uuid.UUID, vehicle_id: uuid.UUID, data: VehicleIn
) -> Vehicle | None:
    vehicle = get_for(db, owner_id, vehicle_id)
    if vehicle is None:
        return None
    for field, value in data.model_dump().items():
        setattr(vehicle, field, value)
    db.commit()
    return vehicle


def delete(db: Session, owner_id: uuid.UUID, vehicle_id: uuid.UUID) -> bool:
    vehicle = get_for(db, owner_id, vehicle_id)
    if vehicle is None:
        return False
    db.delete(vehicle)
    db.commit()
    return True
