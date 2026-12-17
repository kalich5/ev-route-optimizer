"""Bridge to an Android worker (emulator + provider app, e.g. driven by ARTEMIS) on the LAN.

The worker is a separate, replaceable service: this adapter only sends a structured request and
validates the normalized answer (contract: specs/ANDROID-ARTEMIS.md). Nothing here knows which
app or automation tool the worker uses; the core works without it.
"""

import json
import logging
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from ev_api.modules.stations.records import StationStatus, StatusRecord

log = logging.getLogger(__name__)

CONTRACT_VERSION = 1
USER_AGENT = "ev-route-optimizer/0.1"  # identifies the app only, nothing about its owner
TIMEOUT_S = 120  # the worker drives a real app; a request may take a while
MAX_ITEMS = 2000
MAX_CLOCK_SKEW = timedelta(minutes=5)

# (url, body, headers) -> response body; raises on HTTP / network errors
Transport = Callable[[str, bytes, dict[str, str]], bytes]


def _urllib_post(url: str, body: bytes, headers: dict[str, str]) -> bytes:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return bytes(response.read())


class InvalidResponse(Exception):
    """The worker's answer breaks the contract; nothing of it is applied."""


def _status(value: Any) -> StationStatus:
    try:
        return StationStatus(value)
    except ValueError:
        return StationStatus.UNKNOWN  # a status we do not know is not a status


def _item(raw: Any, app: str, now: datetime) -> StatusRecord | None:
    """One normalized record, or None (logged) when it breaks the contract."""
    try:
        observed = datetime.fromisoformat(raw["observed_at"])
        lat, lon = float(raw["lat"]), float(raw["lon"])
        station_id = str(raw["station_id"])[:64]
        source_status = raw.get("source_status")
        if observed.tzinfo is None:
            raise ValueError("observed_at without time zone")
        if observed > now + MAX_CLOCK_SKEW:
            raise ValueError("observed_at in the future")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("position out of range")
        if not station_id or (source_status is not None and not isinstance(source_status, str)):
            raise ValueError("bad station_id / source_status")
    except (KeyError, TypeError, ValueError) as error:
        log.warning("Android worker: dropped item %r: %s", raw, error)
        return None
    return StatusRecord(
        source_system=f"android:{app}",
        source_entity_id=station_id,
        status=_status(raw.get("status")),
        source_status=source_status[:100] if source_status else None,
        observed_at=observed.astimezone(UTC),
        lat=lat,
        lon=lon,
    )


class AndroidWorkerProvider:
    """AvailabilityProvider over the Android worker's HTTP contract."""

    def __init__(self, url: str, token: str = "", transport: Transport = _urllib_post) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.transport = transport
        self.source_system = "android"

    def get_availability(self, now: datetime | None = None) -> list[StatusRecord]:
        now = now or datetime.now(UTC)
        headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        body = json.dumps({"contract": CONTRACT_VERSION, "request": "availability"}).encode()
        raw = self.transport(f"{self.url}/v1/availability", body, headers)
        try:
            data = json.loads(raw)
            if data.get("contract") != CONTRACT_VERSION:
                raise InvalidResponse(f"contract {data.get('contract')!r}")
            app = str(data["app"]).strip().lower()[:30]
            items = data["items"]
            if not app or not isinstance(items, list) or len(items) > MAX_ITEMS:
                raise InvalidResponse("missing app or bad items")
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise InvalidResponse(str(error)) from error
        records = [r for r in (_item(i, app, now) for i in items) if r is not None]
        log.info("Android worker (%s): %s of %s items valid", app, len(records), len(items))
        return records
