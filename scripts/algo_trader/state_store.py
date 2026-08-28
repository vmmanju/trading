import csv
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from .config import POSITIONS_FILE, STATE_FILE, _project_root


def load_state():
    # Attempt DB first
    try:
        from sqlalchemy import select

        from app.database import get_db_context
        from app.models import OptionsTraderState

        with get_db_context() as db:
            stmt = select(OptionsTraderState.state_json).where(
                OptionsTraderState.key == "active_state"
            )
            res = db.execute(stmt).scalar()
            if res:
                return json.loads(res)
    except Exception as e:
        print(f"[DB STATE] Warning loading from DB: {e}. Falling back to file.")

    # Fallback to local file
    os.makedirs("data", exist_ok=True)
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"predictions": {}, "open_positions": []}


def save_state(state):
    # Save to DB first
    try:
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        from app.database import get_db_context
        from app.models import OptionsTraderState

        state_str = json.dumps(state)
        with get_db_context() as db:
            insert_stmt = pg_insert(OptionsTraderState).values(
                key="active_state", state_json=state_str, updated_at=datetime.utcnow()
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
    except Exception as e:
        print(f"[DB STATE] Warning saving to DB: {e}")

    # Local file fallback/backup
    os.makedirs("data", exist_ok=True)
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f, indent=4)
    except Exception as e:
        print(f"[FILE STATE] Warning saving to file: {e}")


def log_closed_positions(closed_list):
    # Save to DB first
    history = []
    try:
        from sqlalchemy import select
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        from app.database import get_db_context
        from app.models import OptionsTraderHistory

        with get_db_context() as db:
            stmt = select(OptionsTraderHistory.history_json).where(
                OptionsTraderHistory.key == "positions_history"
            )
            res = db.execute(stmt).scalar()
            if res:
                history = json.loads(res)

            history.extend(closed_list)
            history_str = json.dumps(history)

            insert_stmt = pg_insert(OptionsTraderHistory).values(
                key="positions_history", history_json=history_str, updated_at=datetime.utcnow()
            )
            stmt = insert_stmt.on_conflict_do_update(
                index_elements=["key"],
                set_={
                    OptionsTraderHistory.history_json: insert_stmt.excluded.history_json,
                    OptionsTraderHistory.updated_at: insert_stmt.excluded.updated_at,
                },
            )
            db.execute(stmt)
            db.commit()
    except Exception as e:
        print(f"[DB HISTORY] Warning saving history to DB: {e}")
        # If DB history query failed, load from local file history
        history = []
        if os.path.exists(POSITIONS_FILE):
            try:
                with open(POSITIONS_FILE, "r") as f:
                    history = json.load(f)
            except Exception:
                pass
        history.extend(closed_list)

    # Local file fallback/backup
    os.makedirs("data", exist_ok=True)
    try:
        with open(POSITIONS_FILE, "w") as f:
            json.dump(history, f, indent=4)
    except Exception as e:
        print(f"[FILE HISTORY] Warning saving history to file: {e}")


def log_actionable_trade_plan(date_str, predictions):
    """
    Permanently logs daily 9:16 AM actionable trade plans to SQLite database (core_stocks.db)
    and data/options_trade_plan_history.csv for continuous accuracy testing and model backtesting.
    """
    db_path = str((_project_root / "data" / "history" / "core_stocks.db").resolve())
    csv_path = str((_project_root / "data" / "options_trade_plan_history.csv").resolve())
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. Store in SQLite Database
    try:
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

        rows = []
        for idx_name, pred in predictions.items():
            if idx_name == "IndiaVIX":
                continue
            sig = pred.get("signal", "UNDECIDED")
            conf = pred.get("confidence", "NO TRADE")
            call_s = float(pred.get("call_score", 0.0))
            put_s = float(pred.get("put_score", 0.0))
            margin = abs(call_s - put_s)
            action = "PLAN TRADE" if conf in ["HIGH", "MEDIUM"] else "NO TRADE"
            rows.append((date_str, idx_name, sig, conf, action, call_s, put_s, margin, now_str))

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
            rows,
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[TRADE LOG] SQLite logging exception: {e}")

    # 2. Append to CSV History File
    try:
        os.makedirs("data", exist_ok=True)
        file_exists = os.path.exists(csv_path)
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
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
            for idx_name, pred in predictions.items():
                if idx_name == "IndiaVIX":
                    continue
                sig = pred.get("signal", "UNDECIDED")
                conf = pred.get("confidence", "NO TRADE")
                call_s = float(pred.get("call_score", 0.0))
                put_s = float(pred.get("put_score", 0.0))
                margin = abs(call_s - put_s)
                action = "PLAN TRADE" if conf in ["HIGH", "MEDIUM"] else "NO TRADE"
                writer.writerow(
                    [
                        date_str,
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
        print(f"[TRADE LOG] CSV logging exception: {e}")
