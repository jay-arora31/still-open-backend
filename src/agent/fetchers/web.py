from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import structlog
from serpapi import GoogleSearch

from src.config import settings
from src.models import Review

log = structlog.get_logger(__name__)

CLOSURE_QUERIES_TPL = [
    '"{name}" "{city}" permanently closed',
    '"{name}" "{city}" shut down OR "out of business"',
]

RECENT_REVIEW_QUERIES_TPL = [
    '"{name}" "{city}" reviews 2026',
    '"{name}" "{city}" visited OR "ate here"',
]


def _parse_date_str(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    for fmt in ("%b %d, %Y", "%Y-%m-%d", "%B %d, %Y"):
        try:
            return datetime.strptime(date_str, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


def _serp_google_search_sync(query: str) -> dict:
    params = {
        "engine": "google",
        "q": query,
        "api_key": settings.serpapi_key,
        "num": 10,
        "hl": "en",
    }
    search = GoogleSearch(params)
    return search.get_dict()


async def _fetch_web_snippets(query: str, source_tag: str) -> list[Review]:
    if not settings.serpapi_key:
        log.warning("fetcher.web.no_key")
        return []
    try:
        loop = asyncio.get_event_loop()
        data = await loop.run_in_executor(None, _serp_google_search_sync, query)
    except Exception as exc:
        log.warning("fetcher.web.error", query=query, error=str(exc))
        return []

    reviews: list[Review] = []
    for item in data.get("organic_results", []):
        text = f"{item.get('title', '')} — {item.get('snippet', '')}"
        date = _parse_date_str(item.get("date"))
        reviews.append(
            Review(
                source="web",
                author=None,
                rating=None,
                date=date,
                text=text.strip(),
                url=item.get("link"),
            )
        )
    log.info("fetcher.web.done", tag=source_tag, count=len(reviews))
    return reviews


async def fetch_web_closure(name: str, city: str) -> list[Review]:
    """Fetch web snippets signalling possible closure."""
    queries = [q.format(name=name, city=city) for q in CLOSURE_QUERIES_TPL]
    tasks = [_fetch_web_snippets(q, "closure") for q in queries]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    reviews: list[Review] = []
    for res in results:
        if isinstance(res, list):
            reviews.extend(res)
    return reviews


async def fetch_web_recent(name: str, city: str) -> list[Review]:
    """Fetch web snippets for recent reviews / open signals."""
    queries = [q.format(name=name, city=city) for q in RECENT_REVIEW_QUERIES_TPL]
    tasks = [_fetch_web_snippets(q, "recent") for q in queries]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    reviews: list[Review] = []
    for res in results:
        if isinstance(res, list):
            reviews.extend(res)
    return reviews
