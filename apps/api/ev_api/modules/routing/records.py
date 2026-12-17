"""Routing port: normalized route options, independent of the provider."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class LatLng:
    lat: float
    lon: float


@dataclass(frozen=True)
class RouteOption:
    distance_m: int
    duration_s: float  # traffic-aware
    static_duration_s: float  # without traffic (baseline)
    polyline: str  # encoded polyline
    labels: tuple[str, ...]
    warnings: tuple[str, ...]


class RoutingUnavailable(Exception):
    """Provider down, timed out or out of quota: a cached result may still be served."""


class RoutingRejected(Exception):
    """Provider refused the request itself (bad input); retrying will not help."""


class RoutingProvider(Protocol):
    def compute_routes(
        self, origin: LatLng, destination: LatLng, departure: datetime | None
    ) -> list[RouteOption]:
        """Traffic-aware driving routes incl. alternatives; departure None means now."""
        ...
