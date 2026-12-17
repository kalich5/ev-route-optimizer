# Routing & Traffic

Initial provider: Google Routes API.

Required:
- traffic-aware routing
- route alternatives
- departure time
- future departure scenarios
- distance
- duration
- static duration
- traffic delay
- geometry

Compare departure scenarios using route, ETA, traffic, charging, cost, arrival SoC, detour and risk.

Use caching and request deduplication. Store useful derived traffic observations rather than unlimited raw responses.

## Implementation (Phase 06)

Port `RoutingProvider` (`ev_api/modules/routing/records.py`), adapter `ev_api/adapters/google_routes` (stdlib HTTP, 10 s timeout).

Google request: `POST https://routes.googleapis.com/directions/v2:computeRoutes`, `travelMode: DRIVE`, `routingPreference: TRAFFIC_AWARE`, `computeAlternativeRoutes: true` (no intermediates: Google returns no alternatives with them), `polylineQuality: OVERVIEW`, `departureTime` in RFC 3339 UTC or omitted for now. Explicit field mask: distance, duration, staticDuration, encoded polyline, route labels, warnings. HTTP 401 / 403 (key, IP restriction, billing) / 429 / 5xx / network = unavailable (stale cache or 503); other 4xx = rejected (422, generic message; Google's body is only logged).

Per route: distance, traffic-aware duration, static duration, traffic delay (= duration - static), geometry, labels, warnings.

Cache (`routing_cache`): key = origin and destination rounded to 4 decimals (~10 m) + departure 15-minute bucket + routing preference; stores only the derived route options, never the raw response. Departure bucket in UTC. TTL 10 min when departing within an hour; otherwise up to 6 h but never past one hour before departure, so near departures get live traffic. Concurrent identical requests are deduplicated by a per-key lock (one process). If Google is unavailable, an expired entry is served with `stale: true`.

API `POST /routes/scenarios` (logged-in user): origin, destination, up to 6 future departures (empty = now; past = 422). Per scenario: routes, arrival of the fastest route, cache / stale flags, difference to the fastest scenario; overall `fastest_index` and `earliest_arrival_index`.

Not yet: intermediate waypoints; a map UI (tile provider not chosen); purge of old cache rows; derived traffic statistics across many requests.

## Implementation (Phase 09): charging plans

`POST /plans` (logged-in user, own vehicle): origin, destination, departures as above; optional start SoC, outside temperature and Wh/km overrides, reserve and arrival SoC, corridor width, plan currency, value of time (balanced profile) and custom weights. Nothing is saved yet.

Inputs, each through the owning module: routes (Phase 06 cache), SoC (request, else last TeslaMate state, flagged when stale), consumption (request, else the vehicle's fitted model for the route's average speed and the temperature), usable capacity (vehicle), charging curve (Phase 05), DC stations with a CCS or Tesla connector of ≥ 40 kW within the corridor (CHAdeMO power does not count; route split into ~50 km boxes; per 20 km the 2 most powerful stations plus every station of a network the user has a home tariff for), user's tariffs (Phase 08). Station positions along the route are measured on Google's overview line and stretched to the road distance. Missing SoC, consumption or capacity = 422, never a default.

Optimizer (`ev_api/modules/optimizer`, pure): energy proportional to distance (elevation not modelled), stop search over stations in route order with target SoC 50–90 %, at most 3 stops, reserve at every charger and at the destination. Charge time per 1 % step at min(measured curve, station power), nothing above the highest measured SoC; without a curve the time is unknown. Detour = 2 x straight-line distance from the route at the route's average speed (no extra Google call, underestimates the road detour). Later stops' ETAs include earlier stops' charging, detour and wait, and are priced at that time. Score per profile: weighted minutes (drive with traffic, charging, detour, 3 min wait per stop), cost in the plan currency and risk (5 min per stop without known free status, low SoC). Unknown prices count 1.5x the dearest known price in the search and make the plan's cost incomplete; out-of-OCM_COUNTRIES gaps show as "no usable station".

Response: per departure and route alternative, one plan per profile with stops (station, ETA, SoC in/out, kWh, minutes, card, cost), totals and Czech reasons; per profile a ranking with time and cost differences to the winner; notes on data quality (stale SoC, missing curve, unknown temperature, elevation and charging losses not modelled).
