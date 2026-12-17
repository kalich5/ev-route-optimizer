# Vehicle Intelligence

Learn consumption from real TeslaMate data.

Factors:
- temperature
- speed
- road type
- elevation
- season
- weather
- tires
- driver behavior

Track:
- prediction
- actual
- error
- confidence
- sample count
- model version
- update time

Do not hardcode a universal consumption value as the primary model.

Charging curves should reflect the actual vehicle's observed behavior.

## Implementation (Phase 05)

Module `ev_api/modules/vehicle_intel`; reads imported telemetry only through `telemetry.service` (`trip_samples`, `curve_points`).

Trip energy (TeslaMate adapter): `(start_rated_range_km - end_rated_range_km) * cars.efficiency` in kWh, the same formula and eligibility (range loss >= 0.1 km, distance known) as TeslaMate's own dashboards. Unknown when `cars.efficiency` is NULL; never estimated from integer SoC.

Consumption model `binned-v1` (pure Python, `consumption.py`):
- VALID trips of at least 1 km, bucketed by outside temperature (5 °C) x average speed (distance / duration, 20 km/h)
- consumption per bucket is distance-weighted: sum energy / sum distance
- prediction level: temperature+speed, then temperature, then the vehicle overall; a level needs >= 3 trips and >= 20 km; with no own data there is no prediction (no universal default)
- confidence = level weight (1 / 0.75 / 0.5) x trips/(trips+5) x min(1, km/200)
- error tracking: trips are walked oldest first, each predicted only from trips before it, so the stored errors are out-of-sample; per-trip rows in `vehicle_intel_trip_evaluations` (prediction, actual, error, basis, confidence, model version), summary bias / MAE / recent MAE (last 20) on the snapshot

Charging curve (`curve.py`): TeslaMate `charges` samples of DC sessions, aggregated on the Pi to max power per SoC percent per session (`telemetry_charge_curve_points`). The vehicle curve per SoC is the 90th percentile across sessions, so slow chargers do not drag down the vehicle's own envelope; each band carries its session count.

Snapshot: `vehicle_intel_models`, one row per vehicle (model version, fitted at, trips used, bucket sums, error summary, curve). The worker refits linked vehicles after an import that brought rows.

API (owner only, 404 otherwise; 404 when no model yet):
- `GET /vehicles/{id}/consumption?temp_c=&speed_kmh=` -> Wh/km, basis, trips, km, confidence, model version, fitted at, error stats
- `GET /vehicles/{id}/charging-curve` -> bands (SoC, kW, sessions), session count, model version

Not yet: road type, elevation, weather, tires, season beyond temperature, driver behavior, battery temperature on the curve (need routing / weather data, Phase 06+); a UI.
