"""Data quality rules. Bad records are kept and flagged for audit, never dropped."""

from ev_api.modules.telemetry.models import Quality
from ev_api.modules.telemetry.records import ChargeRecord, TripRecord

MAX_PLAUSIBLE_AVG_SPEED_MPS = 250 / 3.6


def _soc_ok(value: int | None) -> bool:
    return value is None or 0 <= value <= 100


def _verdict(invalid: list[str], suspicious: list[str]) -> tuple[Quality, str | None]:
    if invalid:
        return Quality.INVALID, "; ".join(invalid + suspicious)[:300]
    if suspicious:
        return Quality.SUSPICIOUS, "; ".join(suspicious)[:300]
    return Quality.VALID, None


def assess_trip(trip: TripRecord) -> tuple[Quality, str | None]:
    invalid: list[str] = []
    suspicious: list[str] = []
    if trip.ended_at is not None and trip.ended_at < trip.started_at:
        invalid.append("ends before it starts")
    if trip.distance_m is not None and trip.distance_m < 0:
        invalid.append("negative distance")
    if (
        trip.start_odometer_m is not None
        and trip.end_odometer_m is not None
        and trip.end_odometer_m < trip.start_odometer_m
    ):
        invalid.append("odometer decreased")
    if trip.distance_m == 0:
        suspicious.append("zero distance")
    if not (_soc_ok(trip.start_soc_pct) and _soc_ok(trip.end_soc_pct)):
        suspicious.append("SoC outside 0-100")
    elif (
        trip.start_soc_pct is not None
        and trip.end_soc_pct is not None
        and trip.end_soc_pct > trip.start_soc_pct + 2
    ):
        suspicious.append("SoC increased while driving")
    if (
        trip.distance_m
        and trip.duration_s
        and trip.distance_m / trip.duration_s > (MAX_PLAUSIBLE_AVG_SPEED_MPS)
    ):
        suspicious.append("implausible average speed")
    return _verdict(invalid, suspicious)


def assess_charge(charge: ChargeRecord, battery_kwh: float | None) -> tuple[Quality, str | None]:
    invalid: list[str] = []
    suspicious: list[str] = []
    if charge.ended_at is not None and charge.ended_at < charge.started_at:
        invalid.append("ends before it starts")
    if charge.energy_added_kwh is not None and charge.energy_added_kwh < 0:
        invalid.append("negative energy added")
    if charge.energy_added_kwh == 0:
        suspicious.append("no energy added")
    if not (_soc_ok(charge.start_soc_pct) and _soc_ok(charge.end_soc_pct)):
        suspicious.append("SoC outside 0-100")
    elif (
        charge.start_soc_pct is not None
        and charge.end_soc_pct is not None
        and charge.end_soc_pct < charge.start_soc_pct
    ):
        suspicious.append("SoC decreased while charging")
    if battery_kwh and charge.energy_added_kwh and charge.energy_added_kwh > battery_kwh * 1.1:
        suspicious.append("more energy than battery capacity")
    return _verdict(invalid, suspicious)
