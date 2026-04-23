from __future__ import annotations

CLOSURE_PHRASES = [
    "permanently closed",
    "shut down",
    "out of business",
    "closed down",
    "no longer open",
    "went out of business",
    "closed for good",
    "has closed",
    "is closed",
    "closed its doors",
    "going out of business",
    "not open anymore",
]

POSITIVE_RECENT_PHRASES = [
    "just visited",
    "ate here today",
    "went last week",
    "had dinner yesterday",
    "visited yesterday",
    "just ate",
    "came here last",
    "was here last",
    "went here today",
    "lunch here today",
    "dinner here today",
]


def count_phrase_hits(text: str, phrases: list[str]) -> int:
    """Count how many phrases appear in the text (case-insensitive)."""
    text_lower = text.lower()
    return sum(1 for phrase in phrases if phrase in text_lower)
