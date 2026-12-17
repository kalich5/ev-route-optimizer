import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from ev_api.modules.pricing.cost import (
    Current,
    Session,
    TariffTerms,
    Window,
    cheapest_per_currency,
    estimate,
)
from ev_api.modules.stations import service as stations
from ev_api.modules.stations.records import ConnectorRecord, StationRecord, StationStatus
from ev_api.modules.users.models import User
from tests.conftest import login

D = Decimal
CARD = uuid.uuid4()
PRAGUE = ZoneInfo("Europe/Prague")
NIGHT = Window(time(22, 0), time(6, 0), D("2"))  # wraps midnight

BASE_TERMS = TariffTerms(
    tariff_id=uuid.uuid4(),
    card_id=CARD,
    card_label="Card",
    provider=None,
    card_kind="RFID",
    currency="CZK",
    monthly_fee=D("199"),
    operator_match=None,
    country=None,
    current=Current.ANY,
    price_per_kwh=D("10"),
    session_fee=D("0"),
    blocking_fee_per_min=D("0"),
    blocking_grace_min=0,
    blocking_fee_cap=None,
    timezone="Europe/Prague",
    windows=(),
    valid_from=datetime(2026, 1, 1, tzinfo=UTC),
    valid_until=None,
)
BASE_SESSION = Session(
    operator="ČEZ",
    country="CZ",
    current=Current.DC,
    energy_kwh=D("10"),
    start=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
    charge_minutes=60,
    plugged_minutes=60,
)
ONE_MINUTE = {"charge_minutes": 1, "plugged_minutes": 1, "energy_kwh": D("1")}


def _total(terms: TariffTerms, session: Session) -> Decimal:
    (option,) = estimate([terms], session)
    return option.total


def _local(hour: int, minute: int = 0, day: int = 17, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=PRAGUE)


# --- time-of-day -------------------------------------------------------------------------------


def test_night_window_wraps_midnight() -> None:
    night = replace(BASE_TERMS, windows=(NIGHT,))
    for start, expected in [
        (_local(23, 30), "2.00"),
        (_local(5, 0), "2.00"),
        (_local(7, 0), "10.00"),
        (_local(6, 0), "10.00"),  # end is exclusive
    ]:
        session = replace(BASE_SESSION, start=start, **ONE_MINUTE)  # type: ignore[arg-type]
        assert _total(night, session) == D(expected), start


def test_session_across_a_window_boundary_splits_energy() -> None:
    # 21:30-22:30 local: half the energy at 10, half at 2.
    session = replace(BASE_SESSION, start=_local(21, 30), energy_kwh=D("12"))
    assert _total(replace(BASE_TERMS, windows=(NIGHT,)), session) == D("72.00")


def test_dst_switch_bills_real_minutes() -> None:
    # On 2026-10-25 local 02:00-03:00 happens twice. 01:30 local + 120 real minutes ends at
    # 02:30 (second pass); every minute lies in the 01:00-03:00 window.
    window = Window(time(1, 0), time(3, 0), D("1"))
    session = replace(
        BASE_SESSION,
        start=_local(1, 30, day=25, month=10),
        charge_minutes=120,
        plugged_minutes=120,
        energy_kwh=D("12"),
    )
    assert _total(replace(BASE_TERMS, windows=(window,)), session) == D("12.00")


# --- validity and selection -----------------------------------------------------------------


def test_valid_until_is_exclusive() -> None:
    switch = datetime(2026, 12, 1, tzinfo=UTC)
    old = replace(BASE_TERMS, tariff_id=uuid.uuid4(), valid_until=switch)
    new = replace(BASE_TERMS, tariff_id=uuid.uuid4(), valid_from=switch, price_per_kwh=D("8"))
    (option,) = estimate([old, new], replace(BASE_SESSION, start=switch))
    assert option.terms is new
    (option,) = estimate([old, new], replace(BASE_SESSION, start=switch - timedelta(seconds=1)))
    assert option.terms is old


