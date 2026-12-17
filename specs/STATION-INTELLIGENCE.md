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

Not yet: success / failure, free charging, incorrect prices, user reports and confidence (Phase 10); prices and tariffs (Phase 08); corridor search along a route (Phase 09); UI.
