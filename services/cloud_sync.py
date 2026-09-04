"""Cloud Synchronization Engine.

Connects to Cloud Database (Neon PostgreSQL) or jooju.in Cloud API to fetch:
1. 09:16 AM Actionable Trade Plans (options_trade_plan_history)
2. Live Intraday Paper Trades (live_paper_trades)
3. Daily Model Predictions (options_predictions & options_prediction_accuracy)

Syncs them cleanly into the local SQLite database (core_stocks.db) and CSV history files.
"""

import csv
import json
import os
import sqlite3
import sys
import urllib.request
from datetime import datetime
from typing import Any, Optional

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from app.config import settings

CLOUD_API_BASE_URL = getattr(
    settings,
    "TRADING_API_URL",
    "https://ai-stock-api-50634892143.us-central1.run.app",
).rstrip("/")
CLOUD_API_KEY = getattr(settings, "TRADING_API_KEY", "supersecretkey123")


def get_cloud_db_engine():
    """
    Returns a connected SQLAlchemy Engine to Cloud Neon PostgreSQL, or None if unavailable.
    """
    from dotenv import load_dotenv

    load_dotenv()

    cloud_url = (
        os.environ.get("NEON_URL")
        or getattr(settings, "NEON_URL", None)
        or os.environ.get("DATABASE_URL")
    )
    if not cloud_url or "postgresql" not in cloud_url:
        return None

    try:
        from sqlalchemy import create_engine

        engine = create_engine(
            cloud_url.strip(),
            pool_pre_ping=True,
            echo=False,
            connect_args={"connect_timeout": 5},
        )
        with engine.connect() as conn:
            pass
        return engine
    except Exception as e:
        print(f"  [NOTICE] Direct Neon PostgreSQL connection failed ({e})")
        return None


