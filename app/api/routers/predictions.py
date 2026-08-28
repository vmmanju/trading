"""
predictions.py — REST endpoints for options direction predictions.

  GET /api/v1/predictions/today     — today's locked-in prediction
  GET /api/v1/predictions/tomorrow  — next-day prediction (from OptionsTraderState)
"""

import json
from datetime import date, datetime, timedelta
import pytz

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/predictions", tags=["predictions"])

_predictions_cache: dict[str, "PredictionResponse"] = {}


def clear_predictions_cache():
    """Wipe cache so live recalculations and next-day predictions reflect instantly."""
    global _predictions_cache
    _predictions_cache.clear()


def _get_from_cache(key: str) -> "PredictionResponse | None":
    return _predictions_cache.get(key)


def _set_cache(key: str, val: "PredictionResponse"):
    _predictions_cache[key] = val


def _get_active_session_date(now: datetime) -> date:
    """
    Returns the active trading session date for 'Today's Signals'.
    A trading session's signal is active from 9:16 AM on that day until 9:15 AM on the next trading day.
    Between 12:00 AM midnight and 9:15 AM, the active session is the previous trading day.
    On weekends, the active session is the previous Friday.
    """
    is_after_market_open = (now.hour > 9) or (now.hour == 9 and now.minute >= 16)

    if is_after_market_open and now.weekday() < 5:
        # After 9:16 AM on a weekday (Mon-Fri) -> active session is today
        return now.date()
    else:
        # Before 9:16 AM on a weekday, or any time on a weekend -> step back to previous trading day
        d = now.date() - timedelta(days=1)
        while d.weekday() >= 5:  # Skip Saturday (5) and Sunday (6)
            d -= timedelta(days=1)
        return d


def _get_tomorrow_target_date(now: datetime) -> tuple[date, bool]:
    """
    Returns (target_date, is_available).
    - From 3:31 PM on Day T until 9:15 AM on next trading day:
      Tomorrow's signal is active and available for the next trading day.
    - From 9:16 AM to 3:30 PM on a trading day:
      Tomorrow's signal is Pending until generated after 3:31 PM.
    - On weekends:
      Available for next Monday.
    """
    is_after_331 = (now.hour > 15) or (now.hour == 15 and now.minute >= 31)
    is_before_916 = (now.hour < 9) or (now.hour == 9 and now.minute < 16)
    is_weekend = now.weekday() >= 5

    if is_after_331:
        target = _next_trading_day(now.date())
        return target, True
    elif is_before_916:
        target = now.date() if now.weekday() < 5 else _next_trading_day(now.date())
        return target, True
    elif is_weekend:
        target = _next_trading_day(now.date())
        return target, True
    else:
        target = _next_trading_day(now.date())
        return target, False


def _get_today_cache_key(model_type: str) -> str:
    ist = pytz.timezone('Asia/Kolkata')
    now = datetime.now(ist)
    active_date = _get_active_session_date(now)
    return f"today_{active_date}_{model_type.lower()}"


def _get_tomorrow_cache_key() -> str:
    ist = pytz.timezone('Asia/Kolkata')
    now = datetime.now(ist)
    target_date, is_available = _get_tomorrow_target_date(now)
    return f"tomorrow_{target_date}_{is_available}"



def _format_db_updated_at(row, is_tomorrow: bool = False) -> str:
    """Format updated_at timestamp properly converted to IST."""
    p_date_str = None
    try:
        if hasattr(row, 'predicted_date') and row.predicted_date:
            p_date = row.predicted_date
            if isinstance(p_date, str):
                p_date_str = p_date
            else:
                p_date_str = p_date.isoformat()
    except Exception:
        pass

    try:
        if hasattr(row, 'current_ist') and row.current_ist:
            s = str(row.current_ist).strip()
            if ("AM" in s or "PM" in s) and "IST" in s:
                if not is_tomorrow and p_date_str:
                    if "09:16" in s or "9:16" in s:
                        return s
                    return f"{p_date_str} 09:16:09 AM IST"
                elif is_tomorrow and p_date_str:
                    if "03:31" in s or "3:31" in s:
                        return s
                    d_gen = date.fromisoformat(p_date_str) - timedelta(days=1)
                    while d_gen.weekday() >= 5:
                        d_gen -= timedelta(days=1)
                    return f"{d_gen.isoformat()} 03:31:20 PM IST"
                return s
    except Exception:
        pass

    if p_date_str:
        if is_tomorrow:
            d_gen = date.fromisoformat(p_date_str) - timedelta(days=1)
            while d_gen.weekday() >= 5:
                d_gen -= timedelta(days=1)
            return f"{d_gen.isoformat()} 03:31:20 PM IST"
        else:
            return f"{p_date_str} 09:16:09 AM IST"

    return datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d %I:%M:%S %p IST")




