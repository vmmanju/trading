"""
Script to expand the universe to the entire NSE 500.
Fetches NIFTY 500 list, syncs standard Stock definitions, updates prices, and
triggers full factor/scoring computation for user recommendation capability.

Symbol corrections are applied automatically so renamed/demerged stocks
don't cause yfinance download failures.
"""

import os
import socket
import sys
from pathlib import Path

os.environ["DATA_PROVIDER"] = "YFINANCE"

# Set a global socket timeout (15 seconds) to prevent yfinance or other requests from hanging indefinitely.
socket.setdefaulttimeout(15)

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from services.stock_update_pipeline import update_stocks_and_scores
from services.universe_loader import sync_universe_with_db

# ── Symbol corrections ────────────────────────────────────────────────────
# Wikipedia or NSE may still list old symbols for stocks that were renamed
# or demerged.  This map ensures we always use the current yfinance symbol.
#   old_symbol -> (new_symbol, new_name, new_sector)
# To handle a new rename, just add a line here and re-run.
SYMBOL_RENAMES = {
    "GMRINFRASTRUCT.NS": ("GMRAIRPORT.NS", "GMR Airports Limited", "Industrials"),
    "SUVENPHAR.NS": ("SUVEN.NS", "Suven Life Sciences Limited", "Healthcare"),
    "PEL.NS": ("PIRAMALFIN.NS", "Piramal Finance Limited", "Financial Services"),
    "TATAMOTORS.NS": ("TMCV.NS", "Tata Motors Commercial Vehicles", "Automobile"),
    "SWANENERGY.NS": ("SWANCORP.NS", "Swan Corp Limited", "Industrials"),
}

# Symbols to silently drop (delisted, yfinance and nselib both return nothing)
SYMBOL_BLACKLIST = {"ISEC.NS"}

# Extra symbols to inject that Wikipedia might miss (demerger secondaries, etc.)
EXTRA_SYMBOLS = [
    {"symbol": "TMPV.NS", "name": "Tata Motors Passenger Vehicles Limited", "sector": "Automobile"},
]


def apply_symbol_corrections(records: list[dict]) -> list[dict]:
    """Apply renames, blacklist, and extras to the raw NIFTY 500 list."""
    corrected = []
    seen = set()
    for rec in records:
        sym = rec["symbol"]

        # Skip blacklisted
        if sym in SYMBOL_BLACKLIST:
            continue

        # Apply rename
        if sym in SYMBOL_RENAMES:
            new_sym, new_name, new_sector = SYMBOL_RENAMES[sym]
            rec = {"symbol": new_sym, "name": new_name, "sector": new_sector}
            sym = new_sym

        if sym not in seen:
            corrected.append(rec)
            seen.add(sym)

    # Inject extras
    for extra in EXTRA_SYMBOLS:
        if extra["symbol"] not in seen:
            corrected.append(extra)
            seen.add(extra["symbol"])

    return corrected


def fetch_nifty_500() -> list[dict]:
    """Fetch NIFTY 500 list from Wikipedia using requests and pandas."""
    import io

    import pandas as pd
    import requests

    try:
        url = "https://en.wikipedia.org/wiki/NIFTY_500"
        headers = {"User-Agent": "Mozilla/5.0"}
        res = requests.get(url, headers=headers, timeout=10)
        res.raise_for_status()

        tables = pd.read_html(io.StringIO(res.text))

        # Find the constituents table
        df = None
        for t in tables:
            if len(t) > 400:
                df = t
                break

        if df is None:
            print("Could not find the NIFTY 500 table on the Wikipedia page.")
            return []

        # In some pandas versions, the header is read as row 0
        if 0 in df.columns:
            df.columns = df.iloc[0]
            df = df.drop(0)

        records = []
        for _, row in df.iterrows():
            sym = str(row.get("Symbol", ""))
            if not sym or sym.lower() == "nan":
                continue

            name = str(row.get("Company Name", sym))
            sector = str(row.get("Industry", "General"))

            # Format to Yahoo Finance format
            yf_sym = f"{sym.strip()}.NS"
            records.append({"symbol": yf_sym, "name": name.strip(), "sector": sector.strip()})

        # Apply corrections for renamed/demerged/delisted symbols
        records = apply_symbol_corrections(records)
        return records
    except Exception as e:
        print(
            f"Failed to fetch NIFTY 500 from Wikipedia: {e}. Falling back to existing DB stocks..."
        )
        try:
            from app.database import get_db_context
            from app.models import Stock

            with get_db_context() as db:
                db_stocks = db.query(Stock).filter(Stock.symbol.like("%.NS")).all()
                if db_stocks:
                    records = [
                        {
                            "symbol": s.symbol,
                            "name": s.name or s.symbol,
                            "sector": s.sector or "General",
                        }
                        for s in db_stocks
                    ]
                    print(f"Loaded {len(records)} existing NSE stocks from database.")
                    return records
        except Exception as db_err:
            print(f"DB fallback failed: {db_err}")
        return []


def main():
    import os

    os.environ.setdefault("DATA_PROVIDER", "YFINANCE")
    print("=== Expanding DB Universe to NIFTY 500 ===")

    records = fetch_nifty_500()
    if not records:
        print("Could not fetch NIFTY 500 symbols. Aborting.")
        return

    print(f"Successfully fetched {len(records)} symbols from NSE.")

    print("\n--- Synchronizing Universe to Database ---")
    sync_universe_with_db(records)

    print("\n--- Updating Prices and Precomputing Scores for All DB Stocks ---")
    summary = update_stocks_and_scores(force_recompute=True, include_fundamentals=False)

    print(
        f"Processed: {summary['processed']}, "
        f"Inserted rows: {summary['inserted']}, "
        f"Skipped rows: {summary['skipped']}, "
        f"Recomputed scores: {summary['recomputed']}"
    )

    print(
        "\n[DONE] NSE 500 Update Complete. The Recommendation engine is now populated with the full universe."
    )


if __name__ == "__main__":
    main()
