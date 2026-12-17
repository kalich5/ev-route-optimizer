"""Charging-stop planning and scoring for one route option (pure: dataclasses in and out).

Score (MASTER.md §2) in one unit per profile: weighted minutes and money.
  time  = driving with traffic + charging + detour + waiting per stop
  cost  = charging cost in the plan currency (unknown prices get a penalty, never 0)
  risk  = station reliability (status not known to be free, family-reported failures)
          + low battery margin
"""

import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum

from ev_api.modules.optimizer.charging import ChargeCurve


class Profile(StrEnum):
    FASTEST = "fastest"
    CHEAPEST = "cheapest"
    BALANCED = "balanced"
    LOW_RISK = "low_risk"
    CUSTOM = "custom"


@dataclass(frozen=True)
class Weights:
    time_per_min: float
    cost_per_unit: float  # per unit of the plan currency
    risk_per_min: float
    extra_reserve_pct: float = 0.0  # added to every SoC floor
    use_error_margin: bool = False  # add the model's recent MAE to consumption


def profile_weights(profile: Profile, value_of_time_per_hour: float) -> Weights:
    return {
        Profile.FASTEST: Weights(1.0, 0.0, 0.2),
        Profile.CHEAPEST: Weights(0.01, 1.0, 0.2),
        Profile.BALANCED: Weights(value_of_time_per_hour / 60, 1.0, 0.5),
        Profile.LOW_RISK: Weights(1.0, 0.0, 3.0, extra_reserve_pct=10, use_error_margin=True),
    }[profile]


@dataclass(frozen=True)
class Candidate:
    station_id: uuid.UUID
    name: str
    along_km: float
    off_km: float
    max_power_kw: float
    status: str
    unit_price: float | None  # per kWh in the plan currency at the expected ETA; None = unknown
    fixed_price: float  # session-related part of the price
    fail_p: float = 0.0  # failure probability above the no-reports prior (0 = nothing known)


@dataclass(frozen=True)
class RouteInput:
    distance_km: float
    drive_min: float  # traffic-aware
    departure: datetime


@dataclass(frozen=True)
class VehicleInput:
    capacity_kwh: float
    wh_per_km: float
    error_wh_per_km: float  # recent MAE of the consumption model
    start_soc: float
    curve: ChargeCurve | None


@dataclass(frozen=True)
class Rules:
    reserve_pct: float = 10.0  # never arrive at a charger below this
    arrival_pct: float = 10.0  # at the destination
    max_stops: int = 3
    targets: tuple[int, ...] = (50, 60, 70, 80, 90)
    wait_min_per_stop: float = 3.0  # availability is mostly unknown
    unknown_status_min: float = 5.0  # reliability penalty for a stop not known to be free
    low_soc_pct: float = 20.0  # below this, each % adds a minute of battery risk
    failure_min: float = 60.0  # a failed stop: drive on to another charger, maybe low on charge


@dataclass(frozen=True)
class Stop:
    candidate: Candidate
    arrive_soc: float
    depart_soc: float
    energy_kwh: float
    charge_min: float | None  # None: no observed charging curve
    detour_km: float
    eta: datetime


@dataclass
class PlanResult:
    feasible: bool
    reason: str | None = None
    stops: list[Stop] = field(default_factory=list)
    arrival_soc: float = 0.0
    min_soc: float = 0.0
    drive_min: float = 0.0
    charge_min: float | None = 0.0
    detour_min: float = 0.0
    wait_min: float = 0.0
    risk_min: float = 0.0
    priced_cost: float = 0.0  # DP estimate of known prices in the plan currency
    unknown_price_kwh: float = 0.0
    score: float = float("inf")


def _stop_risk(rules: Rules, cand: Candidate, arrive_soc: float) -> float:
    return (
        rules.unknown_status_min * (cand.status != "AVAILABLE")
        + rules.failure_min * cand.fail_p
        + max(0.0, rules.low_soc_pct - arrive_soc)
    )


def _minutes_table(curve: ChargeCurve, capacity: float, station_kw: float) -> list[float]:
    """Cumulative charging minutes from 0 % to each whole % (up to the curve's top band)."""
    table = [0.0]
    for soc in range(1, curve.max_soc + 1):
        table.append(table[-1] + curve.minutes(soc - 1, soc, capacity, station_kw))
    return table


def _at(table: list[float], soc: float) -> float:
    low = int(soc)
    if low >= len(table) - 1:
        return table[-1]
    return table[low] + (table[low + 1] - table[low]) * (soc - low)


