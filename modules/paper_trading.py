"""
paper_trading.py
=================
A simple PAPER (simulated) trading ledger stored in SQLite.

This module never connects to a broker and never places real trades. It
lets the user:
    - start with a configurable amount of fake capital
    - review trade ideas suggested by the platform
    - manually accept (open) or reject (skip) a suggested trade
    - close open paper positions at a price they enter
    - see a journal of why each trade was suggested and what happened
"""

from __future__ import annotations

import time

import pandas as pd

from modules.utils import get_db_connection, safe_float


def get_account_cash() -> float:
    conn = get_db_connection()
    row = conn.execute("SELECT cash FROM paper_account WHERE id = 1").fetchone()
    conn.close()
    return float(row["cash"]) if row else 0.0


def reset_account(starting_capital: float) -> None:
    conn = get_db_connection()
    conn.execute("UPDATE paper_account SET cash = ? WHERE id = 1", (starting_capital,))
    conn.execute("DELETE FROM paper_trades")
    conn.commit()
    conn.close()


def open_paper_trade(ticker: str, direction: str, shares: float, entry_price: float,
                      stop_loss: float | None, take_profit: float | None, reason: str) -> tuple[bool, str]:
    """Open a new paper position. Returns (success, message)."""
    if shares <= 0 or entry_price <= 0:
        return False, "Invalid shares or price."

    cost = shares * entry_price
    cash = get_account_cash()
    if cost > cash:
        return False, f"Not enough paper cash: trade costs {cost:,.2f} but only {cash:,.2f} available."

    conn = get_db_connection()
    conn.execute(
        """
        INSERT INTO paper_trades
            (ticker, direction, shares, entry_price, entry_date, stop_loss, take_profit, status, reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
        """,
        (ticker.upper(), direction.upper(), shares, entry_price,
         time.strftime("%Y-%m-%d %H:%M:%S"), stop_loss, take_profit, reason),
    )
    conn.execute("UPDATE paper_account SET cash = cash - ? WHERE id = 1", (cost,))
    conn.commit()
    conn.close()
    return True, f"Opened paper trade: {shares} shares of {ticker.upper()} at {entry_price:,.2f}."


def close_paper_trade(trade_id: int, exit_price: float, outcome_notes: str = "") -> tuple[bool, str]:
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM paper_trades WHERE id = ? AND status = 'OPEN'", (trade_id,)).fetchone()
    if not row:
        conn.close()
        return False, "Trade not found or already closed."

    proceeds = row["shares"] * exit_price
    conn.execute(
        """
        UPDATE paper_trades
        SET exit_price = ?, exit_date = ?, status = 'CLOSED', outcome_notes = ?
        WHERE id = ?
        """,
        (exit_price, time.strftime("%Y-%m-%d %H:%M:%S"), outcome_notes, trade_id),
    )
    conn.execute("UPDATE paper_account SET cash = cash + ? WHERE id = 1", (proceeds,))
    conn.commit()
    conn.close()
    return True, f"Closed trade #{trade_id} at {exit_price:,.2f}."


def get_open_trades() -> pd.DataFrame:
    conn = get_db_connection()
    df = pd.read_sql_query("SELECT * FROM paper_trades WHERE status = 'OPEN' ORDER BY entry_date DESC", conn)
    conn.close()
    return df


def get_closed_trades() -> pd.DataFrame:
    conn = get_db_connection()
    df = pd.read_sql_query("SELECT * FROM paper_trades WHERE status = 'CLOSED' ORDER BY exit_date DESC", conn)
    conn.close()
    return df


def compute_performance(starting_capital: float) -> dict:
    """Compute simple performance stats across closed trades + current cash/open value."""
    closed = get_closed_trades()
    cash = get_account_cash()

    realised_pnl = 0.0
    wins = 0
    losses = 0
    if not closed.empty:
        closed = closed.copy()
        closed["pnl"] = (closed["exit_price"] - closed["entry_price"]) * closed["shares"]
        closed.loc[closed["direction"] == "SHORT", "pnl"] *= -1
        realised_pnl = float(closed["pnl"].sum())
        wins = int((closed["pnl"] > 0).sum())
        losses = int((closed["pnl"] <= 0).sum())

    total_trades = wins + losses
    win_rate = (wins / total_trades * 100.0) if total_trades else 0.0

    return {
        "starting_capital": starting_capital,
        "current_cash": cash,
        "realised_pnl": round(realised_pnl, 2),
        "total_closed_trades": total_trades,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(win_rate, 2),
    }


def get_account_equity_with_open(open_df: pd.DataFrame, price_lookup: dict[str, float]) -> float:
    """Cash + market value of open positions (using a {ticker: price} lookup)."""
    cash = get_account_cash()
    if open_df is None or open_df.empty:
        return cash
    value = 0.0
    for _, row in open_df.iterrows():
        price = price_lookup.get(row["ticker"], row["entry_price"])
        value += row["shares"] * price
    return cash + value
