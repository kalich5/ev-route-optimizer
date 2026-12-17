"""Imports every module's models so Base.metadata is complete (Alembic, tests)."""

from ev_api.db import Base
from ev_api.modules.telemetry.models import (
    ChargingSession,
    ImportCursor,
    LiveState,
    TeslaMateCarLink,
    Trip,
)
from ev_api.modules.users.models import User, UserSession
from ev_api.modules.vehicles.models import Vehicle

__all__ = [
    "Base",
    "ChargingSession",
    "ImportCursor",
    "LiveState",
    "TeslaMateCarLink",
    "Trip",
    "User",
    "UserSession",
    "Vehicle",
]
