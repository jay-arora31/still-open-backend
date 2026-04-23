from __future__ import annotations

import structlog
import httpx

from src.config import settings
from src.models import Place

log = structlog.get_logger(__name__)

PLACES_TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
PLACES_DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"

SEARCH_FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,"
    "places.businessStatus,places.rating,places.userRatingCount,places.location"
)
DETAILS_FIELD_MASK = (
    "id,displayName,formattedAddress,"
    "businessStatus,rating,userRatingCount,location"
)


def _parse_place(raw: dict, fallback_name: str = "") -> Place:
    loc = raw.get("location", {})
    return Place(
        place_id=raw["id"],
        name=raw.get("displayName", {}).get("text", fallback_name),
        address=raw.get("formattedAddress", ""),
        business_status=raw.get("businessStatus", "UNKNOWN"),
        rating=raw.get("rating"),
        user_ratings_total=raw.get("userRatingCount"),
        lat=loc.get("latitude"),
        lng=loc.get("longitude"),
    )


async def resolve_candidates(name: str, city: str, limit: int = 5) -> list[Place]:
    """
    Text-search Google Places for (name, city) and return up to `limit`
    city-matching candidates, ranked by:
      1. Whether the address contains the city string (True > False)
      2. user_ratings_total descending (most-reviewed first)
    """
    query = f"{name} {city}"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": settings.google_places_api_key,
        "X-Goog-FieldMask": SEARCH_FIELD_MASK,
    }
    body = {"textQuery": query}

    log.info("resolver.searching", query=query)

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_s) as client:
            resp = await client.post(PLACES_TEXT_SEARCH_URL, json=body, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        log.error("resolver.http_error", error=str(exc))
        return []

    results = data.get("places", [])
    if not results:
        log.warning("resolver.no_results", query=query)
        return []

    city_lower = city.lower()
    ranked = sorted(
        results,
        key=lambda r: (
            city_lower in r.get("formattedAddress", "").lower(),
            r.get("userRatingCount", 0),
        ),
        reverse=True,
    )

    candidates = [_parse_place(r, name) for r in ranked[:limit]]
    log.info("resolver.candidates_found", count=len(candidates), query=query)
    return candidates


async def fetch_place_by_id(place_id: str) -> Place | None:
    """
    Fetch a single Place from the Places Details API using a known place_id.
    Used after the user picks a candidate from the disambiguation UI — avoids
    a second text search and guarantees the exact branch is used.
    """
    url = PLACES_DETAILS_URL.format(place_id=place_id)
    headers = {
        "X-Goog-Api-Key": settings.google_places_api_key,
        "X-Goog-FieldMask": DETAILS_FIELD_MASK,
    }

    log.info("resolver.fetch_by_id", place_id=place_id)

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_s) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        log.error("resolver.fetch_by_id.error", place_id=place_id, error=str(exc))
        return None

    place = _parse_place(data)
    log.info("resolver.fetch_by_id.done", place_id=place.place_id, name=place.name)
    return place


async def resolve_place(name: str, city: str) -> Place | None:
    """
    Legacy single-best-candidate helper — used by CLI and any code path
    that hasn't migrated to the picker flow.
    Implemented as resolve_candidates(limit=1)[0].
    """
    candidates = await resolve_candidates(name, city, limit=1)
    if not candidates:
        return None
    place = candidates[0]
    log.info(
        "resolver.found",
        place_id=place.place_id,
        name=place.name,
        business_status=place.business_status,
    )
    return place
