import os
import sqlite3

import numpy as np
import pandas as pd

# Standard ticker mappings for indices_history.db
INDEX_SYMBOL_MAP = {
    "Nifty 50": "^NSEI",
    "Bank Nifty": "^NSEBANK",
    "Finnifty": "NIFTY_FIN_SERVICE.NS",
    "NSE Midcap": "^NSEMDCP50",
    "SENSEX": "^BSESN",
}

REVERSE_INDEX_MAP = {v: k for k, v in INDEX_SYMBOL_MAP.items()}

MACRO_SYMBOL_MAP = {
    "NASDAQ": "^IXIC",
    "Crude": "BZ=F",
    "HangSeng": "^HSI",
    "US10Y": "^TNX",
    "IndiaVIX": "^INDIAVIX",
}

DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data",
    "history",
    "indices_history.db",
)


def get_feature_cols(lookback_n: int = 4, include_macro: bool = True) -> list:
    """
    Returns the list of feature column names for a given lookback window N (3, 4, or 5).
    """
    cols = []
    # Intraday returns and direction for lags 0 to N-1
    for lag in range(lookback_n):
        cols.append("ret_0" if lag == 0 else f"ret_lag_{lag}")
        cols.append("dir_0" if lag == 0 else f"dir_lag_{lag}")
        cols.append("range_0" if lag == 0 else f"range_lag_{lag}")

    # Cumulative returns and positive fraction
    if lookback_n == 3:
        cols.extend(["cum_ret_3d", "pos_frac_3d"])
    elif lookback_n == 4:
        cols.extend(["cum_ret_4d", "pos_frac_4d"])
    elif lookback_n == 5:
        cols.extend(["cum_ret_5d", "pos_frac_5d"])
    else:
        cols.extend(["cum_ret_3d", "pos_frac_3d"])

    # Trend and Volatility
    cols.extend(["rv_20_clean", "rv_5", "rv_5_to_rv_20", "price_to_ma20", "streak"])

    # Cross-index features
    cols.extend(["cross_all_agree", "cross_call_count", "cross_put_count"])

    # Macro features
    if include_macro:
        cols.extend(
            ["NASDAQ_ret", "Crude_ret", "US10Y_ret", "HangSeng_ret", "VIX_level", "VIX_change"]
        )

    return cols


def load_raw_indices_data(db_path: str = DEFAULT_DB_PATH) -> pd.DataFrame:
    """
    Loads raw daily index and macro price data from SQLite indices_history.db.
    If the database file is missing, automatically fetches recent price history via yfinance.
    """
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(db_path)
            query = """
            SELECT symbol, date, open, high, low, close, volume
            FROM index_prices
            ORDER BY date ASC
            """
            df = pd.read_sql_query(query, conn)
            conn.close()
            if not df.empty:
                df["date"] = pd.to_datetime(df["date"])
                df["open"] = pd.to_numeric(df["open"], errors="coerce")
                df["high"] = pd.to_numeric(df["high"], errors="coerce")
                df["low"] = pd.to_numeric(df["low"], errors="coerce")
                df["close"] = pd.to_numeric(df["close"], errors="coerce")
                return df
        except Exception as e:
            print(
                f"[WARNING] Reading indices_history.db failed ({e}). Falling back to yfinance fetch."
            )

    print(
        f"[DATA RECOVERY] Database missing at {db_path}. Downloading index history via yfinance..."
    )
    import yfinance as yf

    all_tickers = list(INDEX_SYMBOL_MAP.values()) + list(MACRO_SYMBOL_MAP.values())
    records = []

    try:
        data = yf.download(
            all_tickers,
            period="2y",
            interval="1d",
            group_by="ticker",
            progress=False,
            auto_adjust=True,
        )
        for ticker in all_tickers:
            try:
                if len(all_tickers) == 1:
                    df_t = data.copy()
                else:
                    if ticker not in data.columns.levels[0]:
                        continue
                    df_t = data[ticker].dropna(how="all").copy()
                df_t = df_t.reset_index()
                df_t["symbol"] = ticker
                df_t.columns = [c.lower() for c in df_t.columns]
                if "date" in df_t.columns and "close" in df_t.columns:
                    for _, r in df_t.iterrows():
                        records.append(
                            {
                                "symbol": ticker,
                                "date": pd.to_datetime(r["date"]),
                                "open": float(r.get("open", r["close"])),
                                "high": float(r.get("high", r["close"])),
                                "low": float(r.get("low", r["close"])),
                                "close": float(r["close"]),
                                "volume": float(r.get("volume", 0)),
                            }
                        )
            except Exception as e_t:
                print(f"[WARNING] Failed to process ticker {ticker}: {e_t}")
    except Exception as e_yf:
        print(f"[ERROR] yfinance download failed: {e_yf}")

    df = pd.DataFrame(records)
    if not df.empty:
        try:
            os.makedirs(os.path.dirname(db_path), exist_ok=True)
            conn = sqlite3.connect(db_path)
            df.to_sql("index_prices", conn, if_exists="replace", index=False)
            conn.close()
            print(f"[DATA RECOVERY SUCCESS] Cached {len(df)} price rows to {db_path}.")
        except Exception as e_save:
            print(f"[WARNING] Failed to cache yfinance fallback to SQLite: {e_save}")

    return df