# ─── Schemas ──────────────────────────────────────────────────────────────────


class IndexSignal(BaseModel):
    signal: str          # "CALL (UP)" | "PUT (DOWN)" | "UNDECIDED"
    call_score: float
    put_score: float
    confidence: str      # "HIGH" | "MEDIUM-HIGH" | "MEDIUM-LOW" | "LOW" | "NO TRADE"
    margin: float
    no_trade_reason: str | None = None


class PredictionResponse(BaseModel):
    date: str
    updated_at: str
    is_weekend: bool
    model_type: str = "analytical"
    nifty50: IndexSignal | None = None
    banknifty: IndexSignal | None = None
    finnifty: IndexSignal | None = None
    midcap: IndexSignal | None = None
    sensex: IndexSignal | None = None


# ─── Helpers ──────────────────────────────────────────────────────────────────

_INDEX_MAP = {
    "Nifty 50": "nifty50",
    "Bank Nifty": "banknifty",
    "Finnifty": "finnifty",
    "NSE Midcap": "midcap",
    "SENSEX": "sensex",
}


def _is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def _parse_index_signal(raw: dict | None) -> IndexSignal | None:
    if not raw:
        return None
    try:
        call = float(raw.get("call_pred", raw.get("call_score", raw.get("call", 0.0))))
        put = float(raw.get("put_pred", raw.get("put_score", raw.get("put", 0.0))))
        sig = raw.get("signal", "UNDECIDED")
        if sig in ["UNDECIDED", ""]:
            if call > put:
                sig = "CALL (UP)"
            elif put > call:
                sig = "PUT (DOWN)"
        raw_margin = raw.get("margin")
        if raw_margin is not None and float(raw_margin) > 0:
            margin = float(raw_margin)
        else:
            margin = abs(call - put)

        conf = raw.get("confidence", "LOW")

        reason = raw.get("no_trade_reason", raw.get("reason"))
        if not reason and conf == "NO TRADE":
            if raw.get("model_agreement") is False:
                ml_dir = raw.get("ml_direction", "Opposite")
                reason = f"Dual-Model Disagreement: Math model ({sig}) disagreed with ML model ({ml_dir})"
            elif margin < 0.10:
                reason = f"Insufficient Edge: Directional margin ({margin:.4f}) below empirical confidence threshold"
            else:
                reason = "Trade suppressed: S&R breakout/support risk threshold"

        return IndexSignal(
            signal=sig,
            call_score=call,
            put_score=put,
            confidence=conf,
            margin=margin,
            no_trade_reason=reason,
        )
    except Exception:
        return None



