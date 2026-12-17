"""Observed DC charging curve of the vehicle (pure, no I/O).

Per SoC percent, the 90th percentile of the per-session maximum power. A session on a slow
charger only shows the charger's limit, so a high percentile keeps the vehicle's own envelope
instead of averaging it down.
"""

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass

PERCENTILE = 0.9


@dataclass(frozen=True)
class CurveBand:
    soc_pct: int
    power_kw: float
    sessions: int


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile (no interpolation): always a power that was really observed."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def fit_curve(points: list[tuple[uuid.UUID, int, float]]) -> list[CurveBand]:
    by_soc: dict[int, dict[uuid.UUID, float]] = defaultdict(dict)
    for session_id, soc, power in points:
        if 0 <= soc <= 100 and power > 0:
            current = by_soc[soc].get(session_id, 0.0)
            by_soc[soc][session_id] = max(current, power)
    return [
        CurveBand(soc, percentile(list(sessions.values()), PERCENTILE), len(sessions))
        for soc, sessions in sorted(by_soc.items())
    ]
