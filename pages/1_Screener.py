"""
Stock Screener page.

Lets the user filter the current candidate universe by market, sector,
market cap, valuation, growth, dividend yield, momentum, volatility,
overall score and recommendation label.
"""

import streamlit as st

from modules.market_discovery import get_or_run_scan
from modules.utils import get_settings, init_database

st.set_page_config(page_title="Stock Screener", page_icon="🔎", layout="wide")
init_database()
settings = get_settings()

st.title("🔎 Stock Screener")
st.markdown("Filter and explore the current candidate universe.")

scan_result = get_or_run_scan(settings, force_refresh=False)
df = scan_result["universe_df"]

if df.empty:
    st.info("No candidates available. Visit the Home or Market Discovery page and run a scan first.")
    st.stop()

st.sidebar.header("Screener filters")

markets = sorted(df["market"].dropna().unique().tolist())
sectors = sorted(df["sector"].dropna().unique().tolist())
recommendations = sorted(df["recommendation"].dropna().unique().tolist())

f_market = st.sidebar.multiselect("Market", markets, default=markets)
f_sector = st.sidebar.multiselect("Sector", sectors, default=sectors)
f_recommendation = st.sidebar.multiselect("Recommendation", recommendations, default=recommendations)

min_cap, max_cap = float(df["market_cap"].min()), float(df["market_cap"].max())
f_market_cap = st.sidebar.slider(
    "Market cap range", min_value=min_cap, max_value=max_cap, value=(min_cap, max_cap), format="%.0f"
)

pe_series = df["pe_ratio"].dropna()
if not pe_series.empty:
    f_pe = st.sidebar.slider("Max P/E ratio", 0.0, float(max(pe_series.max(), 1)), float(max(pe_series.max(), 1)))
else:
    f_pe = None

f_div_yield = st.sidebar.slider("Min dividend yield (%)", 0.0, 10.0, 0.0, step=0.5)

f_score = st.sidebar.slider("Minimum overall score", 0, 100, 0)

f_momentum = st.sidebar.slider("Minimum momentum score", 0, 100, 0)
f_volatility_max = st.sidebar.slider("Max annualised volatility (%)", 0, 150, 150)

# --- Apply filters ---
filtered = df.copy()
filtered = filtered[filtered["market"].isin(f_market)]
filtered = filtered[filtered["sector"].isin(f_sector) | filtered["sector"].isna()]
filtered = filtered[filtered["recommendation"].isin(f_recommendation)]
filtered = filtered[(filtered["market_cap"] >= f_market_cap[0]) & (filtered["market_cap"] <= f_market_cap[1])]

if f_pe is not None:
    filtered = filtered[(filtered["pe_ratio"].isna()) | (filtered["pe_ratio"] <= f_pe)]

if f_div_yield > 0:
    filtered = filtered[(filtered["dividend_yield"].fillna(0) * 100) >= f_div_yield]

filtered = filtered[filtered["overall_score"] >= f_score]
filtered = filtered[(filtered["momentum_score"].fillna(0)) >= f_momentum]
filtered = filtered[(filtered["volatility_annualised"].fillna(0) * 100) <= f_volatility_max]

st.subheader(f"Results: {len(filtered)} / {len(df)} candidates")

if filtered.empty:
    st.info("No candidates match these filters.")
    st.stop()

display = filtered.copy()
display["short_reason"] = display["reason_codes"].apply(
    lambda codes: next((c for c in codes if not str(c).startswith("WARNING")), (codes[0] if codes else ""))
)

display_cols = {
    "ticker": "Ticker",
    "name": "Company",
    "sector": "Sector",
    "current_price": "Price",
    "overall_score": "Overall",
    "valuation_score": "Valuation",
    "growth_score": "Growth",
    "profitability_score": "Profitability",
    "momentum_score": "Momentum",
    "risk_score": "Risk (higher=safer)",
    "recommendation": "Recommendation",
    "short_reason": "Short reason",
    "source": "Source",
}
available = {k: v for k, v in display_cols.items() if k in display.columns}
display = display[list(available.keys())].rename(columns=available)

st.dataframe(display, hide_index=True, use_container_width=True)

st.download_button(
    "Download results as CSV",
    display.to_csv(index=False),
    file_name="screener_results.csv",
    mime="text/csv",
)