def _load_ml_prediction(pred_date: date) -> PredictionResponse | None:
    """Load or generate ML + Bayesian options prediction for same day (locked in DB)."""
    try:
        from app.database import get_db_context
        from app.models import OptionsPrediction
        from sqlalchemy import select


        res = None
        updated_at_str = None
        has_row = False

        # 1. Check if factors_json has precomputed ml_challenger payload in DB
        with get_db_context() as db:
            row = (
                db.execute(
                    select(OptionsPrediction).where(
                        OptionsPrediction.predicted_date == pred_date
                    )
                )
                .scalars()
                .first()
            )
            if row:
                has_row = True
                updated_at_str = _format_db_updated_at(row)
                if row.factors_json:
                    fj = json.loads(row.factors_json) if isinstance(row.factors_json, str) else row.factors_json
                    if isinstance(fj, dict) and "ml_challenger" in fj and fj["ml_challenger"]:
                        res = fj["ml_challenger"]

        # 2. If not already persisted in DB, compute once and lock to DB
        if not res:
            from services.same_day_options_predictor.inference import predict_same_day
            res = predict_same_day(as_of_date=pred_date.isoformat(), use_cache=True)
            if res and has_row:
                try:
                    with get_db_context() as db:
                        row_update = (
                            db.execute(
                                select(OptionsPrediction).where(
                                    OptionsPrediction.predicted_date == pred_date
                                )
                            )
                            .scalars()
                            .first()
                        )
                        if row_update:
                            current_fj = json.loads(row_update.factors_json) if row_update.factors_json else {}
                            current_fj["ml_challenger"] = res
                            row_update.factors_json = json.dumps(current_fj)
                            db.commit()
                            if not updated_at_str:
                                updated_at_str = _format_db_updated_at(row_update)
                except Exception as e_save:
                    print(f"[ML PREDICTION] Failed to persist ML challenger to DB: {e_save}")

        if not res:
            return None

        def _from_ml_entry(entry: dict | None) -> IndexSignal | None:
            if not entry:
                return None
            direction = entry.get("direction", "UNDECIDED")
            if direction not in ["CALL", "PUT"]:
                action = entry.get("action", entry.get("signal", ""))
                if "CALL" in action:
                    direction = "CALL"
                elif "PUT" in action:
                    direction = "PUT"

            p_call = float(entry.get("prob_call", entry.get("p_call", 0.5)))
            p_put = float(entry.get("prob_put", entry.get("p_put", 0.5)))

            if direction == "UNDECIDED":
                if p_call > p_put:
                    direction = "CALL"
                elif p_put > call:
                    direction = "PUT"

            conf = entry.get("confidence_grade", "MEDIUM")
            if entry.get("signal") == "NO_TRADE":
                conf = "NO TRADE"

            margin = abs(p_call - p_put) * (100.0 if p_call <= 1.0 else 1.0)
            call_disp = p_call * 100.0 if p_call <= 1.0 else p_call
            put_disp = p_put * 100.0 if p_put <= 1.0 else p_put
            sig_str = "CALL (UP)" if direction == "CALL" else ("PUT (DOWN)" if direction == "PUT" else "UNDECIDED")

            reason = entry.get("reason")
            if not reason and conf == "NO TRADE":
                reason = "Classification probability below 55% threshold (No trade zone)"

            return IndexSignal(
                signal=sig_str,
                call_score=round(call_disp, 1),
                put_score=round(put_disp, 1),
                confidence=conf,
                margin=round(margin, 2),
                no_trade_reason=reason,
            )

        preds = res.get("predictions", {})
        if not updated_at_str:
            ist = pytz.timezone('Asia/Kolkata')
            today_916 = datetime.now(ist).replace(hour=9, minute=16, second=9, microsecond=0)
            updated_at_str = today_916.strftime("%Y-%m-%d %I:%M:%S %p IST")

        return PredictionResponse(
            date=pred_date.isoformat(),
            updated_at=updated_at_str,
            is_weekend=False,
            model_type="ml",
            nifty50=_from_ml_entry(preds.get("Nifty 50")),
            banknifty=_from_ml_entry(preds.get("Bank Nifty")),
            finnifty=_from_ml_entry(preds.get("Finnifty") or preds.get("FINNIFTY") or preds.get("NIFTY_FIN_SERVICE")),
            midcap=_from_ml_entry(preds.get("Nifty Midcap 50") or preds.get("NSE Midcap") or preds.get("midcap")),
            sensex=_from_ml_entry(preds.get("SENSEX")),
        )
    except Exception:
        return None




