import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import pandas as pd
import requests as default_requests
import yfinance as yf

from app.config import settings

from .broker_api import (
    cancel_broker_orders_for_index,
    cancel_hdfc_order,
    check_broker_position_status,
    find_hdfc_contract,
    get_hdfc_filled_price,
    get_hdfc_option_premium_ltp,
    get_hdfc_order_status,
    get_latest_price,
    load_security_master,
    place_hdfc_order,
    sync_positions_with_broker,
)
from .config import (
    _project_root,
    BANKNIFTY_PARAMS,
    FINNIFTY_PARAMS,
    MIDCAP_PARAMS,
    NSE50_PARAMS,
    NSE_HOLIDAYS_2026,
    SENSEX_PARAMS,
    DualLogger,
)
from .math_utils import black_scholes, compute_score, get_weekly_expiry
from .state_store import (
    load_state,
    log_actionable_trade_plan,
    log_closed_positions,
    save_state,
)


def _mod():
    return (
        sys.modules.get("scripts.algo_trader")
        or sys.modules.get("algo_trader")
        or sys.modules[__name__]
    )


def _iran_sentiment(dates):
    url = "https://news.google.com/rss/search?q=Iran+war+OR+Iran+Israel+OR+Iran+conflict&hl=en-IN&gl=IN&ceid=IN:en"
    peace_words = [
        "peace",
        "ceasefire",
        "truce",
        "diplomatic",
        "de-escalat",
        "negotiation",
        "dialog",
        "calm",
        "agreements",
        "deal",
    ]
    violence_words = [
        "strike",
        "attack",
        "missile",
        "drone",
        "war",
        "violence",
        "conflict",
        "clash",
        "retaliat",
        "death",
        "casualties",
        "dead",
        "bomb",
        "blast",
        "fire",
        "threat",
        "escalat",
        "military",
        "tension",
        "fight",
    ]
    sent = {dt: {"score": 1.0, "count": 0, "peace": 0, "violence": 0} for dt in dates}
    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.get(url, timeout=30)
        if r.status_code == 200:
            root = ET.fromstring(r.text)
            for item in root.findall(".//item"):
                te = item.find("title")
                pe = item.find("pubDate")
                if te is None or pe is None:
                    continue
                dm = re.search(r"\d{1,2}\s+[A-Za-z]{3}\s+\d{4}", pe.text)
                if dm:
                    dt_iso = datetime.strptime(dm.group(0), "%d %b %Y").date().isoformat()
                    if dt_iso in sent:
                        tl = te.text.lower()
                        if any(w in tl for w in peace_words):
                            sent[dt_iso]["peace"] += 1
                        if any(w in tl for w in violence_words):
                            sent[dt_iso]["violence"] += 1
                        sent[dt_iso]["count"] += 1
    except Exception:
        pass
    for dt, d in sent.items():
        total = d["peace"] + d["violence"]
        d["score"] = round((d["peace"] - d["violence"]) / total, 2) if total > 0 else 1.0
    return sent


def _get_fii_dii_data(required_dates: list = None):
    # Skip local DB search when running in Cloud environment (Cloud Run / Prod)
    env = (getattr(settings, "ENVIRONMENT", "local") or "local").strip().lower()
    is_cloud = env in {"prod", "production", "cloud", "cloudrun", "cloud_run"}

    if not is_cloud:
        try:
            from services.indices_db import get_fii_dii_records

            db_recs = get_fii_dii_records()
            if db_recs:
                # Check if all required dates are present in local DB
                if not required_dates or all(d in db_recs for d in required_dates):
                    return db_recs
        except Exception:
            pass

    import json

    url = "https://www.niftytrader.in/fii-dii-activity/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }
    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.get(url, headers=headers, timeout=15)
        if r.status_code == 200:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(r.text, "html.parser")
            next_data_script = soup.find("script", id="__NEXT_DATA__")
            if next_data_script:
                data = json.loads(next_data_script.string)
                try:
                    fii_dii_list = data["props"]["pageProps"]["series"]
                    if fii_dii_list and isinstance(fii_dii_list, list):
                        records = {}
                        for item in fii_dii_list:
                            dt = item.get("created_at")
                            if dt:
                                date_str = dt[:10]
                                records[date_str] = {
                                    "fii_net": item.get("fii_net_value", 0.0),
                                    "dii_net": item.get("dii_net_value", 0.0),
                                }
                        return records
                except KeyError:
                    pass
                try:
                    fii_dii_list = data["props"]["pageProps"]["initialChartData"]["data"][
                        "fii_dii_data"
                    ]
                    records = {}
                    for item in fii_dii_list:
                        dt = item.get("created_at")
                        if dt:
                            date_str = dt[:10]
                            records[date_str] = {
                                "fii_net": item.get("fii_net_value", 0.0),
                                "dii_net": item.get("dii_net_value", 0.0),
                            }
                    return records
                except KeyError:
                    try:
                        indices_data = data["props"]["pageProps"]["initialDatesData"]["data"][
                            "indices_data"
                        ]
                        records = {}
                        for item in indices_data:
                            dt = item.get("created_at")
                            if dt:
                                date_str = dt[:10]
                                records[date_str] = {
                                    "fii_net": item.get("fii_net_value", 0.0),
                                    "dii_net": item.get("dii_net_value", 0.0),
                                }
                        return records
                    except Exception:
                        pass
    except Exception as e:
        print("DEBUG Scraper Exception in algo_trader:", e)
    return {}


