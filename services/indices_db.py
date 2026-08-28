"""
indices_db.py

Service to interface with data/history/indices_history.db.
Provides fast local retrieval of daily OHLC index price data and incremental updates.
"""

import json
import socket
import sqlite3
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

# Set global socket timeout to 5 seconds to prevent scraper hangs
socket.setdefaulttimeout(5)


_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

INDICES_DB_PATH = _project_root / "data" / "history" / "indices_history.db"

INDICES_CONFIG = [
    {"symbol": "^NSEI", "name": "Nifty 50"},
    {"symbol": "^NSEBANK", "name": "Bank Nifty"},
    {"symbol": "NIFTY_FIN_SERVICE.NS", "name": "Finnifty"},
    {"symbol": "^NSEMDCP50", "name": "Midcap Nifty 50"},
    {"symbol": "NIFTY_MID_SELECT.NS", "name": "Nifty Midcap Select"},
    {"symbol": "^BSESN", "name": "SENSEX"},
    {"symbol": "^IXIC", "name": "NASDAQ Composite"},
    {"symbol": "BZ=F", "name": "Brent Crude Oil"},
    {"symbol": "^HSI", "name": "Hang Seng"},
    {"symbol": "^TNX", "name": "US 10Y Bond Yield"},
    {"symbol": "^INDIAVIX", "name": "India VIX"},
]



