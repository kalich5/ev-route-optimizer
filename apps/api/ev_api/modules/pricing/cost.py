"""Effective charging cost for one session from the user's own tariffs (pure, no I/O).

Rules (specs/PRICING.md): only the user's tariffs, never a generic price; currencies are
never converted or summed; a card's monthly fee is reported but not added to the session;
each part is rounded half up and the total is the sum of the rounded parts.
"""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo

CENT = Decimal("0.01")


class Current(StrEnum):
    AC = "AC"
    DC = "DC"
    ANY = "ANY"


@dataclass(frozen=True)
class Window:
    """Local time-of-day price; end <= start wraps midnight (22:00-06:00)."""

    start: time
    end: time
    price_per_kwh: Decimal

    def contains(self, at: time) -> bool:
        if self.start < self.end:
            return self.start <= at < self.end
        return at >= self.start or at < self.end


@dataclass(frozen=True)
class TariffTerms:
    tariff_id: uuid.UUID
    card_id: uuid.UUID
    card_label: str
    provider: str | None
    card_kind: str
    currency: str
    monthly_fee: Decimal
    operator_match: str | None  # None = roaming: any network
    country: str | None  # None = any country
    current: Current
    price_per_kwh: Decimal
    session_fee: Decimal
    blocking_fee_per_min: Decimal
    blocking_grace_min: int
    blocking_fee_cap: Decimal | None
    timezone: str
    windows: tuple[Window, ...]
    valid_from: datetime
    valid_until: datetime | None  # exclusive


@dataclass(frozen=True)
class Session:
    operator: str | None
    country: str | None
    current: Current  # AC or DC
    energy_kwh: Decimal
    start: datetime  # aware
    charge_minutes: int
    plugged_minutes: int  # >= charge_minutes; blocking fees count from plug-in


@dataclass(frozen=True)
class CostOption:
    terms: TariffTerms
    roaming: bool
    energy_cost: Decimal
    session_fee: Decimal
    blocking_fee: Decimal
    total: Decimal


def normalize(text: str) -> str:
    """Case- and accent-insensitive, so OCM's 'CEZ' matches a tariff for 'ČEZ'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold().strip()


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", normalize(text))


def operator_matches(pattern: str, operator: str) -> bool:
    """Whole words in order: 'PRE' matches 'PRE a.s.' but not 'Express Charging'."""
    want, have = _words(pattern), _words(operator)
    return bool(want) and any(
        have[i : i + len(want)] == want for i in range(len(have) - len(want) + 1)
    )


def _applies(terms: TariffTerms, session: Session) -> bool:
    if not terms.valid_from <= session.start or (
        terms.valid_until is not None and session.start >= terms.valid_until
    ):
        return False
    if terms.current not in (Current.ANY, session.current):
        return False
    if terms.country is not None and terms.country != session.country:
        return False
    if terms.operator_match is None:
        return True
    return session.operator is not None and operator_matches(terms.operator_match, session.operator)


def _energy_cost(terms: TariffTerms, session: Session) -> Decimal:
    # shortcut: energy spread evenly over the charging time; weight by the Phase 05 curve later.
    per_minute = session.energy_kwh / session.charge_minutes
    zone = ZoneInfo(terms.timezone)
    # Step in UTC: aware-datetime + timedelta keeps the wall clock and would miscount DST.
    start = session.start.astimezone(UTC)
    total = Decimal(0)
    for minute in range(session.charge_minutes):
        local = (start + timedelta(minutes=minute)).astimezone(zone).time()
        window = next((w for w in terms.windows if w.contains(local)), None)
        total += per_minute * (window.price_per_kwh if window else terms.price_per_kwh)
    return total


def _blocking_fee(terms: TariffTerms, session: Session) -> Decimal:
    fee = max(0, session.plugged_minutes - terms.blocking_grace_min) * terms.blocking_fee_per_min
    return min(fee, terms.blocking_fee_cap) if terms.blocking_fee_cap is not None else fee


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def estimate(tariffs: list[TariffTerms], session: Session) -> list[CostOption]:
    """One option per card that can be used at this station, cheapest first per currency."""
    applicable = [t for t in tariffs if _applies(t, session)]
    # Within a card the network's own tariff beats the card's roaming tariff.
    home_cards = {t.card_id for t in applicable if t.operator_match is not None}
    chosen = [t for t in applicable if t.operator_match is not None or t.card_id not in home_cards]
    options = []
    for terms in chosen:
        energy = _money(_energy_cost(terms, session))
        session_fee = _money(terms.session_fee)
        blocking = _money(_blocking_fee(terms, session))
        options.append(
            CostOption(
                terms=terms,
                roaming=terms.operator_match is None,
                energy_cost=energy,
                session_fee=session_fee,
                blocking_fee=blocking,
                total=energy + session_fee + blocking,  # the parts shown add up to the total
            )
        )
    return sorted(options, key=lambda o: (o.terms.currency, o.total))


def cheapest_per_currency(options: list[CostOption]) -> dict[str, CostOption]:
    best: dict[str, CostOption] = {}
    for option in options:  # sorted: first per currency is the cheapest
        best.setdefault(option.terms.currency, option)
    return best
