"""
Script to populate the database with NASDAQ 100 stocks and run the full
analysis pipeline (prices → factors → scores).

Usage:
    python scripts/update_db_nasdaq.py                  # full update
    python scripts/update_db_nasdaq.py --check-size     # estimate DB size first
    python scripts/update_db_nasdaq.py --web             # update Neon (web) DB
"""

import os
import sys
from pathlib import Path

os.environ["DATA_PROVIDER"] = "YFINANCE"

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


import argparse

from services.nasdaq_universe_loader import load_nasdaq_100, sync_nasdaq_with_db
from services.stock_update_pipeline import update_stocks_and_scores


def estimate_db_size_impact(n_stocks: int, history_years: int = 1) -> dict:
    """Estimate the additional DB size from adding NASDAQ stocks.

    Assumptions (conservative):
        - ~252 trading days/year
        - Price row: ~80 bytes
        - Factor row: ~100 bytes
        - Score row: ~60 bytes
        - Fundamental row: ~120 bytes, ~8 quarters per stock

    Returns dict with estimated sizes in MB.
    """
    trading_days = int(252 * history_years)
    price_rows = n_stocks * trading_days
    factor_rows = n_stocks * trading_days
    score_rows = n_stocks * trading_days
    fundamental_rows = n_stocks * 8  # ~8 quarters

    price_mb = (price_rows * 80) / (1024 * 1024)
    factor_mb = (factor_rows * 100) / (1024 * 1024)
    score_mb = (score_rows * 60) / (1024 * 1024)
    fundamental_mb = (fundamental_rows * 120) / (1024 * 1024)
    stock_mb = (n_stocks * 200) / (1024 * 1024)

    total_mb = price_mb + factor_mb + score_mb + fundamental_mb + stock_mb

    return {
        "n_stocks": n_stocks,
        "history_years": history_years,
        "price_rows": price_rows,
        "price_mb": round(price_mb, 2),
        "factor_mb": round(factor_mb, 2),
        "score_mb": round(score_mb, 2),
        "fundamental_mb": round(fundamental_mb, 2),
        "stock_mb": round(stock_mb, 2),
        "total_estimated_mb": round(total_mb, 2),
    }


# Neon compresses data heavily; raw PostgreSQL data is typically 4-6× larger
# than Neon's billed "logical size".  We use 5.0 as the default ratio.
NEON_COMPRESSION_RATIO = 5.0
NEON_FREE_TIER_MB = 512


def check_neon_db_size(neon_dashboard_mb: float | None = None) -> dict | None:
    """Query the current database size.

    Uses ``pg_relation_size()`` (data-only, no indexes) to measure actual
    data, then estimates the Neon billed size using a compression ratio.

    Parameters
    ----------
    neon_dashboard_mb : float, optional
        If provided, this is the *actual* size shown on the Neon dashboard.
        The compression ratio will be derived from it instead of using the
        default estimate.

    Returns dict with size info or None if querying fails.
    """
    from sqlalchemy import text

    from app.database import get_db_context

    try:
        with get_db_context() as db:
            # Per-table sizes: data-only (no indexes / TOAST bloat)
            table_sizes = db.execute(text("""
                SELECT relname AS table_name,
                       pg_relation_size(quote_ident(relname)) AS data_bytes,
                       pg_total_relation_size(quote_ident(relname)) AS total_bytes,
                       pg_indexes_size(quote_ident(relname)) AS index_bytes
                FROM pg_class
                WHERE relkind = 'r'
                  AND relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'public')
                ORDER BY data_bytes DESC
            """)).all()

        data_total = sum(r[1] for r in table_sizes)
        index_total = sum(r[3] for r in table_sizes)
        data_mb = data_total / (1024 * 1024)
        index_mb = index_total / (1024 * 1024)

        # Derive compression ratio from dashboard if provided
        if neon_dashboard_mb and neon_dashboard_mb > 0:
            compression = data_mb / neon_dashboard_mb
        else:
            compression = NEON_COMPRESSION_RATIO

        estimated_neon_mb = data_mb / compression

        tables = {
            r[0]: {
                "data_mb": round(r[1] / (1024 * 1024), 2),
                "index_mb": round(r[3] / (1024 * 1024), 2),
                "total_mb": round(r[2] / (1024 * 1024), 2),
            }
            for r in table_sizes
        }

        return {
            "data_only_mb": round(data_mb, 2),
            "index_mb": round(index_mb, 2),
            "estimated_neon_mb": round(estimated_neon_mb, 2),
            "compression_ratio": round(compression, 1),
            "table_sizes": tables,
            "free_tier_limit_mb": NEON_FREE_TIER_MB,
            "remaining_mb": round(NEON_FREE_TIER_MB - estimated_neon_mb, 2),
        }
    except Exception as e:
        print(f"Could not query database size: {e}")
        return None


