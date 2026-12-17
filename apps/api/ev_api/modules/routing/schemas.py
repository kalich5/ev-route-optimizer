from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field

MAX_DEPARTURES = 6  # each departure is one billed Google request


class LatLngIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class ScenariosIn(BaseModel):
    origin: LatLngIn
    destination: LatLngIn
    # Empty = leave now. Times within a minute of now count as now.
    departures: list[AwareDatetime] = Field(default_factory=list, max_length=MAX_DEPARTURES)


class RouteOptionOut(BaseModel):
    distance_m: int
    duration_s: float
    static_duration_s: float
    traffic_delay_s: float  # duration - static duration; may be slightly negative
    polyline: str
    labels: list[str]
    warnings: list[str]


class ScenarioOut(BaseModel):
    departure_at: datetime
    routes: list[RouteOptionOut]
    fetched_at: datetime
    cached: bool
    stale: bool  # provider unavailable, an expired cached result is shown
    # Of the fastest route; null when no route was found.
    arrival_at: datetime | None
    fastest_duration_s: float | None
    slower_than_best_s: float | None  # vs the fastest scenario


class ScenariosOut(BaseModel):
    scenarios: list[ScenarioOut]
    fastest_index: int | None
    earliest_arrival_index: int | None
