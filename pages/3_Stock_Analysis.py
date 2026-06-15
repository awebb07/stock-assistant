"""
Individual Stock Analysis page.

Enter any ticker to see a full breakdown: price chart with moving averages,
RSI, performance, volatility, fundamentals, valuation/growth/profitability
metrics, balance sheet strength, recent news sentiment, and a plain-English
explanation of the score and suggested action.
"""

import plotly.graph_objects as go
import streamlit as st

from modules.alerts import GENERAL_DISCLAIMER
from modules.data_loader import get_price_history
from modules.fundamentals import get_ticker_snapshot
from modules.recommendations import build_recommendation, format_trade_plan_lines
from modules.scoring import compute_overall_score, get_market_condition
from modules.sentiment import get_news_sentiment
from modules.utils import add_to_watchlist, fmt_money, fmt_pct, get_settings, init_database

st.set_page_config(page_title="Stock Analysis", page_icon="📊", layout="wide")
init_database()
settings = get_settings()

st.title("📊 Individual Stock Analysis")
st.warning(GENERAL_DISCLAIMER)

ticker = st.text_input("Enter a ticker (e.g. AAPL, MSFT, VOD.L)", value="AAPL").strip().upper()

if not ticker:
    st.stop()

with st.spinner(f"Fetching data for {ticker}..."):
    snap = get_ticker_snapshot(ticker)
    sentiment = get_news_sentiment(ticker)
    market_condition = get_market_condition(settings.get("general", {}).get("benchmark", "^GSPC"))
    weights = settings.get("scoring", {}).get("weights", {})
    scores = compute_overall_score(snap, market_condition, sentiment, weights)
    hist = get_price_history(ticker, period="1y", interval="1d")

if snap.get("current_price") is None:
    st.error(f"Could not retrieve data for '{ticker}'. Check the ticker symbol (UK tickers often need a '.L' suffix, e.g. VOD.L).")
    st.stop()

currency_symbol = "£" if snap["market"] == "UK" else "$"

st.header(f"{snap['name']} ({ticker})")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Current price", fmt_money(snap["current_price"], currency_symbol))
c2.metric("Sector", snap.get("sector") or "n/a")
c3.metric("Overall score", f"{scores['overall_score']}/100")
c4.metric("Recommendation", scores["recommendation"])

if st.button("➕ Add to my watchlist"):
    add_to_watchlist(ticker)
    st.success(f"{ticker} added to your watchlist.")

st.divider()

# ---------------------------------------------------------------------------
# Price chart with moving averages
# ---------------------------------------------------------------------------
st.subheader("Price chart")
if hist is not None and not hist.empty:
    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=hist.index, open=hist["Open"], high=hist["High"], low=hist["Low"], close=hist["Close"],
        name="Price",
    ))
    ma50 = hist["Close"].rolling(50).mean()
    ma200 = hist["Close"].rolling(200).mean()
    fig.add_trace(go.Scatter(x=hist.index, y=ma50, name="50-day MA", line=dict(width=1)))
    fig.add_trace(go.Scatter(x=hist.index, y=ma200, name="200-day MA", line=dict(width=1)))
    fig.update_layout(height=500, xaxis_rangeslider_visible=False, margin=dict(l=10, r=10, t=30, b=10))
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No price history available for this ticker.")

# ---------------------------------------------------------------------------
# Performance / momentum / volatility / RSI
# ---------------------------------------------------------------------------
st.subheader("Recent performance & risk")
p_cols = st.columns(5)
p_cols[0].metric("1-month", fmt_pct(snap.get("perf_1m")))
p_cols[1].metric("3-month", fmt_pct(snap.get("perf_3m")))
p_cols[2].metric("6-month", fmt_pct(snap.get("perf_6m")))
p_cols[3].metric("Annualised volatility", fmt_pct(snap.get("volatility_annualised") * 100 if snap.get("volatility_annualised") is not None else None))
p_cols[4].metric("Max 1y drawdown", fmt_pct(snap.get("max_drawdown_1y")))

