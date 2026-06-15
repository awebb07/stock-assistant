"""
recommendations.py
===================
Turns the ranked candidate universe (DataFrame from market_discovery) into
the rich, human-readable recommendation objects used by the
"Best Ticker Now" and Stock Screener pages.

Each recommendation bundles:
    - the raw snapshot + scores
    - a plain-English explanation of WHY it's recommended
    - key positive factors / warning signs
    - a full trade plan (entry/stop/target/size) from trade_plan.py

This module produces TEXT and NUMBERS only - it never sends orders.
"""

from __future__ import annotations

import pandas as pd

from modules.trade_plan import build_trade_plan
from modules.utils import fmt_money, fmt_pct


def build_recommendation(row: dict, settings: dict) -> dict:
    """Build a full recommendation dict for a single candidate row
    (a dict version of one row from universe_df)."""

    scores = {
        "valuation_score": row.get("valuation_score"),
        "growth_score": row.get("growth_score"),
        "profitability_score": row.get("profitability_score"),
        "balance_sheet_score": row.get("balance_sheet_score"),
        "momentum_score": row.get("momentum_score"),
        "risk_score": row.get("risk_score"),
        "market_condition_score": row.get("market_condition_score"),
        "sentiment_score": row.get("sentiment_score"),
        "overall_score": row.get("overall_score"),
        "recommendation": row.get("recommendation"),
        "reason_codes": row.get("reason_codes") or [],
    }

    plan = build_trade_plan(row, scores, settings)

    positives = [r for r in scores["reason_codes"] if not r.startswith("WARNING")]
    warnings = [r for r in scores["reason_codes"] if r.startswith("WARNING")]

    explanation = build_explanation(row, scores, plan)

    return {
        "ticker": row.get("ticker"),
        "name": row.get("name"),
        "market": row.get("market"),
        "sector": row.get("sector"),
        "current_price": row.get("current_price"),
        "currency": row.get("currency"),
        "source": row.get("source"),
        "scores": scores,
        "plan": plan,
        "explanation": explanation,
        "key_positives": positives,
        "key_warnings": warnings,
        "snapshot": row,
    }


def build_explanation(row: dict, scores: dict, plan: dict) -> str:
    """Build a short plain-English explanation for why this ticker scored
    the way it did."""

    name = row.get("name") or row.get("ticker")
    overall = scores.get("overall_score")
    rec = scores.get("recommendation")

    parts = [f"{name} scored {overall}/100 overall, classified as '{rec}'."]

    component_labels = {
        "valuation_score": "valuation",
        "growth_score": "growth",
        "profitability_score": "profitability",
        "balance_sheet_score": "balance sheet strength",
        "momentum_score": "price momentum",
        "risk_score": "risk profile",
        "market_condition_score": "broad market conditions",
        "sentiment_score": "recent news sentiment",
    }

    strong = []
    weak = []
    for key, label in component_labels.items():
        val = scores.get(key)
        if val is None:
            continue
        if val >= 70:
            strong.append(label)
        elif val < 45:
            weak.append(label)

    if strong:
        parts.append("Strongest areas: " + ", ".join(strong) + ".")
    if weak:
        parts.append("Weaker areas: " + ", ".join(weak) + ".")

    parts.append(
        f"Suggested action: {plan.get('action', 'n/a')}. "
        f"Time horizon: {plan.get('time_horizon', 'n/a')}."
    )

    return " ".join(parts)


def get_top_recommendations(universe_df: pd.DataFrame, settings: dict, top_n: int = 3) -> list[dict]:
    """Return up to `top_n` recommendation dicts, best first.

    Only candidates classified as STRONG CANDIDATE or POSSIBLE CANDIDATE are
    eligible for the top slots (WATCH/AVOID are never offered as the
    headline 'best ticker', though they remain visible on the Screener)."""

    if universe_df is None or universe_df.empty:
        return []

    eligible = universe_df[universe_df["recommendation"].isin(["STRONG CANDIDATE", "POSSIBLE CANDIDATE"])]
    eligible = eligible.sort_values("overall_score", ascending=False)

    recs = []
    for _, row in eligible.head(top_n).iterrows():
        recs.append(build_recommendation(row.to_dict(), settings))
    return recs


def format_trade_plan_lines(plan: dict, currency_symbol: str = "$") -> list[str]:
    """Return a list of human-readable lines describing a trade plan, for
    quick display in the UI."""

    lines = []
    lines.append(f"Action: {plan.get('action', 'n/a').upper()}")

    entry = plan.get("entry_zone")
    if entry:
        lines.append(f"Entry zone: {fmt_money(entry[0], currency_symbol)} - {fmt_money(entry[1], currency_symbol)}")
    else:
        lines.append("Entry zone: n/a (not currently in a buy zone)")

    lines.append(f"Stop-loss: {fmt_money(plan.get('stop_loss'), currency_symbol)}")
    lines.append(f"Take-profit / review level: {fmt_money(plan.get('take_profit'), currency_symbol)}")
    lines.append(f"Risk/reward ratio: ~{plan.get('risk_reward_ratio', 'n/a')}")
    lines.append(
        f"Position size: {plan.get('position_size_shares', 'n/a')} shares "
        f"(~{fmt_money(plan.get('position_size_value'), currency_symbol)})"
    )
    lines.append(f"Maximum amount to risk: {fmt_money(plan.get('max_risk_amount'), currency_symbol)}")
    lines.append(f"Time horizon: {plan.get('time_horizon', 'n/a')}")
    lines.append(f"Invalidation: {plan.get('invalidation', 'n/a')}")
    lines.append(f"Review trigger: {plan.get('review_trigger', 'n/a')}")

    for note in plan.get("notes", []):
        lines.append(f"Note: {note}")

    return lines
