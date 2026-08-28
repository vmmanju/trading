"""
Utility script to check Neon (web) database size and report whether
additional data (e.g. NASDAQ stocks) can fit within the free tier.

NOTE: Neon compresses data heavily.  ``pg_database_size()`` and
``pg_total_relation_size()`` report raw PostgreSQL sizes that include
indexes, TOAST, WAL overhead, and dead tuples — typically 5-10×
larger than Neon's billed "logical size" shown on the dashboard.

This script uses ``pg_relation_size()`` (data-only) and applies a
compression ratio to estimate the Neon billed size.

Usage:
    python scripts/check_neon_db_size.py
    python scripts/check_neon_db_size.py --neon-size 147   # calibrate with dashboard value
"""

import argparse
import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from scripts.update_db_nasdaq import (
    NEON_FREE_TIER_MB,
    check_neon_db_size,
    estimate_db_size_impact,
)


def main():
    parser = argparse.ArgumentParser(description="Check Neon DB size")
    parser.add_argument(
        "--neon-size",
        type=float,
        default=None,
        help="Actual Neon dashboard size in MB (calibrates compression ratio)",
    )
    args = parser.parse_args()

    print("=" * 65)
    print("  Neon Database Size Report")
    print("=" * 65)

    db_info = check_neon_db_size(neon_dashboard_mb=args.neon_size)
    if not db_info:
        print("\n❌ Could not connect to the database.")
        print("   Ensure DATABASE_URL in .env points to a valid PostgreSQL instance.")
        return

    print(f"\n  Raw PG data size:    {db_info['data_only_mb']:.2f} MB  (data only, no indexes)")
    print(f"  Index overhead:      {db_info['index_mb']:.2f} MB")
    print(f"  Compression ratio:   ~{db_info['compression_ratio']:.1f}x")
    print(f"  Estimated Neon size: {db_info['estimated_neon_mb']:.2f} MB")
    print(f"  Free tier limit:     {NEON_FREE_TIER_MB} MB")
    print(f"  Remaining:           {db_info['remaining_mb']:.2f} MB")
    pct_used = (db_info["estimated_neon_mb"] / NEON_FREE_TIER_MB) * 100
    print(f"  Usage:               {pct_used:.1f}%")

    if args.neon_size:
        print(f"\n  [i] Compression ratio calibrated from dashboard value: {args.neon_size} MB")
    else:
        print(f"\n  [i] Using default compression ratio ({db_info['compression_ratio']}x).")
        print("     For accuracy, re-run with: --neon-size <dashboard_MB>")

    print("\n--- Per-table Breakdown (data-only) ---")
    print(f"  {'Table':<30s}  {'Data MB':>9s}  {'Index MB':>9s}  {'Total MB':>9s}")
    print(f"  {'-'*30}  {'-'*9}  {'-'*9}  {'-'*9}")
    for table, sizes in sorted(db_info["table_sizes"].items(), key=lambda x: -x[1]["data_mb"]):
        bar_len = int(min(30, sizes["data_mb"] / max(db_info["data_only_mb"], 1) * 30))
        bar = "#" * bar_len
        print(
            f"  {table:<30s}  {sizes['data_mb']:9.2f}  {sizes['index_mb']:9.2f}  {sizes['total_mb']:9.2f}  {bar}"
        )

    # Estimate impact of adding NASDAQ 100
    print("\n--- NASDAQ 100 Size Estimate (1-year history) ---")
    estimate = estimate_db_size_impact(100, history_years=1)
    raw_add = estimate["total_estimated_mb"]
    neon_add = raw_add / db_info["compression_ratio"]
    projected = db_info["estimated_neon_mb"] + neon_add
    print(f"  Raw additional data:        {raw_add:.1f} MB")
    print(
        f"  Estimated Neon addition:    ~{neon_add:.1f} MB  (after ~{db_info['compression_ratio']:.1f}x compression)"
    )
    print(f"  Projected combined (Neon):  ~{projected:.1f} MB")

    if projected > NEON_FREE_TIER_MB:
        print(f"\n  [!] OVER LIMIT by ~{projected - NEON_FREE_TIER_MB:.1f} MB")
        print("  Recommendation: Reduce price history or trim stock count.")
    else:
        headroom = NEON_FREE_TIER_MB - projected
        print(f"\n  [OK] Within free tier. Headroom: ~{headroom:.1f} MB")

    print()


if __name__ == "__main__":
    main()
