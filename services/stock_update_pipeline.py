"""Stock update orchestration.

Updates price history first, then materializes factor and score caches so
assistant Top-N queries can read precomputed ranks from the database.
"""

import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from services.data_fetcher import update_selected_stocks
from services.factor_engine import run_factor_engine
from services.fundamental_fetcher import update_all_fundamentals
from services.scoring import run_scoring_engine


def update_stocks_and_scores(
    symbols: list[str] | None = None,
    *,
    force_recompute: bool = False,
    include_fundamentals: bool = False,
) -> dict[str, int | bool]:
    """Update stock prices and refresh factor/score tables.

    Rankings are cross-sectional, so a price update for any stock must refresh
    factors and scores for the whole stored universe. This shifts the expensive
    work into the update path and keeps assistant ranking queries fast.
    """
    from datetime import date

    from services.portfolio import get_last_trading_day

    target_trading_day = get_last_trading_day(date.today())
    print(f"Target update date (Last Trading Day): {target_trading_day}")

    print("\n--- Updating Indices History Database (data/history/indices_history.db) ---")
    try:
        from services.indices_db import update_indices_database

        idx_inserted = update_indices_database()
        print(f"Indices history updated: {idx_inserted} new records inserted.")
    except Exception as e:
        print(f"Warning: Failed to update indices history database: {e}")

    print("\n--- Syncing Cloud 9:16 AM Actionable Trade Plans to Local DB ---")
    try:
        from services.cloud_sync import sync_cloud_trade_plans

        synced_plans = sync_cloud_trade_plans()
        print(f"Cloud trade plans synced: {synced_plans} records.")
    except Exception as e:
        print(f"Warning: Failed to sync cloud trade plans: {e}")

    processed, inserted, skipped = update_selected_stocks(symbols)
    should_recompute = force_recompute or inserted > 0

    if include_fundamentals:
        print("\n--- Updating Fundamental Data (ROE, EPS, etc.) ---")
        update_all_fundamentals()

    if should_recompute:
        print("\n--- Calculating Factors for Current Universe ---")
        run_factor_engine()
        print("\n--- Computing Composite Scores and Ranks ---")
        run_scoring_engine()
        print("\n--- Building Latest Strategy Portfolio Allocations ---")
        try:
            from services.portfolio import run_portfolio_construction

            run_portfolio_construction()
        except Exception as e_port:
            print(f"Warning: Failed to run portfolio construction: {e_port}")

        # Sanity Check: Verify data coverage
        print("\n--- Running Data Health Sanity Check ---")
        try:
            import json

            from sqlalchemy import func, select

            from app.database import get_db_context
            from app.models import Score, Stock

            with get_db_context() as db:
                total_stocks = db.execute(select(func.count(Stock.id))).scalar()
                scored_stocks = db.execute(
                    select(func.count(Score.stock_id)).where(Score.date == target_trading_day)
                ).scalar()

            coverage_pct = (scored_stocks / total_stocks) * 100 if total_stocks else 0
            print(
                f"Coverage for {target_trading_day}: {scored_stocks}/{total_stocks} ({coverage_pct:.1f}%)"
            )

            health_status = {
                "last_check": str(date.today()),
                "target_date": str(target_trading_day),
                "total_stocks": total_stocks,
                "scored_stocks": scored_stocks,
                "coverage_pct": coverage_pct,
                "is_healthy": coverage_pct >= 95.0,
            }

            health_file = _project_root / "data_health.json"
            with open(health_file, "w") as f:
                json.dump(health_status, f, indent=4)

            if not health_status["is_healthy"]:
                print(
                    f"WARNING: Data coverage is critically low ({coverage_pct:.1f}% < 95%). Wrote alert to data_health.json."
                )
        except Exception as e:
            print(f"Failed to run data health sanity check: {e}")

    else:
        print("\nNo new prices inserted; cached factors and scores are already current.")

    return {
        "processed": processed,
        "inserted": inserted,
        "skipped": skipped,
        "recomputed": should_recompute,
        "target_trading_day": str(target_trading_day),
    }


if __name__ == "__main__":
    update_stocks_and_scores(force_recompute=True)
