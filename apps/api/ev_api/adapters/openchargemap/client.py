"""Open Charge Map API (static station data + operational status).

Verified 2026-12-17 from the OpenAPI spec in github.com/openchargemap/ocm-docs. Status is
"generally operational", never live free/occupied: see specs/CHARGING-PROVIDERS.md.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ev_api.modules.stations.records import ConnectorRecord, StationRecord, StationStatus

log = logging.getLogger(__name__)

SOURCE_SYSTEM = "openchargemap"
URL = "https://api.openchargemap.io/v3/poi"
CLIENT = "ev-route-optimizer"
USER_AGENT = "ev-route-optimizer/0.1"  # identifies the app only, nothing about its owner
TIMEOUT_S = 30

# (url, headers) -> response body; raises on HTTP / network errors
Transport = Callable[[str, dict[str, str]], bytes]


def _urllib_get(url: str, headers: dict[str, str]) -> bytes:
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return bytes(response.read())


def _title(obj: Any) -> str | None:
    return obj.get("Title") if isinstance(obj, dict) else None


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:  # crowd-sourced data: one odd date must not fail the whole sweep
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def station_from_poi(poi: dict[str, Any]) -> StationRecord | None:
    address = poi.get("AddressInfo") or {}
    lat, lon = address.get("Latitude"), address.get("Longitude")
    if lat is None or lon is None:
        return None
    status_type = poi.get("StatusType") or {}
    # IsOperational is nullable; true only means "operates", not "free now".
    operational = status_type.get("IsOperational")
    provider = poi.get("DataProvider") or {}
    country = address.get("Country") or {}
    return StationRecord(
        source_system=SOURCE_SYSTEM,
        source_entity_id=str(poi["ID"]),
        name=address.get("Title") or f"Open Charge Map {poi['ID']}",
        operator=_title(poi.get("OperatorInfo")),
        address=", ".join(
            str(part)
            for part in (address.get("AddressLine1"), address.get("Postcode"), address.get("Town"))
            if part
        )
        or None,
        country_code=country.get("ISOCode"),
        lat=float(lat),
        lon=float(lon),
        connectors=tuple(
            ConnectorRecord(
                kind=_title(c.get("ConnectionType")),
                current=_title(c.get("CurrentType")),
                power_kw=float(c["PowerKW"]) if c.get("PowerKW") is not None else None,
                quantity=int(c.get("Quantity") or 1),
            )
            for c in poi.get("Connections") or []
        ),
        status=StationStatus.OUT_OF_ORDER if operational is False else StationStatus.UNKNOWN,
        source_status=_title(status_type),
        data_provider=_title(provider),
        licence=provider.get("License"),
        source_timestamp=_time(poi.get("DateLastStatusUpdate") or poi.get("DateLastVerified")),
    )


class OpenChargeMapProvider:
    source_system = SOURCE_SYSTEM

    def __init__(self, api_key: str, transport: Transport = _urllib_get) -> None:
        self._api_key = api_key
        self._transport = transport

    def get_stations(
        self, region: str, cursor: str | None, limit: int
    ) -> tuple[list[StationRecord], str | None]:
        params = {
            "output": "json",
            "client": CLIENT,
            "countrycode": region,
            "maxresults": limit,
            "compact": "false",  # keep reference objects (titles), not just ids
            "verbose": "false",  # drop null fields
            "sortby": "id_asc",
            "greaterthanid": cursor or "0",
        }
        headers = {"X-API-Key": self._api_key, "User-Agent": USER_AGENT}
        try:
            raw = self._transport(f"{URL}?{urllib.parse.urlencode(params)}", headers)
        except urllib.error.HTTPError as error:
            # Never log headers: they carry the API key.
            raise RuntimeError(f"Open Charge Map HTTP {error.code}") from None
        pois: list[dict[str, Any]] = json.loads(raw)
        if not pois:  # the server may cap maxresults below `limit`; only empty means done
            return [], None
        last_id = max(int(p["ID"]) for p in pois)
        if last_id <= int(cursor or 0):
            raise RuntimeError("Open Charge Map paging is not advancing")
        return [r for r in map(station_from_poi, pois) if r is not None], str(last_id)
