import uuid
from datetime import datetime, time
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ev_api.db import utcnow
from ev_api.modules.pricing.cost import (
    Session as ChargeSession,
)
from ev_api.modules.pricing.cost import (
    TariffTerms,
    Window,
    cheapest_per_currency,
    estimate,
    normalize,
)
from ev_api.modules.pricing.models import ChargingCard, Tariff
from ev_api.modules.pricing.schemas import (
    CardIn,
    CostEstimateOut,
    CostOptionOut,
    TariffIn,
)

# Callers pass the authenticated user's id; another user's cards behave as missing.


class TariffOverlap(Exception):
    pass


class CurrencyLocked(Exception):
    """Changing a card's currency would silently reinterpret its stored prices."""


def cards(db: Session, owner_id: uuid.UUID) -> list[ChargingCard]:
    return list(
        db.scalars(
            select(ChargingCard)
            .where(ChargingCard.owner_id == owner_id)
            .order_by(ChargingCard.created_at)
        )
    )


def card(db: Session, owner_id: uuid.UUID, card_id: uuid.UUID) -> ChargingCard | None:
    found = db.get(ChargingCard, card_id)
    return found if found is not None and found.owner_id == owner_id else None


def create_card(db: Session, owner_id: uuid.UUID, body: CardIn) -> ChargingCard:
    created = ChargingCard(owner_id=owner_id, **body.model_dump())
    db.add(created)
    db.commit()
    return created


def replace_card(
    db: Session, owner_id: uuid.UUID, card_id: uuid.UUID, body: CardIn
) -> ChargingCard | None:
    found = card(db, owner_id, card_id)
    if found is not None:
        if body.currency != found.currency and tariffs(db, found.id):
            raise CurrencyLocked
        for key, value in body.model_dump().items():
            setattr(found, key, value)
        db.commit()
    return found


def delete_card(db: Session, owner_id: uuid.UUID, card_id: uuid.UUID) -> bool:
    found = card(db, owner_id, card_id)
    if found is not None:
        db.delete(found)
        db.commit()
    return found is not None


def tariffs(db: Session, card_id: uuid.UUID) -> list[Tariff]:
    return list(
        db.scalars(select(Tariff).where(Tariff.card_id == card_id).order_by(Tariff.valid_from))
    )


def _key(t: Tariff | TariffIn) -> tuple[str | None, str | None, str]:
    return (normalize(t.operator_match) if t.operator_match else None, t.country, t.current)


def _overlaps(a_from: datetime, a_until: datetime | None, b: Tariff) -> bool:
    return (b.valid_until is None or a_from < b.valid_until) and (
        a_until is None or b.valid_from < a_until
    )


def add_tariff(db: Session, card_id: uuid.UUID, body: TariffIn) -> Tariff:
    """A price change: an open-ended new version closes the open-ended older one.

    A bounded version (promo) inside a priced period is rejected: closing the regular price
    there would leave no price after the promo ends.
    """
    valid_from = body.valid_from or utcnow()
    if body.valid_until is not None and body.valid_until <= valid_from:
        raise ValueError("valid_until must be after valid_from")
    for existing in tariffs(db, card_id):
        if _key(existing) != _key(body) or not _overlaps(valid_from, body.valid_until, existing):
            continue
        if (
            body.valid_until is None
            and existing.valid_until is None
            and existing.valid_from < valid_from
        ):
            existing.valid_until = valid_from
        else:
            raise TariffOverlap
    data = body.model_dump(exclude={"valid_from", "time_prices"})
    created = Tariff(
        card_id=card_id,
        valid_from=valid_from,
        time_prices=[
            {
                "start": w.start.strftime("%H:%M"),
                "end": w.end.strftime("%H:%M"),
                "price_per_kwh": str(w.price_per_kwh),
            }
            for w in body.time_prices
        ],
        **data,
    )
    db.add(created)
    db.commit()
    return created


def delete_tariff(db: Session, card_id: uuid.UUID, tariff_id: uuid.UUID) -> bool:
    found = db.get(Tariff, tariff_id)
    if found is None or found.card_id != card_id:
        return False
    db.delete(found)
    db.commit()
    return True


def _terms(c: ChargingCard, t: Tariff) -> TariffTerms:
    return TariffTerms(
        tariff_id=t.id,
        card_id=c.id,
        card_label=c.label,
        provider=c.provider,
        card_kind=c.kind,
        currency=c.currency,
        monthly_fee=c.monthly_fee,
        operator_match=t.operator_match,
        country=t.country,
        current=t.current,
        price_per_kwh=t.price_per_kwh,
        session_fee=t.session_fee,
        blocking_fee_per_min=t.blocking_fee_per_min,
        blocking_grace_min=t.blocking_grace_min,
        blocking_fee_cap=t.blocking_fee_cap,
        timezone=t.timezone,
        windows=tuple(
            Window(
                time.fromisoformat(w["start"]),
                time.fromisoformat(w["end"]),
                Decimal(w["price_per_kwh"]),
            )
            for w in t.time_prices
        ),
        valid_from=t.valid_from,
        valid_until=t.valid_until,
    )


def tariff_terms(db: Session, owner_id: uuid.UUID) -> list[TariffTerms]:
    """All tariff versions of the user's cards, ready for the pure calculator."""
    rows = db.execute(
        select(ChargingCard, Tariff)
        .join(Tariff, Tariff.card_id == ChargingCard.id)
        .where(ChargingCard.owner_id == owner_id)
    )
    return [_terms(c, t) for c, t in rows]


def estimate_for_user(
    db: Session, owner_id: uuid.UUID, station_id: uuid.UUID, session: ChargeSession
) -> CostEstimateOut:
    options = estimate(tariff_terms(db, owner_id), session)
    return CostEstimateOut(
        station_id=station_id,
        options=[
            CostOptionOut(
                tariff_id=o.terms.tariff_id,
                card_id=o.terms.card_id,
                card_label=o.terms.card_label,
                provider=o.terms.provider,
                card_kind=o.terms.card_kind,
                roaming=o.roaming,
                currency=o.terms.currency,
                energy_cost=o.energy_cost,
                session_fee=o.session_fee,
                blocking_fee=o.blocking_fee,
                total=o.total,
                monthly_fee=o.terms.monthly_fee,
            )
            for o in options
        ],
        cheapest={cur: o.terms.tariff_id for cur, o in cheapest_per_currency(options).items()},
    )