def init_indices_db():
    """Ensure database and tables exist."""
    INDICES_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(INDICES_DB_PATH)
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS indices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS index_prices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT NOT NULL,
        date TEXT NOT NULL,
        open REAL,
        high REAL,
        low REAL,
        close REAL,
        volume REAL,
        FOREIGN KEY (symbol) REFERENCES indices (symbol) ON DELETE CASCADE,
        UNIQUE(symbol, date)
    );

    CREATE TABLE IF NOT EXISTS fii_dii_history (
        date TEXT PRIMARY KEY,
        fii_net REAL,
        dii_net REAL,
        dii_fii_diff REAL,
        ratio REAL,
        fii_net_change REAL
    );

    CREATE INDEX IF NOT EXISTS idx_index_prices_sym_date ON index_prices(symbol, date);
    CREATE INDEX IF NOT EXISTS idx_fii_dii_date ON fii_dii_history(date);
    """)
    for idx in INDICES_CONFIG:
        cur.execute(
            "INSERT OR IGNORE INTO indices (symbol, name) VALUES (?, ?)",
            (idx["symbol"], idx["name"]),
        )
    conn.commit()
    conn.close()


def get_index_price_history(
    symbol: str, start_date: str | None = None, end_date: str | None = None
):
    """Fetch daily OHLC DataFrame for index from local SQLite database."""
    import pandas as pd

    init_indices_db()
    conn = sqlite3.connect(INDICES_DB_PATH)
    query = "SELECT date, open, high, low, close, volume FROM index_prices WHERE symbol = ?"
    params = [symbol]

    if start_date:
        query += " AND date >= ?"
        params.append(str(start_date))
    if end_date:
        query += " AND date <= ?"
        params.append(str(end_date))

    query += " ORDER BY date ASC"

    df = pd.read_sql_query(query, conn, params=params)
    conn.close()

    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
        df.set_index("date", inplace=True)
    return df


def get_index_session_data(
    symbol: str, target_date_str: str
) -> tuple[float | None, float | None]:
    """Retrieve (open, close) values for index on target date from local database."""
    init_indices_db()
    conn = sqlite3.connect(INDICES_DB_PATH)
    cur = conn.cursor()
    row = cur.execute(
        "SELECT open, close FROM index_prices WHERE symbol = ? AND date = ?",
        (symbol, target_date_str),
    ).fetchone()
    conn.close()
    if row:
        return row[0], row[1]
    return None, None


def fetch_and_store_fii_dii() -> int:
    """Fetch recent FII/DII net flows and store in fii_dii_history table."""
    init_indices_db()
    conn = sqlite3.connect(INDICES_DB_PATH)
    cur = conn.cursor()

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }

    inserted = 0
    try:
        url = "https://www.niftytrader.in/fii-dii-activity/"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8")
            if "__NEXT_DATA__" in html:
                import re

                m = re.search(
                    r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html
                )
                if m:
                    data = json.loads(m.group(1))
                    props = data.get("props", {}).get("pageProps", {})
                    series = props.get("series") or props.get("initialChartData", {}).get(
                        "data", {}
                    ).get("fii_dii_data", [])

                    # Sort series by date ascending to calculate daily FII change correctly
                    series_sorted = sorted(series, key=lambda x: str(x.get("created_at"))[:10])

                    rows = []
                    prev_fii = None
                    for item in series_sorted:
                        dt = item.get("created_at")
                        if dt:
                            dt_str = dt[:10]
                            fii_net = float(item.get("fii_net_value", 0.0))
                            dii_net = float(item.get("dii_net_value", 0.0))
                            diff = dii_net - fii_net
                            ratio = (diff / dii_net) if dii_net != 0 else 0.0

                            fii_change = (fii_net - prev_fii) if prev_fii is not None else 0.0
                            prev_fii = fii_net

                            rows.append((dt_str, fii_net, dii_net, diff, ratio, fii_change))

                    if rows:
                        cur.executemany(
                            "INSERT OR REPLACE INTO fii_dii_history (date, fii_net, dii_net, dii_fii_diff, ratio, fii_net_change) VALUES (?, ?, ?, ?, ?, ?)",
                            rows,
                        )
                        inserted = len(rows)
    except Exception as e:
        print(f"  [WARNING] FII/DII fetch failed: {e}")

    conn.commit()
    conn.close()
    return inserted


def get_fii_dii_records(
    start_date: str | None = None, end_date: str | None = None
) -> dict[str, dict]:
    """Retrieve FII/DII data map {date_str: {fii_net, dii_net, dii_fii, ratio, fii_change}}."""
    init_indices_db()
    conn = sqlite3.connect(INDICES_DB_PATH)
    cur = conn.cursor()

    # Ensure fii_net_change column exists
    try:
        cur.execute("ALTER TABLE fii_dii_history ADD COLUMN fii_net_change REAL")
    except Exception:
        pass

    query = (
        "SELECT date, fii_net, dii_net, dii_fii_diff, ratio, fii_net_change FROM fii_dii_history"
    )
    params = []
    where_clauses = []

    if start_date:
        where_clauses.append("date >= ?")
        params.append(start_date)
    if end_date:
        where_clauses.append("date <= ?")
        params.append(end_date)

    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)

    rows = cur.execute(query, params).fetchall()
    conn.close()

    res = {}
    for r in rows:
        res[r[0]] = {
            "fii_net": r[1],
            "dii_net": r[2],
            "dii_fii": r[3],
            "ratio": r[4],
            "fii_change": r[5] if len(r) > 5 and r[5] is not None else 0.0,
        }
    return res


def update_indices_database() -> int:
    """Incrementally update all indices and FII/DII data to current date."""
    init_indices_db()
    conn = sqlite3.connect(INDICES_DB_PATH)
    cur = conn.cursor()

    today_str = date.today().isoformat()
    inserted_total = 0

    import urllib.parse

    headers = {"User-Agent": "Mozilla/5.0"}

    for idx in INDICES_CONFIG:
        symbol = idx["symbol"]
        last_d = cur.execute(
            "SELECT MAX(date) FROM index_prices WHERE symbol = ?", (symbol,)
        ).fetchone()[0]

        if not last_d or last_d < today_str:
            start_p = 0
            if last_d:
                dt_obj = datetime.strptime(last_d, "%Y-%m-%d") + timedelta(days=1)
                start_p = int(dt_obj.timestamp())

            encoded = urllib.parse.quote(symbol, safe="")
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&period1={start_p}&period2=2147483647"
            req = urllib.request.Request(url, headers=headers)

            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    result = data["chart"]["result"][0]
                    timestamps = result.get("timestamp", [])
                    quote = result["indicators"]["quote"][0]
                    opens = quote.get("open", [])
                    highs = quote.get("high", [])
                    lows = quote.get("low", [])
                    closes = quote.get("close", [])
                    volumes = quote.get("volume", [])

                    to_ins = []
                    for t, op, hi, lo, cl, vol in zip(
                        timestamps, opens, highs, lows, closes, volumes
                    ):
                        if t and cl is not None:
                            dt_str = datetime.fromtimestamp(t).strftime("%Y-%m-%d")
                            to_ins.append(
                                (
                                    symbol,
                                    dt_str,
                                    float(op) if op else None,
                                    float(hi) if hi else None,
                                    float(lo) if lo else None,
                                    float(cl) if cl else None,
                                    float(vol) if vol else 0.0,
                                )
                            )

                    if to_ins:
                        cur.executemany(
                            "INSERT OR IGNORE INTO index_prices (symbol, date, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            to_ins,
                        )
                        inserted_total += len(to_ins)
            except Exception as e:
                print(f"  [WARNING] Could not update index {symbol}: {e}")

    conn.commit()
    conn.close()

    # Also fetch and update FII/DII history
    fetch_and_store_fii_dii()
    return inserted_total


if __name__ == "__main__":
    inserted = update_indices_database()
    print(f"Updated indices_history.db: {inserted} new index records inserted.")
    fii_data = get_fii_dii_records()
    print(f"FII/DII Records stored: {len(fii_data)} days.")
