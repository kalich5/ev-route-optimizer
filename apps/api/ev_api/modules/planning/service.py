"""Route planning: loads inputs through each module's service and runs the pure optimizer."""

import logging
import math
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.optimizer.charging import ChargeCurve, CurvePoint
from ev_api.modules.optimizer.geometry import RouteLine, decode_polyline
from ev_api.modules.optimizer.plan import (
    Candidate,
    PlanResult,
    Profile,
    RouteInput,
    Rules,
    VehicleInput,
    Weights,
    optimize,
    profile_weights,
)
from ev_api.modules.planning.schemas import (
    PlanIn,
    PlanOut,
    PlanResponse,
    RankEntry,
    RouteOptionPlans,
    StopOut,
)
from ev_api.modules.pricing.cost import Current, TariffTerms, estimate, operator_matches
from ev_api.modules.pricing.cost import Session as CostSession
from ev_api.modules.pricing.service import tariff_terms
from ev_api.modules.routing.records import RoutingProvider
from ev_api.modules.routing.schemas import ScenariosIn
from ev_api.modules.routing.service import scenarios
from ev_api.modules.stations.reliability import excess_fail_p
from ev_api.modules.stations.schemas import StationOut
from ev_api.modules.stations.service import search
from ev_api.modules.telemetry.service import live_state
from ev_api.modules.vehicle_intel.service import charging_curve, consumption
from ev_api.modules.vehicles.service import get_for
from ev_api.settings import settings

log = logging.getLogger(__name__)

CHUNK_KM = 50
BIN_KM = 20
PER_BIN = 2  # most powerful stations kept per 20 km of route
MIN_DC_KW = 40
CHUNK_LIMIT = 500
# shortcut: assumes EU cars with CCS2 (Teslas included); add a connector type to Vehicle
# before supporting CHAdeMO-only cars.
PLUG_MARKERS = ("CCS", "TESLA", "NACS")


class VehicleNotFound(Exception):
    pass


class MissingInput(ValueError):
    """A required input is unknown and must not be guessed (SoC, consumption, capacity)."""


def usable_kw(station: StationOut) -> float:
    """Best DC power on a connector the car can use (CHAdeMO power does not count)."""
    return max(
        (
            c.power_kw or 0.0
            for c in station.connectors
            if any(m in (c.kind or "").upper() for m in PLUG_MARKERS)
            and "AC" not in (c.current or "").upper()
        ),
        default=0.0,
    )