def recalculate_predictions(date_str, today_open=None):
    """Downloads indicators and recalculates today's predictions."""
    print(f"\n[ALGO TRADER] Recalculating predictions for date: {date_str}...")

    # 1. Fetch overnight cues
    target_dt = pd.to_datetime(date_str)
    start_dt = (target_dt - timedelta(days=15)).date().isoformat()
    end_dt = (target_dt + timedelta(days=1)).date().isoformat()

    nas_df = yf.download("^IXIC", start=start_dt, end=end_dt, progress=False)
    yld_df = yf.download("^TNX", start=start_dt, end=end_dt, progress=False)
    oil_df = yf.download("BZ=F", start=start_dt, end=end_dt, progress=False)
    hsi_df = yf.download("^HSI", start=start_dt, end=end_dt, progress=False)
    vix_df = yf.download("^INDIAVIX", start=start_dt, end=end_dt, progress=False)
    if vix_df.empty:
        vix_df = yf.download("^INDIAVIX", period="5d", progress=False)
    n50_df = yf.download("^NSEI", start=start_dt, end=end_dt, progress=False)
    bsesn_df = yf.download("^BSESN", start=start_dt, end=end_dt, progress=False)

    for df in [nas_df, yld_df, oil_df, hsi_df, vix_df, n50_df, bsesn_df]:
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

    # Helper to filter DataFrame before a specific date for time-invariance
    def filter_before_date(df, date_limit_str):
        if df.empty:
            return df
        dates = df.index.map(lambda d: d.date().isoformat())
        return df[dates < date_limit_str]

    # Helper to get today's open price safely
    def get_today_open(df, date_limit_str):
        if df.empty:
            return None
        dates = df.index.map(lambda d: d.date().isoformat())
        matched = df[dates == date_limit_str]
        if not matched.empty and pd.notna(matched.iloc[0]["Open"]):
            return float(matched.iloc[0]["Open"])
        return None

    # Filter dataframes to strictly before target date
    nas_df_prev = filter_before_date(nas_df, date_str)
    yld_df_prev = filter_before_date(yld_df, date_str)
    oil_df_prev = filter_before_date(oil_df, date_str)
    vix_df_prev = filter_before_date(vix_df, date_str)
    n50_df_prev = filter_before_date(n50_df, date_str)
    bsesn_df_prev = filter_before_date(bsesn_df, date_str)

    # Calculate shifts (T-1 to T-2 closes)
    def get_last_shift(df_prev):
        closes = df_prev["Close"].dropna()
        if len(closes) < 2:
            return 0.0
        return float((closes.iloc[-1] - closes.iloc[-2]) / closes.iloc[-2])

    nas_shift = get_last_shift(nas_df_prev)
    yield_shift = get_last_shift(yld_df_prev)
    oil_shift = get_last_shift(oil_df_prev)

    # HSI Overnight open shift (with date-limit support)
    hsi_shift = 0.0
    hsi_flat = (
        hsi_df[hsi_df.index.strftime("%Y-%m-%d") <= date_str]
        if not hsi_df.empty
        else pd.DataFrame()
    )
    if len(hsi_flat) >= 2:
        last_idx_date = hsi_flat.index[-1].strftime("%Y-%m-%d")
        if last_idx_date == date_str:
            hsi_shift = float(
                (hsi_flat.iloc[-1]["Open"] - hsi_flat.iloc[-2]["Close"])
                / hsi_flat.iloc[-2]["Close"]
            )
        else:
            hsi_shift = float(
                (hsi_flat.iloc[-1]["Close"] - hsi_flat.iloc[-2]["Close"])
                / hsi_flat.iloc[-2]["Close"]
            )

    vix_closes = vix_df_prev["Close"].dropna()
    vix_val = float(vix_closes.iloc[-1]) if len(vix_closes) >= 1 else 16.0

    # Calculate historical closes/dates from n50_df_prev to get T-1 and T-2 dates
    t_minus_1_dt = None
    t_minus_2_dt = None
    if len(n50_df_prev) >= 2:
        t_minus_1_dt = n50_df_prev.index[-1].strftime("%Y-%m-%d")
        t_minus_2_dt = n50_df_prev.index[-2].strftime("%Y-%m-%d")

    # Iran sentiment
    sent_shift = 0.0
    if t_minus_1_dt:
        iran_fn = getattr(_mod(), "_iran_sentiment", _iran_sentiment)
        sd = iran_fn([t_minus_1_dt, date_str])
        s_t1 = sd.get(t_minus_1_dt, {}).get("score", 1.0)
        s_t = sd.get(date_str, {}).get("score", 1.0)
        sent_shift = s_t - s_t1

    # FII Net Daily Change
    fii_shift = 0.0
    if t_minus_1_dt and t_minus_2_dt:
        fii_fn = getattr(_mod(), "_get_fii_dii_data", _get_fii_dii_data)
        fii_recs = fii_fn(required_dates=[t_minus_1_dt, t_minus_2_dt])
        f_t1 = fii_recs.get(t_minus_1_dt, {}).get("fii_net", 0.0)
        f_t2 = fii_recs.get(t_minus_2_dt, {}).get("fii_net", 0.0)
        fii_shift = f_t1 - f_t2

    # Regime Change (Indian Consumer Sectors T-1)
    regime_change_shift = 0.0
    try:
        from services.sector_analytics import get_stocks_by_sector

        sec_map = get_stocks_by_sector()
        indian_cd_ids = []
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
        for sec_name in [
            "Consumer Durables",
            "Consumer Services",
            "Consumer Staples",
            "Automobile and Auto Components",
        ]:
            for item in sec_map.get(sec_name, []):
                sym = str(item.get("symbol", ""))
                if sym.endswith(".NS") or sym not in exclude_us:
                    indian_cd_ids.append(item["stock_id"])
        if indian_cd_ids:
            from sqlalchemy import select

            from app.database import get_db_context
            from app.models import Price

            with get_db_context() as db:
                stmt = (
                    select(Price.date, Price.stock_id, Price.close)
                    .where(Price.stock_id.in_(indian_cd_ids), Price.date < date_str)
                    .order_by(Price.date)
                )
                p_rows = db.execute(stmt).all()
            if p_rows:
                pdf = pd.DataFrame(p_rows, columns=["date", "stock_id", "close"])
                prices_w = pdf.pivot(index="date", columns="stock_id", values="close").sort_index()
                s_rets = prices_w.pct_change()
                sec_d = s_rets.mean(axis=1).dropna()
                if not sec_d.empty:
                    regime_change_shift = float(sec_d.iloc[-1])
    except Exception:
        pass

    # GIFT Nifty Overnight shift
    gift_shift = 0.0
    try:
        import sqlite3

        from services.same_day_options_predictor.features import DEFAULT_DB_PATH

        if os.path.exists(DEFAULT_DB_PATH):
            conn = sqlite3.connect(DEFAULT_DB_PATH)
            g_df = pd.read_sql_query(
                "SELECT date, open, close FROM index_prices WHERE symbol='^GIFTNIFTY' ORDER BY date",
                conn,
            )
            conn.close()
            if not g_df.empty:
                g_df["date_str"] = g_df["date"]
                g_prev = g_df[g_df["date_str"] < date_str]
                g_curr = g_df[g_df["date_str"] == date_str]
                if not g_prev.empty:
                    g_cl = float(g_prev.iloc[-1]["close"])
                    if not g_curr.empty and pd.notna(g_curr.iloc[0]["open"]):
                        g_op = float(g_curr.iloc[0]["open"])
                        if g_cl > 0:
                            gift_shift = (g_op - g_cl) / g_cl
                    elif len(g_prev) >= 2:
                        g_cl2 = float(g_prev.iloc[-2]["close"])
                        if g_cl2 > 0:
                            gift_shift = (g_cl - g_cl2) / g_cl2
    except Exception:
        pass

    shifts = {
        "NASDAQ Overnight": nas_shift,
        "US Bond Yields": yield_shift,
        "Crude Oil Price": oil_shift,
        "Hang Seng Overnight": hsi_shift,
        "GIFT Nifty Overnight": gift_shift,
        "Iran War Sentiment": sent_shift,
        "FII Net Daily Change": fii_shift,
        "Prev Close Change": 0.0,
        "Regime Change": regime_change_shift,
    }

    # Calculate Pivot point multipliers for Nifty 50 S&R
    call_mul, put_mul = 1.0, 1.0
    n50_pos = None
    n50_s1, n50_r1 = None, None
    if len(n50_df_prev) >= 1:
        try:
            y_row = n50_df_prev.iloc[-1]  # Yesterday's row is last row of filtered data
            y_high = float(y_row["High"])
            y_low = float(y_row["Low"])
            y_close = float(y_row["Close"])
            p_pivot = (y_high + y_low + y_close) / 3.0
            n50_s1 = (2.0 * p_pivot) - y_high
            n50_r1 = (2.0 * p_pivot) - y_low
            if today_open is not None and n50_r1 > n50_s1:
                n50_pos = (today_open - n50_s1) / (n50_r1 - n50_s1)
                pos_clamped = max(0.0, min(1.0, n50_pos))
                call_mul = pos_clamped
                put_mul = 1.0 - pos_clamped
                print(
                    f"  Nifty 50 Open: {today_open:,.2f} | S1: {n50_s1:,.2f} | R1: {n50_r1:,.2f} | Range Position: {n50_pos:.4f} | Multipliers: Call={call_mul:.2f}, Put={put_mul:.2f}"
                )
        except Exception as e:
            print(f"  Error calculating S&R Pivot: {e}")

    # Calculate Pivot point for Bank Nifty
    bnk_pos_pct = None
    bnk_s1, bnk_r1 = None, None
    try:
        bnk_df = yf.download("^NSEBANK", start=start_dt, end=end_dt, progress=False)
        if isinstance(bnk_df.columns, pd.MultiIndex):
            bnk_df.columns = bnk_df.columns.get_level_values(0)

        bnk_df_prev = filter_before_date(bnk_df, date_str)
        if len(bnk_df_prev) >= 1:
            y_row = bnk_df_prev.iloc[-1]
            y_h = float(y_row["High"])
            y_l = float(y_row["Low"])
            y_c = float(y_row["Close"])
            p_piv = (y_h + y_l + y_c) / 3.0
            bnk_s1 = (2.0 * p_piv) - y_h
            bnk_r1 = (2.0 * p_piv) - y_l
            bnk_range = bnk_r1 - bnk_s1

            today_bnk = yf.download("^NSEBANK", start=date_str, progress=False)
            if not today_bnk.empty:
                if isinstance(today_bnk.columns, pd.MultiIndex):
                    today_bnk.columns = today_bnk.columns.get_level_values(0)
                bnk_open = get_today_open(today_bnk, date_str)
                if bnk_open is not None and bnk_range > 0:
                    bnk_pos_pct = (bnk_open - bnk_s1) / bnk_range
                    print(
                        f"  Bank Nifty Open: {bnk_open:,.2f} | S1: {bnk_s1:,.2f} | R1: {bnk_r1:,.2f} | Range Position: {bnk_pos_pct:.4f}"
                    )
    except Exception as e:
        print(f"  Error calculating Bank Nifty S&R Pivot: {e}")

    # Calculate Pivot point for Finnifty
    fin_pos_pct = None
    fin_s1, fin_r1 = None, None
    try:
        fin_df = yf.download("NIFTY_FIN_SERVICE.NS", start=start_dt, end=end_dt, progress=False)
        if fin_df.empty:
            fin_df = yf.download("^CNXFIN", start=start_dt, end=end_dt, progress=False)
        if isinstance(fin_df.columns, pd.MultiIndex):
            fin_df.columns = fin_df.columns.get_level_values(0)

        fin_df_prev = filter_before_date(fin_df, date_str)
        if len(fin_df_prev) >= 1:
            y_row = fin_df_prev.iloc[-1]
            y_h = float(y_row["High"])
            y_l = float(y_row["Low"])
            y_c = float(y_row["Close"])
            p_piv = (y_h + y_l + y_c) / 3.0
            fin_s1 = (2.0 * p_piv) - y_h
            fin_r1 = (2.0 * p_piv) - y_l
            fin_range = fin_r1 - fin_s1

            today_fin = yf.download("NIFTY_FIN_SERVICE.NS", start=date_str, progress=False)
            if today_fin.empty:
                today_fin = yf.download("^CNXFIN", start=date_str, progress=False)
            if not today_fin.empty:
                if isinstance(today_fin.columns, pd.MultiIndex):
                    today_fin.columns = today_fin.columns.get_level_values(0)
                fin_open = get_today_open(today_fin, date_str)
                if fin_open is not None and fin_range > 0:
                    fin_pos_pct = (fin_open - fin_s1) / fin_range
                    print(
                        f"  Finnifty Open: {fin_open:,.2f} | S1: {fin_s1:,.2f} | R1: {fin_r1:,.2f} | Range Position: {fin_pos_pct:.4f}"
                    )
    except Exception as e:
        print(f"  Error calculating Finnifty S&R Pivot: {e}")

    # Calculate Pivot point for Midcap Nifty (using official NIFTY MID SELECT dataset)
    mid_pos_pct = None
    mid_prev_change = 0.0
    mid_s1, mid_r1 = None, None
    try:
        mid_df = pd.DataFrame()
        import sqlite3

        db_path = os.path.join(str(_project_root), "data", "history", "indices_history.db")
        if os.path.exists(db_path):
            conn = sqlite3.connect(db_path)
            mid_df = pd.read_sql_query(
                "SELECT date, open, high, low, close FROM index_prices WHERE symbol='NIFTY_MID_SELECT.NS' AND date <= ? ORDER BY date",
                conn,
                params=(date_str,),
            )
            conn.close()
            if not mid_df.empty:
                mid_df["Date"] = pd.to_datetime(mid_df["date"])
                mid_df.set_index("Date", inplace=True)
                mid_df.rename(
                    columns={
                        "open": "Open",
                        "high": "High",
                        "low": "Low",
                        "close": "Close",
                    },
                    inplace=True,
                )

        if mid_df.empty:
            mid_df = yf.download(
                "NIFTY_MID_SELECT.NS", start=start_dt, end=end_dt, interval="1d", progress=False
            )
            if mid_df.empty:
                mid_df = yf.download(
                    "^NSEMDCP50", start=start_dt, end=end_dt, interval="1d", progress=False
                )
            if isinstance(mid_df.columns, pd.MultiIndex):
                mid_df.columns = mid_df.columns.get_level_values(0)

        if not mid_df.empty:
            midcap_df_prev = filter_before_date(mid_df, date_str)
            daily_prev = midcap_df_prev.dropna()

            if len(daily_prev) >= 2:
                mid_prev_change = float(
                    (daily_prev.iloc[-1]["Close"] - daily_prev.iloc[-2]["Close"])
                    / daily_prev.iloc[-2]["Close"]
                )
                print(
                    f"  NSE Midcap Prev Close Change: {mid_prev_change:+.4f}"
                )

            if len(daily_prev) >= 1:
                y_row = daily_prev.iloc[-1]
                y_h = float(y_row["High"])
                y_l = float(y_row["Low"])
                y_c = float(y_row["Close"])
                p_piv = (y_h + y_l + y_c) / 3.0
                mid_s1 = (2.0 * p_piv) - y_h
                mid_r1 = (2.0 * p_piv) - y_l
                mid_range = mid_r1 - mid_s1

                today_mid = yf.download(
                    "NIFTY_MID_SELECT.NS", start=date_str, interval="1m", progress=False
                )
                if today_mid.empty:
                    today_mid = yf.download(
                        "^NSEMDCP50", start=date_str, interval="1m", progress=False
                    )

                if not today_mid.empty:
                    if isinstance(today_mid.columns, pd.MultiIndex):
                        today_mid.columns = today_mid.columns.get_level_values(0)
                    mid_open = get_today_open(today_mid, date_str)
                    if mid_open is not None and mid_range > 0:
                        mid_pos_pct = (mid_open - mid_s1) / mid_range
                        print(
                            f"  NSE Midcap Open: {mid_open:,.2f} | S1: {mid_s1:,.2f} | R1: {mid_r1:,.2f} | Range Position: {mid_pos_pct:.4f}"
                        )
    except Exception as e:
        print(f"  Error calculating Midcap S&R Pivot/PrevCloseChange: {e}")

    from services.confidence_classifier import classify_empirical_confidence

    score_fn = getattr(_mod(), "compute_score", compute_score)

    # Nifty 50 Predictions
    n50_call = (
        sum(
            params["call_w"]
            * score_fn(shifts[f], params["range"][0], params["range"][1], True)
            for f, params in NSE50_PARAMS.items()
        )
        * call_mul
    )
    n50_put = (
        sum(
            params["put_w"]
            * score_fn(shifts[f], params["range"][0], params["range"][1], False)
            for f, params in NSE50_PARAMS.items()
        )
        * put_mul
    )
    n50_sig = "CALL" if n50_call > n50_put else ("PUT" if n50_put > n50_call else "UNDECIDED")
    n50_conf_raw, n50_low_no_trade = classify_empirical_confidence(
        "Nifty 50", n50_sig, n50_call - n50_put
    )
    n50_conf = "NO TRADE" if n50_low_no_trade else n50_conf_raw

    if n50_sig == "CALL":
        if n50_pos is not None and n50_pos < 0.75:
            n50_conf = "NO TRADE"
            print(
                "  [ADVISORY] Nifty 50 CALL trade disabled: open price below breakout threshold (Pos < 0.75)."
            )
    elif n50_sig == "PUT":
        if n50_pos is not None and n50_pos > 0.15:
            n50_conf = "NO TRADE"
            print(
                "  [ADVISORY] Nifty 50 PUT trade disabled: open price above support (Pos > 0.15)."
            )

    # Bank Nifty predictions
    bnk_call = sum(
        params["call_w"] * score_fn(shifts[f], params["range"][0], params["range"][1], True)
        for f, params in BANKNIFTY_PARAMS.items()
    )
    bnk_put = sum(
        params["put_w"] * score_fn(shifts[f], params["range"][0], params["range"][1], False)
        for f, params in BANKNIFTY_PARAMS.items()
    )
    bnk_sig = "CALL" if bnk_call > bnk_put else ("PUT" if bnk_put > bnk_call else "UNDECIDED")
    bnk_conf_raw, bnk_low_no_trade = classify_empirical_confidence(
        "Bank Nifty", bnk_sig, bnk_call - bnk_put
    )
    bnk_conf = "NO TRADE" if bnk_low_no_trade else bnk_conf_raw

    if bnk_sig == "PUT" and bnk_pos_pct is not None and bnk_pos_pct > 0.15:
        bnk_conf = "NO TRADE"
        print("  [ADVISORY] Bank Nifty PUT trade disabled: open price above support (Pos > 0.15).")

    # Finnifty predictions
    fin_call = sum(
        params["call_w"] * score_fn(shifts[f], params["range"][0], params["range"][1], True)
        for f, params in FINNIFTY_PARAMS.items()
    )
    fin_put = sum(
        params["put_w"] * score_fn(shifts[f], params["range"][0], params["range"][1], False)
        for f, params in FINNIFTY_PARAMS.items()
    )
    fin_sig = "CALL" if fin_call > fin_put else ("PUT" if fin_put > fin_call else "UNDECIDED")
    fin_conf_raw, fin_low_no_trade = classify_empirical_confidence(
        "Finnifty", fin_sig, fin_call - fin_put
    )
    fin_conf = "NO TRADE" if fin_low_no_trade else fin_conf_raw

    if fin_sig == "CALL" and fin_pos_pct is not None and fin_pos_pct < 0.75:
        fin_conf = "NO TRADE"
        print("  [ADVISORY] Finnifty CALL trade disabled: open price below breakout threshold (Pos < 0.75).")
    elif fin_sig == "PUT" and fin_pos_pct is not None and fin_pos_pct > 0.15:
        fin_conf = "NO TRADE"
        print("  [ADVISORY] Finnifty PUT trade disabled: open price above support (Pos > 0.15).")

    # Midcap predictions (incorporating Prev Close Change shift override)
    midcap_shifts = shifts.copy()
    midcap_shifts["Prev Close Change"] = mid_prev_change
    mid_call = sum(
        params["call_w"]
        * score_fn(midcap_shifts[f], params["range"][0], params["range"][1], True)
        for f, params in MIDCAP_PARAMS.items()
    )
    mid_put = sum(
        params["put_w"]
        * score_fn(midcap_shifts[f], params["range"][0], params["range"][1], False)
        for f, params in MIDCAP_PARAMS.items()
    )
    mid_sig = "CALL" if mid_call > mid_put else ("PUT" if mid_put > mid_call else "UNDECIDED")
    mid_conf_raw, mid_low_no_trade = classify_empirical_confidence(
        "Nifty Midcap 50", mid_sig, mid_call - mid_put
    )
    mid_conf = "NO TRADE" if mid_low_no_trade else mid_conf_raw

    if mid_sig == "CALL" and mid_pos_pct is not None and mid_pos_pct < 0.85:
        mid_conf = "NO TRADE"
        print(
            "  [ADVISORY] NSE Midcap CALL trade disabled: open price below breakout threshold (Pos < 0.85)."
        )

    # Calculate Pivot point for SENSEX
    bsesn_pos = None
    bsesn_call_mul, bsesn_put_mul = 1.0, 1.0
    bsesn_s1, bsesn_r1 = None, None
    try:
        if len(bsesn_df_prev) >= 1:
            y_row = bsesn_df_prev.iloc[-1]
            y_high = float(y_row["High"])
            y_low = float(y_row["Low"])
            y_close = float(y_row["Close"])
            p_pivot = (y_high + y_low + y_close) / 3.0
            bsesn_s1 = (2.0 * p_pivot) - y_high
            bsesn_r1 = (2.0 * p_pivot) - y_low

            # Today's open
            today_bsesn = yf.download("^BSESN", start=date_str, progress=False)
            if not today_bsesn.empty:
                if isinstance(today_bsesn.columns, pd.MultiIndex):
                    today_bsesn.columns = today_bsesn.columns.get_level_values(0)
                bsesn_open = get_today_open(today_bsesn, date_str)
                if bsesn_open is not None and bsesn_r1 != bsesn_s1:
                    bsesn_pos = (bsesn_open - bsesn_s1) / (bsesn_r1 - bsesn_s1)
                    pos_clamped = max(0.0, min(1.0, bsesn_pos))
                    bsesn_call_mul = pos_clamped
                    bsesn_put_mul = 1.0 - pos_clamped
                    print(
                        f"  SENSEX Open: {bsesn_open:,.2f} | S1: {bsesn_s1:,.2f} | R1: {bsesn_r1:,.2f} | Range Position: {bsesn_pos:.4f} | Multipliers: Call={bsesn_call_mul:.2f}, Put={bsesn_put_mul:.2f}"
                    )
    except Exception as e:
        print(f"  Error calculating SENSEX S&R Pivot: {e}")

    # SENSEX Predictions
    sensex_call = (
        sum(
            params["call_w"]
            * score_fn(shifts[f], params["range"][0], params["range"][1], True)
            for f, params in SENSEX_PARAMS.items()
        )
        * bsesn_call_mul
    )
    sensex_put = (
        sum(
            params["put_w"]
            * score_fn(shifts[f], params["range"][0], params["range"][1], False)
            for f, params in SENSEX_PARAMS.items()
        )
        * bsesn_put_mul
    )
    sensex_sig = (
        "CALL" if sensex_call > sensex_put else ("PUT" if sensex_put > sensex_call else "UNDECIDED")
    )
    sensex_conf_raw, sensex_low_no_trade = classify_empirical_confidence(
        "SENSEX", sensex_sig, sensex_call - sensex_put
    )
    sensex_conf = "NO TRADE" if sensex_low_no_trade else sensex_conf_raw
    print(
        f"  [ALERT] SENSEX prediction recalculated: Signal={sensex_sig}, Confidence={sensex_conf} (Call={sensex_call:.3f}, Put={sensex_put:.3f})."
    )

    # --------------------------------------------------------------------------
    # ML / Bayesian Fusion Model Directional Agreement Check (All 4 Indices)
    # --------------------------------------------------------------------------
    ml_preds = {}
    try:
        from services.same_day_options_predictor.inference import predict_same_day

        ml_res = predict_same_day(as_of_date=date_str, use_cache=True)
        if ml_res and "predictions" in ml_res:
            ml_preds = ml_res["predictions"]
    except Exception as e_ml:
        print(f"  [WARNING] Could not fetch ML/Bayes predictions for agreement check: {e_ml}")

    ml_name_map = {
        "Nifty 50": "Nifty 50",
        "Bank Nifty": "Bank Nifty",
        "Finnifty": "Finnifty",
        "NSE Midcap": "Nifty Midcap 50",
        "SENSEX": "SENSEX",
    }

    index_signals = [
        ("Nifty 50", n50_sig, n50_conf),
        ("Bank Nifty", bnk_sig, bnk_conf),
        ("Finnifty", fin_sig, fin_conf),
        ("NSE Midcap", mid_sig, mid_conf),
        ("SENSEX", sensex_sig, sensex_conf),
    ]

    final_confidences = {}
    agreements = {}
    ml_directions = {}

    for idx_name, math_sig, math_conf in index_signals:
        ml_key = ml_name_map.get(idx_name, idx_name)
        ml_pred_item = ml_preds.get(ml_key, {}) or ml_preds.get(idx_name, {})
        ml_dir = ml_pred_item.get("direction", "UNDECIDED")
        ml_directions[idx_name] = ml_dir

        if math_sig in ["CALL", "PUT"] and ml_dir in ["CALL", "PUT"]:
            agree = math_sig == ml_dir
        else:
            agree = True

        # Consensus (Directional Tie-Breaker) is enforced ONLY for Nifty 50 based on Experiment 4 results
        if idx_name == "Nifty 50":
            agreements[idx_name] = agree
            if not agree:
                if math_conf in ["HIGH", "MEDIUM"]:
                    print(
                        f"  [ADVISORY] Nifty 50 trade disabled: Mathematical model signal ({math_sig}) disagrees with ML model direction ({ml_dir})."
                    )
                final_conf = "NO TRADE"
            else:
                final_conf = math_conf
        else:
            # Bank Nifty, Finnifty, NSE Midcap, and SENSEX rely strictly on the Mathematical Model; model agreement is always True
            agreements[idx_name] = True
            final_conf = math_conf

        final_confidences[idx_name] = final_conf

    n50_conf = final_confidences["Nifty 50"]
    bnk_conf = final_confidences["Bank Nifty"]
    fin_conf = final_confidences["Finnifty"]
    mid_conf = final_confidences["NSE Midcap"]
    sensex_conf = final_confidences["SENSEX"]

    def get_index_reason(idx_title, sig, conf, call, put, pos, agree, ml_dir, s1=None, r1=None):
        if conf != "NO TRADE":
            return None
        if idx_title == "Nifty 50" and not agree:
            return f"Dual-Model Disagreement: Math predicted {sig} but ML predicted {ml_dir}"
        if sig == "CALL" and pos is not None and pos < (0.85 if "Midcap" in idx_title else 0.75):
            r_str = f" (R1: {int(round(r1)):,})" if r1 is not None else ""
            return f"Below breakout resistance{r_str}"
        if sig == "PUT" and pos is not None and pos > 0.15:
            s_str = f" (S1: {int(round(s1)):,})" if s1 is not None else ""
            return f"Bounce because of support{s_str}"
        margin = abs(call - put)
        if margin < 0.10:
            return f"Directional margin ({margin:.4f}) below edge threshold"
        return "Score margin below confidence threshold or S&R filter"

    predictions = {
        "Nifty 50": {
            "signal": n50_sig,
            "confidence": n50_conf,
            "raw_confidence": n50_conf_raw,
            "call_score": n50_call,
            "put_score": n50_put,
            "s1": n50_s1,
            "r1": n50_r1,
            "ml_direction": ml_directions.get("Nifty 50"),
            "model_agreement": agreements.get("Nifty 50"),
            "no_trade_reason": get_index_reason("Nifty 50", n50_sig, n50_conf, n50_call, n50_put, n50_pos, agreements.get("Nifty 50"), ml_directions.get("Nifty 50"), s1=n50_s1, r1=n50_r1),
        },
        "Bank Nifty": {
            "signal": bnk_sig,
            "confidence": bnk_conf,
            "raw_confidence": bnk_conf_raw,
            "call_score": bnk_call,
            "put_score": bnk_put,
            "s1": bnk_s1,
            "r1": bnk_r1,
            "ml_direction": ml_directions.get("Bank Nifty"),
            "model_agreement": agreements.get("Bank Nifty"),
            "no_trade_reason": get_index_reason("Bank Nifty", bnk_sig, bnk_conf, bnk_call, bnk_put, bnk_pos_pct, agreements.get("Bank Nifty"), ml_directions.get("Bank Nifty"), s1=bnk_s1, r1=bnk_r1),
        },
        "Finnifty": {
            "signal": fin_sig,
            "confidence": fin_conf,
            "raw_confidence": fin_conf_raw,
            "call_score": fin_call,
            "put_score": fin_put,
            "s1": fin_s1,
            "r1": fin_r1,
            "ml_direction": ml_directions.get("Finnifty"),
            "model_agreement": agreements.get("Finnifty"),
            "no_trade_reason": get_index_reason("Finnifty", fin_sig, fin_conf, fin_call, fin_put, fin_pos_pct, agreements.get("Finnifty"), ml_directions.get("Finnifty"), s1=fin_s1, r1=fin_r1),
        },
        "NSE Midcap": {
            "signal": mid_sig,
            "confidence": mid_conf,
            "raw_confidence": mid_conf_raw,
            "call_score": mid_call,
            "put_score": mid_put,
            "s1": mid_s1,
            "r1": mid_r1,
            "ml_direction": ml_directions.get("NSE Midcap"),
            "model_agreement": agreements.get("NSE Midcap"),
            "no_trade_reason": get_index_reason("NSE Midcap", mid_sig, mid_conf, mid_call, mid_put, mid_pos_pct, agreements.get("NSE Midcap"), ml_directions.get("NSE Midcap"), s1=mid_s1, r1=mid_r1),
        },
        "SENSEX": {
            "signal": sensex_sig,
            "confidence": sensex_conf,
            "raw_confidence": sensex_conf_raw,
            "call_score": sensex_call,
            "put_score": sensex_put,
            "s1": bsesn_s1,
            "r1": bsesn_r1,
            "ml_direction": ml_directions.get("SENSEX"),
            "model_agreement": agreements.get("SENSEX"),
            "no_trade_reason": get_index_reason("SENSEX", sensex_sig, sensex_conf, sensex_call, sensex_put, bsesn_pos, agreements.get("SENSEX"), ml_directions.get("SENSEX"), s1=bsesn_s1, r1=bsesn_r1),
        },
        "IndiaVIX": vix_val,
    }


    # Permanently persist 9:16 AM Actionable Trade Plan for continuous accuracy testing & auditing
    log_plan_fn = getattr(_mod(), "log_actionable_trade_plan", log_actionable_trade_plan)
    log_plan_fn(date_str, predictions)

    print("\nCalculated Signals:")
    for name, pred in predictions.items():
        if name == "IndiaVIX":
            continue
        ml_info = f" | ML Dir={pred.get('ml_direction')}" if pred.get("ml_direction") else ""
        print(
            f"  {name:<12}: Signal={pred['signal']:<5} | Confidence={pred['confidence']:<11}{ml_info} | (Call={pred['call_score']:.3f}, Put={pred['put_score']:.3f})"
        )

    return predictions


