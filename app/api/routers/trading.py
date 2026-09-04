import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security.api_key import APIKeyHeader

from app.config import settings

router = APIRouter(prefix="/trading", tags=["trading"])

API_KEY_NAME = "Authorization"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)


def get_api_key(header_val: str = Depends(api_key_header)):
    if not header_val:
        raise HTTPException(status_code=401, detail="Missing API Key in Authorization header")
    # Handle Bearer format
    token = header_val
    if header_val.startswith("Bearer "):
        token = header_val[7:]

    if token != settings.TRADING_API_KEY:
        raise HTTPException(status_code=403, detail="Invalid API Key")
    return token


def is_trading_holiday(date_str: str) -> tuple[bool, str]:
    from datetime import datetime

    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return False, ""
    if dt.weekday() >= 5:
        return (
            True,
            f"Today ({date_str}) is a weekend ({dt.strftime('%A')}). Stock market is closed.",
        )
    NSE_HOLIDAYS_2026 = {
        "2026-01-26",
        "2026-03-03",
        "2026-03-26",
        "2026-03-31",
        "2026-04-03",
        "2026-04-14",
        "2026-05-01",
        "2026-05-28",
        "2026-06-26",
        "2026-09-14",
        "2026-10-02",
        "2026-10-20",
        "2026-11-10",
        "2026-11-24",
        "2026-12-25",
    }
    if date_str in NSE_HOLIDAYS_2026:
        return True, f"Today ({date_str}) is an NSE Trading Holiday. Stock market is closed."
    return False, ""


@router.get("/status")
def get_trading_status(api_key: str = Depends(get_api_key)):
    from scripts.algo_trader import load_state

    try:
        state = load_state()
        return state
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading state: {e!s}")


@router.post("/scrape_gift_nifty")
def post_scrape_gift_nifty(api_key: str = Depends(get_api_key)):
    from scripts.scrape_gift_nifty import fetch_gift_nifty_quote, update_database_with_gift_nifty

    try:
        quote = fetch_gift_nifty_quote()
        if "error" in quote or not quote.get("close"):
            raise HTTPException(
                status_code=500, detail=f"Scraper error: {quote.get('error', 'No price data')}"
            )
        success = update_database_with_gift_nifty(quote)
        return {"status": "success", "quote": quote, "db_updated": success}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"GIFT Nifty scraping failed: {e!s}")


