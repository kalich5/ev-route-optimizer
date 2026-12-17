import json
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from ev_api.adapters.openchargemap.client import URL, OpenChargeMapProvider
from ev_api.modules.stations import service
from ev_api.modules.stations.models import Station, StationStatusEvent
from ev_api.modules.stations.records import (
    ConnectorRecord,
    StationRecord,
    StationStatus,
    StatusRecord,
)
from ev_api.modules.users.models import User
from tests.conftest import login

NOW = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)


def _poi(poi_id: int, operational: bool | None = True) -> dict[str, Any]:
    """Shape from the OCM OpenAPI spec (compact=false, verbose=false)."""
    poi: dict[str, Any] = {
        "ID": poi_id,
        "AddressInfo": {
            "Title": f"Station {poi_id}",
            "AddressLine1": "Hlavní 1",
            "Town": "Praha",
            "Postcode": "11000",
            "Country": {"ISOCode": "CZ", "Title": "Czech Republic"},
            "Latitude": 50.08 + poi_id / 1000,
            "Longitude": 14.42,
        },
        "OperatorInfo": {"Title": "ČEZ"},
        "DataProvider": {
            "Title": "Open Charge Map Contributors",
            "License": "Licensed under Creative Commons Attribution 4.0 International (CC BY 4.0)",
        },
        "Connections": [
            {
                "ConnectionType": {"Title": "CCS (Type 2)"},
                "CurrentType": {"Title": "DC"},
                "PowerKW": 150,
                "Quantity": 2,
            },
            {"ConnectionType": {"Title": "Type 2 (Socket Only)"}, "PowerKW": 22},
        ],
        "DateLastStatusUpdate": "2026-11-02T10:00:00Z",
    }
    if operational is not None:
        poi["StatusType"] = {"IsOperational": operational, "Title": "Operational"}
    return poi


# --- adapter ---------------------------------------------------------------------------------


def test_ocm_request_and_mapping() -> None:
    calls: list[tuple[str, dict[str, str]]] = []

    def transport(url: str, headers: dict[str, str]) -> bytes:
        calls.append((url, headers))
        pois = [_poi(1), _poi(2, operational=False), _poi(3, operational=None)]
        return json.dumps(pois).encode()

    records, cursor = OpenChargeMapProvider("test-key", transport).get_stations("CZ", "0", 3)

    url, headers = calls[0]
    assert url.startswith(URL + "?")
    params = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
    assert params["countrycode"] == "CZ" and params["sortby"] == "id_asc"
    assert params["greaterthanid"] == "0" and params["compact"] == "false"
    assert headers["X-API-Key"] == "test-key" and "key" not in params
    assert "github.com" not in headers["User-Agent"] and "@" not in headers["User-Agent"]
    assert cursor == "3"  # full page: there may be more

    first = records[0]
    assert first.status == StationStatus.UNKNOWN  # operational is not the same as free now
    assert records[1].status == StationStatus.OUT_OF_ORDER
    assert records[2].status == StationStatus.UNKNOWN and records[2].source_status is None
    assert first.address == "Hlavní 1, 11000, Praha" and first.country_code == "CZ"
    assert first.connectors[0] == ConnectorRecord("CCS (Type 2)", "DC", 150.0, 2)
    assert first.connectors[1].current is None and first.connectors[1].quantity == 1
    assert first.data_provider == "Open Charge Map Contributors"
    assert first.licence is not None and "CC BY 4.0" in first.licence
    assert first.source_timestamp == datetime(2026, 11, 2, 10, tzinfo=UTC)


def test_ocm_paging_ends_only_on_an_empty_page() -> None:
    def transport(url: str, headers: dict[str, str]) -> bytes:
        after = int(dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))["greaterthanid"])
        if after >= 9:
            return b"[]"
        no_coords = _poi(9)
        no_coords["AddressInfo"].pop("Latitude")
        bad_date = {**_poi(8), "DateLastStatusUpdate": "not a date"}
        return json.dumps([bad_date, no_coords]).encode()

    provider = OpenChargeMapProvider("k", transport)
    # Short page (server cap below the limit): still a cursor, not the end.
    records, cursor = provider.get_stations("CZ", None, 100)
    assert [r.source_entity_id for r in records] == ["8"] and cursor == "9"
    assert records[0].source_timestamp is None
    assert provider.get_stations("CZ", cursor, 100) == ([], None)


def test_ocm_paging_that_does_not_advance_fails() -> None:
    def transport(url: str, headers: dict[str, str]) -> bytes:
        return json.dumps([_poi(5)]).encode()

    with pytest.raises(RuntimeError, match="not advancing"):
        OpenChargeMapProvider("k", transport).get_stations("CZ", "5", 100)


# --- sync: upsert, status events, removal ----------------------------------------------------


def _record(i: int, status: StationStatus = StationStatus.UNKNOWN) -> StationRecord:
    return StationRecord(
        source_system="fake",
        source_entity_id=str(i),
        name=f"S{i}",
        operator=None,
        address=None,
        country_code="CZ",
        lat=50.0 + i / 100,
        lon=14.4,
        connectors=(ConnectorRecord("CCS", "DC", 50.0 * i, 1),),
        status=status,
        source_status=None,
        data_provider="fake data",
        licence=None,
        source_timestamp=None,
    )