def test_home_tariff_beats_the_same_cards_roaming() -> None:
    home = replace(BASE_TERMS, tariff_id=uuid.uuid4(), operator_match="cez", price_per_kwh=D(9))
    roaming = replace(BASE_TERMS, tariff_id=uuid.uuid4(), price_per_kwh=D("7"))
    (option,) = estimate([home, roaming], replace(BASE_SESSION, operator="ČEZ a.s."))
    assert option.terms is home and option.roaming is False

    (option,) = estimate([home, roaming], replace(BASE_SESSION, operator="IONITY"))
    assert option.terms is roaming and option.roaming is True


def test_operator_matches_whole_words() -> None:
    pre = replace(BASE_TERMS, operator_match="PRE")
    assert estimate([pre], replace(BASE_SESSION, operator="Express Charging")) == []
    assert estimate([pre], replace(BASE_SESSION, operator="PRE a.s.")) != []
    cez = replace(BASE_TERMS, operator_match="ČEZ")
    for operator in ("ČEZ a.s.", "CEZ", "cez-mobilita"):
        assert estimate([cez], replace(BASE_SESSION, operator=operator)) != [], operator


def test_current_country_and_unknown_operator() -> None:
    ac_only = replace(BASE_TERMS, current=Current.AC)
    austria = replace(BASE_TERMS, country="AT")
    network = replace(BASE_TERMS, operator_match="ČEZ")
    assert estimate([ac_only, austria], BASE_SESSION) == []
    assert estimate([network], replace(BASE_SESSION, operator=None)) == []
    assert estimate([], BASE_SESSION) == []  # never an invented price


# --- fees and money -------------------------------------------------------------------------


def test_blocking_fee_grace_and_cap() -> None:
    blocking = replace(
        BASE_TERMS,
        price_per_kwh=D("0"),
        blocking_fee_per_min=D("1.5"),
        blocking_grace_min=30,
        blocking_fee_cap=D("50"),
    )
    for plugged, expected in [(30, "0.00"), (40, "15.00"), (500, "50.00")]:
        assert _total(blocking, replace(BASE_SESSION, plugged_minutes=plugged)) == D(expected)


def test_monthly_fee_is_not_in_the_session_total() -> None:
    (option,) = estimate([replace(BASE_TERMS, session_fee=D("5"))], BASE_SESSION)
    assert option.total == D("105.00") and option.terms.monthly_fee == D("199")


def test_rounding_is_half_up_and_parts_add_up() -> None:
    session = replace(BASE_SESSION, **ONE_MINUTE)  # type: ignore[arg-type]
    assert _total(replace(BASE_TERMS, price_per_kwh=D("0.125")), session) == D("0.13")

    terms = replace(BASE_TERMS, price_per_kwh=D("0.125"), blocking_fee_per_min=D("0.125"))
    (option,) = estimate([terms], session)
    assert (option.energy_cost, option.blocking_fee) == (D("0.13"), D("0.13"))
    assert option.total == D("0.26")


def test_currencies_are_never_mixed() -> None:
    czk = replace(BASE_TERMS, card_id=uuid.uuid4())
    eur = replace(BASE_TERMS, card_id=uuid.uuid4(), currency="EUR", price_per_kwh=D("0.5"))
    best = cheapest_per_currency(estimate([czk, eur], BASE_SESSION))
    assert set(best) == {"CZK", "EUR"}
    assert best["EUR"].total == D("5.00") and best["CZK"].total == D("100.00")


# --- API ---------------------------------------------------------------------------------------


