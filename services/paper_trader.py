"""
Real-Time Paper Trading Service with BSM Valuation and Live HDFC Broker Pricing.

Workflow:
1. 09:16 AM: Fetch Directional Prediction from models (ML / Baseline).
2. Compute Expected Index Move (using 50% ATR or dynamic bounds).
3. Estimate Future IV via India VIX.
4. Apply BSM Valuation across strike candidates (ATM, OTM1, OTM2) with 14:30 PM decay.
5. Select best strike matching minimum expected return criteria (e.g. 5% and 10%).
6. Record trade as OPEN in SQLite/PostgreSQL `live_paper_trades`.
7. Periodically reassess at 09:30, 10:00, ..., 14:30. Close on target hit or EOD.
"""

import os
import sys
from datetime import datetime, date
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from scipy.stats import norm
import yfinance as yf
from sqlalchemy import select, update, and_

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

IST = ZoneInfo("Asia/Kolkata")

from app.config import settings
from app.database import get_db_context, get_hdfc_session_token
from app.models import LivePaperTrade
from scripts.algo_trader.broker_api import (
    load_security_master,
    find_hdfc_contract,
    get_hdfc_option_premium_ltp,
    get_latest_price,
)
from services.recommendation_engine import (
    INDEX_TICKER_MAP,
    fetch_index_ohlc_context,
    fetch_model_signals,
    flatten_yf_columns,
    evaluate_0915_checkpoint,
    evaluate_0930_checkpoint,
    evaluate_1245_checkpoint,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
STOP_LOSS_PCT = -0.06  # -6% stop-loss threshold
TRADEABLE_INDICES = ["Nifty 50", "Bank Nifty", "NSE Midcap", "SENSEX"]


def black_scholes(
    S: float,
    K: float,
    T: float,
    r: float = 0.0675,
    sigma: float = 0.16,
    option_type: str = "CE",
) -> float:
    """
    Standard Black-Scholes-Merton option pricing formula.
    S: Spot underlying price
    K: Strike price
    T: Time to expiry in years
    r: Risk-free interest rate (annualized decimal)
    sigma: Volatility (annualized decimal)
    option_type: 'CE' (Call) or 'PE' (Put)
    """
    if S <= 0 or K <= 0:
        return 0.0

    if T <= 0.0001:
        if option_type == "CE":
            return max(0.0, float(S - K))
        else:
            return max(0.0, float(K - S))

    sigma = max(float(sigma), 0.05)
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)

    if option_type == "CE":
        price = S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
    else:
        price = K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)

    return max(0.05, float(price))


def get_expiry_days(date_str: str, index_name: str) -> int:
    """
    Calculates calendar days to the next weekly/monthly expiry for an index.
    Schedules:
      - Midcap: Monday (0)
      - Finnifty: Tuesday (1)
      - Bank Nifty: Wednesday (2)
      - Nifty 50: Thursday (3)
      - SENSEX: Friday (4)
    """
    dt = pd.to_datetime(date_str)
    day_of_week = dt.weekday()

    expiry_map = {
        "NSE Midcap": 0,
        "Nifty Midcap 50": 0,
        "Finnifty": 1,
        "Bank Nifty": 2,
        "Nifty 50": 3,
        "SENSEX": 4,
    }
    target = expiry_map.get(index_name, 3)
    days_to_expiry = (target - day_of_week) % 7
    return int(days_to_expiry)


def get_strike_step(index_name: str) -> float:
    """Returns the standard strike step interval for an index."""
    if index_name in ["Nifty 50", "Finnifty"]:
        return 50.0
    elif index_name in ["Bank Nifty", "SENSEX"]:
        return 100.0
    elif index_name in ["NSE Midcap", "Nifty Midcap 50"]:
        return 75.0
    return 50.0


def calculate_expected_index_move(
    spot_price: float,
    atr: Optional[float],
    signal: str,
    multiplier: float = 0.50,
) -> float:
    """
    Estimates the future target index price by 14:30 PM.
    Uses 50% of the Daily ATR (or 0.5% default if ATR is unavailable).
    """
    if atr and atr > 0:
        move = float(atr) * multiplier
    else:
        move = spot_price * 0.005  # 0.5% fallback move

    if signal == "CALL":
        return round(spot_price + move, 2)
    elif signal == "PUT":
        return round(spot_price - move, 2)
    return round(spot_price, 2)


