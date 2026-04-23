from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import httpx
import structlog
from serpapi import GoogleSearch

from src.config import settings
from src.models import Review

log = structlog.get_logger(__name__)

PLACES_DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
PLACES_DETAILS_FIELD_MASK = "id,displayName,reviews,businessStatus"


def _parse_relative_time(text: str) -> datetime | None:
    """Best-effort parse of strings like '3 days ago', '2 weeks ago'."""
    if not text:
        return None
    text = text.lower().strip()
    now = datetime.now(timezone.utc)
    try:
        import re
        m = re.match(r"(\d+)\s+(second|minute|hour|day|week|month|year)s?\s+ago", text)
        if not m:
            return None
        n, unit = int(m.group(1)), m.group(2)
        from datetime import timedelta
        deltas = {
            "second": timedelta(seconds=n),
            "minute": timedelta(minutes=n),
            "hour": timedelta(hours=n),
            "day": timedelta(days=n),
            "week": timedelta(weeks=n),
            "month": timedelta(days=n * 30),
            "year": timedelta(days=n * 365),
        }
        return now - deltas[unit]
    except Exception:
        return None


async def fetch_google_place_details(place_id: str) -> list[Review]:
    """Fetch up to 5 reviews from Google Places API (New)."""
    url = PLACES_DETAILS_URL.format(place_id=place_id)
    headers = {
        "X-Goog-Api-Key": settings.google_places_api_key,
        "X-Goog-FieldMask": PLACES_DETAILS_FIELD_MASK,
    }
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_s) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        log.warning("fetcher.google_details.error", error=str(exc))
        return []

    raw_reviews = data.get("reviews", [])
    reviews: list[Review] = []
    for r in raw_reviews:
        date = None
        publish_time = r.get("publishTime") or r.get("relativePublishTimeDescription")
        if publish_time:
            try:
                date = datetime.fromisoformat(publish_time.replace("Z", "+00:00"))
            except Exception:
                date = _parse_relative_time(publish_time)

        author = r.get("authorAttribution", {}).get("displayName")
        text = r.get("text", {}).get("text", "") if isinstance(r.get("text"), dict) else r.get("text", "")
        author_url = r.get("authorAttribution", {}).get("uri")

        reviews.append(
            Review(
                source="google_places",
                author=author,
                rating=r.get("rating"),
                date=date,
                text=text,
                url=author_url,
            )
        )

    log.info("fetcher.google_details.done", count=len(reviews))
    return reviews


def _fetch_serp_maps_reviews_sync(
    place_id: str, sort: str = "relevant", start: int = 0
) -> dict:
    """Synchronous SerpAPI call (run in executor)."""
    params = {
        "engine": "google_maps_reviews",
        "place_id": place_id,
        "sort_by": "newestFirst" if sort == "newest" else "relevantFirst",
        "start": start,
        "api_key": settings.serpapi_key,
        "hl": "en",
    }
    search = GoogleSearch(params)
    return search.get_dict()


async def fetch_google_maps_reviews_serp(
    place_id: str, sort: str = "relevant", max_pages: int = 2
) -> list[Review]:
    """Fetch up to max_pages * 20 reviews from SerpAPI google_maps_reviews."""
    if not settings.serpapi_key:
        log.warning("fetcher.serp_maps.no_key")
        return []

    reviews: list[Review] = []
    start = 0

    for page in range(max_pages):
        try:
            loop = asyncio.get_event_loop()
            data = await loop.run_in_executor(
                None, _fetch_serp_maps_reviews_sync, place_id, sort, start
            )
        except Exception as exc:
            log.warning("fetcher.serp_maps.error", page=page, error=str(exc))
            break

        raw = data.get("reviews", [])
        if not raw:
            break

        for r in raw:
            date = None
            if r.get("date"):
                try:
                    date = datetime.fromisoformat(r["date"].replace("Z", "+00:00"))
                except Exception:
                    date = _parse_relative_time(r["date"])
            elif r.get("relative_date"):
                date = _parse_relative_time(r["relative_date"])

            reviews.append(
                Review(
                    source="google_maps_serp",
                    author=r.get("user", {}).get("name"),
                    rating=r.get("rating"),
                    date=date,
                    text=r.get("snippet", ""),
                    url=r.get("link"),
                )
            )

        next_token = data.get("serpapi_pagination", {}).get("next_page_token")
        if not next_token:
            break
        start += 20

    log.info("fetcher.serp_maps.done", sort=sort, count=len(reviews))
    return reviews
