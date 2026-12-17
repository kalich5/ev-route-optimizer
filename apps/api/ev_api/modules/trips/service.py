"""Active trip: drive a chosen plan, follow it with live TeslaMate data, replan, compare.

Progress never calls the routing provider; only an explicit replan does, and only with fresh
live data. Stale or missing live data is shown as such and nothing is derived from it.
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.optimizer.geometry import RouteLine, decode_polyline, haversine_km
from ev_api.modules.planning import service as planning
from ev_api.modules.planning.schemas import PlanIn, PlanOut, RouteOptionPlans, StopOut
from ev_api.modules.routing.records import RoutingProvider
from ev_api.modules.telemetry import service as telemetry
from ev_api.modules.telemetry.schemas import LiveStateOut
from ev_api.modules.trips.models import ActiveTrip, TripStatus
from ev_api.modules.trips.schemas import ActiveTripIn, ActiveTripOut, ActiveTripStatusOut, ActualOut
from ev_api.modules.vehicles.service import get_for

TRIP_STALE_S = 300  # while driving TeslaMate publishes every few seconds; 5 min = lost link
OFF_ROUTE_KM = 1.0  # farther from the planned line counts as a deviation
AT_STOP_KM = 0.5  # this close to a planned charger = at that stop (detours are allowed there)
NEAR_DESTINATION_KM = 1.0
MAX_POLYLINE = 200_000  # characters; Google's overview line of a long trip is far shorter


class TripNotFound(Exception):
    pass


class InvalidTrip(Exception):
    """The plan cannot be driven or replanned (message is for the user)."""


def _get(db: Session, user_id: uuid.UUID, trip_id: uuid.UUID) -> ActiveTrip:
    trip = db.scalar(
        select(ActiveTrip).where(ActiveTrip.id == trip_id, ActiveTrip.user_id == user_id)
    )
    if trip is None:
        raise TripNotFound
    return trip


def _apply(trip: ActiveTrip, option: RouteOptionPlans, plan: PlanOut) -> None:
    if not plan.feasible:
        raise InvalidTrip("Tento plán nejde projet: vyberte jiný.")
    if len(option.polyline) > MAX_POLYLINE or len(decode_polyline(option.polyline)) < 2:
        raise InvalidTrip("Trasa plánu je neplatná.")
    trip.polyline = option.polyline
    trip.distance_km = option.distance_km
    trip.drive_min = plan.drive_min
    trip.wh_per_km = option.wh_per_km
    trip.stops = [s.model_dump(mode="json") for s in plan.stops]
    trip.planned_arrival_at = plan.arrival_at
    trip.planned_arrival_soc_pct = plan.arrival_soc_pct


def start(db: Session, user_id: uuid.UUID, body: ActiveTripIn) -> ActiveTripOut:
    """Starts driving; an active trip of the same vehicle is cancelled (one at a time)."""
    vehicle = get_for(db, user_id, body.plan.vehicle_id)
    if vehicle is None:
        raise TripNotFound
    if vehicle.usable_battery_kwh is None:
        raise InvalidTrip("Vozidlo nemá zadanou využitelnou kapacitu baterie.")
    plan = body.option.plans.get(body.profile.value)
    if plan is None:
        raise InvalidTrip("Plán pro tento profil chybí.")
    for old in db.scalars(
        select(ActiveTrip).where(
            ActiveTrip.vehicle_id == vehicle.id, ActiveTrip.status == TripStatus.ACTIVE
        )
    ):
        _close(old, TripStatus.CANCELLED)
    trip = ActiveTrip(
        user_id=user_id,
        vehicle_id=vehicle.id,
        status=TripStatus.ACTIVE,
        profile=body.profile.value,
        plan_in=body.plan.model_dump(mode="json", exclude={"departures"}),
        capacity_kwh=float(vehicle.usable_battery_kwh),
        started_at=utcnow(),
    )
    _apply(trip, body.option, plan)
    db.add(trip)
    db.commit()
    return _out(db, trip)


def _close(trip: ActiveTrip, status: TripStatus) -> None:
    trip.status = status
    trip.finished_at = utcnow()
    trip.polyline = None  # route line is not kept once the trip is over


def finish(
    db: Session, user_id: uuid.UUID, trip_id: uuid.UUID, status: TripStatus
) -> ActiveTripOut:
    trip = _get(db, user_id, trip_id)
    if trip.status != TripStatus.ACTIVE:
        raise InvalidTrip("Cesta už skončila.")
    _close(trip, status)
    db.commit()
    return _out(db, trip)


def list_trips(
    db: Session, user_id: uuid.UUID, active: bool | None, limit: int
) -> list[ActiveTripOut]:
    query = select(ActiveTrip).where(ActiveTrip.user_id == user_id)
    if active is not None:
        query = query.where(
            (ActiveTrip.status == TripStatus.ACTIVE)
            if active
            else (ActiveTrip.status != TripStatus.ACTIVE)
        )
    trips = db.scalars(query.order_by(ActiveTrip.started_at.desc()).limit(limit))
    return [_out(db, t) for t in trips]


def _actual(db: Session, trip: ActiveTrip) -> ActualOut | None:
    if trip.status != TripStatus.FINISHED or trip.finished_at is None:
        return None
    # Computed at read time: the hourly TeslaMate import brings the drives later.
    drives = telemetry.drives_between(db, trip.vehicle_id, trip.started_at, trip.finished_at)
    km = sum(d or 0 for _, d, _ in drives) / 1000
    known = [(d, e) for _, d, e in drives if d and e is not None]
    known_km = sum(d for d, _ in known) / 1000
    wh = sum(e for _, e in known) * 1000 / known_km if known_km > 0 else None
    arrival = drives[-1][0] if drives else None
    return ActualOut(
        drives=len(drives),
        distance_km=round(km, 1) if drives else None,
        wh_per_km=round(wh, 1) if wh is not None else None,
        wh_per_km_error=round(wh - trip.wh_per_km, 1) if wh is not None else None,
        arrival_at=arrival,
        arrival_delay_min=(
            round((arrival - trip.planned_arrival_at).total_seconds() / 60, 1)
            if arrival and trip.planned_arrival_at
            else None
        ),
    )


def _out(db: Session, trip: ActiveTrip) -> ActiveTripOut:
    return ActiveTripOut(
        id=trip.id,
        vehicle_id=trip.vehicle_id,
        status=trip.status,
        profile=trip.profile,
        destination_lat=trip.plan_in["destination"]["lat"],
        destination_lon=trip.plan_in["destination"]["lon"],
        polyline=trip.polyline,
        distance_km=trip.distance_km,
        drive_min=trip.drive_min,
        wh_per_km=trip.wh_per_km,
        planned_arrival_at=trip.planned_arrival_at,
        planned_arrival_soc_pct=trip.planned_arrival_soc_pct,
        stops=[StopOut(**s) for s in trip.stops],
        started_at=trip.started_at,
        replanned_at=trip.replanned_at,
        finished_at=trip.finished_at,
        actual=_actual(db, trip),
    )


def _fresh(live: LiveStateOut | None, now: datetime) -> bool:
    return (
        live is not None
        and live.latitude is not None
        and live.longitude is not None
        and live.soc_pct is not None
        and now - live.received_at <= timedelta(seconds=TRIP_STALE_S)
    )


def progress(
    trip: ActiveTripOut,
    live: LiveStateOut | None,
    plan_in: dict[str, Any],
    capacity_kwh: float,
    now: datetime,
) -> ActiveTripStatusOut:
    """Pure: where the car is on the plan and what to do next."""
    age = (now - live.received_at).total_seconds() / 60 if live is not None else None
    data_age = round(age, 1) if age is not None else None
    soc = live.soc_pct if live is not None else None
    if not _fresh(live, now) or trip.polyline is None:
        why = (
            "Žádná živá data z TeslaMate."
            if live is None
            else f"Živá data jsou stará {age:.0f} min."
        )
        return ActiveTripStatusOut(
            trip=trip,
            data_age_min=data_age,
            soc_pct=soc,
            live=False,
            remaining_km=None,
            eta=None,
            next_stop=None,
            km_to_next_stop=None,
            expected_soc_pct=None,
            expected_at=None,
            off_route=False,
            off_route_km=None,
            at_stop=None,
            near_destination=False,
            recommendation=why + " Řiďte se plánem; poloha a SoC nejsou aktuální.",
            warnings=[why],
        )
    assert live is not None and live.latitude is not None and live.longitude is not None
    assert live.soc_pct is not None
    car = (live.latitude, live.longitude)
    line = RouteLine(decode_polyline(trip.polyline))
    proj = line.project(car)
    stretch = trip.distance_km / line.length_km if line.length_km > 0 else 1.0
    along = proj.along_km * stretch  # road km, like the stops' along_km
    remaining = max(0.0, trip.distance_km - along)

    at_stop = next((s for s in trip.stops if haversine_km(car, (s.lat, s.lon)) <= AT_STOP_KM), None)
    ahead = [s for s in trip.stops if s.along_km > along and s is not at_stop]
    charging = (live.charging_state or "").lower() == "charging"
    off_route = proj.off_km > OFF_ROUTE_KM and at_stop is None and not charging
    near_destination = remaining <= NEAR_DESTINATION_KM

    target = ahead[0] if ahead else None
    target_km = (target.along_km if target else trip.distance_km) - along
    # At a planned charger the car leaves with the planned SoC, not with what it has now.
    charging_here = at_stop is not None and live.soc_pct < at_stop.depart_soc_pct
    leave_soc = at_stop.depart_soc_pct if at_stop is not None and charging_here else live.soc_pct
    expected = leave_soc - max(0.0, target_km) * trip.wh_per_km / 10 / capacity_kwh
    pending = ahead + ([at_stop] if at_stop is not None and charging_here else [])
    reserve = plan_in["reserve_soc_pct"] if target else plan_in["min_arrival_soc_pct"]

    warnings = ["ETA bez živého provozu: zbývající čas jízdy podle plánu."]
    if any(s.charge_min is None for s in pending):
        eta = None
        warnings.append("Doba nabíjení neznámá: ETA nelze spočítat.")
    else:
        eta = now + timedelta(
            minutes=trip.drive_min * remaining / max(trip.distance_km, 1e-9)
            + sum(s.charge_min or 0 for s in pending)  # shortcut: full stop time, not the rest
        )
    if off_route:
        warnings.append(f"Jste {proj.off_km:.1f} km od plánované trasy.")

    place = target.name if target else "cíle"
    if near_destination:
        advice = "Jste v cíli: ukončete cestu."
    elif at_stop is not None:
        advice = (
            f"Nabíjejte na {at_stop.depart_soc_pct:.0f} % ({at_stop.name})."
            if live.soc_pct < at_stop.depart_soc_pct
            else f"Nabito na {live.soc_pct} %: pokračujte."
        )
    elif off_route:
        advice = "Jedete mimo plánovanou trasu: přepočítejte."
    elif expected < reserve:
        advice = (
            f"Do {place} dojedete asi s {expected:.0f} % (rezerva {reserve:.0f} %):"
            " přepočítejte nebo nabijte dřív."
        )
    elif target is not None:
        advice = f"Pokračujte k {target.name} (za {target_km:.0f} km)."
    else:
        advice = f"Pokračujte do cíle (zbývá {remaining:.0f} km)."

    return ActiveTripStatusOut(
        trip=trip,
        data_age_min=data_age,
        soc_pct=soc,
        live=True,
        remaining_km=round(remaining, 1),
        eta=eta,
        next_stop=target,
        km_to_next_stop=round(target_km, 1) if target else None,
        expected_soc_pct=round(expected, 1),
        expected_at="stop" if target else "destination",
        off_route=off_route,
        off_route_km=round(proj.off_km, 2),
        at_stop=at_stop,
        near_destination=near_destination,
        recommendation=advice,
        warnings=warnings,
    )


def status(db: Session, user_id: uuid.UUID, trip_id: uuid.UUID) -> ActiveTripStatusOut:
    trip = _get(db, user_id, trip_id)
    if trip.status != TripStatus.ACTIVE:
        raise InvalidTrip("Cesta už skončila.")
    now = utcnow()
    live = telemetry.live_state(db, trip.vehicle_id, TRIP_STALE_S)
    return progress(_out(db, trip), live, trip.plan_in, trip.capacity_kwh, now)


def replan(
    db: Session, provider: RoutingProvider, user_id: uuid.UUID, trip_id: uuid.UUID
) -> ActiveTripStatusOut:
    """New plan from the car's live position and SoC, same settings and profile."""
    trip = _get(db, user_id, trip_id)
    if trip.status != TripStatus.ACTIVE:
        raise InvalidTrip("Cesta už skončila.")
    now = utcnow()
    live = telemetry.live_state(db, trip.vehicle_id, TRIP_STALE_S)
    if not _fresh(live, now):
        raise InvalidTrip("Bez čerstvých živých dat nejde přepočítat: poloha a SoC nejsou známé.")
    assert live is not None
    body = PlanIn(
        **{
            **trip.plan_in,
            "origin": {"lat": live.latitude, "lon": live.longitude},
            "start_soc_pct": live.soc_pct,
            "departures": [],
        }
    )
    response = planning.plan(db, provider, user_id, body, now)
    best = next(iter(response.rankings.get(trip.profile, [])), None)
    if best is None or not best.feasible:
        raise InvalidTrip("Nový plán se nenašel: původní plán zůstává.")
    option = next(
        o
        for o in response.options
        if (o.scenario_index, o.route_index) == (best.scenario_index, best.route_index)
    )
    _apply(trip, option, option.plans[trip.profile])
    trip.replanned_at = now
    db.commit()
    return status(db, user_id, trip_id)