def optimize(
    route: RouteInput,
    vehicle: VehicleInput,
    candidates: list[Candidate],
    weights: Weights,
    rules: Rules = Rules(),
) -> PlanResult:
    wh = vehicle.wh_per_km + (vehicle.error_wh_per_km if weights.use_error_margin else 0.0)
    pct_per_km = wh / 1000 / vehicle.capacity_kwh * 100
    speed = route.distance_km / max(route.drive_min, 1.0)  # km per minute
    reserve = rules.reserve_pct + weights.extra_reserve_pct
    arrival_floor = rules.arrival_pct + weights.extra_reserve_pct
    usable = [c for c in candidates if c.status != "OUT_OF_ORDER" and c.max_power_kw > 0]
    usable.sort(key=lambda c: c.along_km)
    known = [c.unit_price for c in usable if c.unit_price is not None]
    unknown_penalty = max(known) * 1.5 if known else 0.0  # never price an unknown as free

    tables: dict[float, list[float]] = {}
    if vehicle.curve is not None and vehicle.curve.points:
        for c in usable:
            if c.max_power_kw not in tables:
                tables[c.max_power_kw] = _minutes_table(
                    vehicle.curve, vehicle.capacity_kwh, c.max_power_kw
                )
    targets = [
        t for t in rules.targets if vehicle.curve is None or t <= max(vehicle.curve.max_soc, 0)
    ]

    # Nodes: start (-1), candidates (0..n-1), end (n). State: (node, depart soc); each keeps
    # its best score, back-pointer, stop, lowest SoC so far and number of stops.
    # shortcut: one state per (node, soc) regardless of stop count; the per-stop wait already
    # penalises extra stops, so a cheaper path with more stops rarely blocks a needed one.
    end = len(usable)
    Key = tuple[int, float]
    Entry = tuple[float, Key | None, Stop | None, float, int]
    best: dict[Key, Entry] = {(-1, vehicle.start_soc): (0.0, None, None, vehicle.start_soc, 0)}
    by_node: dict[int, list[Key]] = {-1: [(-1, vehicle.start_soc)]}

    def along(node: int) -> float:
        return 0.0 if node == -1 else route.distance_km if node == end else usable[node].along_km

    def off(node: int) -> float:
        return usable[node].off_km if 0 <= node < end else 0.0

    final: list[tuple[float, Key, float]] = []
    for node in range(-1, end):
        for key in by_node.get(node, []):
            score, _, _, min_soc, n_stops = best[key]
            soc = key[1]
            for nxt in range(node + 1, end + 1):
                gap = along(nxt) - along(node)
                if gap * pct_per_km > soc - min(reserve, arrival_floor):
                    break  # stations are sorted: everything further is out of reach too
                leg_km = gap + off(node) + off(nxt)
                arrive = soc - leg_km * pct_per_km
                if nxt == end:
                    if arrive >= arrival_floor:
                        battery = max(0.0, rules.low_soc_pct - arrive)
                        final.append((score + weights.risk_per_min * battery, key, arrive))
                    continue
                if arrive < reserve or n_stops >= rules.max_stops:
                    continue
                cand = usable[nxt]
                drive_to = route.drive_min * cand.along_km / max(route.distance_km, 1e-9)
                for target in targets:
                    if target <= arrive + 1:
                        continue
                    energy = (target - arrive) / 100 * vehicle.capacity_kwh
                    table = tables.get(cand.max_power_kw)
                    charge_min = _at(table, target) - _at(table, arrive) if table else None
                    detour_min = 2 * cand.off_km / max(speed, 1e-9)
                    price = (
                        cand.unit_price * energy + cand.fixed_price
                        if cand.unit_price is not None
                        else unknown_penalty * energy
                    )
                    risk = _stop_risk(rules, cand, arrive)
                    # Without a curve, energy stands in for time only to order the choices.
                    time_cost = (charge_min if charge_min is not None else energy) + detour_min
                    new_score = (
                        score
                        + weights.time_per_min * (time_cost + rules.wait_min_per_stop)
                        + weights.cost_per_unit * price
                        + weights.risk_per_min * risk
                    )
                    new_key = (nxt, float(target))
                    if new_key in best and new_score >= best[new_key][0]:
                        continue
                    if new_key not in best:
                        by_node.setdefault(nxt, []).append(new_key)
                    stop = Stop(
                        candidate=cand,
                        arrive_soc=arrive,
                        depart_soc=float(target),
                        energy_kwh=energy,
                        charge_min=charge_min,
                        detour_km=2 * cand.off_km,
                        eta=route.departure + timedelta(minutes=drive_to),
                    )
                    best[new_key] = (new_score, key, stop, min(min_soc, arrive), n_stops + 1)

    if not final:
        needed = vehicle.start_soc - route.distance_km * pct_per_km < arrival_floor
        reason = (
            "Je nutné nabíjet, ale podél trasy není použitelná stanice"
            if needed and not usable
            else "Nabíjecí zastávky nejdou navázat (mezera mezi stanicemi je příliš dlouhá)"
        )
        return PlanResult(feasible=False, reason=reason, drive_min=route.drive_min)

    score, key, arrival = min(final, key=lambda f: f[0])
    stops: list[Stop] = []
    min_soc = best[key][3]
    cursor: Key | None = key
    while cursor is not None:
        _, previous, made, _, _ = best[cursor]
        if made is not None:
            stops.append(made)
        cursor = previous
    stops.reverse()
    # The DP placed each stop by driving time only; earlier stops delay the later ones.
    delay = 0.0
    for i, s in enumerate(stops):
        stops[i] = replace(s, eta=s.eta + timedelta(minutes=delay))
        delay += (s.charge_min or 0.0) + s.detour_km / max(speed, 1e-9) + rules.wait_min_per_stop

    unknown_kwh = sum(s.energy_kwh for s in stops if s.candidate.unit_price is None)
    priced = sum(
        s.candidate.unit_price * s.energy_kwh + s.candidate.fixed_price
        for s in stops
        if s.candidate.unit_price is not None
    )
    charge_times = [s.charge_min for s in stops]
    charge_min = None if None in charge_times else sum(t for t in charge_times if t is not None)
    detour_min = sum(s.detour_km for s in stops) / max(speed, 1e-9)
    wait_min = rules.wait_min_per_stop * len(stops)
    risk_min = sum(_stop_risk(rules, s.candidate, s.arrive_soc) for s in stops) + max(
        0.0, rules.low_soc_pct - arrival
    )
    return PlanResult(
        feasible=True,
        stops=stops,
        arrival_soc=arrival,
        min_soc=min(min_soc, arrival),
        drive_min=route.drive_min,
        charge_min=charge_min,
        detour_min=detour_min,
        wait_min=wait_min,
        risk_min=risk_min,
        priced_cost=priced,
        unknown_price_kwh=unknown_kwh,
        score=score + weights.time_per_min * route.drive_min,
    )
