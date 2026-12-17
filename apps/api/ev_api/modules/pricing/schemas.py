import uuid
from datetime import datetime, time
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from ev_api.modules.pricing.cost import Current

Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=4)]


class CardKind(StrEnum):
    RFID = "RFID"
    APP = "APP"
    DIRECT = "DIRECT"  # ad-hoc payment at the charger
    PLUG_AND_CHARGE = "PLUG_AND_CHARGE"


class CardIn(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    provider: str | None = Field(default=None, max_length=100)
    kind: CardKind
    monthly_fee: Money = Decimal(0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class CardOut(CardIn):
    id: uuid.UUID


class WindowIn(BaseModel):
    start: time
    end: time
    price_per_kwh: Money

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.start == self.end:
            raise ValueError("start and end must differ")
        return self


def _minutes(window: WindowIn) -> set[int]:
    start = window.start.hour * 60 + window.start.minute
    end = window.end.hour * 60 + window.end.minute
    return set(range(start, end)) if start < end else set(range(start, 1440)) | set(range(end))


class TariffIn(BaseModel):
    operator_match: str | None = Field(default=None, min_length=1, max_length=100)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    current: Current = Current.ANY
    price_per_kwh: Money
    session_fee: Money = Decimal(0)
    blocking_fee_per_min: Money = Decimal(0)
    blocking_grace_min: int = Field(default=0, ge=0, le=1440)
    blocking_fee_cap: Money | None = None
    timezone: str = "Europe/Prague"
    time_prices: list[WindowIn] = Field(default_factory=list, max_length=12)
    valid_from: AwareDatetime | None = None  # None = now
    valid_until: AwareDatetime | None = None

    @field_validator("timezone")
    @classmethod
    def _zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"Unknown time zone {value!r}") from error
        return value

    @model_validator(mode="after")
    def _interval_and_windows(self) -> Self:
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        taken: set[int] = set()
        for window in self.time_prices:
            minutes = _minutes(window)
            if taken & minutes:  # overlapping windows would make the price order-dependent
                raise ValueError("time_prices windows overlap")
            taken |= minutes
        return self


class TariffOut(TariffIn):
    id: uuid.UUID
    card_id: uuid.UUID
    valid_from: datetime
    valid_until: datetime | None


class CostOptionOut(BaseModel):
    tariff_id: uuid.UUID
    card_id: uuid.UUID
    card_label: str
    provider: str | None
    card_kind: str
    roaming: bool
    currency: str
    energy_cost: Decimal
    session_fee: Decimal
    blocking_fee: Decimal
    total: Decimal
    monthly_fee: Decimal  # informational, not part of total


class CostEstimateOut(BaseModel):
    station_id: uuid.UUID
    options: list[CostOptionOut]  # cheapest first per currency; empty = no tariff of yours applies
    cheapest: dict[str, uuid.UUID]  # currency -> tariff id
