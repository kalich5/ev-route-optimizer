import threading
import zlib
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.routing.models import RouteCacheEntry
from ev_api.modules.routing.records import LatLng, RouteOption, RoutingProvider, RoutingUnavailable
from ev_api.modules.routing.schemas import RouteOptionOut, ScenarioOut, ScenariosIn, ScenariosOut

PREFERENCE = "TRAFFIC_AWARE"
BUCKET = timedelta(minutes=15)
NOW_TOLERANCE = timedelta(minutes=1)
NEAR = timedelta(hours=1)
TTL_NEAR = timedelta(minutes=10)  # live traffic changes quickly
TTL_FAR = timedelta(hours=6)  # far departures rely on historical traffic

# shortcut: per-process dedup (compose runs one uvicorn worker); Redis lock when scaled out.
_LOCKS = [threading.Lock() for _ in range(64)]


class PastDeparture(ValueError):
    pass


def _bucket(at: datetime) -> datetime:
    # UTC so the key never mixes wall-clock times of different offsets.
    epoch = at.timestamp()
    return datetime.fromtimestamp(epoch - epoch % BUCKET.total_seconds(), UTC)


def cache_key(origin: LatLng, destination: LatLng, bucket: datetime) -> str:
    # ~10 m rounding so the same places hit the same entry.
    def pt(p: LatLng) -> str:
        return f"{p.lat:.4f},{p.lon:.4f}"

    return f"{pt(origin)}>{pt(destination)}@{bucket:%Y%m%dT%H%M}|{PREFERENCE}"


def _out(option: dict[str, Any]) -> RouteOptionOut:
    return RouteOptionOut(
        **option, traffic_delay_s=option["duration_s"] - option["static_duration_s"]
    )


def _scenario(
    db: Session,
    provider: RoutingProvider,
    origin: LatLng,
    destination: LatLng,
    departure: datetime | None,
    now: datetime,
) -> ScenarioOut:
    leave = departure or now
    key = cache_key(origin, destination, _bucket(leave))
    with _LOCKS[zlib.crc32(key.encode()) % len(_LOCKS)]:
        entry = db.get(RouteCacheEntry, key)
        cached, stale = True, False
        if entry is None or entry.expires_at <= now:
            try:
                options = provider.compute_routes(origin, destination, departure)
            except RoutingUnavailable:
                if entry is None:
                    raise
                stale = True  # failure isolation: serve the expired result, flagged
            else:
                entry = _store(db, key, entry, _bucket(leave), options, now)
                cached = False
    routes = [_out(o) for o in entry.options]
    fastest = min((r.duration_s for r in routes), default=None)
    return ScenarioOut(
        departure_at=leave,
        routes=routes,
        fetched_at=entry.fetched_at,
        cached=cached,
        stale=stale,
        arrival_at=leave + timedelta(seconds=fastest) if fastest is not None else None,
        fastest_duration_s=fastest,
        slower_than_best_s=None,
    )


def _store(
    db: Session,
    key: str,
    entry: RouteCacheEntry | None,
    bucket: datetime,
    options: list[RouteOption],
    now: datetime,
) -> RouteCacheEntry:
    if entry is None:
        entry = RouteCacheEntry(key=key)
        db.add(entry)
    entry.departure_at = bucket
    entry.fetched_at = now
    # Far departures are re-fetched once they come near, to get live instead of typical traffic.
    near_ttl = now + TTL_NEAR
    entry.expires_at = max(near_ttl, min(now + TTL_FAR, bucket - NEAR))
    entry.options = [
        {**asdict(o), "labels": list(o.labels), "warnings": list(o.warnings)} for o in options
    ]
    try:
        db.commit()
    except IntegrityError:  # another process stored the same key meanwhile; theirs is as good
        db.rollback()
        stored = db.get(RouteCacheEntry, key)
        assert stored is not None
        return stored
    return entry


def scenarios(
    db: Session, provider: RoutingProvider, request: ScenariosIn, now: datetime | None = None
) -> ScenariosOut:
    now = now or utcnow()
    departures: list[datetime | None] = []
    requested: list[datetime | None] = [*request.departures] or [None]
    for at in requested:
        if at is not None and at < now - NOW_TOLERANCE:
            raise PastDeparture(f"Departure {at.isoformat()} is in the past")
        departures.append(None if at is None or at <= now + NOW_TOLERANCE else at)
    origin = LatLng(request.origin.lat, request.origin.lon)
    destination = LatLng(request.destination.lat, request.destination.lon)

    results = [_scenario(db, provider, origin, destination, d, now) for d in departures]

    timed = [(i, s) for i, s in enumerate(results) if s.fastest_duration_s is not None]
    best = min((s.fastest_duration_s or 0 for _, s in timed), default=None)
    for _, s in timed:
        s.slower_than_best_s = (s.fastest_duration_s or 0) - (best or 0)
    return ScenariosOut(
        scenarios=results,
        fastest_index=min(timed, key=lambda t: t[1].fastest_duration_s or 0)[0] if timed else None,
        earliest_arrival_index=(
            min(timed, key=lambda t: t[1].arrival_at or now)[0] if timed else None
        ),
    )
