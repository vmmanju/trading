# ?? AI Stock & Options Trading Engine

An advanced algorithmic trading and quantitative portfolio analysis platform. It combines machine learning options prediction (Next-Day & Same-Day gaps), automated broker execution, factor-based stock scoring, and a composite rating system into a unified Streamlit dashboard and headless trading daemon.

---

## ?? Key Features

| Feature | Description |
|---|---|
| **Next-Day ML Options Predictor** | Uses a 4-Day Gradient Boosted Tree (GBT) model with Bayesian Fusion to predict overnight gap direction (CALL/PUT) with extremely high confidence filtering. |
| **Same-Day Intraday ML Engine** | Predicts same-day options trends using backward residuals and real-time market data across multiple Indian indices (Nifty 50, Bank Nifty, Sensex, Finnifty). |
| **Algorithmic Trading & Execution** | A fully automated daemon (scripts/algo_trader) that manages state, executes limit orders, tracks positions, and safely integrates with broker APIs. |
| **Broker API Integration** | Seamless abstract integration with the HDFC Securities API via a secure reverse proxy to bypass ISP DNS throttling, securely managing OAuth session tokens from a local/cloud database without hardcoding keys. |
| **Factor Scoring** | Multi-factor stock ranking (value, momentum, quality, low-vol). |
| **Bayesian Shrinkage** | James-Stein shrinkage for expected returns (reduces estimation error). |
| **Robust Covariance** | Ledoit-Wolf / diagonal shrinkage with positive-definiteness guarantee. |
| **Walk-Forward Backtest Engine** | Complete walk-forward ML backtesting ensuring absolute temporal causality (no lookahead bias). |

## ??? Security Architecture & HDFC Broker Setup

The system is designed with strict security measures to ensure no credentials are ever exposed in the codebase:
1. **Zero Hardcoded Secrets**: All API keys, broker tokens, and database URLs are strictly managed via environment variables (.env locally) and Google Cloud Secret Manager in production.
2. **Dynamic Session Management**: The HDFC broker session token (HDFC_SESSION_TOKEN) is dynamically requested and stored securely in the database (stocks.db or Neon PostgreSQL).
3. **Nginx Reverse Proxy**: Broker requests are securely routed through a GCP-hosted Nginx reverse proxy using explicit Google DNS to avoid DNS tracking and local ISP throttling. 

### Automated Broker Execution
The orchestrator.py engine runs daily on a strict cron schedule. It polls the machine learning prediction endpoints, calculates required position sizing based on risk-responsiveness, verifies current holdings with the broker, and executes precise limit orders (both entries and exits).

---

## ?? Dashboard Sections (UI)

| Section | Content |
|---|---|
| **Trading Terminal** | Real-time prediction matrix for options, showing confidence scores, Bayesian priors, and algorithmic trade decisions (CALL / PUT / NO_TRADE). |
| **Portfolio Analysis** | Composite Rating Table, Equity Curve Overlays, and Correlation Heatmaps for factor-based equity portfolios. |
| **Meta Portfolio** | Blended weights, metrics, and equity curve comparisons against user-defined portfolios. |

---

## ?? Running the Engines

**1. Headless Trading Daemon (Background Task)**
`ash
python -m scripts.algo_trader
`

**2. Web Dashboard**
`ash
streamlit run dashboard/run.py
`

**3. Run Walk-Forward Options Backtest**
`ash
python scripts/run_options_backtest.py
`

---

## ?? Testing & Governance

`ash
python -m pytest tests/ -v
`

Current coverage: Over **150 passing tests**, featuring full suites for return estimators, auto-diversified portfolios, covariance estimations, error-coefficient models, stop-loss engines, algorithmic state stores, and Next-Day ML feature pipelines.

---

## ?? License

Internal research and algorithmic trading project. Not financial advice.
