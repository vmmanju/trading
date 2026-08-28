"""
HDFC Securities API Connectivity Tester.
Queries User Profile, Margins (Funds), and Holdings.
"""

import sys
from pathlib import Path

import requests
import urllib3

# Ensure project root is on path
_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from app.config import settings

# Suppress SSL warning checks since we might bypass SSL verification errors
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def test_hdfc_integration():
    api_key = settings.HDFC_API_KEY
    session_token = settings.HDFC_SESSION_TOKEN

    if not api_key or not session_token:
        print("ERROR: HDFC_API_KEY or HDFC_SESSION_TOKEN is missing in config.py.")
        sys.exit(1)

    user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    headers = {
        "User-Agent": user_agent,
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    print("=== HDFC Securities API Connection Test ===\n")

    # 1. Test Profile Endpoint
    print("[1/3] Fetching User Profile...")
    profile_url = f"https://developer.hdfcsec.com/oapi/v3/user/profile?api_key={api_key}"
    try:
        r = requests.post(profile_url, headers=headers, json={}, timeout=10, verify=False)
        if r.status_code == 404:
            # Try v1 profile endpoint
            profile_url = f"https://developer.hdfcsec.com/oapi/v1/user/profile?api_key={api_key}"
            r = requests.get(profile_url, headers=headers, timeout=10, verify=False)
        if r.status_code == 404:
            # Try alternative v1 profile endpoint
            profile_url = f"https://developer.hdfcsec.com/oapi/v1/profile?api_key={api_key}"
            r = requests.get(profile_url, headers=headers, timeout=10, verify=False)

        print(f"Status: {r.status_code}")
        print(f"Response: {r.text}\n")
    except Exception as e:
        print(f"Failed to query Profile: {e}\n")

    # 2. Test Margins (Funds) Endpoint
    print("[2/3] Fetching Margins & Limits...")
    margins_url = f"https://developer.hdfcsec.com/oapi/v1/user/margins?api_key={api_key}"
    try:
        r = requests.get(margins_url, headers=headers, timeout=10, verify=False)
        print(f"Status: {r.status_code}")
        print(f"Response: {r.text}\n")
    except Exception as e:
        print(f"Failed to query Margins: {e}\n")

    # 3. Test Holdings Endpoint
    print("[3/3] Fetching Portfolio Holdings...")
    holdings_url = f"https://developer.hdfcsec.com/oapi/v1/portfolio/holdings?api_key={api_key}"
    try:
        r = requests.get(holdings_url, headers=headers, timeout=10, verify=False)
        print(f"Status: {r.status_code}")
        print(f"Response: {r.text}\n")
    except Exception as e:
        print(f"Failed to query Holdings: {e}\n")


if __name__ == "__main__":
    test_hdfc_integration()
