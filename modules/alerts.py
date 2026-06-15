"""
alerts.py
=========
Small, shared collection of warning/disclaimer text used across pages.
Centralised here so the wording stays consistent everywhere in the app.
"""

GENERAL_DISCLAIMER = (
    "This tool is for research and education only. It does NOT place trades, "
    "is NOT financial advice, and does NOT guarantee any outcome. Investing "
    "involves risk, including the risk of losing your entire investment. "
    "Past performance is not a reliable indicator of future results. "
    "Always do your own research and consider speaking to a regulated "
    "financial adviser before investing. You are responsible for any "
    "decisions you make."
)

NO_CANDIDATE_MESSAGE = "No good candidate found today based on the current rules."

UK_TAX_NOTE = (
    "UK retail investors: remember that tax treatment depends on the account "
    "used (e.g. ISA, SIPP, general account) and your personal circumstances. "
    "This platform does not provide tax advice."
)


def market_trend_warning(market_condition: dict) -> str | None:
    if market_condition.get("label") == "Bearish":
        return (
            "Market condition check: the broad market trend is currently "
            "BEARISH. New 'buy now' ideas are treated more cautiously and "
            "position sizes should generally be smaller."
        )
    return None


def data_quality_warning(snapshot: dict) -> str | None:
    if snapshot.get("data_quality") != "ok":
        return f"Data quality warning: some fundamental data for {snapshot.get('ticker')} could not be retrieved."
    return None
