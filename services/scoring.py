"""
Phase 4: Composite scoring and ranking.

Reads normalized factor data from DB, computes weighted composite score,
ranks stocks cross-sectionally per date, and upserts into the scores table.
Idempotent and re-runnable. No portfolio logic.
"""

import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_db_context
from app.models import Factor, Score, Stock

# Configurable weights for composite score.
# Factors are cross-sectional z-scores; stored composite_score remains an
# unbounded model score. UI/API layers expose bounded display scores separately.
FACTOR_WEIGHTS = {
    "quality": 0.25,
    "growth": 0.20,
    "momentum": 0.25,
    "value": 0.15,
    "volatility": 0.15,
}


def load_factor_data(
    selected_symbols: list[str] | None = None, start_date=None, end_date=None
) -> pd.DataFrame:
    """
    Query rows from factors table.
    Returns DataFrame with columns: stock_id, date, value_score, quality_score,
    growth_score, momentum_score, volatility_score, sorted by date.
    """
    with get_db_context() as db:
        stmt = select(
            Factor.stock_id,
            Stock.symbol,
            Factor.date,
            Factor.value_score,
            Factor.quality_score,
            Factor.growth_score,
            Factor.momentum_score,
            Factor.volatility_score,
        ).join(Stock, Stock.id == Factor.stock_id)
        if start_date:
            stmt = stmt.where(Factor.date >= start_date)
        if end_date:
            stmt = stmt.where(Factor.date <= end_date)

        if selected_symbols:
            # map symbols to ids
            ids = [
                r[0]
                for r in db.execute(
                    select(Stock.id).where(Stock.symbol.in_(selected_symbols))
                ).all()
            ]
            if ids:
                stmt = stmt.where(Factor.stock_id.in_(ids))
            else:
                stmt = None

        if stmt is not None:
            stmt = stmt.order_by(Factor.date)
            rows = db.execute(stmt).all()
        else:
            rows = []

    if not rows:
        return pd.DataFrame(
            columns=[
                "stock_id",
                "symbol",
                "date",
                "value_score",
                "quality_score",
                "growth_score",
                "momentum_score",
                "volatility_score",
            ]
        )

    df = pd.DataFrame(
        rows,
        columns=[
            "stock_id",
            "symbol",
            "date",
            "value_score",
            "quality_score",
            "growth_score",
            "momentum_score",
            "volatility_score",
        ],
    )
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df.sort_values("date").reset_index(drop=True)


