import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from ev_api.adapters.google_routes.client import FIELD_MASK, URL, GoogleRoutesProvider
from ev_api.http.routes import routing_provider
from ev_api.main import app
from ev_api.modules.routing import service
from ev_api.modules.routing.records import (
    LatLng,
    RouteOption,
    RoutingRejected,
    RoutingUnavailable,
)
from ev_api.modules.routing.schemas import LatLngIn, ScenariosIn
from ev_api.modules.users.models import User
from ev_api.settings import settings
from tests.conftest import login

NOW = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)
PRAGUE, BRNO = LatLng(50.0755, 14.4378), LatLng(49.1951, 16.6068)

# Shape from the official computeRoutes docs (field-masked response).
GOOGLE_RESPONSE = {
    "routes": [
        {
            "distanceMeters": 205000,
            "duration": "7500s",
            "staticDuration": "7200s",
            "polyline": {"encodedPolyline": "abc"},
            "routeLabels": ["DEFAULT_ROUTE"],
        },
        {
            "distanceMeters": 215000,
            "duration": "7800.5s",
            "staticDuration": "7700s",
            "polyline": {"encodedPolyline": "def"},
            "routeLabels": ["DEFAULT_ROUTE_ALTERNATE"],
            "warnings": ["Toll road"],
        },
    ]
}


# --- adapter ---------------------------------------------------------------------------------


def test_google_request_and_response_mapping() -> None:
    sent: list[tuple[str, dict[str, object], dict[str, str]]] = []

    def transport(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
        sent.append((url, json.loads(body), headers))
        return 200, json.dumps(GOOGLE_RESPONSE).encode()

    departure = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)
    options = GoogleRoutesProvider("test-key", transport).compute_routes(PRAGUE, BRNO, departure)

    url, body, headers = sent[0]
    assert url == URL
    assert headers["X-Goog-Api-Key"] == "test-key"
    assert headers["X-Goog-FieldMask"] == FIELD_MASK and "*" not in FIELD_MASK
    assert body["travelMode"] == "DRIVE"
    assert body["routingPreference"] == "TRAFFIC_AWARE"
    assert body["computeAlternativeRoutes"] is True
    assert body["departureTime"] == "2026-12-18T09:30:00Z"
    assert body["origin"] == {"location": {"latLng": {"latitude": 50.0755, "longitude": 14.4378}}}

    assert options[0] == RouteOption(205000, 7500.0, 7200.0, "abc", ("DEFAULT_ROUTE",), ())
    assert options[1].duration_s == 7800.5 and options[1].warnings == ("Toll road",)


