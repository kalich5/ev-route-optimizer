# Pricing & Tariffs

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
- validity interval

The optimizer calculates the user's actual effective cost.

Prefer event/interval storage over identical repeated price snapshots.

Never commit credentials.

## Implementation (Phase 08)

No provider offers a price API to individuals (`CHARGING-PROVIDERS.md`), so prices are the user's own cards and tariffs, entered in the app. Module `ev_api/modules/pricing`; the calculator `cost.py` is pure.

- **Card** (`pricing_cards`, private to its owner): label, provider, kind (`RFID`, `APP`, `DIRECT` ad-hoc, `PLUG_AND_CHARGE`), monthly fee, currency. Never a card number or RFID UID.
- **Tariff** (`pricing_tariffs`): network (`operator_match`, empty = roaming: any network), country, AC / DC / any, price per kWh, session fee, blocking fee per minute after a grace period with an optional cap, time zone, time-of-day prices (local `HH:MM` windows, may wrap midnight), validity interval (`valid_until` exclusive).
- **Price change** = a new open-ended version: it closes the open-ended older one where it starts. A bounded version (promo) overlapping a priced period is rejected (409), so the regular price never ends by accident. A card's currency cannot change once it has tariffs (409). No repeated snapshots.
- **Effective cost** of a session (`GET /stations/{id}/cost?current&energy_kwh&charge_min[&plugged_min&start]`):
  - only tariffs valid at the start, matching current, country and network (whole words, case- and accent-insensitive: `CEZ` = `ČEZ`, but `PRE` does not match `Express`); a card's own-network tariff beats the same card's roaming tariff
  - energy is spread evenly over the charging minutes; each minute is priced by the tariff's local time of day (stepped in UTC, so midnight and DST need no special cases)
  - blocking fee counts from plug-in: `max(0, plugged - grace) x per minute`, capped
  - money is `Decimal`; each part is rounded half up to 2 places and the total is the sum of the rounded parts; JSON carries amounts as strings; time-of-day windows of one tariff may not overlap
  - the monthly fee is a sunk cost of a card already held: reported, not added to the session
  - currencies are never converted or summed; the cheapest option is given per currency
  - no applicable tariff -> empty result, never a generic price

Limits: one card can yield two prices at a station when its tariffs differ only by ANY vs DC or no country vs a country; Decimal is exact only on PostgreSQL (SQLite tests store floats); not checked against a real bill.

Not yet: provider price collectors (no API), currency conversion, per-minute charging prices, day-of-week windows, power-tier prices, Tesla-style idle fees (only after charging ends and when busy), energy weighted by the charging curve, cross-check against TeslaMate's recorded costs.