def execute_entry(
    predictions,
    date_str,
    force_spots=None,
    live=False,
    signal_type=None,
    index_type=None,
    confidence_level=None,
):
    """Executes market order entries for Options."""
    filter_msg = []
    if signal_type:
        filter_msg.append(f"Signal={signal_type}")
    if index_type:
        filter_msg.append(f"Index={index_type}")
    filter_str = f" | Filter={', '.join(filter_msg)}" if filter_msg else ""
    print(
        f"\n[ALGO TRADER] Executing market order entries for {date_str} | Live={live}{filter_str}..."
    )

    sec_master_fn = getattr(_mod(), "load_security_master", load_security_master)
    sec_master = sec_master_fn()
    if sec_master is None:
        print("[ERROR] Cannot execute entry without Security Master. Skipping all entries.")
        return []

    # Check if all three predictions are HIGH today
    n50_conf = predictions.get("Nifty 50", {}).get("confidence")
    bnk_conf = predictions.get("Bank Nifty", {}).get("confidence")
    mid_conf = predictions.get("NSE Midcap", {}).get("confidence")
    all_three_high = n50_conf == "HIGH" and bnk_conf == "HIGH" and mid_conf == "HIGH"
    if all_three_high:
        print("  [ALIGNMENT] All three indices aligned in HIGH confidence today! Enabling trading.")

    indices = {
        "Nifty 50": {"ticker": "^NSEI", "strike_step": 50},
        "Bank Nifty": {"ticker": "^NSEBANK", "strike_step": 100},
        "Finnifty": {
            "ticker": "NIFTY_FIN_SERVICE.NS",
            "fallback_ticker": "^CNXFIN",
            "strike_step": 50,
        },
        "NSE Midcap": {
            "ticker": "NIFTY_MID_SELECT.NS",
            "fallback_ticker": "^NSEMDCP50",
            "strike_step": 25,
        },
    }


    vix = predictions.get("IndiaVIX", 16.0)
    new_positions = []
    entry_reports = []

    options_fund = 50000.0

    price_fn = getattr(_mod(), "get_latest_price", get_latest_price)
    find_contract_fn = getattr(_mod(), "find_hdfc_contract", find_hdfc_contract)
    ltp_fn = getattr(_mod(), "get_hdfc_option_premium_ltp", get_hdfc_option_premium_ltp)
    place_order_fn = getattr(_mod(), "place_hdfc_order", place_hdfc_order)
    filled_price_fn = getattr(_mod(), "get_hdfc_filled_price", get_hdfc_filled_price)
    cancel_order_fn = getattr(_mod(), "cancel_hdfc_order", cancel_hdfc_order)
    bs_fn = getattr(_mod(), "black_scholes", black_scholes)
    expiry_fn = getattr(_mod(), "get_weekly_expiry", get_weekly_expiry)

    for name, config in indices.items():
        # Filter by index type if specified
        if index_type:
            matched = False
            if index_type.lower() == "nse midcap" and name.lower() in [
                "nse midcap",
                "nifty midcap 50",
                "nifty mid select",
                "nifty midcap select",
            ] or name.lower() == index_type.lower():
                matched = True
            if not matched:
                continue
        pred = predictions.get(name)
        if not pred or pred["signal"] == "UNDECIDED":
            continue

        sig = pred["signal"]
        conf = pred["confidence"]

        # Filter by signal type if specified
        if signal_type and sig != signal_type:
            print(f"  {name}: Skipped (Signal is {sig}, but current filter is {signal_type}).")
            continue

        # Filter by confidence level if specified
        if confidence_level and conf != confidence_level:
            print(f"  {name}: Skipped (Confidence is {conf}, expected {confidence_level}).")
            continue

        # Route trades only if HIGH or medium confidence OR if all three are HIGH
        should_trade = (conf in ["HIGH", "MEDIUM"]) or all_three_high
        if not should_trade:
            reason = f"Confidence is {conf}, not HIGH/MEDIUM, and all three are not HIGH"
            print(f"  {name}: Skipped ({reason}).")
            entry_reports.append(f"• *{name}*: Skipped ({reason})")
            continue

        # Get spot price
        ticker = config["ticker"]
        spot = force_spots.get(name) if force_spots else price_fn(ticker)
        if spot is None and "fallback_ticker" in config:
            spot = price_fn(config["fallback_ticker"])
        if spot is None:
            reason = "Spot price not available"
            print(f"  {name}: Skipped ({reason}).")
            entry_reports.append(f"• *{name}*: Failed ({reason})")
            continue

        # ATM Strike Selection
        step = config["strike_step"]
        strike = int(round(spot / step) * step)

        # OPTION CONTRACT LOOKUP & SIZING
        opt_type = "CE" if sig == "CALL" else "PE"
        opt_row = find_contract_fn(
            sec_master, name, "OPTIDX", option_type=opt_type, strike_price=strike, today=date_str
        )
        if opt_row:
            lot_size = int(opt_row["lot_size"])
            # Estimate BS Premium for fallback
            r_free = 0.0675
            dt_cls = getattr(_mod(), "datetime", datetime)
            d_obj = dt_cls.strptime(date_str, "%Y-%m-%d").date()
            weekly_exp = expiry_fn(d_obj)
            t_weekly = max(1, (weekly_exp - d_obj).days) / 365.0
            sigma = vix / 100.0
            fallback_prem = bs_fn(spot, strike, t_weekly, r_free, sigma, opt_type)

            # Fetch LTP if live
            from app.database import get_hdfc_session_token

            premium = ltp_fn(
                opt_row["security_id"],
                settings.HDFC_API_KEY,
                get_hdfc_session_token(),
                fallback_prem,
                segment=opt_row.get("instrument_segment", "OPTIDX"),
            )

            # Size Option Quantity
            cost_per_lot = premium * lot_size
            lots = int(options_fund // cost_per_lot)
            if lots == 0:
                if cost_per_lot <= 55000:
                    lots = 1
                    print(
                        f"    [BUDGET] 1 lot of {name} Option costs Rs. {cost_per_lot:.2f} (exceeds 50k but within 10% buffer). Sizing to 1 lot."
                    )
                else:
                    reason = f"Cost per lot Rs. {cost_per_lot:.2f} exceeds budget"
                    print(
                        f"    [BUDGET SKIP] 1 lot of {name} Option costs Rs. {cost_per_lot:.2f} (exceeds 55k buffer). Skipping option trade."
                    )
                    entry_reports.append(f"• *{name}*: Failed ({reason})")

            if lots > 0:
                opt_qty = lots * lot_size
                opt_order = place_order_fn(
                    opt_row, transaction_type="BUY", quantity=opt_qty, price=premium, live=live
                )
                if opt_order["status"] == "SUCCESS":
                    order_id = opt_order.get("order_id")

                    is_filled = True
                    filled_price = premium
                    if live:
                        # Query broker for actual filled price
                        filled_price = filled_price_fn(order_id, premium)
                        if filled_price is None or filled_price == 0.0:
                            is_filled = False

                    if is_filled:
                        # Target profit strategy: +30% for HIGH confidence, +20% for MEDIUM confidence
                        target_mult = 1.30 if str(conf).upper() == "HIGH" else 1.20
                        raw_target_price = float(filled_price) * target_mult
                        target_exit_price = round(raw_target_price / 0.05) * 0.05

                        # Submit SELL LIMIT target order immediately
                        target_sell_order = place_order_fn(
                            opt_row,
                            transaction_type="SELL",
                            quantity=opt_qty,
                            price=target_exit_price,
                            live=live,
                        )
                        target_order_id = (
                            target_sell_order.get("order_id")
                            if target_sell_order.get("status") == "SUCCESS"
                            else None
                        )

                        # Clean dictionary for serialization
                        contract_details = {
                            k: str(v) if not isinstance(v, (int, float, bool)) else v
                            for k, v in opt_row.items()
                        }
                        new_positions.append(
                            {
                                "Index": name,
                                "Segment": "Options",
                                "Signal": sig,
                                "Confidence": conf,
                                "Entry_Date": date_str,
                                "Entry_Spot": spot,
                                "ATM_Strike": strike,
                                "Entry_VIX": vix,
                                "Token": (
                                    int(opt_row["security_id"])
                                    if str(opt_row["security_id"]).isdigit()
                                    else opt_row["security_id"]
                                ),
                                "Lot_Size": lot_size,
                                "Quantity": opt_qty,
                                "Expiry_Date": opt_row["expiry_date"],
                                "Entry_Premium": float(filled_price),
                                "Target_Exit_Price": target_exit_price,
                                "Target_Multiplier": target_mult,
                                "Target_Sell_Order_ID": target_order_id,
                                "Live_Order_ID": order_id,
                                "Transaction_Type": "BUY",
                                "Contract_Details": contract_details,
                            }
                        )
                        cost_val = filled_price * opt_qty
                        target_str = (
                            f"Rs. {target_exit_price:.2f} (+{int((target_mult-1)*100)}% Target)"
                        )
                        entry_reports.append(
                            f"• *{name}*: ✅ Success\n"
                            f"  Contract: {opt_row.get('symbol_name') or name} {opt_type} Strike {strike}\n"
                            f"  Buy Premium: Rs. {filled_price:.2f}\n"
                            f"  Target Sell Price: {target_str}\n"
                            f"  Qty: {opt_qty} ({lots} lots)\n"
                            f"  Invested: Rs. {cost_val:.2f}\n"
                            f"  Buy Order ID: {order_id}\n"
                            f"  Target Sell Order ID: {target_order_id or 'Pending/N/A'}"
                        )
                    else:
                        print(
                            f"  [ENTRY NOT FILLED] Buy order {order_id} was not filled (cancelled, rejected, or pending). Attempting to cancel pending order."
                        )
                        cancel_order_fn(order_id)
                        reason = "Order was not filled by exchange (remained pending or cancelled)"
                        entry_reports.append(f"• *{name}*: Failed ({reason})")
                else:
                    reason = f"Broker order rejected: {opt_order.get('message', 'Unknown')}"
                    entry_reports.append(f"• *{name}*: Failed ({reason})")
        else:
            reason = "Failed to find Option contract in Security Master"
            print(f"  [ERROR] {name}: {reason}.")
            entry_reports.append(f"• *{name}*: Failed ({reason})")

    if entry_reports:
        from services.notifier import send_whatsapp_message

        mode_str = "LIVE" if live else "DRY RUN/SIMULATION"
        msg = (
            f"🚀 *Algo Trader Entries ({mode_str})*\n"
            f"Date: {date_str}\n"
            f"Signal Type Filter: {signal_type}\n\n" + "\n\n".join(entry_reports)
        )
        send_whatsapp_message(msg)

    return new_positions


def execute_exit(open_positions, force_spots=None, live=False, signal_type=None, index_type=None):
    """Executes order square-off for Options."""
    filter_msg = []
    if signal_type:
        filter_msg.append(f"Signal={signal_type}")
    if index_type:
        filter_msg.append(f"Index={index_type}")
    filter_str = f" | Filter={', '.join(filter_msg)}" if filter_msg else ""
    print(
        f"\n[ALGO TRADER] Executing Option order square-offs (exits) | Live={live}{filter_str}..."
    )

    sec_master_fn = getattr(_mod(), "load_security_master", load_security_master)
    sec_master = sec_master_fn()
    if sec_master is None:
        print("[ERROR] Cannot execute exit without Security Master. Skipping all exits.")
        return []

    indices = {
        "Nifty 50": {"ticker": "^NSEI"},
        "Bank Nifty": {"ticker": "^NSEBANK"},
        "NSE Midcap": {"ticker": "NIFTY_MID_SELECT.NS", "fallback_ticker": "^NSEMDCP50"},
    }


    closed_positions = []
    exit_reports = []

    price_fn = getattr(_mod(), "get_latest_price", get_latest_price)
    ltp_fn = getattr(_mod(), "get_hdfc_option_premium_ltp", get_hdfc_option_premium_ltp)
    place_order_fn = getattr(_mod(), "place_hdfc_order", place_hdfc_order)
    filled_price_fn = getattr(_mod(), "get_hdfc_filled_price", get_hdfc_filled_price)
    cancel_order_fn = getattr(_mod(), "cancel_hdfc_order", cancel_hdfc_order)
    cancel_index_orders_fn = getattr(
        _mod(), "cancel_broker_orders_for_index", cancel_broker_orders_for_index
    )
    status_fn = getattr(_mod(), "get_hdfc_order_status", get_hdfc_order_status)
    check_pos_fn = getattr(_mod(), "check_broker_position_status", check_broker_position_status)
    bs_fn = getattr(_mod(), "black_scholes", black_scholes)
    expiry_fn = getattr(_mod(), "get_weekly_expiry", get_weekly_expiry)
    dt_cls = getattr(_mod(), "datetime", datetime)

    for pos in open_positions:
        name = pos["Index"]
        # Filter by index type if specified
        if index_type:
            matched = False
            if index_type.lower() == "nse midcap" and name.lower() in [
                "nse midcap",
                "nifty midcap 50",
                "nifty mid select",
                "nifty midcap select",
            ] or name.lower() == index_type.lower():
                matched = True
            if not matched:
                continue
        sig = pos["Signal"]
        entry_spot = pos["Entry_Spot"]
        quantity = pos["Quantity"]
        token = pos["Token"]

        # Check if the entry order was actually filled
        entry_order_id = pos.get("Live_Order_ID")
        if (
            live
            and entry_order_id
            and entry_order_id not in ["EXTERNAL_SYNC", "MOCK_ORDER_123456", "EXPIRED_WORTHLESS"]
        ):
            status = status_fn(entry_order_id)
            if status and status not in ["Traded", "TRADED", "Filled", "FILLED"]:
                print(
                    f"  [EXIT] Skip exit order because entry order {entry_order_id} was never filled (Status: {status})."
                )
                pos_closed = pos.copy()
                pos_closed.update(
                    {
                        "Exit_Date": dt_cls.today().strftime("%Y-%m-%d"),
                        "Exit_Spot": entry_spot,
                        "Index_Return_%": 0.0,
                        "P_L": 0.0,
                        "Return_%": 0.0,
                        "Exit_Price": 0.0,
                        "Exit_Order_ID": "UNFILLED_ENTRY",
                        "Exit_Status": "UNFILLED_ENTRY",
                    }
                )
                closed_positions.append(pos_closed)
                exit_reports.append(
                    f"• *{name}* ({sig}): Skip exit (Entry order {entry_order_id} was never filled: {status})"
                )
                continue

        ticker = indices[name]["ticker"]
        exit_spot = force_spots.get(name) if force_spots else price_fn(ticker)
        if exit_spot is None:
            reason = "Could not fetch exit spot price"
            print(f"  [ERROR] {name} Options: {reason}. Stalling position.")
            exit_reports.append(f"• *{name}* ({sig}): Failed ({reason})")
            continue

        trade_dir = 1 if sig == "CALL" else -1
        r_index = (exit_spot - entry_spot) / entry_spot

        # Calculate option premium at exit (using BS for logging/fallback)
        r_free = 0.0675
        d_obj = dt_cls.strptime(pos["Entry_Date"], "%Y-%m-%d").date()
        weekly_exp = expiry_fn(d_obj)
        t_weekly = max(1, (weekly_exp - d_obj).days) / 365.0
        sigma = pos["Entry_VIX"] / 100.0
        opt_exit_val_est = bs_fn(
            exit_spot, pos["ATM_Strike"], t_weekly, r_free, sigma, "CE" if sig == "CALL" else "PE"
        )

        # Fetch actual LTP from broker if live
        from app.database import get_hdfc_session_token

        exit_premium = ltp_fn(
            token,
            settings.HDFC_API_KEY,
            get_hdfc_session_token(),
            opt_exit_val_est,
            segment="OPTIDX",
        )

        # Drag is 0.48% of premium at entry
        drag = 0.0048 * pos["Entry_Premium"] * quantity
        pl = (exit_premium - pos["Entry_Premium"]) * quantity - drag
        ret_pct = (
            ((exit_premium - pos["Entry_Premium"]) / pos["Entry_Premium"]) * 100.0
            if pos["Entry_Premium"] > 0
            else 0.0
        )

        print(
            f"  [EXIT OPTIONS] {name} {sig} Option (Token: {token}): Qty {quantity} | Entry Premium: Rs. {pos['Entry_Premium']:.2f} | Exit LTP: Rs. {exit_premium:.2f} | P/L: Rs. {pl:+.2f} ({ret_pct:+.2f}%)"
        )

        # Check if the position has already been manually squared off at the broker
        is_open = True
        avg_sell_price = 0.0
        if live:
            is_open, net_qty, avg_sell_price = check_pos_fn(token)

        if not is_open:
            print(
                f"  [EXIT] Position already squared off manually at broker for token {token}. Skipping order placement."
            )
            closed_price = avg_sell_price if avg_sell_price > 0.0 else exit_premium
            drag = 0.0048 * pos["Entry_Premium"] * quantity
            pl = (closed_price - pos["Entry_Premium"]) * quantity - drag
            ret_pct = (
                ((closed_price - pos["Entry_Premium"]) / pos["Entry_Premium"]) * 100.0
                if pos["Entry_Premium"] > 0
                else 0.0
            )

            pos_closed = pos.copy()
            pos_closed.update(
                {
                    "Exit_Date": dt_cls.today().strftime("%Y-%m-%d"),
                    "Exit_Spot": exit_spot,
                    "Index_Return_%": r_index * 100.0,
                    "P_L": pl,
                    "Return_%": ret_pct,
                    "Exit_Price": closed_price,
                    "Exit_Order_ID": "MANUAL_EXIT",
                    "Exit_Status": "MANUALLY_CLOSED",
                }
            )
            closed_positions.append(pos_closed)
            exit_reports.append(
                f"• *{name}*: ✅ Manually Closed\n"
                f"  Contract: {name} {'CE' if sig == 'CALL' else 'PE'} Strike {pos['ATM_Strike']}\n"
                f"  Qty: {quantity}\n"
                f"  Entry Premium: Rs. {pos['Entry_Premium']:.2f}\n"
                f"  Exit Premium: Rs. {closed_price:.2f}\n"
                f"  P/L: Rs. {pl:+.2f} ({ret_pct:+.2f}%)\n"
                f"  Exit Status: Manually Closed at Broker"
            )
            continue

        # Reconstruct contract details from the saved buy order contract details if available
        contract_row = pos.get("Contract_Details")

        # If not available in the saved position, fall back to lookup from Security Master
        if not contract_row:
            contract_row = None
            if sec_master is not None and not sec_master.empty:
                match = sec_master[sec_master["security_id"].astype(str) == str(token)]
                if not match.empty:
                    contract_row = match.iloc[0].to_dict()

        if not contract_row:
            # Fallback mapping of Index names to broker-specific underlying symbols
            symbol_mapping = {
                "Nifty 50": "NIFTY",
                "Bank Nifty": "BANKNIFTY",
                "NSE Midcap": "MIDCPNIFTY",
            }
            mapped_sym = symbol_mapping.get(name, name)
            contract_row = {
                "symbol_name": mapped_sym,
                "security_id": token,
                "instrument_segment": "OPTIDX",
                "expiry_date": pos["Expiry_Date"],
                "strike_price": pos["ATM_Strike"],
                "option_type": "CE" if sig == "CALL" else "PE",
                "underline_symbol": mapped_sym,
            }
        else:
            # Ensure the row has the required keys for place_hdfc_order
            if "symbol_name" not in contract_row:
                contract_row["symbol_name"] = contract_row.get("symbol", name)
            if "underline_symbol" not in contract_row:
                symbol_mapping = {
                    "Nifty 50": "NIFTY",
                    "Bank Nifty": "BANKNIFTY",
                    "NSE Midcap": "MIDCPNIFTY",
                }
                contract_row["underline_symbol"] = symbol_mapping.get(name, name)

        # Skip placing order if live and option is worthless (premium <= 0.10)
        if live and exit_premium <= 0.10:
            print(
                f"  [EXIT OPTIONS] {name} Option (Token: {token}) premium is worthless (Rs. {exit_premium:.2f}). Skipping broker exit order and marking as EXPIRED_WORTHLESS."
            )
            filled_exit_price = 0.0
            actual_exit_status = "EXPIRED_WORTHLESS"
            order_id = "EXPIRED_WORTHLESS"

            drag = 0.0
            pl = (filled_exit_price - pos["Entry_Premium"]) * quantity - drag
            ret_pct = (
                ((filled_exit_price - pos["Entry_Premium"]) / pos["Entry_Premium"]) * 100.0
                if pos["Entry_Premium"] > 0
                else 0.0
            )

            pos_closed = pos.copy()
            pos_closed.update(
                {
                    "Exit_Date": dt_cls.today().strftime("%Y-%m-%d"),
                    "Exit_Spot": exit_spot,
                    "Index_Return_%": r_index * 100.0,
                    "P_L": pl,
                    "Return_%": ret_pct,
                    "Exit_Price": filled_exit_price,
                    "Exit_Order_ID": order_id,
                    "Exit_Status": actual_exit_status,
                }
            )
            closed_positions.append(pos_closed)
            exit_reports.append(
                f"• *{name}*: Option premium is worthless (Rs. {exit_premium:.2f}). Marked as EXPIRED_WORTHLESS (skipped broker order)."
            )
            continue

        # Cancel any pending target sell order or open limit orders on broker to release position quantity lock
        target_order_id = pos.get("Target_Sell_Order_ID")
        if live:
            if target_order_id and target_order_id not in [
                "EXTERNAL_SYNC",
                "MOCK_ORDER_123456",
                "EXPIRED_WORTHLESS",
                "N/A",
                "Pending/N/A",
            ]:
                print(
                    f"  [EXIT] Cancelling pending target sell order {target_order_id} before placing market exit..."
                )
                cancel_order_fn(target_order_id)
            cancel_index_orders_fn(name)

        # Place order: use exit_premium if live (place_hdfc_order will apply a 3% slippage buffer for a safe marketable exit)
        exit_limit_price = exit_premium
        exit_order = place_order_fn(
            contract_row,
            transaction_type="SELL",
            quantity=quantity,
            price=exit_limit_price,
            live=live,
        )

        if exit_order["status"] == "SUCCESS":
            order_id = exit_order["order_id"]
            filled_exit_price = (
                filled_price_fn(order_id, exit_premium) if live else exit_premium
            )

            # If live and the status isn't FILLED (remained pending/unfilled), it means the option expired worthless
            actual_exit_status = "SUCCESS"
            if live and (filled_exit_price is None or filled_exit_price == 0.0):
                filled_exit_price = 0.0
                actual_exit_status = "EXPIRED_WORTHLESS"
            elif filled_exit_price is None:
                filled_exit_price = exit_premium

            drag = 0.0048 * pos["Entry_Premium"] * quantity
            pl = (filled_exit_price - pos["Entry_Premium"]) * quantity - drag
            ret_pct = (
                ((filled_exit_price - pos["Entry_Premium"]) / pos["Entry_Premium"]) * 100.0
                if pos["Entry_Premium"] > 0
                else 0.0
            )

            pos_closed = pos.copy()
            pos_closed.update(
                {
                    "Exit_Date": dt_cls.today().strftime("%Y-%m-%d"),
                    "Exit_Spot": exit_spot,
                    "Index_Return_%": r_index * 100.0,
                    "P_L": pl,
                    "Return_%": ret_pct,
                    "Exit_Price": filled_exit_price,
                    "Exit_Order_ID": order_id,
                    "Exit_Status": actual_exit_status,
                }
            )
            closed_positions.append(pos_closed)
            exit_reports.append(
                f"• *{name}*: ✅ {actual_exit_status}\n"
                f"  Contract: {name} {'CE' if sig == 'CALL' else 'PE'} Strike {pos['ATM_Strike']}\n"
                f"  Qty: {quantity}\n"
                f"  Entry Premium: Rs. {pos['Entry_Premium']:.2f}\n"
                f"  Exit Premium: Rs. {filled_exit_price:.2f}\n"
                f"  P/L: Rs. {pl:+.2f} ({ret_pct:+.2f}%)\n"
                f"  Exit Order ID: {order_id}"
            )
        else:
            reason = f"Broker exit order rejected: {exit_order.get('message', 'Unknown')}"
            exit_reports.append(f"• *{name}* ({sig}): Failed ({reason})")

    if exit_reports:
        from services.notifier import send_whatsapp_message

        mode_str = "LIVE" if live else "DRY RUN/SIMULATION"
        msg = (
            f"🏁 *Algo Trader Exits ({mode_str})*\n"
            f"Signal Type Filter: {signal_type}\n\n" + "\n\n".join(exit_reports)
        )
        send_whatsapp_message(msg)

    return closed_positions


def execute_eod_safety_sweep(live=False):
    """
    EOD Emergency Safety Sweep (03:25 PM IST):
    Cancels any pending target profit limit orders and squares off any remaining open positions
    to ensure no option positions are carried overnight.
    """
    print(f"\n[ALGO TRADER] Executing 03:25 PM EOD Safety Sweep (Live={live})...")
    load_fn = getattr(_mod(), "load_state", load_state)
    state = load_fn()
    open_positions = state.get("open_positions", [])

    sync_fn = getattr(_mod(), "sync_positions_with_broker", sync_positions_with_broker)
    if not open_positions:
        print(
            "  [EOD SWEEP] No open positions in system state. Checking broker for orphaned positions..."
        )
        sync_fn(state, live=live)
        open_positions = state.get("open_positions", [])

    if not open_positions:
        print("  [EOD SWEEP] All positions clean and flat. Safety sweep completed.")
        return []

    # Execute market exit for all remaining open positions
    exit_fn = getattr(_mod(), "execute_exit", execute_exit)
    closed_positions = exit_fn(open_positions, live=live)

    # Update active state to remove closed positions
    state["open_positions"] = []
    save_fn = getattr(_mod(), "save_state", save_state)
    save_fn(state)
    if closed_positions:
        log_pos_fn = getattr(_mod(), "log_closed_positions", log_closed_positions)
        log_pos_fn(closed_positions)

    print(f"  [EOD SWEEP SUCCESS] Closed {len(closed_positions)} open positions during EOD sweep.")
    return closed_positions


def run_dry_test():
    """Runs a dry test simulating the full cycle on Friday, June 5, 2026."""
    print("\n" + "=" * 110)
    print(" RUNNING ALGO TRADER DRY TEST (SIMULATED FOR JUNE 5, 2026)")
    print("=" * 110)

    test_date = "2026-06-05"

    sec_master_fn = getattr(_mod(), "load_security_master", load_security_master)
    sec_master = sec_master_fn("data/ir-security-master.csv")
    if sec_master is None:
        print("[ERROR] Dry test aborted due to missing Security Master.")
        return

    # Mock Nifty open price on June 5, 2026
    n50_open = 22756.25

    # 1. Recalculate predictions
    recalc_fn = getattr(_mod(), "recalculate_predictions", recalculate_predictions)
    predictions = recalc_fn(test_date, today_open=n50_open)

    # 2. Execute simulated entry
    mock_entry_spots = {"Nifty 50": 22695.10, "Bank Nifty": 49058.60, "NSE Midcap": 14580.00}

    entry_fn = getattr(_mod(), "execute_entry", execute_entry)

    print("\n--- Simulating CALL Option Entry (at 09:45 AM) ---")
    call_positions = entry_fn(
        predictions, test_date, force_spots=mock_entry_spots, live=False, signal_type="CALL"
    )

    print("\n--- Simulating PUT Option Entry (at 10:30 AM) ---")
    put_positions = entry_fn(
        predictions, test_date, force_spots=mock_entry_spots, live=False, signal_type="PUT"
    )

    open_positions = call_positions + put_positions

    # 3. Execute simulated exit
    mock_exit_spots = {"Nifty 50": 22810.15, "Bank Nifty": 49210.30, "NSE Midcap": 14615.50}

    exit_fn = getattr(_mod(), "execute_exit", execute_exit)

    print("\n--- Simulating CALL Option Exits (at 02:57 PM) ---")
    closed_calls = exit_fn(
        [p for p in open_positions if p["Signal"] == "CALL"],
        force_spots=mock_exit_spots,
        live=False,
        signal_type="CALL",
    )

    print("\n--- Simulating PUT Option Exits (at 03:15 PM) ---")
    closed_puts = exit_fn(
        [p for p in open_positions if p["Signal"] == "PUT"],
        force_spots=mock_exit_spots,
        live=False,
        signal_type="PUT",
    )

    closed_positions = closed_calls + closed_puts

    # 4. Display Summary
    print("\n" + "=" * 50 + " DRY TEST SUMMARY " + "=" * 50)
    tot_opt = sum(p["P_L"] for p in closed_positions)
    print(f"Total Options Segment P/L: Rs. {tot_opt:+.2f}")
    print("=" * 118)


def main():
    dt_cls = getattr(_mod(), "datetime", datetime)

    # Setup dual logging to both console and file
    log_file = "logs/algo_trader_execution.log"
    sys.stdout = DualLogger(log_file)
    sys.stderr = DualLogger(log_file)

    print("\n" + "=" * 80)
    print(f"ALGO TRADER STARTUP: {dt_cls.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Arguments: {' '.join(sys.argv)}")
    print("=" * 80)

    parser = argparse.ArgumentParser(description="Options Algorithmic Trader Daemon")
    parser.add_argument(
        "--action",
        type=str,
        choices=["recalculate", "enter", "exit", "eod-safety-exit", "dry-run"],
        default="dry-run",
        help="Action to execute. 'dry-run' performs simulated pipeline verification.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Execute live orders on the HDFC OpenAPI broker instead of simulation.",
    )
    parser.add_argument(
        "--signal", type=str, choices=["CALL", "PUT"], help="Filter by signal type (CALL or PUT)"
    )
    parser.add_argument(
        "--index",
        type=str,
        choices=["Nifty 50", "Bank Nifty", "NSE Midcap"],
        help="Filter by index name",
    )
    args = parser.parse_args()

    # Ensure this doesn't run on weekends (Saturday, Sunday) or trading holidays unless running dry-run
    if args.action != "dry-run":
        today = dt_cls.today()
        # 1. Weekends (Saturday=5, Sunday=6)
        if today.weekday() >= 5:
            print(
                f"[ALGO TRADER] Exiting. Today is {today.strftime('%A')} (Weekend). Stock market is closed."
            )
            sys.exit(0)

        # 2. NSE Trading Holidays
        today_str = today.strftime("%Y-%m-%d")
        if today_str in NSE_HOLIDAYS_2026:
            print(
                f"[ALGO TRADER] Exiting. Today ({today_str}) is an NSE Trading Holiday. Stock market is closed."
            )
            sys.exit(0)

    if args.action == "dry-run":
        dry_test_fn = getattr(_mod(), "run_dry_test", run_dry_test)
        dry_test_fn()
    elif args.action == "recalculate":
        load_fn = getattr(_mod(), "load_state", load_state)
        save_fn = getattr(_mod(), "save_state", save_state)
        price_fn = getattr(_mod(), "get_latest_price", get_latest_price)
        recalc_fn = getattr(_mod(), "recalculate_predictions", recalculate_predictions)

        state = load_fn()
        today_str = dt_cls.today().strftime("%Y-%m-%d")

        # Check if valid predictions already exist to prevent overwriting
        existing = state.get("predictions", {}).get(today_str, {})
        is_valid = isinstance(existing, dict) and any(
            idx in existing for idx in ["Nifty 50", "Bank Nifty", "NSE Midcap"]
        )
        if is_valid:
            print(
                f"[ALGO TRADER] Valid predictions for {today_str} already exist in state. Skipping recalculation to prevent overwriting."
            )
            predictions = existing
        else:
            # Get live open price for S&R recalculation
            n50_open = price_fn("^NSEI")
            predictions = recalc_fn(today_str, today_open=n50_open)
            state.setdefault("predictions", {})[today_str] = predictions
            save_fn(state)

        # Send WhatsApp Notification
        from services.notifier import send_whatsapp_message

        n50_pred = predictions.get("Nifty 50", {})
        bnk_pred = predictions.get("Bank Nifty", {})
        mid_pred = predictions.get("NSE Midcap", {})

        n50_conf = n50_pred.get("confidence")
        bnk_conf = bnk_pred.get("confidence")
        mid_conf = mid_pred.get("confidence")
        all_three_high = n50_conf == "HIGH" and bnk_conf == "HIGH" and mid_conf == "HIGH"

        def format_index_recalc_cli(name, pred):
            sig = pred.get("signal", "UNDECIDED")
            conf = pred.get("confidence", "NO TRADE")
            s1 = pred.get("s1")
            r1 = pred.get("r1")
            call_sc = pred.get("call_score", 0)
            put_sc = pred.get("put_score", 0)

            raw_dir = (
                "CALL"
                if "CALL" in str(sig).upper()
                else ("PUT" if "PUT" in str(sig).upper() else "UNDECIDED")
            )

            if sig == "UNDECIDED" or conf == "NO TRADE":
                plan = "❌ NO TRADE"
            else:
                should_trade = (conf in ["HIGH", "MEDIUM"]) or all_three_high
                if should_trade:
                    plan = f"✅ PLAN TRADE: {sig} ({conf})"
                else:
                    plan = f"❌ NO TRADE (low confidence/no alignment: {conf})"

            lines = [
                f"*{name}*:",
                f"• Score: Call={call_sc:.3f}, Put={put_sc:.3f}",
                f"• Signal: {sig} ({conf})",
            ]

            if conf == "NO TRADE" or "NO TRADE" in plan:
                if raw_dir == "PUT" and s1 is not None:
                    lines.append(f"S: {int(round(s1))}")
                elif raw_dir == "CALL" and r1 is not None:
                    lines.append(f"R: {int(round(r1))}")
                elif s1 is not None or r1 is not None:
                    if s1 is not None:
                        lines.append(f"S: {int(round(s1))}")
                    if r1 is not None:
                        lines.append(f"R: {int(round(r1))}")

            lines.append(f"• Plan: {plan}")
            return "\n".join(lines)

        n50_block = format_index_recalc_cli("Nifty 50", n50_pred)
        bnk_block = format_index_recalc_cli("Bank Nifty", bnk_pred)
        mid_block = format_index_recalc_cli("NSE Midcap", mid_pred)
        sensex_pred = predictions.get("SENSEX", {})
        sensex_block = format_index_recalc_cli("SENSEX", sensex_pred)

        vix_val = predictions.get("IndiaVIX") or 16.0

        msg = (
            f"📊 *Algo Trader Recalculation*\n"
            f"Date: {today_str}\n"
            f"India VIX: {vix_val:.2f}\n\n"
            f"{n50_block}\n\n"
            f"{bnk_block}\n\n"
            f"{mid_block}\n\n"
            f"{sensex_block}"
        )
        send_whatsapp_message(msg)
    elif args.action == "enter":
        load_fn = getattr(_mod(), "load_state", load_state)
        save_fn = getattr(_mod(), "save_state", save_state)
        price_fn = getattr(_mod(), "get_latest_price", get_latest_price)
        recalc_fn = getattr(_mod(), "recalculate_predictions", recalculate_predictions)
        entry_fn = getattr(_mod(), "execute_entry", execute_entry)

        state = load_fn()
        today_str = dt_cls.today().strftime("%Y-%m-%d")
        predictions = state.setdefault("predictions", {}).get(today_str)
        is_valid = isinstance(predictions, dict) and any(
            idx in predictions for idx in ["Nifty 50", "Bank Nifty", "NSE Midcap"]
        )
        if not is_valid:
            n50_open = price_fn("^NSEI")
            predictions = recalc_fn(today_str, today_open=n50_open)
            state.setdefault("predictions", {})[today_str] = predictions

        new_positions = entry_fn(
            predictions, today_str, live=args.live, signal_type=args.signal, index_type=args.index
        )
        state["open_positions"].extend(new_positions)
        save_fn(state)
    elif args.action == "exit":
        load_fn = getattr(_mod(), "load_state", load_state)
        save_fn = getattr(_mod(), "save_state", save_state)
        sync_fn = getattr(_mod(), "sync_positions_with_broker", sync_positions_with_broker)
        exit_fn = getattr(_mod(), "execute_exit", execute_exit)
        log_pos_fn = getattr(_mod(), "log_closed_positions", log_closed_positions)

        state = load_fn()
        sync_fn(state, live=args.live)
        save_fn(state)
        if not state["open_positions"]:
            print("[ALGO TRADER] No open positions to exit.")
            return

        # Segregate positions by signal/index if specified
        to_close = []
        to_keep = []
        for pos in state["open_positions"]:
            match_sig = (not args.signal) or (pos.get("Signal") == args.signal)
            match_idx = (not args.index) or (
                (
                    args.index.lower() == "nse midcap"
                    and pos.get("Index", "").lower() in ["nse midcap", "nifty midcap 50"]
                )
                or (pos.get("Index", "").lower() == args.index.lower())
            )
            if match_sig and match_idx:
                to_close.append(pos)
            else:
                to_keep.append(pos)

        if not to_close:
            filter_desc = []
            if args.signal:
                filter_desc.append(f"signal: {args.signal}")
            if args.index:
                filter_desc.append(f"index: {args.index}")
            print(f"[ALGO TRADER] No open positions to exit for {', '.join(filter_desc)}")
            return

        closed = exit_fn(
            to_close, live=args.live, signal_type=args.signal, index_type=args.index
        )
        log_pos_fn(closed)
        state["open_positions"] = to_keep
        save_fn(state)
    elif args.action == "eod-safety-exit":
        eod_fn = getattr(_mod(), "execute_eod_safety_sweep", execute_eod_safety_sweep)
        eod_fn(live=args.live)
