import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Enum, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ev_api.db import Base, UTCDateTime, utcnow
from ev_api.modules.stations.records import ObservationKind, StationStatus

_status = Enum(StationStatus, native_enum=False, length=12)


class Station(Base):
    __tablename__ = "stations"
    __table_args__ = (
        UniqueConstraint("source_system", "source_entity_id"),
        # shortcut: bbox on float columns; PostGIS corridor query in Phase 09.
        Index("ix_stations_lat_lon", "lat", "lon"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_system: Mapped[str] = mapped_column(String(20))
    source_entity_id: Mapped[str] = mapped_column(String(64))
    sync_scope: Mapped[str] = mapped_column(String(20))  # region swept, e.g. "CZ"
    name: Mapped[str] = mapped_column(String(300))
    operator: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(300))
    country_code: Mapped[str | None] = mapped_column(String(2))
    lat: Mapped[float]
    lon: Mapped[float]
    max_power_kw: Mapped[float | None]
    has_dc: Mapped[bool]
    connectors: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    status: Mapped[StationStatus] = mapped_column(_status)
    source_status: Mapped[str | None] = mapped_column(String(100))
    status_since: Mapped[datetime] = mapped_column(UTCDateTime)
    status_observed_at: Mapped[datetime] = mapped_column(UTCDateTime)
    data_provider: Mapped[str | None] = mapped_column(String(200))
    licence: Mapped[str | None] = mapped_column(String(300))
    source_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime)
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
    removed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class StationStatusEvent(Base):
    """One row per status change (not snapshots); open event has ended_at None."""

    __tablename__ = "station_status_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[StationStatus] = mapped_column(_status)
    source_system: Mapped[str] = mapped_column(String(20))
    source_status: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class StationObservation(Base):
    """A family member's report; shared with the whole family, never changes the source status."""

    __tablename__ = "station_observations"
    __table_args__ = (Index("ix_station_observations_station_created", "station_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[ObservationKind] = mapped_column(
        Enum(ObservationKind, native_enum=False, length=20)
    )
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
