"""
Trade Recommendation Engine (Non-Executing Advisory System)

Synthesizes:
1. Normalized Gap Size & Market Regime Classification (<25% Chop, 25-75% Standard, >75% Clean Trend)
2. Dual-Model Agreement & The Exhaustion Trap Playbook
3. Intraday Timing Windows (09:15 Pre-Market/Open, 09:30 Morning Reversal, 12:45 Midcap Afternoon Squeeze)

Dispatches structured recommendations to WhatsApp via chADi gateway for manual execution.
"""

import os
import sys
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

IST = ZoneInfo("Asia/Kolkata")

from services.notifier import send_whatsapp_message

INDEX_TICKER_MAP = {
    "Nifty 50": "^NSEI",
    "Bank Nifty": "^NSEBANK",
    "NSE Midcap": "NIFTY_MID_SELECT.NS",
    "SENSEX": "^BSESN",
    "Finnifty": "NIFTY_FIN_SERVICE.NS",
}


def flatten_yf_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Flattens MultiIndex columns returned by modern yfinance."""
    if df is None or df.empty:
        return df
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.columns = [str(c).title() for c in df.columns]
    return df


def fetch_index_ohlc_context(ticker: str, as_of_date: str | None = None) -> dict[str, float | None]:
    """
    Fetches latest historical OHLC and intraday prices for an index ticker.
    Returns prev_close, prev_high, prev_low, prev_atr, open_price, current_price, day_high, day_low.
    """
    try:
        data = yf.download(
            ticker,
            period="5d",
            interval="1d",
            progress=False,
            auto_adjust=False,
        )
        data = flatten_yf_columns(data)

        # If as_of_date specified, filter up to that date
        if as_of_date and not data.empty:
            as_of_dt = pd.to_datetime(as_of_date)
            data = data[data.index <= as_of_dt]

        if data.empty:
            return {}

        n_rows = len(data)
        if n_rows >= 2:
            prev_row = data.iloc[-2]
            today_row = data.iloc[-1]
            prev_close = float(prev_row["Close"])
            prev_high = float(prev_row["High"])
            prev_low = float(prev_row["Low"])
            prev_atr = max(prev_high - prev_low, 1.0)
            today_open = float(today_row["Open"]) if pd.notna(today_row.get("Open")) else prev_close
            today_high = float(today_row["High"]) if pd.notna(today_row.get("High")) else today_open
            today_low = float(today_row["Low"]) if pd.notna(today_row.get("Low")) else today_open
            current_price = float(today_row["Close"]) if pd.notna(today_row.get("Close")) else today_open
        elif n_rows == 1:
            row = data.iloc[0]
            today_open = float(row.get("Open")) if pd.notna(row.get("Open")) else float(row["Close"])
            today_high = float(row.get("High")) if pd.notna(row.get("High")) else today_open
            today_low = float(row.get("Low")) if pd.notna(row.get("Low")) else today_open
            current_price = float(row.get("Close")) if pd.notna(row.get("Close")) else today_open
            prev_close = today_open
            prev_high = today_high
            prev_low = today_low
            prev_atr = max(today_high - today_low, 1.0)
        else:
            return {}


        price_0930 = today_open
        try:
            data_15m = yf.download(ticker, period="2d", interval="15m", progress=False, auto_adjust=False)
            data_15m = flatten_yf_columns(data_15m)
            if as_of_date and not data_15m.empty:
                as_of_dt = pd.to_datetime(as_of_date).date()
                data_15m = data_15m[data_15m.index.date <= as_of_dt]
            if not data_15m.empty:
                # Get the current day's data
                curr_date = data_15m.index[-1].date()
                curr_day_data = data_15m[data_15m.index.date == curr_date]
                if len(curr_day_data) > 1:
                    price_0930 = float(curr_day_data.iloc[1]["Close"])
                elif len(curr_day_data) > 0:
                    price_0930 = float(curr_day_data.iloc[0]["Close"])
        except Exception as e:
            pass

        return {
            "prev_close": prev_close,
            "prev_high": prev_high,
            "prev_low": prev_low,
            "prev_atr": prev_atr,
            "today_open": today_open,
            "today_high": today_high,
            "today_low": today_low,
            "current_price": current_price,
            "price_0930": price_0930,
        }
    except Exception as e:
        print(f"[WARN] Error fetching OHLC context for {ticker}: {e}")
        return {}


def classify_gap_regime(today_open: float, prev_close: float, prev_atr: float) -> dict[str, Any]:
    """
    Computes Normalized Gap Size and classifies into Market Regime.
    Gap % = ((Open - Prev_Close) / Prev_ATR) * 100
    """
    if prev_atr <= 0:
        prev_atr = 1.0
    gap_val = today_open - prev_close
    gap_pct = (gap_val / prev_atr) * 100.0
    abs_gap = abs(gap_pct)

    if abs_gap > 75.0:
        regime = "Clean Trend Regime (Large/Extreme Gap)"
        regime_code = "CLEAN_TREND"
        regime_desc = f"Extreme gap ({gap_pct:+.1f}% of ATR). High probability (>80%) of trend persistence without mean-reversion."
    elif abs_gap >= 25.0:
        regime = "Standard Regime (Normal Gap)"
        regime_code = "STANDARD"
        regime_desc = f"Normal gap ({gap_pct:+.1f}% of ATR). Balanced 50/50 continuation vs pullback setup."
    else:
        regime = "Chop Regime (Micro Gap)"
        regime_code = "CHOP"
        regime_desc = f"Micro gap ({gap_pct:+.1f}% of ATR). High probability (~85%) of mean-reversion whipsaw crossing prev close."

    return {
        "gap_val": round(gap_val, 2),
        "gap_pct": round(gap_pct, 2),
        "abs_gap_pct": round(abs_gap, 2),
        "regime": regime,
        "regime_code": regime_code,
        "regime_desc": regime_desc,
        "gap_direction": "UP" if gap_val >= 0 else "DOWN",
    }


def fetch_model_signals(date_str: str | None = None) -> dict[str, dict[str, Any]]:
    """
    Fetches directional signals from:
    1. Mathematical Baseline (from options_predictions table in DB)
    2. ML / Bayesian Same-Day Model (for dual-model agreement on Nifty 50)
    """
    if not date_str:
        date_str = datetime.now(IST).strftime("%Y-%m-%d")

    signals = {}
    db_math_signals = {}

    try:
        from app.database import get_db_context
        from sqlalchemy import text
        import json

        with get_db_context() as db:
            row = db.execute(
                text("SELECT nse50_json, banknifty_json, midcap_json, sensex_json, finnifty_json FROM options_predictions WHERE predicted_date = :d ORDER BY created_at DESC LIMIT 1"),
                {"d": date_str}
            ).first()
            if row:
                mapping = {
                    "Nifty 50": row[0],
                    "Bank Nifty": row[1],
                    "NSE Midcap": row[2],
                    "SENSEX": row[3],
                    "Finnifty": row[4],
                }
                for k, v in mapping.items():
                    if v:
                        d = json.loads(v) if isinstance(v, str) else v
                        sig = str(d.get("signal", "")).upper()
                        if "CALL" in sig:
                            db_math_signals[k] = "CALL"
                        elif "PUT" in sig:
                            db_math_signals[k] = "PUT"
                        else:
                            db_math_signals[k] = "NO TRADE"
    except Exception as e_db:
        print(f"[WARN] Failed to load mathematical model signals from DB: {e_db}")

    try:
        from services.same_day_options_predictor.inference import predict_same_day
        ml_res = predict_same_day(as_of_date=date_str, use_cache=True)
        ml_preds = ml_res.get("predictions", {}) if ml_res else {}
    except Exception as e_ml:
        print(f"[WARN] Failed to fetch same-day ML predictions: {e_ml}")
        ml_preds = {}

    ml_name_map = {
        "Nifty 50": "Nifty 50",
        "Bank Nifty": "Bank Nifty",
        "NSE Midcap": "Nifty Midcap 50",
        "SENSEX": "SENSEX",
    }

    for idx_name in ["Nifty 50", "Bank Nifty", "NSE Midcap", "SENSEX", "Finnifty"]:
        ml_key = ml_name_map.get(idx_name, idx_name)
        ml_item = ml_preds.get(ml_key, {}) or ml_preds.get(idx_name, {})
        ml_dir = ml_item.get("direction", "UNDECIDED")
        ml_conf = ml_item.get("final_confidence", 0.50)
        math_dir = db_math_signals.get(idx_name) or ml_item.get("baseline_direction", "UNDECIDED")

        is_n50 = idx_name == "Nifty 50"
        signals[idx_name] = {
            "ml_direction": ml_dir,
            "ml_confidence": ml_conf,
            "math_direction": math_dir,
            "model_agreement": (math_dir == ml_dir) if (is_n50 and math_dir in ["CALL", "PUT"] and ml_dir in ["CALL", "PUT"]) else True,
        }

    return signals


def evaluate_0915_checkpoint(date_str: str | None = None) -> dict[str, Any]:
    """
    Evaluates 09:15 / 09:16 AM Pre-Market & Opening Setup Checkpoint.
    Classifies gap regimes, model agreement, and flags Exhaustion Traps vs Clean Trends.
    """
    signals = fetch_model_signals(date_str=date_str)
    index_evals = {}

    for idx_name, ticker in INDEX_TICKER_MAP.items():
        ctx = fetch_index_ohlc_context(ticker, as_of_date=date_str)

        if not ctx:
            continue

        gap_info = classify_gap_regime(
            today_open=ctx["today_open"],
            prev_close=ctx["prev_close"],
            prev_atr=ctx["prev_atr"],
        )

        model_info = signals.get(idx_name, {})
        math_dir = model_info.get("math_direction", "UNDECIDED")
        ml_dir = model_info.get("ml_direction", "UNDECIDED")
        ml_conf = model_info.get("ml_confidence", 0.50)

        # Trap & Playbook logic
        trap_flag = None
        recommendation = ""
        action_tag = "WAIT"

        if math_dir == "PUT" and ml_dir == "PUT" and gap_info["gap_direction"] == "DOWN":
            trap_flag = "BEARISH_EXHAUSTION_TRAP"
            action_tag = "DO NOT SHORT"
            if idx_name in ["Nifty 50", "Bank Nifty"]:
                recommendation = "⚠️ EXHAUSTION TRAP: Severe gap down triggers model consensus. ~70% panic bottom reversal probability. DO NOT SHORT. Await 09:30 confirmation to BUY CALL if price crosses above yesterday's close."
            elif idx_name == "NSE Midcap":
                recommendation = "⚠️ MIDCAP PANIC BOTTOM: Severe gap down. DO NOT SHORT. Ignore morning chops and prepare for the 12:45-14:30 PM Afternoon Squeeze (BUY CALL)."
            else:
                recommendation = "⚠️ BEARISH EXHAUSTION: Model agreement on gap down. Reversal risk high. Avoid chasing puts."
        elif math_dir == "CALL" and ml_dir == "CALL" and gap_info["gap_direction"] == "UP":
            trap_flag = "BULLISH_EXHAUSTION_TRAP"
            action_tag = "CAUTION"
            recommendation = "⚠️ BULLISH EXHAUSTION: Gap up open rejection risk. High probability of morning fade. Await 09:30 confirmation."
        elif gap_info["regime_code"] == "CLEAN_TREND" and ml_conf >= 0.55:
            action_tag = "PREPARE TREND"
            recommendation = f"🚀 CLEAN TREND CONTINUATION: Extreme gap ({gap_info['gap_pct']:+.1f}%) with strong ML momentum ({ml_conf*100:.1f}%). Prepare to trade {gap_info['gap_direction']} with the trend."
        elif gap_info["regime_code"] == "CHOP":
            action_tag = "PREPARE FADE"
            recommendation = f"🔄 CHOP REGIME: Micro gap ({gap_info['gap_pct']:+.1f}% of ATR). High mean-reversion risk (~85%). Prepare to fade 09:15-09:30 move back toward prev close ({ctx['prev_close']:.2f})."
        else:
            action_tag = "STANDARD SETUP"
            recommendation = f"⚖️ STANDARD REGIME: Balanced {gap_info['gap_direction']} gap ({gap_info['gap_pct']:+.1f}%). Await 09:30 breakout validation."

        index_evals[idx_name] = {
            "index_name": idx_name,
            "prev_close": ctx["prev_close"],
            "today_open": ctx["today_open"],
            "prev_atr": ctx["prev_atr"],
            "gap_info": gap_info,
            "model_info": model_info,
            "trap_flag": trap_flag,
            "action_tag": action_tag,
            "recommendation": recommendation,
        }

    return {
        "time_window": "0915",
        "time_label": "09:15 AM - 09:16 AM IST (Opening Context & Regime Setup)",
        "evaluated_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"),
        "date_str": date_str or datetime.now(IST).strftime("%Y-%m-%d"),
        "indices": index_evals,
    }


def evaluate_0930_checkpoint(date_str: str | None = None) -> dict[str, Any]:
    """
    Evaluates 09:30 AM Morning Reversal & Chop Playbook Checkpoint.
    Inspects 15-minute price action, tests exhaustion reversals, and triggers chop fades.
    """
    # 1. First get opening baseline context
    open_eval = evaluate_0915_checkpoint(date_str=date_str)
    index_evals = {}

    for idx_name, ticker in INDEX_TICKER_MAP.items():
        ctx = fetch_index_ohlc_context(ticker, as_of_date=date_str)

        if not ctx:
            continue

        base_info = open_eval.get("indices", {}).get(idx_name, {})
        gap_info = base_info.get("gap_info", {})
        trap_flag = base_info.get("trap_flag")

        prev_close = ctx["prev_close"]
        today_open = ctx["today_open"]
        current_price = ctx["current_price"]
        day_high = ctx["today_high"]
        day_low = ctx["today_low"]

        action_tag = "HOLD / WAIT"
        recommendation = ""
        actionable = False

        # Playbook 1: Exhaustion Trap Morning Reversal (Nifty 50 / Bank Nifty)
        if trap_flag == "BEARISH_EXHAUSTION_TRAP" and idx_name in ["Nifty 50", "Bank Nifty"]:
            if current_price >= prev_close:
                action_tag = "ACTIONABLE BUY CALL"
                actionable = True
                recommendation = f"🟢 ACTIONABLE: BUY CALL (Morning Reversal). {idx_name} panic bottom confirmed! Price ({current_price:.2f}) crossed back above yesterday's close ({prev_close:.2f}). Execute Call entry manually."
            else:
                action_tag = "REVERSAL PENDING"
                recommendation = f"⏳ REVERSAL PENDING: {idx_name} established low ({day_low:.2f}) but current price ({current_price:.2f}) is still below yesterday close ({prev_close:.2f}). Await breach of {prev_close:.2f} before buying Call."

        # Playbook 2: Chop Fade (Micro Gap < 25%)
        elif gap_info.get("regime_code") == "CHOP":
            if current_price > today_open:
                action_tag = "ACTIONABLE BUY PUT"
                actionable = True
                recommendation = f"🔴 ACTIONABLE: BUY PUT (Chop Fade). {idx_name} pushed up from micro gap open ({today_open:.2f} -> {current_price:.2f}). Fade morning rally targeting mean-reversion to yesterday's close ({prev_close:.2f})."
            elif current_price < today_open:
                action_tag = "ACTIONABLE BUY CALL"
                actionable = True
                recommendation = f"🟢 ACTIONABLE: BUY CALL (Chop Fade). {idx_name} pushed down from micro gap open ({today_open:.2f} -> {current_price:.2f}). Fade morning dip targeting mean-reversion to yesterday's close ({prev_close:.2f})."
            else:
                action_tag = "CHOP BALANCED"
                recommendation = f"🔄 CHOP FLAT: {idx_name} hovering near open ({today_open:.2f}). Stay flat."

        # Playbook 3: Clean Trend Continuation (>75% Gap)
        elif gap_info.get("regime_code") == "CLEAN_TREND":
            gap_dir = gap_info.get("gap_direction", "UP")
            if gap_dir == "UP" and current_price >= today_open:
                action_tag = "ACTIONABLE BUY CALL"
                actionable = True
                recommendation = f"🚀 ACTIONABLE: BUY CALL / HOLD TREND. {idx_name} extreme gap-up momentum sustained above open ({today_open:.2f}). Clean trend continuation active."
            elif gap_dir == "DOWN" and current_price <= today_open:
                action_tag = "ACTIONABLE BUY PUT"
                actionable = True
                recommendation = f"🚀 ACTIONABLE: BUY PUT / HOLD TREND. {idx_name} extreme gap-down momentum sustained below open ({today_open:.2f}). Clean trend continuation active."
            else:
                action_tag = "PULLBACK WATCH"
                recommendation = f"⚡ TREND PULLBACK: {idx_name} pulling back from extreme gap open ({today_open:.2f}). Maintain trailing stop."

        else:
            # Standard regime 15m resolution
            if current_price > prev_close:
                recommendation = f"📈 STANDARD BULLISH: Price ({current_price:.2f}) holding above yesterday close ({prev_close:.2f})."
            else:
                recommendation = f"📉 STANDARD BEARISH: Price ({current_price:.2f}) trading below yesterday close ({prev_close:.2f})."

        index_evals[idx_name] = {
            "index_name": idx_name,
            "prev_close": prev_close,
            "today_open": today_open,
            "current_price": current_price,
            "day_high": day_high,
            "day_low": day_low,
            "gap_info": gap_info,
            "trap_flag": trap_flag,
            "action_tag": action_tag,
            "actionable": actionable,
            "recommendation": recommendation,
        }

    return {
        "time_window": "0930",
        "time_label": "09:30 AM IST (15-Minute Reversal & Chop Playbook Check)",
        "evaluated_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"),
        "date_str": date_str or datetime.now(IST).strftime("%Y-%m-%d"),
        "indices": index_evals,
    }


def evaluate_1245_checkpoint(date_str: str | None = None) -> dict[str, Any]:
    """
    Evaluates 12:45 PM IST Midcap Afternoon Squeeze & Midday Trend Health Checkpoint.
    Checks if Nifty Midcap 50 consolidated morning down-move to trigger the Afternoon Squeeze Playbook.
    """
    open_eval = evaluate_0915_checkpoint(date_str=date_str)
    index_evals = {}

    for idx_name, ticker in INDEX_TICKER_MAP.items():
        ctx = fetch_index_ohlc_context(ticker, as_of_date=date_str)

        if not ctx:
            continue

        base_info = open_eval.get("indices", {}).get(idx_name, {})
        gap_info = base_info.get("gap_info", {})
        prev_close = ctx["prev_close"]
        today_open = ctx["today_open"]
        current_price = ctx["current_price"]
        price_0930 = ctx.get("price_0930", today_open)
        day_high = ctx["today_high"]
        day_low = ctx["today_low"]

        action_tag = "MIDDAY AUDIT"
        recommendation = ""
        actionable = False

        if idx_name == "NSE Midcap":
            # Midcap Afternoon Squeeze Check (Condition C: Below Prev Close AND Below 09:30 AM)
            gap_dir = gap_info.get("gap_direction", "FLAT")
            is_down_from_prev = gap_dir == "DOWN" or current_price < prev_close
            is_down_from_0930 = current_price < price_0930
            
            if is_down_from_prev and is_down_from_0930:
                if current_price > day_low:
                    action_tag = "ACTIONABLE BUY CALL"
                    actionable = True
                    recommendation = f"🟢 ACTIONABLE: BUY CALL (Midcap Afternoon Squeeze). Midcap 50 is below both Prev Close and 09:30 AM open, but bounced off low ({day_low:.2f}). Prime 12:45 PM - 14:30 PM squeeze window is active!"
                else:
                    action_tag = "WATCHING"
                    recommendation = f"⏳ MIDCAP AT LOWS: Midcap ({current_price:.2f}) sitting on lows ({day_low:.2f}). Await 15m bullish tick before entering afternoon squeeze."
            else:
                recommendation = f"📈 MIDCAP STRONG/CHOP: Not meeting dual exhaustion criteria (Price: {current_price:.2f}, 09:30: {price_0930:.2f}). Maintain trailing stops."
        else:
            # Other indices midday status
            if current_price > prev_close:
                recommendation = f"📈 TREND BULLISH: {idx_name} holding green ({current_price:.2f} > {prev_close:.2f}). Hold profitable longs / trail stops."
            else:
                recommendation = f"📉 TREND BEARISH: {idx_name} trading red ({current_price:.2f} < {prev_close:.2f}). Hold profitable shorts / trail stops."

        index_evals[idx_name] = {
            "index_name": idx_name,
            "prev_close": prev_close,
            "today_open": today_open,
            "current_price": current_price,
            "day_high": day_high,
            "day_low": day_low,
            "action_tag": action_tag,
            "actionable": actionable,
            "recommendation": recommendation,
        }

    return {
        "time_window": "1245",
        "time_label": "12:45 PM IST (Midcap Afternoon Squeeze & Midday Health Check)",
        "evaluated_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"),
        "date_str": date_str or datetime.now(IST).strftime("%Y-%m-%d"),
        "indices": index_evals,
    }


def evaluate_market_checkpoint(time_window: str, date_str: str | None = None) -> dict[str, Any]:
    """Top-level evaluator routing to 0915, 0930, or 1245 checkpoints."""
    tw = str(time_window).strip().lower().replace(":", "")
    if tw in ["0915", "915", "0916", "916"]:
        return evaluate_0915_checkpoint(date_str=date_str)
    elif tw in ["0930", "930"]:
        return evaluate_0930_checkpoint(date_str=date_str)
    elif tw in ["1245"]:
        return evaluate_1245_checkpoint(date_str=date_str)
    else:
        raise ValueError(f"Unknown time_window '{time_window}'. Supported: '0915', '0930', '1245'.")


def format_recommendation_whatsapp(eval_result: dict[str, Any]) -> str:
    """Formats a clean WhatsApp markdown message payload for chADi gateway."""
    time_label = eval_result.get("time_label", "Intraday Checkpoint")
    date_str = eval_result.get("date_str", datetime.today().strftime("%Y-%m-%d"))
    indices = eval_result.get("indices", {})

    lines = [
        "💡 *INDEX OPTIONS TRADE RECOMMENDATION ENGINE*",
        f"📅 *Date:* {date_str} | ⏰ *{time_label}*",
        "⚡ *Execution:* Manual Execution Advisory\n",
        "----------------------------------------",
    ]

    actionable_count = 0

    for idx_name in ["Nifty 50", "Bank Nifty", "NSE Midcap", "SENSEX", "Finnifty"]:
        if idx_name not in indices:
            continue
        info = indices[idx_name]
        tag = info.get("action_tag", "INFO")
        rec = info.get("recommendation", "")
        cur = info.get("current_price") or info.get("today_open", 0.0)
        p_close = info.get("prev_close", 0.0)

        if "ACTIONABLE" in tag:
            actionable_count += 1
            tag_emoji = "🎯 *" + tag + "*"
        elif "DO NOT SHORT" in tag or "EXHAUSTION" in tag:
            tag_emoji = "⚠️ *" + tag + "*"
        else:
            tag_emoji = "📊 *" + tag + "*"

        lines.append(f"🔹 *{idx_name.upper()}*")
        lines.append(f"   • Price: {cur:.2f} | Prev Close: {p_close:.2f}")
        lines.append(f"   • Status: {tag_emoji}")
        lines.append(f"   • Plan: {rec}\n")

    lines.append("----------------------------------------")
    if actionable_count > 0:
        lines.append(f"🔔 *Action Summary:* {actionable_count} actionable setup(s) identified for manual entry!")
    else:
        lines.append("🔒 *Action Summary:* No immediate breakout/reversal triggers. Follow trailing rules.")

    lines.append("\n_Dispatched via chADi Gateway • Non-executing Recommendation Engine v1_")
    return "\n".join(lines)


def run_and_notify_recommendation(time_window: str, date_str: str | None = None, send_notify: bool = True) -> dict[str, Any]:
    """Runs recommendation evaluation for time window, formats WhatsApp message, and dispatches via chADi."""
    res = evaluate_market_checkpoint(time_window=time_window, date_str=date_str)
    msg = format_recommendation_whatsapp(res)
    res["whatsapp_payload"] = msg

    # Save to history CSV
    out_dir = os.path.join(_project_root, "data")
    os.makedirs(out_dir, exist_ok=True)
    history_csv = os.path.join(out_dir, "trade_recommendations_history.csv")

    records = []
    for idx_name, info in res.get("indices", {}).items():
        records.append({
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "date": res["date_str"],
            "time_window": res["time_window"],
            "index_name": idx_name,
            "action_tag": info.get("action_tag"),
            "recommendation": info.get("recommendation"),
            "current_price": info.get("current_price"),
            "prev_close": info.get("prev_close"),
            "today_open": info.get("today_open"),
        })

    if records:
        df_new = pd.DataFrame(records)
        if os.path.exists(history_csv):
            df_old = pd.read_csv(history_csv)
            df_combined = pd.concat([df_old, df_new], ignore_index=True)
            df_combined.to_csv(history_csv, index=False)
        else:
            df_new.to_csv(history_csv, index=False)

    if send_notify:
        try:
            success = send_whatsapp_message(msg)
            res["notification_sent"] = success
        except Exception as e:
            print(f"[WARN] Failed to send WhatsApp notification: {e}")
            res["notification_sent"] = False
    else:
        res["notification_sent"] = False

    return res
