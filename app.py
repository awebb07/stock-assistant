"""
app.py
======
Home page for the Stock Market Investment Assistant.

IMPORTANT: This platform does NOT place trades and does NOT connect to a
broker. It only researches the market and produces suggestions for a human
to review. All final investment decisions are yours.
"""

import streamlit as st

from modules.alerts import GENERAL_DISCLAIMER, NO_CANDIDATE_MESSAGE, market_trend_warning
from modules.market_discovery import get_or_run_scan
from modules.recommendations import get_top_recommendations
from modules.risk import build_risk_report
from modules.utils import fmt_money, fmt_pct, get_settings, init_database

st.set_page_config(page_title="Stock Market Investment Assistant", page_icon="📈", layout="wide")

init_database()
settings = get_settings()

st.title("📈 Stock Market Investment Assistant")
st.warning(GENERAL_DISCLAIMER)

st.markdown(
    "This dashboard analyses the market, ranks stocks, and gives you a "
    "research-based plan. **It never places trades for you** - you decide "
    "what (if anything) to do manually."
)

# ---------------------------------------------------------------------------
# Top action buttons
# ---------------------------------------------------------------------------
col1, col2, col3 = st.columns([1, 1, 2])
with col1:
    scan_clicked = st.button("🔍 Scan Market Now", type="primary", use_container_width=True)
with col2:
    refresh_clicked = st.button("🔄 Refresh Universe", use_container_width=True)

if refresh_clicked:
    get_or_run_scan(settings, force_refresh=True)
    st.success("Universe refreshed from live data.")
elif scan_clicked:
    get_or_run_scan(settings, force_refresh=True)
    st.success("Market scan complete.")

# Run an initial (cached) scan if nothing has run this session yet, so the
# Home page always has something to show.
if "scan_result" not in st.session_state:
    st.info("Running an initial market scan with cached/free data... (press 'Scan Market Now' any time to refresh)")
    get_or_run_scan(settings, force_refresh=False)

scan_result = st.session_state.get("scan_result")

st.divider()

# ---------------------------------------------------------------------------
# Market condition summary
# ---------------------------------------------------------------------------
st.subheader("Market condition summary")

market_condition = scan_result.get("market_condition", {}) if scan_result else {}
mc_cols = st.columns(3)
mc_cols[0].metric("Benchmark", market_condition.get("benchmark", "n/a"))
mc_cols[1].metric("Market trend", market_condition.get("label", "Unknown"))
mc_cols[2].metric("Market condition score", f"{market_condition.get('score', 'n/a')}/100")

trend_warning = market_trend_warning(market_condition)
if trend_warning:
    st.warning(trend_warning)

st.divider()

# ---------------------------------------------------------------------------
# Portfolio overview
# ---------------------------------------------------------------------------
st.subheader("Portfolio overview")

risk_report = build_risk_report(settings)
if risk_report["has_holdings"]:
    summary = risk_report["summary"]
    p_cols = st.columns(4)
    p_cols[0].metric("Portfolio value", fmt_money(summary["total_value"], "£"))
    p_cols[1].metric("Holdings", summary["num_holdings"])
    p_cols[2].metric("Largest position", fmt_pct(summary["largest_position_pct"]))
    p_cols[3].metric("Largest sector", f"{summary.get('largest_sector', 'n/a')} ({fmt_pct(summary.get('largest_sector_pct', 0))})")

    for w in risk_report["warnings"]:
        st.warning(w) if "No risk limit" not in w else st.info(w)
else:
    st.info("No portfolio holdings recorded yet. Add them on the Risk Dashboard page to see an overview here.")

st.divider()

# ---------------------------------------------------------------------------
# Best ticker today + top 3
# ---------------------------------------------------------------------------
st.subheader("Best ticker today")

universe_df = scan_result.get("universe_df") if scan_result else None
top_recs = get_top_recommendations(universe_df, settings, top_n=3) if universe_df is not None else []

if not top_recs:
    st.info(NO_CANDIDATE_MESSAGE)
else:
    best = top_recs[0]
    b_cols = st.columns([1, 2, 1, 1, 1])
    b_cols[0].metric("Ticker", best["ticker"])
    b_cols[1].metric("Name", best["name"])
    b_cols[2].metric("Price", fmt_money(best["current_price"], "£" if best["market"] == "UK" else "$"))
    b_cols[3].metric("Score", f"{best['scores']['overall_score']}/100")
    b_cols[4].metric("Action", best["plan"]["action"].upper())

    st.write(best["explanation"])
    st.caption("See the 'Best Ticker Now' page for the full trade plan, alternatives, and detailed reasoning.")

    if len(top_recs) > 1:
        st.markdown("**Top 3 ranked candidates:**")
        table_rows = []
        for r in top_recs:
            table_rows.append({
                "Ticker": r["ticker"],
                "Name": r["name"],
                "Score": r["scores"]["overall_score"],
                "Recommendation": r["scores"]["recommendation"],
                "Action": r["plan"]["action"],
            })
        st.dataframe(table_rows, hide_index=True, use_container_width=True)

st.divider()
st.caption(
    "Data sources: Wikipedia (index constituents), Yahoo Finance via yfinance "
    "(prices & fundamentals), Yahoo Finance RSS (news sentiment). "
    "All data may be delayed and is provided 'as is'."
)