@router.post("/recalculate")
def post_recalculate(
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    api_key: str = Depends(get_api_key),
):
    from scripts.algo_trader import (
        get_latest_price,
        load_state,
        recalculate_predictions,
        save_state,
    )

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        is_holiday, reason = is_trading_holiday(date_str)
        if is_holiday:
            print(f"[API RECALCULATE] Skipped: {reason}")
            return {"status": "skipped", "message": reason}

        state = load_state()

        # Always recalculate fresh mathematical predictions at 9:16 AM market open
        n50_open = get_latest_price("^NSEI")
        predictions = recalculate_predictions(date_str, today_open=n50_open)
        state.setdefault("predictions", {})[date_str] = predictions
        save_state(state)

        # Cache to options_predictions table for AI Assistant dashboard lock
        try:
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            from app.database import get_db_context
            from app.models import OptionsPrediction

            import pytz

            p_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            ist = pytz.timezone("Asia/Kolkata")
            now_ist_str = datetime.now(ist).strftime("%Y-%m-%d %I:%M:%S %p IST")

            ml_res_today = None
            try:
                from services.same_day_options_predictor.inference import predict_same_day
                ml_res_today = predict_same_day(as_of_date=date_str, use_cache=True)
            except Exception as e_ml_init:
                print(f"[RECALCULATE] Note on same day ML prediction generation: {e_ml_init}")

            def map_to_db_format(pred_data):
                sig = pred_data.get("signal")
                sig_db = "UNDECIDED"
                if "CALL" in str(sig).upper():
                    sig_db = "CALL (UP)"
                elif "PUT" in str(sig).upper():
                    sig_db = "PUT (DOWN)"
                elif sig == "NO_TRADE" or sig == "NO TRADE":
                    sig_db = "NO TRADE"
                call_s = float(pred_data.get("call_score", pred_data.get("call_pred", 0.0)))
                put_s = float(pred_data.get("put_score", pred_data.get("put_pred", 0.0)))
                margin_val = abs(call_s - put_s)
                conf = pred_data.get("confidence", "LOW")
                reason = pred_data.get("no_trade_reason", pred_data.get("reason"))
                if not reason and conf == "NO TRADE":
                    if pred_data.get("model_agreement") is False:
                        ml_dir = pred_data.get("ml_direction", "Opposite")
                        reason = f"Dual-Model Disagreement: Math model ({sig}) disagreed with ML model ({ml_dir})"
                    elif margin_val < 0.10:
                        reason = f"Insufficient Edge: Directional margin ({margin_val:.4f}) below threshold"
                    else:
                        reason = "Trade suppressed: S&R breakout/support risk threshold"
                return {
                    "call_pred": call_s,
                    "put_pred": put_s,
                    "signal": sig_db,
                    "confidence": conf,
                    "margin": margin_val,
                    "no_trade_reason": reason,
                }


            nse50_db = map_to_db_format(predictions.get("Nifty 50", {}))
            bnk_db = map_to_db_format(predictions.get("Bank Nifty", {}))
            fin_db = map_to_db_format(predictions.get("Finnifty", {}))
            mid_db = map_to_db_format(predictions.get("NSE Midcap", {}))
            sensex_db = map_to_db_format(predictions.get("SENSEX", {}))

            with get_db_context() as db:
                insert_stmt = pg_insert(OptionsPrediction).values(
                    predicted_date=p_date,
                    current_ist=now_ist_str,
                    factors_json=json.dumps({"ml_challenger": ml_res_today} if ml_res_today else {}),
                    nse50_json=json.dumps(nse50_db),
                    midcap_json=json.dumps(mid_db),
                    banknifty_json=json.dumps(bnk_db),
                    sensex_json=json.dumps(sensex_db),
                    finnifty_json=json.dumps(fin_db),
                )
                stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["predicted_date"],
                    set_={
                        OptionsPrediction.current_ist: insert_stmt.excluded.current_ist,
                        OptionsPrediction.factors_json: insert_stmt.excluded.factors_json,
                        OptionsPrediction.nse50_json: insert_stmt.excluded.nse50_json,
                        OptionsPrediction.midcap_json: insert_stmt.excluded.midcap_json,
                        OptionsPrediction.banknifty_json: insert_stmt.excluded.banknifty_json,
                        OptionsPrediction.sensex_json: insert_stmt.excluded.sensex_json,
                        OptionsPrediction.finnifty_json: insert_stmt.excluded.finnifty_json,
                    },
                )
                db.execute(stmt)
                db.commit()
                print(
                    f"[API RECALCULATE] Successfully cached predictions in options_predictions table for {date_str} at {now_ist_str}."
                )

        except Exception as e_db:
            print(f"[API RECALCULATE WARNING] Failed to cache to options_predictions table: {e_db}")

        # Update active_state predictions in options_trader_state table to lock in opening signals
        try:
            from scripts.algo_trader import load_state, save_state

            state = load_state()
            state.setdefault("predictions", {})[date_str] = predictions
            state["cancelled_indices"] = []
            save_state(state)
            print(
                f"[API RECALCULATE] Successfully updated active_state predictions and reset cancelled_indices for {date_str}."
            )
        except Exception as e_state:
            print(f"[API RECALCULATE WARNING] Failed to update active_state predictions: {e_state}")

        # Invalidate API cache immediately
        try:
            from app.api.routers.predictions import clear_predictions_cache
            clear_predictions_cache()
        except Exception:
            pass

        # Send WhatsApp Notification
        try:
            from services.notifier import send_whatsapp_message

            def format_index_line(name, pred):
                sig = pred.get("signal", "UNDECIDED")
                raw_conf = pred.get("raw_confidence") or pred.get("confidence", "LOW")
                conf_label = raw_conf.title() if raw_conf in ["HIGH", "MEDIUM", "LOW"] else str(raw_conf).title()
                final_conf = pred.get("confidence", "NO TRADE")
                s1 = pred.get("s1")
                r1 = pred.get("r1")
                reason = pred.get("no_trade_reason")

                is_trade = (final_conf in ["HIGH", "MEDIUM"]) and (final_conf != "NO TRADE")
                action = "TRADE" if is_trade else "NO TRADE"

                if not is_trade:
                    if not reason:
                        if s1 is not None and "PUT" in sig:
                            reason = f"Bounce because of support (S1: {int(round(s1)):,})"
                        elif r1 is not None and "CALL" in sig:
                            reason = f"Below breakout resistance (R1: {int(round(r1)):,})"
                        else:
                            reason = "Directional margin below edge threshold"
                    return f"• *{name}*: {sig}, {conf_label}, {action}, {reason}"
                else:
                    return f"• *{name}*: {sig}, {conf_label}, {action}"

            n50_line = format_index_line("Nifty 50", predictions.get("Nifty 50", {}))
            bnk_line = format_index_line("Bank Nifty", predictions.get("Bank Nifty", {}))
            fin_line = format_index_line("Finnifty", predictions.get("Finnifty", {}))
            mid_line = format_index_line("NSE Midcap", predictions.get("NSE Midcap", {}))
            sensex_line = format_index_line("SENSEX", predictions.get("SENSEX", {}))
            vix_val = predictions.get("IndiaVIX") or 16.0

            msg = (
                f"📊 *Today's Signals (Analytical Model)*\n"
                f"Date: {date_str}\n"
                f"India VIX: {vix_val:.2f}\n\n"
                f"{n50_line}\n"
                f"{bnk_line}\n"
                f"{fin_line}\n"
                f"{mid_line}\n"
                f"{sensex_line}\n\n"
                f"_Generated at 09:16 IST by Mathematical Tail Factor Model_"
            )
            send_whatsapp_message(msg)


            # ── DISPATCH ML CHALLENGER NOTIFICATION VIA CHADI GATEWAY ──
            try:
                from services.same_day_options_predictor.inference import predict_same_day

                ml_res = predict_same_day(as_of_date=date_str, use_cache=True)
                if ml_res and "predictions" in ml_res:
                    ml_preds = ml_res["predictions"]
                    ml_lines = [
                        "🧪 *ML Challenger Shadow Mode (Same-Day T)*",
                        f"Date: {date_str}",
                        "",
                    ]
                    for idx_name, p in ml_preds.items():
                        direction = p.get("direction", "N/A")
                        conf = p.get("confidence", 0.0)
                        sig = p.get("signal", "NO_TRADE")
                        ml_lines.append(
                            f"• *{idx_name}*: {direction} | Conf: {conf*100:.1f}% ({sig})"
                        )
                    ml_lines.append(
                        "\n_Informational shadow prediction — trading calls use mathematical model._"
                    )
                    send_whatsapp_message("\n".join(ml_lines))
            except Exception as e_ml_msg:
                print(f"[WARNING] ML Challenger notification failed: {e_ml_msg}")
        except Exception as e_msg:
            print(f"[WARNING] Recalculation notification failed: {e_msg}")

        return {
            "status": "success",
            "date": date_str,
            "predictions": predictions,
            "message": "Recalculation completed successfully.",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Recalculation failed: {e!s}")


@router.post("/enter")
def post_enter(
    signal_type: str = Query(..., pattern="^(CALL|PUT)$"),
    index_type: str = Query(
        None, pattern="^(Nifty 50|Bank Nifty|NSE Midcap)$", description="Filter by index name"
    ),
    confidence_level: str = Query(
        None, pattern="^(HIGH|MEDIUM)$", description="Filter by confidence level"
    ),
    live: bool = Query(False, description="Set to True to place live broker orders"),
    api_key: str = Depends(get_api_key),
):
    from scripts.algo_trader import (
        execute_entry,
        get_latest_price,
        load_state,
        recalculate_predictions,
        save_state,
    )

    try:
        today_str = datetime.today().strftime("%Y-%m-%d")
        is_holiday, reason = is_trading_holiday(today_str)
        if is_holiday and live:
            print(f"[API ENTER] Skipped: {reason}")
            return {"status": "skipped", "message": reason}

        import random
        import time

        state = load_state()
        predictions = state.setdefault("predictions", {}).get(today_str)
        is_valid = isinstance(predictions, dict) and any(
            idx in predictions for idx in ["Nifty 50", "Bank Nifty", "NSE Midcap"]
        )

        retries = 0
        while not is_valid and retries < 3:
            print(
                f"[API ENTER] Predictions missing for {today_str}. Retrying state load ({retries+1}/3)..."
            )
            time.sleep(random.uniform(0.5, 1.5))
            state = load_state()
            predictions = state.setdefault("predictions", {}).get(today_str)
            is_valid = isinstance(predictions, dict) and any(
                idx in predictions for idx in ["Nifty 50", "Bank Nifty", "NSE Midcap"]
            )
            retries += 1

        cancelled_indices = state.setdefault("cancelled_indices", [])
        if index_type and index_type in cancelled_indices:
            msg = (
                f"⚠️ [API ENTER] Skipped: Scheduled entry for {index_type} is CANCELLED for today."
            )
            print(msg)
            return {"status": "skipped", "message": msg}

        predictions = state.setdefault("predictions", {}).get(today_str)
        is_valid = isinstance(predictions, dict) and any(
            idx in predictions for idx in ["Nifty 50", "Bank Nifty", "NSE Midcap"]
        )
        if not is_valid:
            n50_open = get_latest_price("^NSEI")
            predictions = recalculate_predictions(today_str, today_open=n50_open)
            state.setdefault("predictions", {})[today_str] = predictions

        new_positions = execute_entry(
            predictions,
            today_str,
            live=live,
            signal_type=signal_type,
            index_type=index_type,
            confidence_level=confidence_level,
        )
        state["open_positions"].extend(new_positions)
        save_state(state)

        return {"status": "success", "entered_positions": len(new_positions), "live": live}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Entry execution failed: {e!s}")


@router.post("/exit")
def post_exit(
    signal_type: str = Query(..., pattern="^(CALL|PUT)$"),
    index_type: str = Query(
        None, pattern="^(Nifty 50|Bank Nifty|NSE Midcap)$", description="Filter by index name"
    ),
    live: bool = Query(False, description="Set to True to place live broker orders"),
    api_key: str = Depends(get_api_key),
):
    from scripts.algo_trader import (
        execute_exit,
        load_state,
        log_closed_positions,
        save_state,
        sync_positions_with_broker,
    )

    try:
        today_str = datetime.today().strftime("%Y-%m-%d")
        is_holiday, reason = is_trading_holiday(today_str)
        if is_holiday and live:
            print(f"[API EXIT] Skipped: {reason}")
            return {"status": "skipped", "message": reason}

        state = load_state()
        cancelled_indices = state.setdefault("cancelled_indices", [])
        if index_type and index_type in cancelled_indices:
            msg = f"⚠️ [API EXIT] Skipped: Scheduled exit for {index_type} is CANCELLED for today."
            print(msg)
            return {"status": "skipped", "message": msg}

        sync_positions_with_broker(state, live=live)
        save_state(state)

        if not state["open_positions"]:
            return {"status": "skipped", "message": "No open positions to exit"}

        # Segregate positions by signal and index if specified
        to_close = []
        to_keep = []
        for pos in state["open_positions"]:
            match_sig = pos.get("Signal") == signal_type
            match_idx = (not index_type) or (
                (
                    index_type.lower() == "nse midcap"
                    and pos.get("Index", "").lower() in ["nse midcap", "nifty midcap 50"]
                )
                or (pos.get("Index", "").lower() == index_type.lower())
            )
            if match_sig and match_idx:
                to_close.append(pos)
            else:
                to_keep.append(pos)

        if not to_close:
            filter_desc = [f"signal: {signal_type}"]
            if index_type:
                filter_desc.append(f"index: {index_type}")
            return {
                "status": "skipped",
                "message": f"No open positions to exit for: {', '.join(filter_desc)}",
            }

        closed = execute_exit(to_close, live=live, signal_type=signal_type, index_type=index_type)
        log_closed_positions(closed)

        # Keep track of positions that failed to close so they are not lost from DB state
        closed_tokens = {str(c.get("Token")) for c in closed}
        failed_to_close = [p for p in to_close if str(p.get("Token")) not in closed_tokens]

        state["open_positions"] = to_keep + failed_to_close
        save_state(state)

        return {"status": "success", "closed_positions": len(closed), "live": live}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Exit execution failed: {e!s}")


@router.post("/eod-safety-exit")
def post_eod_safety_exit(
    live: bool = Query(False, description="Set to True to place live broker orders"),
    api_key: str = Depends(get_api_key),
):
    from scripts.algo_trader import execute_eod_safety_sweep

    try:
        today_str = datetime.today().strftime("%Y-%m-%d")
        is_holiday, reason = is_trading_holiday(today_str)
        if is_holiday and live:
            print(f"[API EOD SAFETY SWEEP] Skipped: {reason}")
            return {"status": "skipped", "message": reason}

        closed = execute_eod_safety_sweep(live=live)
        return {"status": "success", "closed_positions": len(closed), "live": live}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"EOD safety sweep failed: {e!s}")


