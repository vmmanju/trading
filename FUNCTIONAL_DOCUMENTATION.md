# AI Stock Engine - Functional Documentation

## 1. Purpose

AI Stock Engine is a quantitative research and portfolio-analysis application for Indian equities. It combines market-data ingestion, factor scoring, portfolio construction, backtesting, risk controls, a web API, an assistant interface, and a pre-market index-options direction engine.

The system supports two separate decision domains:

1. **Equity portfolios** - rank stocks, build and compare portfolios, calculate risk controls, and persist portfolio history.
2. **Index options** - produce pre-market directional signals for Nifty 50, Bank Nifty, and Midcap Nifty, then manage simulated or broker-connected trade state.

The application is a research and decision-support system. Its outputs are not investment advice and must be reviewed before any live order is placed.

## 2. Users and Main Outcomes

| User | Primary outcome |
|---|---|
| Research user | Rank stocks, build portfolios, compare historical performance, and inspect governance/risk metrics. |
| Portfolio operator | Maintain portfolios, track positions, run rebalances, and review stop-loss guidance. |
| Options operator | Receive a pre-market CALL/PUT/UNDECIDED indication and manage option trade state. |
| API consumer | Access stock, portfolio, research, calibration, governance, assistant, and trading functionality under `/api/v1`. |

## 3. Functional Architecture

```mermaid
flowchart LR
    M["Market and fundamental data"] --> D["Data stores"]
    D --> E["Equity services"]
    E --> P["Portfolios and backtests"]
    P --> UI["Streamlit dashboard / FastAPI API"]
    M --> O["Pre-market options engine"]
    O --> T["Options prediction and trade state"]
    T --> UI
    UI --> A["Assistant interface"]
```

### Application layers

| Layer | Responsibility |
|---|---|
| `services/` | Core business logic: data ingestion, factor calculations, portfolio construction, backtests, validation, governance, and trade support. |
| `app/` | Configuration, SQLAlchemy models, API routers, authentication, and assistant orchestration. |
| `dashboard/` | Streamlit-based interactive research dashboard. |
| `scripts/` | Database migrations, data updates, checks, deployment support, options backtests, and operations utilities. |
| `data/` | Cached predictions, option-contract snapshots, experiment outputs, trade artifacts, and local historical databases. |
| `tests/` | Automated tests for the quantitative engines, APIs, options workflow, assistant, and deployment checks. |

## 4. Equity Portfolio Functions

### 4.1 Data and stock universe

The system loads a stock universe, imports OHLCV price history, and stores fundamentals/factor data. `services/data_fetcher.py` uses market-data providers such as yfinance; universe loaders support NSE and NASDAQ-oriented workflows.

Core stock functions include:

- Stock lookup and listing.
- Historical price and fundamental retrieval.
- Factor calculation and composite stock scoring.
- Research views for individual stocks.

### 4.2 Factor scoring and recommendations

The scoring workflow combines value, quality, growth, momentum, and volatility signals into a composite ranking. Those scores drive recommendation and portfolio-selection services.

Scores are time-aware: backtest workflows must only use scores known on or before the rebalance date.

### 4.3 Portfolio construction

The system supports several portfolio modes:

- Equal-weight portfolios.
- Inverse-volatility portfolios.
- Auto-diversified hybrid portfolios.
- User-defined portfolios.
- Meta-portfolios that blend other portfolios.

The auto-diversified workflow selects an appropriate number of holdings (`N*`) by balancing expected risk-adjusted return, diversification, stability, risk responsiveness, and governance penalties. The monthly-rebalance guard persists state in `data/hybrid_rebalance_state.json` and normally permits one rebalance per calendar month.

### 4.4 Return, covariance, and optimisation controls

Expected returns use Bayesian/James-Stein shrinkage to reduce estimation error. Covariance estimation uses robust shrinkage techniques and ensures a usable positive-definite matrix for optimisation.

An error-coefficient layer measures local prediction variance and supplies conservative adjustments. Risk and stop-loss engines derive actionable `Hold`, `Trim`, or `Stop` guidance from price behaviour, volatility, and prediction uncertainty.

### 4.5 Backtesting and research governance