def process_macro_features(df_raw: pd.DataFrame, trading_dates: pd.DatetimeIndex) -> pd.DataFrame:
    """
    Extracts and aligns macro features (NASDAQ, Crude, Hang Seng, US 10Y, India VIX)
    to Indian market trading dates using forward fill for holiday gaps.
    """
    macro_dfs = []

    for macro_name, ticker in MACRO_SYMBOL_MAP.items():
        sub = df_raw[df_raw["symbol"] == ticker].copy()
        if sub.empty:
            continue
        sub = sub.sort_values("date").set_index("date")

        # Calculate daily percentage change / close
        sub[f"{macro_name}_close"] = sub["close"]
        sub[f"{macro_name}_ret"] = sub["close"].pct_change()

        # Reindex to Indian trading calendar and forward fill
        reindexed = (
            sub[[f"{macro_name}_close", f"{macro_name}_ret"]].reindex(trading_dates).ffill().bfill()
        )

        # Prevent Lookahead Bias:
        # US markets (NASDAQ, US10Y) and Crude settle after the Indian market closes on day t.
        # At 15:30 IST on day t, we only know their closing values from day t-1.
        # HangSeng (^HSI) closes at 16:00 HKT = 13:30 IST, which is BEFORE Indian close
        # at 15:30 IST, so day-t HangSeng close IS known at decision time — no shift needed.
        # IndiaVIX is an Indian instrument, available intraday — no shift needed.
        if macro_name in ["NASDAQ", "Crude", "US10Y"]:
            reindexed = reindexed.shift(1).bfill()

        macro_dfs.append(reindexed)

    if macro_dfs:
        macro_combined = pd.concat(macro_dfs, axis=1)
    else:
        macro_combined = pd.DataFrame(index=trading_dates)

    # Derived macro shifts
    if "IndiaVIX_close" in macro_combined.columns:
        macro_combined["VIX_level"] = macro_combined["IndiaVIX_close"]
        macro_combined["VIX_change"] = macro_combined["IndiaVIX_close"].diff()
    else:
        macro_combined["VIX_level"] = 15.0
        macro_combined["VIX_change"] = 0.0

    return macro_combined


