"""
HDFC Securities Intraday Historical Option Price Checker.
Fetches 1-minute historical candle data for a Nifty Option contract at 9:18 and 9:20 AM.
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

# Suppress SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def fetch_historical_option_bid():
    api_key = settings.HDFC_API_KEY
    session_token = settings.HDFC_SESSION_TOKEN

    if not api_key or not session_token:
        print("ERROR: HDFC_API_KEY or HDFC_SESSION_TOKEN is missing in config.py.")
        sys.exit(1)

    # We choose NIFTY Call Option strike 22350 (Expiry: 2026-07-28, exch_security_id: 63869)
    # which has active historical trades listed in the security master.
    exch_security_id = "63869"

    # Yesterday's date: June 5, 2026
    target_date = "2026-06-05"

    # 9:15 AM to 9:25 AM IST (in standard format required by HDFC API)
    from_time = f"{target_date} 09:15:00"
    to_time = f"{target_date} 09:25:00"

    url = f"https://developer.hdfcsec.com/oapi/v1/historical/candle?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    params = {
        "exchange": "NFO",
        "exch_security_id": exch_security_id,
        "resolution": "1",  # 1-minute intervals
        "from": from_time,
        "to": to_time,
    }

    print("=== Fetching Historical Intraday Option Data ===")
    print(f"Contract: NIFTY 28JUL2026 22350 CE (ID: {exch_security_id})")
    print(f"Time Range: {from_time} to {to_time} IST")

    try:
        r = requests.get(url, headers=headers, params=params, timeout=10, verify=False)
        print(f"Response Status: {r.status_code}")

        if r.status_code == 200:
            payload = r.json()
            # Parse candles list: expecting [[timestamp, open, high, low, close, volume], ...]
            candles = payload.get("data", [])
            if not candles:
                print("No historical candle data returned for this window.")
                return

            print("\nRetrieved 1-Minute Candles:")
            print("-" * 65)
            print(f"{'Time':^10} | {'Open':^10} | {'High':^10} | {'Low':^10} | {'Close':^10} |")
            print("-" * 65)

            p_918 = None
            p_920 = None

            for c in candles:
                # Expecting timestamp format e.g. "2026-06-05 09:18:00" or unix time
                t_str = c[0]
                o, h, l, cl = c[1], c[2], c[3], c[4]
                print(f"{t_str} | {o:^10.2f} | {h:^10.2f} | {l:^10.2f} | {cl:^10.2f} |")

                # Check for target minutes
                if "09:18:00" in str(t_str):
                    p_918 = cl
                elif "09:20:00" in str(t_str):
                    p_920 = cl

            print("-" * 65)

            if p_918 is not None and p_920 is not None:
                avg_bid = (p_918 + p_920) / 2.0
                print(f"\nPrice at 09:18 AM Close: Rs. {p_918:.2f}")
                print(f"Price at 09:20 AM Close: Rs. {p_920:.2f}")
                print(f"Historical Average Price: Rs. {avg_bid:.2f}")
            else:
                # If exact timestamps aren't found, find the closest ones
                print("\nExact 09:18:00 or 09:20:00 candles not found in the payload.")
        else:
            print(f"Error payload: {r.text}")
    except Exception as e:
        print(f"Request failed: {e}")


if __name__ == "__main__":
    fetch_historical_option_bid()
