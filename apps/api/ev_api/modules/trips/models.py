import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ev_api.db import Base, UTCDateTime, utcnow


class TripStatus(StrEnum):
    ACTIVE = "ACTIVE"
    FINISHED = "FINISHED"
    CANCELLED = "CANCELLED"


class ActiveTrip(Base):
    """A chosen plan being driven, then its planned numbers for history. Private to the owner."""

    __tablename__ = "active_trips"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[TripStatus] = mapped_column(Enum(TripStatus, native_enum=False, length=10))
    profile: Mapped[str] = mapped_column(String(20))
    plan_in: Mapped[dict[str, Any]] = mapped_column(JSON)  # PlanIn without departures
    # Route line only while active; cleared on finish / cancel (no lasting route storage).
    polyline: Mapped[str | None] = mapped_column(Text)
    distance_km: Mapped[float]
    drive_min: Mapped[float]
    wh_per_km: Mapped[float]
    capacity_kwh: Mapped[float]
    stops: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # StopOut as JSON
    planned_arrival_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    planned_arrival_soc_pct: Mapped[float]
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    replanned_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
