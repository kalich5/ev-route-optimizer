import uuid
from dataclasses import asdict

from sqlalchemy import delete, or_
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.telemetry import service as telemetry
from ev_api.modules.vehicle_intel.consumption import (
    MODEL_VERSION,
    Calibration,
    ConsumptionModel,
    Sample,
    calibrate,
    error_stats,
    fit,
)
from ev_api.modules.vehicle_intel.curve import fit_curve
from ev_api.modules.vehicle_intel.models import TripEvaluation, VehicleModel
from ev_api.modules.vehicle_intel.schemas import (
    CalibrationOut,
    ChargingCurveOut,
    ConsumptionOut,
    CurveBandOut,
    ErrorStatsOut,
)

# Callers pass only vehicle ids already checked to belong to the user (or the worker).


def refit(db: Session, vehicle_id: uuid.UUID) -> VehicleModel:
    """Refits from all imported history and rewrites the out-of-sample evaluations."""
    samples = [Sample(**vars(s)) for s in telemetry.trip_samples(db, vehicle_id)]
    model, raw_evaluations = fit(samples)
    evaluations, calibration = calibrate(raw_evaluations)
    stats = error_stats(evaluations)
    points = telemetry.curve_points(db, vehicle_id)
    bands = fit_curve(points)

    snapshot = db.get(VehicleModel, vehicle_id) or VehicleModel(vehicle_id=vehicle_id)
    snapshot.model_version = MODEL_VERSION
    snapshot.fitted_at = utcnow()
    snapshot.trips_used = model.overall.trips
    # In the JSON params: older snapshots simply have no calibration (= not applied).
    snapshot.consumption_params = {**model.to_params(), "calibration": asdict(calibration)}
    snapshot.evaluated_trips = stats.evaluated_trips
    snapshot.bias_wh_per_km = stats.bias_wh_per_km
    snapshot.mae_wh_per_km = stats.mae_wh_per_km
    snapshot.recent_mae_wh_per_km = stats.recent_mae_wh_per_km
    snapshot.curve = [[b.soc_pct, b.power_kw, b.sessions] for b in bands]
    snapshot.curve_sessions = len({session_id for session_id, _, _ in points})
    db.add(snapshot)

    # Also by trip: after a car is relinked its trips may still carry the old vehicle's rows.
    trip_ids = [e.trip_id for e in evaluations]
    db.execute(
        delete(TripEvaluation).where(
            or_(TripEvaluation.vehicle_id == vehicle_id, TripEvaluation.trip_id.in_(trip_ids))
        )
    )
    db.add_all(
        TripEvaluation(
            trip_id=e.trip_id,
            vehicle_id=vehicle_id,
            model_version=MODEL_VERSION,
            predicted_wh_per_km=e.predicted_wh_per_km,
            actual_wh_per_km=e.actual_wh_per_km,
            error_wh_per_km=e.error_wh_per_km,
            basis=e.basis,
            confidence=e.confidence,
            sample_trips=e.sample_trips,
        )
        for e in evaluations
    )
    db.commit()
    return snapshot


def consumption(
    db: Session, vehicle_id: uuid.UUID, temp_c: float | None, speed_kmh: float | None
) -> ConsumptionOut | None:
    snapshot = db.get(VehicleModel, vehicle_id)
    if snapshot is None:
        return None
    model = ConsumptionModel.from_params(snapshot.consumption_params)
    prediction = model.predict(temp_c, speed_kmh)
    raw_cal = snapshot.consumption_params.get("calibration")
    cal = Calibration(**raw_cal) if raw_cal else None
    correction = cal.correction_wh_per_km if cal and cal.applied else 0.0
    return ConsumptionOut(
        model_version=snapshot.model_version,
        fitted_at=snapshot.fitted_at,
        wh_per_km=round(prediction.wh_per_km + correction, 1) if prediction else None,
        basis=prediction.basis if prediction else None,
        trips=prediction.trips if prediction else 0,
        distance_km=prediction.distance_km if prediction else 0.0,
        confidence=prediction.confidence if prediction else 0.0,
        trips_used=snapshot.trips_used,
        errors=ErrorStatsOut(
            evaluated_trips=snapshot.evaluated_trips,
            bias_wh_per_km=snapshot.bias_wh_per_km,
            mae_wh_per_km=snapshot.mae_wh_per_km,
            recent_mae_wh_per_km=snapshot.recent_mae_wh_per_km,
        ),
        calibration=CalibrationOut(**asdict(cal)) if cal else None,
    )


def charging_curve(db: Session, vehicle_id: uuid.UUID) -> ChargingCurveOut | None:
    snapshot = db.get(VehicleModel, vehicle_id)
    if snapshot is None:
        return None
    return ChargingCurveOut(
        model_version=snapshot.model_version,
        fitted_at=snapshot.fitted_at,
        sessions=snapshot.curve_sessions,
        bands=[
            CurveBandOut(soc_pct=int(soc), power_kw=power, sessions=int(n))
            for soc, power, n in snapshot.curve
        ],
    )
