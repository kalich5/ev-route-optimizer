# TeslaMate Integration

TeslaMate is read-only.

## Live

Prefer MQTT for:
- SoC
- range
- location
- speed
- state
- charging state
- power
- temperature where available
- odometer
- timestamps

## Historical

Read TeslaMate PostgreSQL using a dedicated importer.

Never couple the entire application to TeslaMate's database schema. Schema-specific queries belong inside the TeslaMate adapter.

## Provenance

Every imported record stores:
- source_system=teslamate
- source_entity_id
- source_timestamp
- imported_at

## Data quality

Detect and retain suspicious records for audit.

## Implementation (Phase 04)

- Adapter `apps/api/ev_api/adapters/teslamate/`: the only code that knows TeslaMate's tables (`drives`, `charging_processes`, `positions`) and MQTT topics (`teslamate/cars/<car_id>/<field>`). Schema verified against upstream `elixir/lib/teslamate/log/*.ex`; TeslaMate timestamps are UTC without time zone.
- Read-only: SELECT-only role on the Pi, plus the connection forces `default_transaction_read_only=on` and a statement timeout. A test asserts the importer sends only SELECTs.
- Car mapping: admin links a TeslaMate `car_id` to a vehicle (`PUT /vehicles/{id}/teslamate-link`). Unlinked cars are never imported, live or historical.
- Historical import (`ev-worker`, hourly, batches of 200): drives → `telemetry_trips`, charging processes → `telemetry_charging_sessions`, converted to m / s / kWh / % / m/s. Cursor per car and entity; it only advances past finished records, so in-progress drives are imported once finished; records open for over 48 h are skipped and logged. Re-imports upsert (unique `source_system` + `source_entity_id`).
- Live: MQTT fields merged in memory and written as one last-known row per vehicle every 15 s (`telemetry_live_state`); `GET /vehicles/{id}/live` adds `stale` when older than 6 h.
- Data quality: INVALID (ends before start, negative distance/energy, odometer decreasing) and SUSPICIOUS (zero distance/energy, SoC outside 0–100 or moving the wrong way, implausible speed, more energy than battery) are stored with a reason, never dropped.
- Not yet: per-sample charging curves (`charges`) and positions — Phase 05 (vehicle intelligence).
