---
name: Daily Options Trading Diagnostics
description: Parameterized scripts to verify trading readiness (HDFC token, Cloud Scheduler, Cloud Run deployment) before market open, and to audit execution logs and DB trade records after market close.
---
# Daily Options Trading Diagnostics Skill

This skill contains instructions and automation scripts to verify the operational state of the options trading engine.

## Usage Guide

You can run these scripts directly from the workspace terminal using the global system Python environment.

### 1. Pre-Market Verification
Run this script before market open (e.g., between 08:35 AM and 09:00 AM IST) to verify that the HDFC session token has been successfully synced and that GCP schedulers are ready.

**Execution Command**:
```powershell
python .agents/skills/daily_diagnostics/scripts/pre_market_check.py
```

*What it verifies:*
* Checks Neon database for the latest HDFC session token update timestamp and verifies if it was updated today.
* Queries the HDFC Developer API directly with the cached token to verify that it does not return `401 Unauthorized`.
* Describes the active Cloud Run container deployment configuration and version.
* Lists active GCP Cloud Scheduler jobs and verifies that legacy `AlgoTrader_` duplicate jobs have not re-registered.

---

### 2. Post-Market Trade Auditing
Run this script after the market closes (e.g., after 03:30 PM IST) to query the Cloud Logging service and database to summarize today's trading results.

**Execution Command**:
```powershell
python .agents/skills/daily_diagnostics/scripts/post_market_check.py
```

*What it verifies:*
* Fetches all Cloud Run execution logs from Google Cloud Logging for the current day.
* Filters and prints key landmarks: calculations, order entry attempts, broker fill statuses, exit square-offs, and errors/exceptions.
* Queries the database trade history table (`options_trader_history`) to list all recorded trades for today with their entry/exit prices and net P&L.
* Queries today's cached option predictions (`options_predictions`) to verify the calculated VIX, Spot range, and index signals.
