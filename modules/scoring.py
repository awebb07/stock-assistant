"""
scoring.py
==========
Transparent 0-100 scoring model.

Every sub-score is built from simple, explainable rules (no black-box ML).
Any metric that is missing is simply skipped - the remaining metrics are
re-weighted so the score is still meaningful, and a "data_quality" /
"reason_codes" list records what was missing.

Sub-scores:
    valuation_score
    growth_score
    profitability_score
    balance_sheet_score
    momentum_score
    risk_score          (higher = LOWER risk, i.e. "good")
    market_condition_score
    sentiment_score

overall_score = weighted average of the available sub-scores (0-100)

Recommendation bands (defaults, configurable via config.yaml):
    80-100 -> STRONG CANDIDATE
    65-79  -> POSSIBLE CANDIDATE
    50-64  -> WATCH ONLY
    <50    -> AVOID

The recommendation can be downgraded (never upgraded) by hard risk checks:
market downtrend, low liquidity, missing data, extreme volatility, etc.
"""

from __future__ import annotations

from typing import Optional

from modules.data_loader import get_price_history
from modules.fundamentals import compute_price_stats
from modules.utils import safe_float


# ---------------------------------------------------------------------------
# Helper: clamp + linear scale
# ---------------------------------------------------------------------------
def _scale(value: Optional[float], low: float, high: float, invert: bool = False) -> Optional[float]:
    """Linearly scale `value` from [low, high] -> [0, 100].
    If invert=True, a higher input value produces a LOWER score.
    Values outside the range are clamped to 0 or 100."""
    if value is None:
        return None
    if high == low:
        return 50.0
    pct = (value - low) / (high - low)
    pct = max(0.0, min(1.0, pct))
    score = pct * 100.0
    return 100.0 - score if invert else score


def _avg(values: list[Optional[float]]) -> Optional[float]:
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


# ---------------------------------------------------------------------------
# Sub-scores
# ---------------------------------------------------------------------------
def score_valuation(snap: dict) -> Optional[float]:
    parts = []

    pe = snap.get("pe_ratio")
    if pe is not None:
        parts.append(0.0 if pe <= 0 else _scale(pe, 5, 35, invert=True))

    fpe = snap.get("forward_pe")
    if fpe is not None:
        parts.append(0.0 if fpe <= 0 else _scale(fpe, 5, 30, invert=True))

    ps = snap.get("price_to_sales")
    if ps is not None:
        parts.append(_scale(ps, 0.5, 10, invert=True))

    fcf = snap.get("free_cash_flow")
    mcap = snap.get("market_cap")
    if fcf is not None and mcap:
        fcf_yield = fcf / mcap * 100.0
        parts.append(_scale(fcf_yield, -5, 10))

    return _avg(parts)


def score_growth(snap: dict) -> Optional[float]:
    parts = []

    rev_g = snap.get("revenue_growth")
    if rev_g is not None:
        parts.append(_scale(rev_g * 100.0, -10, 25))

    earn_g = snap.get("earnings_growth")
    if earn_g is not None:
        parts.append(_scale(earn_g * 100.0, -10, 30))

    price = snap.get("current_price")
    target = snap.get("target_mean_price")
    if price and target:
        upside = (target - price) / price * 100.0
        parts.append(_scale(upside, -10, 25))

    return _avg(parts)


def score_profitability(snap: dict) -> Optional[float]:
    parts = []

    pm = snap.get("profit_margin")
    if pm is not None:
        parts.append(_scale(pm * 100.0, -10, 25))

    roe = snap.get("return_on_equity")
    if roe is not None:
        parts.append(_scale(roe * 100.0, -10, 30))

    om = snap.get("operating_margin")
    if om is not None:
        parts.append(_scale(om * 100.0, -5, 30))

    return _avg(parts)


def score_balance_sheet(snap: dict) -> Optional[float]:
    parts = []

    dte = snap.get("debt_to_equity")
    if dte is not None:
        # yfinance reports debt-to-equity as a percentage (e.g. 80 == 0.8x)
        parts.append(_scale(dte, 0, 200, invert=True))

    cr = snap.get("current_ratio")
    if cr is not None:
        parts.append(_scale(cr, 0.5, 2.5))

    return _avg(parts)


