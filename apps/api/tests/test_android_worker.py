"""Phase 13: Android worker bridge returns normalized live statuses through the existing port."""

import json
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from ev_api.adapters.android_worker.client import AndroidWorkerProvider, InvalidResponse
from ev_api.modules.stations import service
from ev_api.modules.stations.models import Station
from ev_api.modules.stations.records import StationStatus
from tests.test_stations import NOW, FakeSource, _record


def _worker(items: list[Any], **extra: Any) -> tuple[AndroidWorkerProvider, list[Any]]:
    calls: list[Any] = []

    def transport(url: str, body: bytes, headers: dict[str, str]) -> bytes:
        calls.append((url, json.loads(body), headers))
        return json.dumps({"contract": 1, "app": "Ionity", "items": items, **extra}).encode()

    return AndroidWorkerProvider("http://worker.lan:8080/", "s3cret", transport), calls


def _item(**over: Any) -> dict[str, Any]:
    item = {
        "station_id": "ION-42",
        "lat": 50.0101,  # ~10 m from station "1" of tests.test_stations (50.01, 14.4)
        "lon": 14.4,
        "status": "AVAILABLE",
        "source_status": "2 of 4 free",
        "observed_at": NOW.isoformat(),
    }
    return {**item, **over}


def test_request_and_normalized_records() -> None:
    items = [
        _item(),
        _item(station_id="ION-43", status="SOMETHING_NEW"),  # unknown status -> UNKNOWN
        _item(observed_at="2026-12-17T08:00:00"),  # no time zone: dropped
        _item(observed_at=(NOW + timedelta(hours=1)).isoformat()),  # future: dropped
        _item(lat=123),  # impossible position: dropped
        {"station_id": "x"},  # incomplete: dropped
    ]
    worker, calls = _worker(items)
    records = worker.get_availability(now=NOW)

    ((url, body, headers),) = calls
    assert url == "http://worker.lan:8080/v1/availability"
    assert body == {"contract": 1, "request": "availability"}
    assert headers["Authorization"] == "Bearer s3cret"
    assert [(r.source_entity_id, r.status) for r in records] == [
        ("ION-42", StationStatus.AVAILABLE),
        ("ION-43", StationStatus.UNKNOWN),
    ]
    assert records[0].source_system == "android:ionity" and records[0].lat == 50.0101


@pytest.mark.parametrize(
    "raw",
    [b"<html>oops</html>", b'{"contract": 2, "app": "x", "items": []}', b'{"contract": 1}'],
)
def test_a_broken_answer_is_rejected_whole(raw: bytes) -> None:
    worker = AndroidWorkerProvider("http://w", transport=lambda *_: raw)
    with pytest.raises(InvalidResponse):
        worker.get_availability(now=NOW)


def test_app_status_lands_on_the_nearest_station_and_expires(db: Session) -> None:
    service.sync_region(db, FakeSource([[_record(1), _record(5)]]), "CZ", 10, now=NOW)
    far = _item(station_id="ION-99", lat=49.0, lon=14.4)  # no station nearby: ignored
    worker, _ = _worker([_item(), far])
    assert service.apply_availability(db, _Fixed(worker)) == 1

    station = db.scalar(select(Station).where(Station.source_entity_id == "1"))
    assert station is not None and station.status == StationStatus.AVAILABLE
    out = service.get(db, station.id, now=NOW + timedelta(minutes=10))
    assert out is not None and out.status == StationStatus.AVAILABLE

    # The daily static sweep says UNKNOWN ("no idea"): it must not wipe a fresh live status.
    later = NOW + timedelta(minutes=20)
    service.sync_region(db, FakeSource([[_record(1), _record(5)]]), "CZ", 10, now=later)
    db.refresh(station)
    assert station.status == StationStatus.AVAILABLE

    # An old "free" is worse than none: after the TTL it reads as UNKNOWN (and plans see that).
    stale = service.get(db, station.id, now=NOW + timedelta(minutes=31))
    assert stale is not None and stale.status == StationStatus.UNKNOWN
    # ...and the next static sweep after the TTL takes over again.
    after = NOW + timedelta(hours=2)
    service.sync_region(db, FakeSource([[_record(1), _record(5)]]), "CZ", 10, now=after)
    db.refresh(station)
    assert station.status == StationStatus.UNKNOWN


class _Fixed:
    """Pins the adapter's clock to the test's NOW (apply_availability calls it without one)."""

    source_system = "android"

    def __init__(self, worker: AndroidWorkerProvider) -> None:
        self.worker = worker

    def get_availability(self) -> Any:
        return self.worker.get_availability(now=NOW)
