"""
strategies.py
==============
Simple, explainable strategy definitions used by the backtester.

Each strategy is a function:

    select(date, price_history, pool, fundamentals_snapshot) -> dict[ticker -> weight]

`price_history` is a dict {ticker: DataFrame} containing data UP TO (and
including) `date` only - this is how we avoid lookahead bias for the
price-based strategies (momentum, defensive ETF).

For the fundamentals-based strategies (quality, value, growth-at-a-
reasonable-price/GARP), we use a SNAPSHOT of CURRENT fundamentals to choose
the pool of eligible tickers once at the start of the backtest. This is a
known simplification (free data sources don't provide easy historical
fundamentals) and is clearly documented in the README / limitations
section. Within the backtest period, these strategies hold an equal-weight
basket of that pool and rebalance back to equal weight periodically -
no further use of "future" fundamentals data occurs.

Available strategies:
    - "momentum"            : top-N by trailing 3-month return, equal weight
    - "value"                : equal weight across tickers with the lowest P/E
    - "quality"               : equal weight across tickers with strong ROE & low debt
    - "garp"                  : equal weight across tickers with good growth at a reasonable P/E
    - "defensive_etf"         : equal weight across a small basket of defensive ETFs
"""

from __future__ import annotations

import pandas as pd

DEFENSIVE_ETFS = ["VOO", "VTV", "VYM", "VUSA.L"]


def momentum_selection(date, price_history: dict[str, pd.DataFrame], pool: list[str], fundamentals: dict, top_n: int = 5) -> dict[str, float]:
    scores = {}
    for ticker in pool:
        df = price_history.get(ticker)
        if df is None or df.empty:
            continue
        closes = df["Close"].dropna()
        closes = closes[closes.index <= date]
        if len(closes) < 65:
            continue
        ret_3m = (closes.iloc[-1] / closes.iloc[-63]) - 1.0
        scores[ticker] = ret_3m

    if not scores:
        return {}

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top = [t for t, _ in ranked[:top_n] if scores[t] > 0]  # only positive momentum
    if not top:
        return {}

    weight = 1.0 / len(top)
    return {t: weight for t in top}


def static_pool_equal_weight(date, price_history: dict[str, pd.DataFrame], pool: list[str], fundamentals: dict) -> dict[str, float]:
    """Used by value / quality / GARP - the pool was already filtered by
    fundamentals before the backtest started. Just equal-weight whatever
    of the pool has price data on `date`."""
    available = []
    for ticker in pool:
        df = price_history.get(ticker)
        if df is None or df.empty:
            continue
        closes = df["Close"].dropna()
        closes = closes[closes.index <= date]
        if not closes.empty:
            available.append(ticker)

    if not available:
        return {}
    weight = 1.0 / len(available)
    return {t: weight for t in available}


SELECTION_FUNCTIONS = {
    "momentum": momentum_selection,
    "value": static_pool_equal_weight,
    "quality": static_pool_equal_weight,
    "garp": static_pool_equal_weight,
    "defensive_etf": static_pool_equal_weight,
}


def filter_pool_by_fundamentals(strategy: str, snapshots: dict[str, dict]) -> list[str]:
    """Given {ticker: snapshot_dict}, return the list of tickers eligible
    for the given fundamentals-based strategy. Used once at backtest setup."""

    if strategy == "defensive_etf":
        return [t for t in DEFENSIVE_ETFS if t in snapshots]

    if strategy == "value":
        candidates = []
        for ticker, snap in snapshots.items():
            pe = snap.get("pe_ratio")
            if pe is not None and 0 < pe <= 18:
                candidates.append((ticker, pe))
        candidates.sort(key=lambda kv: kv[1])
        return [t for t, _ in candidates[:10]]

    if strategy == "quality":
        candidates = []
        for ticker, snap in snapshots.items():
            roe = snap.get("return_on_equity")
            dte = snap.get("debt_to_equity")
            if roe is not None and roe >= 0.15 and (dte is None or dte <= 150):
                candidates.append((ticker, roe))
        candidates.sort(key=lambda kv: kv[1], reverse=True)
        return [t for t, _ in candidates[:10]]

    if strategy == "garp":
        candidates = []
        for ticker, snap in snapshots.items():
            pe = snap.get("pe_ratio")
            growth = snap.get("earnings_growth")
            if pe is not None and growth is not None and pe > 0 and growth > 0:
                peg = pe / (growth * 100.0)
                if 0 < peg <= 1.5:
                    candidates.append((ticker, peg))
        candidates.sort(key=lambda kv: kv[1])
        return [t for t, _ in candidates[:10]]

    if strategy == "momentum":
        return list(snapshots.keys())

    return list(snapshots.keys())


STRATEGY_DESCRIPTIONS = {
    "momentum": "Each month, holds the top stocks (by trailing 3-month return) "
                 "from the pool that currently have positive momentum, equal-weighted.",
    "value": "Holds an equal-weight basket of the 10 cheapest stocks in the pool "
              "by trailing P/E ratio (selected once, using current fundamentals).",
    "quality": "Holds an equal-weight basket of up to 10 stocks with strong "
                "return on equity (>=15%) and manageable debt levels.",
    "garp": "Holds an equal-weight basket of up to 10 stocks with positive earnings "
             "growth and a PEG ratio (P/E divided by growth %) of 1.5 or below.",
    "defensive_etf": "Holds an equal-weight basket of a small set of broad, "
                       "lower-volatility ETFs - a simple defensive benchmark strategy.",
}
