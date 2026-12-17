from datetime import datetime

from pydantic import BaseModel

from ev_api.modules.vehicle_intel.consumption import Basis


class ModelInfo(BaseModel):
    model_version: str
    fitted_at: datetime


class ErrorStatsOut(BaseModel):
    evaluated_trips: int
    bias_wh_per_km: float | None
    mae_wh_per_km: float | None
    recent_mae_wh_per_km: float | None


class CalibrationOut(BaseModel):
    # applied only when the correction lowered the out-of-sample error on own history;
    # wh_per_km already includes it then
    applied: bool
    correction_wh_per_km: float
    from_trips: int
    mae_uncorrected_wh_per_km: float | None
    mae_corrected_wh_per_km: float | None


class ConsumptionOut(ModelInfo):
    # null when the vehicle has too little own data for these conditions
    wh_per_km: float | None
    basis: Basis | None
    trips: int
    distance_km: float
    confidence: float
    trips_used: int
    errors: ErrorStatsOut  # of the model as used (corrected when calibration is applied)
    calibration: CalibrationOut | None  # null for snapshots fitted before binned-v2


class CurveBandOut(BaseModel):
    soc_pct: int
    power_kw: float
    sessions: int


class ChargingCurveOut(ModelInfo):
    sessions: int
    bands: list[CurveBandOut]
