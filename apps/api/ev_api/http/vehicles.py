import uuid

from fastapi import APIRouter, HTTPException, status

from ev_api.http.deps import CurrentUser, Db
from ev_api.modules.vehicles import service
from ev_api.modules.vehicles.models import Vehicle
from ev_api.modules.vehicles.schemas import VehicleIn, VehicleOut

router = APIRouter(prefix="/vehicles", tags=["vehicles"])


def _not_found() -> HTTPException:
    # Same answer for "missing" and "someone else's" so vehicle IDs do not leak.
    return HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")


@router.get("", response_model=list[VehicleOut])
def list_vehicles(user: CurrentUser, db: Db) -> list[Vehicle]:
    return service.list_for(db, user.id)


@router.post("", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
def create_vehicle(body: VehicleIn, user: CurrentUser, db: Db) -> Vehicle:
    return service.create(db, user.id, body)


@router.get("/{vehicle_id}", response_model=VehicleOut)
def get_vehicle(vehicle_id: uuid.UUID, user: CurrentUser, db: Db) -> Vehicle:
    vehicle = service.get_for(db, user.id, vehicle_id)
    if vehicle is None:
        raise _not_found()
    return vehicle


@router.put("/{vehicle_id}", response_model=VehicleOut)
def replace_vehicle(vehicle_id: uuid.UUID, body: VehicleIn, user: CurrentUser, db: Db) -> Vehicle:
    vehicle = service.replace(db, user.id, vehicle_id, body)
    if vehicle is None:
        raise _not_found()
    return vehicle


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vehicle(vehicle_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    if not service.delete(db, user.id, vehicle_id):
        raise _not_found()
