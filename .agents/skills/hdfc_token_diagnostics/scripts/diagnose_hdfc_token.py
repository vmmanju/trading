"""
HDFC Broker Token & Proxy Diagnostic Tool
Audits GCP Static IP Proxy (136.111.49.27:8080), HDFC API connection health,
and Neon DB session token persistence before market open.
"""

import sys
import time
from pathlib import Path
import requests

# Ensure project root is on path
_project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from app.config import settings

PROXY_HEALTH_URL = "http://136.111.49.27:8080/health"
PROXY_LOGIN_URL = "http://136.111.49.27:8080/oapi/v1/login"
DIRECT_LOGIN_URL = "https://developer.hdfcsec.com/oapi/v1/login"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"

def audit_proxy_health():
    print("\n[1/4] Checking GCP Static IP Proxy Health (136.111.49.27:8080)...")
    try:
        t0 = time.time()
        r = requests.get(PROXY_HEALTH_URL, timeout=5)
        elapsed = time.time() - t0
        if r.status_code == 200 and r.text.strip() == "OK":
            print(f"  [SUCCESS] Proxy is ONLINE ({elapsed:.2f}s response time).")
            return True
        else:
            print(f"  [WARNING] Proxy returned unexpected status {r.status_code}: {r.text[:100]}")
            return False
    except Exception as e:
        print(f"  [ERROR] Proxy health check failed: {e}")
        print("  -> FIX: Verify GCP VM 'hdfc-static-proxy' is RUNNING and Nginx service is active.")
        return False

def audit_hdfc_login_via_proxy(api_key: str):
    print("\n[2/4] Testing HDFC Connection via Proxy (Orders Endpoint)...")
    if not api_key:
        print("  [ERROR] HDFC_API_KEY is missing from environment/config.")
        return False

    url = f"http://136.111.49.27:8080/oapi/v1/orders?api_key={api_key}"
    headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    try:
        t0 = time.time()
        # We don't have the session token here, so it will return 401, but the 401 proves it reached the proxy!
        r = requests.get(url, headers=headers, timeout=10, verify=False)
        elapsed = time.time() - t0
        if r.status_code in [401, 200, 201]:
            print(f"  [SUCCESS] HDFC API reachable via Proxy ({elapsed:.2f}s response time).")
            return True
        elif r.status_code == 404:
            print(f"  [ERROR] Proxy returned HTTP 404. Double-pathing or route mapping error.")
            print("  -> FIX: Check /etc/nginx/conf.d/hdfc_proxy.conf for regex location matching: location ~ ^/oapi/(.*)$")
            return False
        else:
            print(f"  [WARNING] HDFC API via Proxy returned HTTP {r.status_code}: {r.text[:150]}")
            return False
    except requests.exceptions.Timeout:
        print("  [ERROR] Proxy connection TIMED OUT (10s limit exceeded).")
        print("  -> FIX: Upstream DNS IP changed by HDFC. Run: gcloud compute ssh hdfc-static-proxy --command='sudo systemctl reload nginx'")
        return False
    except Exception as e:
        print(f"  [ERROR] Request failed: {e}")
        return False

def audit_direct_hdfc_connection(api_key: str):
    print("\n[3/4] Testing Direct HDFC API Connection...")
    if not api_key:
        return False
    url = f"https://developer.hdfcsec.com/oapi/v1/orders?api_key={api_key}"
    headers = {"User-Agent": USER_AGENT}
    try:
        t0 = time.time()
        r = requests.get(url, headers=headers, timeout=5, verify=False)
        elapsed = time.time() - t0
        if r.status_code in [401, 200, 201]:
            print(f"  [SUCCESS] Direct HDFC API is ONLINE ({elapsed:.2f}s response time).")
            return True
        else:
            print(f"  [WARNING] Direct HDFC API returned status {r.status_code}: {r.text[:100]}")
            return False
    except Exception as e:
        print(f"  [ERROR] Direct connection failed: {e}")
        return False

def audit_neon_db_session_token():
    print("\n[4/4] Auditing Active HDFC Session Token in Neon DB...")
    import os
    db_url = os.environ.get("DATABASE_URL") or os.environ.get("NEON_URL") or "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    try:
        from sqlalchemy import create_engine, text
        engine = create_engine(db_url)
        with engine.connect() as conn:
            row = conn.execute(text("SELECT key, updated_at FROM options_trader_state WHERE key IN ('hdfc_session', 'hdfc_session_token') ORDER BY updated_at DESC")).first()
            if row:
                print(f"  [SUCCESS] HDFC session token record found in DB ({row[0]}). Last updated at: {row[1]}")
                return True
            else:
                print("  [WARNING] No 'hdfc_session' record found in Neon DB.")

                print("  -> FIX: Run 'python scripts/generate_hdfc_session.py' to generate and save a fresh session token.")
                return False
    except Exception as e:
        print(f"  [ERROR] DB audit failed: {e}")
        return False


def main():
    print("=========================================================================")
    print(" HDFC BROKER TOKEN & PROXY DIAGNOSTIC AUDIT")
    print("=========================================================================")
    
    api_key = settings.HDFC_API_KEY
    
    p_ok = audit_proxy_health()
    h_ok = audit_hdfc_login_via_proxy(api_key)
    d_ok = audit_direct_hdfc_connection(api_key)
    db_ok = audit_neon_db_session_token()
    
    print("\n=========================================================================")
    if p_ok and h_ok and db_ok:
        print(" RESULT: ALL HDFC TOKEN & PROXY PIPELINES ARE 100% OPERATIONAL!")
    else:
        print(" RESULT: DIAGNOSTIC ISSUES DETECTED. REVIEW FIX INSTRUCTIONS ABOVE.")
    print("=========================================================================\n")

if __name__ == "__main__":
    main()
