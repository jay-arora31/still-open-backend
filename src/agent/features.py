from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import structlog

from src.models import Features, Place, Review
from src.utils.sentiment import score_sentiment
from src.utils.text import CLOSURE_PHRASES, POSITIVE_RECENT_PHRASES, count_phrase_hits

log = structlog.get_logger(__name__)


def extract_features(
    place: Place,
    reviews: list[Review],
    source_counts: dict[str, int],
    low_evidence: bool,
) -> Features:
    now = datetime.now(timezone.utc)

    dated = [r for r in reviews if r.date is not None]
    dated.sort(key=lambda r: r.date, reverse=True)  # type: ignore[arg-type]

    # Recency
    days_since_last: Optional[int] = None
    if dated:
        days_since_last = (now - dated[0].date).days  # type: ignore[operator]

    def reviews_in_window(days: int) -> list[Review]:
        cutoff = now - timedelta(days=days)
        return [r for r in dated if r.date >= cutoff]  # type: ignore[operator]

    r30 = reviews_in_window(30)
    r90 = reviews_in_window(90)
    r180 = reviews_in_window(180)
    r365 = reviews_in_window(365)

    # Ratings
    rated_90 = [r.rating for r in r90 if r.rating is not None]
    avg_rating_90d = sum(rated_90) / len(rated_90) if rated_90 else None

    rated_all = [r.rating for r in reviews if r.rating is not None]
    avg_rating_all = sum(rated_all) / len(rated_all) if rated_all else None

    # Sentiment over last 90d
    texts_90 = [r.text for r in r90 if r.text]
    sentiment_scores = [score_sentiment(t) for t in texts_90]
    sentiment_90d = sum(sentiment_scores) / len(sentiment_scores) if sentiment_scores else None

    # Closure keywords
    all_text = " ".join(r.text for r in reviews)
    recent_text = " ".join(r.text for r in r180)

    closure_hits = count_phrase_hits(all_text, CLOSURE_PHRASES)
    recent_closure_hits = count_phrase_hits(recent_text, CLOSURE_PHRASES)
    positive_hits = count_phrase_hits(" ".join(r.text for r in r90), POSITIVE_RECENT_PHRASES)

    # Web-based closure signal: any web source has closure phrase hits
    web_reviews = [r for r in reviews if r.source == "web"]
    web_text = " ".join(r.text for r in web_reviews)
    news_closure = count_phrase_hits(web_text, CLOSURE_PHRASES) > 0

    distinct_sources = len([s for s, c in source_counts.items() if c > 0])

    features = Features(
        business_status=place.business_status,
        total_reviews_fetched=len(reviews),
        distinct_sources=distinct_sources,
        days_since_last_review=days_since_last,
        review_count_30d=len(r30),
        review_count_90d=len(r90),
        review_count_180d=len(r180),
        review_count_365d=len(r365),
        avg_rating_90d=avg_rating_90d,
        avg_rating_all=avg_rating_all,
        sentiment_score_90d=sentiment_90d,
        closure_keyword_hits=closure_hits,
        recent_closure_keyword_hits=recent_closure_hits,
        positive_experience_hits=positive_hits,
        news_closure_signal=news_closure,
        candidate_confidence=1.0,
        low_evidence_flag=low_evidence,
    )

    log.info(
        "features.extracted",
        business_status=features.business_status,
        days_since_last_review=features.days_since_last_review,
        review_count_90d=features.review_count_90d,
        closure_keyword_hits=features.closure_keyword_hits,
        low_evidence=features.low_evidence_flag,
    )
    return features