def score_momentum(snap: dict) -> Optional[float]:
    parts = []

    for key, lo, hi in (
        ("perf_1m", -10, 10),
        ("perf_3m", -15, 20),
        ("perf_6m", -20, 30),
        ("price_vs_ma50", -10, 10),
        ("price_vs_ma200", -15, 20),
    ):
        val = snap.get(key)
        if val is not None:
            parts.append(_scale(val, lo, hi))

    return _avg(parts)


def score_risk(snap: dict) -> Optional[float]:
    """Higher score = LOWER risk (better)."""
    parts = []

    vol = snap.get("volatility_annualised")
    if vol is not None:
        parts.append(_scale(vol * 100.0, 15, 70, invert=True))

    dd = snap.get("max_drawdown_1y")
    if dd is not None:
        parts.append(_scale(dd, -50, -5))  # less negative drawdown -> higher score

    beta = snap.get("beta")
    if beta is not None:
        parts.append(_scale(abs(beta - 1.0), 0, 1.5, invert=True))

    return _avg(parts)


def score_sentiment(sentiment: Optional[dict]) -> Optional[float]:
    if not sentiment or sentiment.get("headline_count", 0) == 0:
        return None
    raw = sentiment.get("score", 0.0)  # -1..1
    return (raw + 1.0) / 2.0 * 100.0


# ---------------------------------------------------------------------------
# Market condition (computed once per run, applied to every candidate)
# ---------------------------------------------------------------------------
def get_market_condition(benchmark: str = "^GSPC") -> dict:
    """Return a dict describing overall market trend, used as the
    'market_condition_score' input for every ticker in this run."""
    hist = get_price_history(benchmark, period="1y", interval="1d")
    if hist is None or hist.empty:
        return {"score": 50.0, "label": "Unknown", "benchmark": benchmark, "details": {}}

    stats = compute_price_stats(hist)
    parts = []

    if stats.get("price_vs_ma50") is not None:
        parts.append(_scale(stats["price_vs_ma50"], -8, 8))
    if stats.get("price_vs_ma200") is not None:
        parts.append(_scale(stats["price_vs_ma200"], -12, 12))
    if stats.get("perf_3m") is not None:
        parts.append(_scale(stats["perf_3m"], -10, 10))

    score = _avg(parts)
    if score is None:
        score = 50.0

    if score >= 65:
        label = "Bullish"
    elif score >= 45:
        label = "Neutral"
    else:
        label = "Bearish"

    return {
        "score": round(score, 1),
        "label": label,
        "benchmark": benchmark,
        "details": stats,
    }


# ---------------------------------------------------------------------------
# Overall score + recommendation
# ---------------------------------------------------------------------------
def compute_overall_score(snap: dict, market_condition: dict, sentiment: Optional[dict], weights: dict) -> dict:
    """Compute every sub-score, the weighted overall score, recommendation
    label and a list of plain-English reason codes."""

    sub_scores = {
        "valuation_score": score_valuation(snap),
        "growth_score": score_growth(snap),
        "profitability_score": score_profitability(snap),
        "balance_sheet_score": score_balance_sheet(snap),
        "momentum_score": score_momentum(snap),
        "risk_score": score_risk(snap),
        "market_condition_score": market_condition.get("score"),
        "sentiment_score": score_sentiment(sentiment),
    }

    weight_map = {
        "valuation_score": weights.get("valuation", 0.15),
        "growth_score": weights.get("growth", 0.15),
        "profitability_score": weights.get("profitability", 0.15),
        "balance_sheet_score": weights.get("balance_sheet", 0.10),
        "momentum_score": weights.get("momentum", 0.20),
        "risk_score": weights.get("risk", 0.10),
        "market_condition_score": weights.get("market_condition", 0.10),
        "sentiment_score": weights.get("sentiment", 0.05),
    }

    total_weight = 0.0
    weighted_sum = 0.0
    missing = []
    for key, score in sub_scores.items():
        w = weight_map.get(key, 0.0)
        if score is None:
            missing.append(key)
            continue
        weighted_sum += score * w
        total_weight += w

    overall = (weighted_sum / total_weight) if total_weight > 0 else 0.0
    overall = round(max(0.0, min(100.0, overall)), 1)

    reason_codes, recommendation = _build_reason_codes_and_recommendation(
        snap, sub_scores, overall, market_condition, missing
    )

    return {
        **sub_scores,
        "overall_score": overall,
        "missing_components": missing,
        "recommendation": recommendation,
        "reason_codes": reason_codes,
    }


