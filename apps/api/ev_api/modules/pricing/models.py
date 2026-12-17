import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from ev_api.db import Base, UTCDateTime, utcnow
from ev_api.modules.pricing.cost import Current
from ev_api.modules.pricing.schemas import CardKind

_money = Numeric(10, 4)


class ChargingCard(Base):
    """A user's way to pay (card, app, ad-hoc). Never stores card numbers or RFID UIDs."""

    __tablename__ = "pricing_cards"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(100))
    provider: Mapped[str | None] = mapped_column(String(100))
    kind: Mapped[CardKind] = mapped_column(Enum(CardKind, native_enum=False, length=16))
    monthly_fee: Mapped[Decimal] = mapped_column(_money)
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Tariff(Base):
    """One price version; a price change is a new row with its own validity interval."""

    __tablename__ = "pricing_tariffs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    card_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pricing_cards.id", ondelete="CASCADE"), index=True
    )
    operator_match: Mapped[str | None] = mapped_column(String(100))  # None = roaming
    country: Mapped[str | None] = mapped_column(String(2))
    current: Mapped[Current] = mapped_column(Enum(Current, native_enum=False, length=3))
    price_per_kwh: Mapped[Decimal] = mapped_column(_money)
    session_fee: Mapped[Decimal] = mapped_column(_money)
    blocking_fee_per_min: Mapped[Decimal] = mapped_column(_money)
    blocking_grace_min: Mapped[int]
    blocking_fee_cap: Mapped[Decimal | None] = mapped_column(_money)
    timezone: Mapped[str] = mapped_column(String(50))
    # [{"start": "22:00", "end": "06:00", "price_per_kwh": "5.90"}]
    time_prices: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    valid_from: Mapped[datetime] = mapped_column(UTCDateTime)
    valid_until: Mapped[datetime | None] = mapped_column(UTCDateTime)  # exclusive
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
