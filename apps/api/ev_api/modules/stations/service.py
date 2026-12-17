import logging
import math
import time
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.stations.models import Station, StationObservation, StationStatusEvent
from ev_api.modules.stations.records import (
    AvailabilityProvider,
    ChargingProvider,
    ObservationKind,
    StationRecord,
    StationStatus,
    StatusRecord,
)
from ev_api.modules.stations.reliability import Reliability, reliability
from ev_api.modules.stations.schemas import (
    ConnectorOut,
    ObservationIn,
    ObservationOut,
    ReliabilityOut,
    StationListOut,
    StationOut,
)
from ev_api.modules.telemetry import service as telemetry
from ev_api.modules.users.service import display_names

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


LIVE_STATUSES = {StationStatus.AVAILABLE, StationStatus.OCCUPIED, StationStatus.CHARGING}
LIVE_STATUS_TTL_S = 1800  # a live free/occupied status older than this is UNKNOWN again


def _live_fresh(station: Station, now: datetime) -> bool:
    return (
        station.id is not None
        and station.status in LIVE_STATUSES
        and (now - station.status_observed_at).total_seconds() <= LIVE_STATUS_TTL_S
    )


def effective_status(station: Station, now: datetime) -> StationStatus:
    """Expired live free / occupied counts as UNKNOWN: an old AVAILABLE is worse than none."""
    if station.status in LIVE_STATUSES and not _live_fresh(station, now):
        return StationStatus.UNKNOWN
    return station.status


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
        if record.status == StationStatus.UNKNOWN and _live_fresh(station, now):
            continue  # "no idea" from the static source never overrides a fresh live status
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
    """Same source as the station data, else (an app's own ids) the nearest station by position."""
    station = db.scalar(
        select(Station).where(
            Station.source_system == record.source_system,
            Station.source_entity_id == record.source_entity_id,
        )
    )
    if station is not None or record.lat is None or record.lon is None:
        return station
    pad = 0.01  # ~1 km, more than the radius
    nearby = db.execute(
        select(Station.id, Station.lat, Station.lon).where(
            Station.removed_at.is_(None),
            Station.lat.between(record.lat - pad, record.lat + pad),
            Station.lon.between(record.lon - pad, record.lon + pad),
        )
    ).all()
    best = _nearest(record.lat, record.lon, nearby)
    return db.get(Station, best) if best is not None else None


MATCH_RADIUS_M = 150.0  # a TeslaMate session this close to a station counts as charged there
MIN_SESSION_KWH = 2.0  # shorter sessions may be aborted attempts, not successes


def _sessions_by_station(
    db: Session, stations: Sequence[Station]
) -> dict[uuid.UUID, list[datetime]]:
    """Family DC sessions from TeslaMate, each matched to its nearest station within the radius."""
    if not stations:
        return {}
    pad = 0.01  # ~1 km, more than the radius
    box = (
        min(s.lat for s in stations) - pad,
        min(s.lon for s in stations) - pad,
        max(s.lat for s in stations) + pad,
        max(s.lon for s in stations) + pad,
    )
    sites = telemetry.dc_charge_sites(db, *box, MIN_SESSION_KWH)
    if not sites:
        return {}
    # Nearest among every station around, not just the requested ones: otherwise a session at
    # a Supercharger would credit the Ionity next door whenever only the Ionity is asked for.
    nearby = db.execute(
        select(Station.id, Station.lat, Station.lon).where(
            Station.removed_at.is_(None),
            Station.lat.between(box[0], box[2]),
            Station.lon.between(box[1], box[3]),
        )
    ).all()
    wanted = {s.id for s in stations}
    matched: dict[uuid.UUID, list[datetime]] = defaultdict(list)
    for lat, lon, at in sites:
        best = _nearest(lat, lon, nearby)
        if best in wanted:
            matched[best].append(at)
    return matched


def _nearest(
    lat: float, lon: float, stations: Sequence[tuple[uuid.UUID, float, float]]
) -> uuid.UUID | None:
    """Nearest station id within MATCH_RADIUS_M, or None."""
    best, best_m = None, MATCH_RADIUS_M
    # shortcut: brute force (no spatial index), fine at family scale; use PostGIS if it gets slow.
    for sid, st_lat, st_lon in stations:
        # equirectangular distance: exact enough within a few hundred metres
        dx = math.radians(lon - st_lon) * math.cos(math.radians(lat)) * 6_371_000
        dy = math.radians(lat - st_lat) * 6_371_000
        d = math.hypot(dx, dy)
        if d <= best_m:
            best, best_m = sid, d
    return best


