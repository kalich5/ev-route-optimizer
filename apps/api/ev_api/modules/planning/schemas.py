import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, Field

from ev_api.modules.routing.schemas import MAX_DEPARTURES, LatLngIn


class CustomWeights(BaseModel):
    time_per_min: float = Field(ge=0, le=1000)
    cost_per_unit: float = Field(ge=0, le=1000)
    risk_per_min: float = Field(ge=0, le=1000)


class PlanIn(BaseModel):
    vehicle_id: uuid.UUID
    origin: LatLngIn
    destination: LatLngIn
    departures: list[AwareDatetime] = Field(default_factory=list, max_length=MAX_DEPARTURES)
    # Overrides; otherwise live TeslaMate state / the vehicle's fitted model.
    start_soc_pct: float | None = Field(default=None, ge=0, le=100)
    outside_temp_c: float | None = Field(default=None, ge=-50, le=60)
    wh_per_km: float | None = Field(default=None, ge=50, le=600)
    reserve_soc_pct: float = Field(default=10, ge=0, le=50)
    min_arrival_soc_pct: float = Field(default=10, ge=0, le=80)
    corridor_km: float = Field(default=5, ge=0.5, le=20)
    currency: str = Field(default="CZK", pattern=r"^[A-Z]{3}$")
    value_of_time_per_hour: float = Field(default=300, ge=0, le=100000)  # balanced profile
    custom: CustomWeights | None = None


class StopOut(BaseModel):
    station_id: uuid.UUID
    name: str
    operator: str | None
    lat: float
    lon: float
    along_km: float
    detour_km: float
    eta: datetime
    arrive_soc_pct: float
    depart_soc_pct: float
    energy_kwh: float
    charge_min: float | None  # None: no observed charging curve for this vehicle
    max_power_kw: float
    status: str
    cost: Decimal | None  # None: no tariff of yours in the plan currency applies here
    card_label: str | None
    roaming: bool | None
    success_probability: float  # family reports; the prior when nobody reported
    free_probability: float  # a chance, never a price: cost above ignores it
    reliability_confidence: float
    price_incorrect_reports: int  # family says the price here differs from what they expected


class PlanOut(BaseModel):
    profile: str
    feasible: bool
    reason: str | None
    stops: list[StopOut]
    drive_min: float
    traffic_delay_min: float
    charge_min: float | None
    detour_min: float
    wait_min: float
    total_min: float | None
    arrival_at: datetime | None
    arrival_soc_pct: float
    min_soc_pct: float
    cost: Decimal  # known costs in the plan currency
    cost_complete: bool  # false when a stop has no price in the plan currency
    risk_min: float
    score: float | None  # None when infeasible
    reasons: list[str]


class RouteOptionPlans(BaseModel):
    scenario_index: int
    route_index: int
    departure_at: datetime
    labels: list[str]
    distance_km: float
    polyline: str
    wh_per_km: float
    consumption_basis: str  # model level used, or "manual"
    consumption_confidence: float | None
    plans: dict[str, PlanOut]


class RankEntry(BaseModel):
    scenario_index: int
    route_index: int
    feasible: bool
    score: float | None
    total_min: float | None
    cost: Decimal
    cost_complete: bool
    delta_min: float | None  # vs the winner of this profile
    delta_cost: Decimal | None  # only when both costs are complete


class PlanResponse(BaseModel):
    start_soc_pct: float
    soc_source: str  # "request" or "telemetry"
    soc_age_min: float | None
    currency: str
    value_of_time_per_hour: float
    options: list[RouteOptionPlans]
    rankings: dict[str, list[RankEntry]]
    notes: list[str]