def _build_reason_codes_and_recommendation(
    snap: dict,
    sub_scores: dict,
    overall: float,
    market_condition: dict,
    missing: list[str],
) -> tuple[list[str], str]:
    reasons: list[str] = []

    # Base recommendation from overall score band
    if overall >= 80:
        recommendation = "STRONG CANDIDATE"
    elif overall >= 65:
        recommendation = "POSSIBLE CANDIDATE"
    elif overall >= 50:
        recommendation = "WATCH ONLY"
    else:
        recommendation = "AVOID"

    # --- Positive reason codes ---
    if sub_scores.get("valuation_score") and sub_scores["valuation_score"] >= 70:
        reasons.append("Attractive valuation versus typical ranges")
    if sub_scores.get("growth_score") and sub_scores["growth_score"] >= 70:
        reasons.append("Strong revenue/earnings growth")
    if sub_scores.get("profitability_score") and sub_scores["profitability_score"] >= 70:
        reasons.append("Healthy profit margins / returns")
    if sub_scores.get("momentum_score") and sub_scores["momentum_score"] >= 70:
        reasons.append("Positive price momentum")
    if snap.get("is_near_6m_high"):
        reasons.append("Trading near its 6-month high")
    if snap.get("unusual_volume"):
        reasons.append("Unusual recent trading volume")
    if sub_scores.get("sentiment_score") and sub_scores["sentiment_score"] >= 65:
        reasons.append("Recent news tone is mostly positive")

    # --- Warning / downgrade conditions (can only push down, never up) ---
    downgraded = False

    if market_condition.get("label") == "Bearish":
        reasons.append("WARNING: Broad market trend is currently bearish")
        if recommendation == "STRONG CANDIDATE":
            recommendation = "POSSIBLE CANDIDATE"
            downgraded = True

    if snap.get("data_quality") != "ok" or len(missing) >= 4:
        reasons.append("WARNING: Significant fundamental data is missing for this ticker")
        if recommendation in ("STRONG CANDIDATE", "POSSIBLE CANDIDATE"):
            recommendation = "WATCH ONLY"
            downgraded = True

    vol = snap.get("volatility_annualised")
    if vol is not None and vol > 0.6:
        reasons.append("WARNING: High historical volatility")
        if recommendation == "STRONG CANDIDATE":
            recommendation = "POSSIBLE CANDIDATE"
            downgraded = True

    if sub_scores.get("momentum_score") is not None and sub_scores["momentum_score"] >= 80 and (
        sub_scores.get("valuation_score") is None or sub_scores["valuation_score"] < 40
    ) and (sub_scores.get("growth_score") is None or sub_scores["growth_score"] < 40):
        reasons.append("WARNING: Idea relies mostly on momentum, not fundamentals")
        if recommendation == "STRONG CANDIDATE":
            recommendation = "POSSIBLE CANDIDATE"
            downgraded = True

    avg_vol = snap.get("avg_volume")
    if avg_vol is not None and avg_vol < 200000:
        reasons.append("WARNING: Low average trading volume (liquidity risk)")
        recommendation = "AVOID"
        downgraded = True

    pe = snap.get("pe_ratio")
    if pe is not None and pe > 60:
        reasons.append("WARNING: Very high valuation multiple (overvaluation risk)")
        if recommendation == "STRONG CANDIDATE":
            recommendation = "POSSIBLE CANDIDATE"
            downgraded = True

    dd = snap.get("max_drawdown_1y")
    if dd is not None and dd < -40:
        reasons.append("WARNING: Large drawdown over the past year")

    if not reasons:
        reasons.append("No standout strengths or warnings identified")

    if downgraded:
        reasons.append("Recommendation was downgraded due to one or more risk checks above")

    return reasons, recommendation