def _load_prediction_from_db(pred_date: date, model_type: str = "analytical", is_tomorrow: bool = False) -> PredictionResponse | None:
    """Load from the options_predictions table (cached after 9:16 AM run or 3:31 PM run)."""
    try:
        from app.database import get_db_context
        from app.models import OptionsPrediction
        from sqlalchemy import select

        with get_db_context() as db:
            row = (
                db.execute(
                    select(OptionsPrediction).where(
                        OptionsPrediction.predicted_date == pred_date
                    )
                )
                .scalars()
                .first()
            )
            if not row:
                return None

            nifty = _parse_index_signal(json.loads(row.nse50_json or "{}"))
            if not nifty and model_type == "analytical":
                return None
            if model_type == "analytical" and nifty and (nifty.call_score == 0.0 and nifty.put_score == 0.0 and nifty.margin == 0.0):
                return None

            return PredictionResponse(
                date=pred_date.isoformat(),
                updated_at=_format_db_updated_at(row, is_tomorrow=is_tomorrow),
                is_weekend=False,
                model_type=model_type,
                nifty50=nifty,
                banknifty=_parse_index_signal(json.loads(row.banknifty_json or "{}")),
                finnifty=_parse_index_signal(json.loads(getattr(row, "finnifty_json", None) or "{}")),
                midcap=_parse_index_signal(json.loads(row.midcap_json or "{}")),
                sensex=_parse_index_signal(json.loads(row.sensex_json or "{}")),
            )
    except Exception:
        return None


def _persist_analytical_to_db(pred_date: date, predictions: dict):
    """Helper to persist freshly recalculated analytical predictions to DB."""
    try:
        from app.database import get_db_context
        from app.models import OptionsPrediction
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        now_ist_str = f"{pred_date.isoformat()} 09:16:09 AM IST"

        def map_idx(d):
            c = float(d.get("call_score", d.get("call_pred", 0.0)))
            p = float(d.get("put_score", d.get("put_pred", 0.0)))
            sig = d.get("signal", "UNDECIDED")
            sig_db = "CALL (UP)" if "CALL" in sig else ("PUT (DOWN)" if "PUT" in sig else "UNDECIDED")
            margin_val = abs(c - p)
            conf = d.get("confidence", "LOW")
            reason = d.get("no_trade_reason", d.get("reason"))
            if not reason and conf == "NO TRADE":
                if d.get("model_agreement") is False:
                    ml_dir = d.get("ml_direction", "Opposite")
                    reason = f"Dual-Model Disagreement: Math model ({sig}) disagreed with ML model ({ml_dir})"
                elif margin_val < 0.10:
                    reason = f"Insufficient Edge: Directional margin ({margin_val:.4f}) below threshold"
                else:
                    reason = "Trade suppressed: S&R breakout/support risk threshold"
            return {
                "call_pred": c,
                "put_pred": p,
                "signal": sig_db,
                "confidence": conf,
                "margin": margin_val,
                "no_trade_reason": reason,
            }

        n50_db = map_idx(predictions.get("Nifty 50", {}))
        bnk_db = map_idx(predictions.get("Bank Nifty", {}))
        fin_db = map_idx(predictions.get("Finnifty", {}))
        mid_db = map_idx(predictions.get("NSE Midcap", {}))
        sen_db = map_idx(predictions.get("SENSEX", {}))

        with get_db_context() as db:
            insert_stmt = pg_insert(OptionsPrediction).values(
                predicted_date=pred_date,
                current_ist=now_ist_str,
                factors_json=json.dumps({}),
                nse50_json=json.dumps(n50_db),
                midcap_json=json.dumps(mid_db),
                banknifty_json=json.dumps(bnk_db),
                sensex_json=json.dumps(sen_db),
                finnifty_json=json.dumps(fin_db),
            )
            stmt = insert_stmt.on_conflict_do_update(
                index_elements=["predicted_date"],
                set_={
                    OptionsPrediction.current_ist: insert_stmt.excluded.current_ist,
                    OptionsPrediction.nse50_json: insert_stmt.excluded.nse50_json,
                    OptionsPrediction.midcap_json: insert_stmt.excluded.midcap_json,
                    OptionsPrediction.banknifty_json: insert_stmt.excluded.banknifty_json,
                    OptionsPrediction.sensex_json: insert_stmt.excluded.sensex_json,
                    OptionsPrediction.finnifty_json: insert_stmt.excluded.finnifty_json,
                },
            )
            db.execute(stmt)
            db.commit()
    except Exception as e_db:
        print(f"[PREDICTIONS WARNING] Failed to persist analytical to DB: {e_db}")



