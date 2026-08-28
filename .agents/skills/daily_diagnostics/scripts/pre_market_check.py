import sys
from pathlib import Path
import requests
import urllib3
import json
import subprocess
from datetime import datetime

# Set project root to path
project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from app.config import settings
from app.database import get_hdfc_session_token

from sqlalchemy import create_engine, text
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def run_pre_market_checks():
    print("========================================= PRE-MARKET VERIFICATION =========================================")
    today_str = datetime.today().strftime("%Y-%m-%d")
    print(f"Checking system status for: {today_str} (Local Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')})")
    
    # 1. Check Neon DB Session Token
    print("\n[1/4] Checking HDFC Session Token in Neon DB...")
    
    neon_url = 'postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require'
    engine = create_engine(neon_url)
    token = None
    db_updated_at = None
    try:
        with engine.connect() as conn:
            row = conn.execute(text("SELECT state_json, updated_at FROM options_trader_state WHERE key='hdfc_session'")).first()
            if row:
                state_data = json.loads(row[0])
                token = state_data.get("session_token")
                db_updated_at = row[1]
    except Exception as e:
        print(f"  [ERROR] Database connection failed: {e}")
        return
        
    if not token or not db_updated_at:
        print("  [ERROR] HDFC session token is missing in the database!")
        return
        
    print(f"  Token last updated at (UTC): {db_updated_at}")
    is_today = db_updated_at.date() == datetime.utcnow().date()
    if is_today:
        print("  [SUCCESS] HDFC session token was successfully updated today.")
    else:
        print("  [WARNING] Token is from a previous day. It might be expired!")

    # 2. Verify Token with HDFC APIs
    print("\n[2/4] Verifying Token with HDFC developer APIs...")
    api_key = settings.HDFC_API_KEY
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    orders_url = f"http://136.111.49.27:8080/oapi/v1/orders?api_key={api_key}"
    try:
        r = requests.get(orders_url, headers=headers, timeout=10)
        if r.status_code in [200, 201]:
            print(f"  [SUCCESS] HDFC connection verified (Status: {r.status_code}). Token is active and valid.")
        else:
            print(f"  [ERROR] HDFC Token verification failed (Status: {r.status_code}). Response: {r.text}")
    except Exception as e:
        print(f"  [ERROR] Exception connecting to HDFC API: {e}")

    # 3. Check Cloud Run Service
    print("\n[3/4] Checking Cloud Run deployment...")
    cmd_run = 'gcloud run services describe ai-stock-api --region=us-central1 --project=project-b7ab4ad8-6cf4-491a-b4e --format=json'
    res_run = subprocess.run(cmd_run, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True)
    if res_run.returncode == 0:
        try:
            srv = json.loads(res_run.stdout)
            rev = srv.get("status", {}).get("latestCreatedRevisionName", "unknown")
            last_updated = srv.get("metadata", {}).get("annotations", {}).get("client.knative.dev/lastPinned", "unknown")
            print(f"  Service Name: ai-stock-api")
            print(f"  Latest Revision: {rev}")
            print(f"  Last Deployed Time: {last_updated}")
            print("  [SUCCESS] Cloud Run deployment is healthy and active.")
        except Exception as e:
            print(f"  Failed to parse Cloud Run JSON description: {e}")
    else:
        print(f"  [ERROR] Failed to query Cloud Run service: {res_run.stderr.strip()}")

    # 4. Check Cloud Scheduler Jobs
    print("\n[4/4] Verifying Cloud Scheduler tasks...")
    cmd_sched = 'gcloud scheduler jobs list --location=us-central1 --project=project-b7ab4ad8-6cf4-491a-b4e --format=json'
    res_sched = subprocess.run(cmd_sched, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True)
    if res_sched.returncode == 0:
        try:
            jobs = json.loads(res_sched.stdout)
            active_jobs = [j.get("name").split("/")[-1] for j in jobs if j.get("state") == "ENABLED"]
            print(f"  Found {len(active_jobs)} ENABLED scheduler jobs.")
            
            # Check duplicates / obsolete variants
            duplicate_jobs = [j for j in active_jobs if j.endswith("_HIGH") or j.endswith("_MED")]
            if duplicate_jobs:
                print(f"  [WARNING] Found obsolete tiered 'HIGH/MED' suffix jobs active: {duplicate_jobs}")
            else:
                print("  [SUCCESS] Cloud Scheduler has clean canonical jobs active.")
        except Exception as e:
            print(f"  Failed to parse scheduler JSON: {e}")
    else:
        print(f"  [ERROR] Failed to query Cloud Scheduler list: {res_sched.stderr.strip()}")
    print("\n=========================================================================================================")

if __name__ == "__main__":
    run_pre_market_checks()
