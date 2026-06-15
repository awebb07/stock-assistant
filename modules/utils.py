"""
utils.py
========
Shared helpers used across the whole platform:

- Loading / saving configuration (config.yaml + SQLite overrides)
- A single SQLite connection helper
- Small generic helpers (safe number formatting, % change, etc.)
- Simple on-disk JSON caching used by the market discovery engine so we
  don't hammer free data sources on every page load.

Nothing in this module places trades or talks to a broker.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

import yaml

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DB_DIR = ROOT_DIR / "database"
CACHE_DIR = DATA_DIR / "cache"
CONFIG_PATH = ROOT_DIR / "config.yaml"
DB_PATH = DB_DIR / "stock_assistant.db"

for d in (DATA_DIR, DB_DIR, CACHE_DIR):
    d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------
def load_default_config() -> dict:
    """Load the base config.yaml shipped with the project."""
    with open(CONFIG_PATH, "r") as f:
        return yaml.safe_load(f)


def get_db_connection() -> sqlite3.Connection:
    """Return a SQLite connection with sensible defaults."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_database() -> None:
    """Create all tables used by the platform if they don't exist yet."""
    conn = get_db_connection()
    cur = conn.cursor()

    # Key/value settings store (overrides config.yaml at runtime)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )

    # Personal watchlist
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS watchlist (
            ticker TEXT PRIMARY KEY,
            added_on TEXT NOT NULL
        )
        """
    )

    # Cached candidate universe (market discovery output)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS candidate_universe (
            ticker TEXT PRIMARY KEY,
            name TEXT,
            market TEXT,
            sector TEXT,
            source TEXT,
            updated_at TEXT
        )
        """
    )

    # Excluded tickers + reason (for transparency on the Discovery page)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS excluded_tickers (
            ticker TEXT,
            reason TEXT,
            updated_at TEXT
        )
        """
    )

    # Paper trading: open & closed positions + journal
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_account (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            cash REAL NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            direction TEXT NOT NULL,
            shares REAL NOT NULL,
            entry_price REAL NOT NULL,
            entry_date TEXT NOT NULL,
            stop_loss REAL,
            take_profit REAL,
            exit_price REAL,
            exit_date TEXT,
            status TEXT NOT NULL DEFAULT 'OPEN',
            reason TEXT,
            outcome_notes TEXT
        )
        """
    )

    # Portfolio holdings (manually entered, for the Home / Risk pages)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS portfolio_holdings (
            ticker TEXT PRIMARY KEY,
            shares REAL NOT NULL,
            avg_cost REAL NOT NULL
        )
        """
    )

    conn.commit()

    # Seed default account cash if missing
    cur.execute("SELECT COUNT(*) AS c FROM paper_account")
    if cur.fetchone()["c"] == 0:
        default_cfg = load_default_config()
        cur.execute(
            "INSERT INTO paper_account (id, cash) VALUES (1, ?)",
            (default_cfg["paper_trading"]["starting_capital"],),
        )
        conn.commit()

    conn.close()


# ---------------------------------------------------------------------------
# Settings: merge config.yaml defaults with SQLite overrides
# ---------------------------------------------------------------------------
def get_settings() -> dict:
    """Return the effective configuration (defaults + user overrides)."""
    cfg = load_default_config()
    conn = get_db_connection()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()

    for row in rows:
        _set_nested(cfg, row["key"], json.loads(row["value"]))

    return cfg


def set_setting(dotted_key: str, value: Any) -> None:
    """Persist a single setting override, e.g. 'risk.max_risk_per_trade_pct'."""
    conn = get_db_connection()
    conn.execute(
        """
        INSERT INTO settings (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (dotted_key, json.dumps(value)),
    )
    conn.commit()
    conn.close()


def _set_nested(d: dict, dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    cur = d
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value


# ---------------------------------------------------------------------------
# Watchlist helpers
# ---------------------------------------------------------------------------
def get_watchlist() -> list[str]:
    conn = get_db_connection()
    rows = conn.execute("SELECT ticker FROM watchlist ORDER BY ticker").fetchall()
    conn.close()
    return [r["ticker"] for r in rows]


def add_to_watchlist(ticker: str) -> None:
    ticker = ticker.strip().upper()
    if not ticker:
        return
    conn = get_db_connection()
    conn.execute(
        "INSERT OR IGNORE INTO watchlist (ticker, added_on) VALUES (?, ?)",
        (ticker, time.strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    conn.close()


def remove_from_watchlist(ticker: str) -> None:
    conn = get_db_connection()
    conn.execute("DELETE FROM watchlist WHERE ticker = ?", (ticker.upper(),))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------
def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    """Convert a value to float, returning `default` if it can't be done
    or the value is None / NaN-like."""
    try:
        if value is None:
            return default
        f = float(value)
        if f != f:  # NaN check
            return default
        return f
    except (TypeError, ValueError):
        return default


def pct_change(new: float, old: float) -> Optional[float]:
    if old in (None, 0) or new is None:
        return None
    return (new - old) / old * 100.0


def fmt_money(value: Optional[float], currency: str = "$") -> str:
    if value is None:
        return "n/a"
    return f"{currency}{value:,.2f}"


def fmt_pct(value: Optional[float], decimals: int = 1) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{decimals}f}%"


# ---------------------------------------------------------------------------
# Simple JSON disk cache (used for ticker lists / discovery scans)
# ---------------------------------------------------------------------------
def cache_get(name: str, ttl_hours: float) -> Optional[Any]:
    """Return cached JSON data for `name` if it exists and is fresh enough."""
    path = CACHE_DIR / f"{name}.json"
    if not path.exists():
        return None
    age_hours = (time.time() - path.stat().st_mtime) / 3600.0
    if age_hours > ttl_hours:
        return None
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def cache_set(name: str, data: Any) -> None:
    path = CACHE_DIR / f"{name}.json"
    with open(path, "w") as f:
        json.dump(data, f, default=str)


def cache_age_hours(name: str) -> Optional[float]:
    path = CACHE_DIR / f"{name}.json"
    if not path.exists():
        return None
    return (time.time() - path.stat().st_mtime) / 3600.0
