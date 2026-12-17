# Android & ARTEMIS

Android is a fallback only.

Preferred:
- x86-64 VM/server
- Android Emulator
- Android SDK
- ADB
- ARTEMIS MCP

Official repository:
`https://github.com/google/artemis`

Potential apps:
Tesla, IONITY, EnBW, E.ON, ČEZ/Futurego, PRE, Allego, Aral pulse, SMATRICS, OMV, Shell Recharge.

Start with one emulator.

Architecture:
Android Worker → structured request → app → normalized response → provider adapter.

ARTEMIS must be replaceable. Core functionality must work without Android.

## Implementation (Phase 13)

What exists is the bridge, not an app automation: no provider app is chosen, no emulator runs yet.

- Adapter `ev_api/adapters/android_worker` implements the existing `AvailabilityProvider` port; `apply_availability` writes the statuses. Replacing ARTEMIS, the emulator or the app changes only the worker service, never this repository.
- `ev-worker` polls it deterministically every `ANDROID_WORKER_INTERVAL_S` (default 600 s) when `ANDROID_WORKER_URL` is set; its own error handling, so an outage never affects TeslaMate or the station sync. Empty URL = off, everything else works as before.
- App logins live only in the worker (on the emulator), never in EV Optimizer.
- ARTEMIS itself is not described here: its documentation was not verified for this phase.

### Contract v1

Request: `POST {ANDROID_WORKER_URL}/v1/availability`, `Authorization: Bearer {ANDROID_WORKER_TOKEN}` when set, body `{"contract": 1, "request": "availability"}`.

Response (JSON):

```json
{
  "contract": 1,
  "app": "ionity",
  "items": [
    {
      "station_id": "app's own id",
      "lat": 50.0101,
      "lon": 14.4,
      "status": "AVAILABLE",
      "source_status": "2 of 4 free",
      "observed_at": "2026-12-18T08:00:00+00:00"
    }
  ]
}
```

- `status`: `AVAILABLE`, `OCCUPIED`, `CHARGING`, `OFFLINE`, `OUT_OF_ORDER`, `UNKNOWN`; anything else is read as `UNKNOWN`.
- A wrong contract version, missing `app` / `items` or non-JSON rejects the whole answer. An item without time zone, from the future (> 5 min), with an impossible position or missing fields is dropped and logged. At most 2000 items.
- Stations are matched by position: the nearest known station within 150 m (same rule as TeslaMate sessions); no match = ignored. Status events record the source as `android:{app}`.

### Live status rules

- A live `AVAILABLE` / `OCCUPIED` / `CHARGING` older than 30 min (`LIVE_STATUS_TTL_S`) is shown and planned as `UNKNOWN`.
- The static source's `UNKNOWN` ("no idea") never overwrites a fresh live status; after the TTL the static source takes over again. `OUT_OF_ORDER` from the static source always applies.

Not yet: the worker service itself, a chosen app (its terms must allow automated use of the owner's own account), prices from apps.

