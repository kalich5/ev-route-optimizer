import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class VehicleIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    make: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=50)
    model_year: int | None = Field(default=None, ge=1990, le=2100)
    usable_battery_kwh: Decimal | None = Field(default=None, gt=0, le=300, decimal_places=1)


class VehicleOut(VehicleIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
