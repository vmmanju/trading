"""
Slippage & Delayed Entry Analysis.
Calculates the percentage difference between the 9:15 AM index open price
and the 9:18-9:20 AM spot entry price, and analyzes the impact on trade returns.
"""

import os
import sys
from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf

# Ensure project root is on path
_project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# Model parameters from simulate_options_efficiency.py to recreate the prediction signals
NSE50_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0201, 0.0171), "call_w": 0.2632, "put_w": 0.1500},
    "US Bond Yields": {"range": (-0.0251, 0.0226), "call_w": 0.0000, "put_w": 0.1000},
    "Crude Oil Price": {"range": (-0.1024, 0.1156), "call_w": 0.1579, "put_w": 0.0500},
    "Hang Seng Overnight": {"range": (-0.0197, 0.0132), "call_w": 0.4737, "put_w": 0.1500},
    "Iran War Sentiment": {"range": (-1.0000, 2.0000), "call_w": 0.0000, "put_w": 0.2500},
    "FII Net Daily Change": {"range": (-2743.76, 6478.17), "call_w": 0.1052, "put_w": 0.3000},
}

MIDCAP_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0201, 0.0218), "call_w": 0.2000, "put_w": 0.1579},
    "US Bond Yields": {"range": (-0.0251, 0.0226), "call_w": 0.0000, "put_w": 0.1053},
    "Crude Oil Price": {"range": (-0.0784, 0.1156), "call_w": 0.2000, "put_w": 0.2105},
    "Hang Seng Overnight": {"range": (-0.0100, 0.0146), "call_w": 0.4000, "put_w": 0.5263},
    "Prev Close Change": {"range": (-0.0326, 0.0172), "call_w": 0.2000, "put_w": 0.0000},
}

BANKNIFTY_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0151, 0.0171), "call_w": 0.2174, "put_w": 0.3636},
    "US Bond Yields": {"range": (-0.0215, 0.0226), "call_w": 0.0000, "put_w": 0.1364},
    "Crude Oil Price": {"range": (-0.1024, 0.1156), "call_w": 0.1304, "put_w": 0.0455},
    "Hang Seng Overnight": {"range": (-0.0197, 0.0087), "call_w": 0.5652, "put_w": 0.1363},
    "FII Net Daily Change": {"range": (-2213.32, 6478.17), "call_w": 0.0870, "put_w": 0.3182},
}


def compute_score(x, a, b, is_call=True):
    m = (a + b) / 2
    if is_call:
        if b == m:
            return 0.0
        return max(0.0, min(1.0, (x - m) / (b - m)))
    else:
        if m == a:
            return 0.0
        return max(0.0, min(1.0, (m - x) / (m - a)))


