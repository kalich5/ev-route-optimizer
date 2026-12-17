"""Charging time from the vehicle's observed curve (pure). Never from charger maximum alone."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CurvePoint:
    soc_pct: int
    power_kw: float


class ChargeCurve:
    """Observed p90 power per SoC (Phase 05); linear between bands, nothing above the top band."""

    def __init__(self, points: list[CurvePoint]) -> None:
        self.points = sorted(points, key=lambda p: p.soc_pct)

    @property
    def max_soc(self) -> int:
        return self.points[-1].soc_pct if self.points else 0

    def power_at(self, soc: float) -> float:
        pts = self.points
        if soc <= pts[0].soc_pct:
            return pts[0].power_kw
        for a, b in zip(pts, pts[1:], strict=False):
            if a.soc_pct <= soc <= b.soc_pct:
                span = b.soc_pct - a.soc_pct
                return a.power_kw + (b.power_kw - a.power_kw) * (soc - a.soc_pct) / span
        return pts[-1].power_kw

    def minutes(
        self, from_soc: float, to_soc: float, capacity_kwh: float, station_kw: float
    ) -> float:
        """Time to charge from_soc -> to_soc in 1 % steps at min(curve, station) power."""
        if to_soc > self.max_soc:
            raise ValueError("Target above the highest observed SoC")
        total_h = 0.0
        soc = from_soc
        while soc < to_soc - 1e-9:
            step = min(1.0, to_soc - soc)
            power = min(self.power_at(soc + step / 2), station_kw)
            total_h += capacity_kwh * step / 100 / power
            soc += step
        return total_h * 60
