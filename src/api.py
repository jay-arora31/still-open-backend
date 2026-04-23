from __future__ import annotations

import logfire
import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from src.config import settings
from src.models import PlaceCandidate, Prediction, ResolveResponse
from src.agent.orchestrator import run_agent
from src.agent.resolver import resolve_candidates

log = structlog.get_logger(__name__)

logfire.configure(
    token=settings.logfire_api_key,
    send_to_logfire=bool(settings.logfire_api_key),
    service_name="restaurant-status-backend",
)
logfire.instrument_httpx()

limiter = Limiter(key_func=get_remote_address)

app = FastAPI(
    title="Restaurant Operating Status Predictor",
    description="AI agent that predicts whether a restaurant is currently open.",
    version="1.0.0",
)

logfire.instrument_fastapi(app)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS — allow Vite dev server and any env-configured origins
origins = [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/resolve", response_model=ResolveResponse)
@limiter.limit("20/minute")
async def resolve(request: Request, name: str, city: str) -> ResolveResponse:
    """
    Return up to 5 candidate places for (name, city) without running the
    full prediction pipeline. Used by the frontend to show a disambiguation
    picker when multiple branches of the same chain exist in one city.

    - **name**: Restaurant name (e.g. "Starbucks")
    - **city**: City name (e.g. "Mumbai")
    """
    if not name.strip() or not city.strip():
        raise HTTPException(status_code=400, detail="Both 'name' and 'city' are required.")

    log.info("api.resolve", name=name, city=city)
    candidates = await resolve_candidates(name.strip(), city.strip(), limit=5)
    return ResolveResponse(
        query=f"{name.strip()} | {city.strip()}",
        count=len(candidates),
        candidates=[
            PlaceCandidate(
                place_id=p.place_id,
                name=p.name,
                address=p.address,
                business_status=p.business_status,
                rating=p.rating,
                user_ratings_total=p.user_ratings_total,
            )
            for p in candidates
        ],
    )


@app.get("/predict", response_model=Prediction)
@limiter.limit("10/minute")
async def predict(
    request: Request,
    name: str,
    city: str,
    place_id: str | None = None,
) -> Prediction:
    """
    Predict the current operating status of a restaurant.

    - **name**: Restaurant name (e.g. "Bombay Canteen")
    - **city**: City name (e.g. "Mumbai")
    - **place_id**: (optional) Google place_id from `/resolve` — pins the
      prediction to an exact branch and skips the text-search step.
    """
    if not name.strip() or not city.strip():
        raise HTTPException(status_code=400, detail="Both 'name' and 'city' are required.")

    log.info("api.predict", name=name, city=city, place_id=place_id)
    result = await run_agent(name.strip(), city.strip(), place_id=place_id or None)
    return result
