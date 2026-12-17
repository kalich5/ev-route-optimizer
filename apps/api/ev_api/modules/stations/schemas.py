import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from ev_api.modules.stations.records import ObservationKind, StationStatus


class ConnectorOut(BaseModel):
    kind: str | None
    current: str | None
    power_kw: float | None
    quantity: int


class ReliabilityOut(BaseModel):
    """From family reports; with none it is the prior (see confidence). Free is never a promise."""

    success_probability: float
    free_probability: float
    confidence: float
    reports: int
    successful: int
    failed: int
    free: int
    price_incorrect: int
    last_report_at: datetime | None
    last_incident_at: datetime | None


class ObservationIn(BaseModel):
    kind: ObservationKind
    note: str | None = Field(default=None, max_length=500)


class ObservationOut(BaseModel):
    id: int
    kind: ObservationKind
    note: str | None
    author: str
    mine: bool
    created_at: datetime


class StationOut(BaseModel):
    id: uuid.UUID
    name: str
    operator: str | None
    address: str | None
    country_code: str | None
    lat: float
    lon: float
    max_power_kw: float | None
    has_dc: bool
    connectors: list[ConnectorOut]
    status: StationStatus
    source_status: str | None
    status_since: datetime
    status_duration_s: float  # how long the station has been in this status (outage / unknown)
    status_observed_at: datetime  # freshness of the status
    source_system: str
    data_provider: str | None  # attribution: show it to the user
    licence: str | None
    source_timestamp: datetime | None
    removed_at: datetime | None
    reliability: ReliabilityOut


class StationListOut(BaseModel):
    stations: list[StationOut]
    truncated: bool  # more stations match than the limit; zoom in
