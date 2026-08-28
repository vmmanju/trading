import os
import sys
import time
from datetime import datetime

import pandas as pd
import requests as default_requests
import urllib3
import yfinance as yf

from app.config import settings

from .config import _project_root

# Suppress SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Global Security Master DataFrame cache
_sec_master_df = None


PROXY_BASE_URL = "http://136.111.49.27:8080/oapi"
DIRECT_BASE_URL = "https://developer.hdfcsec.com/oapi"


def get_hdfc_api_base_url():
    """Returns the whitelisted static proxy base URL if reachable, else settings.HDFC_API_BASE_URL."""
    try:
        req = getattr(_mod(), "requests", default_requests)
        r = req.get("http://136.111.49.27:8080/health", timeout=2)
        if r.status_code == 200 and r.text.strip() == "OK":
            return PROXY_BASE_URL
    except Exception:
        pass
    return settings.HDFC_API_BASE_URL or DIRECT_BASE_URL


def _mod():
    return (
        sys.modules.get("scripts.algo_trader")
        or sys.modules.get("algo_trader")
        or sys.modules[__name__]
    )


def get_latest_price(ticker):
    try:
        df = yf.download(ticker, period="1d", interval="1m", progress=False)
        if not df.empty and "Close" in df:
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            closes = df["Close"].dropna()
            if len(closes) > 0:
                return float(closes.iloc[-1])
    except Exception as e:
        print(f"[ERROR] Failed to fetch spot for {ticker}: {e}")

    # Fallback to local indices_history.db if yfinance is empty or rate-limited
    try:
        import sqlite3

        db_path = os.path.join(str(_project_root), "data", "history", "indices_history.db")
        if os.path.exists(db_path):
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            cur.execute(
                "SELECT close FROM index_prices WHERE symbol=? ORDER BY date DESC LIMIT 1",
                (ticker,),
            )
            row = cur.fetchone()
            conn.close()
            if row and row[0] is not None:
                return float(row[0])
    except Exception:
        pass

    return None


def load_security_master(filepath="data/ir-security-master.csv"):
    global _sec_master_df
    if _sec_master_df is not None:
        return _sec_master_df

    req = getattr(_mod(), "requests", default_requests)

    # Fetch public Security Master CSV directly from HDFC Developer URL (public file download)
    url = "https://developer.hdfcsec.com/oapi/v1/security-master"
    tmp_dir = "/tmp" if os.path.exists("/tmp") else os.path.dirname(os.path.abspath(filepath))
    tmp_file = os.path.join(tmp_dir, "ir-security-master-live.csv")

    try:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        print(f"[ALGO TRADER] Fetching fresh Security Master directly from HDFC API ({url})...")
        resp = req.get(url, verify=False, timeout=15)
        if resp.status_code == 200 and len(resp.content) > 100000:
            with open(tmp_file, "wb") as f:
                f.write(resp.content)
            _sec_master_df = pd.read_csv(tmp_file, low_memory=False)
            print(
                f"[ALGO TRADER] Successfully fetched and loaded {len(_sec_master_df)} fresh rows from HDFC API."
            )
            return _sec_master_df
        else:
            print(
                f"[WARNING] Live Security Master fetch returned HTTP {resp.status_code}. Falling back to local file."
            )
    except Exception as e_fetch:
        print(
            f"[WARNING] Live Security Master fetch failed: {e_fetch}. Falling back to local file."
        )

    if not os.path.exists(filepath):
        # Check absolute path relative to project root
        abs_path = os.path.join(str(_project_root), filepath)
        if os.path.exists(abs_path):
            filepath = abs_path
        else:
            print(f"[ERROR] Security Master file not found at {filepath} or {abs_path}")
            return None

    print(f"[ALGO TRADER] Loading Security Master from local file {filepath}...")
    try:
        _sec_master_df = pd.read_csv(filepath, low_memory=False)
        print(f"[ALGO TRADER] Successfully loaded {len(_sec_master_df)} rows from Security Master.")
        return _sec_master_df
    except Exception as e:
        print(f"[ERROR] Failed to load Security Master: {e}")
        return None


