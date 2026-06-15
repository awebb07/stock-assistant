"""
Strategy Backtest page.

Lets the user backtest simple, explainable strategies (quality, momentum,
value, GARP, defensive ETF) against a benchmark, including fees and
slippage. Shows the equity curve, trade list, and standard performance
stats - and clearly states whether the strategy beat the benchmark.

See modules/backtester.py for the methodology and its limitations
(particularly around fundamentals-based strategies, which use a
point-in-time snapshot rather than full historical fundamentals).
"""

import plotly.graph_objects as go
import streamlit as st

from modules.backtester import run_backtest
from modules.data_loader import (
    get_ftse100_constituents,
    get_nasdaq100_constituents,
    get_popular_etfs,
    get_sp500_constituents,
)
from modules.strategies import STRATEGY_DESCRIPTIONS
from modules.utils import fmt_money, fmt_pct, get_settings, init_database

st.set_page_config(page_title="Strategy Backtest", page_icon="🧪", layout="wide")
init_database()
settings = get_settings()

st.title("🧪 Strategy Backtest")

st.markdown(
    "Backtests use **historical price data** plus a **point-in-time snapshot of "
    "current fundamentals** for the fundamentals-based strategies (value, quality, "
    "GARP). This is a simplification because free data sources don't provide easy "
    "historical fundamentals - see the README for details. Results include trading "
    "fees and slippage and are NOT a guarantee of future performance."
)

col1, col2, col3 = st.columns(3)
with col1:
    strategy = st.selectbox(
        "Strategy",
        options=list(STRATEGY_DESCRIPTIONS.keys()),
        format_func=lambda s: s.replace("_", " ").title(),
    )
with col2:
    pool_choice = st.selectbox("Stock pool", ["S&P 500 (sample)", "Nasdaq 100 (sample)", "FTSE 100 (sample)", "Popular ETFs"])
with col3:
    period = st.selectbox("Backtest period", ["1y", "2y", "3y", "5y"], index=1)

st.caption(STRATEGY_DESCRIPTIONS[strategy])

benchmark = st.selectbox("Benchmark", ["^GSPC (S&P 500)", "^IXIC (Nasdaq)", "^FTSE (FTSE 100)"])
benchmark_ticker = benchmark.split(" ")[0]

backtest_cfg = settings.get("backtest", {})
initial_capital = st.number_input("Initial capital", min_value=1000.0, value=float(backtest_cfg.get("initial_capital", 10000.0)), step=500.0)
fee_pct = st.number_input("Fee per trade (%)", min_value=0.0, value=float(backtest_cfg.get("fee_pct", 0.001)) * 100, step=0.01) / 100.0
slippage_pct = st.number_input("Slippage per trade (%)", min_value=0.0, value=float(backtest_cfg.get("slippage_pct", 0.0005)) * 100, step=0.01) / 100.0

POOL_SAMPLE_SIZE = 25


def _get_pool(choice: str) -> list[str]:
    if choice == "S&P 500 (sample)":
        return get_sp500_constituents()[:POOL_SAMPLE_SIZE]
    if choice == "Nasdaq 100 (sample)":
        return get_nasdaq100_constituents()[:POOL_SAMPLE_SIZE]
    if choice == "FTSE 100 (sample)":
        return get_ftse100_constituents()[:POOL_SAMPLE_SIZE]
    return get_popular_etfs()


if st.button("Run backtest", type="primary"):
    pool = _get_pool(pool_choice)
    if not pool:
        st.error("Could not load the selected stock pool (data source unavailable).")
        st.stop()

    with st.spinner("Running backtest..."):
        result = run_backtest(
            strategy_name=strategy,
            pool_tickers=pool,
            benchmark=benchmark_ticker,
            period=period,
            initial_capital=initial_capital,
            fee_pct=fee_pct,
            slippage_pct=slippage_pct,
            rebalance_freq=settings.get("rebalance", {}).get("frequency", "monthly"),
        )

    if result.get("error"):
        st.error(result["error"])
        st.stop()

    s_stats = result["strategy_stats"]
    b_stats = result["benchmark_stats"]

    if result["beat_benchmark"]:
        st.success(f"✅ This strategy BEAT the benchmark ({s_stats['total_return_pct']:.1f}% vs {b_stats['total_return_pct']:.1f}%).")
    else:
        st.warning(f"❌ This strategy did NOT beat the benchmark ({s_stats['total_return_pct']:.1f}% vs {b_stats['total_return_pct']:.1f}%).")

    st.subheader("Equity curve")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=result["equity_curve"].index, y=result["equity_curve"], name="Strategy"))
    fig.add_trace(go.Scatter(x=result["benchmark_curve"].index, y=result["benchmark_curve"], name="Benchmark"))
    fig.update_layout(height=450, margin=dict(l=10, r=10, t=30, b=10))
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Performance statistics")
    stats_cols = st.columns(2)
    with stats_cols[0]:
        st.markdown("**Strategy**")
        st.metric("Total return", fmt_pct(s_stats["total_return_pct"]))
        st.metric("Annualised return", fmt_pct(s_stats["annualised_return_pct"]))
        st.metric("Volatility (annualised)", fmt_pct(s_stats["volatility_pct"]))
        st.metric("Sharpe ratio", f"{s_stats['sharpe_ratio']:.2f}")
        st.metric("Max drawdown", fmt_pct(s_stats["max_drawdown_pct"]))
        st.metric("Win rate (per rebalance period)", fmt_pct(s_stats["win_rate_pct"]))
        st.metric("Avg gain per winning period", fmt_pct(s_stats["avg_gain_pct"]))
        st.metric("Avg loss per losing period", fmt_pct(s_stats["avg_loss_pct"]))
        st.metric("Final value", fmt_money(s_stats["final_value"], "$"))

    with stats_cols[1]:
        st.markdown("**Benchmark**")
        st.metric("Total return", fmt_pct(b_stats["total_return_pct"]))
        st.metric("Annualised return", fmt_pct(b_stats["annualised_return_pct"]))
        st.metric("Volatility (annualised)", fmt_pct(b_stats["volatility_pct"]))
        st.metric("Sharpe ratio", f"{b_stats['sharpe_ratio']:.2f}")
        st.metric("Max drawdown", fmt_pct(b_stats["max_drawdown_pct"]))
        st.metric("Win rate (per rebalance period)", fmt_pct(b_stats["win_rate_pct"]))
        st.metric("Avg gain per winning period", fmt_pct(b_stats["avg_gain_pct"]))
        st.metric("Avg loss per losing period", fmt_pct(b_stats["avg_loss_pct"]))
        st.metric("Final value", fmt_money(b_stats["final_value"], "$"))

    st.subheader("Trade list")
    if result["trade_list"].empty:
        st.info("No trades were executed.")
    else:
        st.dataframe(result["trade_list"], hide_index=True, use_container_width=True)

    st.caption(f"Pool used (after fundamentals filter): {', '.join(result['pool_used'])}")
