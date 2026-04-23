from __future__ import annotations

import structlog

from src.models import Features, StatusLabel

log = structlog.get_logger(__name__)


def _map_score_to_label(s: float) -> StatusLabel:
    if s >= 0.75:
        return StatusLabel.OPEN
    if s >= 0.55:
        return StatusLabel.LIKELY_OPEN
    if s >= 0.35:
        return StatusLabel.UNCERTAIN
    if s >= 0.15:
        return StatusLabel.LIKELY_CLOSED
    return StatusLabel.CLOSED


def predict_status(features: Features) -> tuple[StatusLabel, float, str]:
    """
    Rule-based weighted scorer.
    Returns (label, confidence, reasoning_hint).
    """
    # Hard override: Google marks permanent closure — most authoritative signal
    if features.business_status == "CLOSED_PERMANENTLY":
        return (
            StatusLabel.CLOSED,
            0.95,
            "Google Places marks this restaurant as permanently closed.",
        )

    # Low-evidence guardrail
    if features.low_evidence_flag:
        return (
            StatusLabel.UNCERTAIN,
            0.3,
            f"Low evidence: only {features.distinct_sources} source(s) and "
            f"{features.total_reviews_fetched} review(s) found.",
        )

    # Strong closure signal: multiple recent mentions + web confirmation
    if features.recent_closure_keyword_hits >= 2 and features.news_closure_signal:
        return (
            StatusLabel.CLOSED,
            0.85,
            "Multiple recent reviews and web sources indicate this restaurant has closed.",
        )

    # No recent reviews + non-operational status
    if features.review_count_180d == 0 and features.business_status not in ("OPERATIONAL", "UNKNOWN"):
        return (
            StatusLabel.LIKELY_CLOSED,
            0.6,
            "No reviews in the last 180 days and status is unclear.",
        )

    # --- Weighted score ---
    days = features.days_since_last_review
    recency_score = max(0.0, 1.0 - (days / 180)) if days is not None else 0.0

    volume_score = min(features.review_count_90d / 10.0, 1.0)

    sentiment_raw = features.sentiment_score_90d if features.sentiment_score_90d is not None else 0.0
    sentiment_score = (sentiment_raw + 1.0) / 2.0  # map [-1,1] → [0,1]

    status_map = {
        "OPERATIONAL": 1.0,
        "CLOSED_TEMPORARILY": 0.3,
        "CLOSED_PERMANENTLY": 0.0,
        "UNKNOWN": 0.5,
    }
    business_status_score = status_map.get(features.business_status, 0.5)

    closure_raw = min(
        (features.closure_keyword_hits + 2 * int(features.news_closure_signal)) / 3.0, 1.0
    )
    closure_score = 1.0 - closure_raw  # higher = more open signal

    s = (
        0.40 * recency_score
        + 0.20 * volume_score
        + 0.15 * sentiment_score
        + 0.15 * business_status_score
        + 0.10 * closure_score
    )

    label = _map_score_to_label(s)

    log.info(
        "predictor.scored",
        recency=recency_score,
        volume=volume_score,
        sentiment=sentiment_score,
        status=business_status_score,
        closure=closure_raw,
        S=round(s, 3),
        label=label,
    )

    return (
        label,
        round(s, 3),
        "Weighted signal score based on recency, volume, sentiment, and source diversity.",
    )
