# Stock Market Investment Assistant

A research and decision-support dashboard for UK retail investors, built in
Python + Streamlit.

> **This platform does NOT place trades.** It does not connect to a broker
> and cannot execute orders. It analyses public/free market data, ranks
> stocks, and produces clear instructions (entry zone, stop-loss,
> take-profit, position size, etc.) for **you** to review and act on
> manually if you choose to.
>
> Investing involves risk, including the risk of losing money. Nothing in
> this tool is financial advice, and it never guarantees any outcome.

---

## 1. Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                              Streamlit UI                             │
│  app.py (Home) + pages/0..8 (Discovery, Screener, Best Ticker, etc.)  │
└───────────────┬─────────────────────────────────┬────────────────────┘
                 │                                 │
                 ▼                                 ▼
   ┌─────────────────────────┐       ┌─────────────────────────────┐
   │  Market Discovery Engine │       │   Scoring / Recommendations  │
   │  modules/market_discovery│──────▶│  modules/scoring.py          │
   │  - raw universe (free    │       │  modules/recommendations.py  │
   │    sources, Wikipedia,   │       │  modules/trade_plan.py       │
   │    ETFs, watchlist)      │       └───────────────┬───────────────┘
   │  - filters / exclusions  │                       │
   └───────────┬───────────────┘                      │
               │                                       ▼
               ▼                          ┌─────────────────────────┐
   ┌─────────────────────────┐            │ Portfolio / Risk / Paper │
   │ modules/fundamentals.py  │            │ modules/portfolio.py     │
   │ modules/data_loader.py   │            │ modules/risk.py          │
   │ modules/sentiment.py     │            │ modules/paper_trading.py │
   │ (yfinance, RSS, Wikipedia│            └─────────────────────────┘
   │  scraping, all cached)   │
   └─────────────────────────┘

   modules/backtester.py + modules/strategies.py -> Strategy Backtest page

   modules/utils.py -> config (config.yaml + SQLite overrides),
                        SQLite connection, caching, formatting helpers

   SQLite database (database/stock_assistant.db) stores:
     settings, watchlist, candidate_universe, excluded_tickers,
     paper_account, paper_trades, portfolio_holdings
```

### Data flow for "Find Best Stocks Now"

1. **Market Discovery Engine** (`modules/market_discovery.py`) builds a raw
   ticker universe from S&P 500 / Nasdaq 100 / FTSE 100 / FTSE 250
   (Wikipedia tables), a fixed list of popular ETFs, and your optional
   personal watchlist.
2. For each candidate (capped by `max_candidates_per_run` for performance),
   it fetches a **snapshot** of fundamentals + price history
   (`modules/fundamentals.py`, cached for 6 hours).
3. **Filters** (`apply_filters`) remove penny stocks, illiquid stocks,
   stocks below the minimum market cap, stocks with missing critical data,
   and (optionally) excessively volatile stocks - recording the reason for
   every exclusion.
4. Survivors are **scored 0-100** across 8 components
   (`modules/scoring.py`): valuation, growth, profitability, balance sheet,
   momentum, risk, market condition, sentiment.
5. **Recommendations** (`modules/recommendations.py`) turn the top-ranked
   candidates into full explanations + **trade plans**
   (`modules/trade_plan.py`): entry zone, stop-loss, take-profit, position
   size, risk/reward, time horizon, invalidation, and review trigger.
6. Everything is shown on the dashboard - **you decide** what to do.

---

## 2. File tree

```
stock_assistant/
├── app.py                      # Home page
├── config.yaml                 # Default configuration
├── requirements.txt
├── README.md
├── data/
│   └── cache/                  # Cached ticker lists / snapshots (JSON)
├── database/
│   └── stock_assistant.db      # SQLite database (created automatically)
├── modules/
│   ├── market_discovery.py     # Market Discovery Engine
│   ├── data_loader.py          # yfinance + Wikipedia data access
│   ├── fundamentals.py         # Per-ticker snapshot (fundamentals + price stats)
│   ├── sentiment.py            # Simple RSS news sentiment
│   ├── scoring.py              # 0-100 transparent scoring model
│   ├── recommendations.py      # Explanations + top-N recommendations
│   ├── trade_plan.py           # Entry/stop/target/position-size logic
│   ├── strategies.py           # Backtest strategy definitions
│   ├── backtester.py           # Backtesting engine
│   ├── portfolio.py            # Portfolio Builder
│   ├── paper_trading.py        # Simulated trading ledger
│   ├── risk.py                 # Risk Dashboard calculations
│   ├── alerts.py                # Shared warning/disclaimer text
│   └── utils.py                # Config, DB, caching, formatting helpers
├── pages/
│   ├── 0_Market_Discovery.py
│   ├── 1_Screener.py
│   ├── 2_Best_Ticker_Now.py
│   ├── 3_Stock_Analysis.py
│   ├── 4_Backtest.py
│   ├── 5_Paper_Trading.py
│   ├── 6_Portfolio_Builder.py
│   ├── 7_Risk_Dashboard.py
│   └── 8_Settings.py
└── tests/
    ├── test_market_discovery.py
    ├── test_scoring.py
    ├── test_trade_plan.py
    ├── test_backtester.py
    └── test_risk.py
```

---

## 3. Installation

Requires Python 3.10+.

```bash
cd stock_assistant
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

---

## 4. Running the dashboard locally

```bash
streamlit run app.py
```

This opens the Home page in your browser (default
`http://localhost:8501`). Use the sidebar to navigate between pages.

On first run, the app creates `database/stock_assistant.db` automatically
and seeds default settings from `config.yaml`.

