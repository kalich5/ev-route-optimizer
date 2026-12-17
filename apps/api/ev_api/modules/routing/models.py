from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from ev_api.db import Base, UTCDateTime


class RouteCacheEntry(Base):
    """Derived route options for one (origin, destination, departure bucket); no raw response."""

    __tablename__ = "routing_cache"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    departure_at: Mapped[datetime] = mapped_column(UTCDateTime)  # bucket start
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
