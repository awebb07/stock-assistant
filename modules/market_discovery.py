"""
market_discovery.py
====================
The "Market Discovery Engine".

Responsibilities:
    1. Build a raw candidate universe from free/public sources
       (S&P 500, Nasdaq 100, FTSE 100, FTSE 250, popular ETFs, personal
       watchlist).
    2. Tag each ticker with WHERE it came from.
    3. Fetch a snapshot (fundamentals + price stats) for each candidate,
       with on-disk caching so repeated runs are fast.
    4. Apply quality/liquidity/risk filters, recording WHY tickers were
       excluded.
    5. Score and rank the survivors (via scoring.py).
    6. Tag extra discovery signals: unusual volume, near 6-month highs,
       strong momentum, sector strength.
    7. Persist the resulting universe + exclusions to SQLite so other pages
       can read it without re-scanning.

Nothing here places trades.
"""

from __future__ import annotations

import random
import time
from typing import Optional

import pandas as pd
import streamlit as st

from modules.data_loader import (
    get_ftse100_constituents,
    get_ftse250_constituents,
    get_nasdaq100_constituents,
    get_popular_etfs,
    get_sp500_constituents,
    polite_sleep,
)
from modules.fundamentals import get_ticker_snapshot
from modules.scoring import compute_overall_score, get_market_condition
from modules.sentiment import get_news_sentiment
from modules.utils import (
    cache_age_hours,
    cache_get,
    cache_set,
    get_db_connection,
    get_watchlist,
)

SNAPSHOT_TTL_HOURS = 6


# ---------------------------------------------------------------------------
# Step 1: Raw universe gathering
# ---------------------------------------------------------------------------
def get_raw_universe(settings: dict, force_refresh: bool = False) -> dict[str, set[str]]:
    """Return {ticker: {source_names}} for every ticker the discovery
    engine is configured to consider."""

    discovery_cfg = settings.get("discovery", {})
    sources_cfg = discovery_cfg.get("sources", {})
    ttl = 0 if force_refresh else discovery_cfg.get("cache_ttl_hours", 24)

    universe: dict[str, set[str]] = {}

    def add(tickers: list[str], source: str):
        for t in tickers:
            if not t:
                continue
            universe.setdefault(t.upper(), set()).add(source)

    if sources_cfg.get("sp500", True) and settings.get("markets", {}).get("include_us", True):
        add(get_sp500_constituents(ttl), "S&P 500")

    if sources_cfg.get("nasdaq100", True) and settings.get("markets", {}).get("include_us", True):
        add(get_nasdaq100_constituents(ttl), "Nasdaq 100")

    if sources_cfg.get("ftse100", True) and settings.get("markets", {}).get("include_uk", True):
        add(get_ftse100_constituents(ttl), "FTSE 100")

    if sources_cfg.get("ftse250", False) and settings.get("markets", {}).get("include_uk", True):
        add(get_ftse250_constituents(ttl), "FTSE 250")

    if sources_cfg.get("popular_etfs", True) and settings.get("markets", {}).get("include_etfs", True):
        add(get_popular_etfs(), "Popular ETF")

    if sources_cfg.get("watchlist", True):
        add(get_watchlist(), "Personal Watchlist")

    return universe


# ---------------------------------------------------------------------------
# Step 2: Cached per-ticker snapshot
# ---------------------------------------------------------------------------
def get_cached_snapshot(ticker: str, ttl_hours: float = SNAPSHOT_TTL_HOURS, force_refresh: bool = False) -> dict:
    cache_name = f"snapshot_{ticker.replace('.', '_').replace('-', '_')}"
    if not force_refresh:
        cached = cache_get(cache_name, ttl_hours)
        if cached is not None:
            return cached

    snap = get_ticker_snapshot(ticker)
    cache_set(cache_name, snap)
    return snap


