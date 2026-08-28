"""
Phase 3: Factor engine (quant core).

Pulls historical prices from DB, computes momentum and volatility factors,
normalizes cross-sectionally (z-scores), and upserts into the factors table.
Idempotent and re-runnable.
"""

import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

import math
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_db_context
from app.models import Factor, Price, Stock

TRADING_DAYS_6M = 126
TRADING_DAYS_12M = 252
TRADING_DAYS_VOL = 252
MIN_TRADING_DAYS_FOR_FACTORS = 126
MIN_STOCKS_FOR_ZSCORE = 5


def load_price_data(stock_id: int) -> pd.DataFrame:
    """
    Query DB for historical close prices for one stock.
    Returns DataFrame with columns: date, close, sorted by date ascending.
    """
    with get_db_context() as db:
        stmt = (
            select(Price.date, Price.close).where(Price.stock_id == stock_id).order_by(Price.date)
        )
        rows = db.execute(stmt).all()

    if not rows:
        return pd.DataFrame(columns=["date", "close"])

    df = pd.DataFrame(rows, columns=["date", "close"])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def compute_stock_factors(stock_id: int) -> pd.DataFrame:
    """
    Load price data, compute daily returns, rolling momentum (6m, 12m),
    and rolling annualized volatility. Returns DataFrame with columns:
    date, momentum_6m, momentum_12m, volatility (raw, not normalized).
    """
    df = load_price_data(stock_id)
    if df.empty or len(df) < 2:
        return pd.DataFrame(columns=["date", "momentum_6m", "momentum_12m", "volatility"])

    df = df.sort_values("date").reset_index(drop=True)
    if len(df) < MIN_TRADING_DAYS_FOR_FACTORS + 1:
        return pd.DataFrame(columns=["date", "momentum_6m", "momentum_12m", "volatility"])

    close = df["close"].astype(float)

    # Daily returns: r_t = close_t / close_t-1 - 1
    daily_ret = close / close.shift(1) - 1.0

    # Momentum: (price_today / price_n_days_ago) - 1
    momentum_6m = (close / close.shift(TRADING_DAYS_6M)) - 1.0
    momentum_12m = (close / close.shift(TRADING_DAYS_12M)) - 1.0
    momentum_12m = momentum_12m.fillna(momentum_6m)

    # Web deployments may intentionally retain only one year of prices. Use the
    # full 252-day window when present, otherwise fall back to the 6-month floor.
    vol_window = min(TRADING_DAYS_VOL, max(MIN_TRADING_DAYS_FOR_FACTORS, len(df) - 1))
    rolling_std = daily_ret.rolling(vol_window, min_periods=vol_window).std()
    volatility = rolling_std * math.sqrt(252)

    out = pd.DataFrame(
        {
            "date": df["date"],
            "momentum_6m": momentum_6m,
            "momentum_12m": momentum_12m,
            "volatility": volatility,
        }
    )
    return out.dropna(subset=["momentum_6m", "momentum_12m", "volatility"]).reset_index(drop=True)


def compute_all_raw_factors(symbols: list[str] | None = None) -> dict[int, pd.DataFrame]:
    """
    Loop through all stocks (or provided `symbols`) and compute raw factor DataFrames.
    If `symbols` is provided, only compute factors for those symbols.
    Returns dict: stock_id -> DataFrame with date, momentum_6m, momentum_12m, volatility.
    """
    with get_db_context() as db:
        if symbols:
            stmt = select(Stock.id, Stock.symbol).where(Stock.symbol.in_(symbols))
            rows = db.execute(stmt).all()
        else:
            rows = db.execute(select(Stock.id)).all()
    stock_ids = [r[0] for r in rows]

    result: dict[int, pd.DataFrame] = {}
    for sid in stock_ids:
        result[sid] = compute_stock_factors(sid)
    return result