def compute_index_features(
    df_single_index: pd.DataFrame, tau_multiplier: float = 0.15
) -> pd.DataFrame:
    """
    Computes movement, range, volatility, and target variables for a single index series.
    """
    df = df_single_index.sort_values("date").copy().reset_index(drop=True)

    # Basic Returns
    df["ret_intra"] = (df["close"] - df["open"]) / df["open"]
    df["ret_c2c"] = df["close"].pct_change()
    df["range_intra"] = (df["high"] - df["low"]) / df["open"]

    # Realised Volatility (20-day trailing std of c2c returns * sqrt(252))
    df["rv_20"] = df["ret_c2c"].rolling(window=20, min_periods=10).std() * np.sqrt(252)
    df["rv_5"] = df["ret_c2c"].rolling(window=5, min_periods=3).std() * np.sqrt(252)

    # Volatility floor to prevent division by zero or extreme scaling
    df["rv_20_clean"] = df["rv_20"].fillna(df["rv_20"].median()).clip(lower=0.08)

    # Short-term volatility expansion/contraction ratio
    df["rv_5_to_rv_20"] = (df["rv_5"] / df["rv_20_clean"]).fillna(1.0).clip(0.2, 5.0)

    # Dynamic volatility threshold tau for trade sufficiency
    df["tau"] = tau_multiplier * (df["rv_20_clean"] / np.sqrt(252))

    # Direction Sign (-1 for PUT, +1 for CALL)
    df["dir_sign"] = np.where(df["ret_intra"] > 0, 1, np.where(df["ret_intra"] < 0, -1, 0))

    # Lags for intraday returns (t, t-1, ..., t-5)
    for lag in range(6):
        col_prefix = f"ret_lag_{lag}" if lag > 0 else "ret_0"
        dir_prefix = f"dir_lag_{lag}" if lag > 0 else "dir_0"
        range_prefix = f"range_lag_{lag}" if lag > 0 else "range_0"

        df[col_prefix] = df["ret_intra"].shift(lag)
        df[dir_prefix] = df["dir_sign"].shift(lag)
        df[range_prefix] = df["range_intra"].shift(lag)

    # Cumulative Returns over 3, 4, 5 days
    df["cum_ret_3d"] = df["ret_0"] + df["ret_lag_1"] + df["ret_lag_2"]
    df["cum_ret_4d"] = df["cum_ret_3d"] + df["ret_lag_3"]
    df["cum_ret_5d"] = df["cum_ret_4d"] + df["ret_lag_4"]

    # Fraction of CALL (positive) days in window
    df["pos_frac_3d"] = (
        (df["dir_0"] == 1).astype(int)
        + (df["dir_lag_1"] == 1).astype(int)
        + (df["dir_lag_2"] == 1).astype(int)
    ) / 3.0
    df["pos_frac_4d"] = (df["pos_frac_3d"] * 3.0 + (df["dir_lag_3"] == 1).astype(int)) / 4.0
    df["pos_frac_5d"] = (df["pos_frac_4d"] * 4.0 + (df["dir_lag_4"] == 1).astype(int)) / 5.0

    # Trend / Moving Average Ratio
    df["ma_20"] = df["close"].rolling(window=20, min_periods=10).mean()
    df["price_to_ma20"] = (df["close"] / df["ma_20"]) - 1.0

    # Streak length (consecutive same-direction days)
    streaks = []
    current_streak = 0
    prev_dir = 0
    for d in df["dir_sign"]:
        if d == prev_dir and d != 0:
            current_streak += d
        else:
            current_streak = d
        streaks.append(current_streak)
        prev_dir = d
    df["streak"] = streaks

    # TARGET VARIABLES (Day t+1)
    df["target_return_t1"] = df["ret_intra"].shift(-1)
    df["target_open_t1"] = df["open"].shift(-1)
    df["target_close_t1"] = df["close"].shift(-1)

    # 3-Class Volatility-Scaled Target
    # CALL if return > tau, PUT if return < -tau, else NO_TRADE
    conds_3c = [df["target_return_t1"] > df["tau"], df["target_return_t1"] < -df["tau"]]
    choices_3c = ["CALL", "PUT"]
    df["target_class_t1"] = np.select(conds_3c, choices_3c, default="NO_TRADE")

    # Binary Baseline Target
    df["target_binary_t1"] = np.where(df["target_return_t1"] > 0, "CALL", "PUT")

    # Correct NaN masking for the most recent day (where t+1 does not exist yet)
    df.loc[df["target_return_t1"].isna(), "target_class_t1"] = np.nan
    df.loc[df["target_return_t1"].isna(), "target_binary_t1"] = np.nan

    return df


from datetime import timedelta

import yfinance as yf

