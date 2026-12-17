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
