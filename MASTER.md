# EV Route Optimizer — Master Specification

## 1. Vision

Build a private family EV intelligence platform combining Google Routes API, traffic-aware routing, historical traffic patterns, future departure-time modeling, charging infrastructure, dynamic pricing, personal charging tariffs/cards, TeslaMate data, personalized vehicle consumption, charging behavior, station reliability, historical free-charging intelligence, family observations, multiple route alternatives, what-if departure comparisons, weather and trip calibration.

The system must optimize for the user's real vehicle, tariffs and behavior rather than generic EV assumptions.

## 2. Core optimization

```text
score =
    charging_cost
  + time_cost
  + traffic_penalty
  + charging_wait_penalty
  + detour_penalty
  + battery_risk
  + station_reliability_penalty
```

Profiles:
- fastest
- cheapest
- balanced
- low risk
- custom / my preferences

Evaluate multiple departure times and compare:
- route
- distance
- traffic-aware ETA
- static duration
- traffic delay
- charging stops
- charging time
- charging cost
- arrival SoC
- risk
- detour
- station reliability

## 3. TeslaMate

TeslaMate is a core integration.

Rules:
- TeslaMate remains independent.
- EV Optimizer accesses TeslaMate read-only.
- MQTT is preferred for live telemetry.
- TeslaMate PostgreSQL is read-only historical input.
- Dedicated TeslaMate adapter isolates schema knowledge.
- EV Optimizer never writes to TeslaMate.
- Normalize imported data into the EV Optimizer database.
- TeslaMate outage must not stop the EV Optimizer and vice versa.
- If TeslaMate is unavailable, use last-known data/manual SoC and show a stale warning.

Live data:
- SoC
- range
- position
- speed
- state
- charging state
- charging power
- charger connection
- temperature where available
- timestamp
- odometer

Trips:
- trip ID
- vehicle
- start/end timestamps
- start/end location
- distance
- duration
- start/end SoC
- energy consumed
- average consumption
- average speed
- max speed where available
- temperature where available

Charging sessions:
- session ID
- station
- start/end
- duration
- start/end SoC
- energy added
- average/peak power
- location
- charger type
- provider
- cost where known

Every imported record:
- source_system
- source_entity_id
- source_timestamp
- imported_at

Data quality:
- VALID
- SUSPICIOUS
- INVALID

Flag impossible SoC, negative consumption/power, GPS anomalies, impossible timestamps, zero distance with large energy, etc. Keep suspicious data for audit.

## 4. Personalized vehicle intelligence

Consumption must be learned from TeslaMate.

Possible factors:
- temperature
- speed
- highway/urban
- elevation
- route type
- precipitation/wind where available
- season
- tire configuration where known
- historical driving behavior

Track:
- prediction
- confidence
- sample count
- model version
- last update
- prediction error

Charging curves must use actual TeslaMate behavior rather than charger maximum power.

Calibration example:
planned 24.0 kWh/100 km vs actual 25.1 → error +1.1 and use reliable history to improve future predictions.

## 5. Charging providers

Target Germany, Austria, Czech Republic and nearby Europe.

Potential providers:
- Tesla Supercharger
- IONITY
- EnBW
- E.ON
- Allego
- Aral pulse
- SMATRICS
- OMV
- ČEZ/Futurego
- PRE
- Shell Recharge
- others discovered during research

Integration priority:
1. official API
2. OCPI
3. open/public data
4. other legitimate integration
5. Android automation fallback

Normalized interface:
- get_stations()
- get_station_status()
- get_prices()
- get_tariffs()
- get_availability()

Before implementing a provider, research current official documentation and record API/OCPI availability, authentication, station/status/pricing/tariffs, rate limits, terms and limitations. Never assume an API exists.

## 6. Pricing

Support:
- provider
- tariff
- country
- roaming
- kWh price
- time-of-day pricing
- monthly fee
- session fee
- blocking fee
- app/direct/RFID price
- validity intervals

The optimizer calculates the actual user's cost, not generic station pricing.

Secrets never enter Git.

## 7. Station intelligence

