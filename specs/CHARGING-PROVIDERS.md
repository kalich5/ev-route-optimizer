# Charging Provider Architecture

Priority:
1. Official API
2. OCPI
3. Open/public data
4. Other legitimate integration
5. Android automation fallback

Normalized methods:
- get_stations()
- get_station_status()
- get_prices()
- get_tariffs()
- get_availability()

Candidate providers:
Tesla Supercharger, IONITY, EnBW, E.ON, Allego, Aral pulse, SMATRICS, OMV, ČEZ/Futurego, PRE, Shell Recharge.

Before implementing any provider, research current official documentation and record verification date, API/OCPI availability, authentication, data coverage, pricing, tariffs, rate limits, terms and limitations.
