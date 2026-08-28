"""
HDFC Securities InvestRight API Session Generator.
Automates the full 5-step authentication flow:
1. GET /login (Retrieves tokenId)
2. POST /login/validate (Validates username/password)
3. POST /twofa/validate (Validates OTP, returns requestToken)
4. GET /authorise (Consents to session authorization)
5. POST /access-token (Exchanges requestToken for accessToken)
"""

import getpass
import re
import sys
import time
from pathlib import Path

import requests

# Ensure project root is on path
_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from app.config import settings

# Whitelisted GCP Static IP Proxy URL
PROXY_BASE_URL = "http://136.111.49.27:8080/oapi"
DIRECT_BASE_URL = "https://developer.hdfcsec.com/oapi"


def get_active_base_url():
    """Checks if the whitelisted GCP static IP proxy is reachable, else falls back to direct."""
    try:
        r = requests.get("http://136.111.49.27:8080/health", timeout=3)
        if r.status_code == 200 and r.text.strip() == "OK":
            print("  [NET] Connected to whitelisted Static IP Proxy (136.111.49.27:8080)")
            return PROXY_BASE_URL
    except Exception:
        pass
    print("  [NET] Static IP proxy unreachable, falling back to direct URL")
    return settings.HDFC_API_BASE_URL or DIRECT_BASE_URL