def reliability_for(
    db: Session, stations: Sequence[Station], now: datetime | None = None
) -> dict[uuid.UUID, Reliability]:
    """Batched for any number of stations; stations without reports get the prior."""
    now = now or utcnow()
    station_ids = [s.id for s in stations]
    reports: dict[uuid.UUID, list[tuple[ObservationKind, datetime]]] = defaultdict(list)
    for chunk in range(0, len(station_ids), 500):  # stay under SQL parameter limits
        rows = db.execute(
            select(
                StationObservation.station_id,
                StationObservation.kind,
                StationObservation.created_at,
            ).where(StationObservation.station_id.in_(station_ids[chunk : chunk + 500]))
        )
        for station_id, kind, at in rows:
            reports[station_id].append((kind, at))
    sessions = _sessions_by_station(db, stations)
    return {sid: reliability(reports[sid], now, sessions.get(sid)) for sid in station_ids}


def _out(station: Station, now: datetime, rel: Reliability) -> StationOut:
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
        status=effective_status(station, now),
        source_status=station.source_status,
        status_since=station.status_since,
        status_duration_s=(now - station.status_since).total_seconds(),
        status_observed_at=station.status_observed_at,
        source_system=station.source_system,
        data_provider=station.data_provider,
        licence=station.licence,
        source_timestamp=station.source_timestamp,
        removed_at=station.removed_at,
        reliability=ReliabilityOut(**asdict(rel)),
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
    rel = reliability_for(db, rows[:limit], now)
    return StationListOut(
        stations=[_out(s, now, rel[s.id]) for s in rows[:limit]], truncated=len(rows) > limit
    )


def get(db: Session, station_id: uuid.UUID, now: datetime | None = None) -> StationOut | None:
    station = db.get(Station, station_id)
    if station is None:
        return None
    now = now or utcnow()
    return _out(station, now, reliability_for(db, [station], now)[station.id])


# --- family reports ----------------------------------------------------------------------------


def _obs_out(obs: StationObservation, names: dict[uuid.UUID, str], me: uuid.UUID) -> ObservationOut:
    return ObservationOut(
        id=obs.id,
        kind=obs.kind,
        note=obs.note,
        author=names.get(obs.user_id, "?"),
        mine=obs.user_id == me,
        created_at=obs.created_at,
    )


def add_observation(
    db: Session, station_id: uuid.UUID, user_id: uuid.UUID, body: ObservationIn
) -> ObservationOut | None:
    """Reports never touch the station's source status: the next sync would overwrite them."""
    # shortcut: no per-user rate limit or dedup; users are trusted family members.
    if db.get(Station, station_id) is None:
        return None
    note = body.note.strip() if body.note else None
    obs = StationObservation(
        station_id=station_id, user_id=user_id, kind=body.kind, note=note or None
    )
    db.add(obs)
    db.commit()
    return _obs_out(obs, display_names(db, {user_id}), user_id)


def observations(
    db: Session, station_id: uuid.UUID, me: uuid.UUID, limit: int
) -> list[ObservationOut]:
    rows = list(
        db.scalars(
            select(StationObservation)
            .where(StationObservation.station_id == station_id)
            .order_by(StationObservation.created_at.desc(), StationObservation.id.desc())
            .limit(limit)
        )
    )
    names = display_names(db, {o.user_id for o in rows})
    return [_obs_out(o, names, me) for o in rows]


def delete_observation(
    db: Session, station_id: uuid.UUID, obs_id: int, user_id: uuid.UUID, is_admin: bool
) -> bool | None:
    """None: no such report; False: someone else's (admins may delete any)."""
    obs = db.get(StationObservation, obs_id)
    if obs is None or obs.station_id != station_id:
        return None
    if obs.user_id != user_id and not is_admin:
        return False
    db.execute(delete(StationObservation).where(StationObservation.id == obs_id))
    db.commit()
    return True
