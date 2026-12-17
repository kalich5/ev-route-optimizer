import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from ev_api.http.deps import CurrentUser, Db
from ev_api.http.routes import Provider
from ev_api.modules.planning.service import MissingInput, VehicleNotFound
from ev_api.modules.routing.records import RoutingRejected, RoutingUnavailable
from ev_api.modules.trips import service
from ev_api.modules.trips.models import TripStatus
from ev_api.modules.trips.schemas import ActiveTripIn, ActiveTripOut, ActiveTripStatusOut

router = APIRouter(prefix="/trips", tags=["trips"])


def _not_found() -> HTTPException:
    # Same answer for "missing" and "someone else's": trips are private location history.
    return HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found")


@router.post("", response_model=ActiveTripOut, status_code=status.HTTP_201_CREATED)
def start_trip(body: ActiveTripIn, user: CurrentUser, db: Db) -> ActiveTripOut:
    """Drive a plan from POST /plans; an active trip of the same vehicle is cancelled."""
    try:
        return service.start(db, user.id, body)
    except service.TripNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found") from error
    except service.InvalidTrip as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error


@router.get("", response_model=list[ActiveTripOut])
def list_trips(
    user: CurrentUser,
    db: Db,
    active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ActiveTripOut]:
    return service.list_trips(db, user.id, active, limit)


@router.get("/{trip_id}/status", response_model=ActiveTripStatusOut)
def trip_status(trip_id: uuid.UUID, user: CurrentUser, db: Db) -> ActiveTripStatusOut:
    """Live progress from TeslaMate; never calls the routing provider."""
    try:
        return service.status(db, user.id, trip_id)
    except service.TripNotFound as error:
        raise _not_found() from error
    except service.InvalidTrip as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error


@router.post("/{trip_id}/replan", response_model=ActiveTripStatusOut)
def replan_trip(
    trip_id: uuid.UUID, user: CurrentUser, db: Db, provider: Provider
) -> ActiveTripStatusOut:
    """New plan from the live position and SoC (fresh data only), same settings and profile."""
    try:
        return service.replan(db, provider, user.id, trip_id)
    except (service.TripNotFound, VehicleNotFound) as error:
        raise _not_found() from error
    except (service.InvalidTrip, MissingInput, RoutingRejected) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    except RoutingUnavailable as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Routing provider unavailable, no cached route"
        ) from error


def _close(db: Db, user: CurrentUser, trip_id: uuid.UUID, to: TripStatus) -> ActiveTripOut:
    try:
        return service.finish(db, user.id, trip_id, to)
    except service.TripNotFound as error:
        raise _not_found() from error
    except service.InvalidTrip as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error


@router.post("/{trip_id}/finish", response_model=ActiveTripOut)
def finish_trip(trip_id: uuid.UUID, user: CurrentUser, db: Db) -> ActiveTripOut:
    return _close(db, user, trip_id, TripStatus.FINISHED)


@router.post("/{trip_id}/cancel", response_model=ActiveTripOut)
def cancel_trip(trip_id: uuid.UUID, user: CurrentUser, db: Db) -> ActiveTripOut:
    return _close(db, user, trip_id, TripStatus.CANCELLED)
