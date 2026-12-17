import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from ev_api.modules.optimizer.plan import Profile
from ev_api.modules.planning.schemas import PlanIn, RouteOptionPlans, StopOut
from ev_api.modules.trips.models import TripStatus


class ActiveTripIn(BaseModel):
    """Start driving a plan the client got from POST /plans: no new routing call."""

    plan: PlanIn  # the request that produced the option (replans reuse its settings)
    profile: Profile
    option: RouteOptionPlans


class ActualOut(BaseModel):
    """Planned vs actual from TeslaMate drives imported for the trip's time window."""

    drives: int  # 0 until the hourly import has brought the drives
    distance_km: float | None
    wh_per_km: float | None  # drives with known energy only
    wh_per_km_error: float | None  # actual - planned; > 0 means the plan under-estimated
    arrival_at: datetime | None  # end of the last drive
    arrival_delay_min: float | None  # vs the planned arrival


class ActiveTripOut(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    status: TripStatus
    profile: str
    destination_lat: float
    destination_lon: float
    polyline: str | None  # only while active
    distance_km: float
    drive_min: float
    wh_per_km: float
    planned_arrival_at: datetime | None
    planned_arrival_soc_pct: float
    stops: list[StopOut]
    started_at: datetime
    replanned_at: datetime | None
    finished_at: datetime | None
    actual: ActualOut | None  # finished trips only


class ActiveTripStatusOut(BaseModel):
    """Live progress. With stale or missing live data nothing is derived from position / SoC."""

    trip: ActiveTripOut
    live: bool  # fresh position and SoC
    data_age_min: float | None
    soc_pct: int | None  # last known, see data_age_min
    remaining_km: float | None
    eta: datetime | None  # planned drive time left + charging ahead; no live traffic
    next_stop: StopOut | None
    km_to_next_stop: float | None
    expected_soc_pct: float | None  # at the next stop, or at the destination when none is left
    expected_at: str | None  # "stop" or "destination"
    off_route: bool
    off_route_km: float | None
    at_stop: StopOut | None
    near_destination: bool
    recommendation: str
    warnings: list[str] = Field(default_factory=list)
