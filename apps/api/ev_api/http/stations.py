import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from ev_api.http.deps import CurrentUser, Db
from ev_api.modules.stations import service
from ev_api.modules.stations.schemas import (
    ObservationIn,
    ObservationOut,
    StationListOut,
    StationOut,
)
from ev_api.modules.users.models import Role

router = APIRouter(prefix="/stations", tags=["stations"])

MAX_SPAN_DEG = 10.0  # one bbox query never scans half of Europe


@router.get("", response_model=StationListOut)
def search_stations(
    user: CurrentUser,
    db: Db,
    south: Annotated[float, Query(ge=-90, le=90)],
    west: Annotated[float, Query(ge=-180, le=180)],
    north: Annotated[float, Query(ge=-90, le=90)],
    east: Annotated[float, Query(ge=-180, le=180)],
    min_power_kw: Annotated[float | None, Query(ge=0, le=1000)] = None,
    dc_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> StationListOut:
    if south >= north or west >= east:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Empty bounding box")
    if north - south > MAX_SPAN_DEG or east - west > MAX_SPAN_DEG:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Bounding box too large")
    return service.search(db, south, west, north, east, min_power_kw, dc_only, limit)


@router.get("/{station_id}", response_model=StationOut)
def get_station(station_id: uuid.UUID, user: CurrentUser, db: Db) -> StationOut:
    station = service.get(db, station_id)
    if station is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Station not found")
    return station


@router.get("/{station_id}/observations", response_model=list[ObservationOut])
def list_observations(
    station_id: uuid.UUID,
    user: CurrentUser,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ObservationOut]:
    return service.observations(db, station_id, user.id, limit)


@router.post(
    "/{station_id}/observations",
    response_model=ObservationOut,
    status_code=status.HTTP_201_CREATED,
)
def add_observation(
    station_id: uuid.UUID, body: ObservationIn, user: CurrentUser, db: Db
) -> ObservationOut:
    obs = service.add_observation(db, station_id, user.id, body)
    if obs is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Station not found")
    return obs


@router.delete("/{station_id}/observations/{obs_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_observation(station_id: uuid.UUID, obs_id: int, user: CurrentUser, db: Db) -> None:
    done = service.delete_observation(db, station_id, obs_id, user.id, user.role == Role.ADMIN)
    if done is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Observation not found")
    if not done:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the author or an admin can delete it")
