"""
trade_plan.py
=============
Turns a scored ticker into a concrete, transparent set of INSTRUCTIONS for
a human investor to consider:

    - action: buy now / wait for pullback / watch / avoid
    - entry zone
    - stop-loss
    - take-profit / review level
    - position size (in shares/units AND money)
    - maximum amount to risk
    - risk/reward ratio
    - time horizon
    - invalidation condition
    - when to re-check

This module NEVER places an order. It only produces numbers and text for
the dashboard. All position sizing is based on the user's configured
capital and risk settings (Settings page).
"""

from __future__ import annotations

from typing import Optional

from modules.utils import safe_float


def build_trade_plan(snap: dict, scores: dict, settings: dict) -> dict:
    """Build the full trade plan dict for one ticker."""

    risk_cfg = settings.get("risk", {})
    capital = safe_float(settings.get("capital", {}).get("starting_capital"), 10000.0)

    price = snap.get("current_price")
    atr = snap.get("atr_14")
    ma50 = snap.get("ma_50")
    rsi = snap.get("rsi_14")
    recommendation = scores.get("recommendation", "AVOID")

    plan: dict = {
        "action": "avoid",
        "entry_zone": None,
        "stop_loss": None,
        "take_profit": None,
        "review_level": None,
        "position_size_shares": None,
        "position_size_value": None,
        "max_risk_amount": None,
        "risk_reward_ratio": None,
        "time_horizon": "n/a",
        "invalidation": "n/a",
        "review_trigger": "n/a",
        "notes": [],
    }

    if price is None:
        plan["notes"].append("No current price available - cannot build a trade plan.")
        return plan

    # --- ATR fallback if missing: use ~2% of price as a rough proxy ---
    if atr is None or atr <= 0:
        atr = price * 0.02
        plan["notes"].append("ATR unavailable - used 2% of price as a rough volatility proxy.")

    stop_multiple = safe_float(risk_cfg.get("stop_loss_atr_multiple"), 2.0)
    rr_multiple = safe_float(risk_cfg.get("take_profit_rr_multiple"), 2.5)
    max_risk_pct = safe_float(risk_cfg.get("max_risk_per_trade_pct"), 1.0)
    max_position_pct = safe_float(risk_cfg.get("max_position_size_pct"), 10.0)

    # --- Determine action ---
    if recommendation == "AVOID":
        plan["action"] = "avoid"
    elif recommendation == "WATCH ONLY":
        plan["action"] = "watch"
    else:
        # STRONG / POSSIBLE candidate
        if rsi is not None and rsi >= 70:
            plan["action"] = "wait for pullback"
        else:
            plan["action"] = "buy now"

    # --- Entry zone ---
    if plan["action"] == "buy now":
        entry_low = round(price * 0.99, 2)
        entry_high = round(price * 1.01, 2)
        plan["entry_zone"] = (entry_low, entry_high)
        entry_ref = price
    elif plan["action"] == "wait for pullback":
        pullback_target = ma50 if ma50 else price * 0.96
        entry_low = round(min(pullback_target, price) * 0.99, 2)
        entry_high = round(min(pullback_target, price) * 1.01, 2)
        plan["entry_zone"] = (entry_low, entry_high)
        entry_ref = (entry_low + entry_high) / 2
        plan["notes"].append("RSI suggests the stock is short-term overbought - consider waiting for a dip toward its 50-day average.")
    else:
        entry_ref = price
        plan["entry_zone"] = None

    # --- Stop-loss & take-profit (always shown for reference, even on 'watch') ---
    stop_loss = round(entry_ref - atr * stop_multiple, 2)
    risk_per_share = entry_ref - stop_loss
    if risk_per_share <= 0:
        risk_per_share = entry_ref * 0.02
        stop_loss = round(entry_ref - risk_per_share, 2)

    take_profit = round(entry_ref + risk_per_share * rr_multiple, 2)

    plan["stop_loss"] = stop_loss
    plan["take_profit"] = take_profit
    plan["review_level"] = take_profit
    plan["risk_reward_ratio"] = round(rr_multiple, 2)

    # --- Position sizing (based on risk, capped by max position size) ---
    max_risk_amount = capital * (max_risk_pct / 100.0)
    plan["max_risk_amount"] = round(max_risk_amount, 2)

    if risk_per_share > 0:
        shares_by_risk = max_risk_amount / risk_per_share
    else:
        shares_by_risk = 0

    max_position_value = capital * (max_position_pct / 100.0)
    shares_by_position_cap = max_position_value / entry_ref if entry_ref else 0

    shares = min(shares_by_risk, shares_by_position_cap)
    shares = max(0.0, shares)

    plan["position_size_shares"] = round(shares, 4)
    plan["position_size_value"] = round(shares * entry_ref, 2)

    if shares_by_risk > shares_by_position_cap:
        plan["notes"].append(
            f"Position size capped by the maximum position size rule "
            f"({max_position_pct:.1f}% of portfolio), not just the risk rule."
        )

    # --- Time horizon ---
    momentum_score = scores.get("momentum_score")
    growth_score = scores.get("growth_score")
    valuation_score = scores.get("valuation_score")

    if momentum_score is not None and momentum_score >= 75 and (
        valuation_score is None or valuation_score < 55
    ):
        plan["time_horizon"] = "short-term (weeks)"
    elif growth_score is not None and growth_score >= 65:
        plan["time_horizon"] = "medium-term (months)"
    else:
        plan["time_horizon"] = "long-term (6+ months)"

    # --- Invalidation condition ---
    invalidation_parts = [f"price closes below {stop_loss:,.2f}"]
    if ma50:
        invalidation_parts.append(f"price sustains below its 50-day moving average ({ma50:,.2f})")
    if scores.get("market_condition_score") is not None:
        invalidation_parts.append("the broad market trend turns sharply bearish")
    plan["invalidation"] = "Idea is invalidated if " + "; or ".join(invalidation_parts) + "."

    # --- Review trigger ---
    review_parts = [f"price reaches the take-profit/review level ({take_profit:,.2f})"]
    review_parts.append("within 5-10 trading days regardless of price, to reassess fundamentals and news")
    plan["review_trigger"] = "Re-check this idea when " + ", or ".join(review_parts) + "."

    return plan
