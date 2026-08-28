"""
build_history_databases.py

Generates and populates two SQLite databases under data/history/:
1. core_stocks.db: Built from postgres backup CSVs (stocks, prices, fundamentals, factors, scores)
   and incrementally updated up to today via yfinance.
2. indices_history.db: Contains max historical daily OHLC data for:
   - Nifty 50 (^NSEI)
   - Bank Nifty (^NSEBANK)
   - Midcap Nifty 50 (^NSEMDCP50)
   - SENSEX (^BSESN)
   - Benchmark Macro Indicators (^IXIC, BZ=F, ^HSI, ^TNX, ^INDIAVIX)
   Updated up to today.
"""

import csv
import json
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

HISTORY_DIR = _project_root / "data" / "history"
BACKUP_DIR = _project_root / "backups" / "postgres_backup_20260605_175222"
CORE_DB_PATH = HISTORY_DIR / "core_stocks.db"
INDICES_DB_PATH = HISTORY_DIR / "indices_history.db"

HISTORY_DIR.mkdir(parents=True, exist_ok=True)


def fetch_yahoo_chart_data(symbol: str, period1: int = 0, period2: int = 2147483647) -> list:
    """Fetch daily OHLCV historical candles using Yahoo Chart API."""
    import urllib.parse

    encoded = urllib.parse.quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&period1={period1}&period2={period2}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            result = data["chart"]["result"][0]
            timestamps = result.get("timestamp", [])
            quote = result["indicators"]["quote"][0]
            opens = quote.get("open", [])
            highs = quote.get("high", [])
            lows = quote.get("low", [])
            closes = quote.get("close", [])
            volumes = quote.get("volume", [])

            rows = []
            for t, op, hi, lo, cl, vol in zip(timestamps, opens, highs, lows, closes, volumes):
                if t and cl is not None:
                    dt_str = datetime.fromtimestamp(t).strftime("%Y-%m-%d")
                    rows.append(
                        {
                            "date": dt_str,
                            "open": float(op) if op is not None else None,
                            "high": float(hi) if hi is not None else None,
                            "low": float(lo) if lo is not None else None,
                            "close": float(cl) if cl is not None else None,
                            "volume": float(vol) if vol is not None else 0.0,
                        }
                    )
            return rows
    except Exception as e:
        print(f"    [WARNING] Yahoo chart fetch failed for {symbol}: {e}")
        return []


# ==============================================================================
# 1. BUILD CORE STOCKS DATABASE (core_stocks.db)
# ==============================================================================


