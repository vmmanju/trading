import sys
from pathlib import Path
import subprocess
import json
import urllib3
from datetime import datetime

# Set project root to path
project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from app.config import settings

def run_post_market_checks():
    print("========================================= POST-MARKET VERIFICATION =========================================")
    today_str = datetime.today().strftime("%Y-%m-%d")
    print(f"Auditing trade execution for: {today_str}")
    
    # 1. Fetch Today's Cloud Run logs
    print("\n[1/3] Fetching today's Cloud Run logs from GCP...")
    cmd = f'gcloud logging read "resource.type=\\"cloud_run_revision\\" AND resource.labels.service_name=\\"ai-stock-api\\" AND timestamp>=\\"{today_str}T00:00:00Z\\"" --format=json --project=project-b7ab4ad8-6cf4-491a-b4e'
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True)
    
    if result.returncode == 0:
        try:
            logs = json.loads(result.stdout)
            print(f"  Successfully retrieved {len(logs)} log entries.")
            
            # Print execution landmarks
            print("\n  Landmark Logs:")
            landmarks = ["recalculate", "executing market order", "live order", "skipped", "failed", "entry not filled", "sync success", "sync cleanup", "sync error", "exception"]
            algo_indices = ["nifty", "bank nifty", "banknifty", "midcap", "midcpnifty"]
            
            printed_count = 0
            for log in reversed(logs):
                payload = log.get("textPayload", "").strip()
                timestamp = log.get("timestamp")
                if payload:
                    payload_lower = payload.lower()
                    if any(landmark in payload_lower for landmark in landmarks):
                        if "loading security master" in payload_lower or "successfully loaded" in payload_lower:
                            continue
                        # Ignore non-algo asset syncs (e.g. MCX commodities, BEL stock options)
                        if "sync success" in payload_lower and not any(idx in payload_lower for idx in algo_indices):
                            continue
                        print(f"    [{timestamp}] {payload}")
                        printed_count += 1
                        
            if printed_count == 0:
                print("    No landmark log statements found today.")
                
        except Exception as e:
            print(f"  [ERROR] Failed to parse Cloud Logging JSON response: {e}")
    else:
        print(f"  [ERROR] Failed to fetch Cloud Run logs: {result.stderr.strip()}")

    # 2. Check Neon Database trade history for today's recorded trades
    print("\n[2/3] Checking trade history database...")
    from sqlalchemy import create_engine, text
    neon_url = 'postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require'
    engine = create_engine(neon_url)
    try:
        with engine.connect() as conn:
            history_json = conn.execute(text("SELECT history_json FROM options_trader_history WHERE key='positions_history'")).scalar()
            if history_json:
                history = json.loads(history_json)
                today_trades = [t for t in history if t.get("Entry_Date") == today_str or t.get("Exit_Date") == today_str]
                print(f"  Found {len(today_trades)} completed trades recorded in DB for today:")
                for t in today_trades:
                    pnl = t.get("P_L", 0.0)
                    ret = t.get("Return_%", 0.0)
                    print(f"    - {t.get('Index')} {t.get('Signal')} | Qty: {t.get('Quantity')} | Entry: Rs. {t.get('Entry_Premium')} | Exit: Rs. {t.get('Exit_Price')} | PnL: Rs. {pnl:.2f} ({ret:.2f}%) | Order: {t.get('Live_Order_ID')} / {t.get('Exit_Order_ID')}")
            else:
                print("  No completed trades recorded in history.")
    except Exception as e:
        print(f"  [ERROR] Database check failed: {e}")

    # 3. Check today's cached Option Predictions in DB
    print("\n[3/3] Checking today's cached option predictions...")
    try:
        with engine.connect() as conn:
            pred_row = conn.execute(
                text("SELECT nse50_json, banknifty_json, midcap_json, created_at FROM options_predictions WHERE predicted_date = :today"),
                {"today": today_str}
            ).first()
            if pred_row:
                print(f"  Predictions generated at (UTC): {pred_row[3]}")
                print(f"    - Nifty 50 : {pred_row[0]}")
                print(f"    - Bank Nifty : {pred_row[1]}")
                print(f"    - NSE Midcap : {pred_row[2]}")
            else:
                print("  [WARNING] No predictions found in DB cache for today!")
    except Exception as e:
        print(f"  [ERROR] Database check failed: {e}")
    print("\n=========================================================================================================")

if __name__ == "__main__":
    run_post_market_checks()
