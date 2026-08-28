---
name: Stock Database & Pipeline Update Engine
description: Comprehensive operational procedure, runbooks, and mandatory verification protocols to update stock price history, factors, composite scores, and strategy portfolio allocations across local SQLite (core_stocks.db) and production Cloud Neon PostgreSQL (jooju.in) environments.
---

# Stock Database & Pipeline Update Engine

This skill encapsulates the exact multi-environment update workflow required to keep stock market prices, quantitative factor rankings, composite scores, and strategy portfolio allocations fully updated across local and production cloud environments.

---

## 1. Overview & Data Flow

When stock data is updated, the update MUST propagate through all 4 layers across **both** local SQLite (`data/history/core_stocks.db`) and Cloud Neon PostgreSQL (powering `jooju.in`):

```
┌───────────────────────────┐
│ Yahoo Finance v8 API      │
└─────────────┬─────────────┘
              │ 1. Download Latest Prices
              ▼
┌───────────────────────────┐
│ Prices Table (`prices`)   │
└─────────────┬─────────────┘
              │ 2. Cross-Sectional Factor Engine
              ▼
┌───────────────────────────┐
│ Factors Table (`factors`) │
└─────────────┬─────────────┘
              │ 3. Composite Scoring Engine
              ▼
┌───────────────────────────┐
│ Scores Table (`scores`)   │
└─────────────┬─────────────┘
              │ 4. Portfolio Construction Engine
              ▼
┌───────────────────────────┐
│ Portfolio Allocations     │
│ (`portfolio_allocations`) │
└───────────────────────────┘
```

---

## 2. Mandatory Pre-Flight Rules

Before running any stock or database updates, strictly enforce the following custom rules:

1. **Zombie Task Audit**: Always run `manage_task(Action='list')` and terminate stale background tasks before executing SQLite writes to prevent database lock contention (`sqlite3.OperationalError: database is locked`).
2. **Mandatory Vectorization**: Never iterate 10,000+ pandas rows with `.iloc` or dict loops. Use vectorized NumPy column arrays.
3. **SQLite Batching**: Use native `sqlite3.executemany` with 50,000-row chunked commits.
4. **Data Provider**: Default `DATA_PROVIDER="YFINANCE"` with direct Yahoo v8 Chart API.

---

## 3. Mandatory Update Execution Workflow

Whenever the user asks to "update stocks", "refresh market data", or "update portfolio / cloud app", you MUST execute both steps below so that both local tools and the web app (`jooju.in`) are updated.

### Step 1: Audit Zombie Tasks
```python
manage_task(Action='list')
```
*Terminate any running background tasks that might hold SQLite locks.*

### Step 2: Update Local SQLite Database
Run the complete pipeline against local `core_stocks.db`:
```powershell
python -m services.stock_update_pipeline
```
*This automatically executes:*
- `update_indices_database()` (Updates `indices_history.db`)
- `sync_cloud_trade_plans()` (Pulls Cloud 9:16 AM trade plans to local DB)
- `update_selected_stocks()` (Downloads latest daily prices)
- `run_factor_engine()` (Computes cross-sectional z-score factors)
- `run_scoring_engine()` (Computes composite scores and ranks)
- `run_portfolio_construction()` (Generates Equal Weight and Inverse Volatility `portfolio_allocations`)
- `data_health` (Verifies >= 95.0% coverage)

### Step 3: Update Cloud Production Database (Neon PostgreSQL for jooju.in)
**CRITICAL**: The web application `jooju.in` reads from Cloud Neon PostgreSQL (`NEON_URL`), NOT local SQLite. You MUST run the pipeline against Neon PostgreSQL:

```powershell
$env:DATABASE_URL="postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"; python -m services.stock_update_pipeline
```

---

## 4. Verification Protocols

After running the pipeline on both environments, verify max dates for all 4 tables to ensure no layer was missed.

### Local SQLite Verification
```powershell
python -c "from app.database import engine; from sqlalchemy import text; 
with engine.connect() as conn:
    for t in ['prices', 'factors', 'scores', 'portfolio_allocations']:
        print(t, conn.execute(text(f'SELECT COUNT(*), MAX(date) FROM {t}')).all())"
```

### Production Cloud Neon PostgreSQL Verification
```powershell
$env:DATABASE_URL="postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"; python -c "from app.database import engine; from sqlalchemy import text; 
with engine.connect() as conn:
    for t in ['prices', 'factors', 'scores', 'portfolio_allocations']:
        print(t, conn.execute(text(f'SELECT COUNT(*), MAX(date) FROM {t}')).all())"
```

**Expected Result**:
All 4 tables (`prices`, `factors`, `scores`, `portfolio_allocations`) MUST display the exact same latest trading session date (e.g. `2026-08-14`).

---

## 5. Troubleshooting Checklist

| Issue | Root Cause | Solution |
| :--- | :--- | :--- |
| `jooju.in` displays old date | Pipeline ran on local SQLite but not Neon PostgreSQL | Run Step 3 (`$env:DATABASE_URL=... python -m services.stock_update_pipeline`) |
| Strategy portfolio shows old date | `run_portfolio_construction()` failed or was skipped | Verify `services/stock_update_pipeline.py` imports and runs `run_portfolio_construction()` |
| `sqlite3.OperationalError: database is locked` | Zombie task or open connection holding write lock | Run `manage_task(Action='list')` and terminate stale tasks |
| Coverage < 95.0% alert in `data_health.json` | Yahoo Finance missing prices for symbols | Check failed symbols list in pipeline output and verify delisted tickers |
