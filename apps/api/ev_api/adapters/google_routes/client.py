"""Google Routes API (computeRoutes), traffic-aware driving with alternatives.

Billing: TRAFFIC_AWARE is the Pro SKU, one billed event per request (alternatives included).
"""

import json
import logging
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ev_api.modules.routing.records import (
    LatLng,
    RouteOption,
    RoutingRejected,
    RoutingUnavailable,
)

log = logging.getLogger(__name__)

URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
# Only what we use: cost and latency grow with the fields requested.
FIELD_MASK = ",".join(
    f"routes.{f}"
    for f in (
        "distanceMeters",
        "duration",
        "staticDuration",
        "polyline.encodedPolyline",
        "routeLabels",
        "warnings",
    )
)
TIMEOUT_S = 10

# (url, body, headers) -> (status, response body)
Transport = Callable[[str, bytes, dict[str, str]], tuple[int, bytes]]


def _urllib_post(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            return int(response.status), bytes(response.read())
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def _waypoint(point: LatLng) -> dict[str, Any]:
    return {"location": {"latLng": {"latitude": point.lat, "longitude": point.lon}}}


def request_body(origin: LatLng, destination: LatLng, departure: datetime | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "origin": _waypoint(origin),
        "destination": _waypoint(destination),
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
        # No intermediates: Google returns no alternatives for requests with them.
        "computeAlternativeRoutes": True,
        "polylineQuality": "OVERVIEW",
    }
    if departure is not None:
        body["departureTime"] = departure.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return body


def _seconds(value: str | None) -> float:
    return float(value.removesuffix("s")) if value else 0.0


def options_from_response(payload: dict[str, Any]) -> list[RouteOption]:
    return [
        RouteOption(
            distance_m=int(route.get("distanceMeters", 0)),
            duration_s=_seconds(route.get("duration")),
            static_duration_s=_seconds(route.get("staticDuration")),
            polyline=route.get("polyline", {}).get("encodedPolyline", ""),
            labels=tuple(route.get("routeLabels", ())),
            warnings=tuple(route.get("warnings", ())),
        )
        for route in payload.get("routes", [])
    ]


class GoogleRoutesProvider:
    def __init__(self, api_key: str, transport: Transport = _urllib_post) -> None:
        self._api_key = api_key
        self._transport = transport

    def compute_routes(
        self, origin: LatLng, destination: LatLng, departure: datetime | None
    ) -> list[RouteOption]:
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": FIELD_MASK,
        }
        body = json.dumps(request_body(origin, destination, departure)).encode()
        try:
            status, raw = self._transport(URL, body, headers)
        except (OSError, TimeoutError) as error:  # URLError is an OSError
            raise RoutingUnavailable(f"Google Routes unreachable: {error}") from error
        if status == 200:
            return options_from_response(json.loads(raw))
        # Error body is only logged (never the headers: they carry the API key).
        message = raw[:500].decode(errors="replace")
        log.warning("Google Routes HTTP %s: %s", status, message)
        # 401/403: key, IP restriction or billing - operator config, so cached results may help.
        if status in (401, 403, 429) or status >= 500:
            raise RoutingUnavailable(f"Google Routes HTTP {status}")
        raise RoutingRejected("Route request rejected by the provider")
