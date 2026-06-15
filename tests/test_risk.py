"""Tests for portfolio holdings storage used by the Risk Dashboard."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import modules.utils as utils


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """Point the SQLite DB at a temp file for this test only."""
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(utils, "DB_PATH", db_path)
    utils.init_database()
    yield db_path


def test_set_and_get_portfolio_holdings(temp_db):
    from modules.risk import get_portfolio_holdings, set_portfolio_holdings

    holdings = [
        {"ticker": "AAPL", "shares": 10, "avg_cost": 150.0},
        {"ticker": "vod.l", "shares": 100, "avg_cost": 1.2},
    ]
    set_portfolio_holdings(holdings)

    stored = get_portfolio_holdings()
    tickers = {h["ticker"] for h in stored}
    assert tickers == {"AAPL", "VOD.L"}


def test_set_portfolio_holdings_ignores_zero_shares(temp_db):
    from modules.risk import get_portfolio_holdings, set_portfolio_holdings

    set_portfolio_holdings([
        {"ticker": "AAPL", "shares": 0, "avg_cost": 150.0},
        {"ticker": "MSFT", "shares": 5, "avg_cost": 300.0},
    ])

    stored = get_portfolio_holdings()
    tickers = {h["ticker"] for h in stored}
    assert tickers == {"MSFT"}


def test_set_portfolio_holdings_replaces_previous(temp_db):
    from modules.risk import get_portfolio_holdings, set_portfolio_holdings

    set_portfolio_holdings([{"ticker": "AAPL", "shares": 10, "avg_cost": 150.0}])
    set_portfolio_holdings([{"ticker": "MSFT", "shares": 5, "avg_cost": 300.0}])

    stored = get_portfolio_holdings()
    tickers = {h["ticker"] for h in stored}
    assert tickers == {"MSFT"}


def test_watchlist_add_and_remove(temp_db):
    from modules.utils import add_to_watchlist, get_watchlist, remove_from_watchlist

    add_to_watchlist("tsla")
    assert "TSLA" in get_watchlist()

    remove_from_watchlist("tsla")
    assert "TSLA" not in get_watchlist()


def test_settings_override_round_trip(temp_db):
    from modules.utils import get_settings, set_setting

    set_setting("risk.max_risk_per_trade_pct", 2.5)
    settings = get_settings()
    assert settings["risk"]["max_risk_per_trade_pct"] == 2.5
