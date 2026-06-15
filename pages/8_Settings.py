"""
Settings page.

All settings here are stored in SQLite and override config.yaml. Changing
a setting takes effect the next time a scan runs (use "Refresh Universe" /
"Scan Market Now" on the Home page to apply immediately).
"""

import streamlit as st

from modules.utils import (
    add_to_watchlist,
    get_settings,
    get_watchlist,
    init_database,
    remove_from_watchlist,
    set_setting,
)

st.set_page_config(page_title="Settings", page_icon="⚙️", layout="wide")
init_database()
settings = get_settings()

st.title("⚙️ Settings")
st.markdown("Changes are saved immediately. Run a new scan from the Home page to apply them.")

# ---------------------------------------------------------------------------
# Capital & risk
# ---------------------------------------------------------------------------
st.subheader("Capital & risk")

col1, col2 = st.columns(2)
with col1:
    starting_capital = st.number_input(
        "Starting capital", min_value=100.0,
        value=float(settings["capital"]["starting_capital"]), step=500.0,
    )
    risk_level = st.selectbox(
        "Risk level", ["low", "medium", "high"],
        index=["low", "medium", "high"].index(settings["risk"]["risk_level"]),
    )
    max_risk_per_trade = st.slider("Maximum risk per trade (%)", 0.1, 5.0, float(settings["risk"]["max_risk_per_trade_pct"]), step=0.1)
    max_position_size = st.slider("Maximum position size (%)", 1.0, 50.0, float(settings["risk"]["max_position_size_pct"]), step=1.0)

with col2:
    max_sector_exposure = st.slider("Maximum sector exposure (%)", 5.0, 100.0, float(settings["risk"]["max_sector_exposure_pct"]), step=5.0)
    stop_loss_atr = st.slider("Stop-loss distance (x ATR)", 0.5, 5.0, float(settings["risk"]["stop_loss_atr_multiple"]), step=0.5)
    take_profit_rr = st.slider("Take-profit distance (x risk, i.e. risk/reward)", 1.0, 5.0, float(settings["risk"]["take_profit_rr_multiple"]), step=0.5)
    benchmark = st.selectbox(
        "Benchmark",
        ["^GSPC", "^IXIC", "^FTSE"],
        index=["^GSPC", "^IXIC", "^FTSE"].index(settings["general"]["benchmark"]) if settings["general"]["benchmark"] in ["^GSPC", "^IXIC", "^FTSE"] else 0,
    )

st.divider()

# ---------------------------------------------------------------------------
# Markets
# ---------------------------------------------------------------------------
st.subheader("Markets & universe")

markets = settings["markets"]
col3, col4 = st.columns(2)
with col3:
    include_us = st.checkbox("Include US stocks", value=markets["include_us"])
    include_uk = st.checkbox("Include UK stocks", value=markets["include_uk"])
    include_etfs = st.checkbox("Include ETFs", value=markets["include_etfs"])
    large_caps_only = st.checkbox("Large caps only", value=markets["large_caps_only"])
    include_mid_caps = st.checkbox("Include mid caps", value=markets["include_mid_caps"])

with col4:
    min_market_cap = st.number_input("Minimum market cap", min_value=0, value=int(markets["min_market_cap"]), step=100_000_000, format="%d")
    min_avg_volume = st.number_input("Minimum average daily volume", min_value=0, value=int(markets["min_avg_volume"]), step=10_000, format="%d")
    exclude_penny_stocks = st.checkbox("Exclude penny stocks", value=markets["exclude_penny_stocks"])
    exclude_high_volatility = st.checkbox("Exclude highly volatile stocks", value=markets["exclude_high_volatility"])
    max_candidates = st.number_input("Maximum candidates to scan per run", min_value=10, max_value=300, value=int(settings["discovery"]["max_candidates_per_run"]), step=10)

st.divider()

