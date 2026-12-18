# EV Route Optimizer — Modular Claude Code Specification

This directory contains the modular project specification for Claude Code.

## Loading rule

For each task:
1. Read `MASTER.md`.
2. Read `STATUS.md`.
3. Read the current phase in `phases/`.
4. Read only the relevant `specs/`.
5. Read relevant `decisions/` and `development/` files.
6. Do not load future phases by default.

## Structure

```text
MASTER.md
STATUS.md
README.md
docs-manifest.yml

phases/
specs/
decisions/
development/
```

`STATUS.md` is intentionally short because it is loaded for every task.

The web specification treats **iPhone, iPad and desktop as first-class supported form factors**, with dedicated responsive compositions for each.

The specification describes intended behavior; the source code describes what is actually implemented.

## Code layout

```text
apps/api/    FastAPI + SQLAlchemy + Alembic (uv)
apps/web/    Next.js (npm), proxies /api/* to ev-api
docker/      compose.yml (base), compose.dev.yml (local ports), compose.prod.yml (VM + cloudflared)
```

## Local development

Requirements: Docker with Compose, or for running checks without Docker: uv and Node.js 24+.

```bash
cp .env.example docker/.env
docker compose -f docker/compose.yml -f docker/compose.dev.yml up --build
```

Web: http://localhost:3000, API: http://localhost:8000/health.

Checks (same as the CI api + web jobs):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

API tests run the real migrations on in-memory SQLite. To run them on PostgreSQL, point `TEST_DATABASE_URL` at a throwaway database (it is migrated up and down):

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://user:pass@host:5432/ev_test"; uv run pytest
```

Not covered locally without Docker: image builds and migrations against real PostGIS. Verify those with `docker compose ... up --build` (e.g. on the VM).

## First admin

There is no public signup. Create the first admin inside the running stack (password is prompted), then add family members via `POST /api/users`:

```bash
docker compose -f docker/compose.yml exec ev-api python -m ev_api.cli create-admin --email you@example.com --name "Your Name"
```

## Production (home-server VM)

See `specs/DEPLOYMENT.md`; first bring-up step by step (Czech): `development/VM-RUNBOOK.md`. On the VM, with `docker/.env` filled in (chmod 600):

```bash
git pull
docker compose -f docker/compose.yml -f docker/compose.prod.yml up -d --build
```