@router.post("/session")
def post_session(
    session_token: str = Query(..., description="The new HDFC Access Token"),
    api_key: str = Depends(get_api_key),
):
    try:
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        from app.database import get_db_context
        from app.models import OptionsTraderState

        state_str = json.dumps(
            {"session_token": session_token, "updated_at": datetime.utcnow().isoformat()}
        )
        with get_db_context() as db:
            insert_stmt = pg_insert(OptionsTraderState).values(
                key="hdfc_session", state_json=state_str, updated_at=datetime.utcnow()
            )
            stmt = insert_stmt.on_conflict_do_update(
                index_elements=["key"],
                set_={
                    OptionsTraderState.state_json: insert_stmt.excluded.state_json,
                    OptionsTraderState.updated_at: insert_stmt.excluded.updated_at,
                },
            )
            db.execute(stmt)
            db.commit()
        return {
            "status": "success",
            "message": "HDFC Session Token updated successfully in database",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update session token: {e!s}")


@router.post("/webhook/chadi")
def chadi_webhook(payload: dict):
    """
    Receives forwarded WhatsApp messages from chADi and executes trading commands.
    """
    text = payload.get("text", "").strip().upper()
    from_phone = payload.get("from", "")

    from services.notifier import send_whatsapp_message

    try:
        parts = text.split()
        if not parts:
            return {"status": "ignored"}

        cmd = parts[0]

        # Determine if the second word is a number (the amount)
        amount = "1"
        target_parts = parts[1:]
        if len(parts) > 1 and parts[1].isdigit():
            amount = parts[1]
            target_parts = parts[2:]

        raw_target = " ".join(target_parts).upper()

        target_index = "UNKNOWN"
        if "MIDCAP" in raw_target:
            target_index = "NSE Midcap"
        elif "BANK" in raw_target:
            target_index = "Bank Nifty"
        elif "NIFTY" in raw_target:
            target_index = "Nifty 50"

        if cmd == "CANCEL":
            from scripts.algo_trader import (
                cancel_broker_orders_for_index,
                cancel_hdfc_order,
                load_state,
                save_state,
            )

            state = load_state()
            cancelled_indices = state.setdefault("cancelled_indices", [])
            if target_index not in cancelled_indices:
                cancelled_indices.append(target_index)
            today_str = datetime.today().strftime("%Y-%m-%d")
            if today_str in state.get("predictions", {}):
                if target_index in state.setdefault("predictions", {}).get(today_str, {}):
                    state.setdefault("predictions", {})[today_str][target_index][
                        "confidence"
                    ] = "CANCELLED"
            save_state(state)

            canceled_count = 0
            for pos in state.get("open_positions", []):
                if pos.get("Index") == target_index:
                    for order_key in ["Live_Order_ID", "Exit_Order_ID"]:
                        order_id = pos.get(order_key)
                        if order_id and order_id not in [
                            "EXTERNAL_SYNC",
                            "MOCK_ORDER_123456",
                            "EXPIRED_WORTHLESS",
                            "MANUAL_EXIT",
                        ]:
                            res = cancel_hdfc_order(order_id)
                            if res.get("status") == "SUCCESS":
                                canceled_count += 1

            broker_cancelled = cancel_broker_orders_for_index(target_index)
            total_cancelled = max(canceled_count, broker_cancelled)

            msg = (
                f"✅ Received command to CANCEL {target_index} from {from_phone}.\n"
                f"• Pending orders cancelled: {total_cancelled}\n"
                f"• Scheduled entry and exit trades for {target_index} are now DISABLED for today."
            )
            send_whatsapp_message(msg)
            return {"status": "success", "action": "cancel", "index": target_index}

        elif cmd == "BUY":
            from scripts.algo_trader import (
                execute_entry,
                get_latest_price,
                load_state,
                recalculate_predictions,
                save_state,
            )

            today_str = datetime.today().strftime("%Y-%m-%d")
            state = load_state()
            predictions = state.setdefault("predictions", {}).get(today_str)
            is_valid = isinstance(predictions, dict) and any(
                idx in predictions for idx in ["Nifty 50", "Bank Nifty", "NSE Midcap"]
            )
            if not is_valid:
                n50_open = get_latest_price("^NSEI")
                predictions = recalculate_predictions(today_str, today_open=n50_open)
                state.setdefault("predictions", {})[today_str] = predictions

            new_positions = execute_entry(
                predictions, today_str, live=True, index_type=target_index
            )
            state["open_positions"].extend(new_positions)
            save_state(state)

            msg = f"✅ Received command to {cmd} {amount} lots of {target_index}. Successfully routed {len(new_positions)} live orders to HDFC."
            send_whatsapp_message(msg)
            return {"status": "success", "entered_positions": len(new_positions), "live": True}

        elif cmd == "SELL":
            from scripts.algo_trader import (
                execute_exit,
                load_state,
                log_closed_positions,
                save_state,
                sync_positions_with_broker,
            )

            state = load_state()
            sync_positions_with_broker(state, live=True)

            to_close = []
            to_keep = []
            for pos in state.get("open_positions", []):
                if pos.get("Index") == target_index:
                    to_close.append(pos)
                else:
                    to_keep.append(pos)

            closed = execute_exit(to_close, live=True, index_type=target_index)
            log_closed_positions(closed)
            state["open_positions"] = to_keep
            save_state(state)

            msg = f"✅ Received command to {cmd} {amount} lots of {target_index}. Successfully closed {len(closed)} live orders via HDFC."
            send_whatsapp_message(msg)
            return {
                "status": "success",
                "closed_positions": len(closed),
                "live": True,
                "index": target_index,
            }

        elif cmd in ["HI", "HELLO", "HEY", "START", "TEST", "PING", "GM", "MORNING", "WAKE"]:
            msg = "👋 WhatsApp connection established! The 24-hour alert window is now open."
            send_whatsapp_message(msg)
            return {"status": "connection_established"}

        else:
            msg = "❓ Unknown command. Try: CANCEL [NIFTY/BANKNIFTY/MIDCAP] or BUY [LOTS] [INDEX]."
            send_whatsapp_message(msg)
            return {"status": "unknown_command"}

    except Exception as e:
        send_whatsapp_message(f"❌ Error processing command: {e!s}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/next-day-predict")
def post_next_day_predict(
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    send_notify: bool = Query(True, description="Whether to dispatch WhatsApp notification"),
    api_key: str = Depends(get_api_key),
):
    """
    15:31 IST Cloud Scheduler Endpoint:
    Generates real-time predictions for tomorrow's option direction across 4 indices
    and dispatches WhatsApp notification relay.
    """
    from scripts.generate_next_day_plan import run_next_day_generator

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        is_holiday, reason = is_trading_holiday(date_str)
        if is_holiday:
            print(f"[API NEXT-DAY PREDICT] Skipped: {reason}")
            return {"status": "skipped", "message": reason}

        result = run_next_day_generator(send_notify=send_notify)

        try:
            from app.api.routers.predictions import clear_predictions_cache
            clear_predictions_cache()
        except Exception:
            pass

        return {
            "status": "success",
            "as_of_date": result.get("as_of_date"),
            "model_version": result.get("model_version"),
            "predictions": result.get("predictions"),
        }
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Next-day prediction error: {e!s}")


@router.post("/recommendation")
def post_recommendation(
    time_window: str = Query("0915", description="Intraday checkpoint window (0915, 0930, 1245)"),
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    send_notify: bool = Query(True, description="Whether to dispatch WhatsApp notification via chADi"),
    api_key: str = Depends(get_api_key),
):
    """
    Intraday Trade Recommendation Endpoint (09:15, 09:30, 12:45 IST):
    Evaluates market regime, gap size, exhaustion traps, and reversal timing,
    then dispatches actionable manual trade guidance via WhatsApp.
    """
    from services.recommendation_engine import run_and_notify_recommendation

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        is_holiday, reason = is_trading_holiday(date_str)
        if is_holiday:
            print(f"[API RECOMMENDATION] Skipped: {reason}")
            return {"status": "skipped", "message": reason}

        res = run_and_notify_recommendation(
            time_window=time_window,
            date_str=date_str,
            send_notify=send_notify,
        )
        return {
            "status": "success",
            "time_window": res.get("time_window"),
            "time_label": res.get("time_label"),
            "date": res.get("date_str"),
            "notification_sent": res.get("notification_sent"),
            "indices": res.get("indices"),
        }
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Recommendation error: {e!s}")


# =====================================================================
# REAL-TIME PAPER TRADING ENGINE (BSM + LIVE HDFC INTEGRATION)
# =====================================================================


@router.post("/paper_trade/entry")
def post_paper_trade_entry(
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    api_key: str = Depends(get_api_key),
):
    """
    09:16 AM Entry Execution:
    Calculates expected moves, runs BSM valuation, selects best strikes (>5%, >10%),
    and enters paper trades in DB.
    """
    from services.paper_trader import execute_morning_entry

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        is_holiday, reason = is_trading_holiday(date_str)
        if is_holiday:
            return {"status": "skipped", "message": reason}

        res = execute_morning_entry(date_str=date_str, target_pcts=[0.05, 0.10])
        return res
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Paper Trade Entry error: {e!s}")


@router.post("/paper_trade/reassess")
def post_paper_trade_reassess(
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    api_key: str = Depends(get_api_key),
):
    """
    Intraday Reassessment Checkpoint (09:30, 10:00, 10:30, ..., 14:30):
    Fetches open paper trades, queries live LTP from HDFC, and closes on profit target.
    """
    from services.paper_trader import reassess_open_trades

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        is_holiday, reason = is_trading_holiday(date_str)
        if is_holiday:
            return {"status": "skipped", "message": reason}

        res = reassess_open_trades(date_str=date_str)
        return res
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Paper Trade Reassess error: {e!s}")


@router.post("/paper_trade/close_eod")
def post_paper_trade_close_eod(
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    api_key: str = Depends(get_api_key),
):
    """
    14:30 PM EOD Closure:
    Closes all remaining open paper trades at current market LTP.
    """
    from services.paper_trader import force_close_eod

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        is_holiday, reason = is_trading_holiday(date_str)
        if is_holiday:
            return {"status": "skipped", "message": reason}

        res = force_close_eod(date_str=date_str)
        return res
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Paper Trade Close EOD error: {e!s}")


@router.get("/paper_trade/report")
def get_paper_trade_report(
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    api_key: str = Depends(get_api_key),
):
    """
    Retrieves daily performance report for paper trades on a given date.
    """
    from services.paper_trader import get_daily_report

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        res = get_daily_report(date_str=date_str)
        return res
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Paper Trade Report error: {e!s}")


@router.get("/paper_trade/history")
def get_paper_trade_history(
    limit: int = Query(500, description="Max records to return"),
    start_date: str = Query(None, description="Optional start ISO date string"),
    api_key: str = Depends(get_api_key),
):
    """
    Retrieves full historical paper trades across all dates for synchronization and analytics.
    """
    from services.paper_trader import get_all_paper_trades

    try:
        trades = get_all_paper_trades(limit=limit, start_date=start_date)
        return {
            "total_records": len(trades),
            "trades": trades,
        }
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Paper Trade History error: {e!s}")


@router.post("/intraday/sniper_3pm")
@router.post("/3pm_sniper")
def post_3pm_sniper(
    date_str: str = Query(None, description="ISO Date string, defaults to today"),
    send_notify: bool = Query(True, description="Whether to dispatch WhatsApp notification via chADi"),
    api_key: str = Depends(get_api_key),
):
    """
    14:59 IST 3 PM Momentum Sniper Checkpoint:
    Evaluates 14:45-14:59 pre-3PM window on today's 0DTE expiry index,
    identifying explosive momentum continuation opportunities vs false traps,
    and dispatches actionable trade advisory via WhatsApp/Telegram.
    """
    from services.intraday_sniper import run_and_notify_3pm_sniper

    try:
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        is_holiday, reason = is_trading_holiday(date_str)
        if is_holiday:
            return {"status": "skipped", "message": reason}

        res = run_and_notify_3pm_sniper(date_str=date_str, send_notify=send_notify)
        return res
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"3 PM Sniper error: {e!s}")