# ---------------------------------------------------------------------------
# Step 3: Filters
# ---------------------------------------------------------------------------
def apply_filters(snap: dict, settings: dict) -> tuple[bool, list[str]]:
    """Return (passed, reasons). `reasons` is non-empty only when the
    ticker was filtered OUT."""

    markets_cfg = settings.get("markets", {})
    reasons = []

    price = snap.get("current_price")
    market_cap = snap.get("market_cap")
    avg_volume = snap.get("avg_volume")

    # --- Missing critical data ---
    if price is None or market_cap is None or avg_volume is None:
        reasons.append("Missing critical price/volume/market-cap data")
        return False, reasons

    # --- Penny stocks ---
    if markets_cfg.get("exclude_penny_stocks", True):
        threshold = markets_cfg.get("penny_stock_price_threshold", 1.0)
        if price < threshold:
            reasons.append(f"Penny stock (price below {threshold})")

    # --- Liquidity ---
    min_vol = markets_cfg.get("min_avg_volume", 200000)
    if avg_volume < min_vol:
        reasons.append(f"Low liquidity (avg volume {avg_volume:,.0f} < {min_vol:,.0f})")

    is_etf = snap.get("quote_type") == "ETF"

    # --- Market cap / fund size ---
    min_cap = markets_cfg.get("min_market_cap", 1_000_000_000)
    if market_cap < min_cap:
        reasons.append(f"Market cap/fund size below minimum ({market_cap:,.0f} < {min_cap:,.0f})")

    # --- Large/mid cap only (does not apply to ETFs) ---
    if not is_etf:
        if markets_cfg.get("large_caps_only", False) and market_cap < 10_000_000_000:
            reasons.append("Not a large-cap stock (large caps only is enabled)")
        elif not markets_cfg.get("include_mid_caps", True) and 2_000_000_000 <= market_cap < 10_000_000_000:
            reasons.append("Mid-cap stocks excluded by settings")

    # --- Excessive volatility ---
    if markets_cfg.get("exclude_high_volatility", False):
        vol = snap.get("volatility_annualised")
        max_vol = markets_cfg.get("max_annualised_volatility", 0.80)
        if vol is not None and vol > max_vol:
            reasons.append(f"Excessive volatility ({vol:.0%} > {max_vol:.0%})")

    return (len(reasons) == 0), reasons


# ---------------------------------------------------------------------------
# Step 4: Full market scan
# ---------------------------------------------------------------------------
def run_market_scan(settings: dict, force_refresh: bool = False, progress_callback=None) -> dict:
    """Run the full discovery pipeline and persist results to SQLite.

    Returns a dict with:
        universe_df    - DataFrame of all candidates that passed filters, scored & ranked
        excluded_df    - DataFrame of excluded tickers + reasons + source
        market_condition - dict from scoring.get_market_condition
        counts         - summary counts for the Discovery page
    """

    discovery_cfg = settings.get("discovery", {})
    max_candidates = discovery_cfg.get("max_candidates_per_run", 60)

    raw_universe = get_raw_universe(settings, force_refresh=force_refresh)
    all_tickers = list(raw_universe.keys())

    # Cap how many we fetch full snapshots for, to keep runtime reasonable.
    # We shuffle deterministically-ish so different sources get a fair shot,
    # but prioritise the personal watchlist (always include it).
    watchlist_tickers = [t for t in all_tickers if "Personal Watchlist" in raw_universe[t]]
    other_tickers = [t for t in all_tickers if "Personal Watchlist" not in raw_universe[t]]

    random.Random(42).shuffle(other_tickers)
    scan_limit = max(max_candidates * 3, 90)
    tickers_to_scan = watchlist_tickers + other_tickers
    tickers_to_scan = tickers_to_scan[:scan_limit]

    market_condition = get_market_condition(settings.get("general", {}).get("benchmark", "^GSPC"))

    weights = settings.get("scoring", {}).get("weights", {})

    passed_rows = []
    excluded_rows = []

    total = len(tickers_to_scan)
    for i, ticker in enumerate(tickers_to_scan):
        if progress_callback:
            progress_callback(i + 1, total, ticker)

        try:
            snap = get_cached_snapshot(ticker, force_refresh=force_refresh)
        except Exception:
            excluded_rows.append({
                "ticker": ticker,
                "source": ", ".join(sorted(raw_universe[ticker])),
                "reason": "Failed to fetch data",
            })
            continue

        if not snap or snap.get("current_price") is None:
            excluded_rows.append({
                "ticker": ticker,
                "source": ", ".join(sorted(raw_universe[ticker])),
                "reason": "No data returned (request failed or invalid ticker)",
            })
            continue

        ok, reasons = apply_filters(snap, settings)
        if not ok:
            excluded_rows.append({
                "ticker": ticker,
                "source": ", ".join(sorted(raw_universe[ticker])),
                "reason": "; ".join(reasons),
            })
            continue

        sentiment = None
        try:
            sentiment = get_news_sentiment(ticker)
        except Exception:
            sentiment = None

        scores = compute_overall_score(snap, market_condition, sentiment, weights)

        row = {**snap, **scores}
        row["source"] = ", ".join(sorted(raw_universe[ticker]))
        passed_rows.append(row)

        # Be polite to free data providers
        if not force_refresh and cache_age_hours(f"snapshot_{ticker.replace('.', '_').replace('-', '_')}") is not None:
            continue  # was cached, no need to sleep
        polite_sleep(0.05)

    universe_df = pd.DataFrame(passed_rows)
    if not universe_df.empty:
        universe_df = universe_df.sort_values("overall_score", ascending=False).reset_index(drop=True)
        if len(universe_df) > max_candidates:
            # Tickers that fall outside the candidate cap are recorded as excluded
            overflow = universe_df.iloc[max_candidates:]
            for _, r in overflow.iterrows():
                excluded_rows.append({
                    "ticker": r["ticker"],
                    "source": r["source"],
                    "reason": "Outside candidate cap (lower-ranked than max_candidates_per_run)",
                })
            universe_df = universe_df.iloc[:max_candidates].reset_index(drop=True)

    excluded_df = pd.DataFrame(excluded_rows)

    counts = _build_counts(raw_universe, universe_df, excluded_df)

    _persist_results(universe_df, excluded_df)

    return {
        "universe_df": universe_df,
        "excluded_df": excluded_df,
        "market_condition": market_condition,
        "counts": counts,
        "raw_universe_size": len(all_tickers),
        "scanned_count": total,
    }


