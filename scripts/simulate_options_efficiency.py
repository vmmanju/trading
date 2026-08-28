"""
Options Trend Prediction Engine - 30-Day Efficiency Simulation.
Runs backtests of Nifty 50, Bank Nifty, and Midcap Nifty predictions.
Applies:
- High, Medium-High, and Medium confidence: Option Trade (ATM intraday, 40x leverage, capped at -100% loss) and Futures Trade (unleveraged 1x and leveraged 10x)
- Low confidence: No trade
"""

import os
import sys
from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf

# Ensure project root is on path
_project_root = Path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


# Hardcoded Model Parameters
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


def run_simulation():
    print("=" * 100)
    print(" OPTIONS TREND PREDICTION ENGINE - 30-DAY BACKTEST EXPERIMENT")
    print("=" * 100)

    # 1. Fetch Indian Index baseline dates
    end_dt = datetime(2026, 6, 5)
    start_dt = end_dt - timedelta(
        days=365
    )  # Fetch 1 year of calendar history (~250 trading sessions)

    print(
        "Loading NSE 50, Midcap, and Bank Nifty historical data from local SQLite database (data/history/indices_history.db)..."
    )
    from services.indices_db import get_index_price_history

    n50_df = get_index_price_history(
        "^NSEI",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=1)).date().isoformat(),
    )
    if n50_df.empty:
        n50_df = yf.download(
            "^NSEI",
            start=start_dt.date().isoformat(),
            end=(end_dt + timedelta(days=1)).date().isoformat(),
            progress=False,
        )

    mid_df = get_index_price_history(
        "^NSEMDCP50",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=1)).date().isoformat(),
    )
    if mid_df.empty:
        mid_df = yf.download(
            "^NSEMDCP50",
            start=start_dt.date().isoformat(),
            end=(end_dt + timedelta(days=1)).date().isoformat(),
            progress=False,
        )


    bnk_df = get_index_price_history(
        "^NSEBANK",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=1)).date().isoformat(),
    )
    if bnk_df.empty:
        bnk_df = yf.download(
            "^NSEBANK",
            start=start_dt.date().isoformat(),
            end=(end_dt + timedelta(days=1)).date().isoformat(),
            progress=False,
        )

    # Flatten yfinance columns (multilevel index handler)
    for df in [n50_df, mid_df, bnk_df]:
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

    active_dates = [
        d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10] for d in n50_df.index
    ]
    display_dates = active_dates[2:]  # Reserve the first 2 dates to compute baseline changes/shifts

    print(
        f"Simulation Period: {display_dates[0]} to {display_dates[-1]} ({len(display_dates)} sessions)"
    )

    # Fetch global indicators
    print("Loading global macro indicators from local SQLite database...")
    nas_df = get_index_price_history(
        "^IXIC",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=2)).date().isoformat(),
    )
    yld_df = get_index_price_history(
        "^TNX",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=2)).date().isoformat(),
    )
    oil_df = get_index_price_history(
        "BZ=F",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=2)).date().isoformat(),
    )
    hsi_df = get_index_price_history(
        "^HSI",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=2)).date().isoformat(),
    )
    vix_df = get_index_price_history(
        "^INDIAVIX",
        start_date=start_dt.date().isoformat(),
        end_date=(end_dt + timedelta(days=2)).date().isoformat(),
    )

    for df in [nas_df, yld_df, oil_df, hsi_df, vix_df]:
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

    # Mock / historical FII data helper (standard ranges for clean simulation)
    # We populate with zero or small randomized values if fetcher fails, or mock it realistically
    fii_data = {}
    for dt in active_dates:
        fii_data[dt] = 0.0  # Default flat flow, or can fetch from API if reachable

    # Mock / historical Geopolitical Sentiment
    sent_data = {}
    for dt in active_dates:
        sent_data[dt] = 1.0  # Peaceful baseline

    def get_val(df, dt_str, field="Close"):
        try:
            target_dt = pd.to_datetime(dt_str)
            avail = df[df.index <= target_dt]
            if not avail.empty:
                col = field if field in avail.columns else field.lower()
                if col in avail.columns:
                    val = avail.iloc[-1][col]
                    if pd.notna(val):
                        return float(val)
        except Exception:
            pass
        return None

    def get_hsi_open(df, dt_str):
        try:
            target_dt = pd.to_datetime(dt_str)
            col = "Open" if "Open" in df.columns else "open"
            if target_dt in df.index:
                val = df.loc[target_dt][col]
                if pd.notna(val):
                    return float(val)
            avail = df[df.index <= target_dt]
            if not avail.empty:
                val = avail.iloc[-1][col]
                if pd.notna(val):
                    return float(val)
        except Exception:
            pass
        return None

    # Track results
    trade_log = []

    # Capital allocations
    options_fund = 50000.0
    futures_fund = 50000.0

    total_options_pl = 0.0
    total_futures_pl = 0.0
    total_futures_pl_leveraged = 0.0

    # Delayed entry (9:18-9:20 AM) allocations
    total_options_pl_delayed = 0.0
    total_futures_pl_delayed = 0.0
    total_futures_pl_leveraged_delayed = 0.0

    for idx, dt in enumerate(display_dates):
        all_idx = idx + 2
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

        sent = sent_data.get(dt, 1.0)
        prev_sent = sent_data.get(prev_dt, 1.0)
        sent_shift = sent - prev_sent

        fii = fii_data.get(dt, 0.0)
        prev_fii = fii_data.get(prev_dt, 0.0)
        fii_shift = fii - prev_fii

        # Get VIX value for the previous trading day
        vix_prev = get_val(vix_df, prev_dt, "Close")

        # Indian Index Values
        n50_op = get_val(n50_df, dt, "Open")
        n50_cl = get_val(n50_df, dt, "Close")
        n50_prev_cl = get_val(n50_df, prev_dt, "Close")
        n50_prev2_cl = get_val(n50_df, prev2_dt, "Close")
        n50_prev_change = (
            (n50_prev_cl - n50_prev2_cl) / n50_prev2_cl if n50_prev_cl and n50_prev2_cl else 0.0
        )

        mid_op = get_val(mid_df, dt, "Open")
        mid_cl = get_val(mid_df, dt, "Close")
        mid_prev_cl = get_val(mid_df, prev_dt, "Close")
        mid_prev2_cl = get_val(mid_df, prev2_dt, "Close")
        mid_prev_change = (
            (mid_prev_cl - mid_prev2_cl) / mid_prev2_cl if mid_prev_cl and mid_prev2_cl else 0.0
        )

        bnk_op = get_val(bnk_df, dt, "Open")
        bnk_cl = get_val(bnk_df, dt, "Close")
        bnk_prev_cl = get_val(bnk_df, prev_dt, "Close")
        bnk_prev2_cl = get_val(bnk_df, prev2_dt, "Close")
        bnk_prev_change = (
            (bnk_prev_cl - bnk_prev2_cl) / bnk_prev2_cl if bnk_prev_cl and bnk_prev2_cl else 0.0
        )

        # Support/Resistance overlay calculation for Nifty 50
        call_mul, put_mul = 1.0, 1.0
        try:
            y_high = get_val(n50_df, prev_dt, "High")
            y_low = get_val(n50_df, prev_dt, "Low")
            y_close = get_val(n50_df, prev_dt, "Close")
            p_pivot = (y_high + y_low + y_close) / 3.0
            s1_support = (2.0 * p_pivot) - y_high
            r1_resistance = (2.0 * p_pivot) - y_low
            range_width = r1_resistance - s1_support
            if range_width > 0 and n50_op:
                pos = (n50_op - s1_support) / range_width
                pos_clamped = max(0.0, min(1.0, pos))
                call_mul = pos_clamped
                put_mul = 1.0 - pos_clamped
        except Exception:
            pass

        # Shift dictionaries
        shifts = {
            "NASDAQ Overnight": nas_shift,
            "US Bond Yields": yield_shift,
            "Crude Oil Price": oil_shift,
            "Hang Seng Overnight": hsi_shift,
            "Iran War Sentiment": sent_shift,
            "Prev Close Change": n50_prev_change,
            "FII Net Daily Change": fii_shift,
        }

        # --- 1. Predict Nifty 50 ---
        n50_call = sum(
            params["call_w"]
            * compute_score(shifts[f], params["range"][0], params["range"][1], True)
            * call_mul
            for f, params in NSE50_PARAMS.items()
        )
        n50_put = sum(
            params["put_w"]
            * compute_score(shifts[f], params["range"][0], params["range"][1], False)
            * put_mul
            for f, params in NSE50_PARAMS.items()
        )
        n50_diff = abs(n50_call - n50_put)
        n50_sig = "CALL" if n50_call > n50_put else ("PUT" if n50_put > n50_call else "UNDECIDED")
        from services.confidence_classifier import classify_empirical_confidence

        n50_conf, _ = classify_empirical_confidence("Nifty 50", n50_sig, n50_call - n50_put)

        # --- 2. Predict Midcap ---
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
        mid_diff = abs(mid_call - mid_put)
        mid_sig = "CALL" if mid_call > mid_put else ("PUT" if mid_put > mid_call else "UNDECIDED")
        mid_conf, _ = classify_empirical_confidence("Nifty Midcap 50", mid_sig, mid_call - mid_put)

        # --- 3. Predict Bank Nifty ---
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
        bnk_diff = abs(bnk_call - bnk_put)
        bnk_sig = "CALL" if bnk_call > bnk_put else ("PUT" if bnk_put > bnk_call else "UNDECIDED")
        bnk_conf, _ = classify_empirical_confidence("Bank Nifty", bnk_sig, bnk_call - bnk_put)

        indices_data = [
            {"name": "Nifty 50", "sig": n50_sig, "conf": n50_conf, "open": n50_op, "close": n50_cl},
            {
                "name": "NSE Midcap",
                "sig": mid_sig,
                "conf": mid_conf,
                "open": mid_op,
                "close": mid_cl,
            },
            {
                "name": "Bank Nifty",
                "sig": bnk_sig,
                "conf": bnk_conf,
                "open": bnk_op,
                "close": bnk_cl,
            },
        ]

        # Check if all three predictions are HIGH today
        all_three_high = n50_conf == "HIGH" and bnk_conf == "HIGH" and mid_conf == "HIGH"

        for idx_info in indices_data:
            name = idx_info["name"]
            sig = idx_info["sig"]
            conf = idx_info["conf"]
            op = idx_info["open"]
            cl = idx_info["close"]

            if sig == "UNDECIDED" or not op or not cl:
                continue

            # Intraday Index Return
            r_index = (cl - op) / op
            trade_dir = 1 if sig == "CALL" else -1
            r_trade = trade_dir * r_index

            # Determine active segments to trade
            segments_to_trade = []
            should_trade = (conf in ["HIGH", "MEDIUM"]) or all_three_high
            if should_trade:
                segments_to_trade = ["Options", "Futures"]

            if not segments_to_trade:
                continue

            # VIX Regime Filter for Midcap Nifty (Condition 2) - High Confidence Only
            vix_filtered = False
            if name == "NSE Midcap" and conf == "HIGH" and vix_prev is not None:
                if sig == "PUT" and vix_prev > 16.0 or sig == "CALL" and vix_prev < 16.0:
                    vix_filtered = True

            if vix_filtered:
                for seg in segments_to_trade:
                    trade_log.append(
                        {
                            "Date": dt,
                            "Instrument": name,
                            "Signal": sig,
                            "Confidence": conf,
                            "Segment": seg + " (VIX FILTERED)",
                            "Index_Open": op,
                            "Index_Close": cl,
                            "Index_Return": r_index,
                            "Trade_Return_Ideal": 0.0,
                            "P/L_Ideal": 0.0,
                            "Trade_Return_Delayed": 0.0,
                            "P/L_Delayed": 0.0,
                        }
                    )
                continue

            # Slippage / delayed entry adjustments (calculated directional pre-entry moves)
            # Nifty 50: +0.003%, Bank Nifty: -0.02%, Midcap Nifty: +0.15% (updated for Nifty Midcap Select Index)
            slippage = (
                0.00003 if name == "Nifty 50" else (-0.00022 if name == "Bank Nifty" else 0.00148)
            )
            r_trade_delayed = r_trade - slippage

            for segment in segments_to_trade:
                day_pl = 0.0
                r_asset = 0.0
                day_pl_delayed = 0.0
                r_asset_delayed = 0.0

                if segment == "Options":
                    # ATM Intraday Option Return Model: ~40x leverage, capped at -100% loss
                    r_asset = max(-1.0, 40.0 * r_trade)
                    day_pl = r_asset * options_fund
                    total_options_pl += day_pl

                    # Delayed Option Return (with 0.48% round-trip transaction costs factored in from broker report)
                    r_asset_delayed = max(-1.0, 40.0 * r_trade_delayed - 0.0048)
                    day_pl_delayed = r_asset_delayed * options_fund
                    total_options_pl_delayed += day_pl_delayed
                else:
                    # Futures: Unleveraged 1x return
                    r_asset = r_trade
                    day_pl = r_asset * futures_fund
                    total_futures_pl += day_pl

                    # Delayed Futures Return
                    r_asset_delayed = r_trade_delayed
                    day_pl_delayed = r_asset_delayed * futures_fund
                    total_futures_pl_delayed += day_pl_delayed

                    # Leveraged Futures (10x return based on 10% margin)
                    total_futures_pl_leveraged += (r_trade * 10.0) * futures_fund
                    total_futures_pl_leveraged_delayed += (r_trade_delayed * 10.0) * futures_fund

                trade_log.append(
                    {
                        "Date": dt,
                        "Instrument": name,
                        "Signal": sig,
                        "Confidence": conf,
                        "Segment": segment,
                        "Index_Open": op,
                        "Index_Close": cl,
                        "Index_Return": r_index,
                        "Trade_Return_Ideal": r_asset,
                        "P/L_Ideal": day_pl,
                        "Trade_Return_Delayed": r_asset_delayed,
                        "P/L_Delayed": day_pl_delayed,
                    }
                )

    df_results = pd.DataFrame(trade_log)

    # Save full results to CSV
    csv_out_path = os.path.join(_project_root, "data", "backtest_simulation_results.csv")
    df_results.to_csv(csv_out_path, index=False)
    print(f"\nFull daily trade log successfully saved to: {csv_out_path}")

    # Display summary tables (Abbreviated)
    print("\n" + "=" * 120)
    print(
        f" DETAILED TRADES LOG (Showing first 10 and last 10 out of {len(df_results)} total trade evaluations)"
    )
    print("=" * 120)

    if not df_results.empty:
        df_abbrev = pd.concat([df_results.head(10), df_results.tail(10)])
        print(
            df_abbrev.to_string(
                index=False,
                columns=[
                    "Date",
                    "Instrument",
                    "Signal",
                    "Confidence",
                    "Segment",
                    "Index_Open",
                    "Index_Close",
                    "P/L_Ideal",
                    "P/L_Delayed",
                ],
                formatters={
                    "Index_Open": lambda x: f"{x:,.2f}" if pd.notna(x) else "N/A",
                    "Index_Close": lambda x: f"{x:,.2f}" if pd.notna(x) else "N/A",
                    "P/L_Ideal": lambda x: f"Rs. {x:+,.2f}" if pd.notna(x) else "N/A",
                    "P/L_Delayed": lambda x: f"Rs. {x:+,.2f}" if pd.notna(x) else "N/A",
                },
            )
        )
    else:
        print("No trades generated.")
    print("=" * 120)

    # Calculate performance metrics
    options_trades = df_results[df_results["Segment"] == "Options"]
    futures_trades = df_results[df_results["Segment"] == "Futures"]

    opt_win_ideal = (
        len(options_trades[options_trades["P/L_Ideal"] > 0]) if len(options_trades) > 0 else 0
    )
    opt_win_delayed = (
        len(options_trades[options_trades["P/L_Delayed"] > 0]) if len(options_trades) > 0 else 0
    )

    fut_win_ideal = (
        len(futures_trades[futures_trades["P/L_Ideal"] > 0]) if len(futures_trades) > 0 else 0
    )
    fut_win_delayed = (
        len(futures_trades[futures_trades["P/L_Delayed"] > 0]) if len(futures_trades) > 0 else 0
    )

    print("\n" + "=" * 100)
    print(" FINAL SIMULATION STANDINGS (IDEAL 9:15 AM OPEN VS DELAYED 9:18-9:20 AM ENTRY)")
    print("=" * 100)
    print(f"Initial Fund Allocation per Segment: Rs. {options_fund:,.2f}")
    print("\n[Options Segment (Medium Confidence & Three-High Days)]")
    print(f"  - Total Trades Executed:  {len(options_trades)}")
    print(
        f"  - Win Rate (Ideal):       {opt_win_ideal} / {len(options_trades)} ({opt_win_ideal/len(options_trades):.1%} win rate)"
    )
    print(
        f"  - Win Rate (Delayed):     {opt_win_delayed} / {len(options_trades)} ({opt_win_delayed/len(options_trades):.1%} win rate)"
    )
    print(
        f"  - Cumulative Net P/L (Ideal 9:15 AM):   Rs. {total_options_pl:+,.2f} ({total_options_pl/options_fund:+.2%})"
    )
    print(
        f"  - Cumulative Net P/L (Delayed 9:20 AM): Rs. {total_options_pl_delayed:+,.2f} ({total_options_pl_delayed/options_fund:+.2%})"
    )

    print("\n[Futures Segment (Medium Confidence & Three-High Days)]")
    print(f"  - Total Trades Executed:  {len(futures_trades)}")
    print(
        f"  - Win Rate (Ideal):       {fut_win_ideal} / {len(futures_trades)} ({fut_win_ideal/len(futures_trades):.1%} win rate)"
    )
    print(
        f"  - Win Rate (Delayed):     {fut_win_delayed} / {len(futures_trades)} ({fut_win_delayed/len(futures_trades):.1%} win rate)"
    )
    print(
        f"  - Cumulative Net P/L (Unleveraged 1x - Ideal):   Rs. {total_futures_pl:+,.2f} ({total_futures_pl/futures_fund:+.2%})"
    )
    print(
        f"  - Cumulative Net P/L (Unleveraged 1x - Delayed): Rs. {total_futures_pl_delayed:+,.2f} ({total_futures_pl_delayed/futures_fund:+.2%})"
    )
    print(
        f"  - Cumulative Net P/L (Leveraged 10x - Ideal):    Rs. {total_futures_pl_leveraged:+,.2f} ({total_futures_pl_leveraged/futures_fund:+.2%})"
    )
    print(
        f"  - Cumulative Net P/L (Leveraged 10x - Delayed):  Rs. {total_futures_pl_leveraged_delayed:+,.2f} ({total_futures_pl_leveraged_delayed/futures_fund:+.2%})"
    )
    print("=" * 100)


if __name__ == "__main__":
    run_simulation()
