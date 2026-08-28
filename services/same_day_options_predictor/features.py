"""
Historical Feature Engineering Module for Same-Day (T) Options Predictor.
Constructs same-day T features from historical SQLite databases (indices_history.db)
with zero lookahead leakage.
"""

import os
import sqlite3
from typing import Any

import numpy as np
import pandas as pd

from services.same_day_options_predictor.baseline import (
    compute_baseline_prediction,
    compute_pivot_position,
)

INDEX_SYMBOL_MAP = {
    "Nifty 50": "^NSEI",
    "Bank Nifty": "^NSEBANK",
    "Finnifty": "NIFTY_FIN_SERVICE.NS",
    "Nifty Midcap 50": "^NSEMDCP50",
    "NSE Midcap": "^NSEMDCP50",
    "Nifty Midcap Select": "NIFTY_MID_SELECT.NS",
    "NIFTY MID SELECT": "NIFTY_MID_SELECT.NS",
    "SENSEX": "^BSESN",
}

MACRO_SYMBOL_MAP = {
    "NASDAQ": "^IXIC",
    "Crude": "BZ=F",
    "HangSeng": "^HSI",
    "US10Y": "^TNX",
    "IndiaVIX": "^INDIAVIX",
    "GiftNifty": "^GIFTNIFTY",
}

DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data",
    "history",
    "indices_history.db",
)


def get_feature_cols() -> list[str]:
    """
    Returns the canonical list of feature columns for same-day T prediction model.
    """
    return [
        "nasdaq_shift",
        "us_bond_shift",
        "crude_oil_shift",
        "hang_seng_shift",
        "gift_nifty_shift",
        "fii_net_shift",
        "prev_close_change",
        "india_vix_level",
        "india_vix_change",
        "pivot_pos",
        "iran_sentiment_shift",
        "regime_change_shift",
        "baseline_call_score",
        "baseline_put_score",
        "baseline_margin",
        "iran_available",
        "fii_available",
        "hsi_gap_available",
        "gift_nifty_available",
    ]


def load_regime_change_data(db_path: str) -> pd.DataFrame:
    """
    Loads historical mean daily return for Indian Consumer Discretionary sectors
    from core_stocks.db to represent regime change.
    """
    core_db = os.path.join(os.path.dirname(db_path), "core_stocks.db")
    if not os.path.exists(core_db):
        return pd.DataFrame()

    conn = sqlite3.connect(core_db)
    try:
        # Fetch stocks in consumer sectors
        sectors = (
            "Consumer Durables",
            "Consumer Services",
            "Consumer Staples",
            "Automobile and Auto Components",
        )
        placeholders = ",".join("?" * len(sectors))
        query_stocks = f"SELECT id, symbol FROM stocks WHERE sector IN ({placeholders})"
        stocks_df = pd.read_sql_query(query_stocks, conn, params=sectors)

        exclude_us = {
            "AMZN",
            "TSLA",
            "BKNG",
            "ABNB",
            "LULU",
            "ROST",
            "ORLY",
            "CPRT",
            "FAST",
            "EBAY",
            "PAYX",
            "SBUX",
            "MAR",
            "LCID",
            "RIVN",
        }
        valid_ids = []
        for _, row in stocks_df.iterrows():
            sym = str(row["symbol"])
            if sym.endswith(".NS") or sym not in exclude_us:
                valid_ids.append(str(row["id"]))

        if not valid_ids:
            return pd.DataFrame()

        # Fetch prices for valid stocks
        id_placeholders = ",".join("?" * len(valid_ids))
        query_prices = (
            f"SELECT date, stock_id, close FROM prices WHERE stock_id IN ({id_placeholders})"
        )
        prices_df = pd.read_sql_query(query_prices, conn, params=valid_ids)

        if prices_df.empty:
            return pd.DataFrame()

        prices_df["date"] = pd.to_datetime(prices_df["date"])
        prices_df["close"] = pd.to_numeric(prices_df["close"], errors="coerce")

        # Pivot and compute mean daily return
        pivot_df = prices_df.pivot(index="date", columns="stock_id", values="close").sort_index()
        pct_df = pivot_df.pct_change()
        mean_ret = pct_df.mean(axis=1).dropna().to_frame(name="regime_change_shift")
        return mean_ret
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()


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

    conn = sqlite3.connect(db_path)
    query = """
    SELECT symbol, date, open, high, low, close, volume
    FROM index_prices
    ORDER BY date ASC
    """
    df = pd.read_sql_query(query, conn)
    conn.close()

    df["date"] = pd.to_datetime(df["date"])
    df["open"] = pd.to_numeric(df["open"], errors="coerce")
    df["high"] = pd.to_numeric(df["high"], errors="coerce")
    df["low"] = pd.to_numeric(df["low"], errors="coerce")
    df["close"] = pd.to_numeric(df["close"], errors="coerce")

    return df


