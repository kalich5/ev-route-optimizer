"""Route geometry: encoded polyline decoding and station position along the route (pure)."""

import math
from dataclasses import dataclass

EARTH_KM = 6371.0


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Google Encoded Polyline Algorithm Format, precision 1e5."""
    points: list[tuple[float, float]] = []
    index = lat = lon = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / 1e5, lon / 1e5))
    return points


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_KM * math.asin(math.sqrt(h))


@dataclass(frozen=True)
class Projection:
    along_km: float  # distance from the start along the route to the closest point
    off_km: float  # straight-line distance from the route


class RouteLine:
    def __init__(self, points: list[tuple[float, float]]) -> None:
        if len(points) < 2:
            raise ValueError("A route needs at least two points")
        self.points = points
        self.cum_km = [0.0]
        for a, b in zip(points, points[1:], strict=False):
            self.cum_km.append(self.cum_km[-1] + haversine_km(a, b))

    @property
    def length_km(self) -> float:
        return self.cum_km[-1]

    def project(self, point: tuple[float, float]) -> Projection:
        best = Projection(0.0, math.inf)
        for i, (a, b) in enumerate(zip(self.points, self.points[1:], strict=False)):
            # Local equirectangular plane around the segment: fine for km-scale distances.
            scale = math.cos(math.radians((a[0] + b[0]) / 2))
            ax, ay = a[1] * scale, a[0]
            bx, by = b[1] * scale, b[0]
            px, py = point[1] * scale, point[0]
            dx, dy = bx - ax, by - ay
            length2 = dx * dx + dy * dy
            t = (
                0.0
                if length2 == 0
                else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
            )
            closest = (ay + t * dy, (ax + t * dx) / scale)
            off = haversine_km(point, closest)
            if off < best.off_km:
                segment_km = self.cum_km[i + 1] - self.cum_km[i]
                best = Projection(self.cum_km[i] + t * segment_km, off)
        return best

    def chunk_boxes(
        self, chunk_km: float, pad_km: float
    ) -> list[tuple[float, float, float, float]]:
        """(south, west, north, east) boxes covering the route in pieces of about chunk_km."""
        boxes: list[tuple[float, float, float, float]] = []
        start = 0
        for i in range(1, len(self.points)):
            if self.cum_km[i] - self.cum_km[start] >= chunk_km or i == len(self.points) - 1:
                lats = [p[0] for p in self.points[start : i + 1]]
                lons = [p[1] for p in self.points[start : i + 1]]
                pad_lat = pad_km / 111.0
                pad_lon = pad_km / (111.0 * max(0.1, math.cos(math.radians(sum(lats) / len(lats)))))
                boxes.append(
                    (
                        min(lats) - pad_lat,
                        min(lons) - pad_lon,
                        max(lats) + pad_lat,
                        max(lons) + pad_lon,
                    )
                )
                start = i
        return boxes