Statuses:
- AVAILABLE
- OCCUPIED
- CHARGING
- OFFLINE
- UNKNOWN
- OUT_OF_ORDER

UNKNOWN is meaningful.

Track:
- UNKNOWN events
- outage duration
- successful charging
- failed charging
- free charging
- incorrect price
- user observations
- last incident
- confidence/freshness

Example:
```text
E.ON Station XYZ
UNKNOWN events: 17
Successful charging: 13
Failed: 4
Free charging: 7
Successful charging probability: 76%
Free charging probability: 41%
```

Show potential free charging only as a probability/confidence signal, never as a guarantee.

Family users may report:
- works
- doesn't work
- UNKNOWN but charging works
- free
- price incorrect
- offline

## 8. Users and family

Private/family-only.

Users can have:
- accounts
- multiple vehicles
- consumption profiles
- charging cards
- tariffs
- preferences
- route history

Family shares:
- station observations
- incidents
- charging outcomes
- free charging observations
- notes
- favorite routes/stations

Suggested roles:
- ADMIN
- FAMILY_MEMBER
- USER

Telemetry, location, route history, charging history and observations are private.

## 9. Frontend and PWA

Stack:
- Next.js
- React
- TypeScript strict
- Material UI
- modern CSS
- PWA

Primary URL:
`https://ev.example.com` (placeholder; the real hostname is deployment config: Cloudflare Tunnel + `APP_ORIGIN`, never in Git)

Cloudflare architecture:
```text
Internet
  ↓
Cloudflare
  ↓
Cloudflare Tunnel
  ↓
Next.js
  ↓
internal FastAPI
```

No unnecessary public backend ports. Cloudflare Access may be used as an additional security layer.

PWA:
- manifest
- service worker
- offline fallback
- safe caching
- Apple touch icon
- standalone mode
- iOS metadata
- startup/splash configuration
- deep links
- fast startup
- no credentials in frontend bundle

Responsive:
The web application is a first-class experience on iPhone, iPad and desktop.

iPhone:
- top bar
- cards
- bottom navigation
- bottom sheets
- touch-first interaction

iPad:
- portrait and landscape
- dedicated tablet composition, not merely stretched iPhone UI
- preferably split view with map + route/planning panel
- persistent navigation where useful
- more information visible simultaneously
- optimized touch targets
- support for changing window widths and iPad multitasking/split-screen

Desktop:
- sidebar
- map
- route panel
- statistics

Define explicit responsive behavior for small phones, large phones, iPad portrait, iPad landscape, large tablets/iPad Pro, desktop and wide desktop.

Suggested bottom navigation:
- Home
- Routes
- Stations
- History
- Profile

Active trip:
- ETA
- remaining distance
- current SoC
- expected arrival SoC
- next charger
- charging recommendation
- stale warnings
- route deviation/recalculation

## 10. Design system and dark mode

Design:
- modern
- clean
- minimalist
- professional
- technological
- inspired by modern map/EV/fintech/iOS principles
- not a copy

Avoid:
- old enterprise look
- generic Bootstrap
- excessive gradients
- excessive shadows
- giant toy controls
- clutter
- tiny touch targets

Theme:
- LIGHT
- DARK
- AUTO

Default AUTO.

Automatic mode:
- system prefers-color-scheme
- optionally sunrise/sunset
- optionally custom schedule

Requirements:
- true dark theme
- OLED-friendly
- live theme switching
- persisted setting
- correct map/chart dark mode
- matching PWA/iOS theme colors
- no light flash before dark theme
- accessible contrast and focus states

Night Driving Mode:
- very dark
- low visual noise
- minimal animation
- prioritize ETA/current SoC/arrival SoC/next charger/distance/recommendation/critical warnings
- optional automatic activation at night during active trip
- manual override

## 11. Infrastructure

TeslaMate and EV Optimizer are separate Compose projects on separate machines (ADR-005): EV Optimizer lives in `/opt/ev-route-optimizer/` on its own Proxmox VM, TeslaMate runs on a separate Raspberry Pi and is reached over LAN. Deployment details: `specs/DEPLOYMENT.md`.