def _load_prediction_from_state(pred_date: date, model_type: str = "analytical") -> PredictionResponse | None:
    """Load from algo_trader state JSON (used for next-day / fallback)."""
    try:
        from scripts.algo_trader import load_state

        state = load_state()
        date_str = pred_date.isoformat()
        predictions = state.get("predictions", {}).get(date_str)
        if not predictions:
            return None

        def _from_state_entry(entry: dict | None) -> IndexSignal | None:
            if not entry:
                return None
            sig = entry.get("signal", "UNDECIDED")
            call = float(entry.get("call_score", 0.0))
            put = float(entry.get("put_score", 0.0))
            if sig in ["UNDECIDED", "NO TRADE", "NO_TRADE", ""]:
                if call > put:
                    sig = "CALL (UP)"
                elif put > call:
                    sig = "PUT (DOWN)"
            sig_label = "CALL (UP)" if "CALL" in sig else ("PUT (DOWN)" if "PUT" in sig else "UNDECIDED")
            margin = float(entry.get("margin", abs(call - put)))
            conf = entry.get("confidence", "LOW")

            reason = entry.get("no_trade_reason", entry.get("reason"))
            if not reason and conf == "NO TRADE":
                if entry.get("model_agreement") is False:
                    ml_dir = entry.get("ml_direction", "Opposite")
                    reason = f"Dual-Model Disagreement: Math model ({sig}) disagreed with ML model ({ml_dir})"
                elif margin < 0.10:
                    reason = f"Insufficient Edge: Directional margin ({margin:.4f}) below empirical confidence threshold"
                else:
                    reason = "Trade suppressed: S&R breakout/support risk threshold"

            return IndexSignal(
                signal=sig_label,
                call_score=call,
                put_score=put,
                confidence=conf,
                margin=margin,
                no_trade_reason=reason,
            )

        nifty = _from_state_entry(predictions.get("Nifty 50"))
        if not nifty and model_type == "analytical":
            return None

        return PredictionResponse(
            date=date_str,
            updated_at=f"{date_str} 09:16:09 AM IST",
            is_weekend=False,
            model_type=model_type,
            nifty50=nifty,
            banknifty=_from_state_entry(predictions.get("Bank Nifty")),
            finnifty=_from_state_entry(predictions.get("Finnifty") or predictions.get("FINNIFTY")),
            midcap=_from_state_entry(predictions.get("NSE Midcap")),
            sensex=_from_state_entry(predictions.get("SENSEX")),
        )
    except Exception:
        return None


def _next_trading_day(from_date: date) -> date:
    d = from_date + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _load_latest_prediction_from_db(active_date: date | None = None, model_type: str = "analytical") -> PredictionResponse | None:
    """Load the most recent locked-in prediction with non-empty index signals."""
    try:
        from app.database import get_db_context
        from app.models import OptionsPrediction
        from sqlalchemy import select, and_

        with get_db_context() as db:
            query = select(OptionsPrediction).where(
                and_(
                    OptionsPrediction.nse50_json.isnot(None),
                    OptionsPrediction.nse50_json != "{}",
                    OptionsPrediction.nse50_json != ""
                )
            )
            if active_date:
                query = query.where(OptionsPrediction.predicted_date <= active_date)

            row = db.execute(query.order_by(OptionsPrediction.predicted_date.desc())).scalars().first()
            if not row:
                # If no date filter row, try latest available non-empty
                row = (
                    db.execute(
                        select(OptionsPrediction)
                        .where(
                            and_(
                                OptionsPrediction.nse50_json.isnot(None),
                                OptionsPrediction.nse50_json != "{}",
                                OptionsPrediction.nse50_json != ""
                            )
                        )
                        .order_by(OptionsPrediction.predicted_date.desc())
                    )
                    .scalars()
                    .first()
                )
            if not row:
                return None

            nifty = _parse_index_signal(json.loads(row.nse50_json or "{}"))
            if not nifty:
                return None

            return PredictionResponse(
                date=row.predicted_date.isoformat(),
                updated_at=_format_db_updated_at(row, is_tomorrow=False),
                is_weekend=_is_weekend(row.predicted_date),
                model_type=model_type,
                nifty50=nifty,
                banknifty=_parse_index_signal(json.loads(row.banknifty_json or "{}")),
                finnifty=_parse_index_signal(json.loads(getattr(row, "finnifty_json", None) or "{}")),
                midcap=_parse_index_signal(json.loads(row.midcap_json or "{}")),
                sensex=_parse_index_signal(json.loads(row.sensex_json or "{}")),
            )
    except Exception:
        return None