def compute_composite_scores(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute composite_score for each row using FACTOR_WEIGHTS.
    Formula: quality*0.25 + growth*0.20 + momentum*0.25 + value*0.15
    + volatility*0.15. Returns DataFrame with composite_score column added.
    """
    if df.empty:
        df = df.copy()
        df["composite_score"] = pd.Series(dtype=float)
        return df

    out = df.copy()
    out["composite_score"] = (
        FACTOR_WEIGHTS["quality"] * out["quality_score"].fillna(0)
        + FACTOR_WEIGHTS["growth"] * out["growth_score"].fillna(0)
        + FACTOR_WEIGHTS["momentum"] * out["momentum_score"].fillna(0)
        + FACTOR_WEIGHTS["value"] * out["value_score"].fillna(0)
        + FACTOR_WEIGHTS["volatility"] * out["volatility_score"].fillna(0)
    )
    return out


def rank_cross_sectionally(df: pd.DataFrame) -> pd.DataFrame:
    """
    For each date, rank stocks descending by composite_score.
    Rank 1 = highest score. Uses dense ranking (no gaps).
    Adds column: rank. Returns updated DataFrame.
    """
    if df.empty or "composite_score" not in df.columns:
        df = df.copy()
        df["rank"] = pd.Series(dtype="Int64")
        return df

    out = df.copy()
    # Determine market from symbol
    if "symbol" in out.columns:
        out["market"] = out["symbol"].apply(lambda s: "NSE" if str(s).endswith(".NS") else "NASDAQ")
    else:
        out["market"] = "NASDAQ"

    # Rank by date AND market
    out["rank"] = (
        out.groupby(["date", "market"], sort=True)["composite_score"]
        .rank(method="dense", ascending=False)
        .astype("Int64")
    )
    return out


def store_scores(df: pd.DataFrame) -> tuple[int, int]:
    """
    Upsert (stock_id, date, composite_score, rank) into scores table.
    If record exists -> update; else -> insert. One batch commit.
    Respects Unique(stock_id, date). Returns (rows_upserted, 0).
    """
    if df.empty or "composite_score" not in df.columns or "rank" not in df.columns:
        return 0, 0

    upserted_count = 0
    with get_db_context() as db:
        is_sqlite = db.bind.dialect.name == "sqlite"
        if is_sqlite:
            # Ultra-fast vectorized numpy tuple generation for SQLite executemany
            s_ids = df["stock_id"].astype(int).tolist()
            d_strs = df["date"].astype(str).tolist()
            c_scores = df["composite_score"].astype(float).tolist()
            ranks = [int(r) if pd.notna(r) else None for r in df["rank"].tolist()]
            tuples_data = list(zip(s_ids, d_strs, c_scores, ranks))

            raw_conn = db.bind.raw_connection()
            try:
                cursor = raw_conn.cursor()
                sql = """
                    INSERT INTO scores (stock_id, date, composite_score, rank)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(stock_id, date) DO UPDATE SET
                        composite_score = EXCLUDED.composite_score,
                        rank = EXCLUDED.rank
                """
                batch_size = 100000
                for i in range(0, len(tuples_data), batch_size):
                    batch = tuples_data[i : i + batch_size]
                    cursor.executemany(sql, batch)
                    raw_conn.commit()
                    upserted_count += len(batch)
            finally:
                raw_conn.close()
        else:

            def _to_date(d) -> date:
                if isinstance(d, date):
                    return d
                if hasattr(d, "date") and callable(d.date):
                    return d.date()
                return pd.Timestamp(d).date()

            records = [
                {
                    "stock_id": int(sid),
                    "date": _to_date(dt),
                    "composite_score": float(cs) if pd.notna(cs) else None,
                    "rank": int(rk) if pd.notna(rk) else None,
                }
                for sid, dt, cs, rk in zip(
                    df["stock_id"].values,
                    df["date"].values,
                    df["composite_score"].values,
                    df["rank"].values,
                )
            ]
            batch_size = 10000
            for i in range(0, len(records), batch_size):
                batch = records[i : i + batch_size]
                insert_stmt = pg_insert(Score).values(batch)
                stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["stock_id", "date"],
                    set_={
                        Score.composite_score: insert_stmt.excluded.composite_score,
                        Score.rank: insert_stmt.excluded.rank,
                    },
                )
                db.execute(stmt)
                upserted_count += len(batch)
                db.commit()
    return upserted_count, 0


def run_scoring_engine(selected_symbols: list[str] | None = None) -> None:
    """
    Pipeline: load factors -> compute composite scores -> rank per date -> store.
    Prints summary and validation (top 10 for latest date, mean/std composite).
    """
    print("Loading factor data...")
    df = load_factor_data(selected_symbols=selected_symbols)
    if df.empty:
        print("No factor data. Run factor_engine first.")
        return

    print(f"  Rows loaded: {len(df)}")

    print("Computing composite scores...")
    df = compute_composite_scores(df)

    print("Ranking cross-sectionally...")
    df = rank_cross_sectionally(df)

    print("Storing scores...")
    try:
        upserted, _ = store_scores(df)
        print(f"  Rows upserted: {upserted}")
    except SQLAlchemyError as e:
        print(f"  Store failed: {e}")
        raise

    # Summary
    dates_count = df["date"].nunique()
    latest_date = df["date"].max()
    print()
    print("--- Summary ---")
    print(f"  Total rows processed:  {len(df)}")
    print(f"  Rows inserted/updated: {upserted}")
    print(f"  Latest date scored:    {latest_date}")
    print("---")

    # Validation: top 10 for latest date with symbol; mean and std composite
    latest = df[df["date"] == latest_date].copy()
    if latest.empty:
        print("No data for latest date.")
        return

    with get_db_context() as db:
        rows = db.execute(
            select(Stock.symbol, Score.composite_score, Score.rank)
            .join(Score, Score.stock_id == Stock.id)
            .where(Score.date == latest_date)
            .order_by(Score.rank)
            .limit(10)
        ).all()

    print()
    print("--- Top 10 (latest date) ---")
    print(f"  Date: {latest_date}")
    for r in rows:
        print(f"    {r[0]:20s}  composite_score={r[1]:.4f}  rank={r[2]}")
    print("---")

    comp = latest["composite_score"].astype(float)
    mean_c, std_c = comp.mean(), comp.std()
    print()
    print("--- Validation ---")
    print(f"  Mean composite_score:  {mean_c:.4f}  (expect ~ 0 if factors are z-scored)")
    print(f"  Std  composite_score:  {std_c:.4f}")
    print("---")
    print("Scoring engine run complete.")


if __name__ == "__main__":
    run_scoring_engine()