def find_hdfc_contract(
    sec_master_df, symbol, instrument_segment, option_type=None, strike_price=None, today=None
):
    """
    Finds the contract in the HDFC Security Master matching standard filters.
    Returns a dictionary of the matching row or None.
    """
    if sec_master_df is None:
        return None

    # Map yfinance / index tickers to HDFC Security Master symbol names
    symbol_map = {
        "^NSEI": "NIFTY",
        "^NSEBANK": "BANKNIFTY",
        "^NSEMDCP50": "MIDCPNIFTY",
        "NIFTY_MID_SELECT.NS": "MIDCPNIFTY",
        "NIFTY_MID_SELECT": "MIDCPNIFTY",
        "Nifty Midcap Select": "MIDCPNIFTY",
        "Nifty 50": "NIFTY",
        "Bank Nifty": "BANKNIFTY",
        "Finnifty": "FINNIFTY",
        "FINNIFTY": "FINNIFTY",
        "^CNXFIN": "FINNIFTY",
        "NIFTY_FIN_SERVICE.NS": "FINNIFTY",
        "NIFTY_FIN_SERVICE": "FINNIFTY",
        "NSE Midcap": "MIDCPNIFTY",
        "Nifty Midcap 50": "MIDCPNIFTY",
        "MIDCPNIFTY": "MIDCPNIFTY",
        "^BSESN": "SENSEX",
        "SENSEX": "SENSEX",
    }

    mapped_symbol = symbol_map.get(symbol, symbol)

    if today is None:
        dt = getattr(_mod(), "datetime", datetime)
        today = dt.today().strftime("%Y-%m-%d")

    # 1. Filter by symbol and segment
    mask = (sec_master_df["symbol_name"] == mapped_symbol) & (
        sec_master_df["instrument_segment"] == instrument_segment
    )

    filtered = sec_master_df[mask]
    if filtered.empty:
        print(
            f"[WARNING] No contracts found for symbol={mapped_symbol}, segment={instrument_segment}"
        )
        return None

    # 2. Expiry must be >= today
    filtered = filtered[filtered["expiry_date"] >= today]
    if filtered.empty:
        print(
            f"[WARNING] No contracts found with expiry >= {today} for symbol={mapped_symbol}, segment={instrument_segment}"
        )
        return None

    # 3. Find the nearest expiry date
    nearest_expiry = filtered["expiry_date"].min()
    filtered = filtered[filtered["expiry_date"] == nearest_expiry]

    # 4. Handle Option CE/PE and Strike price selection
    if instrument_segment == "OPTIDX":
        if not option_type or strike_price is None:
            print("[ERROR] Options lookup requires option_type (CE/PE) and strike_price.")
            return None

        # Filter by option type
        filtered = filtered[filtered["option_type"] == option_type]
        if filtered.empty:
            print(
                f"[WARNING] No option contracts found matching option_type={option_type} for nearest expiry {nearest_expiry}"
            )
            return None

        # Find the row with the closest strike price
        filtered = filtered.copy()
        filtered["strike_diff"] = (filtered["strike_price"] - strike_price).abs()
        best_row = filtered.sort_values(by="strike_diff").iloc[0]

        # If the closest strike is too far (e.g. > 100 points off standard step), warn
        if best_row["strike_diff"] > 100:
            print(
                f"[WARNING] Selected strike {best_row['strike_price']} is {best_row['strike_diff']} points away from requested strike {strike_price}"
            )

        return best_row.to_dict()

    elif instrument_segment == "FUTIDX":
        # For futures, we just take the first contract of the nearest expiry
        return filtered.iloc[0].to_dict()

    return None