def _build_counts(raw_universe: dict, universe_df: pd.DataFrame, excluded_df: pd.DataFrame) -> dict:
    counts = {
        "total_discovered": len(raw_universe),
        "us_count": 0,
        "uk_count": 0,
        "etf_count": 0,
        "removed_low_liquidity": 0,
        "removed_missing_data": 0,
        "removed_excessive_risk": 0,
        "candidates_final": len(universe_df),
    }

    if not universe_df.empty:
        for _, row in universe_df.iterrows():
            if "Popular ETF" in str(row.get("source", "")):
                counts["etf_count"] += 1
            elif row.get("market") == "UK":
                counts["uk_count"] += 1
            else:
                counts["us_count"] += 1

    if not excluded_df.empty:
        for _, row in excluded_df.iterrows():
            reason = str(row.get("reason", "")).lower()
            if "liquidity" in reason:
                counts["removed_low_liquidity"] += 1
            if "missing" in reason or "no data" in reason or "failed" in reason:
                counts["removed_missing_data"] += 1
            if "volatility" in reason or "risk" in reason:
                counts["removed_excessive_risk"] += 1

    return counts


def _persist_results(universe_df: pd.DataFrame, excluded_df: pd.DataFrame) -> None:
    conn = get_db_connection()
    now = time.strftime("%Y-%m-%d %H:%M:%S")

    conn.execute("DELETE FROM candidate_universe")
    conn.execute("DELETE FROM excluded_tickers")

    if not universe_df.empty:
        for _, row in universe_df.iterrows():
            conn.execute(
                """
                INSERT OR REPLACE INTO candidate_universe
                    (ticker, name, market, sector, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    row.get("ticker"),
                    row.get("name"),
                    row.get("market"),
                    row.get("sector"),
                    row.get("source"),
                    now,
                ),
            )

    if not excluded_df.empty:
        for _, row in excluded_df.iterrows():
            conn.execute(
                "INSERT INTO excluded_tickers (ticker, reason, updated_at) VALUES (?, ?, ?)",
                (row.get("ticker"), row.get("reason"), now),
            )

    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Convenience: get last scan results from cache without re-scanning
# ---------------------------------------------------------------------------
def get_last_scan_age_hours() -> Optional[float]:
    return cache_age_hours("last_scan_marker")


def mark_scan_complete() -> None:
    cache_set("last_scan_marker", {"ts": time.time()})


# ---------------------------------------------------------------------------
# Streamlit session helper: run the scan once per session (or on demand)
# ---------------------------------------------------------------------------
def get_or_run_scan(settings: dict, force_refresh: bool = False) -> dict:
    """Return cached scan results from `st.session_state`, running a new
    scan if none exists yet or `force_refresh` is True."""

    if not force_refresh and "scan_result" in st.session_state:
        return st.session_state["scan_result"]

    progress_bar = st.progress(0.0, text="Starting market scan...")

    def _progress(done, total, ticker):
        progress_bar.progress(done / total, text=f"Scanning {ticker} ({done}/{total})...")

    with st.spinner("Scanning the market - this can take a minute the first time..."):
        result = run_market_scan(settings, force_refresh=force_refresh, progress_callback=_progress)

    progress_bar.empty()
    st.session_state["scan_result"] = result
    mark_scan_complete()
    return result