def run_analysis():
    print("=" * 110)
    print(" SLIPPAGE AND ENTRY TIMING ANALYSIS (9:15 AM Open vs 9:18-9:20 AM Entry)")
    print("=" * 110)

    # Dates setup
    end_dt = datetime(2026, 6, 5)
    start_dt = end_dt - timedelta(days=20)

    # Download daily data to compute model prediction signals
    print("Downloading baseline historical data for signals...")
    n50_daily = yf.download(
        "^NSEI",
        start=start_dt.date().isoformat(),
        end=(end_dt + timedelta(days=1)).date().isoformat(),
        progress=False,
    )
    mid_daily = yf.download(
        "^NSEMDCP50",
        start=start_dt.date().isoformat(),
        end=(end_dt + timedelta(days=1)).date().isoformat(),
        progress=False,
    )

    bnk_daily = yf.download(
        "^NSEBANK",
        start=start_dt.date().isoformat(),
        end=(end_dt + timedelta(days=1)).date().isoformat(),
        progress=False,
    )

    nas_df = yf.download(
        "^IXIC",
        start=start_dt.date().isoformat(),
        end=(end_dt + timedelta(days=2)).date().isoformat(),
        progress=False,
    )
    yld_df = yf.download(
        "^TNX",
        start=start_dt.date().isoformat(),
        end=(end_dt + timedelta(days=2)).date().isoformat(),
        progress=False,
    )
    oil_df = yf.download(
        "BZ=F",
        start=start_dt.date().isoformat(),
        end=(end_dt + timedelta(days=2)).date().isoformat(),
        progress=False,
    )
    hsi_df = yf.download(
        "^HSI",
        start=start_dt.date().isoformat(),
        end=(end_dt + timedelta(days=2)).date().isoformat(),
        progress=False,
    )

    for df in [n50_daily, mid_daily, bnk_daily, nas_df, yld_df, oil_df, hsi_df]:
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

    active_dates = [d.date().isoformat() for d in n50_daily.index]

    # Download 1-minute data for the past 7 days
    print("Downloading 1-minute intraday data...")
    n50_1m = yf.download("^NSEI", period="7d", interval="1m", progress=False)
    bnk_1m = yf.download("^NSEBANK", period="7d", interval="1m", progress=False)
    mid_1m = yf.download("^NSEMDCP50", period="7d", interval="1m", progress=False)


    for df in [n50_1m, bnk_1m, mid_1m]:
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

    n50_1m["Date_Str"] = n50_1m.index.strftime("%Y-%m-%d")
    bnk_1m["Date_Str"] = bnk_1m.index.strftime("%Y-%m-%d")
    mid_1m["Date_Str"] = mid_1m.index.strftime("%Y-%m-%d")
    available_dates = sorted(n50_1m["Date_Str"].unique())

    print(f"Intraday dates available for analysis: {available_dates}")

    def get_val(df, dt_str, field="Close"):
        try:
            target_dt = pd.to_datetime(dt_str)
            avail = df[df.index <= target_dt]
            if not avail.empty:
                return float(avail.iloc[-1][field])
        except:
            pass
        return None

    def get_hsi_open(df, dt_str):
        try:
            target_dt = pd.to_datetime(dt_str)
            if target_dt in df.index:
                return float(df.loc[target_dt]["Open"])
        except:
            pass
        return None

    t_918_utc = "03:48:00"
    t_920_utc = "03:50:00"

    analysis_results = []

    for dt in available_dates:
        # Recreate prediction signals for this day
        if dt not in active_dates:
            continue

        all_idx = active_dates.index(dt)
        if all_idx < 2:
            continue

        prev_dt = active_dates[all_idx - 1]
        prev2_dt = active_dates[all_idx - 2]

        # Calculate shifts
        nas = get_val(nas_df, dt)
        prev_nas = get_val(nas_df, prev_dt)
        nas_shift = (nas - prev_nas) / prev_nas if nas and prev_nas else 0.0

        yld = get_val(yld_df, dt)
        prev_yld = get_val(yld_df, prev_dt)
        yield_shift = (prev_yld - yld) / yld if yld and prev_yld else 0.0

        oil = get_val(oil_df, dt)
        prev_oil = get_val(oil_df, prev_dt)
        oil_shift = (prev_oil - oil) / oil if oil and prev_oil else 0.0

        hsi_op = get_hsi_open(hsi_df, dt)
        prev_hsi = get_val(hsi_df, prev_dt)
        hsi_shift = (hsi_op - prev_hsi) / prev_hsi if hsi_op and prev_hsi else 0.0

        n50_prev_cl = get_val(n50_daily, prev_dt, "Close")
        n50_prev2_cl = get_val(n50_daily, prev2_dt, "Close")
        n50_prev_change = (
            (n50_prev_cl - n50_prev2_cl) / n50_prev2_cl if n50_prev_cl and n50_prev2_cl else 0.0
        )

        mid_prev_cl = get_val(mid_daily, prev_dt, "Close")
        mid_prev2_cl = get_val(mid_daily, prev2_dt, "Close")
        mid_prev_change = (
            (mid_prev_cl - mid_prev2_cl) / mid_prev2_cl if mid_prev_cl and mid_prev2_cl else 0.0
        )

        shifts = {
            "NASDAQ Overnight": nas_shift,
            "US Bond Yields": yield_shift,
            "Crude Oil Price": oil_shift,
            "Hang Seng Overnight": hsi_shift,
            "Iran War Sentiment": 0.0,
            "Prev Close Change": n50_prev_change,
            "FII Net Daily Change": 0.0,
        }

        # 1. Predict Nifty 50
        n50_call = sum(
            params["call_w"]
            * compute_score(shifts[f], params["range"][0], params["range"][1], True)
            for f, params in NSE50_PARAMS.items()
        )
        n50_put = sum(
            params["put_w"]
            * compute_score(shifts[f], params["range"][0], params["range"][1], False)
            for f, params in NSE50_PARAMS.items()
        )
        n50_sig = "CALL" if n50_call > n50_put else ("PUT" if n50_put > n50_call else "UNDECIDED")
        n50_diff = abs(n50_call - n50_put)
        n50_conf = "HIGH" if n50_diff >= 0.18 else "MEDIUM"

        # 2. Predict Bank Nifty
        bnk_call = sum(
            params["call_w"]
            * compute_score(shifts[f], params["range"][0], params["range"][1], True)
            for f, params in BANKNIFTY_PARAMS.items()
        )
        bnk_put = sum(
            params["put_w"]
            * compute_score(shifts[f], params["range"][0], params["range"][1], False)
            for f, params in BANKNIFTY_PARAMS.items()
        )
        bnk_sig = "CALL" if bnk_call > bnk_put else ("PUT" if bnk_put > bnk_call else "UNDECIDED")
        bnk_diff = abs(bnk_call - bnk_put)
        bnk_conf = "HIGH" if bnk_diff >= 0.17 else "MEDIUM"

        # 3. Predict Midcap
        mid_shifts = shifts.copy()
        mid_shifts["Prev Close Change"] = mid_prev_change
        mid_call = sum(
            params["call_w"]
            * compute_score(mid_shifts[f], params["range"][0], params["range"][1], True)
            for f, params in MIDCAP_PARAMS.items()
        )
        mid_put = sum(
            params["put_w"]
            * compute_score(mid_shifts[f], params["range"][0], params["range"][1], False)
            for f, params in MIDCAP_PARAMS.items()
        )
        mid_sig = "CALL" if mid_call > mid_put else ("PUT" if mid_put > mid_call else "UNDECIDED")
        mid_diff = abs(mid_call - mid_put)
        mid_conf = "HIGH" if mid_diff >= 0.27 else "MEDIUM"

        predictions = {
            "Nifty 50": {
                "sig": n50_sig,
                "conf": n50_conf,
                "df_1m": n50_1m[n50_1m["Date_Str"] == dt],
            },
            "Bank Nifty": {
                "sig": bnk_sig,
                "conf": bnk_conf,
                "df_1m": bnk_1m[bnk_1m["Date_Str"] == dt],
            },
            "NSE Midcap": {
                "sig": mid_sig,
                "conf": mid_conf,
                "df_1m": mid_1m[mid_1m["Date_Str"] == dt],
            },
        }

        for name, info in predictions.items():
            sig = info["sig"]
            conf = info["conf"]
            df_day = info["df_1m"]

            if df_day.empty or sig == "UNDECIDED":
                continue

            # Spot prices
            # Entry: 9:15 AM Open
            s_open = float(df_day.iloc[0]["Open"])

            # Entry: 9:18 and 9:20 AM closes
            s_918, s_920 = None, None
            for idx_time, row in df_day.iterrows():
                t_str = idx_time.strftime("%H:%M:%S")
                if t_str == t_918_utc:
                    s_918 = float(row["Close"])
                elif t_str == t_920_utc:
                    s_920 = float(row["Close"])

            if s_918 is None or s_920 is None:
                # Fallback to nearest minutes
                times = df_day.index.strftime("%H:%M:%S").tolist()
                closes = df_day["Close"].tolist()

                def find_closest(target_t):
                    target_sec = (
                        int(target_t.split(":")[0]) * 3600 + int(target_t.split(":")[1]) * 60
                    )
                    best_diff = 9999
                    best_val = None
                    for t_str, val in zip(times, closes):
                        h, m, s = map(int, t_str.split(":"))
                        sec = h * 3600 + m * 60 + s
                        diff = abs(sec - target_sec)
                        if diff < best_diff and diff <= 180:
                            best_diff = diff
                            best_val = val
                    return best_val

                if s_918 is None:
                    s_918 = find_closest(t_918_utc)
                if s_920 is None:
                    s_920 = find_closest(t_920_utc)

            if s_918 is None or s_920 is None:
                continue

            s_entry = (s_918 + s_920) / 2.0
            s_close = float(df_day.iloc[-1]["Close"])

            # Slippage calculations
            # Directional pre-entry return
            r_pre = (s_entry - s_open) / s_open
            trade_dir = 1 if sig == "CALL" else -1
            r_pre_trade = trade_dir * r_pre

            # Ideal trade return (9:15 AM Open to Close)
            r_ideal_index = (s_close - s_open) / s_open
            r_ideal_trade = trade_dir * r_ideal_index

            # Delayed trade return (9:18-9:20 AM Entry to Close)
            r_delayed_trade = trade_dir * (s_close - s_entry) / s_entry

            # Check how much profit is reduced
            profit_reduction = r_ideal_trade - r_delayed_trade

            # Asset return (Options: 40x capped at -100% loss, Futures: 1x)
            segment = "Options" if conf == "HIGH" else "Futures"
            if segment == "Options":
                r_asset_ideal = max(-1.0, 40.0 * r_ideal_trade)
                r_asset_delayed = max(-1.0, 40.0 * r_delayed_trade)
            else:
                r_asset_ideal = r_ideal_trade
                r_asset_delayed = r_delayed_trade

            pnl_ideal = r_asset_ideal * 100000.0
            pnl_delayed = r_asset_delayed * 100000.0
            pnl_reduction = pnl_ideal - pnl_delayed

            analysis_results.append(
                {
                    "Date": dt,
                    "Instrument": name,
                    "Signal": sig,
                    "Confidence": conf,
                    "Segment": segment,
                    "S_Open": s_open,
                    "S_Entry": s_entry,
                    "S_Close": s_close,
                    "Pre_Move_Index_%": r_pre * 100.0,
                    "Pre_Move_Trade_%": r_pre_trade * 100.0,
                    "Ideal_Trade_%": r_ideal_trade * 100.0,
                    "Delayed_Trade_%": r_delayed_trade * 100.0,
                    "Profit_Red_Trade_%": profit_reduction * 100.0,
                    "PnL_Ideal": pnl_ideal,
                    "PnL_Delayed": pnl_delayed,
                    "PnL_Reduction": pnl_reduction,
                }
            )

    df_res = pd.DataFrame(analysis_results)

    # Print results
    for inst in ["Nifty 50", "Bank Nifty", "NSE Midcap"]:
        df_inst = df_res[df_res["Instrument"] == inst]
        if df_inst.empty:
            continue

        print("\n" + "=" * 130)
        print(f" SLIPPAGE BREAKDOWN FOR {inst.upper()}")
        print("=" * 130)
        print(
            f"{'Date':^10} | {'Signal':^6} | {'S Open':^9} | {'S Entry':^9} | {'Pre-Move %':^10} | {'Ideal Tr%':^10} | {'Delayed Tr%':^12} | {'PnL Ideal':^11} | {'PnL Delayed':^11} | {'PnL Diff':^11} |"
        )
        print("-" * 130)
        for _, row in df_inst.iterrows():
            # Pre-move % shows how much the price moved before our entry (positive if in predicted direction)
            print(
                f"{row['Date']:^10} | {row['Signal']:^6} | {row['S_Open']:^9.2f} | {row['S_Entry']:^9.2f} | {row['Pre_Move_Trade_%']:^+10.2f}% | {row['Ideal_Trade_%']:^+10.2f}% | {row['Delayed_Trade_%']:^+12.2f}% | Rs.{row['PnL_Ideal']:^+10.2f} | Rs.{row['PnL_Delayed']:^+10.2f} | Rs.{row['PnL_Reduction']:^+10.2f} |"
            )
        print("-" * 130)

        avg_pre_move = df_inst["Pre_Move_Trade_%"].mean()
        tot_pnl_ideal = df_inst["PnL_Ideal"].sum()
        tot_pnl_delayed = df_inst["PnL_Delayed"].sum()
        tot_pnl_diff = tot_pnl_ideal - tot_pnl_delayed

        print(
            f"{'AVERAGE / TOTAL':^19} | {'':^6} | {'':^9} | {'':^9} | {avg_pre_move:^+10.2f}% | {'':^10} | {'':^12} | Rs.{tot_pnl_ideal:^+10.2f} | Rs.{tot_pnl_delayed:^+10.2f} | Rs.{tot_pnl_diff:^+10.2f} |"
        )
        print("=" * 130)

    # Summarize overall slippage factors
    print("\n" + "=" * 80)
    print(" OVERALL SLIPPAGE FACTORS (AVERAGE PRE-ENTRY MOVE IN PREDICTED DIRECTION)")
    print("=" * 80)
    summary_rows = []
    for inst in ["Nifty 50", "Bank Nifty", "NSE Midcap"]:
        df_inst = df_res[df_res["Instrument"] == inst]
        if not df_inst.empty:
            avg_pre_move = df_inst["Pre_Move_Trade_%"].mean()
            avg_abs_pre_move = df_inst["Pre_Move_Index_%"].abs().mean()
            summary_rows.append(
                {
                    "Instrument": inst,
                    "Avg Pre-Entry Move (Directional) %": avg_pre_move,
                    "Avg Pre-Entry Move (Absolute) %": avg_abs_pre_move,
                }
            )
    df_sum = pd.DataFrame(summary_rows)
    print(df_sum.to_string(index=False))
    print("=" * 80)

    # Save slippage report to CSV
    csv_out = "data/slippage_analysis_results.csv"
    df_res.to_csv(csv_out, index=False)
    print(f"\nSlippage report saved to {csv_out}")


if __name__ == "__main__":
    run_analysis()
