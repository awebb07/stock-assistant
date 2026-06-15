"""
Paper Trading page.

Simulated trading ONLY - no real money, no broker connection. The platform
suggests trades (from the candidate universe); you decide whether to
accept (open a paper position) or skip. Tracks open/closed positions, P&L,
win rate, and keeps a journal of why each trade was suggested.
"""

import streamlit as st

from modules.alerts import GENERAL_DISCLAIMER
from modules.data_loader import get_fast_info
from modules.market_discovery import get_or_run_scan
from modules.paper_trading import (
    close_paper_trade,
    compute_performance,
    get_account_cash,
    get_closed_trades,
    get_open_trades,
    open_paper_trade,
    reset_account,
)
from modules.recommendations import get_top_recommendations
from modules.utils import fmt_money, fmt_pct, get_settings, init_database

st.set_page_config(page_title="Paper Trading", page_icon="🧾", layout="wide")
init_database()
settings = get_settings()

st.title("🧾 Paper Trading (Simulation Only)")
st.warning(GENERAL_DISCLAIMER)
st.info("This page simulates trades with fake money. No real orders are ever placed.")

cash = get_account_cash()
perf = compute_performance(settings.get("paper_trading", {}).get("starting_capital", 10000.0))

c1, c2, c3, c4 = st.columns(4)
c1.metric("Paper cash available", fmt_money(cash, "£"))
c2.metric("Realised P&L", fmt_money(perf["realised_pnl"], "£"))
c3.metric("Closed trades", perf["total_closed_trades"])
c4.metric("Win rate", fmt_pct(perf["win_rate_pct"]))

with st.expander("Reset paper account"):
    new_capital = st.number_input("Starting capital", min_value=100.0, value=float(settings.get("paper_trading", {}).get("starting_capital", 10000.0)), step=500.0)
    if st.button("Reset account (clears all paper trades)"):
        reset_account(new_capital)
        st.success("Paper trading account reset.")
        st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# Suggested trades
# ---------------------------------------------------------------------------
st.subheader("Suggested trades (accept or reject manually)")

scan_result = get_or_run_scan(settings, force_refresh=False)
universe_df = scan_result["universe_df"]
top_recs = get_top_recommendations(universe_df, settings, top_n=3)

if not top_recs:
    st.info("No good candidate found today based on the current rules - nothing to suggest.")
else:
    for rec in top_recs:
        plan = rec["plan"]
        if plan["action"] not in ("buy now", "wait for pullback"):
            continue
        with st.container(border=True):
            st.markdown(f"**{rec['ticker']} - {rec['name']}** | Score: {rec['scores']['overall_score']}/100 | {rec['scores']['recommendation']} | Action: {plan['action'].upper()}")
            st.caption(rec["explanation"])

            entry_default = plan["entry_zone"][1] if plan["entry_zone"] else rec["current_price"]
            shares_default = plan["position_size_shares"] or 0.0

            cols = st.columns([1, 1, 1, 1])
            entry_price = cols[0].number_input(f"Entry price ({rec['ticker']})", value=float(entry_default or 0.0), key=f"entry_{rec['ticker']}")
            shares = cols[1].number_input(f"Shares ({rec['ticker']})", value=float(shares_default), key=f"shares_{rec['ticker']}")
            cols[2].metric("Stop-loss", fmt_money(plan["stop_loss"], "£"))
            cols[3].metric("Take-profit", fmt_money(plan["take_profit"], "£"))

            b1, b2 = st.columns(2)
            with b1:
                if st.button(f"✅ Accept & open paper trade ({rec['ticker']})", key=f"accept_{rec['ticker']}"):
                    reason = "; ".join(rec["key_positives"]) or rec["explanation"]
                    ok, msg = open_paper_trade(
                        rec["ticker"], "LONG", shares, entry_price,
                        plan["stop_loss"], plan["take_profit"], reason,
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
            with b2:
                if st.button(f"❌ Reject ({rec['ticker']})", key=f"reject_{rec['ticker']}"):
                    st.info(f"Skipped {rec['ticker']}. No paper trade opened.")

st.divider()

# ---------------------------------------------------------------------------
# Open positions
# ---------------------------------------------------------------------------
st.subheader("Open positions")
open_df = get_open_trades()
if open_df.empty:
    st.info("No open paper positions.")
else:
    for _, row in open_df.iterrows():
        with st.container(border=True):
            fast = get_fast_info(row["ticker"])
            current_price = fast.get("last_price") or row["entry_price"]
            pnl_pct = (current_price - row["entry_price"]) / row["entry_price"] * 100.0 if row["direction"] == "LONG" else (row["entry_price"] - current_price) / row["entry_price"] * 100.0

            cols = st.columns([1, 1, 1, 1, 1, 1])
            cols[0].metric("Ticker", row["ticker"])
            cols[1].metric("Shares", f"{row['shares']:.4f}")
            cols[2].metric("Entry", fmt_money(row["entry_price"], "£"))
            cols[3].metric("Current", fmt_money(current_price, "£"))
            cols[4].metric("Unrealised P&L", fmt_pct(pnl_pct))
            cols[5].metric("Stop / Target", f"{fmt_money(row['stop_loss'], '£')} / {fmt_money(row['take_profit'], '£')}")

            st.caption(f"Reason for trade: {row['reason']}")

            close_cols = st.columns([1, 1, 2])
            exit_price = close_cols[0].number_input("Exit price", value=float(current_price), key=f"exit_{row['id']}")
            notes = close_cols[1].text_input("Outcome notes", key=f"notes_{row['id']}")
            if close_cols[2].button(f"Close position #{row['id']}", key=f"close_{row['id']}"):
                ok, msg = close_paper_trade(int(row["id"]), exit_price, notes)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

st.divider()

# ---------------------------------------------------------------------------
# Trade journal (closed trades)
# ---------------------------------------------------------------------------
st.subheader("Trade journal (closed trades)")
closed_df = get_closed_trades()
if closed_df.empty:
    st.info("No closed paper trades yet.")
else:
    closed_df = closed_df.copy()
    closed_df["pnl"] = (closed_df["exit_price"] - closed_df["entry_price"]) * closed_df["shares"]
    closed_df.loc[closed_df["direction"] == "SHORT", "pnl"] *= -1
    closed_df["worked"] = closed_df["pnl"] > 0
    st.dataframe(
        closed_df[["id", "ticker", "direction", "shares", "entry_price", "exit_price", "pnl", "worked", "reason", "outcome_notes", "entry_date", "exit_date"]],
        hide_index=True, use_container_width=True,
    )