Core EV stack:
- ev-api
- ev-web
- ev-worker
- ev-optimizer
- ev-price-collector
- ev-station-collector
- PostgreSQL/PostGIS
- Redis
- scheduler/worker

No Docker-in-Docker.

Suggested repo (backend services/collectors are implemented as modules/adapters inside `apps/api`, see ADR-006 and `specs/SYSTEM-ARCHITECTURE.md`):
```text
ev-route-optimizer/
├── apps/
│   ├── api/
│   ├── web/
│   └── worker/
├── services/
│   ├── optimizer/
│   ├── routing/
│   ├── pricing/
│   ├── traffic/
│   ├── station-intelligence/
│   └── vehicle/
├── collectors/
│   ├── tesla/
│   ├── teslamate/
│   ├── google-routes/
│   ├── ionity/
│   ├── enbw/
│   ├── eon/
│   ├── cez/
│   ├── pre/
│   ├── allego/
│   ├── aral/
│   ├── smatrics/
│   ├── omv/
│   └── generic/
├── android/
│   ├── collector/
│   ├── artemis/
│   └── docs/
├── database/
│   ├── migrations/
│   └── seeds/
├── docker/
│   ├── compose.yml
│   ├── compose.dev.yml
│   └── compose.prod.yml
├── docs/
├── tests/
├── scripts/
├── .claude/
├── .env.example
├── README.md
└── CONTRIBUTING.md
```

Database:
- PostgreSQL + PostGIS
- event/interval storage instead of identical status snapshots
- price validity intervals/change events
- spatial indexes

Retention:
- 0–90 days detailed
- 3–12 months detailed + aggregate
- 1–5 years hourly/daily aggregates + important events
- >5 years statistical aggregates

100 GB initial allocation is comfortable; 100–300 GB is acceptable on a 2 TB SSD.

## 12. Google Routes

Use Google Routes API.

Required:
- traffic-aware routing
- alternatives
- departure time
- future departure scenarios
- distance
- duration
- staticDuration
- traffic delay
- geometry

Use current official Google documentation during implementation. Cache expensive calls and store useful derived observations rather than raw traffic indefinitely.

`staticDuration` is the baseline; traffic-aware `duration` includes traffic effects.

## 13. Android / ARTEMIS

Android is late-stage fallback only.

Official project:
`https://github.com/google/artemis`

Preferred:
- x86-64 VM/server
- Android Emulator
- Android SDK
- ADB
- ARTEMIS MCP
- provider apps

Candidate apps:
Tesla, IONITY, EnBW, E.ON, ČEZ/Futurego, PRE, Allego, Aral pulse, SMATRICS, OMV, Shell Recharge.

Start with one emulator.

Android worker accepts structured requests and returns normalized data. ARTEMIS must remain replaceable.

Do not use an LLM agent every few minutes for deterministic polling. Core functionality must work without Android.

## 14. Development phases

00 Project Foundation
01 Architecture
02 Backend
03 Frontend/PWA
04 TeslaMate Integration
05 Vehicle Intelligence
06 Google Routes
07 Charging Infrastructure
08 Pricing/Tariffs
09 Route Optimizer
10 Station Intelligence
11 Historical Intelligence
12 Active Trip
13 Android/ARTEMIS

MVP:
- login
- vehicle
- origin/destination
- Google route
- TeslaMate consumption
- charging stations
- basic pricing
- charging stops
- route result
- save result
- tests
- reproducible installation docs

Android must not be implemented before the core system works without it.

## 15. Claude Code agents

Potential agents:
- ev-architect
- backend
- frontend
- database
- optimizer
- provider-researcher
- provider-connector
- teslamate
- traffic
- pricing
- android
- artemis
- testing
- devops
- security

Use only when useful.

## 16. Git and quality

Conventional commits:
- feat
- fix
- refactor
- docs
- test
- chore

Run tests, lint, type checks, migrations and builds from the start.

Never commit secrets.

## 17. Claude Code context rule

Claude Code should not read the whole documentation tree for every task.

Always:
1. `MASTER.md`
2. `STATUS.md`
3. current phase

Then load only relevant specs, ADRs and development documents.

Future phases are not loaded by default.
