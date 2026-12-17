from fastapi import APIRouter, HTTPException, status

from ev_api.http.deps import CurrentUser, Db
from ev_api.http.routes import Provider
from ev_api.modules.planning import service
from ev_api.modules.planning.schemas import PlanIn, PlanResponse
from ev_api.modules.routing.records import RoutingRejected, RoutingUnavailable
from ev_api.modules.routing.service import PastDeparture

router = APIRouter(prefix="/plans", tags=["planning"])


@router.post("", response_model=PlanResponse)
def create_plan(body: PlanIn, user: CurrentUser, db: Db, provider: Provider) -> PlanResponse:
    """Rank departures x route alternatives x profiles with charging stops; nothing is saved."""
    try:
        return service.plan(db, provider, user.id, body)
    except service.VehicleNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found") from error
    except (service.MissingInput, PastDeparture, RoutingRejected) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    except RoutingUnavailable as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Routing provider unavailable, no cached route"
        ) from error
