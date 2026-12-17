"""Personal consumption model learned from the vehicle's own trips (pure, no I/O).

Model "binned-v1": distance-weighted consumption (sum energy / sum distance) per outside
temperature band (5 °C) x average speed band (20 km/h). A prediction uses the most specific
level with enough data: temperature+speed, then temperature, then the vehicle overall.
There is no built-in universal value: without enough own data there is no prediction.

Model "binned-v2" adds a calibration on top: the recency-weighted, shrunk mean of earlier
out-of-sample errors (drift such as battery ageing, tyres or season inside a band). It is only
used when it lowered the error on the vehicle's own history, see calibrate().
"""

import math
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

MODEL_VERSION = "binned-v2"
TEMP_STEP_C = 5
SPEED_STEP_KMH = 20
MIN_TRIP_M = 1000  # shorter trips are dominated by rounding and idle consumption
MIN_LEVEL_TRIPS = 3
MIN_LEVEL_KM = 20.0
RECENT = 20
CAL_HALF_LIFE_TRIPS = 20  # an error 20 trips ago counts half
CAL_SHRINK = 5.0  # pseudo-trips of "no correction": few errors barely move the prediction
CAL_MIN_TRIPS = 10  # evaluated trips needed before the correction may be switched on

Basis = Literal["temperature_speed", "temperature", "overall"]
# How much a level is trusted relative to an exact temperature+speed match.
LEVEL_WEIGHT: dict[Basis, float] = {"temperature_speed": 1.0, "temperature": 0.75, "overall": 0.5}


@dataclass(frozen=True)
class Sample:
    trip_id: uuid.UUID
    started_at: datetime
    distance_m: float
    duration_s: int
    outside_temp_c: float | None
    energy_kwh: float

    @property
    def speed_kmh(self) -> float:
        return self.distance_m / self.duration_s * 3.6

    @property
    def wh_per_km(self) -> float:
        return self.energy_kwh * 1e6 / self.distance_m


@dataclass(frozen=True)
class Prediction:
    wh_per_km: float
    basis: Basis
    trips: int
    distance_km: float
    confidence: float  # 0..1, see confidence()


@dataclass(frozen=True)
class Evaluation:
    """Out-of-sample check: the trip predicted only from trips before it."""

    trip_id: uuid.UUID
    predicted_wh_per_km: float
    actual_wh_per_km: float
    basis: Basis
    confidence: float
    sample_trips: int

    @property
    def error_wh_per_km(self) -> float:
        return self.actual_wh_per_km - self.predicted_wh_per_km


@dataclass
class _Acc:
    energy_kwh: float = 0.0
    distance_m: float = 0.0
    trips: int = 0

    def add(self, sample: Sample) -> None:
        self.energy_kwh += sample.energy_kwh
        self.distance_m += sample.distance_m
        self.trips += 1

    def usable(self) -> bool:
        return self.trips >= MIN_LEVEL_TRIPS and self.distance_m / 1000 >= MIN_LEVEL_KM


def confidence(basis: Basis, trips: int, distance_km: float) -> float:
    """Level weight x trip-count saturation x driven-distance saturation (200 km = full)."""
    return round(LEVEL_WEIGHT[basis] * trips / (trips + 5) * min(1.0, distance_km / 200), 3)


def temp_band(temp_c: float | None) -> int | None:
    return None if temp_c is None else math.floor(temp_c / TEMP_STEP_C) * TEMP_STEP_C


def speed_band(speed_kmh: float) -> int:
    return math.floor(speed_kmh / SPEED_STEP_KMH) * SPEED_STEP_KMH


@dataclass
class ConsumptionModel:
    by_temp_speed: dict[tuple[int, int], _Acc] = field(default_factory=dict)
    by_temp: dict[int, _Acc] = field(default_factory=dict)
    overall: _Acc = field(default_factory=_Acc)

    def add(self, sample: Sample) -> None:
        self.overall.add(sample)
        temp = temp_band(sample.outside_temp_c)
        if temp is not None:
            self.by_temp.setdefault(temp, _Acc()).add(sample)
            key = (temp, speed_band(sample.speed_kmh))
            self.by_temp_speed.setdefault(key, _Acc()).add(sample)

    def predict(self, temp_c: float | None, speed_kmh: float | None) -> Prediction | None:
        temp = temp_band(temp_c)
        levels: list[tuple[Basis, _Acc | None]] = []
        if temp is not None and speed_kmh is not None:
            exact = self.by_temp_speed.get((temp, speed_band(speed_kmh)))
            levels.append(("temperature_speed", exact))
        if temp is not None:
            levels.append(("temperature", self.by_temp.get(temp)))
        levels.append(("overall", self.overall))
        for basis, acc in levels:
            if acc is not None and acc.usable():
                km = acc.distance_m / 1000
                return Prediction(
                    wh_per_km=acc.energy_kwh * 1000 / km,
                    basis=basis,
                    trips=acc.trips,
                    distance_km=round(km, 1),
                    confidence=confidence(basis, acc.trips, km),
                )
        return None

    def to_params(self) -> dict[str, Any]:
        def dump(acc: _Acc) -> list[float]:
            return [acc.energy_kwh, acc.distance_m, acc.trips]

        return {
            "temperature_speed": {f"{t}|{s}": dump(a) for (t, s), a in self.by_temp_speed.items()},
            "temperature": {str(t): dump(a) for t, a in self.by_temp.items()},
            "overall": dump(self.overall),
        }

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> "ConsumptionModel":
        def load(raw: list[float]) -> _Acc:
            return _Acc(float(raw[0]), float(raw[1]), int(raw[2]))

        model = cls(overall=load(params["overall"]))
        for key, raw in params["temperature_speed"].items():
            temp, speed = key.split("|")
            model.by_temp_speed[(int(temp), int(speed))] = load(raw)
        model.by_temp = {int(t): load(raw) for t, raw in params["temperature"].items()}
        return model


