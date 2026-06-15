"""
data_loader.py
===============
All "talking to the outside world" lives here:

- Index constituent lists (S&P 500, Nasdaq 100, FTSE 100, FTSE 250) scraped
  from public Wikipedia tables.
- A small list of popular ETFs.
- Price history / fast info via yfinance.
- Everything is cached on disk (see utils.cache_get/cache_set) so we don't
  scrape or hit yfinance more than necessary, and every function fails
  gracefully (returns an empty list / None) if a request fails.

This module never places trades and never connects to a broker.
"""

from __future__ import annotations

import time
from typing import Optional

import pandas as pd
import requests
import yfinance as yf

from modules.utils import cache_get, cache_set

USER_AGENT = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; StockAssistant/1.0; "
        "personal research tool, not a scraper bot)"
    )
}

REQUEST_TIMEOUT = 10

# A small, fixed list of widely-used ETFs. This avoids scraping for ETF
# lists (which tend to be unreliable on free sources) while still giving
# the discovery engine a diversified set of candidates.
POPULAR_ETFS = [
    "SPY", "VOO", "QQQ", "VTI", "VEA", "VWO", "IWM", "DIA",
    "VUG", "VTV", "ARKK", "XLK", "XLF", "XLE", "XLV",
    "VUSA.L", "VWRL.L", "ISF.L", "VMID.L", "CSPX.L",
]


# ---------------------------------------------------------------------------
# Index constituents (scraped from Wikipedia, cached on disk)
# ---------------------------------------------------------------------------
def _read_wikipedia_table(url: str, match: str, ticker_col_candidates: list[str]) -> list[str]:
    """Fetch a Wikipedia page, find the table containing `match`, and pull
    out a ticker column. Returns [] on any failure."""
    try:
        resp = requests.get(url, headers=USER_AGENT, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        tables = pd.read_html(resp.text, match=match)
    except Exception:
        return []

    for table in tables:
        cols = [str(c) for c in table.columns]
        for cand in ticker_col_candidates:
            if cand in cols:
                tickers = table[cand].astype(str).str.strip().tolist()
                return [t for t in tickers if t and t.lower() != "nan"]
    return []


def get_sp500_constituents(ttl_hours: float = 24) -> list[str]:
    cached = cache_get("sp500", ttl_hours)
    if cached is not None:
        return cached

    tickers = _read_wikipedia_table(
        "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
        match="Symbol",
        ticker_col_candidates=["Symbol"],
    )
    # yfinance uses '-' instead of '.' for share classes (e.g. BRK.B -> BRK-B)
    tickers = [t.replace(".", "-") for t in tickers]

    if tickers:
        cache_set("sp500", tickers)
    return tickers


def get_nasdaq100_constituents(ttl_hours: float = 24) -> list[str]:
    cached = cache_get("nasdaq100", ttl_hours)
    if cached is not None:
        return cached

    tickers = _read_wikipedia_table(
        "https://en.wikipedia.org/wiki/Nasdaq-100",
        match="Ticker",
        ticker_col_candidates=["Ticker", "Symbol"],
    )
    tickers = [t.replace(".", "-") for t in tickers]

    if tickers:
        cache_set("nasdaq100", tickers)
    return tickers


def get_ftse100_constituents(ttl_hours: float = 24) -> list[str]:
    cached = cache_get("ftse100", ttl_hours)
    if cached is not None:
        return cached

    tickers = _read_wikipedia_table(
        "https://en.wikipedia.org/wiki/FTSE_100_Index",
        match="Ticker",
        ticker_col_candidates=["Ticker", "EPIC"],
    )
    # London Stock Exchange tickers need a .L suffix for yfinance
    tickers = [f"{t}.L" for t in tickers if t]

    if tickers:
        cache_set("ftse100", tickers)
    return tickers


def get_ftse250_constituents(ttl_hours: float = 24) -> list[str]:
    cached = cache_get("ftse250", ttl_hours)
    if cached is not None:
        return cached

    tickers = _read_wikipedia_table(
        "https://en.wikipedia.org/wiki/FTSE_250_Index",
        match="Ticker",
        ticker_col_candidates=["Ticker", "EPIC"],
    )
    tickers = [f"{t}.L" for t in tickers if t]

    if tickers:
        cache_set("ftse250", tickers)
    return tickers


def get_popular_etfs() -> list[str]:
    return list(POPULAR_ETFS)


# ---------------------------------------------------------------------------
# yfinance wrappers - price history & fast info
# ---------------------------------------------------------------------------
def get_price_history(ticker: str, period: str = "1y", interval: str = "1d") -> Optional[pd.DataFrame]:
    """Return OHLCV history for a ticker, or None if unavailable."""
    try:
        df = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=True)
        if df is None or df.empty:
            return None
        return df
    except Exception:
        return None


def get_fast_info(ticker: str) -> dict:
    """Return a small dict of fast-access fields (price, market cap, volume)."""
    try:
        t = yf.Ticker(ticker)
        fi = t.fast_info
        return {
            "last_price": getattr(fi, "last_price", None),
            "market_cap": getattr(fi, "market_cap", None),
            "currency": getattr(fi, "currency", None),
            "avg_10d_volume": getattr(fi, "ten_day_average_volume", None),
            "avg_3m_volume": getattr(fi, "three_month_average_volume", None),
            "year_high": getattr(fi, "year_high", None),
            "year_low": getattr(fi, "year_low", None),
        }
    except Exception:
        return {}


def get_info(ticker: str) -> dict:
    """Return the full yfinance `.info` dict, or {} on failure."""
    try:
        return yf.Ticker(ticker).info or {}
    except Exception:
        return {}


def get_multiple_price_history(tickers: list[str], period: str = "6mo", interval: str = "1d") -> dict[str, pd.DataFrame]:
    """Download history for many tickers at once (faster than one-by-one).
    Returns {ticker: DataFrame}. Tickers that fail are simply omitted."""
    if not tickers:
        return {}
    try:
        data = yf.download(
            tickers=tickers,
            period=period,
            interval=interval,
            group_by="ticker",
            auto_adjust=True,
            threads=True,
            progress=False,
        )
    except Exception:
        return {}

    result: dict[str, pd.DataFrame] = {}
    if isinstance(data.columns, pd.MultiIndex):
        for t in tickers:
            try:
                sub = data[t].dropna(how="all")
                if not sub.empty:
                    result[t] = sub
            except (KeyError, Exception):
                continue
    else:
        # Single ticker download returns a flat frame
        if not data.empty:
            result[tickers[0]] = data
    return result


def polite_sleep(seconds: float = 0.2) -> None:
    """Small delay to avoid hammering free data sources."""
    time.sleep(seconds)
