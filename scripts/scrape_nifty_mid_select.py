"""
scrape_nifty_mid_select.py — Scraper and historical backfiller for NIFTY MIDCAP SELECT.

Fetches official daily index OHLC data directly from NiftyIndices / NSE API
and upserts records into data/history/indices_history.db under symbol 'NIFTY_MID_SELECT.NS'.
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

try:
    from curl_cffi import requests as cffi_requests
except ImportError:
    import requests as cffi_requests

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

DB_PATH = os.path.join(_project_root, "data", "history", "indices_history.db")
SYMBOL_KEY = "NIFTY_MID_SELECT.NS"


def init_db(db_path: str = DB_PATH):
    """Ensures the index_prices table exists in indices_history.db."""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS index_prices (
            date TEXT,
            symbol TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (date, symbol)
        )
    """
    )
    conn.commit()
    conn.close()


def upsert_records(records: list[dict], db_path: str = DB_PATH) -> int:
    """Upserts a list of OHLC records into SQLite database."""
    if not records:
        return 0
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    count = 0
    for r in records:
        cursor.execute(
            """
            INSERT INTO index_prices (date, symbol, open, high, low, close, volume)
            VALUES (:date, :symbol, :open, :high, :low, :close, :volume)
            ON CONFLICT(date, symbol) DO UPDATE SET
                open = excluded.open,
                high = excluded.high,
                low = excluded.low,
                close = excluded.close,
                volume = excluded.volume
        """,
            r,
        )
        count += 1
    conn.commit()
    conn.close()
    return count


def fetch_nifty_mid_select_range(start_date: str, end_date: str) -> list[dict]:
    """
    Fetches historical OHLC data for NIFTY MIDCAP SELECT for a date range (max 365 days)
    using the official NiftyIndices backend API.
    """
    url = "https://www.niftyindices.com/BackPage/getHistoricaldatatabletoString"
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "X-Requested-With": "XMLHttpRequest",
        "Origin": "https://www.niftyindices.com",
        "Referer": "https://www.niftyindices.com/reports/historical-data",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    jsonData = f"{{'name':'NIFTY MID SELECT','startDate':'{start_date}','endDate':'{end_date}','indexName':'Nifty Midcap Select'}}"
    payload = {"cinfo": jsonData}

    records = []
    try:
        if hasattr(cffi_requests, "Session"):
            s = cffi_requests.Session(impersonate="chrome124")
            s.get("https://www.niftyindices.com/reports/historical-data", timeout=10)
            r = s.post(url, json=payload, headers=headers, timeout=15)
        else:
            r = cffi_requests.post(url, json=payload, headers=headers, timeout=15)

        if r.status_code == 200:
            data = json.loads(r.text)
            for row in data:
                try:
                    dt_raw = row.get("HistoricalDate")
                    if not dt_raw:
                        continue
                    dt_obj = datetime.strptime(dt_raw.strip(), "%d %b %Y")
                    open_val = row.get("OPEN", "0").replace(",", "").strip()
                    high_val = row.get("HIGH", "0").replace(",", "").strip()
                    low_val = row.get("LOW", "0").replace(",", "").strip()
                    close_val = row.get("CLOSE", "0").replace(",", "").strip()

                    # Skip invalid string placeholders like '-'
                    if any(v == "-" for v in [open_val, high_val, low_val, close_val]):
                        continue

                    records.append(
                        {
                            "date": dt_obj.strftime("%Y-%m-%d"),
                            "symbol": SYMBOL_KEY,
                            "open": float(open_val),
                            "high": float(high_val),
                            "low": float(low_val),
                            "close": float(close_val),
                            "volume": 0.0,
                        }
                    )
                except Exception:
                    continue
    except Exception as e:
        print(f"[ERROR] Failed fetching range {start_date} to {end_date}: {e}")
    return records


def backfill_nifty_mid_select(
    start_year: int = 2021, end_year: int | None = None, db_path: str = DB_PATH
) -> int:
    """
    Backfills all available historical data from start_year to today in yearly increments.
    """
    now = datetime.today()
    if end_year is None:
        end_year = now.year

    print(
        f"[NIFTY MID SELECT] Ingesting official NSE/NiftyIndices historical data from {start_year} to {end_year}..."
    )

    all_records = []
    for y in range(start_year, end_year + 1):
        if y == 2021:
            s_str = "04-Oct-2021"
            e_str = "31-Dec-2021"
        elif y == end_year:
            s_str = f"01-Jan-{y}"
            e_str = now.strftime("%d-%b-%Y")
        else:
            s_str = f"01-Jan-{y}"
            e_str = f"31-Dec-{y}"

        print(f"  Fetching {s_str} to {e_str}...")
        recs = fetch_nifty_mid_select_range(s_str, e_str)
        print(f"    -> Received {len(recs)} trading days.")
        all_records.extend(recs)

    # Deduplicate and sort by date
    df = pd.DataFrame(all_records).drop_duplicates(subset=["date"]).sort_values("date")
    clean_recs = df.to_dict(orient="records")
    inserted = upsert_records(clean_recs, db_path=db_path)
    print(
        f"[SUCCESS] Successfully ingested {inserted} total historical records of {SYMBOL_KEY} into {db_path}."
    )
    return inserted


def sync_recent_days(days: int = 15, db_path: str = DB_PATH) -> int:
    """Syncs the most recent N days."""
    now = datetime.today()
    start_dt = now - timedelta(days=days)
    s_str = start_dt.strftime("%d-%b-%Y")
    e_str = now.strftime("%d-%b-%Y")
    print(f"[NIFTY MID SELECT] Syncing recent {days} days ({s_str} to {e_str})...")
    recs = fetch_nifty_mid_select_range(s_str, e_str)
    inserted = upsert_records(recs, db_path=db_path)
    print(f"[SUCCESS] Synced {inserted} recent records into {db_path}.")
    return inserted


def main():
    parser = argparse.ArgumentParser(
        description="Scrape and backfill official NIFTY MIDCAP SELECT historical data from NSE/NiftyIndices."
    )
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Run full historical backfill from Oct 2021 inception to today.",
    )
    parser.add_argument(
        "--start-year",
        type=int,
        default=2021,
        help="Start year for backfill (default: 2021).",
    )
    parser.add_argument(
        "--days", type=int, default=15, help="Sync recent N days (default: 15)."
    )
    args = parser.parse_args()

    if args.backfill:
        backfill_nifty_mid_select(start_year=args.start_year)
    else:
        sync_recent_days(days=args.days)


if __name__ == "__main__":
    main()
