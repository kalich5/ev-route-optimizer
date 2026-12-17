# Station Intelligence

Statuses:
AVAILABLE, OCCUPIED, CHARGING, OFFLINE, UNKNOWN, OUT_OF_ORDER.

UNKNOWN must remain visible and useful.

Track:
- outage/unknown duration
- success/failure
- free charging observations
- incorrect prices
- user reports
- confidence
- freshness

Free charging is a probability, not a guarantee.

## Implementation (Phase 07)

Module `ev_api/modules/stations`, port in `records.py` (`ChargingProvider.get_stations`, `AvailabilityProvider.get_availability`); first adapter Open Charge Map (`ev_api/adapters/openchargemap`). Provider research: `specs/CHARGING-PROVIDERS.md`.

- `stations`: one row per (source system, source id) with name, operator, address, position, connectors (JSON: type, AC/DC, kW, quantity), max kW, DC flag, current status, source status text, attribution (data provider, licence), source timestamp, last seen, removed at.
- `station_status_events`: a row per status change (from / until), never snapshots; `status_duration_s` in the API is the outage / unknown duration.
- Sync (worker, daily): full sweep per country by id paging; stations not seen are marked removed only after a sweep completes, scoped to that country.
- Status from Open Charge Map: not operational -> `OUT_OF_ORDER`, otherwise `UNKNOWN` (OCM has no live availability). Live free/occupied enters through `AvailabilityProvider`; none is connected yet.
- API (logged-in users): `GET /stations?south&west&north&east[&min_power_kw&dc_only&limit]` (bbox up to 10°, max 200, most powerful first, `truncated` flag), `GET /stations/{id}`.

Not yet (Phase 07): prices and tariffs (Phase 08); corridor search along a route (Phase 09); UI.

## Implementation (Phase 10)

- `station_observations`: family reports `WORKS`, `FAILED`, `UNKNOWN_BUT_WORKS`, `FREE`, `PRICE_INCORRECT`, `OFFLINE` (+ note up to 500 chars). Shared with every family member; the author or an admin can delete. Reports never write the station status or its status events: the source sync owns those.
- `reliability.py` (pure): success = works / unknown-but-works / free, failure = failed / offline; wrong price only counted.
  - success probability = (4.5 + successes) / (5 + successes + failures): no reports = 90 %, one report never 100 %.
  - free probability = (0.5 + free) / (5 + successes): no reports = 10 %.
  - every report weighted 0.5^(age / 180 days); counts stay raw; confidence = weighted reports / (weighted reports + 5).
  - also last report and last incident (latest failed / offline report).
- API: `reliability` on every station, `GET|POST /stations/{id}/observations`, `DELETE /stations/{id}/observations/{obs_id}`.
- Optimizer: a stop's risk adds 60 min x failure probability above the prior; good reports only bring a station back to neutral. Free probability never lowers cost. Wrong-price reports add a plan reason to check the card's tariff.
- UI (`/routes`): reliability line and report buttons per stop; a report can be taken back right after sending.
- UNKNOWN events are not counted: with Open Charge Map every station sits in one permanent UNKNOWN event.

Not yet: outcomes inferred from TeslaMate charging sessions (one-sided: only successes; Phase 11), live availability provider, report rate limiting / dedup (trusted family).
