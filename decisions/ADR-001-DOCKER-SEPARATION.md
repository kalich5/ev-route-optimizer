# ADR-001 — Docker Separation

Decision: TeslaMate and EV Optimizer use separate Docker Compose projects.

Reason: independent lifecycle and failure isolation.

Integration: MQTT plus read-only PostgreSQL.