def main():
    parser = argparse.ArgumentParser(description="Update DB with NASDAQ 100 stocks")
    parser.add_argument(
        "--check-size",
        action="store_true",
        help="Estimate DB size impact and check Neon free tier limits",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Target the web (Neon) database instead of local",
    )
    parser.add_argument(
        "--skip-if-over-limit",
        action="store_true",
        help="Abort if combined size would exceed Neon free tier",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("  NASDAQ 100 Stock Analysis Pipeline")
    print("=" * 60)

    # Load the universe
    records = load_nasdaq_100()
    print(f"\nLoaded {len(records)} NASDAQ stocks.")

    # Size estimation
    if args.check_size or args.skip_if_over_limit:
        print("\n--- DB Size Estimation ---")
        estimate = estimate_db_size_impact(len(records), history_years=1)
        print(f"  Estimated additional raw data: {estimate['total_estimated_mb']:.1f} MB")
        print(f"    Prices:       {estimate['price_mb']:.1f} MB ({estimate['price_rows']:,} rows)")
        print(f"    Factors:      {estimate['factor_mb']:.1f} MB")
        print(f"    Scores:       {estimate['score_mb']:.1f} MB")
        print(f"    Fundamentals: {estimate['fundamental_mb']:.1f} MB")

        neon_actual = args.neon_size if hasattr(args, "neon_size") else None
        db_info = check_neon_db_size(neon_dashboard_mb=neon_actual)
        if db_info:
            print(f"\n  Current data (raw PG):    {db_info['data_only_mb']:.1f} MB")
            print(f"  Compression ratio:       ~{db_info['compression_ratio']:.1f}x")
            print(f"  Estimated Neon size:     {db_info['estimated_neon_mb']:.1f} MB")
            print(f"  Free tier limit:         {db_info['free_tier_limit_mb']} MB")

            new_neon_estimate = estimate["total_estimated_mb"] / db_info["compression_ratio"]
            projected = db_info["estimated_neon_mb"] + new_neon_estimate
            print(f"  NASDAQ addition (Neon):  ~{new_neon_estimate:.1f} MB")
            print(f"  Projected combined:      ~{projected:.1f} MB")
            print(f"  Headroom:                ~{db_info['free_tier_limit_mb'] - projected:.1f} MB")

            if projected > db_info["free_tier_limit_mb"]:
                print("\n  [!] WARNING: Combined size would EXCEED the Neon free tier!")
                if args.skip_if_over_limit:
                    print("  Aborting due to --skip-if-over-limit flag.")
                    return
            else:
                print("\n  [OK] Combined size is within the Neon free tier limit.")

            if args.check_size:
                print("\n  Per-table breakdown (current, data-only):")
                for table, sizes in db_info["table_sizes"].items():
                    print(
                        f"    {table:30s}  data={sizes['data_mb']:7.2f} MB  idx={sizes['index_mb']:7.2f} MB"
                    )
        else:
            print("  Could not query current DB size (may not be connected to Neon).")

        if args.check_size and not args.web:
            print("\nSize check complete. Use --web to actually run the update.")
            return

    # Sync universe to DB
    print("\n--- Synchronizing NASDAQ Universe to Database ---")
    sync_nasdaq_with_db(records)

    # Get just the Nasdaq symbols for targeted update
    nasdaq_symbols = [r["symbol"] for r in records]

    # Run full pipeline
    print("\n--- Updating Prices and Precomputing Scores ---")
    summary = update_stocks_and_scores(
        symbols=nasdaq_symbols,
        force_recompute=True,
        include_fundamentals=True,
    )
    print(
        f"Processed: {summary['processed']}, "
        f"Inserted rows: {summary['inserted']}, "
        f"Skipped rows: {summary['skipped']}, "
        f"Recomputed scores: {summary['recomputed']}"
    )

    print("\n" + "=" * 60)
    print("  [DONE] NASDAQ 100 Update Complete.")
    print("=" * 60)


if __name__ == "__main__":
    main()