Backtests use walk-forward logic, transaction costs, and volatility-aware handling. Portfolio performance is assessed using return, volatility, Sharpe ratio, drawdown, stability, diversification, and regime behaviour.

The governance service evaluates potential overfitting and excessive conservatism. The composite portfolio rating is built from risk-adjusted return, drawdown control, stability, diversification, and regime consistency.

## 5. Options Direction Engine

### 5.1 Scope

The current live engine produces a **same-day pre-market** directional signal, not a next-day ML forecast. It covers:

- Nifty 50
- Bank Nifty
- Midcap Nifty

It is designed to run before the NSE opening bell, normally from **07:00 to 09:15 IST** on trading days. Outside that window it returns a saved/cached result where available.

### 5.2 Inputs

The engine evaluates global and domestic signals that are intended to be available before the NSE session begins:

| Input | Functional use |
|---|---|
| NASDAQ Composite (`^IXIC`) | Prior overnight US market move. |
| Brent crude (`BZ=F`) | Energy-cost and risk sentiment; interpreted inversely. |
| US 10-year yield (`^TNX`) | Rate-pressure signal; interpreted inversely. |
| Hang Seng (`^HSI`) | Same-morning Asian market gap. |
| Previous Indian index close | Domestic momentum input where applicable. |
| FII net flow | Domestic institutional-flow signal when available. |
| Geopolitical news sentiment | Risk sentiment signal when available. |
| India VIX | Volatility warning/regime context. |

Each factor shift is mapped to mutually exclusive call and put scores using historical-tail ranges. Weighted scores are aggregated into:

- `CALL (UP)` when total call score is higher.
- `PUT (DOWN)` when total put score is higher.
- `UNDECIDED` when the scores tie.

Signal confidence is based on the absolute score margin. The current engine’s hard-coded parameters are implemented in `options_trend_daily_prediction.py` and mirrored in the assistant function registry.

### 5.3 Outputs and persistence

The engine writes a factor snapshot, per-index scores, signal, confidence, and warnings to:

- `data/daily_predictions.csv` - local cache.
- `options_predictions` - application database table when a database connection is available.
- `options_prediction_accuracy` - rolling ledger of predictions and realised index outcomes.

Options trade state is held through `OptionsTraderState` and `OptionsTraderHistory` models, as well as local JSON artifacts for the algorithmic trader.

### 5.4 Trade operations API

