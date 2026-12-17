# ADR-002 — TeslaMate Integration

Decision: MQTT for live telemetry and read-only PostgreSQL import for history.

Reason: live data and historical data have different access patterns. TeslaMate schema knowledge remains isolated in the adapter.
