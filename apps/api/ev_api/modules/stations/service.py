import logging
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.stations.models import Station, StationStatusEvent
from ev_api.modules.stations.records import (
    AvailabilityProvider,
    ChargingProvider,
    StationRecord,
    StationStatus,
    StatusRecord,
)
from ev_api.modules.stations.schemas import ConnectorOut, StationListOut, StationOut

log = logging.getLogger(__name__)

DC_MARKERS = ("DC", "CCS", "CHADEMO")  # connector titles imply DC when the supply is missing


@dataclass(frozen=True)
class SyncStats:
    stations: int
    removed: int


def _set_status(
    db: Session,
    station: Station,
    status: StationStatus,
    source_status: str | None,
    source_system: str,
    at: datetime,
) -> None:
    is_new = station.id is None
    station.status_observed_at = at
    if not is_new and station.status == status:
        station.source_status = source_status
        return
    if not is_new:
        db.execute(
            update(StationStatusEvent)
            .where(
                StationStatusEvent.station_id == station.id, StationStatusEvent.ended_at.is_(None)
            )
            .values(ended_at=at)
        )
    station.status, station.status_since, station.source_status = status, at, source_status
    if is_new:
        db.add(station)
        db.flush()  # need the id for the event
    db.add(
        StationStatusEvent(
            station_id=station.id,
            status=status,
            source_system=source_system,
            source_status=source_status,
            started_at=at,
        )
    )


def upsert_stations(db: Session, records: list[StationRecord], scope: str, now: datetime) -> None:
    for record in records:
        station = db.scalar(
            select(Station).where(
                Station.source_system == record.source_system,
                Station.source_entity_id == record.source_entity_id,
            )
        ) or Station(source_system=record.source_system, source_entity_id=record.source_entity_id)
        powers = [c.power_kw for c in record.connectors if c.power_kw]
        station.sync_scope = scope
        station.name = record.name[:300]
        station.operator = record.operator
        station.address = record.address
        station.country_code = record.country_code
        station.lat, station.lon = record.lat, record.lon
        station.max_power_kw = max(powers, default=None)
        station.has_dc = any(
            any(m in f"{c.current or ''} {c.kind or ''}".upper() for m in DC_MARKERS)
            for c in record.connectors
        )
        station.connectors = [asdict(c) for c in record.connectors]
        station.data_provider = record.data_provider
        station.licence = record.licence
        station.source_timestamp = record.source_timestamp
        station.last_seen_at = now
        station.removed_at = None
        _set_status(db, station, record.status, record.source_status, record.source_system, now)


def sync_region(
    db: Session,
    provider: ChargingProvider,
    region: str,
    page_size: int,
    pause_s: float = 0.0,
    now: datetime | None = None,
) -> SyncStats:
    """Full sweep of one region. Stations not seen are marked removed only after a full sweep."""
    started = now or utcnow()
    cursor: str | None = None
    count = 0
    while True:
        records, cursor = provider.get_stations(region, cursor, page_size)
        upsert_stations(db, records, region, started)
        db.commit()
        count += len(records)
        if cursor is None:
            break
        time.sleep(pause_s)  # fair use: be gentle with the provider
    if count == 0:
        # An empty answer is more likely a provider glitch than a region without stations.
        log.warning("Station sweep of %s returned nothing; nothing marked removed", region)
        return SyncStats(0, 0)
    removed = cast(
        CursorResult[Any],
        db.execute(
            update(Station)
            .where(
                Station.source_system == provider.source_system,
                Station.sync_scope == region,
                Station.last_seen_at < started,
                Station.removed_at.is_(None),
            )
            .values(removed_at=started)
        ),
    ).rowcount
    db.commit()
    return SyncStats(count, removed)


def apply_availability(db: Session, provider: AvailabilityProvider) -> int:
    """Live statuses from an availability source; unknown stations are ignored."""
    changed = 0
    for record in provider.get_availability():
        station = _by_source(db, record)
        if station is not None:
            _set_status(
                db,
                station,
                record.status,
                record.source_status,
                record.source_system,
                record.observed_at,
            )
            changed += 1
    db.commit()
    return changed


def _by_source(db: Session, record: StatusRecord) -> Station | None:
    return db.scalar(
        select(Station).where(
            Station.source_system == record.source_system,
            Station.source_entity_id == record.source_entity_id,
        )
    )


def _out(station: Station, now: datetime) -> StationOut:
    return StationOut(
        id=station.id,
        name=station.name,
        operator=station.operator,
        address=station.address,
        country_code=station.country_code,
        lat=station.lat,
        lon=station.lon,
        max_power_kw=station.max_power_kw,
        has_dc=station.has_dc,
        connectors=[ConnectorOut(**c) for c in station.connectors],
        status=station.status,
        source_status=station.source_status,
        status_since=station.status_since,
        status_duration_s=(now - station.status_since).total_seconds(),
        status_observed_at=station.status_observed_at,
        source_system=station.source_system,
        data_provider=station.data_provider,
        licence=station.licence,
        source_timestamp=station.source_timestamp,
        removed_at=station.removed_at,
    )


def search(
    db: Session,
    south: float,
    west: float,
    north: float,
    east: float,
    min_power_kw: float | None,
    dc_only: bool,
    limit: int,
    now: datetime | None = None,
) -> StationListOut:
    query = select(Station).where(
        Station.lat.between(south, north),
        Station.lon.between(west, east),
        Station.removed_at.is_(None),
    )
    if min_power_kw is not None:
        query = query.where(Station.max_power_kw >= min_power_kw)
    if dc_only:
        query = query.where(Station.has_dc.is_(True))
    rows = db.scalars(
        query.order_by(Station.max_power_kw.desc().nulls_last(), Station.id).limit(limit + 1)
    ).all()
    now = now or utcnow()
    return StationListOut(
        stations=[_out(s, now) for s in rows[:limit]], truncated=len(rows) > limit
    )


def get(db: Session, station_id: uuid.UUID, now: datetime | None = None) -> StationOut | None:
    station = db.get(Station, station_id)
    return _out(station, now or utcnow()) if station is not None else None