The options/trading API provides these operator actions:

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/trading/status` | Return the current trader state. |
| `POST /api/v1/trading/recalculate` | Recalculate the active options decision. |
| `POST /api/v1/trading/enter` | Record or initiate a trade entry. |
| `POST /api/v1/trading/exit` | Record or initiate a trade exit. |
| `POST /api/v1/trading/eod-safety-exit` | Apply end-of-day safety-exit logic. |
| `POST /api/v1/trading/session` | Manage an options-trading session. |
| `POST /api/v1/trading/webhook/chadi` | Receive the configured external trading webhook. |

## 6. Historical Data Assets

### 6.1 Index history database

`data/history/indices_history.db` is the principal local source for index research. Its `index_prices` table contains daily `open`, `high`, `low`, `close`, and `volume` by symbol.

It includes the three target indices and supporting macro series:

| Symbol | Use |
|---|---|
| `^NSEI` | Nifty 50 |
| `^NSEBANK` | Bank Nifty |
| `^NSEMDCP50` | Midcap Nifty |
| `^IXIC` | NASDAQ Composite |
| `BZ=F` | Brent crude |
| `^HSI` | Hang Seng |
| `^TNX` | US 10-year yield |
| `^INDIAVIX` | India VIX |

This data supports historical return features, 3/4/5-day movement sequences, daily direction labels, regime variables, and leakage-safe walk-forward experiments.

### 6.2 Other local data

| Asset | Intended use | Important limitation |
|---|---|---|
| `data/nifty_fo_contracts.csv` | Current contract selection, strike/expiry/lot metadata. | A snapshot without an observation-date field; not an option-price history. |
| `data/backtest_simulation_results.csv` | Prior signal/outcome and simulated-return reference. | Not a full point-in-time feature ledger. |
| `data/live_916_predictions.csv` | Saved signal scores and confidence for recent dates. | Short history only. |
| `data/*experiment_results.csv` | Intraday timing and option/futures experiments. | These are strategy-result grids, not raw market feature history. |
| `data/history/core_stocks.db` | Historical stock prices, fundamentals, factors, and scores. | Equity data, separate from index-series data. |

## 7. Planned Next-Day Options Surrogate Model

The requested next-day predictor is **not implemented yet**, but the historical index database provides the foundation for it.

### Intended behaviour

At the end of a day, calculate whether the base engine’s current directional signal should be followed on the next trading day. The model should evaluate 3-, 4-, and 5-day prior index-movement windows and return:

- Call probability.
- Put probability.
- Confidence or uncertainty.
- Recommended action: `CALL`, `PUT`, or `NO TRADE`.

### Training design

1. Build causal features from the local index history and the base-signal reconstruction.
2. Use the next-day index return/direction as the first target. Do not treat it as option P&L.
3. Compare 3-, 4-, and 5-day windows inside walk-forward training only.
4. Start with calibrated logistic regression and compare with a tree-based model.
5. Calibrate probabilities and apply a Bayesian/regime confidence update.
6. Trade only where posterior probability and expected value exceed a pre-defined threshold; otherwise return `NO TRADE`.

Historical FII and geopolitical-sentiment series are not currently stored in the local index database. Version 1 must either omit them, add a historical source, or keep them as live-only features.

## 8. API Surface

The FastAPI application is in `app/api/main.py`. All product routes are prefixed with `/api/v1`; health checks are available at `/health` and `/api/v1/health`.

| API area | Main functions |
|---|---|
| `/stocks` | List stocks, retrieve a stock, retrieve stock research. |
| `/portfolios` | Retrieve hybrid/meta portfolios, compare portfolios, and read portfolio history. |
| `/research` | Retrieve governance, automatic-N, and stability research results. |
| `/calibration` | Retrieve latest calibration and calibration history. |
| `/governance` | Retrieve model health and per-symbol stop-loss governance. |
| `/trading` | Manage options-trader state and trade lifecycle. |
| Assistant router | Natural-language assistant capabilities and function routing. |

The application also serves the assistant static web experience at `/assistant` when the static directory is present.

## 9. Persistence and Deployment

### Database

SQLAlchemy models are defined in `app/models.py`. The database URL is supplied by `DATABASE_URL` in `.env`. The application supports SQLite for local work and PostgreSQL/Neon-oriented deployments.

On API startup, the application imports models and calls `Base.metadata.create_all`, so a reachable database is required for persistence-backed features.

### Operational scripts

The `scripts/` directory provides operations for:

- Data updates and market checks.
- Database migrations and inspections.
- Options backtests and option-efficiency simulations.
- Scheduled options-trader execution.
- Cloud Run deployment and Cloud Scheduler integration.
- System audits and deployment verification.

### Typical local startup

```powershell
pip install -r requirements.txt
Copy-Item .env.example .env
# Configure DATABASE_URL in .env
python app/main.py
# In a separate terminal for the dashboard:
python -m streamlit run dashboard/run.py
```

For the API, an equivalent production-style command is:

```powershell
uvicorn app.api.main:app --host 0.0.0.0 --port 8000
```

## 10. Safety and Data-Quality Rules

- Use only data known at the decision timestamp; do not use future closes, later revisions, or future-derived normalisation in a backtest.
- Validate models with chronological walk-forward splits, not random train/test splits.
- Keep option-direction prediction separate from option P&L prediction. Historical option premium, implied-volatility, spread, and expiry data are required before claiming option-profit forecasts.
- Apply transaction costs, slippage, and position limits when evaluating trading strategies.
- Treat current hard-coded options coefficients as a monitored heuristic that requires recalibration when market regimes change.
- Keep database credentials out of source control and use the environment/secret-management deployment path.

## 11. Verification and Maintenance

Run the automated suite after functional changes:

```powershell
python -m pytest tests/ -v
```

The integrity/audit and health-check scripts should be run before deployments or material data/model changes. Historical-data updates should preserve unique `(symbol, date)` records and should be checked for date gaps before running research or model training.