def test_google_now_omits_departure_time() -> None:
    def transport(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
        assert "departureTime" not in json.loads(body)
        return 200, b"{}"

    assert GoogleRoutesProvider("k", transport).compute_routes(PRAGUE, BRNO, None) == []


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (400, RoutingRejected),
        (404, RoutingRejected),
        (403, RoutingUnavailable),
        (429, RoutingUnavailable),
        (503, RoutingUnavailable),
    ],
)
def test_google_error_mapping(status: int, error: type[Exception]) -> None:
    def transport(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
        return status, b'{"error": {"message": "nope"}}'

    with pytest.raises(error):
        GoogleRoutesProvider("k", transport).compute_routes(PRAGUE, BRNO, None)


def test_google_network_failure_is_unavailable() -> None:
    def transport(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
        raise TimeoutError("timed out")

    with pytest.raises(RoutingUnavailable):
        GoogleRoutesProvider("k", transport).compute_routes(PRAGUE, BRNO, None)


# --- service: cache, dedup, stale fallback, comparison ---------------------------------------


class FakeProvider:
    def __init__(self) -> None:
        self.calls: list[datetime | None] = []
        self.fail = False

    def compute_routes(
        self, origin: LatLng, destination: LatLng, departure: datetime | None
    ) -> list[RouteOption]:
        if self.fail:
            raise RoutingUnavailable("down")
        self.calls.append(departure)
        # Rush hour at 08:xx is slower than later departures.
        slow = 900 if departure is None or departure.hour == 8 else 0
        return [
            RouteOption(205000, 7200 + slow, 7200, "abc", ("DEFAULT_ROUTE",), ()),
            RouteOption(215000, 7700 + slow, 7700, "def", ("DEFAULT_ROUTE_ALTERNATE",), ()),
        ]


def _request(*departures: datetime) -> ScenariosIn:
    return ScenariosIn(
        origin=LatLngIn(lat=PRAGUE.lat, lon=PRAGUE.lon),
        destination=LatLngIn(lat=BRNO.lat, lon=BRNO.lon),
        departures=list(departures),
    )


def test_scenarios_are_compared(db: Session) -> None:
    provider = FakeProvider()
    later = NOW + timedelta(hours=3)

    result = service.scenarios(db, provider, _request(NOW, later), now=NOW)

    now_s, later_s = result.scenarios
    assert provider.calls == [None, later]  # "now" goes to Google without departure time
    assert now_s.routes[0].traffic_delay_s == 900
    assert now_s.fastest_duration_s == 8100 and later_s.fastest_duration_s == 7200
    assert now_s.slower_than_best_s == 900 and later_s.slower_than_best_s == 0
    assert result.fastest_index == 1
    assert result.earliest_arrival_index == 0  # leaving now still arrives first
    assert later_s.arrival_at == later + timedelta(seconds=7200)


def test_identical_requests_hit_the_cache_until_it_expires(db: Session) -> None:
    provider = FakeProvider()
    first = service.scenarios(db, provider, _request(), now=NOW)
    # Same places within ~10 m and the same 15-minute bucket.
    nearby = _request()
    nearby.origin.lat += 0.00001
    second = service.scenarios(db, provider, nearby, now=NOW + timedelta(minutes=5))
    assert len(provider.calls) == 1
    assert (first.scenarios[0].cached, second.scenarios[0].cached) == (False, True)

    service.scenarios(db, provider, _request(), now=NOW + timedelta(minutes=11))
    assert len(provider.calls) == 2  # near-term entries live 10 minutes


def test_stale_cache_is_served_when_provider_is_down(db: Session) -> None:
    provider = FakeProvider()
    service.scenarios(db, provider, _request(), now=NOW)
    provider.fail = True

    result = service.scenarios(db, provider, _request(), now=NOW + timedelta(minutes=12))
    assert result.scenarios[0].stale is True
    assert result.scenarios[0].fetched_at == NOW

    with pytest.raises(RoutingUnavailable):  # nothing cached for another departure
        service.scenarios(db, provider, _request(NOW + timedelta(days=1)), now=NOW)


def test_cache_key_uses_the_instant_not_the_wall_clock(db: Session) -> None:
    provider = FakeProvider()
    prague_tz = timezone(timedelta(hours=1))
    day = NOW + timedelta(days=1)
    same_instant = day.astimezone(prague_tz)
    service.scenarios(db, provider, _request(day, same_instant), now=NOW)
    assert len(provider.calls) == 1

    one_hour_earlier = day.replace(tzinfo=prague_tz)  # same wall clock, other instant
    service.scenarios(db, provider, _request(one_hour_earlier), now=NOW)
    assert len(provider.calls) == 2


def test_far_departure_is_refetched_when_it_comes_near(db: Session) -> None:
    provider = FakeProvider()
    departure = NOW + timedelta(hours=2)
    service.scenarios(db, provider, _request(departure), now=NOW)
    service.scenarios(db, provider, _request(departure), now=NOW + timedelta(minutes=50))
    assert len(provider.calls) == 1
    service.scenarios(db, provider, _request(departure), now=NOW + timedelta(minutes=61))
    assert len(provider.calls) == 2  # within an hour of leaving: live traffic


def test_past_departure_is_rejected(db: Session) -> None:
    with pytest.raises(service.PastDeparture):
        service.scenarios(db, FakeProvider(), _request(NOW - timedelta(minutes=5)), now=NOW)


# --- API ---------------------------------------------------------------------------------------


def test_api_requires_login_and_configuration(
    client: TestClient, make_user: Callable[..., User], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "google_routes_api_key", "")  # never reach the real Google
    body = {"origin": {"lat": 50.0, "lon": 14.4}, "destination": {"lat": 49.2, "lon": 16.6}}
    assert client.post("/routes/scenarios", json=body).status_code == 401
    make_user("anna@example.com")
    login(client, "anna@example.com")
    assert client.post("/routes/scenarios", json=body).status_code == 503  # no API key


def test_api_scenarios(client: TestClient, make_user: Callable[..., User]) -> None:
    provider = FakeProvider()
    app.dependency_overrides[routing_provider] = lambda: provider
    make_user("anna@example.com")
    login(client, "anna@example.com")
    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    body = {
        "origin": {"lat": 50.0, "lon": 14.4},
        "destination": {"lat": 49.2, "lon": 16.6},
        "departures": [future],
    }

    response = client.post("/routes/scenarios", json=body)
    assert response.status_code == 200
    scenario = response.json()["scenarios"][0]
    assert len(scenario["routes"]) == 2 and scenario["cached"] is False

    too_many = {**body, "departures": [future] * 7}
    assert client.post("/routes/scenarios", json=too_many).status_code == 422
    naive = {**body, "departures": ["2030-01-01T08:00:00"]}
    assert client.post("/routes/scenarios", json=naive).status_code == 422
    past = {**body, "departures": ["2020-01-01T08:00:00Z"]}
    assert client.post("/routes/scenarios", json=past).status_code == 422