# ---------------------------------------------------------------------------
# Discovery sources
# ---------------------------------------------------------------------------
st.subheader("Discovery sources")
sources = settings["discovery"]["sources"]
src_cols = st.columns(5)
sp500 = src_cols[0].checkbox("S&P 500", value=sources.get("sp500", True))
nasdaq100 = src_cols[1].checkbox("Nasdaq 100", value=sources.get("nasdaq100", True))
ftse100 = src_cols[2].checkbox("FTSE 100", value=sources.get("ftse100", True))
ftse250 = src_cols[3].checkbox("FTSE 250", value=sources.get("ftse250", False))
popular_etfs = src_cols[4].checkbox("Popular ETFs", value=sources.get("popular_etfs", True))

st.divider()

# ---------------------------------------------------------------------------
# Rebalancing
# ---------------------------------------------------------------------------
st.subheader("Rebalancing")
rebalance_freq = st.selectbox(
    "Rebalance frequency", ["monthly", "quarterly", "manual"],
    index=["monthly", "quarterly", "manual"].index(settings["rebalance"]["frequency"]),
)

st.divider()

# ---------------------------------------------------------------------------
# Save button
# ---------------------------------------------------------------------------
if st.button("Save settings", type="primary"):
    set_setting("capital.starting_capital", starting_capital)
    set_setting("risk.risk_level", risk_level)
    set_setting("risk.max_risk_per_trade_pct", max_risk_per_trade)
    set_setting("risk.max_position_size_pct", max_position_size)
    set_setting("risk.max_sector_exposure_pct", max_sector_exposure)
    set_setting("risk.stop_loss_atr_multiple", stop_loss_atr)
    set_setting("risk.take_profit_rr_multiple", take_profit_rr)
    set_setting("general.benchmark", benchmark)

    set_setting("markets.include_us", include_us)
    set_setting("markets.include_uk", include_uk)
    set_setting("markets.include_etfs", include_etfs)
    set_setting("markets.large_caps_only", large_caps_only)
    set_setting("markets.include_mid_caps", include_mid_caps)
    set_setting("markets.min_market_cap", min_market_cap)
    set_setting("markets.min_avg_volume", min_avg_volume)
    set_setting("markets.exclude_penny_stocks", exclude_penny_stocks)
    set_setting("markets.exclude_high_volatility", exclude_high_volatility)

    set_setting("discovery.max_candidates_per_run", max_candidates)
    set_setting("discovery.sources.sp500", sp500)
    set_setting("discovery.sources.nasdaq100", nasdaq100)
    set_setting("discovery.sources.ftse100", ftse100)
    set_setting("discovery.sources.ftse250", ftse250)
    set_setting("discovery.sources.popular_etfs", popular_etfs)

    set_setting("rebalance.frequency", rebalance_freq)

    st.success("Settings saved. Run a new scan from the Home page to apply them.")
    if "scan_result" in st.session_state:
        del st.session_state["scan_result"]

st.divider()

# ---------------------------------------------------------------------------
# Watchlist
# ---------------------------------------------------------------------------
st.subheader("Personal watchlist (optional)")
st.caption("Tickers here are always included in the candidate universe, in addition to the automatic discovery sources.")

watchlist = get_watchlist()
new_ticker = st.text_input("Add a ticker to your watchlist (e.g. TSLA, BP.L)")
add_col, _ = st.columns([1, 4])
if add_col.button("Add to watchlist"):
    if new_ticker.strip():
        add_to_watchlist(new_ticker.strip())
        st.success(f"Added {new_ticker.strip().upper()}.")
        if "scan_result" in st.session_state:
            del st.session_state["scan_result"]
        st.rerun()

if watchlist:
    for t in watchlist:
        wc1, wc2 = st.columns([4, 1])
        wc1.write(t)
        if wc2.button("Remove", key=f"remove_{t}"):
            remove_from_watchlist(t)
            if "scan_result" in st.session_state:
                del st.session_state["scan_result"]
            st.rerun()
else:
    st.caption("No watchlist tickers added yet.")