def normalize_cross_sectionally(
    raw_factor_dict: dict[int, pd.DataFrame],
) -> pd.DataFrame:
    """
    For each date and market, gather factor values across stocks, compute cross-sectional
    z-scores. Skip group if fewer than 2 stocks have valid data.
    Returns a single concatenated DataFrame.
    """
    if not raw_factor_dict:
        return pd.DataFrame()

    # Get stock symbol to determine market
    with get_db_context() as db:
        stock_info = {r[0]: r[1] for r in db.execute(select(Stock.id, Stock.symbol)).all()}

    all_dfs = []
    for stock_id, df in raw_factor_dict.items():
        if df.empty:
            continue

        df = df.copy()
        df["stock_id"] = stock_id
        df["market"] = "NSE" if stock_info.get(stock_id, "").endswith(".NS") else "NASDAQ"
        all_dfs.append(df)

    if not all_dfs:
        return pd.DataFrame()

    panel = pd.concat(all_dfs, ignore_index=True)
    if "date" not in panel.columns or "market" not in panel.columns:
        return pd.DataFrame()

    results = []
    # Group by date AND market for independent normalization
    for (d, mkt), grp in panel.groupby(["date", "market"], sort=True):
        g = grp.dropna(subset=["momentum_6m", "momentum_12m", "volatility"]).copy()
        if len(g) < 2:
            continue

        m6 = g["momentum_6m"].astype(float)
        m12 = g["momentum_12m"].astype(float)
        vol = g["volatility"].astype(float)

        mean_6, std_6 = m6.mean(), m6.std()
        mean_12, std_12 = m12.mean(), m12.std()
        mean_v, std_v = vol.mean(), vol.std()

        z_6m = (m6 - mean_6) / std_6 if std_6 and std_6 > 0 else pd.Series(0.0, index=g.index)
        z_12m = (m12 - mean_12) / std_12 if std_12 and std_12 > 0 else pd.Series(0.0, index=g.index)
        z_vol = (vol - mean_v) / std_v if std_v and std_v > 0 else pd.Series(0.0, index=g.index)

        g["momentum_score"] = (z_6m + z_12m) / 2.0
        g["volatility_score"] = -1.0 * z_vol
        g["value_score"] = 0.0
        g["quality_score"] = 0.0
        g["growth_score"] = 0.0

        results.append(
            g[
                [
                    "stock_id",
                    "date",
                    "value_score",
                    "quality_score",
                    "growth_score",
                    "momentum_score",
                    "volatility_score",
                ]
            ]
        )

    if not results:
        return pd.DataFrame()

    final_df = pd.concat(results, ignore_index=True)
    final_df["date"] = pd.to_datetime(final_df["date"]).dt.date
    return final_df