def main():
    api_key = settings.HDFC_API_KEY
    api_secret = settings.HDFC_API_SECRET

    if not api_key or not api_secret:
        print("ERROR: HDFC_API_KEY or HDFC_API_SECRET not found in app/config.py.")
        sys.exit(1)

    user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    headers = {"User-Agent": user_agent, "Content-Type": "application/json"}

    print("=== HDFC Securities Session Generator ===")

    # Select base URL (Proxy vs Direct)
    base_url = get_active_base_url()

    # Step 0: Pre-prompt Username & Password before starting session clock
    # (Prevents token_id from expiring while user is typing credentials)
    print("\n[Step 0/5] Pre-collecting credentials...")
    username = input("Enter your HDFC Username (e.g. MANJUMV): ").strip()
    password = getpass.getpass("Enter your HDFC Password: ").strip()

    if not username or not password:
        print("ERROR: Username and Password cannot be empty.")
        sys.exit(1)


    # Step 1: Initialize Login / Get Token ID
    print("\n[Step 1/5] Fetching Token ID...")
    token_created_at = time.time()
    login_init_url = f"{base_url}/v1/login?api_key={api_key}"
    try:
        r = requests.get(login_init_url, headers=headers, timeout=10)
        if r.status_code != 200:
            print(f"Error fetching Token ID: HTTP {r.status_code}\n{r.text}")
            sys.exit(1)

        token_id = r.json().get("tokenId")
        if not token_id:
            print(f"Failed to find tokenId in response: {r.json()}")
            sys.exit(1)
        print("Token ID successfully generated.")
    except Exception as e:
        print(f"Request failed: {e}")
        sys.exit(1)

    # Step 2: Validate Credentials (Username/Password)
    print("\n[Step 2/5] Validating Credentials...")
    validate_url = f"{base_url}/v1/login/validate?api_key={api_key}&token_id={token_id}"
    payload = {"username": username, "password": password}

    try:
        r = requests.post(validate_url, json=payload, headers=headers, timeout=10)
        if r.status_code != 200:
            print(f"Credential validation failed: HTTP {r.status_code}\n{r.text}")
            sys.exit(1)

        res_data = r.json()
        print("Credentials validated successfully.")

        # Display 2FA challenge details returned by HDFC API
        two_fa_type = res_data.get("twoFaType") or res_data.get("type") or "OTP"
        message = (
            res_data.get("message")
            or res_data.get("question")
            or "Check your phone/email for the OTP."
        )
        print(f"  [HDFC 2FA Challenge]: {message}")
        print(f"  [2FA Method Required]: {two_fa_type}")
        if "DOB" in str(two_fa_type).upper() or "BIRTH" in str(message).upper():
            print(
                "  ⚠️ NOTE: HDFC requires Date of Birth in DDMMYYYY format (e.g. 15081990), NOT an SMS OTP."
            )
        elif "TOTP" in str(two_fa_type).upper() or "AUTHENTICATOR" in str(message).upper():
            print("  ⚠️ NOTE: HDFC requires 6-digit code from Google/Microsoft Authenticator app.")

    except Exception as e:
        print(f"Request failed: {e}")
        sys.exit(1)

    # Step 3: Validate 2FA / OTP
    print("\n[Step 3/5] Validating 2FA OTP...")
    elapsed = time.time() - token_created_at
    print(f"  [Token Age]: {elapsed:.1f}s (HDFC session token expires in ~60-120 seconds)")
    if elapsed > 60:
        print("  ⚠️ WARNING: Token ID was generated > 60 seconds ago and may have expired!")

    raw_otp = input("Enter the 2FA Answer (OTP / DOB / TOTP): ")
    otp = re.sub(r"\s+", "", raw_otp)

    if not otp:
        print("ERROR: 2FA answer cannot be empty.")
        sys.exit(1)

    twofa_url = f"{base_url}/v1/twofa/validate?api_key={api_key}&token_id={token_id}"
    payload = {"answer": otp}

    try:
        r = requests.post(twofa_url, json=payload, headers=headers, timeout=10)
        if r.status_code != 200:
            print(f"\n❌ 2FA validation failed: HTTP {r.status_code}")
            print(f"Response Body: {r.text}")

            if elapsed > 60:
                print("\n💡 TIP: The failure was likely caused by Token ID expiration.")
                print("Re-run the script and enter your OTP promptly after receiving it.")
            sys.exit(1)

        request_token = r.json().get("requestToken")
        if not request_token:
            print(f"Failed to find requestToken in response: {r.json()}")
            sys.exit(1)
        print("OTP / 2FA validated successfully.")
    except Exception as e:
        print(f"Request failed: {e}")
        sys.exit(1)

    # Step 4: Authorize Request Token
    print("\n[Step 4/5] Authorizing Session Consent...")
    auth_url = f"{base_url}/v1/authorise?api_key={api_key}&token_id={token_id}&consent=true&request_token={request_token}"
    try:
        r = requests.get(auth_url, headers=headers, timeout=10)
        if r.status_code != 200:
            print(f"Authorization failed: HTTP {r.status_code}\n{r.text}")
            sys.exit(1)
        print("Session authorized.")
    except Exception as e:
        print(f"Request failed: {e}")
        sys.exit(1)

    # Step 5: Exchange Request Token for Access Token
    print("\n[Step 5/5] Retrieving Access Token...")
    access_token_url = f"{base_url}/v1/access-token?api_key={api_key}&request_token={request_token}"
    payload = {"apiSecret": api_secret}

    try:
        r = requests.post(access_token_url, json=payload, headers=headers, timeout=10)
        if r.status_code != 200:
            print(f"Access token exchange failed: HTTP {r.status_code}\n{r.text}")
            sys.exit(1)

        access_token = r.json().get("accessToken")
        if not access_token:
            print(f"Failed to find accessToken in response: {r.json()}")
            sys.exit(1)

        print("\n" + "=" * 40)
        print("SUCCESS! HDFC ACCESS TOKEN RETRIEVED:")
        print("=" * 40)
        print(access_token)
        print("=" * 40)

        # Check if Cloud Run URL is configured for automatic sync
        import os

        api_url = settings.TRADING_API_URL or os.environ.get("TRADING_API_URL")
        if api_url:
            print(f"\n[SYNC] Found configured Cloud API URL: {api_url}")
            choice = (
                input("Would you like to sync this token to your Cloud Run database? (y/n) [y]: ")
                .strip()
                .lower()
                or "y"
            )
            if choice == "y":
                # Clean up url structure
                api_url = api_url.rstrip("/")
                sync_url = f"{api_url}/api/v1/trading/session?session_token={access_token}"

                sync_headers = {"Authorization": f"Bearer {settings.TRADING_API_KEY}"}
                print("[SYNC] Pushing token to Cloud Run database...")
                try:
                    sync_res = requests.post(sync_url, headers=sync_headers, timeout=35)
                    if sync_res.status_code == 200:
                        print(
                            "SYNC SUCCESSFUL! The Cloud Run DB now has the new HDFC session token."
                        )
                    else:
                        print(f"Sync failed with HTTP {sync_res.status_code}: {sync_res.text}")
                except Exception as sync_err:
                    print(f"Sync connection failed: {sync_err}")
        else:
            print("\nPaste the above token as HDFC_SESSION_TOKEN in app/config.py.")
            print(
                "(Tip: Set TRADING_API_URL in your .env to automatically sync this token in the future!)"
            )
    except Exception as e:
        print(f"Request failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
