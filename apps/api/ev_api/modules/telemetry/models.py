import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ev_api.db import Base, UTCDateTime, utcnow


class Quality(StrEnum):
    VALID = "VALID"
    SUSPICIOUS = "SUSPICIOUS"
    INVALID = "INVALID"


_quality = Enum(Quality, native_enum=False, length=12)


class TeslaMateCarLink(Base):
    """Which TeslaMate car feeds which vehicle. Only linked cars are imported."""

    __tablename__ = "telemetry_teslamate_links"

    teslamate_car_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), unique=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ImportCursor(Base):
    """Highest source id imported per source car and entity (only past finished records)."""

    __tablename__ = "telemetry_import_cursors"

    source_system: Mapped[str] = mapped_column(String(20), primary_key=True)
    entity: Mapped[str] = mapped_column(String(30), primary_key=True)
    source_car_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    last_source_id: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class _Imported:
    """Provenance and data quality shared by every imported record."""

    source_system: Mapped[str] = mapped_column(String(20))
    source_entity_id: Mapped[str] = mapped_column(String(64))
    source_timestamp: Mapped[datetime] = mapped_column(UTCDateTime)
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    quality: Mapped[Quality] = mapped_column(_quality)
    quality_reason: Mapped[str | None] = mapped_column(String(300))


class Trip(_Imported, Base):
    __tablename__ = "telemetry_trips"
    __table_args__ = (UniqueConstraint("source_system", "source_entity_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), index=True
    )
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime] = mapped_column(UTCDateTime)
    distance_m: Mapped[float | None]
    duration_s: Mapped[int | None]
    start_odometer_m: Mapped[float | None]
    end_odometer_m: Mapped[float | None]
    start_soc_pct: Mapped[int | None]
    end_soc_pct: Mapped[int | None]
    start_rated_range_m: Mapped[float | None]
    end_rated_range_m: Mapped[float | None]
    outside_temp_avg_c: Mapped[float | None]
    inside_temp_avg_c: Mapped[float | None]
    speed_max_mps: Mapped[float | None]
    ascent_m: Mapped[int | None]
    descent_m: Mapped[int | None]
    energy_used_kwh: Mapped[float | None]


class ChargingSession(_Imported, Base):
    __tablename__ = "telemetry_charging_sessions"
    __table_args__ = (UniqueConstraint("source_system", "source_entity_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), index=True
    )
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime] = mapped_column(UTCDateTime)
    energy_added_kwh: Mapped[float | None]
    energy_used_kwh: Mapped[float | None]
    start_soc_pct: Mapped[int | None]
    end_soc_pct: Mapped[int | None]
    duration_s: Mapped[int | None]
    outside_temp_avg_c: Mapped[float | None]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]


class ChargeCurvePoint(Base):
    """Observed DC charging power per SoC percent within one charging session."""

    __tablename__ = "telemetry_charge_curve_points"

    session_id: Mapped[uuid.UUID] = mapped_column(
        # Explicit name: the conventional one exceeds PostgreSQL's 63-character limit.
        ForeignKey(
            "telemetry_charging_sessions.id",
            ondelete="CASCADE",
            name="fk_charge_curve_points_session",
        ),
        primary_key=True,
    )
    soc_pct: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    power_kw: Mapped[float]


class LiveState(Base):
    """Last-known live state per vehicle, merged from the telemetry stream."""

    __tablename__ = "telemetry_live_state"

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), primary_key=True
    )
    source_system: Mapped[str] = mapped_column(String(20))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime)
    state: Mapped[str | None] = mapped_column(String(30))
    charging_state: Mapped[str | None] = mapped_column(String(30))
    plugged_in: Mapped[bool | None]
    soc_pct: Mapped[int | None]
    usable_soc_pct: Mapped[int | None]
    est_range_m: Mapped[float | None]
    rated_range_m: Mapped[float | None]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    speed_mps: Mapped[float | None]
    power_kw: Mapped[float | None]
    charger_power_kw: Mapped[float | None]
    odometer_m: Mapped[float | None]
    outside_temp_c: Mapped[float | None]
    inside_temp_c: Mapped[float | None]


# Fields a live update may set; keeps the stream from writing arbitrary attributes.
LIVE_FIELDS = frozenset(
    c.name
    for c in LiveState.__table__.columns
    if c.name not in {"vehicle_id", "source_system", "received_at"}
)
