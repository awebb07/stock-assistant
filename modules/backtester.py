"""
backtester.py
==============
A simple, transparent backtesting engine for the strategies defined in
strategies.py.

Design choices made to avoid lookahead bias:
    - Price-based selection (momentum) only ever looks at price data up to
      and including the current rebalance date.
    - Fundamentals-based selection (value/quality/GARP) picks its pool ONCE
      using CURRENT fundamentals before the backtest starts. This is a
      documented simplification (see README "Limitations") because free
      data sources do not provide convenient historical fundamentals.
    - Fees and slippage are deducted on every simulated trade.

The engine produces an equity curve, a trade list, and standard performance
statistics, and compares the strategy against a benchmark buy-and-hold.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from modules.data_loader import get_multiple_price_history, get_price_history
from modules.fundamentals import get_ticker_snapshot
from modules.strategies import SELECTION_FUNCTIONS, filter_pool_by_fundamentals


def run_backtest(
    strategy_name: str,
    pool_tickers: list[str],
    benchmark: str = "^GSPC",
    period: str = "2y",
    initial_capital: float = 10000.0,
    fee_pct: float = 0.001,
    slippage_pct: float = 0.0005,
    rebalance_freq: str = "monthly",
) -> dict:
    """Run a backtest and return a results dict, or {'error': ...} if the
    backtest could not be run (e.g. no price data available)."""

    # --- 1. Fundamentals snapshot (used to pick the static pool for some strategies) ---
    snapshots = {}
    for ticker in pool_tickers:
        try:
            snapshots[ticker] = get_ticker_snapshot(ticker)
        except Exception:
            continue

    filtered_pool = filter_pool_by_fundamentals(strategy_name, snapshots)
    if not filtered_pool:
        return {"error": "No tickers passed the fundamentals filter for this strategy."}

    # --- 2. Price history ---
    price_history = get_multiple_price_history(filtered_pool, period=period, interval="1d")
    price_history = {t: df for t, df in price_history.items() if df is not None and not df.empty}

    if not price_history:
        return {"error": "Could not download price history for the selected pool."}

    benchmark_df = get_price_history(benchmark, period=period, interval="1d")
    if benchmark_df is None or benchmark_df.empty:
        return {"error": f"Could not download benchmark price history for {benchmark}."}

    # --- 3. Build master trading calendar from the benchmark ---
    calendar = benchmark_df.index

    # Forward-filled close prices for every ticker on the master calendar
    closes = {}
    for ticker, df in price_history.items():
        s = df["Close"].reindex(calendar, method="ffill")
        closes[ticker] = s

    benchmark_close = benchmark_df["Close"].reindex(calendar, method="ffill")

    # --- 4. Rebalance dates ---
    rebalance_dates = _get_rebalance_dates(calendar, rebalance_freq)

    # --- 5. Simulate strategy ---
    selection_func = SELECTION_FUNCTIONS.get(strategy_name, SELECTION_FUNCTIONS["momentum"])

    cash = initial_capital
    holdings: dict[str, float] = {t: 0.0 for t in filtered_pool}
    equity_curve = []
    trade_list = []

    for date in calendar:
        if date in rebalance_dates:
            current_value = cash + sum(holdings[t] * closes[t].get(date, 0.0) for t in holdings)
            target_weights = selection_func(date, price_history, filtered_pool, snapshots)

            # Sell everything not in the new target (and rebuild from cash)
            for ticker in list(holdings.keys()):
                price = closes[ticker].get(date)
                if price is None or np.isnan(price):
                    continue
                if holdings[ticker] > 0:
                    proceeds = holdings[ticker] * price * (1 - fee_pct - slippage_pct)
                    cash += proceeds
                    trade_list.append({
                        "date": date,
                        "ticker": ticker,
                        "action": "SELL",
                        "shares": round(holdings[ticker], 4),
                        "price": round(float(price), 2),
                        "value": round(proceeds, 2),
                    })
                    holdings[ticker] = 0.0

            if target_weights:
                for ticker, weight in target_weights.items():
                    price = closes.get(ticker, pd.Series(dtype=float)).get(date)
                    if price is None or np.isnan(price) or price <= 0:
                        continue
                    alloc = current_value * weight
                    cost = alloc * (1 + fee_pct + slippage_pct)
                    if cost > cash:
                        cost = cash
                        alloc = cost / (1 + fee_pct + slippage_pct)
                    shares = alloc / price
                    if shares <= 0:
                        continue
                    cash -= cost
                    holdings[ticker] = holdings.get(ticker, 0.0) + shares
                    trade_list.append({
                        "date": date,
                        "ticker": ticker,
                        "action": "BUY",
                        "shares": round(shares, 4),
                        "price": round(float(price), 2),
                        "value": round(cost, 2),
                    })

        portfolio_value = cash + sum(
            holdings[t] * (closes[t].get(date, 0.0) or 0.0) for t in holdings
        )
        equity_curve.append(portfolio_value)

    equity_series = pd.Series(equity_curve, index=calendar, name="strategy")

    # --- 6. Benchmark buy & hold (with fees on entry) ---
    bench_start_price = benchmark_close.iloc[0]
    bench_shares = (initial_capital * (1 - fee_pct - slippage_pct)) / bench_start_price
    benchmark_series = (benchmark_close * bench_shares).rename("benchmark")

    # --- 7. Stats ---
    strategy_stats = _compute_stats(equity_series, initial_capital, rebalance_dates)
    benchmark_stats = _compute_stats(benchmark_series, initial_capital, rebalance_dates)

    beat_benchmark = strategy_stats["total_return_pct"] > benchmark_stats["total_return_pct"]

    return {
        "equity_curve": equity_series,
        "benchmark_curve": benchmark_series,
        "trade_list": pd.DataFrame(trade_list) if trade_list else pd.DataFrame(),
        "strategy_stats": strategy_stats,
        "benchmark_stats": benchmark_stats,
        "beat_benchmark": beat_benchmark,
        "pool_used": filtered_pool,
        "error": None,
    }


def _get_rebalance_dates(calendar: pd.DatetimeIndex, freq: str) -> set:
    if freq == "quarterly":
        period_key = calendar.to_series().dt.to_period("Q")
    else:
        period_key = calendar.to_series().dt.to_period("M")

    df = pd.DataFrame({"date": calendar, "period": period_key.values})
    first_of_period = df.groupby("period")["date"].min()
    dates = set(first_of_period.tolist())
    # Always rebalance on day 1 too
    if len(calendar) > 0:
        dates.add(calendar[0])
    return dates


def _compute_stats(equity_series: pd.Series, initial_capital: float, rebalance_dates: set) -> dict:
    if equity_series.empty:
        return {}

    final_value = equity_series.iloc[-1]
    total_return_pct = (final_value / initial_capital - 1.0) * 100.0

    num_days = len(equity_series)
    num_years = max(num_days / 252.0, 1 / 252.0)
    annualised_return_pct = ((final_value / initial_capital) ** (1.0 / num_years) - 1.0) * 100.0

    daily_returns = equity_series.pct_change().dropna()
    volatility_pct = float(daily_returns.std() * np.sqrt(252) * 100.0) if not daily_returns.empty else 0.0

    risk_free = 0.0
    sharpe = (
        (annualised_return_pct / 100.0 - risk_free) / (volatility_pct / 100.0)
        if volatility_pct > 0 else 0.0
    )

    running_max = equity_series.cummax()
    drawdown = (equity_series - running_max) / running_max
    max_drawdown_pct = float(drawdown.min() * 100.0)

    # Period returns (between rebalance dates) for win rate / avg gain/loss
    rebal_sorted = sorted(rebalance_dates)
    period_values = [equity_series.get(d) for d in rebal_sorted if d in equity_series.index]
    period_values.append(equity_series.iloc[-1])
    period_returns = []
    for i in range(1, len(period_values)):
        prev = period_values[i - 1]
        cur = period_values[i]
        if prev and prev != 0:
            period_returns.append((cur - prev) / prev * 100.0)

    wins = [r for r in period_returns if r > 0]
    losses = [r for r in period_returns if r <= 0]
    win_rate_pct = (len(wins) / len(period_returns) * 100.0) if period_returns else 0.0
    avg_gain_pct = float(np.mean(wins)) if wins else 0.0
    avg_loss_pct = float(np.mean(losses)) if losses else 0.0

    return {
        "final_value": round(float(final_value), 2),
        "total_return_pct": round(float(total_return_pct), 2),
        "annualised_return_pct": round(float(annualised_return_pct), 2),
        "volatility_pct": round(volatility_pct, 2),
        "sharpe_ratio": round(float(sharpe), 2),
        "max_drawdown_pct": round(max_drawdown_pct, 2),
        "win_rate_pct": round(win_rate_pct, 2),
        "avg_gain_pct": round(avg_gain_pct, 2),
        "avg_loss_pct": round(avg_loss_pct, 2),
        "num_periods": len(period_returns),
    }
