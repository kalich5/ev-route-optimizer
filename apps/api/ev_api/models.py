"""Imports every module's models so Base.metadata is complete (Alembic, tests)."""

from ev_api.db import Base
from ev_api.modules.pricing.models import ChargingCard, Tariff
from ev_api.modules.routing.models import RouteCacheEntry
from ev_api.modules.stations.models import Station, StationObservation, StationStatusEvent
from ev_api.modules.telemetry.models import (
    ChargeCurvePoint,
    ChargingSession,
    ImportCursor,
    LiveState,
    TeslaMateCarLink,
    Trip,
)
from ev_api.modules.trips.models import ActiveTrip
from ev_api.modules.users.models import User, UserSession
from ev_api.modules.vehicle_intel.models import TripEvaluation, VehicleModel
from ev_api.modules.vehicles.models import Vehicle

__all__ = [
    "ActiveTrip",
    "Base",
    "ChargingCard",
    "ChargeCurvePoint",
    "ChargingSession",
    "ImportCursor",
    "LiveState",
    "RouteCacheEntry",
    "Station",
    "StationObservation",
    "StationStatusEvent",
    "Tariff",
    "TeslaMateCarLink",
    "Trip",
    "TripEvaluation",
    "User",
    "UserSession",
    "Vehicle",
    "VehicleModel",
]