class FakeSource:
    source_system = "fake"

    def __init__(self, pages: list[list[StationRecord]], fail_on_page: int | None = None):
        self.pages, self.fail_on_page = pages, fail_on_page

    def get_stations(
        self, region: str, cursor: str | None, limit: int
    ) -> tuple[list[StationRecord], str | None]:
        page = int(cursor or 0)
        if page == self.fail_on_page:
            raise RuntimeError("provider down")
        return self.pages[page], str(page + 1) if page + 1 < len(self.pages) else None


def _events(db: Session) -> list[tuple[str, StationStatus, datetime | None]]:
    rows = db.execute(
        select(Station.source_entity_id, StationStatusEvent.status, StationStatusEvent.ended_at)
        .join(Station)
        .order_by(StationStatusEvent.id)
    )
    return [(sid, status, ended) for sid, status, ended in rows]


def test_sync_is_idempotent_and_records_only_status_changes(db: Session) -> None:
    source = FakeSource([[_record(1), _record(2)], [_record(3)]])
    stats = service.sync_region(db, source, "CZ", 2, now=NOW)
    assert (stats.stations, stats.removed) == (3, 0)

    later = NOW + timedelta(days=1)
    service.sync_region(db, source, "CZ", 2, now=later)
    assert db.query(Station).count() == 3
    assert len(_events(db)) == 3  # unchanged status: no new event

    changed_at = later + timedelta(days=1)
    broken = FakeSource([[_record(1, StationStatus.OUT_OF_ORDER), _record(2)], [_record(3)]])
    service.sync_region(db, broken, "CZ", 2, now=changed_at)
    assert [e for e in _events(db) if e[0] == "1"] == [
        ("1", StationStatus.UNKNOWN, changed_at),
        ("1", StationStatus.OUT_OF_ORDER, None),
    ]
    station = db.scalar(select(Station).where(Station.source_entity_id == "1"))
    assert station is not None and station.status_since == changed_at
    assert station.max_power_kw == 50.0 and station.has_dc is True


def test_only_a_completed_sweep_marks_missing_stations_removed(db: Session) -> None:
    service.sync_region(db, FakeSource([[_record(1), _record(2)], [_record(3)]]), "CZ", 2, now=NOW)

    interrupted = FakeSource([[_record(1)], [_record(3)]], fail_on_page=1)
    with pytest.raises(RuntimeError):
        service.sync_region(db, interrupted, "CZ", 2, now=NOW + timedelta(days=1))
    assert db.scalars(select(Station).where(Station.removed_at.is_not(None))).all() == []

    stats = service.sync_region(
        db, FakeSource([[_record(1), _record(3)]]), "CZ", 2, now=NOW + timedelta(days=2)
    )
    assert stats.removed == 1
    removed = db.scalar(select(Station).where(Station.removed_at.is_not(None)))
    assert removed is not None and removed.source_entity_id == "2"

    # Another region's sweep never removes CZ stations.
    service.sync_region(db, FakeSource([[_record(9)]]), "AT", 2, now=NOW + timedelta(days=3))
    assert db.query(Station).filter(Station.removed_at.is_(None)).count() == 3

    # An empty sweep is treated as a glitch, not as "all stations gone".
    empty = service.sync_region(db, FakeSource([[]]), "CZ", 2, now=NOW + timedelta(days=4))
    assert empty.removed == 0
    assert db.query(Station).filter(Station.removed_at.is_(None)).count() == 3


def test_live_availability_updates_status(db: Session) -> None:
    service.sync_region(db, FakeSource([[_record(1)]]), "CZ", 2, now=NOW)

    class Live:
        source_system = "fake"

        def get_availability(self) -> list[StatusRecord]:
            at = NOW + timedelta(hours=1)
            return [
                StatusRecord("fake", "1", StationStatus.AVAILABLE, "free", at),
                StatusRecord("fake", "unknown-id", StationStatus.OCCUPIED, None, at),
            ]

    assert service.apply_availability(db, Live()) == 1
    station = db.scalar(select(Station))
    assert station is not None and station.status == StationStatus.AVAILABLE


# --- API ---------------------------------------------------------------------------------------


def test_api_search_and_detail(
    db: Session, client: TestClient, make_user: Callable[..., User]
) -> None:
    service.sync_region(db, FakeSource([[_record(1), _record(2), _record(3)]]), "CZ", 5, now=NOW)
    bbox = {"south": 49.9, "west": 14.0, "north": 50.5, "east": 15.0}
    assert client.get("/stations", params=bbox).status_code == 401
    make_user("anna@example.com")
    login(client, "anna@example.com")

    body = client.get("/stations", params={**bbox, "limit": 2}).json()
    assert [s["name"] for s in body["stations"]] == ["S3", "S2"]  # most powerful first
    assert body["truncated"] is True
    assert body["stations"][0]["status"] == "UNKNOWN"
    assert body["stations"][0]["data_provider"] == "fake data"

    fast = client.get("/stations", params={**bbox, "min_power_kw": 120}).json()
    assert [s["name"] for s in fast["stations"]] == ["S3"]

    detail = client.get(f"/stations/{body['stations'][0]['id']}").json()
    assert detail["connectors"][0]["power_kw"] == 150.0 and detail["status_duration_s"] > 0

    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/stations/{missing}").status_code == 404
    too_big = {"south": 40, "west": 0, "north": 55, "east": 20}
    assert client.get("/stations", params=too_big).status_code == 422
    flipped = {**bbox, "south": 50.5, "north": 49.9}
    assert client.get("/stations", params=flipped).status_code == 422
