import os
import sys
from datetime import datetime

import pandas as pd

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.next_day_predictor.inference import predict_next_day
from services.notifier import send_whatsapp_message


def format_whatsapp_payload(inference_res: dict) -> str:
    """
    Formats a clean WhatsApp text notification payload for next-day options direction.
    """
    as_of_date = inference_res.get("as_of_date", "N/A")
    preds = inference_res.get("predictions", {})

    msg_lines = [
        "🎯 *NEXT-DAY OPTIONS DIRECTION PREDICTOR*",
        f"📅 *As of Close:* {as_of_date}",
        "⚡ *Target:* Next Trading Session\n",
        "----------------------------------------",
    ]

    signal_emojis = {
        "CALL": "🟢 *BUY CALL (LONG)*",
        "PUT": "🔴 *BUY PUT (SHORT)*",
        "NO_TRADE": "⚪ *NO TRADE (WAIT)*",
    }

    actionable_count = 0

    for idx_name in ["Nifty 50", "Bank Nifty", "Finnifty", "NSE Midcap", "SENSEX"]:
        if idx_name not in preds:
            continue
        p = preds[idx_name]
        sig = p["signal"]
        emoji_str = signal_emojis.get(sig, sig)
        conf_pct = p["confidence"] * 100
        p_call_pct = p["p_call"] * 100
        p_put_pct = p["p_put"] * 100

        if sig != "NO_TRADE":
            actionable_count += 1

        msg_lines.append(f"📊 *{idx_name.upper()}*")
        msg_lines.append(f"   • Signal: {emoji_str}")
        msg_lines.append(
            f"   • Conf: *{conf_pct:.1f}%* (Call: {p_call_pct:.1f}% | Put: {p_put_pct:.1f}%)"
        )
        if p.get("use_bayes") and p.get("bayes_credible_lower") is not None:
            msg_lines.append(
                f"   • 95% Credible Interval: [{p['bayes_credible_lower']*100:.1f}%, {p['bayes_credible_upper']*100:.1f}%]"
            )
        msg_lines.append("")

    msg_lines.append("----------------------------------------")
    if actionable_count > 0:
        msg_lines.append(
            f"💡 *Action Required:* {actionable_count} actionable setup(s) identified before 15:40 IST close!"
        )
    else:
        msg_lines.append(
            "🔒 *Action Required:* All indices below 55% threshold. Stay cash / No positions."
        )

    model_ver = inference_res.get("model_version", "")
    if "ML_Only" in model_ver or not any(p.get("use_bayes") for p in preds.values()):
        engine_label = "3-Day ML Predictor Engine v1"
    else:
        engine_label = "Hybrid ML-Bayes Engine v1"

    msg_lines.append(f"\n_Generated at 15:31 IST by {engine_label}_")
    return "\n".join(msg_lines)


