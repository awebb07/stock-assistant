"""
Portfolio Builder page.

Given a starting amount of money, suggests a diversified portfolio from the
current candidate universe, respecting position-size and sector-exposure
limits, and explaining why each position is included. Suggestions only -
nothing is bought automatically.
"""

import streamlit as st

from modules.alerts import GENERAL_DISCLAIMER
from modules.market_discovery import get_or_run_scan
from modules.portfolio import build_portfolio
from modules.utils import fmt_money, fmt_pct, get_settings, init_database

st.set_page_config(page_title="Portfolio Builder", page_icon="🧩", layout="wide")
init_database()
settings = get_settings()

st.title("🧩 Portfolio Builder")
st.warning(GENERAL_DISCLAIMER)

st.markdown(
    "Enter an amount of money and this page will suggest a diversified set "
    "of holdings from the current candidate universe, respecting your "
    "position-size and sector-exposure limits from Settings."
)

capital = st.number_input(
    "Amount to invest",
    min_value=100.0,
    value=float(settings.get("capital", {}).get("starting_capital", 10000.0)),
    step=500.0,
)

scan_result = get_or_run_scan(settings, force_refresh=False)
universe_df = scan_result["universe_df"]

result = build_portfolio(universe_df, settings, capital)

for w in result["warnings"]:
    st.warning(w)

if result["holdings"]:
    summary = result["summary"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Holdings", summary["num_holdings"])
    c2.metric("ETF allocation", fmt_pct(summary["etf_allocation_pct"]))
    c3.metric("Stock allocation", fmt_pct(summary["stock_allocation_pct"]))
    c4.metric("Unallocated cash", fmt_pct(summary["cash_pct"]))

    st.subheader("Suggested holdings")
    rows = []
    for h in result["holdings"]:
        rows.append({
            "Ticker": h["ticker"],
            "Name": h["name"],
            "Type": "ETF" if h["is_etf"] else "Stock",
            "Sector": h["sector"],
            "Weight %": h["weight_pct"],
            "Allocation": fmt_money(h["allocation_value"], "£"),
            "Approx. shares/units": h["shares"],
            "Why included": h["reason"],
        })
    st.dataframe(rows, hide_index=True, use_container_width=True)

    st.subheader("Sector breakdown")
    sector_rows = [{"Sector": k, "Weight %": v} for k, v in summary["sector_breakdown"].items()]
    st.dataframe(sector_rows, hide_index=True, use_container_width=True)

    st.caption(
        f"Maximum position size: {settings.get('risk', {}).get('max_position_size_pct', 10)}% | "
        f"Maximum sector exposure: {settings.get('risk', {}).get('max_sector_exposure_pct', 25)}% | "
        f"Risk level: {settings.get('risk', {}).get('risk_level', 'medium')}"
    )
else:
    st.info("No suggested portfolio could be built right now. Try running a market scan first (Home page).")