def sync_cloud_paper_trades() -> int:
    """
    Pulls all executed paper trades from Cloud Neon DB (or Cloud Run API)
    into local SQLite core_stocks.db (live_paper_trades table) and CSV.
    """
    db_path = os.path.join(_project_root, "data", "history", "core_stocks.db")
    csv_path = os.path.join(_project_root, "data", "live_paper_trades_history.csv")

    print("\n[CLOUD SYNC] Pulling Cloud Run live paper trades to local database...")

    paper_trades = []

    # 1. Try Direct Query on Cloud Neon PostgreSQL
    engine = get_cloud_db_engine()
    if engine:
        try:
            from sqlalchemy import select
            from sqlalchemy.orm import Session
            from app.models import LivePaperTrade

            with Session(engine) as session:
                stmt = select(LivePaperTrade).order_by(
                    LivePaperTrade.date.asc(), LivePaperTrade.id.asc()
                )
                db_trades = session.execute(stmt).scalars().all()
                for t in db_trades:
                    paper_trades.append(
                        {
                            "id": t.id,
                            "date": t.date.isoformat() if t.date else None,
                            "index_name": t.index_name,
                            "signal": t.signal,
                            "strike": float(t.strike),
                            "option_type": t.option_type,
                            "security_id": t.security_id,
                            "bsm_expected_exit_price": (
                                float(t.bsm_expected_exit_price)
                                if t.bsm_expected_exit_price is not None
                                else None
                            ),
                            "entry_time": t.entry_time,
                            "entry_price": (
                                float(t.entry_price) if t.entry_price is not None else None
                            ),
                            "exit_time": t.exit_time,
                            "exit_price": float(t.exit_price) if t.exit_price is not None else None,
                            "target_threshold": float(t.target_threshold),
                            "status": t.status,
                            "pnl_pct": float(t.pnl_pct) if t.pnl_pct is not None else None,
                            "created_at": (
                                t.created_at.strftime("%Y-%m-%d %H:%M:%S")
                                if t.created_at
                                else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            ),
                        }
                    )
            print(f"  [CLOUD SYNC] Fetched {len(paper_trades)} paper trades directly from Neon DB.")
        except Exception as e:
            print(f"  [NOTICE] Direct query of live_paper_trades failed: {e}")

    # 2. Query Cloud API as Fallback
    if not paper_trades:
        try:
            url = f"{CLOUD_API_BASE_URL}/api/v1/trading/paper_trade/history?limit=500"
            headers = {"Authorization": f"Bearer {CLOUD_API_KEY}"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    api_data = json.loads(resp.read().decode("utf-8"))
                    paper_trades = api_data.get("trades", [])
                    print(f"  [CLOUD SYNC] Fetched {len(paper_trades)} paper trades via Cloud API.")
        except Exception as e:
            print(f"  [NOTICE] Cloud API paper trade fetch failed: {e}")

    if not paper_trades:
        print("  [CLOUD SYNC] No cloud paper trades retrieved.")
        return 0

    # 3. Sync into local SQLite core_stocks.db
    synced_count = 0
    try:
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()

        cur.execute("""
        CREATE TABLE IF NOT EXISTS live_paper_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date DATE NOT NULL,
            index_name VARCHAR(64) NOT NULL,
            signal VARCHAR(32) NOT NULL,
            strike FLOAT NOT NULL,
            option_type VARCHAR(8) NOT NULL,
            security_id VARCHAR(64),
            bsm_expected_exit_price FLOAT,
            entry_time VARCHAR(64),
            entry_price FLOAT,
            exit_time VARCHAR(64),
            exit_price FLOAT,
            target_threshold FLOAT NOT NULL,
            status VARCHAR(32) NOT NULL,
            pnl_pct FLOAT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        """)

        db_rows = [
            (
                t["id"],
                t["date"],
                t["index_name"],
                t["signal"],
                t["strike"],
                t["option_type"],
                t.get("security_id"),
                t.get("bsm_expected_exit_price"),
                t.get("entry_time"),
                t.get("entry_price"),
                t.get("exit_time"),
                t.get("exit_price"),
                t["target_threshold"],
                t["status"],
                t.get("pnl_pct"),
                t.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            for t in paper_trades
        ]

        cur.executemany(
            """
        INSERT INTO live_paper_trades (
            id, date, index_name, signal, strike, option_type, security_id,
            bsm_expected_exit_price, entry_time, entry_price, exit_time, exit_price,
            target_threshold, status, pnl_pct, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            date=excluded.date,
            index_name=excluded.index_name,
            signal=excluded.signal,
            strike=excluded.strike,
            option_type=excluded.option_type,
            security_id=excluded.security_id,
            bsm_expected_exit_price=excluded.bsm_expected_exit_price,
            entry_time=excluded.entry_time,
            entry_price=excluded.entry_price,
            exit_time=excluded.exit_time,
            exit_price=excluded.exit_price,
            target_threshold=excluded.target_threshold,
            status=excluded.status,
            pnl_pct=excluded.pnl_pct,
            created_at=excluded.created_at
        """,
            db_rows,
        )
        conn.commit()
        synced_count = len(db_rows)
        conn.close()
    except Exception as e:
        print(f"  [ERROR] Syncing paper trades to SQLite DB failed: {e}")

    # 4. Write to local CSV
    try:
        os.makedirs(os.path.dirname(csv_path), exist_ok=True)
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "ID",
                    "Date",
                    "Index",
                    "Signal",
                    "Strike",
                    "Option_Type",
                    "Target_Threshold",
                    "Entry_Time",
                    "Entry_Price",
                    "Exit_Time",
                    "Exit_Price",
                    "PnL_Pct",
                    "Status",
                    "Created_At",
                ]
            )
            for t in paper_trades:
                writer.writerow(
                    [
                        t["id"],
                        t["date"],
                        t["index_name"],
                        t["signal"],
                        t["strike"],
                        t["option_type"],
                        f"{t['target_threshold']:.0%}",
                        t.get("entry_time", ""),
                        f"{t['entry_price']:.2f}" if t.get("entry_price") is not None else "",
                        t.get("exit_time", ""),
                        f"{t['exit_price']:.2f}" if t.get("exit_price") is not None else "",
                        (
                            f"{t['pnl_pct']:+.2%}"
                            if t.get("pnl_pct") is not None
                            else ""
                        ),
                        t["status"],
                        t.get("created_at", ""),
                    ]
                )
    except Exception as e:
        print(f"  [ERROR] Writing paper trades CSV failed: {e}")

    print(
        f"  [CLOUD SYNC] Successfully synced {synced_count} live paper trade records to local SQLite and CSV."
    )
    return synced_count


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

    # 1. Query Cloud Database (Neon PostgreSQL) directly if available
    engine = get_cloud_db_engine()
    if engine:
        try:
            from sqlalchemy import select
            from sqlalchemy.orm import Session
            from app.models import OptionsPrediction, OptionsTraderState

            with Session(engine) as db:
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
                    stmt2 = select(OptionsPrediction).order_by(
                        OptionsPrediction.predicted_date.desc()
                    )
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
            print(f"  [CLOUD SYNC] Loaded {len(cloud_predictions)} trade plan dates from Neon DB.")
        except Exception as e:
            print(f"  [NOTICE] Direct PostgreSQL query skipped ({e})")

    # 2. Query Cloud API as fallback
    if not cloud_predictions:
        try:
            url = f"{CLOUD_API_BASE_URL}/api/v1/trading/status"
            headers = {"Authorization": f"Bearer {CLOUD_API_KEY}"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    api_data = json.loads(resp.read().decode("utf-8"))
                    preds_dict = api_data.get("predictions", {})
                    for p_date, p_val in preds_dict.items():
                        cloud_predictions.append((p_date, p_val))
            print(f"  [CLOUD SYNC] Loaded {len(cloud_predictions)} trade plan dates from Cloud API.")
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


def sync_cloud_predictions() -> int:
    """
    Syncs full options_predictions rows from Neon DB to local SQLite core_stocks.db.
    """
    db_path = os.path.join(_project_root, "data", "history", "core_stocks.db")
    engine = get_cloud_db_engine()
    if not engine:
        return 0

    print("\n[CLOUD SYNC] Pulling options_predictions from Cloud Neon DB...")
    synced = 0
    try:
        from sqlalchemy import select
        from sqlalchemy.orm import Session
        from app.models import OptionsPrediction

        with Session(engine) as session:
            stmt = select(OptionsPrediction).order_by(OptionsPrediction.predicted_date.asc())
            rows = session.execute(stmt).scalars().all()
            if not rows:
                return 0

            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            cur.execute("""
            CREATE TABLE IF NOT EXISTS options_predictions (
                id INTEGER PRIMARY KEY,
                predicted_date DATE NOT NULL UNIQUE,
                current_ist VARCHAR(64) NOT NULL,
                factors_json VARCHAR(4096) NOT NULL,
                nse50_json VARCHAR(4096) NOT NULL,
                midcap_json VARCHAR(4096) NOT NULL,
                banknifty_json VARCHAR(4096),
                sensex_json VARCHAR(4096),
                finnifty_json VARCHAR(4096),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
            );
            """)

            db_rows = [
                (
                    r.id,
                    r.predicted_date.isoformat() if hasattr(r.predicted_date, "isoformat") else str(r.predicted_date),
                    r.current_ist,
                    r.factors_json,
                    r.nse50_json,
                    r.midcap_json,
                    r.banknifty_json,
                    r.sensex_json,
                    getattr(r, "finnifty_json", None),
                    r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                )
                for r in rows
            ]

            cur.executemany("""
            INSERT INTO options_predictions (
                id, predicted_date, current_ist, factors_json, nse50_json,
                midcap_json, banknifty_json, sensex_json, finnifty_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(predicted_date) DO UPDATE SET
                current_ist=excluded.current_ist,
                factors_json=excluded.factors_json,
                nse50_json=excluded.nse50_json,
                midcap_json=excluded.midcap_json,
                banknifty_json=excluded.banknifty_json,
                sensex_json=excluded.sensex_json,
                finnifty_json=excluded.finnifty_json,
                created_at=excluded.created_at
            """, db_rows)
            conn.commit()
            synced = len(db_rows)
            conn.close()
            print(f"  [CLOUD SYNC] Successfully synced {synced} options_predictions to local SQLite.")
    except Exception as e:
        print(f"  [ERROR] Syncing options_predictions failed: {e}")

    return synced


def sync_all_cloud_data() -> dict[str, int]:
    """
    Master sync runner: synchronizes trade plans, live paper trades, and predictions.
    """
    print("=========================================================================")
    print(" STARTING CLOUD RUN / NEON DB TO LOCAL SQLITE SYNCHRONIZATION")
    print("=========================================================================")
    plans = sync_cloud_trade_plans()
    trades = sync_cloud_paper_trades()
    preds = sync_cloud_predictions()
    print("\n[CLOUD SYNC COMPLETE]")
    print(f"  - Trade Plans Synced: {plans}")
    print(f"  - Live Paper Trades Synced: {trades}")
    print(f"  - Predictions Synced: {preds}")
    print("=========================================================================\n")
    return {"trade_plans": plans, "paper_trades": trades, "predictions": preds}


if __name__ == "__main__":
    sync_all_cloud_data()