def get_hdfc_option_premium_ltp(
    security_id, api_key, session_token, fallback_price, segment="OPTIDX"
):
    """
    Queries HDFC Securities fetch-ltp endpoint to get the live market premium of the option contract.
    If it fails, returns fallback_price (the theoretical Black-Scholes price).
    """
    if not api_key or not session_token:
        print(
            f"[WARNING] Missing HDFC_API_KEY or HDFC_SESSION_TOKEN. Using fallback option price: Rs. {fallback_price:.2f}"
        )
        return fallback_price

    url = f"{get_hdfc_api_base_url()}/v1/fetch-ltp?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    # HDFC fetch-ltp requires 'NFO' exchange for derivatives segments (OPTIDX, FUTIDX, etc.)
    exch = "NFO" if segment in ["OPTIDX", "FUTIDX", "OPTSTK", "FUTSTK"] else "NSE"

    payload = {"data": [{"exchange": exch, "token": str(security_id)}]}

    req = getattr(_mod(), "requests", default_requests)

    try:
        r = req.put(url, headers=headers, json=payload, timeout=30, verify=False)
        if r.status_code == 200:
            resp_data = r.json()
            data_list = resp_data.get("data", [])
            if data_list and isinstance(data_list, list):
                symbol_info = data_list[0]
                ltp = (
                    symbol_info.get("ltp")
                    or symbol_info.get("lastPrice")
                    or symbol_info.get("close_price")
                )
                if ltp is not None:
                    ltp_val = float(ltp)
                    if ltp_val > 0:
                        print(
                            f"[ALGO TRADER] Live LTP retrieved for Token {security_id}: Rs. {ltp_val:.2f}"
                        )
                        return ltp_val
            print(
                f"[WARNING] Token {security_id} not found in data response or LTP is 0. Response: {resp_data}"
            )
        else:
            print(f"[WARNING] fetch-ltp HTTP {r.status_code} error: {r.text}")
            if r.status_code == 401:
                try:
                    chadi_url = settings.CHADI_API_URL
                    chadi_key = settings.CHADI_API_KEY
                    phone = settings.USER_PHONE_NUMBER
                    msg = "🚨 *URGENT: HDFC API SESSION TOKEN INVALIDATED* 🚨\n\nYour broker session token was revoked mid-day (HTTP 401). Did you log into the HDFC app? Paper/Live trades are flying blind and cannot fetch prices until you generate a new token."
                    req.post(chadi_url, headers={"Authorization": f"Bearer {chadi_key}"}, json={"to": phone, "message": msg}, timeout=5, verify=False)
                except Exception as alert_e:
                    print(f"[WARNING] Failed to send 401 alert to CHADI: {alert_e}")
                # Return a special flag value -1.0 so the caller knows the API explicitly failed due to auth
                return -1.0
    except Exception as e:
        print(f"[WARNING] Exception fetching LTP for token {security_id}: {e}")

    print(f"[ALGO TRADER] Using fallback option price: Rs. {fallback_price:.2f}")
    return fallback_price