def _corridor(
    db: Session,
    line: RouteLine,
    corridor_km: float,
    notes: set[str],
    home_operators: list[str],
) -> list[tuple[StationOut, float, float]]:
    """DC stations within corridor_km of the route: (station, km along the line, off km)."""
    found: dict[uuid.UUID, tuple[StationOut, float, float]] = {}
    for south, west, north, east in line.chunk_boxes(CHUNK_KM, corridor_km):
        result = search(db, south, west, north, east, MIN_DC_KW, True, CHUNK_LIMIT)
        if result.truncated:
            log.warning("Station corridor chunk truncated at %s stations", CHUNK_LIMIT)
            notes.add("Některé úseky trasy mají víc stanic, než se načetlo; vybrány nejsilnější.")
        for station in result.stations:
            if station.id in found:
                continue
            where = line.project((station.lat, station.lon))
            if where.off_km <= corridor_km and usable_kw(station) >= MIN_DC_KW:
                found[station.id] = (station, where.along_km, where.off_km)
    # Thin out: the most powerful stations per stretch of route keep the search small, plus
    # every station of a network the user has a home tariff for (the cheapest options).
    bins: dict[int, list[tuple[StationOut, float, float]]] = {}
    for item in found.values():
        bins.setdefault(int(item[1] // BIN_KM), []).append(item)
    kept: list[tuple[StationOut, float, float]] = []
    for items in bins.values():
        items.sort(key=lambda i: (usable_kw(i[0]), -i[2]), reverse=True)
        kept.extend(
            item
            for rank, item in enumerate(items)
            if rank < PER_BIN
            or any(operator_matches(h, item[0].operator or "") for h in home_operators)
        )
    return sorted(kept, key=lambda i: i[1])


def _cheapest_total(
    terms: list[TariffTerms],
    station: StationOut,
    currency: str,
    energy_kwh: Decimal,
    start: datetime,
    minutes: int,
) -> tuple[Decimal, str, bool] | None:
    session = CostSession(
        operator=station.operator,
        country=station.country_code,
        current=Current.DC,
        energy_kwh=energy_kwh,
        start=start,
        charge_minutes=minutes,
        plugged_minutes=minutes,
    )
    for option in estimate(terms, session):  # sorted by currency, then total
        if option.terms.currency == currency:
            return option.total, option.terms.card_label, option.roaming
    return None


def _unit_price(
    terms: list[TariffTerms], station: StationOut, currency: str, eta: datetime
) -> tuple[float | None, float]:
    """Linear price model (per kWh + fixed) at the ETA, for the stop search only."""
    small = _cheapest_total(terms, station, currency, Decimal(10), eta, 15)
    large = _cheapest_total(terms, station, currency, Decimal(30), eta, 45)
    if small is None or large is None:
        return None, 0.0
    unit = float(large[0] - small[0]) / 20
    return unit, max(0.0, float(small[0]) - 10 * unit)


LOW_RELIABILITY = 0.8  # below the 90 % no-reports prior: someone reported failures
MAYBE_FREE = 0.25  # well above the ~10 % prior: several free reports


def _weights(body: PlanIn) -> dict[str, Weights]:
    weights = {
        p.value: profile_weights(p, body.value_of_time_per_hour)
        for p in (Profile.FASTEST, Profile.CHEAPEST, Profile.BALANCED, Profile.LOW_RISK)
    }
    if body.custom is not None:
        weights[Profile.CUSTOM.value] = Weights(
            body.custom.time_per_min, body.custom.cost_per_unit, body.custom.risk_per_min
        )
    return weights


def plan(
    db: Session,
    provider: RoutingProvider,
    owner_id: uuid.UUID,
    body: PlanIn,
    now: datetime | None = None,
) -> PlanResponse:
    now = now or utcnow()
    vehicle = get_for(db, owner_id, body.vehicle_id)
    if vehicle is None:
        raise VehicleNotFound
    if vehicle.usable_battery_kwh is None:
        raise MissingInput("Vozidlo nemá zadanou využitelnou kapacitu baterie.")
    capacity = float(vehicle.usable_battery_kwh)

    notes: set[str] = set()
    live = live_state(db, vehicle.id, settings.live_stale_after_s)
    soc_age: float | None = None
    if body.start_soc_pct is not None:
        start_soc, soc_source = body.start_soc_pct, "request"
    elif live is not None and live.soc_pct is not None:
        start_soc, soc_source = float(live.soc_pct), "telemetry"
        soc_age = (now - live.received_at).total_seconds() / 60
        if live.stale:
            notes.add(f"SoC z TeslaMate je starý {soc_age / 60:.0f} h; zadejte aktuální.")
    else:
        raise MissingInput("Neznámý stav baterie: zadejte stav baterie při odjezdu.")
    temp = (
        body.outside_temp_c
        if body.outside_temp_c is not None
        else (live.outside_temp_c if live is not None else None)
    )
    if temp is None:
        notes.add("Venkovní teplota neznámá: spotřeba bez ohledu na teplotu.")

    curve_out = charging_curve(db, vehicle.id)
    curve = (
        ChargeCurve([CurvePoint(b.soc_pct, b.power_kw) for b in curve_out.bands])
        if curve_out is not None and curve_out.bands
        else None
    )
    if curve is None:
        notes.add("Vozidlo nemá naměřenou nabíjecí křivku: doba nabíjení neznámá.")
    else:
        notes.add("Doba nabíjení z naměřené křivky (90. percentil) je spíš optimistická.")
    notes.add("Převýšení a ztráty při nabíjení zatím nejsou v modelu.")
    terms = tariff_terms(db, owner_id)
    weights = _weights(body)
    rules = Rules(reserve_pct=body.reserve_soc_pct, arrival_pct=body.min_arrival_soc_pct)

    routes = scenarios(
        db,
        provider,
        ScenariosIn(origin=body.origin, destination=body.destination, departures=body.departures),
        now=now,
    )
    home_operators = [t.operator_match for t in terms if t.operator_match]
    corridors: dict[str, tuple[list[tuple[StationOut, float, float]], float]] = {}
    options: list[RouteOptionPlans] = []
    empty_corridors = 0
    for si, scenario in enumerate(routes.scenarios):
        for ri, route in enumerate(scenario.routes):
            distance_km = route.distance_m / 1000
            drive_min = route.duration_s / 60
            speed_kmh = distance_km / max(route.duration_s / 3600, 1e-9)
            if body.wh_per_km is not None:
                wh, basis, confidence, error = body.wh_per_km, "manual", None, 0.0
            else:
                model = consumption(db, vehicle.id, temp, speed_kmh)
                if model is None or model.wh_per_km is None:
                    raise MissingInput(
                        "Pro vozidlo není model spotřeby z TeslaMate: zadejte spotřebu (Wh/km)."
                    )
                wh, basis, confidence = model.wh_per_km, model.basis or "", model.confidence
                error = model.errors.recent_mae_wh_per_km or model.errors.mae_wh_per_km or 0.0
                cal = model.calibration
                if cal is not None and cal.applied:
                    notes.add(
                        f"Spotřeba kalibrovaná podle jízd: {cal.correction_wh_per_km:+.1f} Wh/km"
                        f" (z {cal.from_trips} jízd; průměrná chyba"
                        f" {cal.mae_uncorrected_wh_per_km} → {cal.mae_corrected_wh_per_km} Wh/km)"
                    )
            if route.polyline not in corridors:
                points = decode_polyline(route.polyline)
                line = RouteLine(points) if len(points) >= 2 else None
                corridors[route.polyline] = (
                    (_corridor(db, line, body.corridor_km, notes, home_operators), line.length_km)
                    if line is not None
                    else ([], 0.0)
                )
            corridor, line_km = corridors[route.polyline]
            # shortcut: the overview line is shorter than the road; stretch it uniformly to
            # Google's road distance (a winding stretch makes nearby stops slightly off).
            to_road = distance_km / line_km if line_km > 0 else 1.0
            depart = scenario.departure_at
            candidates = []
            for station, along_line, off in corridor:
                along = along_line * to_road
                eta = depart + timedelta(minutes=drive_min * along / max(distance_km, 1e-9))
                unit, fixed = _unit_price(terms, station, body.currency, eta)
                candidates.append(
                    Candidate(
                        station_id=station.id,
                        name=station.name,
                        along_km=along,
                        off_km=off,
                        max_power_kw=usable_kw(station),
                        status=station.status,
                        unit_price=unit,
                        fixed_price=fixed,
                        fail_p=excess_fail_p(station.reliability.success_probability),
                    )
                )
            stations_by_id = {s.id: s for s, _, _ in corridor}
            vehicle_in = VehicleInput(capacity, wh, error, start_soc, curve)
            route_in = RouteInput(distance_km, drive_min, depart)
            plans = {
                name: _plan_out(
                    name,
                    optimize(route_in, vehicle_in, candidates, w, rules),
                    route.traffic_delay_s / 60,
                    depart,
                    stations_by_id,
                    terms,
                    body.currency,
                    basis,
                    confidence,
                    wh,
                )
                for name, w in weights.items()
            }
            if not corridor:
                empty_corridors += 1
                for p in plans.values():
                    p.reasons.append("Podél této trasy nejsou známé DC stanice.")
            options.append(
                RouteOptionPlans(
                    scenario_index=si,
                    route_index=ri,
                    departure_at=depart,
                    labels=route.labels,
                    distance_km=round(distance_km, 1),
                    polyline=route.polyline,
                    wh_per_km=round(wh, 1),
                    consumption_basis=basis,
                    consumption_confidence=confidence,
                    plans=plans,
                )
            )
    if options and empty_corridors == len(options):
        notes.add("Podél trasy nejsou známé DC stanice; data jen ze zemí v OCM_COUNTRIES.")
    return PlanResponse(
        start_soc_pct=start_soc,
        soc_source=soc_source,
        soc_age_min=round(soc_age, 1) if soc_age is not None else None,
        currency=body.currency,
        value_of_time_per_hour=body.value_of_time_per_hour,
        options=options,
        rankings={name: _rank(options, name) for name in weights},
        notes=sorted(notes),
    )


def _plan_out(
    profile: str,
    result: PlanResult,
    traffic_delay_min: float,
    depart: datetime,
    stations: dict[uuid.UUID, StationOut],
    terms: list[TariffTerms],
    currency: str,
    basis: str,
    confidence: float | None,
    wh: float,
) -> PlanOut:
    stops: list[StopOut] = []
    cost = Decimal(0)
    complete = True
    for stop in result.stops:
        station = stations[stop.candidate.station_id]
        # Pricing duration only: without a curve fall back to the charger's power for
        # time-of-day / blocking windows; the plan itself shows charge time as unknown.
        minutes = stop.charge_min or stop.energy_kwh / max(stop.candidate.max_power_kw, 1) * 60
        priced = _cheapest_total(
            terms,
            station,
            currency,
            Decimal(str(round(stop.energy_kwh, 3))),
            stop.eta,
            max(1, math.ceil(minutes)),
        )
        if priced is None:
            complete = False
        else:
            cost += priced[0]
        stops.append(
            StopOut(
                station_id=station.id,
                name=station.name,
                operator=station.operator,
                lat=station.lat,
                lon=station.lon,
                along_km=round(stop.candidate.along_km, 1),
                detour_km=round(stop.detour_km, 1),
                eta=stop.eta,
                arrive_soc_pct=round(stop.arrive_soc, 1),
                depart_soc_pct=stop.depart_soc,
                energy_kwh=round(stop.energy_kwh, 1),
                charge_min=round(stop.charge_min, 1) if stop.charge_min is not None else None,
                max_power_kw=stop.candidate.max_power_kw,
                status=stop.candidate.status,
                cost=priced[0] if priced else None,
                card_label=priced[1] if priced else None,
                roaming=priced[2] if priced else None,
                success_probability=station.reliability.success_probability,
                free_probability=station.reliability.free_probability,
                reliability_confidence=station.reliability.confidence,
                price_incorrect_reports=station.reliability.price_incorrect,
            )
        )
    total = (
        result.drive_min + result.charge_min + result.detour_min + result.wait_min
        if result.feasible and result.charge_min is not None
        else None
    )
    reasons = [
        f"Spotřeba {wh:.0f} Wh/km ("
        + (
            "zadaná ručně"
            if basis == "manual"
            else f"model: {basis}, jistota {confidence or 0:.2f}"
        )
        + ")",
        f"Jízda {result.drive_min:.0f} min, z toho zdržení provozem {traffic_delay_min:.0f} min",
    ]
    if result.feasible:
        reasons.append(
            f"{len(stops)} nabíjecí zastávk{'a' if len(stops) == 1 else 'y'}"
            if stops
            else "Bez nabíjení"
        )
        reasons.append(
            f"Příjezd s {result.arrival_soc:.0f} %, minimum cestou {result.min_soc:.0f} %"
        )
        if not complete:
            reasons.append(f"U některé zastávky nemáte tarif v {currency}: cena neúplná")
        if any(s.status != "AVAILABLE" for s in stops):
            reasons.append("Obsazenost stanic neznámá (bez živých dat)")
        for s in stops:
            if s.success_probability < LOW_RELIABILITY:
                reasons.append(
                    f"{s.name}: rodina hlásí problémy "
                    f"(funguje asi v {s.success_probability * 100:.0f} %)"
                )
            if s.free_probability >= MAYBE_FREE:
                reasons.append(
                    f"{s.name}: možná zdarma (asi {s.free_probability * 100:.0f} %, bez záruky; "
                    "cena počítá s placením)"
                )
            if s.price_incorrect_reports:
                reasons.append(f"{s.name}: rodina hlásí jinou cenu, zkontrolujte tarif karty")
    elif result.reason:
        reasons.append(result.reason)
    return PlanOut(
        profile=profile,
        feasible=result.feasible,
        reason=result.reason,
        stops=stops,
        drive_min=round(result.drive_min, 1),
        traffic_delay_min=round(traffic_delay_min, 1),
        charge_min=round(result.charge_min, 1) if result.charge_min is not None else None,
        detour_min=round(result.detour_min, 1),
        wait_min=result.wait_min,
        total_min=round(total, 1) if total is not None else None,
        arrival_at=depart + timedelta(minutes=total) if total is not None else None,
        arrival_soc_pct=round(result.arrival_soc, 1),
        min_soc_pct=round(result.min_soc, 1),
        cost=cost,
        cost_complete=complete,
        risk_min=round(result.risk_min, 1),
        score=round(result.score, 2) if result.feasible else None,
        reasons=reasons,
    )


def _rank(options: list[RouteOptionPlans], profile: str) -> list[RankEntry]:
    entries = [(o, o.plans[profile]) for o in options]
    cost_matters = profile in (Profile.CHEAPEST, Profile.BALANCED, Profile.CUSTOM)
    entries.sort(
        key=lambda e: (
            not e[1].feasible,
            cost_matters and not e[1].cost_complete,  # unknown prices never win on cost
            e[1].score if e[1].score is not None else math.inf,
        )
    )
    if not entries:
        return []
    winner = entries[0][1]
    ranked = []
    for option, p in entries:
        both_timed = p.total_min is not None and winner.total_min is not None
        ranked.append(
            RankEntry(
                scenario_index=option.scenario_index,
                route_index=option.route_index,
                feasible=p.feasible,
                score=p.score,
                total_min=p.total_min,
                cost=p.cost,
                cost_complete=p.cost_complete,
                delta_min=round(p.total_min - winner.total_min, 1)  # type: ignore[operator]
                if both_timed
                else None,
                delta_cost=p.cost - winner.cost
                if p.cost_complete and winner.cost_complete
                else None,
            )
        )
    return ranked
