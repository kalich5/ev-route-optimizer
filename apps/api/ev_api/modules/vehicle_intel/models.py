import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from ev_api.db import Base, UTCDateTime


class VehicleModel(Base):
    """Latest fitted consumption model and charging curve per vehicle (one snapshot)."""

    __tablename__ = "vehicle_intel_models"

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), primary_key=True
    )
    model_version: Mapped[str] = mapped_column(String(30))
    fitted_at: Mapped[datetime] = mapped_column(UTCDateTime)
    trips_used: Mapped[int]
    consumption_params: Mapped[dict[str, Any]] = mapped_column(JSON)
    evaluated_trips: Mapped[int]
    bias_wh_per_km: Mapped[float | None]
    mae_wh_per_km: Mapped[float | None]
    recent_mae_wh_per_km: Mapped[float | None]
    curve: Mapped[list[list[float]]] = mapped_column(JSON)  # [soc_pct, power_kw, sessions]
    curve_sessions: Mapped[int]


class TripEvaluation(Base):
    """Prediction vs actual for one trip, predicted only from earlier trips."""

    __tablename__ = "vehicle_intel_trip_evaluations"

    trip_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("telemetry_trips.id", ondelete="CASCADE"), primary_key=True
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), index=True
    )
    model_version: Mapped[str] = mapped_column(String(30))
    predicted_wh_per_km: Mapped[float]
    actual_wh_per_km: Mapped[float]
    error_wh_per_km: Mapped[float]
    basis: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float]
    sample_trips: Mapped[int]  # trips the prediction was based on
