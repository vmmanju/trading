---
name: Quarterly Financial Metrics Fallback Scraper
description: Scrape missing financial ratios (ROE, ROCE, Debt/Equity) from multiple Indian portals (Finology, Screener) when yfinance balance sheet data is incomplete.
---

# Quarterly Financial Metrics Fallback Scraper

This skill handles updating the database with missing fundamental metrics (such as ROE, ROCE, and Debt-to-Equity ratios) which are frequently incomplete or empty when fetched via `yfinance` for NSE-listed equities.

## Rationale
Yahoo Finance (`yfinance`) has high data coverage gaps for international stock balance sheets and cash flow statements. During bulk quarterly updates, many stocks are populated with revenue and net income but are left with `NULL` (empty) values for balance sheet ratios. 

To resolve this, we fall back to scraping Indian finance portals. However, to comply with anti-abuse policies and prevent IP bans, we **never scrape a single source exclusively** and we **always enforce request safety intervals**.

---

## The Scraping Strategy

### 1. Multi-Site Rotation
The fallback system rotates symbol requests across multiple Indian finance websites:
*   **Finology Ticker**: `https://ticker.finology.in/company/{slug}`
*   **Screener.in**: `https://www.screener.in/company/{slug}/`

By alternating between these two sites (e.g., Odd symbol index hits Finology, Even symbol index hits Screener), we distribute the request load evenly and minimize patterns that trigger bot detectors.

### 2. Safety Delay Policy
To avoid triggering rate-limit blocks:
*   Maintain a randomized safety delay of **3.0 to 4.5 seconds** between every request.
*   Keep the scraping volume minimal by **only querying stocks that have missing metrics in the database**.

---

## How to Run

### Run Against Local Database
To update your local PostgreSQL instance:
```powershell
python scripts/fill_missing_fundamentals.py
```

### Run Against Remote Neon Database
To update your remote Neon Cloud database (staging/production):
```powershell
$env:DATABASE_URL="<your_neon_db_url_with_ssl>"; python scripts/fill_missing_fundamentals.py
```

> [!TIP]
> Run this fallback script immediately after running the daily/quarterly price update script (`update_db_all_nse.py`) to guarantee that all newly updated quarters have complete fundamental metrics.
