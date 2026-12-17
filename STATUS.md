# Project Status

## Current phase

`02-BACKEND` (implemented, awaiting review)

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
- remaining: verify `docker compose up` (image builds, migrations on PostGIS) on the VM; Docker not available on the authoring machine
- remaining: run API tests with `TEST_DATABASE_URL` on the VM's PostgreSQL (migrations/tests so far ran only on SQLite)
- CI runs on push/PR (public repo); same api + web checks locally via `scripts/check.ps1`

Phase 02 (implemented, awaiting review):
- own accounts: argon2 passwords, DB sessions (sha256 of httpOnly cookie), per-email login lockout, Origin check; no public signup, first admin via `python -m ev_api.cli create-admin`
- roles ADMIN / FAMILY_MEMBER / USER; one implicit household per deployment (no families table)
- admin user management, own-vehicle CRUD (others' vehicles return 404)
- tests: real migrations on SQLite in memory, `TEST_DATABASE_URL` switches to PostgreSQL; `alembic check` guards model/migration drift

Phase 01 (drafted, awaiting review): module boundaries, ports, data flows, failure isolation and conventions in `specs/SYSTEM-ARCHITECTURE.md`; ADR-006 modular monolith.

## Next action

Verify on the VM (Docker startup, tests on PostgreSQL), review Phases 01–02, then Phase 03 Frontend/PWA.

## Rules

Update this file whenever a phase or major architectural decision changes.

Keep this file short. It is intentionally loaded on every Claude Code task.
