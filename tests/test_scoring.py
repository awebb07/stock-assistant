"""Tests for the transparent scoring model."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.scoring import (
    _scale,
    compute_overall_score,
    score_balance_sheet,
    score_growth,
    score_momentum,
    score_profitability,
    score_risk,
    score_valuation,
)

DEFAULT_WEIGHTS = {
    "valuation": 0.15,
    "growth": 0.15,
    "profitability": 0.15,
    "balance_sheet": 0.10,
    "momentum": 0.20,
    "risk": 0.10,
    "market_condition": 0.10,
    "sentiment": 0.05,
}


def test_scale_basic():
    assert _scale(5, 0, 10) == 50.0
    assert _scale(0, 0, 10) == 0.0
    assert _scale(10, 0, 10) == 100.0
    assert _scale(-5, 0, 10) == 0.0  # clamped
    assert _scale(15, 0, 10) == 100.0  # clamped
    assert _scale(None, 0, 10) is None


def test_scale_invert():
    assert _scale(0, 0, 10, invert=True) == 100.0
    assert _scale(10, 0, 10, invert=True) == 0.0


def test_score_valuation_low_pe_scores_higher_than_high_pe():
    cheap = {"pe_ratio": 8, "forward_pe": 8, "price_to_sales": 1, "free_cash_flow": None, "market_cap": None}
    expensive = {"pe_ratio": 50, "forward_pe": 45, "price_to_sales": 12, "free_cash_flow": None, "market_cap": None}
    assert score_valuation(cheap) > score_valuation(expensive)


def test_score_valuation_negative_pe_is_zero_component():
    snap = {"pe_ratio": -5, "forward_pe": None, "price_to_sales": None, "free_cash_flow": None, "market_cap": None}
    assert score_valuation(snap) == 0.0


def test_score_growth_handles_missing_data():
    snap = {"revenue_growth": None, "earnings_growth": None, "current_price": None, "target_mean_price": None}
    assert score_growth(snap) is None


def test_score_momentum_positive_vs_negative():
    positive = {"perf_1m": 5, "perf_3m": 10, "perf_6m": 15, "price_vs_ma50": 5, "price_vs_ma200": 8}
    negative = {"perf_1m": -5, "perf_3m": -10, "perf_6m": -15, "price_vs_ma50": -5, "price_vs_ma200": -8}
    assert score_momentum(positive) > score_momentum(negative)


def test_score_risk_lower_volatility_is_better():
    low_vol = {"volatility_annualised": 0.15, "max_drawdown_1y": -10, "beta": 1.0}
    high_vol = {"volatility_annualised": 0.70, "max_drawdown_1y": -45, "beta": 2.5}
    assert score_risk(low_vol) > score_risk(high_vol)


def test_score_balance_sheet_and_profitability():
    snap = {"debt_to_equity": 50, "current_ratio": 2.0, "profit_margin": 0.2, "return_on_equity": 0.25, "operating_margin": 0.25}
    assert score_balance_sheet(snap) > 50
    assert score_profitability(snap) > 50


def test_compute_overall_score_missing_data_lowers_recommendation():
    snap = {
        "current_price": 100,
        "market_cap": 5_000_000_000,
        "avg_volume": 1_000_000,
        "data_quality": "incomplete",
        "pe_ratio": None,
        "forward_pe": None,
        "price_to_sales": None,
        "free_cash_flow": None,
        "revenue_growth": None,
        "earnings_growth": None,
        "target_mean_price": None,
        "profit_margin": None,
        "return_on_equity": None,
        "operating_margin": None,
        "debt_to_equity": None,
        "current_ratio": None,
        "perf_1m": 20, "perf_3m": 25, "perf_6m": 30, "price_vs_ma50": 10, "price_vs_ma200": 15,
        "volatility_annualised": 0.3,
        "max_drawdown_1y": -10,
        "beta": 1.0,
        "is_near_6m_high": True,
        "unusual_volume": False,
    }
    market_condition = {"score": 60, "label": "Neutral"}
    result = compute_overall_score(snap, market_condition, None, DEFAULT_WEIGHTS)

    assert result["recommendation"] in ("WATCH ONLY", "AVOID", "POSSIBLE CANDIDATE")
    assert any("missing" in r.lower() for r in result["reason_codes"])


def test_compute_overall_score_low_liquidity_forces_avoid():
    snap = {
        "current_price": 100,
        "market_cap": 5_000_000_000,
        "avg_volume": 1000,  # very low
        "data_quality": "ok",
        "pe_ratio": 15, "forward_pe": 14, "price_to_sales": 2, "free_cash_flow": 1e8,
        "revenue_growth": 0.1, "earnings_growth": 0.1, "target_mean_price": 110,
        "profit_margin": 0.1, "return_on_equity": 0.15, "operating_margin": 0.12,
        "debt_to_equity": 50, "current_ratio": 1.5,
        "perf_1m": 2, "perf_3m": 5, "perf_6m": 8, "price_vs_ma50": 2, "price_vs_ma200": 5,
        "volatility_annualised": 0.2, "max_drawdown_1y": -10, "beta": 1.0,
        "is_near_6m_high": False, "unusual_volume": False,
    }
    market_condition = {"score": 60, "label": "Neutral"}
    result = compute_overall_score(snap, market_condition, None, DEFAULT_WEIGHTS)
    assert result["recommendation"] == "AVOID"