def eligible(sample: Sample) -> bool:
    return sample.distance_m >= MIN_TRIP_M and sample.duration_s > 0 and sample.energy_kwh > 0


def fit(samples: list[Sample]) -> tuple[ConsumptionModel, list[Evaluation]]:
    """Walks trips oldest first: predict each from the model so far, then learn from it.

    The evaluations are honest out-of-sample errors; the final state is the fitted model.
    """
    model = ConsumptionModel()
    evaluations: list[Evaluation] = []
    for sample in sorted(filter(eligible, samples), key=lambda s: s.started_at):
        prediction = model.predict(sample.outside_temp_c, sample.speed_kmh)
        if prediction is not None:
            evaluations.append(
                Evaluation(
                    trip_id=sample.trip_id,
                    predicted_wh_per_km=prediction.wh_per_km,
                    actual_wh_per_km=sample.wh_per_km,
                    basis=prediction.basis,
                    confidence=prediction.confidence,
                    sample_trips=prediction.trips,
                )
            )
        model.add(sample)
    return model, evaluations


@dataclass(frozen=True)
class ErrorStats:
    evaluated_trips: int
    bias_wh_per_km: float | None  # mean(actual - predicted); > 0 means the model under-predicts
    mae_wh_per_km: float | None
    recent_mae_wh_per_km: float | None  # last RECENT evaluated trips


def error_stats(evaluations: list[Evaluation]) -> ErrorStats:
    if not evaluations:
        return ErrorStats(0, None, None, None)
    errors = [e.error_wh_per_km for e in evaluations]
    recent = errors[-RECENT:]
    return ErrorStats(
        evaluated_trips=len(errors),
        bias_wh_per_km=round(sum(errors) / len(errors), 1),
        mae_wh_per_km=round(sum(map(abs, errors)) / len(errors), 1),
        recent_mae_wh_per_km=round(sum(map(abs, recent)) / len(recent), 1),
    )


@dataclass(frozen=True)
class Calibration:
    """Correction added to the binned prediction, and why it is (not) used."""

    applied: bool  # only when it beat the uncorrected model on the same history
    correction_wh_per_km: float  # for the next trip, from all evaluated trips
    from_trips: int
    mae_uncorrected_wh_per_km: float | None
    mae_corrected_wh_per_km: float | None


def _correction(errors: list[float]) -> float:
    """Recency-weighted mean of errors, shrunk toward 0 by CAL_SHRINK pseudo-trips."""
    weighted = total = 0.0
    for age, error in enumerate(reversed(errors)):
        w = 0.5 ** (age / CAL_HALF_LIFE_TRIPS)
        weighted += w * error
        total += w
    return weighted / (total + CAL_SHRINK)


def _mae(errors: list[float]) -> float | None:
    return round(sum(map(abs, errors)) / len(errors), 1) if errors else None


def calibrate(evaluations: list[Evaluation]) -> tuple[list[Evaluation], Calibration]:
    """Out-of-sample like fit(): trip i is corrected only from the errors of trips before it.

    Returns the evaluations the vehicle's model is judged by (corrected when applied).
    """
    raw = [e.error_wh_per_km for e in evaluations]
    corrected = [
        replace(e, predicted_wh_per_km=e.predicted_wh_per_km + _correction(raw[:i]))
        for i, e in enumerate(evaluations)
    ]
    mae_raw = _mae(raw)
    mae_cor = _mae([e.error_wh_per_km for e in corrected])
    applied = (
        len(evaluations) >= CAL_MIN_TRIPS
        and mae_raw is not None
        and mae_cor is not None
        and mae_cor < mae_raw
    )
    calibration = Calibration(
        applied=applied,
        correction_wh_per_km=round(_correction(raw), 1),
        from_trips=len(raw),
        mae_uncorrected_wh_per_km=mae_raw,
        mae_corrected_wh_per_km=mae_cor,
    )
    return (corrected if applied else evaluations), calibration
