# Project Status

## Current phase

`04-TESLAMATE` (implemented, awaiting review)

## Overall state

IN PROGRESS

## Completed

- Modular specification structure created.
- Master specification created.
- Phase model defined.
- Architecture/spec/ADR/development documentation separated.
- Deployment decided: dedicated Proxmox VM, TeslaMate on separate Raspberry Pi over LAN (ADR-005, `specs/DEPLOYMENT.md`).

## In progress

Phase 00:
- done: repo structure (`apps/api`, `apps/web`, `docker/`), `.env.example`, compose (base/dev/prod), Alembic baseline (PostGIS), CI workflow
- done in CI: image builds and migrations on real PostGIS (`docker` job)
- remaining: first `docker compose up` on the VM itself
- remaining: run API tests with `TEST_DATABASE_URL` on the VM's PostgreSQL (migrations/tests so far ran only on SQLite)
- CI runs on push/PR (public repo); same api + web checks locally via `scripts/check.ps1`

Phase 04 (implemented, awaiting review):
- telemetry module + TeslaMate adapter: read-only PostgreSQL import of drives and charging sessions, MQTT live state, provenance and data quality on every record (`specs/TESLAMATE.md`)
- `ev-worker` service (same image); idles when `TESLAMATE_*` is empty, survives TeslaMate/Pi outages
- API: live state with stale flag, trips, charging sessions, admin-only TeslaMate link per vehicle
- tested against a TeslaMate-shaped fixture DB (SQLite); never run against the real Pi yet
- a finished record is never re-read: later edits in TeslaMate (recalculated energy, merged drives) do not reach the import; relinking a car replays its history
- not yet: per-sample charging curves and positions (Phase 05), Redis, UI for live SoC / trips

Phase 03 (implemented, awaiting review):
- Next.js + MUI shell, Czech UI; Light / Dark / Auto theme stored per device, no flash on load
- explicit device-class breakpoints (phones, iPad portrait, iPad landscape/Pro, desktop, wide) in `specs/FRONTEND-DESIGN.md`; bottom navigation / rail / drawer
- login page, client-side auth guard, profile with theme switch and logout; section pages are placeholders for later phases
- PWA: manifest, generated PNG icons (incl. maskable, Apple touch), iOS metadata, hand-written service worker (never caches `/api` or app HTML; offline page)
- API types generated from the FastAPI OpenAPI schema (`lib/api-schema.d.ts`); CI fails if they drift
- verified in Chrome: login, SW active, caches contain no `/api` or app HTML, offline redirect with the server stopped, theme persists across reload, navigation at 375 / 820 / 1366 / 1920 px
- not verified on a real iPhone/iPad (install to Home Screen, safe areas)

Phase 02 (implemented, awaiting review):
- own accounts: argon2 passwords, DB sessions (sha256 of httpOnly cookie), per-email login lockout, Origin check; no public signup, first admin via `python -m ev_api.cli create-admin`
- roles ADMIN / FAMILY_MEMBER / USER; one implicit household per deployment (no families table)
- admin user management, own-vehicle CRUD (others' vehicles return 404)
- tests: real migrations on SQLite in memory, `TEST_DATABASE_URL` switches to PostgreSQL; `alembic check` guards model/migration drift

Phase 01 (drafted, awaiting review): module boundaries, ports, data flows, failure isolation and conventions in `specs/SYSTEM-ARCHITECTURE.md`; ADR-006 modular monolith.

## Next action

Review Phases 01–04; install the PWA on an iPhone/iPad; on the VM: Docker startup, tests on PostgreSQL, Pi read-only access (`ev_reader` role, MQTT ACL) and the first real TeslaMate import; then Phase 05 Vehicle Intelligence.

## Rules

Update this file whenever a phase or major architectural decision changes.

Keep this file short. It is intentionally loaded on every Claude Code task.
