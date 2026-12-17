import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from ev_api.http.deps import AdminUser, CurrentUser, Db
from ev_api.modules.telemetry import service
from ev_api.modules.telemetry.models import ChargingSession, Trip
from ev_api.modules.telemetry.schemas import (
    ChargingSessionOut,
    LiveStateOut,
    TeslaMateLink,
    TripOut,
)
from ev_api.modules.users.models import User
from ev_api.modules.vehicles import service as vehicles
from ev_api.settings import settings

router = APIRouter(prefix="/vehicles/{vehicle_id}", tags=["telemetry"])

Limit = Annotated[int, Query(ge=1, le=500)]


def _own_vehicle(db: Db, user: User, vehicle_id: uuid.UUID) -> uuid.UUID:
    # Same 404 for missing and foreign vehicles, as in the vehicles router.
    if vehicles.get_for(db, user.id, vehicle_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    return vehicle_id


@router.get("/live", response_model=LiveStateOut)
def get_live_state(vehicle_id: uuid.UUID, user: CurrentUser, db: Db) -> LiveStateOut:
    state = service.live_state(db, _own_vehicle(db, user, vehicle_id), settings.live_stale_after_s)
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No live data for this vehicle")
    return state


@router.get("/trips", response_model=list[TripOut])
def list_trips(vehicle_id: uuid.UUID, user: CurrentUser, db: Db, limit: Limit = 50) -> list[Trip]:
    return service.trips(db, _own_vehicle(db, user, vehicle_id), limit)


@router.get("/charging-sessions", response_model=list[ChargingSessionOut])
def list_charging_sessions(
    vehicle_id: uuid.UUID, user: CurrentUser, db: Db, limit: Limit = 50
) -> list[ChargingSession]:
    return service.charging_sessions(db, _own_vehicle(db, user, vehicle_id), limit)


@router.get("/teslamate-link", response_model=TeslaMateLink)
def get_teslamate_link(vehicle_id: uuid.UUID, user: CurrentUser, db: Db) -> TeslaMateLink:
    link = service.get_link(db, _own_vehicle(db, user, vehicle_id))
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not linked to TeslaMate")
    return TeslaMateLink(car_id=link.teslamate_car_id)


# Linking decides whose car's location history a vehicle receives, so it is admin-only.
# shortcut: an admin can link only their own vehicles; extend with family sharing (USER-FAMILY).
@router.put("/teslamate-link", response_model=TeslaMateLink)
def set_teslamate_link(
    vehicle_id: uuid.UUID, body: TeslaMateLink, admin: AdminUser, db: Db
) -> TeslaMateLink:
    try:
        service.set_link(db, _own_vehicle(db, admin, vehicle_id), body.car_id)
    except service.CarAlreadyLinked as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "TeslaMate car already linked to another vehicle"
        ) from exc
    return body


@router.delete("/teslamate-link", status_code=status.HTTP_204_NO_CONTENT)
def delete_teslamate_link(vehicle_id: uuid.UUID, admin: AdminUser, db: Db) -> None:
    if not service.delete_link(db, _own_vehicle(db, admin, vehicle_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not linked to TeslaMate")