r_cols = st.columns(4)
r_cols[0].metric("RSI (14)", f"{snap['rsi_14']:.1f}" if snap.get("rsi_14") is not None else "n/a")
r_cols[1].metric("Price vs 50-day MA", fmt_pct(snap.get("price_vs_ma50")))
r_cols[2].metric("Price vs 200-day MA", fmt_pct(snap.get("price_vs_ma200")))
r_cols[3].metric("Near 6-month high?", "Yes" if snap.get("is_near_6m_high") else "No")

st.divider()

# ---------------------------------------------------------------------------
# Fundamentals
# ---------------------------------------------------------------------------
st.subheader("Fundamentals")
f_cols = st.columns(4)
f_cols[0].metric("Market cap", fmt_money(snap.get("market_cap"), currency_symbol))
f_cols[1].metric("P/E (trailing)", f"{snap['pe_ratio']:.1f}" if snap.get("pe_ratio") is not None else "n/a")
f_cols[2].metric("Forward P/E", f"{snap['forward_pe']:.1f}" if snap.get("forward_pe") is not None else "n/a")
f_cols[3].metric("Price/Sales", f"{snap['price_to_sales']:.2f}" if snap.get("price_to_sales") is not None else "n/a")

f_cols2 = st.columns(4)
f_cols2[0].metric("Revenue growth", fmt_pct(snap["revenue_growth"] * 100 if snap.get("revenue_growth") is not None else None))
f_cols2[1].metric("Earnings growth", fmt_pct(snap["earnings_growth"] * 100 if snap.get("earnings_growth") is not None else None))
f_cols2[2].metric("Profit margin", fmt_pct(snap["profit_margin"] * 100 if snap.get("profit_margin") is not None else None))
f_cols2[3].metric("Return on equity", fmt_pct(snap["return_on_equity"] * 100 if snap.get("return_on_equity") is not None else None))

f_cols3 = st.columns(4)
f_cols3[0].metric("Operating margin", fmt_pct(snap["operating_margin"] * 100 if snap.get("operating_margin") is not None else None))
f_cols3[1].metric("Debt/Equity", f"{snap['debt_to_equity']:.1f}" if snap.get("debt_to_equity") is not None else "n/a")
f_cols3[2].metric("Current ratio", f"{snap['current_ratio']:.2f}" if snap.get("current_ratio") is not None else "n/a")
f_cols3[3].metric("Dividend yield", fmt_pct(snap["dividend_yield"] * 100 if snap.get("dividend_yield") is not None else None))

st.divider()

# ---------------------------------------------------------------------------
# News sentiment
# ---------------------------------------------------------------------------
st.subheader("Recent news / sentiment (optional, simple keyword-based)")
if sentiment.get("headline_count", 0) > 0:
    st.write(f"Sentiment score: {sentiment['score']:+.2f} (range -1 to +1, based on {sentiment['headline_count']} recent headlines)")
    for h in sentiment.get("sample_headlines", []):
        st.markdown(f"- {h}")
else:
    st.caption("No recent headlines found for this ticker - sentiment treated as neutral.")

st.divider()

# ---------------------------------------------------------------------------
# Reasons, score breakdown, and suggested action
# ---------------------------------------------------------------------------
st.subheader("Reasons to buy / avoid")
positives = [r for r in scores["reason_codes"] if not r.startswith("WARNING")]
warnings_ = [r for r in scores["reason_codes"] if r.startswith("WARNING")]

col_pos, col_neg = st.columns(2)
with col_pos:
    st.markdown("**Reasons to consider it:**")
    for p in positives:
        st.markdown(f"✅ {p}")
with col_neg:
    st.markdown("**Reasons for caution:**")
    if warnings_:
        for w in warnings_:
            st.markdown(f"⚠️ {w}")
    else:
        st.markdown("No specific warning flags raised.")

st.subheader("Final score & suggested action")
rec = build_recommendation(snap | scores, settings)
st.write(f"Overall score: **{scores['overall_score']}/100** -> **{scores['recommendation']}**")
for line in format_trade_plan_lines(rec["plan"], currency_symbol):
    st.markdown(f"- {line}")

st.subheader("Plain-English summary")
st.write(rec["explanation"])