def run_next_day_generator(send_notify: bool = True) -> dict:
    print("=========================================================================")
    print(" GENERATING NEXT-DAY OPTIONS PREDICTION PLAN (15:31 IST FLOW)")
    print("=========================================================================\n")

    res = predict_next_day()
    as_of_date = res["as_of_date"]

    # 1. Save to local CSV history
    out_dir = os.path.join(_project_root, "data")
    os.makedirs(out_dir, exist_ok=True)
    history_csv = os.path.join(out_dir, "options_next_day_predictions_history.csv")

    records = []
    for idx_name, p in res["predictions"].items():
        records.append(
            {
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "as_of_date": as_of_date,
                "index_name": idx_name,
                "signal": p["signal"],
                "confidence": p["confidence"],
                "p_call": p["p_call"],
                "p_put": p["p_put"],
                "bayes_lower": p["bayes_credible_lower"],
                "bayes_upper": p["bayes_credible_upper"],
                "close_price": p["close_price"],
            }
        )

    df_new = pd.DataFrame(records)
    if os.path.exists(history_csv):
        df_old = pd.read_csv(history_csv)
        df_combined = pd.concat([df_old, df_new], ignore_index=True).drop_duplicates(
            subset=["as_of_date", "index_name"], keep="last"
        )
        df_combined.to_csv(history_csv, index=False)
    else:
        df_new.to_csv(history_csv, index=False)

    print(f"[OK] Saved predictions to {history_csv}")

    # 1b. Save next-day predictions to Neon DB (options_predictions & options_trader_state)
    try:
        from datetime import date, timedelta
        import json
        from sqlalchemy import select
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from app.database import get_db_context
        from app.models import OptionsPrediction
        from scripts.algo_trader import load_state, save_state

        cur_d = datetime.strptime(as_of_date, "%Y-%m-%d").date()
        next_d = cur_d + timedelta(days=1)
        while next_d.weekday() >= 5:
            next_d += timedelta(days=1)

        def _map_ml_to_db_record(entry):
            if not entry:
                return {"call_pred": 0.0, "put_pred": 0.0, "signal": "UNDECIDED", "confidence": "NO TRADE", "margin": 0.0}
            sig = entry.get("signal", "NO_TRADE")
            sig_label = "CALL (UP)" if sig == "CALL" else ("PUT (DOWN)" if sig == "PUT" else "NO TRADE")
            p_call = float(entry.get("p_call", 0.5))
            p_put = float(entry.get("p_put", 0.5))
            conf = "HIGH" if entry.get("confidence", 0.5) >= 0.65 else ("MEDIUM" if entry.get("confidence", 0.5) >= 0.55 else "NO TRADE")
            return {
                "call_pred": round(p_call, 4),
                "put_pred": round(p_put, 4),
                "signal": sig_label,
                "confidence": conf,
                "margin": round(abs(p_call - p_put), 4)
            }

        tom_nse50 = _map_ml_to_db_record(res["predictions"].get("Nifty 50"))
        tom_bnk = _map_ml_to_db_record(res["predictions"].get("Bank Nifty"))
        tom_fin = _map_ml_to_db_record(res["predictions"].get("Finnifty"))
        tom_mid = _map_ml_to_db_record(res["predictions"].get("NSE Midcap"))
        tom_sensex = _map_ml_to_db_record(res["predictions"].get("SENSEX"))

        import pytz
        ist = pytz.timezone("Asia/Kolkata")
        now_ist_str = datetime.now(ist).strftime("%Y-%m-%d %I:%M:%S %p IST")

        with get_db_context() as db:
            insert_stmt = pg_insert(OptionsPrediction).values(
                predicted_date=next_d,
                current_ist=now_ist_str,
                factors_json=json.dumps({}),
                nse50_json=json.dumps(tom_nse50),
                midcap_json=json.dumps(tom_mid),
                banknifty_json=json.dumps(tom_bnk),
                sensex_json=json.dumps(tom_sensex),
                finnifty_json=json.dumps(tom_fin),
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
                }
            )
            db.execute(stmt)
            db.commit()

        # Update options_trader_state
        state = load_state()
        state.setdefault("predictions", {})[next_d.isoformat()] = {
            "Nifty 50": {"signal": tom_nse50["signal"], "confidence": tom_nse50["confidence"], "call_score": tom_nse50["call_pred"], "put_score": tom_nse50["put_pred"]},
            "Bank Nifty": {"signal": tom_bnk["signal"], "confidence": tom_bnk["confidence"], "call_score": tom_bnk["call_pred"], "put_score": tom_bnk["put_pred"]},
            "Finnifty": {"signal": tom_fin["signal"], "confidence": tom_fin["confidence"], "call_score": tom_fin["call_pred"], "put_score": tom_fin["put_pred"]},
            "NSE Midcap": {"signal": tom_mid["signal"], "confidence": tom_mid["confidence"], "call_score": tom_mid["call_pred"], "put_score": tom_mid["put_pred"]},
            "SENSEX": {"signal": tom_sensex["signal"], "confidence": tom_sensex["confidence"], "call_score": tom_sensex["call_pred"], "put_score": tom_sensex["put_pred"]},
        }
        save_state(state)
        print(f"[OK] Persisted next-day predictions for {next_d} to Neon Database (options_predictions & state).")
    except Exception as e_db:
        print(f"[WARNING] Failed to persist next-day predictions to Neon Database: {e_db}")

    # 2. Format & Send WhatsApp Payload
    wa_message = format_whatsapp_payload(res)
    print("\n--- WHATSAPP NOTIFICATION PAYLOAD ---")
    try:
        print(wa_message)
    except UnicodeEncodeError:
        print(wa_message.encode("ascii", errors="replace").decode("ascii"))
    print("-------------------------------------\n")

    if send_notify:
        success = send_whatsapp_message(wa_message)
        if success:
            print("[SUCCESS] WhatsApp notification successfully dispatched via chADi Gateway!")
        else:
            print("[WARNING] WhatsApp notification skipped or chADi Gateway unavailable.")

    return res


if __name__ == "__main__":
    run_next_day_generator(send_notify=True)
