from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from ev_api.adapters.google_routes.client import GoogleRoutesProvider
from ev_api.http.deps import CurrentUser, Db
from ev_api.modules.routing import service
from ev_api.modules.routing.records import RoutingProvider, RoutingRejected, RoutingUnavailable
from ev_api.modules.routing.schemas import ScenariosIn, ScenariosOut
from ev_api.settings import settings

router = APIRouter(prefix="/routes", tags=["routing"])


def routing_provider() -> RoutingProvider:
    if not settings.google_routes_api_key:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Routing is not configured")
    return GoogleRoutesProvider(settings.google_routes_api_key)


Provider = Annotated[RoutingProvider, Depends(routing_provider)]


@router.post("/scenarios", response_model=ScenariosOut)
def compare_scenarios(
    body: ScenariosIn, user: CurrentUser, db: Db, provider: Provider
) -> ScenariosOut:
    try:
        return service.scenarios(db, provider, body)
    except service.PastDeparture as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    except RoutingRejected as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    except RoutingUnavailable as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Routing provider unavailable, no cached route"
        ) from error
