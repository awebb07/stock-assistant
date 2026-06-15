"""
risk.py
=======
Risk Dashboard calculations: concentration risk, sector exposure,
volatility, drawdown and a set of plain-English warnings based on the
user's configured risk limits.

This module reads the user's manually-entered portfolio holdings
(portfolio_holdings table) plus live prices/fundamentals, and the current
market condition (from scoring.get_market_condition).
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from modules.fundamentals import get_ticker_snapshot
from modules.scoring import get_market_condition
from modules.utils import get_db_connection, safe_float


def get_portfolio_holdings() -> list[dict]:
    conn = get_db_connection()
    rows = conn.execute("SELECT ticker, shares, avg_cost FROM portfolio_holdings").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def set_portfolio_holdings(holdings: list[dict]) -> None:
    """Replace the stored holdings with the given list of
    {ticker, shares, avg_cost} dicts."""
    conn = get_db_connection()
    conn.execute("DELETE FROM portfolio_holdings")
    for h in holdings:
        ticker = str(h.get("ticker", "")).strip().upper()
        if not ticker:
            continue
        shares = safe_float(h.get("shares"), 0.0)
        avg_cost = safe_float(h.get("avg_cost"), 0.0)
        if shares and shares > 0:
            conn.execute(
                "INSERT OR REPLACE INTO portfolio_holdings (ticker, shares, avg_cost) VALUES (?, ?, ?)",
                (ticker, shares, avg_cost),
            )
    conn.commit()
    conn.close()


def build_risk_report(settings: dict) -> dict:
    """Build the full risk dashboard report."""

    holdings = get_portfolio_holdings()
    risk_cfg = settings.get("risk", {})

    if not holdings:
        return {
            "has_holdings": False,
            "market_condition": get_market_condition(settings.get("general", {}).get("benchmark", "^GSPC")),
            "warnings": ["No portfolio holdings recorded yet. Add some on the Risk Dashboard page to see your exposure."],
            "rows": [],
            "summary": {},
        }

    rows = []
    total_value = 0.0
    for h in holdings:
        snap = get_ticker_snapshot(h["ticker"])
        price = snap.get("current_price") or h["avg_cost"]
        value = price * h["shares"]
        total_value += value
        rows.append({
            "ticker": h["ticker"],
            "name": snap.get("name", h["ticker"]),
            "sector": snap.get("sector") or "Unknown",
            "shares": h["shares"],
            "avg_cost": h["avg_cost"],
            "current_price": price,
            "value": value,
            "pnl_pct": ((price - h["avg_cost"]) / h["avg_cost"] * 100.0) if h["avg_cost"] else None,
            "volatility": snap.get("volatility_annualised"),
            "max_drawdown_1y": snap.get("max_drawdown_1y"),
            "beta": snap.get("beta"),
        })

    for r in rows:
        r["weight_pct"] = (r["value"] / total_value * 100.0) if total_value else 0.0

    df = pd.DataFrame(rows)

    sector_exposure = df.groupby("sector")["weight_pct"].sum().sort_values(ascending=False)

    max_position_pct = safe_float(risk_cfg.get("max_position_size_pct"), 10.0)
    max_sector_pct = safe_float(risk_cfg.get("max_sector_exposure_pct"), 25.0)

    warnings = []

    # Concentration risk - single position
    for r in rows:
        if r["weight_pct"] > max_position_pct:
            warnings.append(
                f"{r['ticker']} is {r['weight_pct']:.1f}% of the portfolio, "
                f"above your maximum position size rule of {max_position_pct:.1f}%."
            )

    # Sector exposure
    for sector, pct in sector_exposure.items():
        if pct > max_sector_pct:
            warnings.append(
                f"Sector '{sector}' is {pct:.1f}% of the portfolio, "
                f"above your maximum sector exposure rule of {max_sector_pct:.1f}%."
            )

    # Portfolio-level volatility (weighted average of holding volatilities)
    vol_values = [(r["weight_pct"] / 100.0, r["volatility"]) for r in rows if r["volatility"] is not None]
    portfolio_volatility = sum(w * v for w, v in vol_values) if vol_values else None

    if portfolio_volatility is not None and portfolio_volatility > 0.35:
        warnings.append(
            f"Estimated portfolio volatility is {portfolio_volatility:.0%} (annualised), "
            f"which is relatively high. Consider adding lower-volatility holdings or ETFs."
        )

    # Market trend warning
    market_condition = get_market_condition(settings.get("general", {}).get("benchmark", "^GSPC"))
    if market_condition.get("label") == "Bearish":
        warnings.append(
            "The broad market trend is currently bearish. New buy ideas should be sized "
            "more conservatively, and existing positions reviewed for stop-loss discipline."
        )

    # Aggressiveness check
    high_vol_weight = sum(r["weight_pct"] for r in rows if r["volatility"] is not None and r["volatility"] > 0.5)
    if high_vol_weight > 30:
        warnings.append(
            f"{high_vol_weight:.1f}% of the portfolio is in higher-volatility holdings "
            f"(>50% annualised volatility). This portfolio may be more aggressive than intended."
        )

    if not warnings:
        warnings.append("No risk limit breaches detected based on current settings.")

    summary = {
        "total_value": round(total_value, 2),
        "num_holdings": len(rows),
        "portfolio_volatility": portfolio_volatility,
        "largest_position_pct": max((r["weight_pct"] for r in rows), default=0.0),
        "largest_sector": sector_exposure.index[0] if not sector_exposure.empty else None,
        "largest_sector_pct": float(sector_exposure.iloc[0]) if not sector_exposure.empty else 0.0,
    }

    return {
        "has_holdings": True,
        "market_condition": market_condition,
        "rows": rows,
        "sector_exposure": sector_exposure,
        "warnings": warnings,
        "summary": summary,
    }