def place_hdfc_order(row, transaction_type, quantity, price=None, live=False):
    """
    Submits a limit order to HDFC Securities OpenAPI (merchant accounts restrict orders to Limit type).
    Returns a dictionary with status, order_id (if live), and message.
    """
    symbol = row.get("symbol_name")
    security_id = (
        int(row.get("security_id"))
        if str(row.get("security_id", "")).isdigit()
        else row.get("security_id")
    )
    segment = row.get("instrument_segment")

    # Round price to nearest 0.05 tick size
    limit_price = None
    if price is not None:
        # Incorporate a 3% slippage buffer to ensure immediate fill in highly liquid/volatile options markets:
        # Higher limit price for BUY, lower limit price for SELL
        raw_limit = price * 1.03 if transaction_type == "BUY" else price * 0.97
        limit_price = round(raw_limit / 0.05) * 0.05

    if not live:
        price_str = f" | Limit Price: Rs. {limit_price:.2f}" if limit_price else ""
        print(
            f"[DRY RUN ORDER] Would place {transaction_type} LIMIT order for {symbol} | Segment: {segment} | Qty: {quantity} | Token: {security_id}{price_str}"
        )
        return {
            "status": "SUCCESS",
            "order_id": "MOCK_ORDER_123456",
            "message": "Dry-run order simulated successfully",
        }

    api_key = settings.HDFC_API_KEY
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        print(
            "[ERROR] Cannot place live order: HDFC_API_KEY or HDFC_SESSION_TOKEN is missing in config."
        )
        return {"status": "FAILED", "order_id": None, "message": "Missing HDFC credentials"}

    url = f"{get_hdfc_api_base_url()}/v1/orders/regular?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    order_data = {
        "exchange": "NSE",
        "security_id": str(security_id),
        "transaction_type": transaction_type.capitalize(),  # "Buy" or "Sell"
        "product": (
            "OVERNIGHT" if segment in ["OPTIDX", "OPTSTK", "FUTIDX", "FUTSTK"] else "INTRADAY"
        ),
        "order_type": "LIMIT" if limit_price else "MARKET",
        "quantity": int(quantity),
        "price": float(limit_price) if limit_price else 0.0,
        "trigger_price": 0,
        "disclosed_quantity": 0,
        "validity": "DAY",
        "instrument_segment": segment,
        "amo": False,
    }

    if segment in ["OPTIDX", "OPTSTK"]:
        order_data["option_type"] = row.get("option_type")  # "CE" or "PE"
        order_data["strike_price"] = float(row.get("strike_price"))

    if segment in ["OPTIDX", "OPTSTK", "FUTIDX", "FUTSTK"]:
        raw_expiry = row.get("expiry_date")
        if raw_expiry and "-" in raw_expiry:
            order_data["expiry_date"] = raw_expiry.replace("-", "")
        else:
            order_data["expiry_date"] = raw_expiry

        underlying = row.get("underline_symbol")
        if underlying:
            order_data["underlying_symbol"] = underlying

    # Remove keys with None values to avoid API validation errors
    order_data = {k: v for k, v in order_data.items() if v is not None}

    price_log = f" | Limit Price: Rs. {limit_price:.2f}" if limit_price else ""
    print(
        f"[LIVE ORDER] Submitting {transaction_type} LIMIT order for {symbol} | Qty: {quantity} | Token: {security_id}{price_log}..."
    )
    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.post(url, headers=headers, json=order_data, timeout=30, verify=False)
        if r.status_code in [200, 201]:
            resp_data = r.json()
            order_id = (
                resp_data.get("orderId")
                or resp_data.get("order_id")
                or resp_data.get("data", {}).get("order_id")
                or resp_data.get("data", {}).get("orderId")
            )
            print(
                f"[LIVE ORDER SUCCESS] Submitted/Placed successfully. Order ID: {order_id}. Response: {resp_data}"
            )
            return {
                "status": "SUCCESS",
                "order_id": order_id,
                "message": "Order executed successfully",
                "response": resp_data,
            }
        else:
            print(f"[LIVE ORDER FAILED] Broker rejected. HTTP {r.status_code} response: {r.text}")
            return {
                "status": "FAILED",
                "order_id": None,
                "message": f"HTTP {r.status_code}: {r.text}",
            }
    except Exception as e:
        print(f"[LIVE ORDER EXCEPTION] Failed to place order: {e}")
        return {"status": "EXCEPTION", "order_id": None, "message": str(e)}


def get_hdfc_filled_price(order_id, default_price):
    """
    Queries HDFC regular order details API to retrieve actual execution average price.
    Polls up to 30 times (10s intervals = 5 minutes total) if the order status is still pending.
    """
    if not order_id or order_id == "MOCK_ORDER_123456":
        return default_price

    api_key = settings.HDFC_API_KEY
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        return default_price

    url = f"{get_hdfc_api_base_url()}/v1/orders/{order_id}?api_key={api_key}"
    headers = {"Authorization": f"Bearer {session_token}", "Content-Type": "application/json"}

    req = getattr(_mod(), "requests", default_requests)

    for attempt in range(3):
        try:
            r = req.get(url, headers=headers, timeout=20, verify=False)
            if r.status_code == 200:
                resp_data = r.json()
                data = resp_data.get("data") or resp_data
                if isinstance(data, list) and len(data) > 0:
                    data = data[0]
                status = data.get("order_status") or data.get("status")
                avg_price = data.get("average_price") or data.get("price")

                print(
                    f"  [ORDER CHECK] Order {order_id} status: {status} | Filled Avg Price: {avg_price} | Attempt: {attempt+1}/3"
                )

                if status in ["Filled", "FILLED", "Traded", "TRADED"]:
                    final_price = None
                    try:
                        if avg_price and float(avg_price) > 0:
                            final_price = float(avg_price)
                        elif data.get("price") and float(data.get("price")) > 0:
                            final_price = float(data.get("price"))
                    except ValueError:
                        pass

                    if final_price is None or final_price == 0.0:
                        final_price = default_price
                    return final_price
                elif status in ["Rejected", "REJECTED", "Cancelled", "CANCELLED"]:
                    return 0.0
            elif r.status_code in [401, 403]:
                print(
                    f"  [ORDER CHECK ERROR] Auth error {r.status_code} checking order {order_id}."
                )
                break
        except Exception as e:
            print(f"  [ORDER CHECK EXCEPTION] Failed to query status: {e}")

        time.sleep(1.0)

    return default_price