ALL_SYMBOLS_MAP = {**INDEX_SYMBOL_MAP, **MACRO_SYMBOL_MAP}


def fetch_missing_live_data(df_raw: pd.DataFrame) -> pd.DataFrame:
    """
    Checks if raw index/macro price data in df_raw is stale relative to today's date.
    If stale, fetches missing daily OHLCV from yfinance in-memory and appends to df_raw.
    Ensures Cloud Run container operates 100% autonomously without requiring local DB sync.
    """
    if df_raw.empty:
        return df_raw

    max_date = pd.to_datetime(df_raw["date"]).max().date()
    today_date = pd.Timestamp.now().date()

    if max_date >= today_date:
        return df_raw

    start_str = (max_date + timedelta(days=1)).strftime("%Y-%m-%d")
    end_str = (today_date + timedelta(days=1)).strftime("%Y-%m-%d")

    tickers = list(ALL_SYMBOLS_MAP.values())
    print(
        f"[LIVE FETCH] DB max date is {max_date}. Fetching live in-memory updates ({start_str} to {end_str}) for {len(tickers)} symbols via yfinance..."
    )

    try:
        data = yf.download(
            tickers, start=start_str, end=end_str, progress=False, group_by="ticker", threads=True
        )
        if data is None or data.empty:
            print("[LIVE FETCH] No new data returned from yfinance.")
            return df_raw

        new_rows = []
        for name, ticker in ALL_SYMBOLS_MAP.items():
            try:
                if len(tickers) == 1:
                    df_sym = data.copy()
                else:
                    if isinstance(data.columns, pd.MultiIndex):
                        if ticker not in data.columns.get_level_values(0):
                            continue
                        df_sym = data[ticker].dropna(how="all").copy()
                    else:
                        df_sym = data.copy()

                if df_sym.empty:
                    continue

                df_sym = df_sym.reset_index()
                df_sym.columns = [c.lower() for c in df_sym.columns]

                # Ensure required columns
                for c in ["open", "high", "low", "close", "volume"]:
                    if c not in df_sym.columns:
                        df_sym[c] = np.nan

                df_sym["symbol"] = ticker
                df_sym["date"] = pd.to_datetime(df_sym["date"])

                sub = df_sym[["symbol", "date", "open", "high", "low", "close", "volume"]].dropna(
                    subset=["close"]
                )
                if not sub.empty:
                    new_rows.append(sub)
            except Exception as e:
                print(f"[LIVE FETCH] Warning fetching {ticker}: {e}")

        if new_rows:
            df_new = pd.concat(new_rows, ignore_index=True)
            df_combined = pd.concat([df_raw, df_new], ignore_index=True)
            df_combined = (
                df_combined.drop_duplicates(subset=["symbol", "date"], keep="last")
                .sort_values("date")
                .reset_index(drop=True)
            )
            print(
                f"[LIVE FETCH] Successfully appended {len(df_new)} new live price rows in-memory. Max date is now {df_combined['date'].max().strftime('%Y-%m-%d')}."
            )
            return df_combined

    except Exception as e:
        print(f"[LIVE FETCH] Error fetching live yfinance data: {e}")

    return df_raw


