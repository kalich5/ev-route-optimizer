import uuid
from datetime import datetime

from pydantic import BaseModel

from ev_api.modules.stations.records import StationStatus


class ConnectorOut(BaseModel):
    kind: str | None
    current: str | None
    power_kw: float | None
    quantity: int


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


class StationListOut(BaseModel):
    stations: list[StationOut]
    truncated: bool  # more stations match than the limit; zoom in
