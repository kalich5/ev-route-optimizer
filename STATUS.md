# Project Status

## Current phase

`13-ANDROID-ARTEMIS` (bridge implemented, awaiting review; no app chosen)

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

Phase 13 (bridge implemented, awaiting review):
- Android worker adapter behind the existing live availability port, JSON contract v1 (`specs/ANDROID-ARTEMIS.md`); polled by `ev-worker` when `ANDROID_WORKER_URL` is set, off by default; app statuses matched to the nearest known station by position
- live free / occupied expires after 30 min (then UNKNOWN in the app and in plans); the daily Open Charge Map sweep no longer wipes a fresh live status
- not yet: the worker service with emulator / ARTEMIS on the VM, a chosen provider app (terms and the owner's own account first), prices from apps

Phase 12 (implemented, awaiting review):
- trips module (`active_trips`, migration 0010): "Spustit cestu" on a plan stores that plan (no new Google call); one active trip per vehicle (a new one cancels the old); private to the owner; the route line is dropped when the trip ends
- live progress (`GET /trips/{id}/status`) from TeslaMate live state, never calling Google: remaining km, ETA (planned drive time left + charging ahead, no live traffic), current SoC with its age, expected SoC at the next charger / destination (at a charger: from the planned departure SoC), next charger, off-route (> 1 km, not at a planned charger) and one recommendation
- stale safety: live data older than 5 min or missing = nothing derived from position or SoC, a warning and plan values only; replan is refused (422) without fresh data
- replan (`POST /trips/{id}/replan`): new plan from the live position and SoC with the stored settings and profile
- finish / cancel; history (`/history`) shows planned vs actual (km, Wh/km, arrival) from TeslaMate drives, computed when read because the import lags up to an hour
- web: `/routes/trip` with big numbers, banners, Přepočítat / Ukončit / Zrušit, polling every 30 s and on return to the app, screen kept on where the browser allows; Night Driving Mode (Auto 20:00-06:00 / Noc / Den, per device) styles only this view and leaves the Light/Dark/Auto setting alone; checked in the browser at phone width against the local fake API
- not yet: map in the trip view (OSM tiles are light only), live traffic in the ETA, automatic replan, push notifications, keeping the original plan after a replan (history shows the last plan), partial charge time at a stop already started

Phase 11 (implemented, awaiting review):
- consumption calibration (model `binned-v2`): every trip is corrected only from the errors of earlier trips (recency-weighted, shrunk toward 0), so the gain is measured out of sample; the correction is used only when it lowered the average error on the vehicle's own history (>= 10 evaluated trips). `/vehicles/{id}/consumption` shows correction, trips and error with / without it; plans note the correction
- station outcomes from TeslaMate: VALID DC sessions (with a charging curve, >= 2 kWh) of any family car within 150 m of a station count as anonymous successes in its reliability (count only: no car, user or time); they raise the success estimate (no further than neutral in the optimizer) and never touch free charging or report counts
- existing snapshots switch to `binned-v2` at the next refit (after an import that brings rows)
- not yet: failures from TeslaMate (a failed attempt leaves no session), free charging from TeslaMate costs, weather / elevation in the model

Phase 10 (implemented, awaiting review):
- family reports per station (works, doesn't work, UNKNOWN but works, free, wrong price, offline) with an optional note; shared with the whole family; author or admin can delete; reports never change the source status
- reliability from reports: success and free-charging probability (Beta-smoothed, no reports = prior 90 % / 10 %, newer reports weigh more, half-life 180 days), confidence, counts, last report and last incident; on `GET /stations` and `/stations/{id}`
- planning: reported failures add risk (stations nobody reported score exactly as before), plan reasons warn about problem stations and show "maybe free" as a probability only; cost always assumes paying
- `/routes`: reliability line and one-tap report buttons per stop; checked in the browser against the local fake API
- not yet: live availability, rate limiting of reports, stations page

Route planning UI (between 09 and 10, implemented, awaiting review):
- map decision: MapLibre GL JS with OpenStreetMap raster tiles (free, no key); OSMF tile policy followed: exact tile URL, visible attribution, only tiles in view, no prefetch or offline caching (`specs/FRONTEND-DESIGN.md`)
- `/routes` page: vehicle, start (car's last TeslaMate position or coordinates), destination (map tap or pasted coordinates), up to 6 departures, optional start SoC and Wh/km; profile switch, ranked plan cards with deltas, plan detail with stops, cost, card and reasons; route and stops on the map; Open Charge Map attribution
- map loaded only on this page and only in the browser; touch: two fingers move the map, one finger scrolls the page
- checked in the browser on phone and desktop widths against a local API with a fake Google provider (no real Google / OCM data)
- not yet: address search (public Nominatim allows no autocomplete; Google Geocoding needs a key), saved plans, stations page map, dark map tiles

Phase 09 (implemented, awaiting review):
- pure optimizer (`modules/optimizer`): polyline decoding, DC station corridor along the route, charging-stop search (up to 3 stops, target SoC 50–90 %, reserve at chargers and destination), charge time from the vehicle's measured curve capped by station power, profiles fastest / cheapest / balanced / low risk / custom
- planning service + `POST /plans`: every departure x route alternative x profile, ranked with differences against the winner and explained (consumption basis, SoC source and age, stops with ETA, SoC, time, card and cost)
- never guessed: no SoC, consumption model or battery capacity = 422; no measured curve = charge time unknown; no tariff = cost unknown (never free), plans with unknown cost never win on cost; currencies never mixed
- low risk adds the model's recent error to consumption and 10 % more reserve
- assumes CCS2 / Tesla cars (CHAdeMO-only stations skipped); planning 6 departures x 3 alternatives on a 1000 km route takes ~1.5 s
- not yet: saved plans / active trip (trips module), elevation, charging losses, live availability, per-stop Google detour routing (detour is straight-line), vehicle connector type, UI and map; never run against real Google / OCM data

Phase 08 (implemented, awaiting review):
- pricing module: the user's own charging cards and versioned tariffs (network / roaming, country, AC/DC, kWh price, time-of-day windows, session fee, blocking fee with grace and cap, validity intervals), private per user
- pure cost calculator: Decimal, half-up rounding, DST-safe time-of-day pricing, home tariff beats roaming, monthly fee reported but not added, currencies never mixed, no generic fallback price (`specs/PRICING.md`)
- API: cards CRUD, tariff versions per card (409 on overlap), `GET /stations/{id}/cost`
- `tzdata` added as a runtime dependency (time zones in the container)
- not yet: provider price collectors (no API exists), currency conversion, per-minute / power-tier prices, day-of-week windows, Tesla idle fees, UI

Phase 07 (implemented, awaiting review):
- provider research recorded with verification date (`specs/CHARGING-PROVIDERS.md`): Open Charge Map usable; no legitimate live free/occupied source for Czechia found
- stations module + Open Charge Map adapter: daily per-country sweep in `ev-worker` (own error isolation), status change events, removal only after a complete sweep
- OCM "operational" maps to `UNKNOWN`, never `AVAILABLE`; `AvailabilityProvider` port ready for a live source
- API: `GET /stations` (bbox, min kW, DC only), `GET /stations/{id}` with connectors, status duration, freshness and attribution
- `OCM_API_KEY` / `OCM_COUNTRIES` only for `ev-worker`; tested with spec-shaped fixtures, never against the real OCM API
- planned / decommissioned OCM stations show as `OUT_OF_ORDER` (original status text kept); an empty sweep never marks a region removed
- not yet: live availability (needs an E-Control key, Mobilithek access or Tesla Fleet API), reliability (10), UI

Phase 06 (implemented, awaiting review):
- routing module + Google Routes adapter: traffic-aware driving routes with alternatives, distance, duration, static duration, traffic delay, geometry (`specs/ROUTING.md`)
- `POST /routes/scenarios`: up to 6 departures compared (fastest, earliest arrival, delay vs best); cached in `routing_cache` with dedup and stale fallback when Google is down
- `GOOGLE_ROUTES_API_KEY` only for `ev-api`; empty = 503; key restriction, daily quota and budget alert in Google Cloud are for the account owner (`specs/DEPLOYMENT.md`)
- tested with a fake transport shaped by the official docs; never called the real Google API
- not yet: map UI (tile provider to decide), cache purge

Phase 05 (implemented, awaiting review):
- trip energy from TeslaMate rated range x `cars.efficiency`; DC charging curve points (max kW per SoC per session) imported from `charges`
- migration 0004 resets import cursors, so the next worker run re-imports history to fill energy and curves
- consumption model `binned-v1`: own trips only, temperature x speed buckets with fallback, confidence, sample count, model version, fitted time
- out-of-sample error tracking per trip (each predicted only from earlier trips), bias / MAE on the model
- charging curve = p90 across DC sessions per SoC; API `GET /vehicles/{id}/consumption`, `GET /vehicles/{id}/charging-curve`
- details and what is not modelled yet in `specs/VEHICLE-INTELLIGENCE.md`; not run against real TeslaMate data yet
- TeslaMate recalculating `efficiency` later does not reach trips already imported
- worker smoke-tested against a seeded TeslaMate-shaped SQLite (import -> refit); a vehicle whose car is unlinked keeps its last snapshot (stale, not refit)

Phase 04 (implemented, awaiting review):
- telemetry module + TeslaMate adapter: read-only PostgreSQL import of drives and charging sessions, MQTT live state, provenance and data quality on every record (`specs/TESLAMATE.md`)
- `ev-worker` service (same image); idles when `TESLAMATE_*` is empty, survives TeslaMate/Pi outages
- API: live state with stale flag, trips, charging sessions, admin-only TeslaMate link per vehicle
- tested against a TeslaMate-shaped fixture DB (SQLite); never run against the real Pi yet
- a finished record is never re-read: later edits in TeslaMate (recalculated energy, merged drives) do not reach the import; relinking a car replays its history
- not yet: positions, Redis, UI for live SoC / trips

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

Review Phases 01–13; choose whether any provider app is worth automating (terms, own account); try an active trip on an iPhone (PWA, screen lock); create and restrict a Google Routes API key; register an Open Charge Map key; decide on a live availability source; install the PWA on an iPhone/iPad; on the VM: Docker startup, tests on PostgreSQL, Pi read-only access (`ev_reader` role, MQTT ACL) and the first real TeslaMate import (check the fitted consumption against TeslaMate's dashboards); decide on address search; then `phases/PHASE-FUTURE.md`.

## Rules

Update this file whenever a phase or major architectural decision changes.

Keep this file short. It is intentionally loaded on every Claude Code task.