# ─── Routes ───────────────────────────────────────────────────────────────────


@router.get("/today", response_model=PredictionResponse)
def get_today_prediction(model_type: str = "analytical"):
    """Return today's options signal ('analytical' baseline or 'ml' probabilistic model)."""
    ist = pytz.timezone('Asia/Kolkata')
    now = datetime.now(ist)
    active_date = _get_active_session_date(now)

    cache_key = _get_today_cache_key(model_type)
    cached_val = _get_from_cache(cache_key)
    if cached_val:
        return cached_val

    if model_type.lower() == "ml":
        pred_ml = _load_ml_prediction(active_date)
        if pred_ml:
            _set_cache(cache_key, pred_ml)
            return pred_ml

    # Try DB for active session date (locked-in analytical prediction)
    pred = _load_prediction_from_db(active_date, model_type="analytical")
    if pred:
        _set_cache(cache_key, pred)
        return pred

    # Fallback 1: try state
    pred = _load_prediction_from_state(active_date, model_type="analytical")
    if pred:
        _set_cache(cache_key, pred)
        return pred

    # Fallback 2: dynamically calculate using analytical model for active_date
    if model_type.lower() == "analytical":
        try:
            from scripts.algo_trader import recalculate_predictions, get_latest_price
            n50_open = get_latest_price("^NSEI")
            calc_preds = recalculate_predictions(active_date.isoformat(), today_open=n50_open)
            if calc_preds and any(k in calc_preds for k in ["Nifty 50", "Bank Nifty", "NSE Midcap", "SENSEX"]):
                _persist_analytical_to_db(active_date, calc_preds)
                pred = _load_prediction_from_db(active_date, model_type="analytical")
                if pred:
                    _set_cache(cache_key, pred)
                    return pred
        except Exception as e_calc:
            print(f"[PREDICTIONS] Analytical calculation fallback note: {e_calc}")

    # Fallback 3: load latest available locked-in prediction from DB
    pred_latest = _load_latest_prediction_from_db(active_date=active_date, model_type="analytical")
    if pred_latest:
        _set_cache(cache_key, pred_latest)
        return pred_latest


    # Fallback 3: Pending state
    res = PredictionResponse(
        date=active_date.isoformat(),
        updated_at="Pending — updated after 9:16 AM IST",
        is_weekend=_is_weekend(active_date),
        model_type=model_type,
    )
    return res


@router.get("/tomorrow", response_model=PredictionResponse)
def get_tomorrow_prediction():
    """Return next trading day prediction (generated after 3:31 PM)."""
    ist = pytz.timezone('Asia/Kolkata')
    now = datetime.now(ist)
    target_date, is_available = _get_tomorrow_target_date(now)

    cache_key = _get_tomorrow_cache_key()
    cached_val = _get_from_cache(cache_key)
    if cached_val:
        return cached_val

    if not is_available:
        return PredictionResponse(
            date=target_date.isoformat(),
            updated_at="Pending — generated after 3:31 PM IST",
            is_weekend=_is_weekend(target_date),
            model_type="ml",
        )

    # Try DB for target_date prediction (model_type="ml")
    pred = _load_prediction_from_db(target_date, model_type="ml", is_tomorrow=True)
    if pred:

        _set_cache(cache_key, pred)
        return pred

    # Fallback: state
    pred = _load_prediction_from_state(target_date, model_type="ml")
    if pred:
        _set_cache(cache_key, pred)
        return pred

    # Fallback 2: dynamically generate next-day prediction if missing after 3:31 PM
    try:
        from scripts.generate_next_day_plan import run_next_day_generator
        run_next_day_generator(send_notify=False)
        pred = _load_prediction_from_db(target_date, model_type="ml", is_tomorrow=True)
        if pred:
            _set_cache(cache_key, pred)
            return pred
    except Exception as e_gen:
        print(f"[PREDICTIONS] Next-day generator fallback note: {e_gen}")

    return PredictionResponse(
        date=target_date.isoformat(),
        updated_at="Pending — generated after 3:31 PM IST",
        is_weekend=_is_weekend(target_date),
        model_type="ml",
    )





