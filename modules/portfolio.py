"""
portfolio.py
============
Portfolio Builder helper.

Given a starting amount of money and the current candidate universe, this
module suggests a diversified set of holdings (mixing individual stocks
with ETFs, depending on the configured risk level) while respecting:

    - maximum position size per holding
    - maximum exposure per sector
    - a minimum number of holdings (to avoid over-concentration)

This produces SUGGESTIONS only. The user decides what (if anything) to buy.
"""

from __future__ import annotations

import pandas as pd

from modules.utils import safe_float

# Target % of the portfolio allocated to ETFs, by risk level
ETF_ALLOCATION_BY_RISK = {
    "low": 0.55,
    "medium": 0.35,
    "high": 0.15,
}


def build_portfolio(universe_df: pd.DataFrame, settings: dict, capital: float) -> dict:
    if universe_df is None or universe_df.empty:
        return {"holdings": [], "summary": {}, "warnings": ["No candidate universe available - run a market scan first."]}

    risk_cfg = settings.get("risk", {})
    markets_cfg = settings.get("markets", {})

    max_position_pct = safe_float(risk_cfg.get("max_position_size_pct"), 10.0) / 100.0
    max_sector_pct = safe_float(risk_cfg.get("max_sector_exposure_pct"), 25.0) / 100.0
    risk_level = settings.get("risk", {}).get("risk_level", "medium")

    eligible = universe_df[universe_df["recommendation"].isin(["STRONG CANDIDATE", "POSSIBLE CANDIDATE", "WATCH ONLY"])]
    eligible = eligible.sort_values("overall_score", ascending=False)

    etfs = eligible[eligible["source"].str.contains("Popular ETF", na=False)]
    stocks = eligible[~eligible["source"].str.contains("Popular ETF", na=False)]

    etf_target_pct = ETF_ALLOCATION_BY_RISK.get(risk_level, 0.35) if markets_cfg.get("include_etfs", True) else 0.0
    stock_target_pct = 1.0 - etf_target_pct

    holdings = []
    warnings = []
    sector_totals: dict[str, float] = {}

    # --- Allocate ETFs ---
    etf_picks = etfs.head(3)
    if not etf_picks.empty and etf_target_pct > 0:
        per_etf = min(etf_target_pct / len(etf_picks), max_position_pct)
        for _, row in etf_picks.iterrows():
            holdings.append(_make_holding(row, per_etf, capital, "Diversified ETF exposure for stability"))

    # --- Allocate stocks ---
    remaining_pct = 1.0 - sum(h["weight_pct"] / 100.0 for h in holdings)
    if not stocks.empty and remaining_pct > 0:
        # Aim for at least 5 stock holdings if available, to avoid concentration
        min_holdings = min(5, len(stocks))
        per_stock_target = remaining_pct / max(min_holdings, 1)

        for _, row in stocks.iterrows():
            if remaining_pct <= 0.001:
                break

            sector = row.get("sector") or "Unknown"
            weight = min(per_stock_target, max_position_pct, remaining_pct)

            sector_used = sector_totals.get(sector, 0.0)
            if sector_used + weight > max_sector_pct:
                weight = max(0.0, max_sector_pct - sector_used)

            if weight < 0.005:  # skip tiny/zero allocations
                continue

            reason = f"Ranked {row.get('recommendation')} ({row.get('overall_score')}/100) - {_top_reason(row)}"
            holdings.append(_make_holding(row, weight, capital, reason))

            sector_totals[sector] = sector_used + weight
            remaining_pct -= weight

    if not holdings:
        warnings.append("No suitable holdings could be found under the current settings and risk limits.")

    # --- Normalise weights to sum to 100% (in case we couldn't deploy all capital) ---
    total_weight = sum(h["weight_pct"] for h in holdings)
    cash_pct = max(0.0, 100.0 - total_weight)

    summary = {
        "capital": capital,
        "num_holdings": len(holdings),
        "etf_allocation_pct": round(sum(h["weight_pct"] for h in holdings if h["is_etf"]), 2),
        "stock_allocation_pct": round(sum(h["weight_pct"] for h in holdings if not h["is_etf"]), 2),
        "cash_pct": round(cash_pct, 2),
        "sector_breakdown": {k: round(v * 100, 2) for k, v in sector_totals.items()},
    }

    if cash_pct > 5:
        warnings.append(
            f"~{cash_pct:.1f}% of capital is unallocated because too few candidates passed "
            f"the position/sector limits. Consider widening your filters or running a new scan."
        )

    return {"holdings": holdings, "summary": summary, "warnings": warnings}


def _make_holding(row, weight: float, capital: float, reason: str) -> dict:
    price = safe_float(row.get("current_price"))
    alloc_value = capital * weight
    shares = (alloc_value / price) if price else 0.0

    return {
        "ticker": row.get("ticker"),
        "name": row.get("name"),
        "sector": row.get("sector") or "Unknown",
        "weight_pct": round(weight * 100, 2),
        "allocation_value": round(alloc_value, 2),
        "shares": round(shares, 4),
        "price": price,
        "is_etf": "Popular ETF" in str(row.get("source", "")),
        "reason": reason,
    }


def _top_reason(row) -> str:
    codes = row.get("reason_codes") or []
    positives = [c for c in codes if not c.startswith("WARNING")]
    return positives[0] if positives else "balanced overall profile"
