import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from ev_api.modules.optimizer.charging import ChargeCurve, CurvePoint
from ev_api.modules.optimizer.geometry import RouteLine, decode_polyline, haversine_km
from ev_api.modules.optimizer.plan import (
    Candidate,
    Profile,
    RouteInput,
    Rules,
    VehicleInput,
    optimize,
    profile_weights,
)

DEPART = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)
CURVE = ChargeCurve([CurvePoint(10, 200.0), CurvePoint(50, 100.0), CurvePoint(90, 25.0)])
FASTEST = profile_weights(Profile.FASTEST, 300)
CHEAPEST = profile_weights(Profile.CHEAPEST, 300)

# 75 kWh, 200 Wh/km => 0.2667 %/km => 100 % ~ 375 km.
VEHICLE = VehicleInput(
    capacity_kwh=75, wh_per_km=200, error_wh_per_km=10, start_soc=80, curve=CURVE
)


def _route(km: float) -> RouteInput:
    return RouteInput(distance_km=km, drive_min=km / 100 * 60, departure=DEPART)


def _station(
    km: float, kw: float = 150, price: float | None = 10, status: str = "UNKNOWN", off: float = 1
) -> Candidate:
    return Candidate(
        station_id=uuid.uuid4(),
        name=f"km {km}",
        along_km=km,
        off_km=off,
        max_power_kw=kw,
        status=status,
        unit_price=price,
        fixed_price=0.0,
    )


# --- geometry --------------------------------------------------------------------------------


def test_polyline_decodes_googles_documented_example() -> None:
    # Example from Google's "Encoded Polyline Algorithm Format" documentation.
    points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert points == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


def test_projection_along_and_off_route() -> None:
    # Straight line east along latitude 50.
    line = RouteLine([(50.0, 14.0), (50.0, 15.0)])
    near = line.project((50.018, 14.5))  # ~2 km north of the midpoint
    assert near.off_km == pytest.approx(2.0, abs=0.1)
    assert near.along_km == pytest.approx(line.length_km / 2, abs=0.5)
    assert line.project((50.18, 14.5)).off_km > 19
    assert haversine_km((50.0, 14.0), (50.0, 15.0)) == pytest.approx(line.length_km)


def test_chunk_boxes_cover_the_route_with_padding() -> None:
    line = RouteLine([(50.0, 14.0 + i * 0.1) for i in range(21)])  # ~143 km
    boxes = line.chunk_boxes(chunk_km=50, pad_km=5)
    assert len(boxes) == 3
    south, west, north, east = boxes[0]
    assert south < 50.0 - 0.04 and north > 50.0 + 0.04 and west < 14.0


# --- charge time ---------------------------------------------------------------------------


def test_charge_time_interpolates_and_is_capped_by_the_station() -> None:
    # 10 -> 11 % uses the power at 10.5 %: 200 - 100 * 0.5 / 40 = 198.75 kW, 0.75 kWh.
    assert CURVE.minutes(10, 11, 75, 350) == pytest.approx(0.75 / 198.75 * 60, rel=1e-6)
    # A 50 kW station caps everything at 50 kW.
    assert CURVE.minutes(10, 50, 75, 50) == pytest.approx(30 / 50 * 60)
    with pytest.raises(ValueError):
        CURVE.minutes(80, 95, 75, 150)  # above the highest observed SoC


# --- stop planning ---------------------------------------------------------------------------


def test_no_stop_when_range_suffices() -> None:
    plan = optimize(_route(200), VEHICLE, [_station(100)], FASTEST)
    assert plan.feasible and plan.stops == []
    assert plan.arrival_soc == pytest.approx(80 - 200 * 0.26667, abs=0.1)


def test_one_stop_when_needed_and_reserve_respected() -> None:
    plan = optimize(_route(400), VEHICLE, [_station(150), _station(250)], FASTEST)
    assert plan.feasible and len(plan.stops) == 1
    stop = plan.stops[0]
    assert stop.arrive_soc >= Rules().reserve_pct
    assert plan.arrival_soc >= Rules().arrival_pct
    assert stop.charge_min is not None and stop.charge_min > 0
    assert stop.eta > DEPART


def test_gap_without_station_is_infeasible_with_a_reason() -> None:
    plan = optimize(_route(600), VEHICLE, [_station(50)], FASTEST)
    assert not plan.feasible and plan.reason is not None and "mezera" in plan.reason
    plan = optimize(_route(600), VEHICLE, [], FASTEST)
    assert not plan.feasible and plan.reason is not None and "není použitelná" in plan.reason


def test_out_of_order_station_is_never_used() -> None:
    broken = _station(200, status="OUT_OF_ORDER")
    plan = optimize(_route(400), VEHICLE, [broken], FASTEST)
    assert not plan.feasible


def test_unknown_price_is_not_free_for_cheapest() -> None:
    priced = _station(200, price=12)
    unknown = _station(210, price=None)
    plan = optimize(_route(400), VEHICLE, [priced, unknown], CHEAPEST)
    assert [s.candidate for s in plan.stops] == [priced]


def test_fastest_and_cheapest_choose_different_stops() -> None:
    fast_expensive = _station(200, kw=300, price=15)
    slow_cheap = _station(205, kw=50, price=5)
    fastest = optimize(_route(400), VEHICLE, [fast_expensive, slow_cheap], FASTEST)
    cheapest = optimize(_route(400), VEHICLE, [fast_expensive, slow_cheap], CHEAPEST)
    assert [s.candidate for s in fastest.stops] == [fast_expensive]
    assert [s.candidate for s in cheapest.stops] == [slow_cheap]
    assert cheapest.priced_cost < fastest.priced_cost


def test_without_a_curve_charge_time_is_unknown() -> None:
    no_curve = replace(VEHICLE, curve=None)
    plan = optimize(_route(400), no_curve, [_station(200)], FASTEST)
    assert plan.feasible and plan.charge_min is None
    assert plan.stops[0].charge_min is None


def test_low_risk_keeps_a_larger_margin() -> None:
    low_risk = profile_weights(Profile.LOW_RISK, 300)
    stations = [_station(150), _station(250)]
    plan = optimize(_route(400), VEHICLE, stations, low_risk)
    assert plan.feasible
    assert min(s.arrive_soc for s in plan.stops) >= 20 and plan.arrival_soc >= 20