def _station(db: DbSession) -> uuid.UUID:
    record = StationRecord(
        source_system="fake",
        source_entity_id="1",
        name="Hub",
        operator="CEZ",
        address=None,
        country_code="CZ",
        lat=50.0,
        lon=14.4,
        connectors=(ConnectorRecord("CCS", "DC", 150.0, 2),),
        status=StationStatus.UNKNOWN,
        source_status=None,
        data_provider=None,
        licence=None,
        source_timestamp=None,
    )
    stations.upsert_stations(db, [record], "CZ", datetime(2026, 12, 1, tzinfo=UTC))
    db.commit()
    return stations.search(db, 49, 14, 51, 15, None, False, 1).stations[0].id


def test_api_cards_tariffs_and_cost(
    db: DbSession, client_factory: Callable[[], TestClient], make_user: Callable[..., User]
) -> None:
    station_id = _station(db)
    make_user("anna@example.com")
    make_user("petr@example.com")
    anna, petr = client_factory(), client_factory()
    login(anna, "anna@example.com")
    login(petr, "petr@example.com")

    card_in = {"label": "ČEZ karta", "kind": "RFID", "currency": "CZK", "monthly_fee": "0"}
    card = anna.post("/cards", json=card_in).json()
    tariffs = f"/cards/{card['id']}/tariffs"
    old = {
        "operator_match": "ČEZ",
        "current": "DC",
        "price_per_kwh": "10",
        "valid_from": "2026-01-01T00:00:00Z",
    }
    assert anna.post(tariffs, json=old).status_code == 201
    # Price change: the open-ended old version is closed where the new one starts.
    new = {**old, "price_per_kwh": "8", "valid_from": "2026-12-01T00:00:00Z"}
    assert anna.post(tariffs, json=new).status_code == 201
    versions = anna.get(tariffs).json()
    assert versions[0]["valid_until"].startswith("2026-12-01")
    # A bounded promo inside a priced period is rejected; it must not cut the regular price.
    promo = {**new, "valid_from": "2027-06-01T00:00:00Z", "valid_until": "2027-07-01T00:00:00Z"}
    assert anna.post(tariffs, json=promo).status_code == 409
    assert anna.get(tariffs).json()[1]["valid_until"] is None
    past_end = {**old, "valid_from": None, "valid_until": "2020-01-01T00:00:00Z"}
    assert anna.post(tariffs, json=past_end).status_code == 422
    # Changing the currency would reinterpret the stored prices.
    euro = {**card_in, "currency": "EUR"}
    assert anna.put(f"/cards/{card['id']}", json=euro).status_code == 409

    params = {
        "current": "DC",
        "energy_kwh": "20",
        "charge_min": "30",
        "start": "2026-12-17T12:00:00Z",
    }
    cost = anna.get(f"/stations/{station_id}/cost", params=params).json()
    (option,) = cost["options"]
    assert D(option["total"]) == D("160.00")  # station "CEZ" matches tariff "ČEZ"
    assert cost["cheapest"] == {"CZK": option["tariff_id"]}

    # Another user sees neither the card nor a price from it.
    assert petr.get(tariffs).status_code == 404
    assert petr.post(tariffs, json=old).status_code == 404
    assert petr.get(f"/stations/{station_id}/cost", params=params).json()["options"] == []

    for query in [
        {**params, "current": "ANY"},
        {**params, "plugged_min": "10"},
        {**params, "start": "2026-12-17T12:00:00"},
    ]:
        assert anna.get(f"/stations/{station_id}/cost", params=query).status_code == 422
    assert anna.post(tariffs, json={**old, "timezone": "Mars/Base"}).status_code == 422
    assert anna.post("/cards", json={**card_in, "currency": "czk"}).status_code == 422
    window = {"start": "22:00", "end": "22:00", "price_per_kwh": "1"}
    assert anna.post(tariffs, json={**old, "time_prices": [window]}).status_code == 422
    night = {"start": "22:00", "end": "06:00", "price_per_kwh": "1"}
    early = {"start": "05:00", "end": "07:00", "price_per_kwh": "2"}
    assert anna.post(tariffs, json={**old, "time_prices": [night, early]}).status_code == 422