def get_hdfc_order_status(order_id):
    """
    Queries HDFC single order status API.
    Returns the order status (e.g., 'Traded', 'Cancelled', 'Pending') or None if error.
    """
    api_key = settings.HDFC_API_KEY
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        return None

    url = f"{get_hdfc_api_base_url()}/v1/orders/{order_id}?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.get(url, headers=headers, timeout=20, verify=False)
        if r.status_code == 200:
            resp_data = r.json()
            data = resp_data.get("data") or resp_data
            if isinstance(data, list) and len(data) > 0:
                data = data[0]
            status = data.get("order_status") or data.get("status")
            return status
    except Exception as e:
        print(f"  [ORDER STATUS EXCEPTION] Failed to query order {order_id}: {e}")
    return None


def check_broker_position_status(token):
    """
    Checks the status of the position at the broker.
    Returns (is_open, net_qty, average_sell_price).
    If connection fails or credentials missing, returns (True, None, 0.0) to default to standard exit order behavior.
    """
    api_key = settings.HDFC_API_KEY
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        return True, None, 0.0

    url = f"{get_hdfc_api_base_url()}/v1/portfolio/cumulative-positions?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.get(url, headers=headers, timeout=30, verify=False)
        if r.status_code == 200:
            resp_data = r.json()
            data_val = resp_data.get("data", {})
            if isinstance(data_val, dict):
                net_positions = data_val.get("net", [])
            elif isinstance(data_val, list):
                net_positions = data_val
            else:
                net_positions = []

            for p in net_positions:
                if str(p.get("security_id")) == str(token):
                    net_qty = int(p.get("net_qty", 0))
                    avg_sell = float(
                        p.get("average_sell_price") or p.get("t_day_avg_sell_price") or 0.0
                    )
                    is_open = net_qty > 0
                    return is_open, net_qty, avg_sell
            # If not found in positions list at all, it is not open
            return False, 0, 0.0
    except Exception as e:
        print(f"  [POSITION CHECK EXCEPTION] Failed to check overall positions: {e}")

    return True, None, 0.0


