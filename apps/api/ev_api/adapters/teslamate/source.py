"""Read-only historical access to TeslaMate's PostgreSQL. Only SELECTs, in small id-ordered
batches (the Raspberry Pi is weak). The connection is also forced read-only server-side.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Engine, Row, create_engine, func, select
from sqlalchemy.engine import make_url

from ev_api.adapters.teslamate.schema import cars, charges, charging_processes, drives, positions
from ev_api.modules.telemetry.records import ChargeRecord, CurvePoint, TripRecord

SOURCE_SYSTEM = "teslamate"


def connect_args(url: str) -> dict[str, Any]:
    """Defense in depth on top of the SELECT-only role: read-only transactions, query timeout."""
    if make_url(url).get_backend_name() != "postgresql":
        return {}
    return {"options": "-c default_transaction_read_only=on -c statement_timeout=30000"}


def make_engine(url: str) -> Engine:
    return create_engine(url, connect_args=connect_args(url), pool_pre_ping=True, pool_size=1)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _num(value: Decimal | float | int | None, factor: float = 1.0) -> float | None:
    return None if value is None else float(value) * factor


def _seconds(minutes: int | None) -> int | None:
    return None if minutes is None else minutes * 60


MIN_RANGE_LOSS_KM = 0.1  # same eligibility rule as TeslaMate's own efficiency dashboards


def _energy_kwh(row: Row[Any]) -> float | None:
    """TeslaMate's consumption formula: rated range lost (km) x cars.efficiency (kWh/km)."""
    if None in (row.start_rated_range_km, row.end_rated_range_km, row.efficiency):
        return None
    loss_km = float(row.start_rated_range_km) - float(row.end_rated_range_km)
    if row.distance is None or loss_km < MIN_RANGE_LOSS_KM:
        return None
    return loss_km * float(row.efficiency)


def trip_from_row(row: Row[Any]) -> TripRecord:
    started = _utc(row.start_date)
    assert started is not None, "TeslaMate drive without start_date"
    return TripRecord(
        source_system=SOURCE_SYSTEM,
        source_entity_id=str(row.id),
        source_car_id=row.car_id,
        started_at=started,
        ended_at=_utc(row.end_date),
        distance_m=_num(row.distance, 1000),
        duration_s=_seconds(row.duration_min),
        start_odometer_m=_num(row.start_km, 1000),
        end_odometer_m=_num(row.end_km, 1000),
        start_soc_pct=row.start_soc,
        end_soc_pct=row.end_soc,
        start_rated_range_m=_num(row.start_rated_range_km, 1000),
        end_rated_range_m=_num(row.end_rated_range_km, 1000),
        outside_temp_avg_c=_num(row.outside_temp_avg),
        inside_temp_avg_c=_num(row.inside_temp_avg),
        speed_max_mps=_num(row.speed_max, 1 / 3.6),
        ascent_m=row.ascent,
        descent_m=row.descent,
        energy_used_kwh=_energy_kwh(row),
    )


def charge_from_row(row: Row[Any], curve: tuple[CurvePoint, ...] = ()) -> ChargeRecord:
    started = _utc(row.start_date)
    assert started is not None, "TeslaMate charging process without start_date"
    return ChargeRecord(
        source_system=SOURCE_SYSTEM,
        source_entity_id=str(row.id),
        source_car_id=row.car_id,
        started_at=started,
        ended_at=_utc(row.end_date),
        energy_added_kwh=_num(row.charge_energy_added),
        energy_used_kwh=_num(row.charge_energy_used),
        start_soc_pct=row.start_battery_level,
        end_soc_pct=row.end_battery_level,
        duration_s=_seconds(row.duration_min),
        outside_temp_avg_c=_num(row.outside_temp_avg),
        latitude=_num(row.latitude),
        longitude=_num(row.longitude),
        curve=curve,
    )


class TeslaMateSource:
    source_system = SOURCE_SYSTEM

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def trips_after(self, car_id: int, after_id: int, limit: int) -> Sequence[TripRecord]:
        start = positions.alias("start_pos")
        end = positions.alias("end_pos")
        query = (
            select(
                drives,
                cars.c.efficiency,
                start.c.battery_level.label("start_soc"),
                end.c.battery_level.label("end_soc"),
            )
            .outerjoin(cars, cars.c.id == drives.c.car_id)
            .outerjoin(start, start.c.id == drives.c.start_position_id)
            .outerjoin(end, end.c.id == drives.c.end_position_id)
            .where(drives.c.car_id == car_id, drives.c.id > after_id)
            .order_by(drives.c.id)
            .limit(limit)
        )
        with self.engine.connect() as conn:
            return [trip_from_row(row) for row in conn.execute(query)]

    def charges_after(self, car_id: int, after_id: int, limit: int) -> Sequence[ChargeRecord]:
        query = (
            select(charging_processes, positions.c.latitude, positions.c.longitude)
            .outerjoin(positions, positions.c.id == charging_processes.c.position_id)
            .where(charging_processes.c.car_id == car_id, charging_processes.c.id > after_id)
            .order_by(charging_processes.c.id)
            .limit(limit)
        )
        with self.engine.connect() as conn:
            rows = list(conn.execute(query))
            finished = [row.id for row in rows if row.end_date is not None]
            curves = self._curves(conn, finished) if finished else {}
        return [charge_from_row(row, curves.get(row.id, ())) for row in rows]

    @staticmethod
    def _curves(conn: Any, process_ids: list[int]) -> dict[int, tuple[CurvePoint, ...]]:
        """One point per process and SoC (max power), DC only; aggregated on the Pi side."""
        query = (
            select(
                charges.c.charging_process_id,
                charges.c.battery_level,
                func.max(charges.c.charger_power).label("power"),
            )
            .where(
                charges.c.charging_process_id.in_(process_ids),
                charges.c.fast_charger_present.is_(True),
                charges.c.battery_level.is_not(None),
                charges.c.charger_power > 0,
            )
            .group_by(charges.c.charging_process_id, charges.c.battery_level)
            .order_by(charges.c.charging_process_id, charges.c.battery_level)
        )
        points: dict[int, list[CurvePoint]] = {}
        for process_id, soc, power in conn.execute(query):
            points.setdefault(process_id, []).append(CurvePoint(soc, float(power)))
        return {pid: tuple(p) for pid, p in points.items()}
