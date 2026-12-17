# ADR-005 — Provoz jako samostatná VM na domácím serveru

Decision: EV Route Optimizer běží v samostatné VM na domácím Proxmox VE serveru, jeden Docker Compose projekt. TeslaMate zůstává na vlastním Raspberry Pi mimo server.

Reason: nezávislý životní cyklus, zálohy a obnova celé VM; izolace selhání na úrovni fyzických strojů (zpřísňuje ADR-001).

Consequences:
- Integrace s TeslaMate přes LAN: MQTT (read-only ACL) a PostgreSQL (read-only role), oboje omezené firewallem na IP EV VM; import šetrný k výkonu Raspberry Pi.
- Veřejný přístup jen přes `cloudflared` v compose (ADR-004), žádné publikované porty kromě SSH z LAN.
- Méně kontejnerů: optimizer a collectory jako moduly/úlohy v `ev-api` / `ev-worker`.
- Android emulátor (Phase 13) později v samostatné VM.

Details: `specs/DEPLOYMENT.md`.
