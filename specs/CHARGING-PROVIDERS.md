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

## Provider research (verified 2026-12-17)

Labels: **[V]** official source read, **[S]** secondary source (authority docs, press, community), **[I]** inference, not verified.

| Source | Access | Data | Status | Licence / terms |
|---|---|---|---|---|
| Open Charge Map | `https://api.openchargemap.io/v3/poi`, free key (register an application on openchargemap.org), `X-API-Key` header, custom User-Agent and `client=` recommended [V: OpenAPI spec in `openchargemap/ocm-docs`] | sites, operator, address, connectors (type, kW, AC/DC, quantity); bbox, polyline, country, `modifiedsince`, `sortby=id_asc` + `greaterthanid` paging [V] | `StatusType.IsOperational` = generally operational, **not live free/occupied** [V: spec description] | user data CC BY 4.0, imported data keeps the original provider's copyright; provider attribution must be visible to the end user [V]; fair use: no duplicate queries, mirror/clone for high volume [V] |
| CZ NAP (registr.dopravniinfo.cz) | catalogue | no charging station source listed [V] | — | — |
| CZ MPO station register | public list | counts / list only, no API [V] | none | — |
| AT E-Control (ladestellen.at) | `api.e-control.at/charge/1.0`, API key by registration + e-mail to support [S] | static + operational status in DATEX II (BGBl. II 257/2024) [V]; public directory shows free/occupied since 07/2025 [V] | live status in the public API unverified [I] | attribution required [S] |
| DE Mobilithek | per-operator AFIR static / dynamic offers, DATEX II from 14 Apr 2026 [S] | dynamic per operator | access flow for data users unverified [I] | — |
| DE Bundesnetzagentur Ladesäulenregister | XLSX/CSV download | static only [V] | none | licence not stated [V] |
| Tesla Fleet API | `nearby_charging_sites` for the user's own authorised vehicle [V] | Superchargers near the car | response fields not documented on the page [V] | Tesla developer terms |
| IONITY, ČEZ, PRE, E.ON Drive CZ, EnBW, Shell Recharge | no documented public API for individuals found [S/I] | — | — | — |

AFIR (Reg. 2023/1804, Implementing Reg. 2025/655): since 14 Apr 2025 operators must provide static and dynamic data free of charge via the national access points; dynamic data within 1 minute of a change [S]. Whether a NAP may require registration of data users is not ruled out [I].

Unconfirmed for Open Charge Map: rate limits, maximum `maxresults`, the StatusType ID list (only `0 = Unknown` is in the spec), the `modifiedsince` format.

### Implemented (Phase 07)

- First adapter: Open Charge Map, static data + operational status. `IsOperational` false -> `OUT_OF_ORDER`; true or unknown -> `UNKNOWN` (never `AVAILABLE`: OCM does not know whether a charger is free). The source's status title is kept verbatim.
- Live free/occupied for Czechia: no legitimate source found. A bridge for an Android worker (provider app on an emulator) exists since Phase 13, without a chosen app (`specs/ANDROID-ARTEMIS.md`). Options needing the owner's action: E-Control key (Austria), Mobilithek registration (Germany), Tesla Fleet API (Superchargers near the own car).
