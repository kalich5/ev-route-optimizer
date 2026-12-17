"""Port of the telemetry module: normalized records any telemetry source must produce.

Units: m, s, kWh, kW, %, °C, m/s; timestamps are UTC-aware. Adapters convert; this module
never sees a source's own schema.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class CurvePoint:
    """Highest charging power observed at one SoC percent within one DC session."""

    soc_pct: int
    power_kw: float


@dataclass(frozen=True)
class TripRecord:
    source_system: str
    source_entity_id: str
    source_car_id: int
    started_at: datetime
    ended_at: datetime | None  # None while the drive is still in progress
    distance_m: float | None
    duration_s: int | None
    start_odometer_m: float | None
    end_odometer_m: float | None
    start_soc_pct: int | None
    end_soc_pct: int | None
    start_rated_range_m: float | None
    end_rated_range_m: float | None
    outside_temp_avg_c: float | None
    inside_temp_avg_c: float | None
    speed_max_mps: float | None
    ascent_m: int | None
    descent_m: int | None
    energy_used_kwh: float | None  # battery energy consumed; None when the source cannot tell


@dataclass(frozen=True)
class ChargeRecord:
    source_system: str
    source_entity_id: str
    source_car_id: int
    started_at: datetime
    ended_at: datetime | None  # None while charging is still in progress
    energy_added_kwh: float | None
    energy_used_kwh: float | None
    start_soc_pct: int | None
    end_soc_pct: int | None
    duration_s: int | None
    outside_temp_avg_c: float | None
    latitude: float | None
    longitude: float | None
    curve: tuple[CurvePoint, ...] = ()  # DC fast charging only; empty for AC


class TelemetrySource(Protocol):
    """Historical import. Records come in ascending source-id order; cursor is that id."""

    source_system: str

    def trips_after(self, car_id: int, after_id: int, limit: int) -> Sequence[TripRecord]: ...

    def charges_after(self, car_id: int, after_id: int, limit: int) -> Sequence[ChargeRecord]: ...
