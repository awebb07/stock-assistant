"""Tests for backtester helper functions (no network calls)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.backtester import _compute_stats, _get_rebalance_dates


def make_calendar(n_days=252 * 2):
    return pd.bdate_range("2022-01-03", periods=n_days)


def test_get_rebalance_dates_monthly_returns_first_trading_day_per_month():
    calendar = make_calendar(60)
    rebal = _get_rebalance_dates(calendar, "monthly")
    months = {(d.year, d.month) for d in rebal}
    # Should be one rebalance date per distinct month present in the calendar
    distinct_months = {(d.year, d.month) for d in calendar}
    assert months == distinct_months
    assert calendar[0] in rebal


def test_get_rebalance_dates_quarterly_has_fewer_dates_than_monthly():
    calendar = make_calendar(252)
    monthly = _get_rebalance_dates(calendar, "monthly")
    quarterly = _get_rebalance_dates(calendar, "quarterly")
    assert len(quarterly) < len(monthly)


def test_compute_stats_growing_equity_has_positive_return():
    calendar = make_calendar(252)
    equity = pd.Series(np.linspace(10000, 12000, len(calendar)), index=calendar)
    rebal = _get_rebalance_dates(calendar, "monthly")

    stats = _compute_stats(equity, 10000, rebal)

    assert stats["total_return_pct"] == 20.0
    assert stats["final_value"] == 12000.0
    assert stats["max_drawdown_pct"] <= 0.0


def test_compute_stats_flat_equity_has_zero_volatility_and_sharpe():
    calendar = make_calendar(100)
    equity = pd.Series([10000.0] * len(calendar), index=calendar)
    rebal = _get_rebalance_dates(calendar, "monthly")

    stats = _compute_stats(equity, 10000, rebal)

    assert stats["total_return_pct"] == 0.0
    assert stats["volatility_pct"] == 0.0
    assert stats["sharpe_ratio"] == 0.0


def test_compute_stats_drawdown_detected():
    calendar = make_calendar(100)
    values = [10000] * 20 + [8000] * 40 + [9000] * 40
    equity = pd.Series(values, index=calendar)
    rebal = _get_rebalance_dates(calendar, "monthly")

    stats = _compute_stats(equity, 10000, rebal)

    assert stats["max_drawdown_pct"] == -20.0
