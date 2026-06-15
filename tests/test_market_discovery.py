"""Tests for the market discovery filtering logic (no network calls)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.market_discovery import apply_filters

BASE_SETTINGS = {
    "markets": {
        "exclude_penny_stocks": True,
        "penny_stock_price_threshold": 1.0,
        "min_avg_volume": 200000,
        "min_market_cap": 1_000_000_000,
        "large_caps_only": False,
        "include_mid_caps": True,
        "exclude_high_volatility": False,
        "max_annualised_volatility": 0.80,
    }
}


def make_snap(**overrides):
    snap = {
        "current_price": 50.0,
        "market_cap": 5_000_000_000,
        "avg_volume": 1_000_000,
        "volatility_annualised": 0.3,
    }
    snap.update(overrides)
    return snap


def test_good_stock_passes():
    ok, reasons = apply_filters(make_snap(), BASE_SETTINGS)
    assert ok
    assert reasons == []


def test_missing_data_fails():
    ok, reasons = apply_filters(make_snap(current_price=None), BASE_SETTINGS)
    assert not ok
    assert "missing" in reasons[0].lower()


def test_penny_stock_excluded():
    ok, reasons = apply_filters(make_snap(current_price=0.5), BASE_SETTINGS)
    assert not ok
    assert any("penny" in r.lower() for r in reasons)


def test_low_liquidity_excluded():
    ok, reasons = apply_filters(make_snap(avg_volume=1000), BASE_SETTINGS)
    assert not ok
    assert any("liquidity" in r.lower() for r in reasons)


def test_small_market_cap_excluded():
    ok, reasons = apply_filters(make_snap(market_cap=100_000_000), BASE_SETTINGS)
    assert not ok
    assert any("market cap" in r.lower() for r in reasons)


def test_large_caps_only_excludes_mid_caps():
    settings = {"markets": dict(BASE_SETTINGS["markets"], large_caps_only=True)}
    ok, reasons = apply_filters(make_snap(market_cap=5_000_000_000), settings)
    assert not ok
    assert any("large-cap" in r.lower() for r in reasons)


def test_exclude_high_volatility():
    settings = {"markets": dict(BASE_SETTINGS["markets"], exclude_high_volatility=True, max_annualised_volatility=0.5)}
    ok, reasons = apply_filters(make_snap(volatility_annualised=0.9), settings)
    assert not ok
    assert any("volatility" in r.lower() for r in reasons)


def test_penny_stock_filter_disabled():
    settings = {"markets": dict(BASE_SETTINGS["markets"], exclude_penny_stocks=False)}
    ok, reasons = apply_filters(make_snap(current_price=0.5), settings)
    assert ok
