"""TeslaMate MQTT topics (teslamate/cars/<car_id>/<field>, verified against the TeslaMate MQTT
docs) mapped to normalized live-state fields. Payloads are plain strings; empty means unknown.
"""

import logging
import re
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

TOPIC_FILTER = "teslamate/cars/+/+"
_TOPIC = re.compile(r"^teslamate/cars/(\d+)/([a-z_]+)$")


def _int(raw: str) -> int:
    return round(float(raw))


def _bool(raw: str) -> bool:
    if raw not in ("true", "false"):
        raise ValueError(raw)
    return raw == "true"


# TeslaMate field -> (normalized field, converter). Units: km -> m, km/h -> m/s.
FIELDS: dict[str, tuple[str, Callable[[str], Any]]] = {
    "state": ("state", str),
    "charging_state": ("charging_state", str),
    "plugged_in": ("plugged_in", _bool),
    "battery_level": ("soc_pct", _int),
    "usable_battery_level": ("usable_soc_pct", _int),
    "est_battery_range_km": ("est_range_m", lambda v: float(v) * 1000),
    "rated_battery_range_km": ("rated_range_m", lambda v: float(v) * 1000),
    "latitude": ("latitude", float),
    "longitude": ("longitude", float),
    "speed": ("speed_mps", lambda v: float(v) / 3.6),
    "power": ("power_kw", float),
    "charger_power": ("charger_power_kw", float),
    "odometer": ("odometer_m", lambda v: float(v) * 1000),
    "outside_temp": ("outside_temp_c", float),
    "inside_temp": ("inside_temp_c", float),
}


def parse(topic: str, payload: bytes | bytearray) -> tuple[int, dict[str, Any]] | None:
    """Returns (car_id, {field: value}) or None for topics this app does not use."""
    match = _TOPIC.match(topic)
    if match is None or match.group(2) not in FIELDS:
        return None
    field, convert = FIELDS[match.group(2)]
    raw = payload.decode("utf-8", errors="replace").strip()
    if raw in ("", "nil", "null"):
        return int(match.group(1)), {field: None}
    try:
        return int(match.group(1)), {field: convert(raw)}
    except ValueError:
        log.warning("Unparseable TeslaMate value %r on %s", raw, topic)
        return None
