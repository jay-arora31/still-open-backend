from __future__ import annotations

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

_analyzer = SentimentIntensityAnalyzer()


def score_sentiment(text: str) -> float:
    """Return VADER compound sentiment score in [-1, 1]."""
    if not text or not text.strip():
        return 0.0
    return _analyzer.polarity_scores(text)["compound"]