def load_fii_dii_data(db_path: str = DEFAULT_DB_PATH) -> pd.DataFrame:
    """
    Loads FII/DII daily net flows from SQLite indices_history.db.
    """
    if not os.path.exists(db_path):
        return pd.DataFrame()

    conn = sqlite3.connect(db_path)
    try:
        df = pd.read_sql_query("SELECT date, fii_net FROM fii_dii_history ORDER BY date ASC", conn)
        df["date"] = pd.to_datetime(df["date"])
        df["fii_net"] = pd.to_numeric(df["fii_net"], errors="coerce")
        return df.set_index("date").sort_index()
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()


def fetch_missing_live_data(df_raw: pd.DataFrame) -> pd.DataFrame:
    """
    In-memory yfinance fallback for Cloud Run / live autonomy if raw DB is missing recent dates.
    """
    from datetime import timedelta

    import yfinance as yf

    all_symbols = list(INDEX_SYMBOL_MAP.values()) + list(MACRO_SYMBOL_MAP.values())
    all_dfs = [df_raw]

    max_date = df_raw["date"].max() if not df_raw.empty else pd.to_datetime("2023-01-01")
    start_str = (max_date - timedelta(days=5)).strftime("%Y-%m-%d")

    for sym in all_symbols:
        try:
            yf_df = yf.download(sym, start=start_str, progress=False, threads=False)
            if yf_df is not None and not yf_df.empty:
                if isinstance(yf_df.columns, pd.MultiIndex):
                    yf_df.columns = yf_df.columns.get_level_values(0)
                yf_df = yf_df.reset_index()
                yf_df.columns = [str(c).lower() for c in yf_df.columns]
                yf_df["symbol"] = sym
                yf_df["date"] = pd.to_datetime(yf_df["date"])
                all_dfs.append(yf_df[["symbol", "date", "open", "high", "low", "close", "volume"]])
        except Exception:
            pass

    combined = pd.concat(all_dfs, ignore_index=True).drop_duplicates(
        subset=["symbol", "date"], keep="last"
    )
    return combined.sort_values(["symbol", "date"]).reset_index(drop=True)


