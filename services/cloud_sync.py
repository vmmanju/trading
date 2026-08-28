import json
import os
import sqlite3
import sys
import urllib.request
from datetime import datetime

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


def sync_cloud_trade_plans() -> int:
    """
    Connects to Cloud Database (Neon PostgreSQL) or jooju.in Cloud API to fetch all 9:16 AM
    actionable trade plans generated while the laptop was powered off, syncing them cleanly
    into local SQLite DB (core_stocks.db) and CSV history files.
    """
    db_path = os.path.join(_project_root, "data", "history", "core_stocks.db")
    csv_path = os.path.join(_project_root, "data", "options_trade_plan_history.csv")

    print("\n[CLOUD SYNC] Pulling Cloud Run 9:16 AM actionable trade plans to local database...")

    cloud_predictions = []

    # 1. Query Cloud Database (Neon PostgreSQL) if available
    try:
        from sqlalchemy import select

        from app.database import get_db_context
        from app.models import OptionsPrediction, OptionsTraderState

        with get_db_context() as db:
            # Try loading active_state
            try:
                stmt = select(OptionsTraderState.state_json).where(
                    OptionsTraderState.key == "active_state"
                )
                state_json = db.execute(stmt).scalar()
                if state_json:
                    state_data = json.loads(state_json)
                    preds_dict = state_data.get("predictions", {})
                    for p_date, p_val in preds_dict.items():
                        cloud_predictions.append((p_date, p_val))
            except Exception:
                pass

            # Try loading options_predictions
            try:
                stmt2 = select(OptionsPrediction).order_by(OptionsPrediction.predicted_date.desc())
                db_preds = db.execute(stmt2).scalars().all()
                for row in db_preds:
                    p_date_str = row.predicted_date.strftime("%Y-%m-%d")
                    if not any(cp[0] == p_date_str for cp in cloud_predictions):
                        pred_map = {}
                        if row.nse50_json:
                            pred_map["Nifty 50"] = json.loads(row.nse50_json)
                        if row.banknifty_json:
                            pred_map["Bank Nifty"] = json.loads(row.banknifty_json)
                        if row.midcap_json:
                            pred_map["NSE Midcap"] = json.loads(row.midcap_json)
                        if row.sensex_json:
                            pred_map["SENSEX"] = json.loads(row.sensex_json)
                        if pred_map:
                            cloud_predictions.append((p_date_str, pred_map))
            except Exception:
                pass
    except Exception as e:
        print(f"  [NOTICE] Direct PostgreSQL query skipped ({e})")

    # 2. Query Cloud API as fallback
    if not cloud_predictions:
        try:
            url = "https://ai-stock-api-50634892143.us-central1.run.app/api/v1/trading/status"
            headers = {"Authorization": "Bearer supersecretkey123"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:

                if resp.status == 200:
                    api_data = json.loads(resp.read().decode("utf-8"))
                    preds_dict = api_data.get("predictions", {})
                    for p_date, p_val in preds_dict.items():
                        cloud_predictions.append((p_date, p_val))
        except Exception as e:
            print(f"  [NOTICE] Cloud API status fetch: {e}")

    if not cloud_predictions:
        print("  [CLOUD SYNC] No new cloud trade plans found or Cloud DB offline.")
        return 0

    # 3. Sync into local SQLite core_stocks.db
    synced_count = 0
    try:
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS options_trade_plan_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            index_name TEXT NOT NULL,
            signal TEXT NOT NULL,
            confidence TEXT NOT NULL,
            plan_action TEXT NOT NULL,
            call_score REAL,
            put_score REAL,
            margin REAL,
            created_at TEXT NOT NULL,
            UNIQUE(date, index_name)
        );
        """)

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db_rows = []
        for p_date, pred_map in cloud_predictions:
            for idx_name, p_data in pred_map.items():
                if idx_name == "IndiaVIX" or not isinstance(p_data, dict):
                    continue
                sig = p_data.get("signal", "UNDECIDED")
                if "CALL" in sig:
                    sig = "CALL"
                elif "PUT" in sig:
                    sig = "PUT"

                conf = p_data.get("confidence", "NO TRADE")
                call_s = float(p_data.get("call_score", p_data.get("call_pred", 0.0)))
                put_s = float(p_data.get("put_score", p_data.get("put_pred", 0.0)))
                margin = float(p_data.get("margin", abs(call_s - put_s)))
                action = "PLAN TRADE" if conf in ["HIGH", "MEDIUM"] else "NO TRADE"
                db_rows.append(
                    (p_date, idx_name, sig, conf, action, call_s, put_s, margin, now_str)
                )

        if db_rows:
            cur.executemany(
                """
            INSERT INTO options_trade_plan_history (date, index_name, signal, confidence, plan_action, call_score, put_score, margin, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(date, index_name) DO UPDATE SET
                signal=excluded.signal,
                confidence=excluded.confidence,
                plan_action=excluded.plan_action,
                call_score=excluded.call_score,
                put_score=excluded.put_score,
                margin=excluded.margin,
                created_at=excluded.created_at
            """,
                db_rows,
            )
            conn.commit()
            synced_count = len(db_rows)
        conn.close()
    except Exception as e:
        print(f"  [ERROR] Sync to SQLite DB failed: {e}")

    # 4. Append to local CSV options_trade_plan_history.csv
    try:
        os.makedirs(os.path.dirname(csv_path), exist_ok=True)
        file_exists = os.path.exists(csv_path)
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            import csv

            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(
                    [
                        "Date",
                        "Index",
                        "Signal",
                        "Confidence",
                        "Plan_Action",
                        "Call_Score",
                        "Put_Score",
                        "Margin",
                        "Created_At",
                    ]
                )
            for p_date, pred_map in cloud_predictions:
                for idx_name, p_data in pred_map.items():
                    if idx_name == "IndiaVIX" or not isinstance(p_data, dict):
                        continue
                    sig = p_data.get("signal", "UNDECIDED")
                    if "CALL" in sig:
                        sig = "CALL"
                    elif "PUT" in sig:
                        sig = "PUT"
                    conf = p_data.get("confidence", "NO TRADE")
                    call_s = float(p_data.get("call_score", p_data.get("call_pred", 0.0)))
                    put_s = float(p_data.get("put_score", p_data.get("put_pred", 0.0)))
                    margin = float(p_data.get("margin", abs(call_s - put_s)))
                    action = "PLAN TRADE" if conf in ["HIGH", "MEDIUM"] else "NO TRADE"
                    writer.writerow(
                        [
                            p_date,
                            idx_name,
                            sig,
                            conf,
                            action,
                            f"{call_s:.4f}",
                            f"{put_s:.4f}",
                            f"{margin:.4f}",
                            now_str,
                        ]
                    )
    except Exception as e:
        print(f"  [ERROR] CSV sync failed: {e}")

    print(
        f"  [CLOUD SYNC] Successfully synced {synced_count} trade plan records from Cloud to local database."
    )
    return synced_count


if __name__ == "__main__":
    sync_cloud_trade_plans()
