import random
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from sqlalchemy import select

from app.database import get_db_context
from app.models import Fundamental, Stock
from services.screener_scraper import scrape_screener_fundamentals

# Manual mappings for slugs on Finology
FINOLOGY_MAPPINGS = {
    "LTIM.NS": "LTIM",
}

# Manual mappings for slugs on Screener
SCREENER_MAPPINGS = {
    "LTIM.NS": "LTM",
}


def scrape_finology_ratios(symbol: str):
    """Scrape Finology Ticker for ROE, ROCE, and Debt/Equity."""
    slug = symbol.replace(".NS", "")
    if symbol in FINOLOGY_MAPPINGS:
        slug = FINOLOGY_MAPPINGS[symbol]

    url = f"https://ticker.finology.in/company/{slug}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/110.0.0.0 Safari/537.36"
    }

    r = requests.get(url, headers=headers, timeout=10)
    if r.status_code != 200:
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    text = soup.get_text()

    # 1. Parse ROE
    roe = None
    roe_section_match = re.search(
        r"ROE%\s*(.*?)(?:1 Year\s*([\d\.\-]+)\s*%)", text, re.DOTALL | re.IGNORECASE
    )
    if roe_section_match:
        roe = float(roe_section_match.group(2)) / 100.0
    else:
        roe_match = re.search(r"ROE\s*([\d\.\-]+)\s*%", text, re.IGNORECASE)
        if roe_match:
            roe = float(roe_match.group(1)) / 100.0

    # 2. Parse ROCE
    roce = None
    roce_section_match = re.search(
        r"ROCE\s*%\s*(.*?)(?:1 Year\s*([\d\.\-]+)\s*%)", text, re.DOTALL | re.IGNORECASE
    )
    if roce_section_match:
        roce = float(roce_section_match.group(2)) / 100.0

    # 3. Parse Debt to Equity
    debt_equity = None
    de_section_match = re.search(r"Debt/Equity\s*([\d\.\-]+)", text, re.IGNORECASE)
    if de_section_match:
        debt_equity = float(de_section_match.group(1))
    else:
        lbl = soup.find(id="mainContent_lblDebtEquity")
        if lbl:
            parent_text = lbl.parent.parent.get_text().strip()
            m = re.search(r"Debt/Equity\s*([\d\.\-]+)", parent_text, re.IGNORECASE)
            if m:
                debt_equity = float(m.group(1))
            else:
                nums = re.findall(r"[\d\.\-]+", parent_text)
                if nums:
                    debt_equity = float(nums[0])

    return {"roe": roe, "roce": roce, "debt_equity": debt_equity}


def fill_missing(max_limit=150):
    print("=== Finding Stocks with Missing Fundamentals ===")
    with get_db_context() as db:
        stocks = db.execute(
            select(Stock.id, Stock.symbol, Stock.name)
            .where(Stock.symbol != "ANSS")
            .order_by(Stock.symbol)
        ).all()

        missing_stocks = []
        for stock_id, symbol, name in stocks:
            latest_f = db.execute(
                select(Fundamental)
                .where(Fundamental.stock_id == stock_id)
                .order_by(Fundamental.quarter.desc())
                .limit(1)
            ).scalar_one_or_none()

            if not latest_f or latest_f.roe is None or latest_f.debt_equity is None:
                missing_stocks.append(
                    {
                        "stock_id": stock_id,
                        "symbol": symbol,
                        "name": name,
                        "latest_quarter": latest_f.quarter if latest_f else None,
                        "has_record": latest_f is not None,
                    }
                )

    print(f"Found {len(missing_stocks)} stocks missing ROE and/or Debt-to-Equity.")

    processed = 0
    updated_count = 0

    for i, item in enumerate(missing_stocks):
        if processed >= max_limit:
            print(f"\nReached max limit of {max_limit} stocks to process.")
            break

        symbol = item["symbol"]
        stock_id = item["stock_id"]
        latest_quarter = item["latest_quarter"]

        # Alternate Screener and Finology
        source = "Finology" if i % 2 == 0 else "Screener"
        print(
            f"\n[{i+1}/{len(missing_stocks)}] Processing {symbol} ({item['name']}) using {source}..."
        )

        # Enforce safety delay of 3.0 to 4.5 seconds
        delay = round(random.uniform(3.0, 4.5), 2)
        print(f"  Enforcing safety delay of {delay}s...")
        time.sleep(delay)

        metrics = None
        try:
            if source == "Finology" and not symbol.endswith(".NS"):
                print(f"  {symbol} is a US stock, skipping for now.")
                continue

            if source == "Finology":
                metrics = scrape_finology_ratios(symbol)
                if metrics and (metrics["roe"] is not None or metrics["debt_equity"] is not None):
                    print(f"  Successfully fetched from Finology: {metrics}")
                    with get_db_context() as db:
                        latest_f = db.execute(
                            select(Fundamental)
                            .where(Fundamental.stock_id == stock_id)
                            .order_by(Fundamental.quarter.desc())
                            .limit(1)
                        ).scalar_one_or_none()

                        if latest_f:
                            if metrics["roe"] is not None:
                                latest_f.roe = metrics["roe"]
                            if metrics["roce"] is not None:
                                latest_f.roce = metrics["roce"]
                            if metrics["debt_equity"] is not None:
                                latest_f.debt_equity = metrics["debt_equity"]
                            db.commit()
                            updated_count += 1
                            print(f"  Updated database record for quarter {latest_f.quarter}.")
                else:
                    print(
                        f"  Finology returned no metrics for {symbol}. Trying Screener fallback..."
                    )
                    source = "Screener"

            if source == "Screener":
                screener_data = scrape_screener_fundamentals(symbol)
                if screener_data:
                    latest_scraped = screener_data[-1]
                    print(f"  Successfully fetched from Screener: {latest_scraped}")
                    with get_db_context() as db:
                        latest_f = db.execute(
                            select(Fundamental)
                            .where(Fundamental.stock_id == stock_id)
                            .order_by(Fundamental.quarter.desc())
                            .limit(1)
                        ).scalar_one_or_none()

                        if latest_f:
                            if latest_scraped["roe"] is not None:
                                latest_f.roe = latest_scraped["roe"]
                            if latest_scraped["roce"] is not None:
                                latest_f.roce = latest_scraped["roce"]
                            if latest_scraped["debt_equity"] is not None:
                                latest_f.debt_equity = latest_scraped["debt_equity"]
                            db.commit()
                            updated_count += 1
                            print(f"  Updated database record for quarter {latest_f.quarter}.")
                else:
                    print(f"  Screener also returned no metrics for {symbol}.")

            processed += 1

        except Exception as e:
            print(f"  Error processing {symbol}: {e}")

    print("\n=== Run Complete ===")
    print(f"Processed: {processed} stocks.")
    print(f"Updated in database: {updated_count} records.")


if __name__ == "__main__":
    fill_missing()