def build_canonical_dataset(
    db_path: str = DEFAULT_DB_PATH,
    start_date: str = "2015-01-01",
    tau_multiplier: float = 0.15,
    fetch_live: bool = True,
) -> tuple[pd.DataFrame, dict]:
    """
    Builds the full canonical dataset for next-day options prediction across all 4 target indices.
    Returns (dataset_dataframe, quality_summary_dict).
    """
    df_raw = load_raw_indices_data(db_path)

    if fetch_live:
        df_raw = fetch_missing_live_data(df_raw)

    # Master trading dates calendar (using Nifty 50 ^NSEI as primary trading days reference)
    n50_raw = df_raw[df_raw["symbol"] == INDEX_SYMBOL_MAP["Nifty 50"]].sort_values("date")
    trading_dates = pd.DatetimeIndex(n50_raw["date"].unique())

    # Build macro features
    df_macro = process_macro_features(df_raw, trading_dates)

    index_datasets = []

    for index_name, ticker in INDEX_SYMBOL_MAP.items():
        df_idx = df_raw[df_raw["symbol"] == ticker].copy()
        if df_idx.empty:
            print(f"Warning: No price history for {index_name} ({ticker})")
            continue

        df_feat = compute_index_features(df_idx, tau_multiplier=tau_multiplier)
        df_feat["index_name"] = index_name

        # Merge macro features on date
        df_feat = df_feat.merge(df_macro, left_on="date", right_index=True, how="left")
        index_datasets.append(df_feat)

    if not index_datasets:
        raise ValueError("No index datasets were constructed.")

    df_full = pd.concat(index_datasets, ignore_index=True)

    # Filter by start_date
    df_full = df_full[df_full["date"] >= pd.to_datetime(start_date)].copy()

    # Compute Cross-Index Agreement Features per Date
    cross_agreements = (
        df_full.groupby("date")["dir_0"]
        .apply(lambda s: 1 if len(s.unique()) == 1 else 0)
        .rename("cross_all_agree")
    )

    call_counts = (
        df_full.groupby("date")["dir_0"].apply(lambda s: (s == 1).sum()).rename("cross_call_count")
    )

    put_counts = (
        df_full.groupby("date")["dir_0"].apply(lambda s: (s == -1).sum()).rename("cross_put_count")
    )

    df_full = df_full.merge(cross_agreements, on="date", how="left")
    df_full = df_full.merge(call_counts, on="date", how="left")
    df_full = df_full.merge(put_counts, on="date", how="left")

    # Data Quality Summary
    summary = generate_data_quality_report(df_full)

    return df_full, summary


def generate_data_quality_report(df: pd.DataFrame) -> dict:
    """
    Generates a comprehensive data-quality and distribution report for the canonical dataset.
    """
    total_rows = len(df)
    unique_dates = df["date"].nunique()
    min_date = df["date"].min().strftime("%Y-%m-%d")
    max_date = df["date"].max().strftime("%Y-%m-%d")

    indices_breakdown = {}
    for idx_name, sub in df.groupby("index_name"):
        target_3c_counts = sub["target_class_t1"].value_counts(dropna=False).to_dict()
        target_bin_counts = sub["target_binary_t1"].value_counts(dropna=False).to_dict()
        indices_breakdown[idx_name] = {
            "rows": len(sub),
            "min_date": sub["date"].min().strftime("%Y-%m-%d"),
            "max_date": sub["date"].max().strftime("%Y-%m-%d"),
            "target_3class_dist": target_3c_counts,
            "target_binary_dist": target_bin_counts,
            "null_features_count": sub[["ret_0", "ret_lag_1", "rv_20", "cum_ret_3d"]]
            .isnull()
            .sum()
            .to_dict(),
        }

    # Check date continuity / missing trading sessions
    date_series = pd.Series(df["date"].unique()).sort_values()
    day_diffs = date_series.diff().dt.days
    max_gap_days = int(day_diffs.max()) if not day_diffs.empty else 0

    # Duplicate check
    dups = df.duplicated(subset=["date", "index_name"]).sum()

    report = {
        "total_rows": total_rows,
        "unique_dates": unique_dates,
        "date_range": (min_date, max_date),
        "duplicate_key_count": dups,
        "max_date_gap_days": max_gap_days,
        "indices_breakdown": indices_breakdown,
        "overall_3class_dist": df["target_class_t1"].value_counts(dropna=False).to_dict(),
        "overall_binary_dist": df["target_binary_t1"].value_counts(dropna=False).to_dict(),
    }
    return report


if __name__ == "__main__":
    print("Testing canonical dataset construction...")
    df_canon, rep = build_canonical_dataset(start_date="2015-01-01")
    print(f"Dataset built successfully! Total Rows: {len(df_canon)}")
    print(f"Date Range: {rep['date_range'][0]} to {rep['date_range'][1]}")
    print("3-Class Target Distribution:", rep["overall_3class_dist"])
    print("Binary Target Distribution:", rep["overall_binary_dist"])