def sync_positions_with_broker(state, live=False):
    """
    Queries HDFC overall positions API. If live option positions (net_qty > 0) exist at the broker
    that are not recorded in the state['open_positions'], syncs them into the state.
    """
    if not live:
        return

    api_key = settings.HDFC_API_KEY
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        print("[WARNING] HDFC credentials missing. Skipping broker position sync.")
        return

    url = f"{get_hdfc_api_base_url()}/v1/portfolio/cumulative-positions?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.get(url, headers=headers, timeout=30, verify=False)
        if r.status_code == 200:
            resp_data = r.json()
            data_val = resp_data.get("data", {})
            if isinstance(data_val, dict):
                net_positions = data_val.get("net", [])
            else:
                net_positions = data_val

            if not isinstance(net_positions, list):
                print(
                    f"  [SYNC WARNING] Expected a list in positions response, got: {type(net_positions)}"
                )
                return

            # Map symbol names from HDFC back to our Index names
            symbol_map_rev = {
                "NIFTY": "Nifty 50",
                "BANKNIFTY": "Bank Nifty",
                "MIDCPNIFTY": "NSE Midcap",
            }

            sec_master = None
            dt = getattr(_mod(), "datetime", datetime)
            today_str = dt.today().strftime("%Y-%m-%d")

            for p in net_positions:
                token = str(p.get("security_id"))
                net_qty = int(p.get("net_qty", 0))

                # We only sync long option positions (since our algo only buys options)
                if net_qty <= 0:
                    continue

                segment = p.get("instrument_segment")
                if segment not in ["OPTIDX", "OPTSTK"]:
                    continue

                # Check if this token is already in our state's open positions
                already_recorded = False
                for pos in state.get("open_positions", []):
                    if str(pos.get("Token")) == token:
                        already_recorded = True
                        # Update quantity if it changed
                        if pos.get("Quantity") != net_qty:
                            print(
                                f"  [SYNC] Updating quantity for token {token} from {pos['Quantity']} to {net_qty}."
                            )
                            pos["Quantity"] = net_qty
                        break

                if already_recorded:
                    continue

                # Load security master if not loaded yet
                if sec_master is None:
                    sec_fn = getattr(_mod(), "load_security_master", load_security_master)
                    sec_master = sec_fn()
                    if sec_master is None:
                        print("[ERROR] Cannot sync positions without Security Master.")
                        return

                # Lookup contract details in security master
                contract_rows = sec_master[sec_master["security_id"].astype(str) == token]
                if contract_rows.empty:
                    print(
                        f"  [SYNC WARNING] Token {token} not found in Security Master. Skipping sync."
                    )
                    continue

                contract = contract_rows.iloc[0]
                symbol_name = contract.get("symbol_name")
                index_name = symbol_map_rev.get(symbol_name, symbol_name)

                option_type = contract.get("option_type")
                sig = "CALL" if str(option_type).upper() in ["CE", "CALL"] else "PUT"

                strike_price = float(contract.get("strike_price") or 0.0)
                lot_size = int(contract.get("lot_size") or 1)
                expiry_date = contract.get("expiry_date")

                avg_buy_price = float(
                    p.get("average_buy_price") or p.get("t_day_average_buy_price") or 0.0
                )

                # Fetch current spot price for the index as entry spot estimate
                ticker_map = {
                    "Nifty 50": "^NSEI",
                    "Bank Nifty": "^NSEBANK",
                    "NSE Midcap": "^NSEMDCP50",
                    "Nifty Midcap 50": "^NSEMDCP50",
                }

                ticker = ticker_map.get(index_name)
                price_fn = getattr(_mod(), "get_latest_price", get_latest_price)
                spot = price_fn(ticker) if ticker else strike_price
                if spot is None:
                    spot = strike_price

                # Get VIX from predictions or default
                vix = 16.0
                predictions = state.get("predictions", {}).get(today_str)
                if predictions:
                    vix = predictions.get("IndiaVIX", 16.0)

                new_pos = {
                    "Index": index_name,
                    "Segment": "Options",
                    "Signal": sig,
                    "Confidence": "MEDIUM-LOW",  # default fallback
                    "Entry_Date": today_str,
                    "Entry_Spot": spot,
                    "ATM_Strike": int(strike_price),
                    "Entry_VIX": vix,
                    "Token": int(token) if str(token).isdigit() else token,
                    "Lot_Size": lot_size,
                    "Quantity": net_qty,
                    "Expiry_Date": expiry_date,
                    "Entry_Premium": avg_buy_price,
                    "Live_Order_ID": "EXTERNAL_SYNC",
                    "Transaction_Type": "BUY",
                    "Contract_Details": {
                        k: str(v) if not isinstance(v, (int, float, bool)) else v
                        for k, v in contract.to_dict().items()
                    },
                }

                state.setdefault("open_positions", []).append(new_pos)
                print(
                    f"  [SYNC SUCCESS] Discovered and synced live position: {index_name} {sig} Option (Token: {token}, Qty: {net_qty}, Avg Buy: Rs. {avg_buy_price:.2f})"
                )

            # Clean up any recorded open positions that are no longer active at the broker
            active_tokens = {str(p.get("security_id")) for p in net_positions}
            valid_positions = []
            for pos in state.get("open_positions", []):
                pos_token = str(pos.get("Token"))
                if pos_token in active_tokens:
                    valid_positions.append(pos)
                else:
                    print(
                        f"  [SYNC CLEANUP] Removing orphaned position for token {pos_token} (not active at broker)."
                    )
            state["open_positions"] = valid_positions

    except Exception as e:
        print(f"  [SYNC ERROR] Failed to sync positions with broker: {e}")


