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

Not yet: charging, cost, arrival SoC, detour and risk in the comparison (Phase 09); intermediate waypoints; a map UI (tile provider not chosen); purge of old cache rows; derived traffic statistics across many requests.