def build_core_stocks_db():
    print(f"\n--- [1/2] Building Core Stocks Database at {CORE_DB_PATH} ---")

    conn = sqlite3.connect(CORE_DB_PATH)
    cur = conn.cursor()

    # 1. Create tables matching SQLAlchemy models
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS stocks (
        id INTEGER PRIMARY KEY,
        symbol TEXT UNIQUE NOT NULL,
        name TEXT,
        sector TEXT,
        market_cap REAL,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS prices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stock_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        open REAL,
        high REAL,
        low REAL,
        close REAL,
        volume REAL,
        FOREIGN KEY (stock_id) REFERENCES stocks (id) ON DELETE CASCADE,
        UNIQUE(stock_id, date)
    );

    CREATE TABLE IF NOT EXISTS fundamentals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stock_id INTEGER NOT NULL,
        quarter TEXT NOT NULL,
        revenue REAL,
        net_income REAL,
        eps REAL,
        roe REAL,
        roce REAL,
        debt_equity REAL,
        free_cash_flow REAL,
        FOREIGN KEY (stock_id) REFERENCES stocks (id) ON DELETE CASCADE,
        UNIQUE(stock_id, quarter)
    );

    CREATE TABLE IF NOT EXISTS factors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stock_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        value_score REAL,
        quality_score REAL,
        growth_score REAL,
        momentum_score REAL,
        volatility_score REAL,
        FOREIGN KEY (stock_id) REFERENCES stocks (id) ON DELETE CASCADE,
        UNIQUE(stock_id, date)
    );

    CREATE TABLE IF NOT EXISTS scores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stock_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        composite_score REAL,
        rank INTEGER,
        FOREIGN KEY (stock_id) REFERENCES stocks (id) ON DELETE CASCADE,
        UNIQUE(stock_id, date)
    );

    CREATE TABLE IF NOT EXISTS options_trader_state (
        key TEXT PRIMARY KEY,
        state_json TEXT,
        updated_at TEXT
    );

    CREATE INDEX IF NOT EXISTS idx_prices_stock_date ON prices(stock_id, date);
    """)

    # Ensure factors table has correct columns if it was created with an old schema
    factors_cols = [row[1] for row in cur.execute("PRAGMA table_info(factors)").fetchall()]
    if "value_score" not in factors_cols:
        print("  Migrating factors table schema to match ORM models...")
        cur.execute("DROP TABLE IF EXISTS factors")
        cur.execute("""
        CREATE TABLE factors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stock_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            value_score REAL,
            quality_score REAL,
            growth_score REAL,
            momentum_score REAL,
            volatility_score REAL,
            FOREIGN KEY (stock_id) REFERENCES stocks (id) ON DELETE CASCADE,
            UNIQUE(stock_id, date)
        );
        """)

    # Ensure scores table has UNIQUE(stock_id, date) constraint for SQLite on_conflict
    scores_indexes = cur.execute("PRAGMA index_list(scores)").fetchall()
    has_unique_score = any(idx[2] == 1 for idx in scores_indexes)  # idx[2] is unique flag
    if not has_unique_score:
        print("  Creating UNIQUE index on scores(stock_id, date)...")
        cur.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_scores_stock_date ON scores(stock_id, date)"
        )
        conn.commit()

    # 2. Import CSVs from backup if DB is empty
    stocks_cnt = cur.execute("SELECT COUNT(*) FROM stocks").fetchone()[0]
    if stocks_cnt == 0 and BACKUP_DIR.exists():
        print("  Importing backup CSV files into SQLite...")

        # Stocks
        stocks_csv = BACKUP_DIR / "stocks.csv"
        if stocks_csv.exists():
            with open(stocks_csv, "r", encoding="utf-8") as f:
                r = csv.DictReader(f)
                rows = [
                    (
                        int(row["id"]),
                        row["symbol"],
                        row.get("name"),
                        row.get("sector"),
                        float(row["market_cap"]) if row.get("market_cap") else None,
                        row.get("created_at"),
                    )
                    for row in r
                ]
                cur.executemany(
                    "INSERT OR IGNORE INTO stocks (id, symbol, name, sector, market_cap, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    rows,
                )
            print(f"    Loaded {len(rows):,} stocks")

        # Prices
        prices_csv = BACKUP_DIR / "prices.csv"
        if prices_csv.exists():
            with open(prices_csv, "r", encoding="utf-8") as f:
                r = csv.DictReader(f)
                rows = []
                for row in r:
                    rows.append(
                        (
                            int(row["stock_id"]),
                            row["date"],
                            float(row["open"]) if row.get("open") else None,
                            float(row["high"]) if row.get("high") else None,
                            float(row["low"]) if row.get("low") else None,
                            float(row["close"]) if row.get("close") else None,
                            float(row["volume"]) if row.get("volume") else None,
                        )
                    )
                    if len(rows) >= 50000:
                        cur.executemany(
                            "INSERT OR IGNORE INTO prices (stock_id, date, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            rows,
                        )
                        rows = []
                if rows:
                    cur.executemany(
                        "INSERT OR IGNORE INTO prices (stock_id, date, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        rows,
                    )
            print("    Loaded prices backup CSV")

        # Fundamentals
        fund_csv = BACKUP_DIR / "fundamentals.csv"
        if fund_csv.exists():
            with open(fund_csv, "r", encoding="utf-8") as f:
                r = csv.DictReader(f)
                rows = [
                    (
                        int(row["stock_id"]),
                        row["quarter"],
                        float(row["revenue"]) if row.get("revenue") else None,
                        float(row["net_income"]) if row.get("net_income") else None,
                        float(row["eps"]) if row.get("eps") else None,
                        float(row["roe"]) if row.get("roe") else None,
                        float(row["roce"]) if row.get("roce") else None,
                        float(row["debt_equity"]) if row.get("debt_equity") else None,
                        float(row["free_cash_flow"]) if row.get("free_cash_flow") else None,
                    )
                    for row in r
                ]
                cur.executemany(
                    "INSERT OR IGNORE INTO fundamentals (stock_id, quarter, revenue, net_income, eps, roe, roce, debt_equity, free_cash_flow) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows,
                )

        conn.commit()

    # 3. Incremental update prices from last stored date up to today (August 4, 2026)
    print("  Checking for incremental stock price updates up to today...")
    stocks = cur.execute("SELECT id, symbol FROM stocks").fetchall()
    inserted_total = 0
    today_str = date.today().isoformat()

    # Update stocks missing prices post 2026-06-05
    for stock_id, symbol in stocks:
        last_date = cur.execute(
            "SELECT MAX(date) FROM prices WHERE stock_id = ?", (stock_id,)
        ).fetchone()[0]
        if not last_date or last_date < today_str:
            start_p = 0
            if last_date:
                dt_obj = datetime.strptime(last_date, "%Y-%m-%d") + timedelta(days=1)
                start_p = int(dt_obj.timestamp())

            candles = fetch_yahoo_chart_data(symbol, period1=start_p)
            if candles:
                to_ins = [
                    (stock_id, c["date"], c["open"], c["high"], c["low"], c["close"], c["volume"])
                    for c in candles
                ]
                cur.executemany(
                    "INSERT OR IGNORE INTO prices (stock_id, date, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    to_ins,
                )
                inserted_total += len(to_ins)

    conn.commit()

    total_prices = cur.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
    max_d = cur.execute("SELECT MAX(date) FROM prices").fetchone()[0]
    print(
        f"  [SUCCESS] core_stocks.db ready: {len(stocks):,} stocks | {total_prices:,} price records | Latest date: {max_d}"
    )
    conn.close()


# ==============================================================================
# 2. BUILD INDICES HISTORY DATABASE (indices_history.db)
# ==============================================================================

INDICES_CONFIG = [
    {"symbol": "^NSEI", "name": "Nifty 50"},
    {"symbol": "^NSEBANK", "name": "Bank Nifty"},
    {"symbol": "^NSEMDCP50", "name": "Midcap Nifty 50"},
    {"symbol": "^BSESN", "name": "SENSEX"},
    {"symbol": "^IXIC", "name": "NASDAQ Composite"},
    {"symbol": "BZ=F", "name": "Brent Crude Oil"},
    {"symbol": "^HSI", "name": "Hang Seng"},
    {"symbol": "^TNX", "name": "US 10Y Bond Yield"},
    {"symbol": "^INDIAVIX", "name": "India VIX"},
]



def build_indices_db():
    print(f"\n--- [2/2] Building Indices History Database at {INDICES_DB_PATH} ---")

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

    CREATE INDEX IF NOT EXISTS idx_index_prices_sym_date ON index_prices(symbol, date);
    """)

    # Register configured indices
    for idx in INDICES_CONFIG:
        cur.execute(
            "INSERT OR IGNORE INTO indices (symbol, name) VALUES (?, ?)",
            (idx["symbol"], idx["name"]),
        )
    conn.commit()

    print(
        "  Fetching max available historical daily OHLC data for all 4 indices + macro indicators..."
    )
    today_str = date.today().isoformat()

    for idx in INDICES_CONFIG:
        symbol = idx["symbol"]
        name = idx["name"]

        last_d = cur.execute(
            "SELECT MAX(date) FROM index_prices WHERE symbol = ?", (symbol,)
        ).fetchone()[0]

        if not last_d:
            print(f"    Fetching full max history for {name} ({symbol})...")
            candles = fetch_yahoo_chart_data(symbol, period1=0)
        elif last_d < today_str:
            print(f"    Updating {name} ({symbol}) from {last_d} to {today_str}...")
            dt_obj = datetime.strptime(last_d, "%Y-%m-%d") + timedelta(days=1)
            start_p = int(dt_obj.timestamp())
            candles = fetch_yahoo_chart_data(symbol, period1=start_p)
        else:
            candles = []

        if candles:
            to_ins = [
                (symbol, c["date"], c["open"], c["high"], c["low"], c["close"], c["volume"])
                for c in candles
            ]
            cur.executemany(
                "INSERT OR IGNORE INTO index_prices (symbol, date, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                to_ins,
            )
            conn.commit()
            print(f"      + Inserted {len(candles):,} candles")
        else:
            print("      Already up-to-date.")

    total_idx_rows = cur.execute("SELECT COUNT(*) FROM index_prices").fetchone()[0]
    for idx in INDICES_CONFIG:
        sym = idx["symbol"]
        cnt, min_d, max_d = cur.execute(
            "SELECT COUNT(*), MIN(date), MAX(date) FROM index_prices WHERE symbol = ?", (sym,)
        ).fetchone()
        print(f"  - {idx['name']} ({sym}): {cnt:,} days ({min_d} to {max_d})")

    print(f"  [SUCCESS] indices_history.db ready: {total_idx_rows:,} total index price records.")
    conn.close()


if __name__ == "__main__":
    build_core_stocks_db()
    build_indices_db()
