"""
sentiment.py
============
Very simple, free news-sentiment helper.

This is intentionally lightweight: it pulls recent headlines for a ticker
from Yahoo Finance's public RSS feed and scores them with a small keyword
list. This is NOT a sophisticated NLP model - it's a rough signal that
contributes a small weight to the overall score, and the platform works
perfectly well if this returns nothing (sentiment score becomes neutral).

If feedparser or the network request fails for any reason, this module
returns a neutral result rather than raising.
"""

from __future__ import annotations

import re

import feedparser

from modules.utils import cache_get, cache_set

POSITIVE_WORDS = [
    "beats", "beat", "surge", "soars", "upgrade", "upgraded", "growth",
    "record", "strong", "outperform", "raises", "raised", "rally",
    "profit", "gain", "gains", "bullish", "buy rating", "expands",
    "wins", "win", "exceeds", "boost", "boosts", "higher",
]

NEGATIVE_WORDS = [
    "miss", "misses", "downgrade", "downgraded", "plunge", "plunges",
    "falls", "fall", "cuts", "cut", "warns", "warning", "lawsuit",
    "investigation", "loss", "losses", "bearish", "sell rating",
    "weak", "decline", "declines", "recall", "layoffs", "lower",
    "probe", "fraud", "delay", "delays",
]


def get_news_sentiment(ticker: str, ttl_hours: float = 6) -> dict:
    """Return {'score': -1..1, 'headline_count': int, 'sample_headlines': [...]}.

    score > 0 -> net positive recent news tone
    score < 0 -> net negative
    score == 0 -> neutral / no data
    """
    cache_name = f"sentiment_{ticker.replace('.', '_')}"
    cached = cache_get(cache_name, ttl_hours)
    if cached is not None:
        return cached

    result = {"score": 0.0, "headline_count": 0, "sample_headlines": []}

    try:
        url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
        feed = feedparser.parse(url)
        entries = feed.entries[:10] if feed and feed.entries else []
    except Exception:
        entries = []

    if not entries:
        cache_set(cache_name, result)
        return result

    pos, neg = 0, 0
    headlines = []
    for entry in entries:
        title = getattr(entry, "title", "") or ""
        headlines.append(title)
        lowered = title.lower()
        pos += sum(1 for w in POSITIVE_WORDS if re.search(rf"\b{re.escape(w)}\b", lowered))
        neg += sum(1 for w in NEGATIVE_WORDS if re.search(rf"\b{re.escape(w)}\b", lowered))

    total = pos + neg
    score = 0.0 if total == 0 else (pos - neg) / total

    result = {
        "score": round(float(score), 3),
        "headline_count": len(entries),
        "sample_headlines": headlines[:5],
    }
    cache_set(cache_name, result)
    return result
