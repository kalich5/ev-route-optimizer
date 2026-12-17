import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from ev_api.modules.telemetry.models import Quality


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LiveStateOut(_Out):
    source_system: str
    received_at: datetime
    stale: bool
    state: str | None
    charging_state: str | None
    plugged_in: bool | None
    soc_pct: int | None
    usable_soc_pct: int | None
    est_range_m: float | None
    rated_range_m: float | None
    latitude: float | None
    longitude: float | None
    speed_mps: float | None
    power_kw: float | None
    charger_power_kw: float | None
    odometer_m: float | None
    outside_temp_c: float | None
    inside_temp_c: float | None


class TripOut(_Out):
    id: uuid.UUID
    started_at: datetime
    ended_at: datetime
    distance_m: float | None
    duration_s: int | None
    start_soc_pct: int | None
    end_soc_pct: int | None
    outside_temp_avg_c: float | None
    speed_max_mps: float | None
    quality: Quality
    quality_reason: str | None
    source_system: str
    source_entity_id: str


class ChargingSessionOut(_Out):
    id: uuid.UUID
    started_at: datetime
    ended_at: datetime
    energy_added_kwh: float | None
    energy_used_kwh: float | None
    start_soc_pct: int | None
    end_soc_pct: int | None
    duration_s: int | None
    latitude: float | None
    longitude: float | None
    quality: Quality
    quality_reason: str | None
    source_system: str
    source_entity_id: str


class TeslaMateLink(BaseModel):
    car_id: int = Field(gt=0, description="TeslaMate car id (cars.id, MQTT teslamate/cars/<id>)")
