import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from ev_api.http.deps import CurrentUser, Db
from ev_api.modules.vehicle_intel import service
from ev_api.modules.vehicle_intel.schemas import ChargingCurveOut, ConsumptionOut
from ev_api.modules.vehicles import service as vehicles

router = APIRouter(prefix="/vehicles/{vehicle_id}", tags=["vehicle intelligence"])


def _own_vehicle(db: Db, user_id: uuid.UUID, vehicle_id: uuid.UUID) -> uuid.UUID:
    # Same 404 for missing and foreign vehicles, as in the vehicles router.
    if vehicles.get_for(db, user_id, vehicle_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    return vehicle_id


def _no_model() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "No model yet: no imported history")


@router.get("/consumption", response_model=ConsumptionOut)
def get_consumption(
    vehicle_id: uuid.UUID,
    user: CurrentUser,
    db: Db,
    temp_c: Annotated[float | None, Query(ge=-50, le=60, description="Outside °C")] = None,
    speed_kmh: Annotated[float | None, Query(ge=0, le=250, description="Average km/h")] = None,
) -> ConsumptionOut:
    result = service.consumption(db, _own_vehicle(db, user.id, vehicle_id), temp_c, speed_kmh)
    if result is None:
        raise _no_model()
    return result


@router.get("/charging-curve", response_model=ChargingCurveOut)
def get_charging_curve(vehicle_id: uuid.UUID, user: CurrentUser, db: Db) -> ChargingCurveOut:
    result = service.charging_curve(db, _own_vehicle(db, user.id, vehicle_id))
    if result is None:
        raise _no_model()
    return result
