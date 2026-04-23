from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import structlog

from src.models import Place, Review
from .google import (
    fetch_google_place_details,
    fetch_google_maps_reviews_serp,
)
from .web import fetch_web_closure, fetch_web_recent

log = structlog.get_logger(__name__)


def _is_more_complete(a: Review, b: Review) -> bool:
    score = lambda r: (r.rating is not None) + (r.date is not None)
    return score(a) > score(b)


def dedupe_reviews(reviews: list[Review]) -> list[Review]:
    seen: dict[tuple[str, str], Review] = {}
    for r in reviews:
        key = (
            (r.author or "").lower().strip(),
            (r.text or "")[:80].lower().strip(),
        )
        existing = seen.get(key)
        if existing is None or _is_more_complete(r, existing):
            seen[key] = r
    return list(seen.values())


async def fetch_all_reviews(
    place: Place, name: str, city: str
) -> tuple[list[Review], dict[str, int], bool]:
    """
    Run all fetchers in parallel and return:
      - deduped reviews (capped at 100, most recent first)
      - source_counts dict
      - low_evidence bool
    """
    tasks = [
        fetch_google_place_details(place.place_id),
        fetch_google_maps_reviews_serp(place.place_id, sort="relevant", max_pages=2),
        fetch_google_maps_reviews_serp(place.place_id, sort="newest", max_pages=1),
        fetch_web_closure(name, city),
        fetch_web_recent(name, city),
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_reviews: list[Review] = []
    source_counts: dict[str, int] = {}

    for res in results:
        if isinstance(res, Exception):
            log.warning("fetcher.aggregate.source_failed", error=str(res))
            continue
        for r in res:
            all_reviews.append(r)
            source_counts[r.source] = source_counts.get(r.source, 0) + 1

    deduped = dedupe_reviews(all_reviews)
    deduped.sort(key=lambda r: r.date or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    deduped = deduped[:100]

    distinct_sources = len([s for s, c in source_counts.items() if c > 0])
    low_evidence = distinct_sources < 2 or len(deduped) < 3

    log.info(
        "fetcher.aggregate.done",
        total=len(deduped),
        sources=distinct_sources,
        low_evidence=low_evidence,
    )
    return deduped, source_counts, low_evidence
