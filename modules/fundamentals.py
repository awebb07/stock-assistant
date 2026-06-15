"""
fundamentals.py
================
Extracts a clean, normalised set of fundamental + price-derived metrics for
a single ticker, using yfinance as the data source.

Every field is Optional - if yfinance doesn't provide it, we return None
and the scoring module handles the gap gracefully (it never crashes on
missing data, it just scores that component as "neutral" / lower
confidence).
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from modules.data_loader import get_info, get_price_history
from modules.utils import safe_float


def get_ticker_snapshot(ticker: str) -> dict:
    """Build a dictionary of fundamentals, price stats and metadata for a
    single ticker. Returns a dict that always has the same keys, with
    `None` for anything unavailable, plus a `data_quality` flag."""

    info = get_info(ticker)
    hist = get_price_history(ticker, period="1y", interval="1d")

    snapshot: dict = {
        "ticker": ticker,
        "name": info.get("longName") or info.get("shortName") or ticker,
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "market": "UK" if ticker.endswith(".L") else "US",
        "currency": info.get("currency"),
        "exchange": info.get("exchange"),
        "quote_type": info.get("quoteType"),

        # Price / liquidity
        "current_price": safe_float(info.get("currentPrice") or info.get("regularMarketPrice")),
        # ETFs report fund size as totalAssets rather than marketCap
        "market_cap": safe_float(info.get("marketCap")) or safe_float(info.get("totalAssets")),
        "avg_volume": safe_float(info.get("averageVolume")),

        # Valuation
        "pe_ratio": safe_float(info.get("trailingPE")),
        "forward_pe": safe_float(info.get("forwardPE")),
        "price_to_sales": safe_float(info.get("priceToSalesTrailing12Months")),
        "free_cash_flow": safe_float(info.get("freeCashflow")),

        # Growth
        "revenue_growth": safe_float(info.get("revenueGrowth")),
        "earnings_growth": safe_float(info.get("earningsGrowth")),
        "target_mean_price": safe_float(info.get("targetMeanPrice")),

        # Profitability
        "profit_margin": safe_float(info.get("profitMargins")),
        "return_on_equity": safe_float(info.get("returnOnEquity")),
        "operating_margin": safe_float(info.get("operatingMargins")),

        # Balance sheet
        "debt_to_equity": safe_float(info.get("debtToEquity")),
        "total_cash": safe_float(info.get("totalCash")),
        "current_ratio": safe_float(info.get("currentRatio")),

        # Dividend
        "dividend_yield": safe_float(info.get("dividendYield")),

        # Risk
        "beta": safe_float(info.get("beta")),
    }

    # --- Price-derived stats (momentum, volatility, drawdown) ---
    perf = compute_price_stats(hist)
    snapshot.update(perf)

    # --- Data quality flag ---
    required_for_quality = [
        snapshot["current_price"],
        snapshot["market_cap"],
        snapshot["avg_volume"],
    ]
    snapshot["data_quality"] = "ok" if all(v is not None for v in required_for_quality) else "incomplete"

    return snapshot


def compute_price_stats(hist: Optional[pd.DataFrame]) -> dict:
    """Compute momentum, moving averages, volatility, drawdown and RSI from
    a daily OHLCV DataFrame. Returns Nones if `hist` is missing/short."""

    out = {
        "perf_1m": None,
        "perf_3m": None,
        "perf_6m": None,
        "ma_50": None,
        "ma_200": None,
        "price_vs_ma50": None,
        "price_vs_ma200": None,
        "volatility_annualised": None,
        "max_drawdown_1y": None,
        "rsi_14": None,
        "is_near_6m_high": False,
        "unusual_volume": False,
        "atr_14": None,
        "atr_pct": None,
    }

    if hist is None or hist.empty or "Close" not in hist:
        return out

    close = hist["Close"].dropna()
    if close.empty:
        return out

    last_price = close.iloc[-1]

    def perf_over(days: int) -> Optional[float]:
        if len(close) <= days:
            return None
        past = close.iloc[-days - 1]
        if past == 0:
            return None
        return (last_price - past) / past * 100.0

    out["perf_1m"] = perf_over(21)
    out["perf_3m"] = perf_over(63)
    out["perf_6m"] = perf_over(126)

    if len(close) >= 50:
        ma50 = close.rolling(50).mean().iloc[-1]
        out["ma_50"] = float(ma50)
        out["price_vs_ma50"] = (last_price - ma50) / ma50 * 100.0 if ma50 else None

    if len(close) >= 200:
        ma200 = close.rolling(200).mean().iloc[-1]
        out["ma_200"] = float(ma200)
        out["price_vs_ma200"] = (last_price - ma200) / ma200 * 100.0 if ma200 else None

    # Annualised volatility from daily returns
    returns = close.pct_change().dropna()
    if len(returns) > 5:
        out["volatility_annualised"] = float(returns.std() * np.sqrt(252))

    # Max drawdown over the lookback window
    running_max = close.cummax()
    drawdown = (close - running_max) / running_max
    out["max_drawdown_1y"] = float(drawdown.min() * 100.0)

    # RSI (14-period)
    out["rsi_14"] = compute_rsi(close, period=14)

    # ATR (14-period) - used for entry/stop-loss bands
    if {"High", "Low", "Close"}.issubset(hist.columns) and len(hist) > 15:
        high = hist["High"]
        low = hist["Low"]
        prev_close = hist["Close"].shift(1)
        tr = pd.concat([
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ], axis=1).max(axis=1)
        atr = tr.rolling(14).mean().iloc[-1]
        if atr and atr == atr:  # not NaN
            out["atr_14"] = float(atr)
            out["atr_pct"] = float(atr / last_price * 100.0) if last_price else None

    # Near 6-month high (within 3%)
    lookback = close.tail(126)
    if not lookback.empty:
        six_month_high = lookback.max()
        if six_month_high:
            out["is_near_6m_high"] = bool(last_price >= six_month_high * 0.97)

    # Unusual volume: today's volume vs 3-month average
    if "Volume" in hist and len(hist) > 20:
        vol = hist["Volume"].dropna()
        if len(vol) > 20:
            recent_avg = vol.tail(63).mean()
            today_vol = vol.iloc[-1]
            if recent_avg and today_vol > recent_avg * 2:
                out["unusual_volume"] = True

    return out


def compute_rsi(close: pd.Series, period: int = 14) -> Optional[float]:
    if len(close) < period + 1:
        return None
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()

    last_avg_gain = avg_gain.iloc[-1]
    last_avg_loss = avg_loss.iloc[-1]

    if last_avg_loss == 0:
        return 100.0
    if last_avg_gain is None or last_avg_loss is None:
        return None

    rs = last_avg_gain / last_avg_loss
    rsi = 100 - (100 / (1 + rs))
    return float(rsi)
