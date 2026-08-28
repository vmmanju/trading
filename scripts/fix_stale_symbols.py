"""
One-time script: Fix stale/renamed symbols in the database.

Background:
  - Several NIFTY 500 stocks were renamed or demerged on NSE.
  - Our DB still has the old symbols which yfinance can't resolve.
  - This script updates them to their current NSE symbols so
    yfinance can fetch price data going forward.

Safe to re-run: it only updates symbols that still exist with the old name.
"""

import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from sqlalchemy import delete, select

from app.database import get_db_context
from app.models import Factor, Price, Score, Stock

# ── Symbol rename mapping ──────────────────────────────────────────────────
# old_symbol -> (new_symbol, new_name, new_sector)
RENAMES = {
    "GMRINFRASTRUCT.NS": ("GMRAIRPORT.NS", "GMR Airports Limited", "Industrials"),
    "SUVENPHAR.NS": ("SUVEN.NS", "Suven Life Sciences Limited", "Healthcare"),
    "PEL.NS": ("PIRAMALFIN.NS", "Piramal Finance Limited", "Financial Services"),
}

# Demergers: one old symbol becomes two new symbols.
# We update the old row to the primary entity and insert the secondary.
DEMERGERS = {
    "TATAMOTORS.NS": {
        "primary": ("TMCV.NS", "Tata Motors Commercial Vehicles", "Automobile"),
        "secondary": ("TMPV.NS", "Tata Motors Passenger Vehicles Limited", "Automobile"),
    },
}

# Truly delisted/defunct — remove from universe to keep it clean
DELISTED = [
    "ISEC.NS",
    # SWANENERGY.NS — renamed to SWANCORP on NSE but yfinance doesn't have it either
    # Keep for now, may revisit if yfinance adds SWANCORP.NS
]


