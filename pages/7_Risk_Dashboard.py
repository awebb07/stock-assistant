"""
Risk Dashboard page.

Shows portfolio concentration risk, sector exposure, volatility, drawdown,
risk per trade, current market trend, and warnings if the portfolio looks
too aggressive or too concentrated.

Holdings are entered manually here (this platform does not connect to a
broker account).
"""

import streamlit as st

from modules.alerts import GENERAL_DISCLAIMER
from modules.risk import build_risk_report, get_portfolio_holdings, set_portfolio_holdings
from modules.utils import fmt_money, fmt_pct, get_settings, init_database

st.set_page_config(page_title="Risk Dashboard", page_icon="🛡️", layout="wide")
init_database()
settings = get_settings()

st.title("🛡️ Risk Dashboard")
st.warning(GENERAL_DISCLAIMER)

st.markdown(
    "Enter your current holdings below (this is manual - the platform does "
    "not connect to any broker account). The dashboard will then show your "
    "concentration risk, sector exposure, and any risk-limit warnings."
)

# ---------------------------------------------------------------------------
# Manual holdings editor
# ---------------------------------------------------------------------------
st.subheader("Your holdings")

existing = get_portfolio_holdings()
default_rows = existing if existing else [{"ticker": "", "shares": 0.0, "avg_cost": 0.0}]

edited = st.data_editor(
    default_rows,
    num_rows="dynamic",
    column_config={
        "ticker": st.column_config.TextColumn("Ticker"),
        "shares": st.column_config.NumberColumn("Shares", min_value=0.0),
        "avg_cost": st.column_config.NumberColumn("Average cost", min_value=0.0),
    },
    use_container_width=True,
    key="holdings_editor",
)

if st.button("Save holdings", type="primary"):
    set_portfolio_holdings(edited)
    st.success("Holdings saved.")
    st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# Risk report
# ---------------------------------------------------------------------------
report = build_risk_report(settings)

mc = report["market_condition"]
st.subheader("Current market trend")
mc_cols = st.columns(3)
mc_cols[0].metric("Benchmark", mc.get("benchmark", "n/a"))
mc_cols[1].metric("Trend", mc.get("label", "Unknown"))
mc_cols[2].metric("Market condition score", f"{mc.get('score', 'n/a')}/100")

if not report["has_holdings"]:
    for w in report["warnings"]:
        st.info(w)
    st.stop()

summary = report["summary"]
st.subheader("Portfolio summary")
s_cols = st.columns(4)
s_cols[0].metric("Total value", fmt_money(summary["total_value"], "£"))
s_cols[1].metric("Holdings", summary["num_holdings"])
s_cols[2].metric("Largest position", fmt_pct(summary["largest_position_pct"]))
s_cols[3].metric(
    "Largest sector",
    f"{summary.get('largest_sector', 'n/a')}",
    fmt_pct(summary.get("largest_sector_pct", 0)),
)

if summary.get("portfolio_volatility") is not None:
    st.metric("Estimated portfolio volatility (annualised)", fmt_pct(summary["portfolio_volatility"] * 100))

st.subheader("Holdings breakdown")
display_rows = []
for r in report["rows"]:
    display_rows.append({
        "Ticker": r["ticker"],
        "Name": r["name"],
        "Sector": r["sector"],
        "Shares": r["shares"],
        "Avg cost": r["avg_cost"],
        "Current price": r["current_price"],
        "Value": round(r["value"], 2),
        "Weight %": round(r["weight_pct"], 2),
        "P&L %": fmt_pct(r["pnl_pct"]),
        "Volatility": fmt_pct(r["volatility"] * 100 if r["volatility"] is not None else None),
        "Max DD 1y": fmt_pct(r["max_drawdown_1y"]),
        "Beta": r["beta"],
    })
st.dataframe(display_rows, hide_index=True, use_container_width=True)

st.subheader("Sector exposure")
sector_rows = [{"Sector": k, "Weight %": round(v, 2)} for k, v in report["sector_exposure"].items()]
st.dataframe(sector_rows, hide_index=True, use_container_width=True)
st.bar_chart(report["sector_exposure"])

st.subheader("Warnings")
for w in report["warnings"]:
    if "No risk limit" in w:
        st.info(w)
    else:
        st.warning(w)

st.divider()

st.subheader("Risk-management rules currently in effect")
risk_cfg = settings.get("risk", {})
st.markdown(
    f"""
- Maximum risk per trade: **{risk_cfg.get('max_risk_per_trade_pct', 1.0)}%** of portfolio
- Maximum position size: **{risk_cfg.get('max_position_size_pct', 10.0)}%** of portfolio
- Maximum sector exposure: **{risk_cfg.get('max_sector_exposure_pct', 25.0)}%** of portfolio
- Stop-loss distance: **{risk_cfg.get('stop_loss_atr_multiple', 2.0)}x ATR**
- Take-profit distance: **{risk_cfg.get('take_profit_rr_multiple', 2.5)}x risk** (risk/reward)
"""
)