The first "Scan Market Now" / "Refresh Universe" can take a little while
because it downloads live data for dozens of tickers. Results are cached
locally (`data/cache/`) for several hours, so subsequent runs are fast.

---

## 5. Adding optional API keys safely

The platform works fully on free, keyless data sources (yfinance,
Wikipedia tables, Yahoo Finance RSS). No API keys are required.

If you later want to add a paid/optional data source (e.g. a news API,
a broker's read-only market-data API for better fundamentals, etc.):

1. **Never** hardcode keys in the source code.
2. Create a file `.streamlit/secrets.toml` (this is git-ignored by
   default - check `.gitignore`) with:
   ```toml
   MY_API_KEY = "your-key-here"
   ```
3. Read it in code with `st.secrets["MY_API_KEY"]`.
4. Alternatively, use environment variables and `os.environ.get(...)`,
   and document the variable name in your own notes (not in the repo).

---

## 6. Using the Market Discovery page

1. Click **"Refresh Universe"** to force a fresh pull from Wikipedia +
   yfinance (otherwise cached data up to `cache_ttl_hours` old is used).
2. The page shows:
   - which sources were included (S&P 500, Nasdaq 100, FTSE 100/250, ETFs,
     watchlist) based on your Settings,
   - how many tickers were discovered vs. scanned in detail vs. made the
     final candidate list,
   - counts of US/UK/ETF candidates and how many were removed for low
     liquidity, missing data, or excessive risk,
   - the final candidate table and a full table of **excluded tickers with
     reasons**.

---

## 7. Using the "Best Ticker Now" page

1. Click **"Find Best Ticker Now"** (this re-runs the discovery scan).
2. If at least one candidate is rated **STRONG CANDIDATE** or **POSSIBLE
   CANDIDATE**, the page shows:
   - the best ticker, its score, recommendation and suggested action
     (buy now / wait for pullback / watch / avoid),
   - a plain-English explanation of *why*,
   - a full **trade plan**: entry zone, stop-loss, take-profit/review
     level, position size, maximum amount to risk, risk/reward ratio, time
     horizon, invalidation condition, and when to re-check,
   - key positive factors and warning signs,
   - the **top 3 alternatives**.
3. If nothing qualifies, it says **"No good candidate found today based on
   the current rules."** - this is a valid and expected outcome, not a bug.

Remember: this is a plan to *consider*, not an instruction that has been
executed. You place any trade yourself, in your own brokerage account.

---

## 8. Paper trading before using real money

The **Paper Trading** page lets you practise using the platform's
suggestions without risking real money:

1. The page shows the current top recommendations that are actionable
   ("buy now" / "wait for pullback").
2. For each one, you can **Accept** (which opens a simulated position using
   your configured paper capital) or **Reject** (does nothing).
3. Open positions show unrealised P&L vs. your stop-loss/take-profit
   levels. You manually enter an exit price to close a position.
4. Closed trades form a **journal**: entry/exit prices, P&L, the reason the
   trade was suggested, and your own outcome notes.
5. Use **"Reset account"** at any time to start over with a fresh amount of
   fake capital.

Only once you're comfortable with how the platform's suggestions perform in
paper trading (over weeks/months, across different market conditions)
should you consider using its output to inform real trades - and even then,
always do your own due diligence.

---

## 9. Limitations

- **Data quality & delays**: yfinance and Wikipedia are free, unofficial
  sources. Data can be delayed, incomplete, or occasionally wrong. Always
  cross-check before acting.
- **Backtests are simplified**: the fundamentals-based strategies
  (value/quality/GARP) select their pool using a **current** snapshot of
  fundamentals, not true point-in-time historical fundamentals (which free
  sources don't provide easily). This can introduce a mild "survivorship/
  hindsight" bias - backtest results should be treated as illustrative, not
  predictive.
- **Universe size is capped** (`max_candidates_per_run`, default 60, scanned
  from up to ~3x that many raw candidates) for performance. A truly
  exhaustive scan of thousands of tickers would be slow on free APIs.
- **Sentiment analysis is a simple keyword count** over recent RSS
  headlines - it is a rough signal, not real NLP.
- **No broker connection** - portfolio holdings and paper trades are entered
  manually. The platform cannot see your real positions.
- **No guarantees** - scores, recommendations and trade plans are
  systematic opinions based on historical/current data. They can be wrong,
  and markets can move against any position.
- **UK tickers** need a `.L` suffix (e.g. `VOD.L`) for yfinance.

---

## 10. Ideas for improving the platform later

- Add a proper historical-fundamentals data source (paid) to remove the
  backtest simplification described above.
- Add more sentiment sources (e.g. multiple RSS feeds, a proper NLP model).
- Add sector-relative scoring (compare a stock to peers in its own sector).
- Add alerting (e.g. email/Telegram) when a new STRONG CANDIDATE appears or
  an open paper position hits its stop/target.
- Add multi-currency portfolio support (the platform currently treats GBP
  as the base currency for sizing but doesn't convert USD holdings).
- Add more sophisticated risk models (e.g. portfolio-level Value at Risk,
  correlation-aware sector limits).
- Expand the FTSE 250 / mid-cap coverage and add other indices (e.g. DAX,
  CAC 40) as additional discovery sources.
- Add scikit-learn based clustering to identify "similar stock" alternatives
  when your top pick is rated AVOID.

---

## Running the tests

```bash
pip install pytest
pytest tests/
```

All tests run offline (no network calls) and check the scoring model, trade
plan logic, discovery filters, backtester statistics, and database storage.