def fix_symbols():
    print("=" * 70)
    print("One-time Symbol Fix: Updating stale/renamed symbols")
    print("=" * 70)

    # ── 1. Simple renames ──────────────────────────────────────────────────
    print("\n--- Simple Renames ---")
    for old_sym, (new_sym, new_name, new_sector) in RENAMES.items():
        with get_db_context() as db:
            stock = db.execute(select(Stock).where(Stock.symbol == old_sym)).scalar_one_or_none()
            if stock is None:
                print(f"  {old_sym}: not in DB (already fixed or never added)")
                continue

            # Check if new symbol already exists
            existing_new = db.execute(
                select(Stock).where(Stock.symbol == new_sym)
            ).scalar_one_or_none()
            if existing_new:
                print(
                    f"  {old_sym}: new symbol {new_sym} already exists (id={existing_new.id}), skipping"
                )
                continue

            old_id = stock.id
            stock.symbol = new_sym
            stock.name = new_name
            if new_sector:
                stock.sector = new_sector
            print(f"  {old_sym} -> {new_sym} (id={old_id}, name={new_name})")

    # ── 2. Demergers ───────────────────────────────────────────────────────
    print("\n--- Demergers ---")
    for old_sym, parts in DEMERGERS.items():
        primary = parts["primary"]
        secondary = parts["secondary"]

        with get_db_context() as db:
            stock = db.execute(select(Stock).where(Stock.symbol == old_sym)).scalar_one_or_none()
            if stock is None:
                print(f"  {old_sym}: not in DB (already fixed or never added)")
                continue

            # Check if primary already exists
            existing_primary = db.execute(
                select(Stock).where(Stock.symbol == primary[0])
            ).scalar_one_or_none()
            if existing_primary:
                print(f"  {old_sym}: primary {primary[0]} already exists, skipping rename")
            else:
                # Delete old price/factor/score data — it's for the combined entity
                # and mixing pre-demerger prices with post-demerger prices would be wrong
                old_id = stock.id
                n_prices = db.execute(delete(Price).where(Price.stock_id == old_id)).rowcount
                n_factors = db.execute(delete(Factor).where(Factor.stock_id == old_id)).rowcount
                n_scores = db.execute(delete(Score).where(Score.stock_id == old_id)).rowcount
                print(
                    f"  {old_sym}: cleared {n_prices} prices, {n_factors} factors, {n_scores} scores (pre-demerger data)"
                )

                stock.symbol = primary[0]
                stock.name = primary[1]
                stock.sector = primary[2]
                print(f"  {old_sym} -> {primary[0]} (primary, id={old_id})")

            # Insert secondary entity if not exists
            existing_sec = db.execute(
                select(Stock).where(Stock.symbol == secondary[0])
            ).scalar_one_or_none()
            if existing_sec:
                print(f"  Secondary {secondary[0]} already exists (id={existing_sec.id})")
            else:
                new_stock = Stock(symbol=secondary[0], name=secondary[1], sector=secondary[2])
                db.add(new_stock)
                db.flush()
                print(
                    f"  Inserted secondary: {secondary[0]} (id={new_stock.id}, name={secondary[1]})"
                )

    # ── 3. Mark delisted ───────────────────────────────────────────────────
    print("\n--- Delisted / Defunct ---")
    for sym in DELISTED:
        with get_db_context() as db:
            stock = db.execute(select(Stock).where(Stock.symbol == sym)).scalar_one_or_none()
            if stock is None:
                print(f"  {sym}: not in DB")
                continue

            # Remove price data (it's stale/empty anyway)
            old_id = stock.id
            n_prices = db.execute(delete(Price).where(Price.stock_id == old_id)).rowcount
            n_factors = db.execute(delete(Factor).where(Factor.stock_id == old_id)).rowcount
            n_scores = db.execute(delete(Score).where(Score.stock_id == old_id)).rowcount

            # Delete the stock itself
            db.execute(delete(Stock).where(Stock.id == old_id))
            print(
                f"  {sym}: REMOVED (id={old_id}, had {n_prices} prices, {n_factors} factors, {n_scores} scores)"
            )

    # ── 4. Handle SWANENERGY separately ────────────────────────────────────
    print("\n--- Special Cases ---")
    with get_db_context() as db:
        swan = db.execute(select(Stock).where(Stock.symbol == "SWANENERGY.NS")).scalar_one_or_none()
        if swan:
            # Try renaming to SWANCORP.NS — nselib confirms it exists on NSE
            # but yfinance doesn't have it yet. Keep it but note the issue.
            existing = db.execute(
                select(Stock).where(Stock.symbol == "SWANCORP.NS")
            ).scalar_one_or_none()
            if not existing:
                swan.symbol = "SWANCORP.NS"
                swan.name = "Swan Corp Limited"
                print(
                    "  SWANENERGY.NS -> SWANCORP.NS (yfinance may still fail; nselib confirms it exists)"
                )
            else:
                print("  SWANCORP.NS already exists")
        else:
            print("  SWANENERGY.NS: not in DB")

    # ── 5. Summary ─────────────────────────────────────────────────────────
    print("\n--- Final State ---")
    with get_db_context() as db:
        from sqlalchemy import func

        total_stocks = db.execute(select(func.count(Stock.id))).scalar()
        stocks_with_prices = db.execute(select(func.count(func.distinct(Price.stock_id)))).scalar()
        stocks_without_prices = (
            db.execute(
                select(Stock.symbol).where(~Stock.id.in_(select(func.distinct(Price.stock_id))))
            )
            .scalars()
            .all()
        )

    print(f"  Total stocks in DB: {total_stocks}")
    print(f"  Stocks with price data: {stocks_with_prices}")
    print(f"  Stocks with ZERO prices: {len(stocks_without_prices)}")
    if stocks_without_prices:
        print(f"  Missing: {stocks_without_prices}")

    print("\n[DONE] Symbol fix complete.")
    print("Next step: Run update_db_all_nse.py to fetch prices for the corrected symbols.")


if __name__ == "__main__":
    fix_symbols()
