from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class StatusLabel(str, Enum):
    OPEN = "OPEN"
    LIKELY_OPEN = "LIKELY_OPEN"
    UNCERTAIN = "UNCERTAIN"
    LIKELY_CLOSED = "LIKELY_CLOSED"
    CLOSED = "CLOSED"


class Review(BaseModel):
    source: str  # "google_places" | "google_maps_serp" | "web"
    author: Optional[str] = None
    rating: Optional[float] = None
    date: Optional[datetime] = None
    text: str = ""
    url: Optional[str] = None


class Place(BaseModel):
    place_id: str
    name: str
    address: str = ""
    business_status: str = "UNKNOWN"  # OPERATIONAL | CLOSED_TEMPORARILY | CLOSED_PERMANENTLY
    rating: Optional[float] = None
    user_ratings_total: Optional[int] = None
    lat: Optional[float] = None
    lng: Optional[float] = None


class Features(BaseModel):
    business_status: str = "UNKNOWN"
    total_reviews_fetched: int = 0
    distinct_sources: int = 0
    days_since_last_review: Optional[int] = None
    review_count_30d: int = 0
    review_count_90d: int = 0
    review_count_180d: int = 0
    review_count_365d: int = 0
    avg_rating_90d: Optional[float] = None
    avg_rating_all: Optional[float] = None
    sentiment_score_90d: Optional[float] = None
    closure_keyword_hits: int = 0
    recent_closure_keyword_hits: int = 0
    positive_experience_hits: int = 0
    news_closure_signal: bool = False
    candidate_confidence: float = 1.0
    low_evidence_flag: bool = False


class PlaceCandidate(BaseModel):
    """Lightweight Place projection returned by /resolve — no lat/lng."""

    place_id: str
    name: str
    address: str = ""
    business_status: str = "UNKNOWN"
    rating: Optional[float] = None
    user_ratings_total: Optional[int] = None


class ResolveResponse(BaseModel):
    query: str
    count: int
    candidates: list[PlaceCandidate]


class EvidenceItem(BaseModel):
    source: str
    url: Optional[str] = None
    date: Optional[str] = None  # YYYY-MM-DD string for display
    snippet: str
    signal: str  # "positive" | "negative" | "neutral" | "closure_hint"


class Prediction(BaseModel):
    restaurant: str
    city: str
    status: StatusLabel
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    last_review_date: Optional[str] = None
    review_volume_last_90d: int = 0
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    low_evidence: bool = False
    error: Optional[str] = None
