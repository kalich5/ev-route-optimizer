"""Charging provider port: normalized stations and statuses, independent of the provider."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol


class StationStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    OCCUPIED = "OCCUPIED"
    CHARGING = "CHARGING"
    OFFLINE = "OFFLINE"
    UNKNOWN = "UNKNOWN"  # must stay visible: most sources do not know live availability
    OUT_OF_ORDER = "OUT_OF_ORDER"


class ObservationKind(StrEnum):
    """What a family member reports after a visit (MASTER.md section 7)."""

    WORKS = "WORKS"
    FAILED = "FAILED"
    UNKNOWN_BUT_WORKS = "UNKNOWN_BUT_WORKS"  # source said UNKNOWN, charging worked
    FREE = "FREE"
    PRICE_INCORRECT = "PRICE_INCORRECT"
    OFFLINE = "OFFLINE"


@dataclass(frozen=True)
class ConnectorRecord:
    kind: str | None  # source's connector title, e.g. "CCS (Type 2)"
    current: str | None  # source's supply title, e.g. "DC"
    power_kw: float | None
    quantity: int


@dataclass(frozen=True)
class StationRecord:
    source_system: str
    source_entity_id: str
    name: str
    operator: str | None
    address: str | None
    country_code: str | None
    lat: float
    lon: float
    connectors: tuple[ConnectorRecord, ...]
    status: StationStatus
    source_status: str | None  # the source's own status text, kept verbatim
    data_provider: str | None  # attribution, must be shown to the end user
    licence: str | None
    source_timestamp: datetime | None  # when the source last verified/updated the station


@dataclass(frozen=True)
class StatusRecord:
    source_system: str
    source_entity_id: str
    status: StationStatus
    source_status: str | None
    observed_at: datetime
    # Position for sources with their own station ids (e.g. a provider app via the Android
    # worker): matched to the nearest known station when the ids do not match.
    lat: float | None = None
    lon: float | None = None


class ChargingProvider(Protocol):
    source_system: str

    def get_stations(
        self, region: str, cursor: str | None, limit: int
    ) -> tuple[list[StationRecord], str | None]:
        """One page of stations in a region (country code); returns the next cursor or None."""
        ...


class AvailabilityProvider(Protocol):
    """Live free/occupied status. No legitimate source for Czechia yet (CHARGING-PROVIDERS.md).

    Adapters: the Android worker bridge (adapters/android_worker); more can be added.
    """

    source_system: str

    def get_availability(self) -> list[StatusRecord]: ...
