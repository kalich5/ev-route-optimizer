from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from ev_api.http import (
    auth,
    plans,
    pricing,
    routes,
    stations,
    telemetry,
    trips,
    users,
    vehicle_intel,
    vehicles,
)
from ev_api.settings import settings

app = FastAPI(title="EV Route Optimizer API")

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@app.middleware("http")
async def reject_foreign_origin(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # CSRF defence on top of SameSite=Lax: browsers send Origin on state-changing requests.
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin is not None and origin != settings.app_origin:
        return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
    return await call_next(request)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(vehicles.router)
app.include_router(telemetry.router)
app.include_router(vehicle_intel.router)
app.include_router(routes.router)
app.include_router(stations.router)
app.include_router(pricing.router)
app.include_router(plans.router)
app.include_router(trips.router)
