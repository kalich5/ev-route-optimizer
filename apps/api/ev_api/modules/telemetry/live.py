"""Live state: merge streamed field updates in memory, write last-known rows on a throttle.

shortcut: in-process state + DB row only; add Redis when several processes need the live feed.
"""

import threading
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.telemetry.models import LIVE_FIELDS, LiveState, TeslaMateCarLink


class LiveStateBuffer:
    """Thread-safe: the MQTT thread calls update(), the worker loop calls flush()."""

    def __init__(self, source_system: str) -> None:
        self.source_system = source_system
        self._pending: dict[int, dict[str, Any]] = {}
        self._received: dict[int, datetime] = {}
        self._lock = threading.Lock()

    def update(self, car_id: int, fields: dict[str, Any], at: datetime | None = None) -> None:
        unknown = fields.keys() - LIVE_FIELDS
        if unknown:
            raise ValueError(f"Unknown live fields: {sorted(unknown)}")
        with self._lock:
            self._pending.setdefault(car_id, {}).update(fields)
            self._received[car_id] = at or utcnow()

    def flush(self, db: Session) -> int:
        """Writes buffered updates of linked cars; unlinked cars are dropped. Returns rows."""
        with self._lock:
            pending, self._pending = self._pending, {}
            received, self._received = self._received, {}
        if not pending:
            return 0
        rows = db.execute(
            select(TeslaMateCarLink.teslamate_car_id, TeslaMateCarLink.vehicle_id).where(
                TeslaMateCarLink.teslamate_car_id.in_(pending)
            )
        )
        links = {car_id: vehicle_id for car_id, vehicle_id in rows}
        written = 0
        for car_id, fields in pending.items():
            vehicle_id = links.get(car_id)
            if vehicle_id is None:
                continue
            row = db.get(LiveState, vehicle_id)
            if row is None:
                row = LiveState(vehicle_id=vehicle_id)
                db.add(row)
            row.source_system = self.source_system
            row.received_at = received[car_id]
            for key, value in fields.items():
                setattr(row, key, value)
            written += 1
        db.commit()
        return written
