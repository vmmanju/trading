"""
GIFT Nifty Daily Scraper & Database Updater.
Fetches daily GIFT Nifty OHLC quotes from Google Finance / Web endpoints
and updates indices_history.db for same-day options prediction.
"""

import os
import re
import sqlite3
from datetime import datetime

import requests

DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "history",
    "indices_history.db",
)


def fetch_gift_nifty_quote() -> dict:
    """
    Scrapes the latest GIFT Nifty quote from Google Finance (GIFTNIFTY:NSEIX).
    Returns dict with keys: date, open, high, low, close, prev_close.
    """
    url = "https://www.google.com/finance/quote/GIFTNIFTY:NSEIX"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code != 200:
            return {"error": f"HTTP {resp.status_code}"}

        # Extract quote parameters from HTML / AF_initDataCallback
        html = resp.text

        # 1. Search for last price
        price_match = re.search(r'data-last-price="([\d\.]+)"', html)
        if not price_match:
            # Fallback regex for floats near 24k-26k range
            floats = re.findall(r"\b(2[3-6]\d{3}\.\d+)\b", html)
            close_price = float(floats[0]) if floats else None
        else:
            close_price = float(price_match.group(1))

        # 2. Extract Open, High, Low, Prev Close from page text patterns
        open_price = None
        high_price = None
        low_price = None
        prev_close = None

        # Extract numbers near labels
        open_match = re.search(r'Open</div>.*?class="[^"]*">([\d,]+\.?\d*)</div>', html, re.DOTALL)
        if open_match:
            open_price = float(open_match.group(1).replace(",", ""))

        prev_match = re.search(
            r'Previous close</div>.*?class="[^"]*">([\d,]+\.?\d*)</div>', html, re.DOTALL
        )
        if prev_match:
            prev_close = float(prev_match.group(1).replace(",", ""))

        range_match = re.search(
            r'Day range</div>.*?class="[^"]*">([\d,]+\.?\d*)\s*-\s*([\d,]+\.?\d*)</div>',
            html,
            re.DOTALL,
        )
        if range_match:
            low_price = float(range_match.group(1).replace(",", ""))
            high_price = float(range_match.group(2).replace(",", ""))

        today_str = datetime.now().strftime("%Y-%m-%d")

        return {
            "symbol": "^GIFTNIFTY",
            "date": today_str,
            "open": open_price or close_price,
            "high": high_price or close_price,
            "low": low_price or close_price,
            "close": close_price,
            "prev_close": prev_close,
        }
    except Exception as e:
        return {"error": str(e)}


def update_database_with_gift_nifty(quote_data: dict, db_path: str = DEFAULT_DB_PATH) -> bool:
    """
    Inserts or updates the daily GIFT Nifty record in indices_history.db.
    """
    if "error" in quote_data or not quote_data.get("close"):
        print(f"Error fetching GIFT Nifty quote: {quote_data.get('error', 'Missing close price')}")
        return False

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    try:
        # Upsert metadata
        cur.execute(
            "INSERT OR REPLACE INTO indices (id, symbol, name) VALUES (13, '^GIFTNIFTY', 'GIFT Nifty 50 Futures')"
        )

        # Upsert daily price row
        cur.execute(
            """
            INSERT OR REPLACE INTO index_prices (symbol, date, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            (
                quote_data["symbol"],
                quote_data["date"],
                quote_data["open"],
                quote_data["high"],
                quote_data["low"],
                quote_data["close"],
                0.0,
            ),
        )

        conn.commit()
        print(
            f"Successfully updated ^GIFTNIFTY for {quote_data['date']}: Open={quote_data['open']}, Close={quote_data['close']}"
        )
        return True
    except Exception as ex:
        print(f"Failed to update database: {ex}")
        return False
    finally:
        conn.close()


if __name__ == "__main__":
    quote = fetch_gift_nifty_quote()
    print("Scraped Quote:", quote)
    if "error" not in quote:
        update_database_with_gift_nifty(quote)