def build_same_day_dataset(
    db_path: str = DEFAULT_DB_PATH, start_date: str = "2023-01-01"
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Builds the complete same-day T feature dataset for training and backtesting.
    Returns:
        pd.DataFrame: One row per (date, index_name) with all feature columns,
                      `target_t` ("CALL"/"PUT"), `target_return_t`, and metadata.
        Dict[str, Any]: Dataset metadata (row count, date range, missingness stats).
    """
    df_raw = load_raw_indices_data(db_path)
    df_fii = load_fii_dii_data(db_path)
    df_regime = load_regime_change_data(db_path)

    start_dt = pd.to_datetime(start_date)

    # Extract macro series indexed by date
    def get_series(sym: str) -> pd.DataFrame:
        sub = df_raw[df_raw["symbol"] == sym].copy()
        return sub.sort_values("date").set_index("date")

    ixic_df = get_series("^IXIC")
    tnx_df = get_series("^TNX")
    crude_df = get_series("BZ=F")
    hsi_df = get_series("^HSI")
    vix_df = get_series("^INDIAVIX")
    gift_df = get_series("^GIFTNIFTY")

    rows = []

    for index_name, symbol in INDEX_SYMBOL_MAP.items():
        idx_df = get_series(symbol)
        if idx_df.empty:
            continue


        idx_dates = idx_df.index[idx_df.index >= start_dt]

        for i, dt in enumerate(idx_dates):
            # Locate past index dates strictly before t
            past_idx_df = idx_df[idx_df.index < dt]
            if len(past_idx_df) < 2:
                continue

            t_minus_1_row = past_idx_df.iloc[-1]
            t_minus_2_row = past_idx_df.iloc[-2]
            t_row = idx_df.loc[dt]

            t_minus_1_date = past_idx_df.index[-1]
            t_minus_2_date = past_idx_df.index[-2]

            # 1. Target variables (intraday open to close on day t)
            open_t = float(t_row["open"])
            close_t = float(t_row["close"])

            is_latest = dt == idx_dates[-1]

            if np.isnan(open_t) or open_t <= 0:
                continue

            if np.isnan(close_t) or close_t <= 0:
                if not is_latest:
                    continue
                intraday_ret = 0.0
                target_t = "UNKNOWN"
            else:
                intraday_ret = (close_t - open_t) / open_t
                target_t = "CALL" if (close_t - open_t) > 0 else "PUT"

            # 2. Index prev close change
            c_t1 = float(t_minus_1_row["close"])
            c_t2 = float(t_minus_2_row["close"])
            prev_close_change = (
                (c_t1 - c_t2) / c_t2
                if (c_t2 > 0 and not np.isnan(c_t1) and not np.isnan(c_t2))
                else 0.0
            )

            # 3. Pivot position on day t using t-1 High, Low, Close and t Open
            high_t1 = float(t_minus_1_row["high"])
            low_t1 = float(t_minus_1_row["low"])
            pivot_pos = compute_pivot_position(high_t1, low_t1, c_t1, open_t)

            # 4. Macro features alignment
            # NASDAQ Overnight return: (close[t-1] - close[t-2]) / close[t-2]
            nasdaq_sub = ixic_df[ixic_df.index < dt]
            nasdaq_shift = np.nan
            if len(nasdaq_sub) >= 2:
                n1, n2 = float(nasdaq_sub.iloc[-1]["close"]), float(nasdaq_sub.iloc[-2]["close"])
                if n2 > 0 and not np.isnan(n1) and not np.isnan(n2):
                    nasdaq_shift = (n1 - n2) / n2

            # US Bond Yield (inverted): (yield[t-2] - yield[t-1]) / yield[t-1]
            tnx_sub = tnx_df[tnx_df.index < dt]
            us_bond_shift = np.nan
            if len(tnx_sub) >= 2:
                y1, y2 = float(tnx_sub.iloc[-1]["close"]), float(tnx_sub.iloc[-2]["close"])
                if y1 > 0 and not np.isnan(y1) and not np.isnan(y2):
                    us_bond_shift = (y2 - y1) / y1

            # Crude Oil (inverted): (oil[t-2] - oil[t-1]) / oil[t-1]
            crude_sub = crude_df[crude_df.index < dt]
            crude_oil_shift = np.nan
            if len(crude_sub) >= 2:
                o1, o2 = float(crude_sub.iloc[-1]["close"]), float(crude_sub.iloc[-2]["close"])
                if o1 > 0 and not np.isnan(o1) and not np.isnan(o2):
                    crude_oil_shift = (o2 - o1) / o1

            # Hang Seng opening gap: (open[t] - close[t-1]) / close[t-1]
            hsi_sub = hsi_df[hsi_df.index <= dt]
            hang_seng_shift = np.nan
            hsi_gap_available = 0
            if not hsi_sub.empty:
                if dt in hsi_sub.index and not np.isnan(hsi_sub.loc[dt, "open"]):
                    h_op = float(hsi_sub.loc[dt, "open"])
                    hsi_past = hsi_df[hsi_df.index < dt]
                    if not hsi_past.empty:
                        h_cl = float(hsi_past.iloc[-1]["close"])
                        if h_cl > 0 and not np.isnan(h_cl):
                            hang_seng_shift = (h_op - h_cl) / h_cl
                            hsi_gap_available = 1

            # GIFT Nifty shift: (open[t] - close[t-1]) / close[t-1]
            gift_nifty_shift = np.nan
            gift_nifty_available = 0
            if not gift_df.empty:
                gift_sub = gift_df[gift_df.index <= dt]
                if not gift_sub.empty and dt in gift_sub.index:
                    g_op = float(gift_sub.loc[dt, "open"])
                    gift_past = gift_df[gift_df.index < dt]
                    if not gift_past.empty:
                        g_cl = float(gift_past.iloc[-1]["close"])
                        if g_cl > 0 and not np.isnan(g_cl) and not np.isnan(g_op):
                            gift_nifty_shift = (g_op - g_cl) / g_cl
                            gift_nifty_available = 1

            # FII Net Daily Change: fii_net[t-1] - fii_net[t-2]
            fii_net_shift = np.nan
            fii_available = 0
            if not df_fii.empty:
                fii_sub = df_fii[df_fii.index < dt]
                if len(fii_sub) >= 2:
                    f1, f2 = float(fii_sub.iloc[-1]["fii_net"]), float(fii_sub.iloc[-2]["fii_net"])
                    if not np.isnan(f1) and not np.isnan(f2):
                        fii_net_shift = f1 - f2
                        fii_available = 1

            # India VIX level & change
            vix_sub = vix_df[vix_df.index < dt]
            india_vix_level = np.nan
            india_vix_change = np.nan
            if len(vix_sub) >= 2:
                v1, v2 = float(vix_sub.iloc[-1]["close"]), float(vix_sub.iloc[-2]["close"])
                if not np.isnan(v1):
                    india_vix_level = v1
                    if not np.isnan(v2):
                        india_vix_change = v1 - v2

            # Regime Change: Mean sector return on t-1
            regime_change_shift = 0.0
            if not df_regime.empty:
                regime_sub = df_regime[df_regime.index < dt]
                if not regime_sub.empty:
                    val = float(regime_sub.iloc[-1]["regime_change_shift"])
                    if not np.isnan(val):
                        regime_change_shift = val

            # Constant / Default placeholders for non-reconstructable features
            iran_sentiment_shift = 0.0
            iran_available = 0

            # Shifts dict passed to Phase 1 baseline calculator
            shifts_dict = {
                "NASDAQ Overnight": nasdaq_shift if not np.isnan(nasdaq_shift) else 0.0,
                "US Bond Yields": us_bond_shift if not np.isnan(us_bond_shift) else 0.0,
                "Crude Oil Price": crude_oil_shift if not np.isnan(crude_oil_shift) else 0.0,
                "Hang Seng Overnight": hang_seng_shift if not np.isnan(hang_seng_shift) else 0.0,
                "GIFT Nifty Overnight": gift_nifty_shift if not np.isnan(gift_nifty_shift) else 0.0,
                "Iran War Sentiment": iran_sentiment_shift,
                "FII Net Daily Change": fii_net_shift if not np.isnan(fii_net_shift) else 0.0,
                "Regime Change": regime_change_shift,
                "Prev Close Change": prev_close_change,
            }

            # Phase 1 baseline prediction call
            try:
                base_pred = compute_baseline_prediction(
                    index_name=index_name,
                    shifts=shifts_dict,
                    pivot_pos=pivot_pos,
                    vix_t1=india_vix_level,
                    vix_is_fresh=True,
                )
                base_call = base_pred["call_score"]
                base_put = base_pred["put_score"]
                base_margin = base_pred["margin"]
            except Exception:
                base_call, base_put, base_margin = 0.0, 0.0, 0.0

            row_data = {
                "date": dt.strftime("%Y-%m-%d"),
                "index_name": index_name,
                "open_t": open_t,
                "close_t": close_t,
                "target_t": target_t,
                "target_return_t": intraday_ret,
                "nasdaq_shift": nasdaq_shift,
                "us_bond_shift": us_bond_shift,
                "crude_oil_shift": crude_oil_shift,
                "hang_seng_shift": hang_seng_shift,
                "gift_nifty_shift": gift_nifty_shift,
                "fii_net_shift": fii_net_shift,
                "prev_close_change": prev_close_change,
                "india_vix_level": india_vix_level,
                "india_vix_change": india_vix_change,
                "pivot_pos": pivot_pos if pivot_pos is not None else np.nan,
                "iran_sentiment_shift": iran_sentiment_shift,
                "regime_change_shift": regime_change_shift,
                "baseline_call_score": base_call,
                "baseline_put_score": base_put,
                "baseline_margin": base_margin,
                "iran_available": iran_available,
                "fii_available": fii_available,
                "hsi_gap_available": hsi_gap_available,
                "gift_nifty_available": gift_nifty_available,
            }
            rows.append(row_data)

    df_res = pd.DataFrame(rows)
    if not df_res.empty:
        df_res = df_res.sort_values(["date", "index_name"]).reset_index(drop=True)

    metadata = {
        "start_date": start_date,
        "total_rows": len(df_res),
        "indices_count": df_res["index_name"].nunique() if not df_res.empty else 0,
        "feature_cols": get_feature_cols(),
    }

    return df_res, metadata
