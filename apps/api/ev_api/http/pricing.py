import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from ev_api.db import utcnow
from ev_api.http.deps import CurrentUser, Db
from ev_api.modules.pricing import service
from ev_api.modules.pricing.cost import Current, Session
from ev_api.modules.pricing.models import ChargingCard, Tariff
from ev_api.modules.pricing.schemas import CardIn, CardOut, CostEstimateOut, TariffIn, TariffOut
from ev_api.modules.stations import service as stations

router = APIRouter(tags=["pricing"])


def _card_not_found() -> HTTPException:
    # Same answer for missing and someone else's card, so ids do not leak.
    return HTTPException(status.HTTP_404_NOT_FOUND, "Card not found")


def _own_card(db: Db, user_id: uuid.UUID, card_id: uuid.UUID) -> ChargingCard:
    found = service.card(db, user_id, card_id)
    if found is None:
        raise _card_not_found()
    return found


@router.get("/cards", response_model=list[CardOut])
def list_cards(user: CurrentUser, db: Db) -> list[ChargingCard]:
    return service.cards(db, user.id)


@router.post("/cards", response_model=CardOut, status_code=status.HTTP_201_CREATED)
def create_card(body: CardIn, user: CurrentUser, db: Db) -> ChargingCard:
    return service.create_card(db, user.id, body)


@router.put("/cards/{card_id}", response_model=CardOut)
def replace_card(card_id: uuid.UUID, body: CardIn, user: CurrentUser, db: Db) -> ChargingCard:
    try:
        found = service.replace_card(db, user.id, card_id, body)
    except service.CurrencyLocked as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Card has tariffs; create a new card for another currency"
        ) from error
    if found is None:
        raise _card_not_found()
    return found


@router.delete("/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_card(card_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    if not service.delete_card(db, user.id, card_id):
        raise _card_not_found()


@router.get("/cards/{card_id}/tariffs", response_model=list[TariffOut])
def list_tariffs(card_id: uuid.UUID, user: CurrentUser, db: Db) -> list[Tariff]:
    return service.tariffs(db, _own_card(db, user.id, card_id).id)


@router.post(
    "/cards/{card_id}/tariffs", response_model=TariffOut, status_code=status.HTTP_201_CREATED
)
def add_tariff(card_id: uuid.UUID, body: TariffIn, user: CurrentUser, db: Db) -> Tariff:
    owned = _own_card(db, user.id, card_id)
    try:
        return service.add_tariff(db, owned.id, body)
    except service.TariffOverlap as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Overlaps another version of this tariff"
        ) from error
    except ValueError as error:  # interval inverted once valid_from defaulted to now
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error


@router.delete("/cards/{card_id}/tariffs/{tariff_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tariff(card_id: uuid.UUID, tariff_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    if not service.delete_tariff(db, _own_card(db, user.id, card_id).id, tariff_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tariff not found")


@router.get("/stations/{station_id}/cost", response_model=CostEstimateOut)
def station_cost(
    station_id: uuid.UUID,
    user: CurrentUser,
    db: Db,
    current: Current,
    energy_kwh: Annotated[Decimal, Query(gt=0, le=200)],
    charge_min: Annotated[int, Query(ge=1, le=1440)],
    plugged_min: Annotated[int | None, Query(ge=1, le=2880)] = None,
    start: datetime | None = None,
) -> CostEstimateOut:
    if current == Current.ANY:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "current must be AC or DC")
    if start is not None and start.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start needs a time zone")
    plugged = plugged_min or charge_min
    if plugged < charge_min:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "plugged_min must be >= charge_min"
        )
    station = stations.get(db, station_id)
    if station is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Station not found")
    session = Session(
        operator=station.operator,
        country=station.country_code,
        current=current,
        energy_kwh=energy_kwh,
        start=start or utcnow(),
        charge_minutes=charge_min,
        plugged_minutes=plugged,
    )
    return service.estimate_for_user(db, user.id, station_id, session)