def cancel_hdfc_order(order_id):
    """
    Cancels a pending regular order at HDFC Securities.
    """
    if not order_id or order_id == "MOCK_ORDER_123456":
        return {"status": "SUCCESS"}

    api_key = settings.HDFC_API_KEY
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        return {"status": "FAILED", "message": "Missing credentials"}

    url = f"{get_hdfc_api_base_url()}/v1/orders/regular/{order_id}?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.delete(url, headers=headers, timeout=30, verify=False)
        if r.status_code in [200, 201]:
            print(f"  [CANCEL SUCCESS] Successfully cancelled order {order_id}.")
            return {"status": "SUCCESS"}
        else:
            print(
                f"  [CANCEL FAILED] Failed to cancel order {order_id}: HTTP {r.status_code} - {r.text}"
            )
            return {"status": "FAILED", "message": r.text}
    except Exception as e:
        print(f"  [CANCEL EXCEPTION] Exception cancelling order {order_id}: {e}")
        return {"status": "EXCEPTION", "message": str(e)}


def cancel_broker_orders_for_index(target_index):
    """
    Queries the HDFC broker order book and cancels all pending/cancellable orders
    whose underlying symbol matches target_index.
    Returns the count of successfully cancelled orders.
    """
    api_key = settings.HDFC_API_KEY
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        print("[WARNING] Missing credentials for cancel_broker_orders_for_index.")
        return 0

    url = f"{get_hdfc_api_base_url()}/v1/orders?api_key={api_key}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
    }

    symbol_mapping = {
        "Nifty 50": "NIFTY",
        "Bank Nifty": "BANKNIFTY",
        "Finnifty": "FINNIFTY",
        "NSE Midcap": "MIDCPNIFTY",
        "SENSEX": "SENSEX",
    }
    mapped_sym = symbol_mapping.get(target_index)
    if not mapped_sym:
        print(f"[WARNING] Unknown index target: {target_index}")
        return 0

    canceled_count = 0
    req = getattr(_mod(), "requests", default_requests)
    try:
        r = req.get(url, headers=headers, timeout=30, verify=False)
        if r.status_code == 200:
            resp_data = r.json()
            orders = resp_data.get("data", [])
            for o in orders:
                status = str(o.get("status", "")).upper()
                cancellation_allowed = str(o.get("cancellation_allowed", "")).upper() == "YES"

                sym = str(o.get("underlying_symbol", "")).upper()
                tradingsymbol = str(o.get("tradingsymbol", "")).upper()
                company_name = str(o.get("company_name", "")).upper()
                sec_id = str(o.get("security_id", "")).upper()

                match = (
                    mapped_sym in sym
                    or mapped_sym in tradingsymbol
                    or mapped_sym in company_name
                    or mapped_sym in sec_id
                )

                is_pending = status not in ["TRADED", "CANCELLED", "REJECTED", "EXPIRED", "FILLED"]

                if match and (cancellation_allowed or is_pending):
                    order_id = o.get("order_id")
                    if order_id:
                        cancel_fn = getattr(_mod(), "cancel_hdfc_order", cancel_hdfc_order)
                        res = cancel_fn(order_id)
                        if res.get("status") == "SUCCESS":
                            canceled_count += 1
        else:
            print(f"[ERROR] Failed to fetch order book for cancel: HTTP {r.status_code} - {r.text}")
    except Exception as e:
        print(f"[EXCEPTION] Error fetching order book for cancel: {e}")

    return canceled_count
