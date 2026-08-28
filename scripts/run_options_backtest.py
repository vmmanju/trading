import json
import os
import sys
from datetime import datetime, timedelta

import pandas as pd
import requests
import yfinance as yf
from sqlalchemy import select

# Add project root to python path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import get_db_context
from app.models import OptionsPredictionAccuracy

# Hardcoded model parameters (from 100-day tail analysis/function_registry)
NSE50_PARAMS = {
    "NASDAQ Overnight": {"neg_range": (-0.0201, 0.0171), "call_coeff": 0.2632, "put_coeff": 0.1500},
    "US Bond Yields": {"neg_range": (-0.0251, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1000},
    "Crude Oil Price": {"neg_range": (-0.1024, 0.1156), "call_coeff": 0.1579, "put_coeff": 0.0500},
    "Hang Seng Overnight": {
        "neg_range": (-0.0197, 0.0132),
        "call_coeff": 0.4737,
        "put_coeff": 0.1500,
    },
    "Iran War Sentiment": {
        "neg_range": (-1.0000, 2.0000),
        "call_coeff": 0.0000,
        "put_coeff": 0.2500,
    },
    "FII Net Daily Change": {
        "neg_range": (-2743.76, 6478.17),
        "call_coeff": 0.1052,
        "put_coeff": 0.3000,
    },
}
MIDCAP_PARAMS = {
    "NASDAQ Overnight": {"neg_range": (-0.0201, 0.0218), "call_coeff": 0.2000, "put_coeff": 0.1579},
    "US Bond Yields": {"neg_range": (-0.0251, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1053},
    "Crude Oil Price": {"neg_range": (-0.0784, 0.1156), "call_coeff": 0.2000, "put_coeff": 0.2105},
    "Hang Seng Overnight": {
        "neg_range": (-0.0100, 0.0146),
        "call_coeff": 0.4000,
        "put_coeff": 0.5263,
    },
    "Prev Close Change": {
        "neg_range": (-0.0326, 0.0172),
        "call_coeff": 0.2000,
        "put_coeff": 0.0000,
    },
}
BANKNIFTY_PARAMS = {
    "NASDAQ Overnight": {"neg_range": (-0.0151, 0.0171), "call_coeff": 0.2174, "put_coeff": 0.3636},
    "US Bond Yields": {"neg_range": (-0.0215, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1364},
    "Crude Oil Price": {"neg_range": (-0.1024, 0.1156), "call_coeff": 0.1304, "put_coeff": 0.0455},
    "Hang Seng Overnight": {
        "neg_range": (-0.0197, 0.0087),
        "call_coeff": 0.5652,
        "put_coeff": 0.1363,
    },
    "FII Net Daily Change": {
        "neg_range": (-2213.32, 6478.17),
        "call_coeff": 0.0870,
        "put_coeff": 0.3182,
    },
}


def get_fii_dii_data():
    """Scrapes historical FII/DII data from niftytrader."""
    url = "https://www.niftytrader.in/fii-dii-activity/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }
    try:
        r = requests.get(url, headers=headers, timeout=15)
        if r.status_code == 200:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(r.text, "html.parser")
            next_data_script = soup.find("script", id="__NEXT_DATA__")
            if next_data_script:
                data = json.loads(next_data_script.string)
                pageProps = data.get("props", {}).get("pageProps", {})
                fii_dii_list = pageProps.get("series") or pageProps.get("initialChartData", {}).get(
                    "data", {}
                ).get("fii_dii_data")
                if fii_dii_list:
                    records = {}
                    for item in fii_dii_list:
                        dt = item.get("created_at")
                        if dt:
                            date_str = dt[:10]
                            records[date_str] = {"fii_net": item.get("fii_net_value", 0.0)}
                    return records
    except Exception as e:
        print(f"Error scraping FII data: {e}")
    return {}


def flatten_yf_columns(df):
    if df is None or df.empty:
        return df
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.columns = [str(c).title() for c in df.columns]
    return df


def get_session_data(df, target_date_str):
    if df is None or df.empty:
        return None, None, None, None, None
    df = flatten_yf_columns(df)
    target_dt = pd.to_datetime(target_date_str)
    available = df[df.index <= target_dt]
    if available.empty:
        return None, None, None, None, None
    row = available.iloc[-1]
    # Check if the exact date is in index
    is_same_day = available.index[-1].date().isoformat() == target_date_str

    op = float(row["Open"]) if "Open" in df.columns else None
    hi = float(row["High"]) if "High" in df.columns else None
    lo = float(row["Low"]) if "Low" in df.columns else None
    cl = (
        float(row["Close"])
        if "Close" in df.columns
        else (float(row["Adj Close"]) if "Adj Close" in df.columns else None)
    )

    # Yesterday's close
    if len(available) >= 2:
        prev_row = available.iloc[-2]
        prev_cl = (
            float(prev_row["Close"])
            if "Close" in df.columns
            else (float(prev_row["Adj Close"]) if "Adj Close" in df.columns else None)
        )
    else:
        prev_cl = None

    if is_same_day:
        return op, hi, lo, cl, prev_cl
    else:
        # Market was closed on target_date_str
        return None, None, None, None, None


def recent_closes(df, count=2, max_date=None):
    if df is None or df.empty:
        return []
    df = flatten_yf_columns(df)
    col = "Adj Close" if "Adj Close" in df.columns else "Close"
    closes = df[col].dropna()
    if max_date:
        closes = closes[closes.index.map(lambda d: d.date().isoformat() < max_date)]
    closes = closes.tail(count)
    return [(d.date().isoformat(), v) for d, v in zip(closes.index, closes.values)]


def _compute_score(x, a, b, is_call=True):
    m = (a + b) / 2.0
    if is_call:
        return max(0.0, min(1.0, (x - m) / (b - m))) if b != m else 0.0
    else:
        return max(0.0, min(1.0, (m - x) / (m - a))) if m != a else 0.0


def safe_float(val):
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def main():
    print("==========================================================")
    options_headline = "RUNNING OPTIONS PREDICTIONS ACCURACY TEST (ROLLING SYNC)"
    print(options_headline)
    print("==========================================================")

    # 1. Fetch data
    end_date = datetime.now()
    start_date = end_date - timedelta(days=200)
    print(f"Backtesting window: {start_date.date()} to {end_date.date()}")

    fii_dii = get_fii_dii_data()
    print(f"Scraped {len(fii_dii)} days of historical FII data.")

    tickers = {
        "Nifty 50": "^NSEI",
        "Bank Nifty": "^NSEBANK",
        "Nifty Midcap 50": "^NSEMDCP50",
        "NASDAQ": "^IXIC",
        "US Bond Yields": "^TNX",
        "Crude Oil": "BZ=F",
        "Hang Seng": "^HSI",
        "India VIX": "^INDIAVIX",
    }

    market_data = {}
    for name, ticker in tickers.items():
        print(f"Downloading {name} ({ticker})...")
        market_data[name] = yf.download(
            ticker,
            start=(start_date - timedelta(days=15)).date().isoformat(),
            end=(end_date + timedelta(days=2)).date().isoformat(),
            progress=False,
        )
        market_data[name] = flatten_yf_columns(market_data[name])

    nse_df = market_data["Nifty 50"]
    trading_dates = [
        d.date().isoformat()
        for d in nse_df.index
        if d.date() >= start_date.date() and d.date() <= end_date.date()
    ]
    print(f"Found {len(trading_dates)} domestic trading days in backtest range.")

    # We need trading_dates list including prefix to find previous sessions
    all_nse_dates = [d.date().isoformat() for d in nse_df.index]

    # Database stats
    upsert_count = 0

    # Loop over each target trading day
    for dt in trading_dates:
        t_idx = all_nse_dates.index(dt)
        if t_idx < 2:
            continue
        prev_dt = all_nse_dates[t_idx - 1]
        prev2_dt = all_nse_dates[t_idx - 2]

        # Calculate shifts
        shifts = {}
        missing_factors = []

        # NASDAQ
        nc = recent_closes(market_data["NASDAQ"], 2, dt)
        if len(nc) >= 2:
            nas_shift = (nc[-1][1] - nc[-2][1]) / nc[-2][1]
        else:
            nas_shift = 0.0
            missing_factors.append("NASDAQ Overnight")

        # US Bond Yields (Inverted)
        yc = recent_closes(market_data["US Bond Yields"], 2, dt)
        if len(yc) >= 2:
            yld_shift = (yc[-2][1] - yc[-1][1]) / yc[-1][1]
        else:
            yld_shift = 0.0
            missing_factors.append("US Bond Yields")

        # Crude Oil (Inverted)
        oc = recent_closes(market_data["Crude Oil"], 2, dt)
        if len(oc) >= 2:
            oil_shift = (oc[-2][1] - oc[-1][1]) / oc[-1][1]
        else:
            oil_shift = 0.0
            missing_factors.append("Crude Oil Price")

        # Hang Seng Overnight Gap
        # Open today vs Close yesterday
        hsi_df = market_data["Hang Seng"]
        hsi_today = hsi_df[hsi_df.index <= pd.to_datetime(dt)]
        hsi_prev = hsi_df[hsi_df.index <= pd.to_datetime(prev_dt)]
        if (
            not hsi_today.empty
            and not hsi_prev.empty
            and hsi_today.index[-1].date().isoformat() == dt
        ):
            hsi_open = float(hsi_today.iloc[-1]["Open"])
            hsi_close = float(hsi_prev.iloc[-1]["Close"])
            hsi_shift = (hsi_open - hsi_close) / hsi_close if hsi_close > 0 else 0.0
        else:
            hsi_shift = 0.0
            missing_factors.append("Hang Seng Overnight")

        # Iran Sentiment (Constant 0.0 shift in historical backtests)
        sentiment_shift = 0.0

        # FII Net Change
        fii_t1 = fii_dii.get(prev_dt, {}).get("fii_net", 0.0)
        fii_t2 = fii_dii.get(prev2_dt, {}).get("fii_net", 0.0)
        fii_shift = fii_t1 - fii_t2

        # Assemble standard shifts dictionary
        shifts = {
            "NASDAQ Overnight": nas_shift,
            "US Bond Yields": yld_shift,
            "Crude Oil Price": oil_shift,
            "Hang Seng Overnight": hsi_shift,
            "Iran War Sentiment": sentiment_shift,
            "FII Net Daily Change": fii_shift,
        }

        # India VIX
        vix_closes = recent_closes(market_data["India VIX"], 1, dt)
        if len(vix_closes) >= 1:
            vix_dt1, vix_t1 = vix_closes[-1]
            vix_is_fresh = vix_dt1 == prev_dt
        else:
            vix_t1 = None
            vix_is_fresh = False

        # Process each index
        for index_name, ticker in [
            ("Nifty 50", "^NSEI"),
            ("Bank Nifty", "^NSEBANK"),
            ("Nifty Midcap 50", "^NSEMDCP50"),
        ]:
            # Fetch index price metrics
            idx_df = market_data[index_name]
            today_op, today_hi, today_lo, today_cl, prev_cl = get_session_data(idx_df, dt)

            # Skip if today's index data is missing (not traded or issue downloading)
            if today_op is None or today_cl is None or prev_cl is None:
                continue

            # S&R Pivot calculations
            # Get yesterday's details
            yesterday_df = idx_df[idx_df.index <= pd.to_datetime(prev_dt)]
            if yesterday_df.empty:
                continue
            y_high = float(yesterday_df.iloc[-1]["High"])
            y_low = float(yesterday_df.iloc[-1]["Low"])
            y_close = float(yesterday_df.iloc[-1]["Close"])

            p_pivot = (y_high + y_low + y_close) / 3.0
            s1_support = (2.0 * p_pivot) - y_high
            r1_resistance = (2.0 * p_pivot) - y_low
            range_width = r1_resistance - s1_support

            pos = (today_op - s1_support) / range_width if range_width > 0 else 0.5

            # Determine S&R Pivot multipliers for Nifty 50 (similar to function_registry)
            call_mul, put_mul = 1.0, 1.0
            if index_name == "Nifty 50" and range_width > 0:
                pos_clamped = max(0.0, min(1.0, pos))
                call_mul = pos_clamped
                put_mul = 1.0 - pos_clamped

            # Set params
            if index_name == "Nifty 50":
                params = NSE50_PARAMS
            elif index_name == "Bank Nifty":
                params = BANKNIFTY_PARAMS
            else:
                params = MIDCAP_PARAMS

            # Calculate Prev Close Change for Midcap
            if index_name == "Nifty Midcap 50":
                m_prev_cl = prev_cl
                m_prev2_df = idx_df[idx_df.index <= pd.to_datetime(prev2_dt)]
                if not m_prev2_df.empty:
                    m_prev2_cl = float(m_prev2_df.iloc[-1]["Close"])
                    mid_prev_shift = (
                        (m_prev_cl - m_prev2_cl) / m_prev2_cl if m_prev2_cl > 0 else 0.0
                    )
                else:
                    mid_prev_shift = 0.0

                # Copy shifts and override
                index_shifts = shifts.copy()
                index_shifts["Prev Close Change"] = mid_prev_shift
            else:
                index_shifts = shifts

            # Compute Call and Put predictions
            call_score, put_score = 0.0, 0.0
            for f, p_dict in params.items():
                x = index_shifts.get(f, 0.0)
                a, b = p_dict["neg_range"]
                cs = _compute_score(x, a, b, True)
                ps = _compute_score(x, a, b, False)
                call_score += p_dict["call_coeff"] * cs
                put_score += p_dict["put_coeff"] * ps

            # Apply S&R multipliers for Nifty 50
            if index_name == "Nifty 50":
                call_score *= call_mul
                put_score *= put_mul

            # Determine prediction signal
            if call_score > put_score:
                pred_sig = "CALL (UP)"
            elif put_score > call_score:
                pred_sig = "PUT (DOWN)"
            else:
                pred_sig = "UNDECIDED"

            margin = abs(call_score - put_score)

            # Empirical Bin Confidence Classifier (Unified Source of Truth)
            from services.confidence_classifier import classify_empirical_confidence

            raw_sig = (
                "CALL" if "CALL" in pred_sig else ("PUT" if "PUT" in pred_sig else "UNDECIDED")
            )
            confidence, is_low_no_trade = classify_empirical_confidence(
                index_name, raw_sig, call_score - put_score
            )

            # Evaluate No Trade conditions
            no_trade_triggered = False
            warning_msg = None

            if index_name == "Nifty 50" and pred_sig == "PUT (DOWN)":
                if pos > 0.15:
                    no_trade_triggered = True
                    confidence = "NO TRADE"
                    warning_msg = "PUT signal generated but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk."
                elif margin < 0.12:
                    no_trade_triggered = True
                    confidence = "NO TRADE"
                    warning_msg = "PUT trade disabled: confidence level is below MEDIUM-HIGH."
            elif index_name == "Bank Nifty" and pred_sig == "PUT (DOWN)" and pos > 0.15:
                no_trade_triggered = True
                confidence = "NO TRADE"
                warning_msg = "PUT signal generated but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk."
            elif index_name == "Bank Nifty" and pred_sig == "CALL (UP)" and margin < 0.17:
                no_trade_triggered = True
                confidence = "NO TRADE"
                warning_msg = "CALL trade disabled: confidence level is not HIGH."
            elif index_name == "Nifty Midcap 50" and pred_sig == "CALL (UP)" and pos < 0.85:
                no_trade_triggered = True
                confidence = "NO TRADE"
                warning_msg = "CALL predicted but index opened below breakout threshold (Pos < 0.85), exposing trade to resistance rejection risk."

            # VIX reversal warnings for Midcap
            if (
                index_name == "Nifty Midcap 50"
                and confidence == "HIGH"
                and vix_t1 is not None
                and vix_is_fresh
            ):
                if vix_t1 >= 16.0 and "PUT" in pred_sig:
                    warning_msg = "VIX >= 16 there could be a bullish reversal."
                elif vix_t1 < 16.0 and "CALL" in pred_sig:
                    warning_msg = "VIX < 16, there could be bearish reversal."

            # Actual Direction
            actual_dir = "CALL" if today_cl >= prev_cl else "PUT"

            # Hit check
            is_hit = False
            if pred_sig == "CALL (UP)" and actual_dir == "CALL" or pred_sig == "PUT (DOWN)" and actual_dir == "PUT":
                is_hit = True

            # Upsert into database
            target_date_obj = datetime.strptime(dt, "%Y-%m-%d").date()
            with get_db_context() as db:
                stmt = select(OptionsPredictionAccuracy).where(
                    OptionsPredictionAccuracy.trade_date == target_date_obj,
                    OptionsPredictionAccuracy.index_name == index_name,
                )
                existing = db.execute(stmt).scalar_one_or_none()

                # Setup details dicts/fields
                nas_shift_val = index_shifts.get("NASDAQ Overnight")
                us_bond_shift_val = index_shifts.get("US Bond Yields")
                crude_oil_shift_val = index_shifts.get("Crude Oil Price")
                hang_seng_shift_val = index_shifts.get("Hang Seng Overnight")
                iran_sentiment_shift_val = index_shifts.get("Iran War Sentiment")
                fii_net_shift_val = index_shifts.get("FII Net Daily Change")
                prev_close_shift_val = (
                    index_shifts.get("Prev Close Change")
                    if index_name == "Nifty Midcap 50"
                    else (today_cl - prev_cl) / prev_cl
                )

                if existing:
                    # Update existing record
                    existing.call_score = safe_float(call_score)
                    existing.put_score = safe_float(put_score)
                    existing.margin = safe_float(margin)
                    existing.predicted_signal = pred_sig
                    existing.confidence = confidence
                    existing.no_trade_triggered = no_trade_triggered
                    existing.warning_msg = warning_msg
                    existing.open_price = safe_float(today_op)
                    existing.high_price = safe_float(today_hi)
                    existing.low_price = safe_float(today_lo)
                    existing.close_price = safe_float(today_cl)
                    existing.prev_close = safe_float(prev_cl)
                    existing.pos = safe_float(pos)
                    existing.actual_direction = actual_dir
                    existing.is_hit = is_hit
                    existing.nasdaq_shift = safe_float(nas_shift_val)
                    existing.us_bond_shift = safe_float(us_bond_shift_val)
                    existing.crude_oil_shift = safe_float(crude_oil_shift_val)
                    existing.hang_seng_shift = safe_float(hang_seng_shift_val)
                    existing.iran_sentiment_shift = safe_float(iran_sentiment_shift_val)
                    existing.prev_close_shift = safe_float(prev_close_shift_val)
                    existing.fii_net_shift = safe_float(fii_net_shift_val)
                    existing.india_vix_val = safe_float(vix_t1)
                    existing.vix_is_fresh = vix_is_fresh
                else:
                    # Insert new record
                    new_row = OptionsPredictionAccuracy(
                        trade_date=target_date_obj,
                        index_name=index_name,
                        call_score=safe_float(call_score),
                        put_score=safe_float(put_score),
                        margin=safe_float(margin),
                        predicted_signal=pred_sig,
                        confidence=confidence,
                        no_trade_triggered=no_trade_triggered,
                        warning_msg=warning_msg,
                        open_price=safe_float(today_op),
                        high_price=safe_float(today_hi),
                        low_price=safe_float(today_lo),
                        close_price=safe_float(today_cl),
                        prev_close=safe_float(prev_cl),
                        pos=safe_float(pos),
                        actual_direction=actual_dir,
                        is_hit=is_hit,
                        nasdaq_shift=safe_float(nas_shift_val),
                        us_bond_shift=safe_float(us_bond_shift_val),
                        crude_oil_shift=safe_float(crude_oil_shift_val),
                        hang_seng_shift=safe_float(hang_seng_shift_val),
                        iran_sentiment_shift=safe_float(iran_sentiment_shift_val),
                        prev_close_shift=safe_float(prev_close_shift_val),
                        fii_net_shift=safe_float(fii_net_shift_val),
                        india_vix_val=safe_float(vix_t1),
                        vix_is_fresh=vix_is_fresh,
                    )
                    db.add(new_row)
            upsert_count += 1

    print(f"Successfully upserted {upsert_count} options accuracy records to database.")

    # 2. Run query to calculate stats
    with get_db_context() as db:
        stmt = select(OptionsPredictionAccuracy)
        all_accuracy_records = db.execute(stmt).scalars().all()

        records_data = [
            {
                "Date": r.trade_date,
                "Index": r.index_name,
                "Prediction": r.predicted_signal,
                "Confidence": r.confidence,
                "NoTrade": r.no_trade_triggered,
                "Actual": r.actual_direction,
                "IsHit": r.is_hit,
            }
            for r in all_accuracy_records
        ]

    df_acc = pd.DataFrame(records_data)

    if df_acc.empty:
        print("No records retrieved from database. Accuracy table is empty.")
        return

    # Generate report
    report_lines = []
    report_lines.append("# Options Predictions Accuracy Backtest Report")
    report_lines.append(f"Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    report_lines.append(f"Total entries in the accuracy database: {len(df_acc)}\n")

    report_lines.append("## Summary by Index\n")
    report_lines.append(
        "| Index | Total Days | Hits | Failures | Accuracy (%) | Traded Days | Traded Hits | Traded Accuracy (%) | Filtered 'No Trade' Days |"
    )
    report_lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")

    summary_results = {}

    for idx_name in ["Nifty 50", "Bank Nifty", "Nifty Midcap 50"]:
        df_idx = df_acc[df_acc["Index"] == idx_name]
        if df_idx.empty:
            continue

        tot_days = len(df_idx)
        hits = df_idx["IsHit"].sum()
        pct = (hits / tot_days) * 100

        df_traded = df_idx[~df_idx["NoTrade"]]
        tot_traded = len(df_traded)
        traded_hits = df_traded["IsHit"].sum()
        traded_pct = (traded_hits / tot_traded) * 100 if tot_traded > 0 else 0

        filtered_days = df_idx["NoTrade"].sum()

        report_lines.append(
            f"| {idx_name} | {tot_days} | {hits} | {tot_days - hits} | {pct:.2f}% | {tot_traded} | {traded_hits} | {traded_pct:.2f}% | {filtered_days} |"
        )

        summary_results[idx_name] = {
            "Total": tot_days,
            "Hits": hits,
            "Accuracy": pct,
            "Traded": tot_traded,
            "TradedHits": traded_hits,
            "TradedAccuracy": traded_pct,
            "Filtered": filtered_days,
        }

    report_lines.append("\n## Accuracy by Confidence Level & Signal Type (Traded Signals Only)\n")
    for idx_name in ["Nifty 50", "Bank Nifty", "Nifty Midcap 50"]:
        df_idx = df_acc[(df_acc["Index"] == idx_name) & (~df_acc["NoTrade"])]
        if df_idx.empty:
            continue

        report_lines.append(f"### {idx_name}\n")
        report_lines.append(
            "| Signal Type | Confidence Level | Total Predictions | Hits | Accuracy (%) |"
        )
        report_lines.append("| :--- | :--- | :---: | :---: | :---: |")

        for sig_type in ["CALL (UP)", "PUT (DOWN)"]:
            for conf_level in ["HIGH", "MEDIUM-HIGH", "MEDIUM-LOW", "LOW"]:
                df_conf = df_idx[
                    (df_idx["Prediction"] == sig_type) & (df_idx["Confidence"] == conf_level)
                ]
                tot_conf = len(df_conf)
                hits_conf = df_conf["IsHit"].sum()
                pct_conf = (hits_conf / tot_conf) * 100 if tot_conf > 0 else 0
                report_lines.append(
                    f"| {sig_type} | {conf_level} | {tot_conf} | {hits_conf} | {pct_conf:.2f}% |"
                )
        report_lines.append("")

    report_lines.append("## Directional Bias Breakdown (Traded Signals Only)\n")
    for idx_name in ["Nifty 50", "Bank Nifty", "Nifty Midcap 50"]:
        df_idx = df_acc[(df_acc["Index"] == idx_name) & (~df_acc["NoTrade"])]
        if df_idx.empty:
            continue

        report_lines.append(f"### {idx_name}\n")
        report_lines.append("| Signal Type | Total Predictions | Hits | Accuracy (%) |")
        report_lines.append("| :--- | :---: | :---: | :---: |")

        for sig_type in ["CALL (UP)", "PUT (DOWN)"]:
            df_sig = df_idx[df_idx["Prediction"] == sig_type]
            tot_sig = len(df_sig)
            hits_sig = df_sig["IsHit"].sum()
            pct_sig = (hits_sig / tot_sig) * 100 if tot_sig > 0 else 0
            report_lines.append(f"| {sig_type} | {tot_sig} | {hits_sig} | {pct_sig:.2f}% |")
        report_lines.append("")

    report_content = "\n".join(report_lines)

    # Save report file to brain artifact directory
    report_file_path = os.path.abspath(
        os.path.join(
            os.path.expanduser("~"),
            ".gemini",
            "antigravity",
            "brain",
            "c9b219bb-2ea3-4901-984c-9e6c1529d766",
            "options_prediction_accuracy_report.md",
        )
    )
    os.makedirs(os.path.dirname(report_file_path), exist_ok=True)
    with open(report_file_path, "w") as f:
        f.write(report_content)

    print("\n=================== Backtest Summary ===================")
    for idx, stats in summary_results.items():
        print(f"{idx}:")
        print(
            f"  Overall: {stats['Hits']}/{stats['Total']} hits ({stats['Accuracy']:.2f}% accuracy)"
        )
        print(
            f"  Traded (Filter On): {stats['TradedHits']}/{stats['Traded']} hits ({stats['TradedAccuracy']:.2f}% accuracy)"
        )
        print(f"  Filtered 'No Trade': {stats['Filtered']} sessions")

    print(f"\nDetailed Markdown report written to: {report_file_path}")


if __name__ == "__main__":
    main()