def store_factors(df: pd.DataFrame) -> tuple[int, int]:
    """
    Upsert factor records into DB. Respects Unique(stock_id, date).
    If record exists -> update; if not -> insert. Commit per batch.
    """
    if df.empty:
        return 0, 0

    upserted_count = 0
    with get_db_context() as db:
        is_sqlite = db.bind.dialect.name == "sqlite"
        if is_sqlite:
            # Vectorized fast tuple generation
            s_ids = df["stock_id"].astype(int).tolist()
            d_strs = df["date"].astype(str).tolist()
            vs = df["value_score"].astype(float).tolist()
            qs = df["quality_score"].astype(float).tolist()
            gs = df["growth_score"].astype(float).tolist()
            ms = df["momentum_score"].astype(float).tolist()
            vols = df["volatility_score"].astype(float).tolist()

            tuples_data = list(zip(s_ids, d_strs, vs, qs, gs, ms, vols))
            raw_conn = db.bind.raw_connection()
            try:
                cursor = raw_conn.cursor()
                sql = """
                    INSERT INTO factors (stock_id, date, value_score, quality_score, growth_score, momentum_score, volatility_score)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(stock_id, date) DO UPDATE SET
                        value_score = EXCLUDED.value_score,
                        quality_score = EXCLUDED.quality_score,
                        growth_score = EXCLUDED.growth_score,
                        momentum_score = EXCLUDED.momentum_score,
                        volatility_score = EXCLUDED.volatility_score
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
                    "value_score": float(vs),
                    "quality_score": float(qs),
                    "growth_score": float(gs),
                    "momentum_score": float(ms),
                    "volatility_score": float(vols),
                }
                for sid, dt, vs, qs, gs, ms, vols in zip(
                    df["stock_id"].values,
                    df["date"].values,
                    df["value_score"].values,
                    df["quality_score"].values,
                    df["growth_score"].values,
                    df["momentum_score"].values,
                    df["volatility_score"].values,
                )
            ]
            batch_size = 10000
            for i in range(0, len(records), batch_size):
                batch = records[i : i + batch_size]
                insert_stmt = pg_insert(Factor).values(batch)
                stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["stock_id", "date"],
                    set_={
                        Factor.value_score: insert_stmt.excluded.value_score,
                        Factor.quality_score: insert_stmt.excluded.quality_score,
                        Factor.growth_score: insert_stmt.excluded.growth_score,
                        Factor.momentum_score: insert_stmt.excluded.momentum_score,
                        Factor.volatility_score: insert_stmt.excluded.volatility_score,
                    },
                )
                db.execute(stmt)
                upserted_count += len(batch)
                db.commit()
    return upserted_count, 0


def run_factor_engine(selected_symbols: list[str] | None = None) -> None:
    """
    High-level pipeline: compute raw factors -> normalize -> store.
    """
    if selected_symbols:
        print(f"Computing raw factors for selected {len(selected_symbols)} stocks...")
    else:
        print("Computing raw factors for all stocks...")
    raw = compute_all_raw_factors(symbols=selected_symbols)
    stocks_with_data = sum(1 for df in raw.values() if not df.empty)
    total_raw_rows = sum(len(df) for df in raw.values())
    print(f"  Stocks with factor data: {stocks_with_data}")
    print(f"  Total raw factor rows:   {total_raw_rows}")

    print("Normalizing cross-sectionally (z-scores)...")
    final_df = normalize_cross_sectionally(raw)
    dates_computed = final_df["date"].nunique() if not final_df.empty else 0
    print(f"  Dates with valid z-scores: {dates_computed}")
    print(f"  Records to upsert:         {len(final_df)}")

    if final_df.empty:
        print("No factor records to store. Exiting.")
        return

    print("Upserting factors to DB...")
    try:
        upserted, _ = store_factors(final_df)
        print(f"  Rows upserted: {upserted}")
    except SQLAlchemyError as e:
        print(f"  Store failed: {e}")
        raise

    print()
    print("--- Summary ---")
    print(f"  Stocks processed:  {stocks_with_data}")
    print(f"  Dates computed:    {dates_computed}")
    print(f"  Rows inserted/updated: {upserted}")
    print("---")

    # Validation: for latest date, mean momentum_score ≈ 0, std ≈ 1
    if not final_df.empty:
        latest_date = final_df["date"].max()
        latest_records = final_df[final_df["date"] == latest_date]
        if not latest_records.empty:
            mom = latest_records["momentum_score"].values
            vol = latest_records["volatility_score"].values
            n = len(latest_records)
            print()
            print("--- Validation (latest date) ---")
            print(f"  Date:              {latest_date}")
            print(f"  Stocks:            {n}")
            if n > 1:
                print(f"  momentum_score:    mean={sum(mom)/n:.4f}, std={pd.Series(mom).std():.4f}")
                print(f"  volatility_score:  mean={sum(vol)/n:.4f}, std={pd.Series(vol).std():.4f}")
            print("  (Expect mean ~ 0, std ~ 1)")
            print("---")
    print("Factor engine run complete.")


if __name__ == "__main__":
    run_factor_engine()
