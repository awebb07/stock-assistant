"""
Market Discovery page.

Shows how the candidate universe was built: where tickers came from, what
filters were applied, what was excluded and why, and the final candidate
table.
"""

import streamlit as st

from modules.market_discovery import get_or_run_scan, get_raw_universe
from modules.utils import get_settings, init_database

st.set_page_config(page_title="Market Discovery", page_icon="🛰️", layout="wide")
init_database()
settings = get_settings()

st.title("🛰️ Market Discovery Engine")
st.markdown(
    "This page shows how the platform automatically builds its candidate "
    "universe from free, public data sources - no tickers are hand-picked."
)

refresh = st.button("🔄 Refresh Universe", type="primary")
scan_result = get_or_run_scan(settings, force_refresh=refresh)

universe_df = scan_result["universe_df"]
excluded_df = scan_result["excluded_df"]
counts = scan_result["counts"]

st.subheader("Sources included this run")
markets_cfg = settings.get("markets", {})
sources_cfg = settings.get("discovery", {}).get("sources", {})
included_sources = []
if sources_cfg.get("sp500") and markets_cfg.get("include_us"):
    included_sources.append("S&P 500 (Wikipedia)")
if sources_cfg.get("nasdaq100") and markets_cfg.get("include_us"):
    included_sources.append("Nasdaq 100 (Wikipedia)")
if sources_cfg.get("ftse100") and markets_cfg.get("include_uk"):
    included_sources.append("FTSE 100 (Wikipedia)")
if sources_cfg.get("ftse250") and markets_cfg.get("include_uk"):
    included_sources.append("FTSE 250 (Wikipedia)")
if sources_cfg.get("popular_etfs") and markets_cfg.get("include_etfs"):
    included_sources.append("Popular ETFs (fixed list)")
if sources_cfg.get("watchlist"):
    included_sources.append("Personal watchlist")

st.write(", ".join(included_sources) if included_sources else "No sources enabled - check Settings.")

st.divider()

st.subheader("Summary")
cols = st.columns(4)
cols[0].metric("Tickers discovered (raw)", scan_result["raw_universe_size"])
cols[1].metric("Tickers scanned in detail", scan_result["scanned_count"])
cols[2].metric("Final candidates", counts["candidates_final"])
cols[3].metric("Excluded", len(excluded_df))

cols2 = st.columns(3)
cols2[0].metric("US stocks in universe", counts["us_count"])
cols2[1].metric("UK stocks in universe", counts["uk_count"])
cols2[2].metric("ETF candidates", counts["etf_count"])

cols3 = st.columns(3)
cols3[0].metric("Removed: low liquidity", counts["removed_low_liquidity"])
cols3[1].metric("Removed: missing data", counts["removed_missing_data"])
cols3[2].metric("Removed: excessive risk", counts["removed_excessive_risk"])

st.divider()

st.subheader("Filters currently applied")
st.markdown(
    f"""
- Exclude penny stocks (below {markets_cfg.get('penny_stock_price_threshold', 1.0)}): **{markets_cfg.get('exclude_penny_stocks', True)}**
- Minimum average daily volume: **{markets_cfg.get('min_avg_volume', 200000):,}**
- Minimum market cap: **{markets_cfg.get('min_market_cap', 1_000_000_000):,}**
- Large caps only: **{markets_cfg.get('large_caps_only', False)}**
- Include mid caps: **{markets_cfg.get('include_mid_caps', True)}**
- Exclude high volatility (>{markets_cfg.get('max_annualised_volatility', 0.8):.0%}): **{markets_cfg.get('exclude_high_volatility', False)}**
- Maximum candidates per run: **{settings.get('discovery', {}).get('max_candidates_per_run', 60)}**
"""
)

st.divider()

st.subheader("Final candidate universe")
if universe_df.empty:
    st.info("No candidates passed the filters this run. Try widening your filters in Settings.")
else:
    display_cols = [
        "ticker", "name", "market", "sector", "current_price", "overall_score",
        "recommendation", "source",
    ]
    available_cols = [c for c in display_cols if c in universe_df.columns]
    st.dataframe(universe_df[available_cols], hide_index=True, use_container_width=True)

st.divider()

st.subheader("Excluded tickers (and why)")
if excluded_df.empty:
    st.info("Nothing was excluded this run.")
else:
    st.dataframe(excluded_df, hide_index=True, use_container_width=True)

st.caption(
    "Ticker lists are cached locally for up to "
    f"{settings.get('discovery', {}).get('cache_ttl_hours', 24)} hours to avoid "
    "repeatedly scraping public sources. Use 'Refresh Universe' to force a fresh pull."
)
