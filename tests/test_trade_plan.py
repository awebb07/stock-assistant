"""Tests for trade_plan.py - entry/stop/target/position-sizing logic."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.trade_plan import build_trade_plan

SETTINGS = {
    "capital": {"starting_capital": 10000.0},
    "risk": {
        "max_risk_per_trade_pct": 1.0,
        "max_position_size_pct": 10.0,
        "stop_loss_atr_multiple": 2.0,
        "take_profit_rr_multiple": 2.5,
    },
}


def make_snap(price=100.0, atr=2.0, ma50=98.0, rsi=50.0):
    return {
        "current_price": price,
        "atr_14": atr,
        "ma_50": ma50,
        "rsi_14": rsi,
    }


def make_scores(recommendation="STRONG CANDIDATE", momentum=60, growth=60, valuation=60):
    return {
        "recommendation": recommendation,
        "momentum_score": momentum,
        "growth_score": growth,
        "valuation_score": valuation,
        "market_condition_score": 55,
    }


def test_avoid_recommendation_yields_avoid_action():
    plan = build_trade_plan(make_snap(), make_scores("AVOID"), SETTINGS)
    assert plan["action"] == "avoid"
    assert plan["entry_zone"] is None


def test_watch_only_yields_watch_action():
    plan = build_trade_plan(make_snap(), make_scores("WATCH ONLY"), SETTINGS)
    assert plan["action"] == "watch"


def test_buy_now_sets_entry_zone_around_price():
    plan = build_trade_plan(make_snap(price=100.0, rsi=50), make_scores("STRONG CANDIDATE"), SETTINGS)
    assert plan["action"] == "buy now"
    low, high = plan["entry_zone"]
    assert low < 100.0 < high


def test_overbought_rsi_triggers_wait_for_pullback():
    plan = build_trade_plan(make_snap(price=100.0, rsi=75, ma50=90.0), make_scores("POSSIBLE CANDIDATE"), SETTINGS)
    assert plan["action"] == "wait for pullback"
    assert plan["entry_zone"] is not None


def test_stop_loss_is_below_entry_and_take_profit_above():
    plan = build_trade_plan(make_snap(price=100.0, atr=2.0), make_scores("STRONG CANDIDATE"), SETTINGS)
    assert plan["stop_loss"] < 100.0
    assert plan["take_profit"] > 100.0
    assert plan["risk_reward_ratio"] == 2.5


def test_position_size_respects_max_risk_amount():
    plan = build_trade_plan(make_snap(price=100.0, atr=2.0), make_scores("STRONG CANDIDATE"), SETTINGS)
    risk_per_share = 100.0 - plan["stop_loss"]
    implied_risk = plan["position_size_shares"] * risk_per_share
    assert implied_risk <= SETTINGS["risk"]["max_risk_per_trade_pct"] / 100.0 * SETTINGS["capital"]["starting_capital"] + 1e-6


def test_position_size_respects_max_position_value():
    plan = build_trade_plan(make_snap(price=100.0, atr=2.0), make_scores("STRONG CANDIDATE"), SETTINGS)
    max_position_value = SETTINGS["capital"]["starting_capital"] * SETTINGS["risk"]["max_position_size_pct"] / 100.0
    assert plan["position_size_value"] <= max_position_value + 1e-6


def test_missing_price_returns_safe_default():
    plan = build_trade_plan({"current_price": None}, make_scores(), SETTINGS)
    assert plan["action"] == "avoid"
    assert plan["entry_zone"] is None
    assert plan["notes"]


def test_momentum_heavy_idea_gets_short_term_horizon():
    scores = make_scores("STRONG CANDIDATE", momentum=80, growth=20, valuation=30)
    plan = build_trade_plan(make_snap(), scores, SETTINGS)
    assert "short-term" in plan["time_horizon"]
