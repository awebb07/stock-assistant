"""
Best Ticker Now page - the most important page in the platform.

Shows the single best ticker right now (if any passes the rules), its full
trade plan, and the top 3 alternatives. Never forces a recommendation - if
nothing qualifies, says so plainly.
"""

import streamlit as st

from modules.alerts import GENERAL_DISCLAIMER, NO_CANDIDATE_MESSAGE, market_trend_warning
from modules.market_discovery import get_or_run_scan
from modules.recommendations import format_trade_plan_lines, get_top_recommendations
from modules.utils import fmt_money, fmt_pct, get_settings, init_database

st.set_page_config(page_title="Best Ticker Now", page_icon="🏆", layout="wide")
init_database()
settings = get_settings()

st.title("🏆 Best Ticker Now")
st.warning(GENERAL_DISCLAIMER)

col1, col2 = st.columns([1, 3])
with col1:
    run_clicked = st.button("Find Best Ticker Now", type="primary", use_container_width=True)

scan_result = get_or_run_scan(settings, force_refresh=run_clicked)
universe_df = scan_result["universe_df"]
market_condition = scan_result["market_condition"]

trend_warning = market_trend_warning(market_condition)
if trend_warning:
    st.warning(trend_warning)

top_recs = get_top_recommendations(universe_df, settings, top_n=3)

if not top_recs:
    st.info(NO_CANDIDATE_MESSAGE)
    st.markdown(
        "This can happen when the market is weak, when nothing in the "
        "candidate universe currently meets the quality/valuation/momentum "
        "bar, or when the universe itself is small. Try 'Refresh Universe' "
        "on the Home page, or widen your filters on the Settings page."
    )
    st.stop()

best = top_recs[0]
currency_symbol = "£" if best["market"] == "UK" else "$"
plan = best["plan"]
scores = best["scores"]

st.header(f"{best['ticker']} - {best['name']}")

m_cols = st.columns(5)
m_cols[0].metric("Current price", fmt_money(best["current_price"], currency_symbol))
m_cols[1].metric("Overall score", f"{scores['overall_score']}/100")
m_cols[2].metric("Recommendation", scores["recommendation"])
m_cols[3].metric("Action", plan["action"].upper())
m_cols[4].metric("Time horizon", plan["time_horizon"])

st.caption(f"Discovered via: {best['source']}")

st.subheader("Why this is the best ticker right now")
st.write(best["explanation"])

st.divider()

plan_col, score_col = st.columns([1.4, 1])

with plan_col:
    st.subheader("Trade plan (instructions, not an order)")
    for line in format_trade_plan_lines(plan, currency_symbol):
        st.markdown(f"- {line}")

with score_col:
    st.subheader("Score breakdown")
    score_labels = {
        "valuation_score": "Valuation",
        "growth_score": "Growth",
        "profitability_score": "Profitability",
        "balance_sheet_score": "Balance sheet",
        "momentum_score": "Momentum",
        "risk_score": "Risk (higher = safer)",
        "market_condition_score": "Market condition",
        "sentiment_score": "Sentiment",
    }
    for key, label in score_labels.items():
        val = scores.get(key)
        if val is not None:
            st.progress(val / 100.0, text=f"{label}: {val:.0f}/100")
        else:
            st.caption(f"{label}: not available")

st.divider()

st.subheader("Key positive factors")
for p in best["key_positives"]:
    st.markdown(f"✅ {p}")

st.subheader("Key warning signs")
if best["key_warnings"]:
    for w in best["key_warnings"]:
        st.markdown(f"⚠️ {w}")
else:
    st.markdown("No specific warning flags were raised for this ticker.")

st.subheader("What would invalidate this idea")
st.write(plan["invalidation"])

st.subheader("When to re-check")
st.write(plan["review_trigger"])

st.divider()

st.subheader("Top 3 alternatives")
for i, rec in enumerate(top_recs, start=1):
    with st.expander(f"#{i}: {rec['ticker']} - {rec['name']} (score {rec['scores']['overall_score']}/100, {rec['scores']['recommendation']})"):
        cur = "£" if rec["market"] == "UK" else "$"
        st.write(rec["explanation"])
        for line in format_trade_plan_lines(rec["plan"], cur):
            st.markdown(f"- {line}")
        st.markdown("**Key positives:** " + ("; ".join(rec["key_positives"]) or "n/a"))
        if rec["key_warnings"]:
            st.markdown("**Warnings:** " + "; ".join(rec["key_warnings"]))
