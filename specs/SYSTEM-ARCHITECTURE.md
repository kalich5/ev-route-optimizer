# System Architecture

## Runtime

Separate machines and Compose projects (ADR-005):
- TeslaMate on its own Raspberry Pi
- EV Route Optimizer in a Proxmox VM

EV containers (see `specs/DEPLOYMENT.md`):
- `ev-web` — Next.js PWA, proxies `/api/*` to `ev-api`
- `ev-api` — FastAPI, request path
- `ev-worker` — same image as `ev-api`; scheduler, collectors, TeslaMate import, MQTT subscriber
- `ev-migrate` — one-shot Alembic migrations
- PostgreSQL/PostGIS, Redis
- `cloudflared` (production)

Optimizer, routing, pricing, collectors etc. are Python modules, not containers (ADR-006).

## Code layout (backend)

One Python package `apps/api/ev_api`, used by both `ev-api` and `ev-worker`:

```text
ev_api/
├── main.py            FastAPI app (ev-api entrypoint)
├── worker.py          worker entrypoint (when first job exists)
├── settings.py
├── db.py              engine/session
├── http/              routers: thin, validation + auth + call module service
├── modules/           business modules (see below), each: models, schemas, service
│   ├── users/
│   ├── vehicles/
│   ├── telemetry/     live state + imported trips/charges (provenance, data quality)
│   ├── vehicle_intel/ consumption model, charging curves, calibration
│   ├── routing/       route options, departure scenarios, cache
│   ├── stations/      stations, status events, observations, reliability
│   ├── pricing/       tariffs, cards, price intervals, effective cost
│   ├── optimizer/     scoring and charging-stop planning (pure, no I/O)
│   └── trips/         active trip: chosen plan, live progress, replan, planned vs actual
└── adapters/          external systems, each implements a port
    ├── teslamate/     MQTT + read-only PostgreSQL; only place with TeslaMate schema knowledge
    ├── google_routes/
    └── providers/<name>/  charging providers (ionity, enbw, ...)
```

Create a module/adapter directory only when its phase starts.

## Dependency rules

```text
http  →  modules  →  ports (Protocols in modules/*/ports.py)
                        ↑
                    adapters implement ports
```

- `http` never contains business logic and never calls adapters directly.
- `modules` never import `adapters`; adapters are wired in at startup (`main.py` / `worker.py`).
- `optimizer` is pure: takes already-loaded inputs (route options, candidate stations, prices, vehicle model), returns scored plans. No DB, no network. Unit-testable without fixtures.
- A module reads/writes only its own tables; other modules' data goes through their service functions.
- Provider-specific names, IDs and quirks stay inside the adapter; modules see normalized types.

## Ports (integration interfaces)

Signatures are indicative; finalized when the owning phase implements them.

| Port | Owner module | Methods | First adapter (phase) |
|---|---|---|---|
| `TelemetrySource` | telemetry | `trips_after(car, id, limit)`, `charges_after(car, id, limit)`; live state is pushed into `LiveStateBuffer` by the adapter's stream (MQTT) | TeslaMate (04) |
| `RoutingProvider` | routing | `compute_routes(origin, destination, departure, alternatives)` → distance, duration, static_duration, geometry | Google Routes (06) |
| `ChargingProvider` | stations / pricing | `get_stations()`, `get_station_status()`, `get_prices()`, `get_tariffs()`, `get_availability()` | per provider (07+) |

Every adapter returns data tagged with `source_system`, `source_entity_id`, `source_timestamp`; the module adds `imported_at` and data quality (`VALID` / `SUSPICIOUS` / `INVALID`).

## Data flows

Ingest (worker, scheduled or streaming):

```text
TeslaMate MQTT ──► telemetry: live state (in-process buffer → last-known row in DB; Redis later)
TeslaMate PG ────► telemetry: incremental import by cursor ──► vehicle_intel: recalibrate
Providers ───────► stations: status change events (not snapshots)
               └─► pricing: price validity intervals
Family reports ──► stations: observations (via ev-api)
```

Plan (request path, `ev-api`):

```text
web ─► POST /api/routes/plan
       ├─ routing: route options × departure times (Google, cached + deduplicated)
       ├─ stations: candidates along corridor (PostGIS) + reliability
       ├─ pricing: effective price for this user's cards/tariffs
       ├─ vehicle_intel: consumption + charging curve for this vehicle/conditions
       ├─ telemetry: current SoC (or manual, with stale flag)
       └─ optimizer: score per profile ─► trips: save result ─► response
```

Rule: charging providers are never called in the request path; plans use what collectors stored. Only routing calls an external API synchronously, behind a cache.

## Failure isolation

| Failure | Effect | Behavior |
|---|---|---|
| TeslaMate / Pi down | no live/new history | last-known SoC or manual input, stale warning |
| Google Routes down / quota | no new route options | cached routes if matching, else clear error; rest of app works |
| Charging provider down | no fresh status/prices | data ages; freshness lowers confidence, UNKNOWN stays visible |
| `ev-worker` down | no ingest | `ev-api` serves stored data with freshness info |
| Redis down | cache/queue miss | `ev-api` still works (slower); worker retries |
| PostgreSQL down | — | `ev-api` returns 503; health check fails |

EV Optimizer never writes to TeslaMate; TeslaMate restart never stops EV Optimizer and vice versa.

## Conventions

- Time: UTC `timestamptz` everywhere; convert to local time only in the UI.
- Units in storage and API: distance `m`, duration `s`, energy `kWh` (decimal), power `kW`, SoC `%` (0–100), money as integer minor units + ISO 4217 currency.
- Geometry: PostGIS `geography(Point/LineString, 4326)` with spatial indexes.
- API: JSON REST under `/api`, OpenAPI generated by FastAPI; web uses types generated from it (typed API boundary).

## Security boundary

- Public entry only via Cloudflare Tunnel → `ev-web`; optional Cloudflare Access in front.
- `ev-web` holds no credentials; authentication and authorization live in `ev-api` (session cookie, httpOnly).
- Private data (telemetry, location, history, cards) is always filtered by owner; family-shared data only per `specs/USER-FAMILY.md`.

## Deployment

Dedicated VM on the home server, TeslaMate integration over LAN. See `specs/DEPLOYMENT.md` and ADR-005.