def get_strike_candidates(spot_price: float, index_name: str, signal: str) -> List[float]:
    """
    Generates ATM and OTM strike candidates for an index.
    Returns: [ATM, OTM1, OTM2]
    """
    step = get_strike_step(index_name)
    atm = round(spot_price / step) * step

    if signal == "CALL":
        return [float(atm), float(atm + step), float(atm + 2 * step)]
    else:
        return [float(atm), float(atm - step), float(atm - 2 * step)]


def evaluate_strikes_bsm(
    index_name: str,
    spot_price: float,
    target_spot: float,
    dte: int,
    vix: float,
    signal: str,
    target_pcts: List[float] = [0.05, 0.10],
    sec_master: Optional[pd.DataFrame] = None,
    api_key: Optional[str] = None,
    session_token: Optional[str] = None,
    today_str: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluates candidate strikes using BSM expected exit vs live HDFC entry premium.
    Returns a list of trade configuration dicts that meet each target threshold.
    """
    option_type = "CE" if signal == "CALL" else "PE"
    sigma = max(float(vix) / 100.0, 0.10)
    r = 0.0675

    # Entry Time T (assume 0.25 day remaining on 0DTE)
    entry_T = max(float(dte), 0.25) / 365.0

    # Exit Time T at ~14:30 PM (approx 5.25 hrs elapsed = 0.22 day decay)
    exit_dte = max(float(dte) - 0.22, 0.03) if dte == 0 else (float(dte) - 0.22)
    exit_T = exit_dte / 365.0

    candidates = get_strike_candidates(spot_price, index_name, signal)
    evaluated_strikes = []

    for strike in candidates:
        # 1. Calculate theoretical BSM entry as baseline fallback
        bsm_entry = black_scholes(spot_price, strike, entry_T, r, sigma, option_type)
        
        # 2. Query HDFC Broker Security Master for the actual Token
        token = None
        if sec_master is not None:
            contract = find_hdfc_contract(
                sec_master_df=sec_master,
                symbol=index_name,
                instrument_segment="OPTIDX",
                option_type=option_type,
                strike_price=strike,
                today=today_str,
            )
            if contract:
                token = contract.get("security_id")

        # 3. Query Live Market Entry LTP from HDFC (or fallback to BSM entry)
        live_entry = get_hdfc_option_premium_ltp(
            security_id=token,
            api_key=api_key,
            session_token=session_token,
            fallback_price=bsm_entry,
            segment="OPTIDX",
        )

        # If broker token is invalid or returns error (-1.0), fallback to theoretical BSM entry premium
        if live_entry < 1.0:
            live_entry = max(bsm_entry, 1.0)

        # 4. Calculate BSM Forecasted Exit Price at Target Spot & 14:30 T_exit
        bsm_exit = black_scholes(target_spot, strike, exit_T, r, sigma, option_type)
        expected_return = (bsm_exit - live_entry) / live_entry

        evaluated_strikes.append({
            "strike": strike,
            "option_type": option_type,
            "security_id": str(token) if token else None,
            "live_entry_price": round(live_entry, 2),
            "bsm_entry_price": round(bsm_entry, 2),
            "bsm_expected_exit_price": round(bsm_exit, 2),
            "expected_return": expected_return,
        })

    if not evaluated_strikes:
        return []

    # Select best strike for each requested target threshold
    selected_trades = []
    for threshold in target_pcts:
        # Filter candidates meeting the minimum expected return
        qualifying = [s for s in evaluated_strikes if s["expected_return"] >= threshold]
        if qualifying:
            # Pick the strike with the highest expected return (or closest to ATM)
            best = max(qualifying, key=lambda x: x["expected_return"])
            selected_trades.append({
                "target_threshold": threshold,
                "strike": best["strike"],
                "option_type": best["option_type"],
                "security_id": best["security_id"],
                "entry_price": best["live_entry_price"],
                "bsm_expected_exit_price": best["bsm_expected_exit_price"],
                "expected_return": best["expected_return"],
            })

    return selected_trades


def execute_morning_entry(
    date_str: Optional[str] = None,
    target_pcts: List[float] = [0.05, 0.10],
) -> Dict[str, Any]:
    """
    Phase 1: 09:16 AM Entry Execution.
    Generates signals, performs BSM strike valuation, and inserts OPEN trades into DB.
    """
    if date_str is None:
        date_str = datetime.now(IST).strftime("%Y-%m-%d")

    today_dt = pd.to_datetime(date_str).date()
    now_time_str = datetime.now(IST).strftime("%H:%M:%S")

    # Load Security Master and HDFC Credentials
    sec_master = load_security_master()
    api_key = settings.HDFC_API_KEY
    session_token = get_hdfc_session_token()

    # Get Signals
    model_signals = fetch_model_signals(date_str=date_str)

    # Get VIX
    vix_ctx = fetch_index_ohlc_context("^INDIAVIX", as_of_date=date_str)
    vix_val = float(vix_ctx.get("current_price") or vix_ctx.get("prev_close") or 15.5)

    created_trades = []
    skipped_indices = []

    with get_db_context() as db:
        for idx_name, ticker in INDEX_TICKER_MAP.items():
            # Only trade Nifty 50 and Bank Nifty as requested
            if idx_name not in TRADEABLE_INDICES:
                continue

            sig_info = model_signals.get(idx_name, {})
            # Non-Nifty indices strictly follow the Mathematical Model baseline
            if idx_name == "Nifty 50":
                signal = sig_info.get("ml_direction")
                if signal not in ["CALL", "PUT"] or signal == "UNDECIDED":
                    signal = sig_info.get("math_direction")
            else:
                signal = sig_info.get("math_direction")
                if signal not in ["CALL", "PUT"] or signal == "UNDECIDED":
                    signal = sig_info.get("ml_direction")

            if signal not in ["CALL", "PUT"]:
                skipped_indices.append({"index": idx_name, "reason": "No directional signal"})
                continue

            # Fetch OHLC Context for Spot & ATR
            ctx = fetch_index_ohlc_context(ticker, as_of_date=date_str)
            if not ctx or not ctx.get("current_price"):
                skipped_indices.append({"index": idx_name, "reason": "Missing OHLC spot price"})
                continue

            spot_price = float(ctx["current_price"])
            atr_val = ctx.get("prev_atr")

            target_spot = calculate_expected_index_move(spot_price, atr_val, signal, multiplier=0.50)
            dte = get_expiry_days(date_str, idx_name)

            # Evaluate BSM Strikes
            best_trades = evaluate_strikes_bsm(
                index_name=idx_name,
                spot_price=spot_price,
                target_spot=target_spot,
                dte=dte,
                vix=vix_val,
                signal=signal,
                target_pcts=target_pcts,
                sec_master=sec_master,
                api_key=api_key,
                session_token=session_token,
                today_str=date_str,
            )

            if not best_trades:
                skipped_indices.append({"index": idx_name, "reason": "No strike met expected return thresholds"})
                continue

            for trade_plan in best_trades:
                # Check if trade already exists in DB for today to avoid duplicate entries
                existing = db.execute(
                    select(LivePaperTrade).where(
                        and_(
                            LivePaperTrade.date == today_dt,
                            LivePaperTrade.index_name == idx_name,
                            LivePaperTrade.strike == trade_plan["strike"],
                            LivePaperTrade.option_type == trade_plan["option_type"],
                            LivePaperTrade.target_threshold == trade_plan["target_threshold"],
                        )
                    )
                ).scalars().first()

                if existing:
                    continue

                new_trade = LivePaperTrade(
                    date=today_dt,
                    index_name=idx_name,
                    signal=signal,
                    strike=trade_plan["strike"],
                    option_type=trade_plan["option_type"],
                    security_id=trade_plan["security_id"],
                    bsm_expected_exit_price=trade_plan["bsm_expected_exit_price"],
                    entry_time=now_time_str,
                    entry_price=trade_plan["entry_price"],
                    target_threshold=trade_plan["target_threshold"],
                    status="OPEN",
                    pnl_pct=0.0,
                )
                db.add(new_trade)
                created_trades.append({
                    "index": idx_name,
                    "signal": signal,
                    "strike": f"{trade_plan['strike']}{trade_plan['option_type']}",
                    "entry_price": trade_plan["entry_price"],
                    "target_threshold": trade_plan["target_threshold"],
                    "bsm_expected_exit": trade_plan["bsm_expected_exit_price"],
                    "expected_return": f"{trade_plan['expected_return']:+.2%}",
                })

    return {
        "status": "success",
        "timestamp": datetime.now().isoformat(),
        "date": date_str,
        "created_trades_count": len(created_trades),
        "created_trades": created_trades,
        "skipped_indices": skipped_indices,
    }


def reassess_open_trades(
    date_str: Optional[str] = None,
    target_pcts: List[float] = [0.05, 0.10],
) -> Dict[str, Any]:
    """
    Phase 2: Intraday Reassessment (09:30, 10:00, ..., 14:30).

    Two responsibilities:
    A) Monitor all OPEN trades — close on profit target or stop-loss (-6%).
    B) For any tradeable index that has ZERO trades today (no OPEN, no CLOSED),
       re-run the full BSM entry pipeline with fresh market data to seek new
       opportunities as the market moves throughout the day.
    """
    if date_str is None:
        date_str = datetime.now(IST).strftime("%Y-%m-%d")

    today_dt = pd.to_datetime(date_str).date()
    now_time_str = datetime.now(IST).strftime("%H:%M:%S")

    api_key = settings.HDFC_API_KEY
    session_token = get_hdfc_session_token()

    closed_trades = []
    active_trades = []
    open_trades = []

    # -----------------------------------------------------------------------
    # Part A: Monitor existing OPEN trades (profit target + stop-loss)
    # -----------------------------------------------------------------------
    with get_db_context() as db:
        open_trades = db.execute(
            select(LivePaperTrade).where(
                and_(
                    LivePaperTrade.date == today_dt,
                    LivePaperTrade.status == "OPEN",
                )
            )
        ).scalars().all()

        for trade in open_trades:
            # Query live LTP
            ltp = get_hdfc_option_premium_ltp(
                security_id=trade.security_id,
                api_key=api_key,
                session_token=session_token,
                fallback_price=trade.entry_price or 100.0,
                segment="OPTIDX",
            )

            entry_p = trade.entry_price or 1.0
            if ltp <= 0 or ltp == -1.0:
                # Fallback to dynamic theoretical BSM valuation using current underlying spot
                spot_p = None
                ticker = INDEX_TICKER_MAP.get(trade.index_name)
                if ticker:
                    try:
                        ctx = fetch_index_ohlc_context(ticker, as_of_date=date_str)
                        if ctx and ctx.get("current_price"):
                            spot_p = float(ctx["current_price"])
                    except Exception:
                        pass

                if spot_p:
                    dte = get_expiry_days(date_str, trade.index_name)
                    elapsed_hours = max((now_dt.hour - 9) + (now_dt.minute - 15) / 60.0, 0.25)
                    decay_days = elapsed_hours * (0.22 / 5.25)
                    curr_dte = max(float(dte) - decay_days, 0.03) if dte == 0 else (float(dte) - decay_days)
                    curr_T = curr_dte / 365.0
                    sigma = 0.16
                    r = 0.0675
                    opt_type = trade.option_type or ("CE" if trade.signal == "CALL" else "PE")
                    ltp = max(round(black_scholes(spot_p, trade.strike, curr_T, r, sigma, opt_type), 2), 0.05)
                else:
                    ltp = entry_p

            pnl_pct = (ltp - entry_p) / entry_p

            if pnl_pct >= trade.target_threshold:
                # Target profit hit! Close trade
                trade.status = "CLOSED_PROFIT"
                trade.exit_time = now_time_str
                trade.exit_price = round(ltp, 2)
                trade.pnl_pct = round(pnl_pct, 4)

                closed_trades.append({
                    "id": trade.id,
                    "index": trade.index_name,
                    "strike": f"{trade.strike}{trade.option_type}",
                    "entry_price": trade.entry_price,
                    "exit_price": round(ltp, 2),
                    "pnl_pct": f"{pnl_pct:+.2%}",
                    "target_threshold": f"{trade.target_threshold:.0%}",
                    "status": "CLOSED_PROFIT",
                })
            elif pnl_pct <= STOP_LOSS_PCT:
                # Stop-loss triggered
                trade.status = "CLOSED_STOPLOSS"
                trade.exit_time = now_time_str
                trade.exit_price = round(ltp, 2)
                trade.pnl_pct = round(pnl_pct, 4)

                closed_trades.append({
                    "id": trade.id,
                    "index": trade.index_name,
                    "strike": f"{trade.strike}{trade.option_type}",
                    "entry_price": trade.entry_price,
                    "exit_price": round(ltp, 2),
                    "pnl_pct": f"{pnl_pct:+.2%}",
                    "target_threshold": f"{trade.target_threshold:.0%}",
                    "status": "CLOSED_STOPLOSS",
                })
            else:
                active_trades.append({
                    "id": trade.id,
                    "index": trade.index_name,
                    "strike": f"{trade.strike}{trade.option_type}",
                    "entry_price": trade.entry_price,
                    "current_ltp": round(ltp, 2),
                    "current_pnl": f"{pnl_pct:+.2%}",
                    "target_threshold": f"{trade.target_threshold:.0%}",
                })

    # -----------------------------------------------------------------------
    # Part B: Re-run BSM entry for indices with ZERO trades today
    # -----------------------------------------------------------------------
    new_entries = []
    idle_indices = []

    with get_db_context() as db:
        # Find which tradeable indices already have ANY trade today
        all_today_trades = db.execute(
            select(LivePaperTrade).where(LivePaperTrade.date == today_dt)
        ).scalars().all()

        indices_with_trades = {t.index_name for t in all_today_trades}
        idle_indices = [idx for idx in TRADEABLE_INDICES if idx not in indices_with_trades]

    if idle_indices:
        # Re-run BSM entry pipeline with current market data and dynamic intraday checkpoint triggers
        sec_master = load_security_master()
        model_signals = fetch_model_signals(date_str=date_str)
        vix_ctx = fetch_index_ohlc_context("^INDIAVIX", as_of_date=date_str)
        vix_val = float(vix_ctx.get("current_price") or vix_ctx.get("prev_close") or 15.5)

        # Retrieve intraday checkpoint evaluations based on current IST time
        eval_0930 = {}
        eval_1245 = {}
        now_dt = datetime.now(IST)
        now_hour_min = now_dt.hour * 100 + now_dt.minute

        if now_hour_min >= 930:
            try:
                eval_0930 = evaluate_0930_checkpoint(date_str=date_str).get("indices", {})
            except Exception as e:
                print(f"[REASSESSMENT] Failed to evaluate 0930 checkpoint: {e}")

        if now_hour_min >= 1245:
            try:
                eval_1245 = evaluate_1245_checkpoint(date_str=date_str).get("indices", {})
            except Exception as e:
                print(f"[REASSESSMENT] Failed to evaluate 1245 checkpoint: {e}")

        with get_db_context() as db:
            for idx_name in idle_indices:
                ticker = INDEX_TICKER_MAP.get(idx_name)
                if not ticker:
                    continue

                signal = None
                signal_source = "baseline"

                # 1. Check 12:45 Midcap Squeeze
                if idx_name == "NSE Midcap" and eval_1245.get("NSE Midcap", {}).get("actionable"):
                    tag = eval_1245["NSE Midcap"].get("action_tag", "")
                    if "BUY CALL" in tag:
                        signal = "CALL"
                        signal_source = "1245_midcap_squeeze"
                    elif "BUY PUT" in tag:
                        signal = "PUT"
                        signal_source = "1245_midcap_squeeze"

                # 2. Check 09:30 Morning Reversal / Chop Fade
                if not signal and eval_0930.get(idx_name, {}).get("actionable"):
                    tag = eval_0930[idx_name].get("action_tag", "")
                    if "BUY CALL" in tag:
                        signal = "CALL"
                        signal_source = "0930_morning_reversal"
                    elif "BUY PUT" in tag:
                        signal = "PUT"
                        signal_source = "0930_morning_reversal"

                # 3. Check pre-market models (strictly Mathematical Model for non-Nifty indices)
                if not signal:
                    sig_info = model_signals.get(idx_name, {})
                    if idx_name == "Nifty 50":
                        signal = sig_info.get("ml_direction")
                        if signal not in ["CALL", "PUT"] or signal == "UNDECIDED":
                            signal = sig_info.get("math_direction")
                    else:
                        signal = sig_info.get("math_direction")
                        if signal not in ["CALL", "PUT"] or signal == "UNDECIDED":
                            signal = sig_info.get("ml_direction")

                # Fetch fresh OHLC context
                ctx = fetch_index_ohlc_context(ticker, as_of_date=date_str)
                if not ctx or not ctx.get("current_price"):
                    continue

                # 4. Check dynamic live intraday price momentum if pre-market models were neutral/NO TRADE
                if not signal or signal not in ["CALL", "PUT"]:
                    cp = float(ctx["current_price"])
                    to = float(ctx.get("today_open") or cp)
                    pc = float(ctx.get("prev_close") or cp)
                    atr = max(float(ctx.get("prev_atr") or 1.0), 1.0)

                    # Bullish momentum breakout
                    if cp > to and cp > pc and (cp - to) >= 0.20 * atr:
                        signal = "CALL"
                        signal_source = "intraday_momentum_breakout"
                    # Bearish momentum breakdown
                    elif cp < to and cp < pc and (to - cp) >= 0.20 * atr:
                        signal = "PUT"
                        signal_source = "intraday_momentum_breakdown"

                if not signal or signal not in ["CALL", "PUT"]:
                    continue

                spot_price = float(ctx["current_price"])
                atr_val = ctx.get("prev_atr")
                target_spot = calculate_expected_index_move(
                    spot_price, atr_val, signal, multiplier=0.50
                )
                dte = get_expiry_days(date_str, idx_name)

                # Evaluate BSM strikes with fresh data
                best_trades = evaluate_strikes_bsm(
                    index_name=idx_name,
                    spot_price=spot_price,
                    target_spot=target_spot,
                    dte=dte,
                    vix=vix_val,
                    signal=signal,
                    target_pcts=target_pcts,
                    sec_master=sec_master,
                    api_key=api_key,
                    session_token=session_token,
                    today_str=date_str,
                )

                if not best_trades:
                    continue

                for trade_plan in best_trades:
                    # Double-check no duplicate was inserted in the meantime
                    existing = db.execute(
                        select(LivePaperTrade).where(
                            and_(
                                LivePaperTrade.date == today_dt,
                                LivePaperTrade.index_name == idx_name,
                                LivePaperTrade.strike == trade_plan["strike"],
                                LivePaperTrade.option_type == trade_plan["option_type"],
                                LivePaperTrade.target_threshold == trade_plan["target_threshold"],
                            )
                        )
                    ).scalars().first()
                    if existing:
                        continue

                    new_trade = LivePaperTrade(
                        date=today_dt,
                        index_name=idx_name,
                        signal=signal,
                        strike=trade_plan["strike"],
                        option_type=trade_plan["option_type"],
                        security_id=trade_plan["security_id"],
                        bsm_expected_exit_price=trade_plan["bsm_expected_exit_price"],
                        entry_time=now_time_str,
                        entry_price=trade_plan["entry_price"],
                        target_threshold=trade_plan["target_threshold"],
                        status="OPEN",
                        pnl_pct=0.0,
                    )
                    db.add(new_trade)
                    new_entries.append({
                        "index": idx_name,
                        "signal": signal,
                        "strike": f"{trade_plan['strike']}{trade_plan['option_type']}",
                        "entry_price": trade_plan["entry_price"],
                        "entry_time": now_time_str,
                        "target_threshold": trade_plan["target_threshold"],
                        "bsm_expected_exit": trade_plan["bsm_expected_exit_price"],
                        "expected_return": f"{trade_plan['expected_return']:+.2%}",
                        "source": signal_source,
                    })

                    try:
                        from services.notifier import send_whatsapp_message
                        msg = (
                            f"⚡ *[INTRADAY PAPER TRADE EXECUTED]* ⚡\n\n"
                            f"• Index: *{idx_name}*\n"
                            f"• Action: *BUY {trade_plan['option_type']} ({signal})*\n"
                            f"• Strike: *{trade_plan['strike']}{trade_plan['option_type']}*\n"
                            f"• Entry Price: *Rs. {trade_plan['entry_price']:.2f}*\n"
                            f"• Target Profit: *+{trade_plan['target_threshold']:.0%}* (Expected Exit: Rs. {trade_plan['bsm_expected_exit_price']:.2f})\n"
                            f"• Source: *{signal_source}*\n"
                            f"• Time: *{now_time_str} IST*"
                        )
                        send_whatsapp_message(msg)
                    except Exception as e_notify:
                        print(f"[REASSESSMENT] Failed to dispatch trade execution notification: {e_notify}")

    return {
        "status": "success",
        "timestamp": datetime.now().isoformat(),
        "reassessed_count": len(open_trades),
        "closed_count": len(closed_trades),
        "closed_trades": closed_trades,
        "remaining_active": active_trades,
        "new_entries_count": len(new_entries),
        "new_entries": new_entries,
        "idle_indices_checked": idle_indices,
    }



def force_close_eod(date_str: Optional[str] = None) -> Dict[str, Any]:
    """
    Phase 3: 14:30 PM EOD Closure.
    Closes all remaining OPEN trades at current market LTP.
    """
    if date_str is None:
        date_str = datetime.now(IST).strftime("%Y-%m-%d")

    today_dt = pd.to_datetime(date_str).date()
    now_time_str = datetime.now(IST).strftime("%H:%M:%S")

    api_key = settings.HDFC_API_KEY
    session_token = get_hdfc_session_token()

    eod_closed = []

    with get_db_context() as db:
        open_trades = db.execute(
            select(LivePaperTrade).where(
                and_(
                    LivePaperTrade.date == today_dt,
                    LivePaperTrade.status == "OPEN",
                )
            )
        ).scalars().all()

        for trade in open_trades:
            ltp = get_hdfc_option_premium_ltp(
                security_id=trade.security_id,
                api_key=api_key,
                session_token=session_token,
                fallback_price=trade.entry_price or 100.0,
                segment="OPTIDX",
            )
            entry_p = trade.entry_price or 1.0
            if ltp <= 0 or ltp == -1.0:
                spot_p = None
                ticker = INDEX_TICKER_MAP.get(trade.index_name)
                if ticker:
                    try:
                        ctx = fetch_index_ohlc_context(ticker, as_of_date=date_str)
                        if ctx and ctx.get("current_price"):
                            spot_p = float(ctx["current_price"])
                    except Exception:
                        pass

                if spot_p:
                    dte = get_expiry_days(date_str, trade.index_name)
                    exit_dte = max(float(dte) - 0.22, 0.03) if dte == 0 else (float(dte) - 0.22)
                    exit_T = exit_dte / 365.0
                    sigma = 0.16
                    r = 0.0675
                    opt_type = trade.option_type or ("CE" if trade.signal == "CALL" else "PE")
                    ltp = max(round(black_scholes(spot_p, trade.strike, exit_T, r, sigma, opt_type), 2), 0.05)
                else:
                    ltp = entry_p

            pnl_pct = (ltp - entry_p) / entry_p
            trade.status = "CLOSED_EOD"
            trade.exit_time = now_time_str
            trade.exit_price = round(ltp, 2)
            trade.pnl_pct = round(pnl_pct, 4)

            eod_closed.append({
                "id": trade.id,
                "index": trade.index_name,
                "strike": f"{trade.strike}{trade.option_type}",
                "entry_price": trade.entry_price,
                "exit_price": round(ltp, 2),
                "pnl_pct": f"{pnl_pct:+.2%}",
                "target_threshold": f"{trade.target_threshold:.0%}",
                "status": "CLOSED_EOD",
            })

    return {
        "status": "success",
        "timestamp": datetime.now().isoformat(),
        "date": date_str,
        "closed_eod_count": len(eod_closed),
        "closed_trades": eod_closed,
    }


def get_daily_report(date_str: Optional[str] = None) -> Dict[str, Any]:
    """
    Generates a daily paper trading performance summary report.
    """
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")

    today_dt = pd.to_datetime(date_str).date()

    with get_db_context() as db:
        all_trades = db.execute(
            select(LivePaperTrade).where(LivePaperTrade.date == today_dt)
        ).scalars().all()

        if not all_trades:
            return {
                "date": date_str,
                "total_trades": 0,
                "message": "No paper trades recorded for this date.",
            }

        total_trades = len(all_trades)
        wins = [t for t in all_trades if (t.pnl_pct or 0) > 0]
        losses = [t for t in all_trades if (t.pnl_pct or 0) <= 0]
        profit_targets_hit = [t for t in all_trades if t.status == "CLOSED_PROFIT"]
        stop_losses_hit = [t for t in all_trades if t.status == "CLOSED_STOPLOSS"]
        reentries = [t for t in all_trades if t.entry_time and t.entry_time > "09:20"]

        avg_pnl = np.mean([t.pnl_pct or 0.0 for t in all_trades])
        win_rate = len(wins) / total_trades if total_trades > 0 else 0.0

        trade_records = [
            {
                "id": t.id,
                "index": t.index_name,
                "signal": t.signal,
                "strike": f"{t.strike}{t.option_type}",
                "target_threshold": f"{t.target_threshold:.0%}",
                "entry_time": t.entry_time,
                "entry_price": t.entry_price,
                "exit_time": t.exit_time,
                "exit_price": t.exit_price,
                "pnl_pct": f"{(t.pnl_pct or 0.0):+.2%}",
                "status": t.status,
            }
            for t in all_trades
        ]

        return {
            "date": date_str,
            "total_trades": total_trades,
            "win_rate": f"{win_rate:.1%}",
            "profit_targets_hit": len(profit_targets_hit),
            "stop_losses_hit": len(stop_losses_hit),
            "reentries_from_reassessment": len(reentries),
            "average_pnl": f"{avg_pnl:+.2%}",
            "trades": trade_records,
        }


def get_all_paper_trades(limit: int = 500, start_date: str | None = None) -> list[dict[str, Any]]:
    """
    Retrieves all paper trade records across dates for synchronization and auditing.
    """
    with get_db_context() as db:
        stmt = select(LivePaperTrade).order_by(LivePaperTrade.date.desc(), LivePaperTrade.id.desc())
        if start_date:
            s_dt = pd.to_datetime(start_date).date()
            stmt = stmt.where(LivePaperTrade.date >= s_dt)
        if limit:
            stmt = stmt.limit(limit)
        trades = db.execute(stmt).scalars().all()
        return [
            {
                "id": t.id,
                "date": t.date.isoformat() if t.date else None,
                "index_name": t.index_name,
                "signal": t.signal,
                "strike": float(t.strike),
                "option_type": t.option_type,
                "security_id": t.security_id,
                "bsm_expected_exit_price": float(t.bsm_expected_exit_price) if t.bsm_expected_exit_price is not None else None,
                "entry_time": t.entry_time,
                "entry_price": float(t.entry_price) if t.entry_price is not None else None,
                "exit_time": t.exit_time,
                "exit_price": float(t.exit_price) if t.exit_price is not None else None,
                "target_threshold": float(t.target_threshold),
                "status": t.status,
                "pnl_pct": float(t.pnl_pct) if t.pnl_pct is not None else None,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in trades
        ]
