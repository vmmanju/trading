"""
Scraper for Screener.in to fetch quarterly fundamental metrics for Indian stocks.
Acts as a fallback when yfinance returns empty or missing quarterly data.
"""

import re

import requests
from bs4 import BeautifulSoup

SCREENER_MAPPINGS = {
    "LTIM.NS": "LTM",
}


def parse_screener_date_to_quarter(date_str: str) -> str | None:
    """Map a date string like 'Mar 2024' or 'Jun 2024' to 'YYYY-QX' format."""
    match = re.search(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{4})", date_str)
    if not match:
        return None
    month, year = match.groups()
    if month in ["Jan", "Feb", "Mar"]:
        q = "Q1"
    elif month in ["Apr", "May", "Jun"]:
        q = "Q2"
    elif month in ["Jul", "Aug", "Sep"]:
        q = "Q3"
    else:
        q = "Q4"
    return f"{year}-{q}"


def get_fiscal_year_matching_quarter(quarter_str: str) -> str:
    """Map a quarter string '2024-Q1' (which is Mar 2024) to the corresponding fiscal year end like 'Mar 2024'."""
    year, q = quarter_str.split("-")
    if q == "Q1":
        # Jan-Mar of Year corresponds to Mar of Year
        return f"Mar {year}"
    else:
        # Apr-Dec of Year corresponds to Mar of Year+1
        return f"Mar {int(year) + 1}"


def scrape_screener_fundamentals(symbol: str) -> list[dict] | None:
    """Scrape Screener.in for quarterly results and annual balance sheet/cash flow to compile fundamental metrics.

    Returns a list of dicts:
    [
        {
            "quarter": "2024-Q1",
            "revenue": float,
            "net_income": float,
            "eps": float,
            "roe": float,
            "roce": float,
            "debt_equity": float,
            "free_cash_flow": float
        },
        ...
    ]
    """
    import time

    print(f"  [Screener] Scraping fundamentals for {symbol} with a 3s safety delay...")
    time.sleep(3.0)

    slug = symbol.replace(".NS", "")
    if symbol in SCREENER_MAPPINGS:
        slug = SCREENER_MAPPINGS[symbol]

    url = f"https://www.screener.in/company/{slug}/consolidated/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }

    r = requests.get(url, headers=headers, timeout=10)
    has_data = False
    if r.status_code == 200:
        soup = BeautifulSoup(r.text, "html.parser")
        quarters_section = soup.find("section", id="quarters")
        if quarters_section:
            q_table = quarters_section.find("table")
            if q_table:
                thead = q_table.find("thead")
                if thead:
                    q_headers = [th.text.strip() for th in thead.find_all("th") if th.text.strip()]
                    if q_headers:
                        has_data = True

    if not has_data:
        url = f"https://www.screener.in/company/{slug}/"
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code != 200:
            print(f"  [Screener] Failed to fetch page for {slug} (status code {r.status_code})")
            return None
        soup = BeautifulSoup(r.text, "html.parser")
    else:
        soup = BeautifulSoup(r.text, "html.parser")

    # 1. Parse top ratios for fallback ROE/ROCE
    top_ratios_data = {}
    top_ratios = soup.find("ul", id="top-ratios")
    if top_ratios:
        for li in top_ratios.find_all("li"):
            name_span = li.find("span", class_="name")
            num_span = li.find("span", class_="number")
            if name_span and num_span:
                name = name_span.text.strip()
                val_str = num_span.text.strip().replace(",", "")
                val_str_clean = re.sub(r"[^\d\.\-]", "", val_str)
                try:
                    top_ratios_data[name] = float(val_str_clean)
                except ValueError:
                    top_ratios_data[name] = val_str

    fallback_roe = (
        top_ratios_data.get("ROE", 0.0) / 100.0
        if ("ROE" in top_ratios_data and isinstance(top_ratios_data["ROE"], (int, float)))
        else None
    )
    fallback_roce = (
        top_ratios_data.get("ROCE", 0.0) / 100.0
        if ("ROCE" in top_ratios_data and isinstance(top_ratios_data["ROCE"], (int, float)))
        else None
    )

    # 2. Parse Quarters section
    quarters_section = soup.find("section", id="quarters")
    if not quarters_section:
        print(f"  [Screener] Quarters section not found for {slug}")
        return None

    q_table = quarters_section.find("table")
    if not q_table:
        print(f"  [Screener] Quarters table not found for {slug}")
        return None

    thead = q_table.find("thead")
    q_headers = [th.text.strip() for th in thead.find_all("th") if th.text.strip()]

    q_rows = {}
    tbody = q_table.find("tbody")
    for tr in tbody.find_all("tr"):
        tds = tr.find_all("td")
        if not tds:
            continue
        row_name = re.sub(r"\s+", " ", tds[0].text.strip())
        row_values = []
        for td in tds[1:]:
            val_str = td.text.strip().replace(",", "")
            if val_str == "" or val_str == "-":
                row_values.append(None)
            else:
                try:
                    row_values.append(float(val_str))
                except ValueError:
                    row_values.append(val_str)
        q_rows[row_name] = row_values

    # Find the quarterly rows
    sales_row = q_rows.get("Sales") or q_rows.get("Sales +")
    net_profit_row = q_rows.get("Net Profit") or q_rows.get("Net Profit +")
    eps_row = q_rows.get("EPS in Rs")
    op_row = q_rows.get("Operating Profit")

    if not sales_row or not net_profit_row:
        print(f"  [Screener] Essential quarterly rows (Sales, Net Profit) not found for {slug}")
        return None

    # 3. Parse Balance Sheet section (annual values)
    bs_section = soup.find("section", id="balance-sheet")
    bs_data = {}
    bs_headers = []
    if bs_section:
        bs_table = bs_section.find("table")
        if bs_table:
            bs_thead = bs_table.find("thead")
            bs_headers = [th.text.strip() for th in bs_thead.find_all("th") if th.text.strip()]

            bs_tbody = bs_table.find("tbody")
            for tr in bs_tbody.find_all("tr"):
                tds = tr.find_all("td")
                if not tds:
                    continue
                row_name = re.sub(r"\s+", " ", tds[0].text.strip())
                row_values = []
                for td in tds[1:]:
                    val_str = td.text.strip().replace(",", "")
                    if val_str == "" or val_str == "-":
                        row_values.append(None)
                    else:
                        try:
                            row_values.append(float(val_str))
                        except ValueError:
                            row_values.append(val_str)
                bs_data[row_name] = row_values

    # 4. Parse Cash Flow section (annual values)
    cf_section = soup.find("section", id="cash-flow")
    cf_data = {}
    cf_headers = []
    if cf_section:
        cf_table = cf_section.find("table")
        if cf_table:
            cf_thead = cf_table.find("thead")
            cf_headers = [th.text.strip() for th in cf_thead.find_all("th") if th.text.strip()]

            cf_tbody = cf_table.find("tbody")
            for tr in cf_tbody.find_all("tr"):
                tds = tr.find_all("td")
                if not tds:
                    continue
                row_name = re.sub(r"\s+", " ", tds[0].text.strip())
                row_values = []
                for td in tds[1:]:
                    val_str = td.text.strip().replace(",", "")
                    if val_str == "" or val_str == "-":
                        row_values.append(None)
                    else:
                        try:
                            row_values.append(float(val_str))
                        except ValueError:
                            row_values.append(val_str)
                cf_data[row_name] = row_values

    # Compile the final result
    records = []
    for i, date_header in enumerate(q_headers):
        quarter_str = parse_screener_date_to_quarter(date_header)
        if not quarter_str:
            continue

        revenue = sales_row[i] if i < len(sales_row) else None
        net_income = net_profit_row[i] if i < len(net_profit_row) else None
        eps = eps_row[i] if (eps_row and i < len(eps_row)) else None
        operating_profit = op_row[i] if (op_row and i < len(op_row)) else None

        # Match with annual balance sheet and cash flows
        fy_header = get_fiscal_year_matching_quarter(quarter_str)

        # Get Balance Sheet indexes
        bs_idx = bs_headers.index(fy_header) if fy_header in bs_headers else -1
        equity = None
        total_assets = None
        total_debt = None
        other_liabilities = None

        if bs_idx != -1:
            share_capital = (
                bs_data.get("Share Capital", [0] * len(bs_headers))[bs_idx]
                or bs_data.get("Equity Capital", [0] * len(bs_headers))[bs_idx]
                or 0.0
            )
            reserves = bs_data.get("Reserves", [0] * len(bs_headers))[bs_idx] or 0.0
            equity = share_capital + reserves
            total_assets = bs_data.get("Total Assets", [None] * len(bs_headers))[bs_idx]
            total_debt = (
                bs_data.get("Borrowings", [None] * len(bs_headers))[bs_idx]
                or bs_data.get("Borrowings +", [None] * len(bs_headers))[bs_idx]
            )
            other_liabilities = (
                bs_data.get("Other Liabilities", [None] * len(bs_headers))[bs_idx]
                or bs_data.get("Other Liabilities +", [None] * len(bs_headers))[bs_idx]
            )

        # Get Cash Flow indexes
        cf_idx = cf_headers.index(fy_header) if fy_header in cf_headers else -1
        annual_fcf = None
        if cf_idx != -1:
            annual_fcf = cf_data.get("Free Cash Flow", [None] * len(cf_headers))[cf_idx]

        # Calculate derived metrics
        roe = fallback_roe
        if net_income is not None and equity:
            # Annualize net income (quarterly net income * 4)
            roe = (net_income * 4.0) / equity

        roce = fallback_roce
        if operating_profit is not None and total_assets and other_liabilities is not None:
            # Capital Employed = Total Assets - Current Liabilities (using Other Liabilities as proxy)
            capital_employed = total_assets - other_liabilities
            if capital_employed > 0:
                # Annualize operating profit
                roce = (operating_profit * 4.0) / capital_employed

        debt_equity = None
        if total_debt is not None and equity:
            debt_equity = total_debt / equity

        # Convert annual FCF to quarterly proxy
        fcf = annual_fcf / 4.0 if annual_fcf is not None else None

        records.append(
            {
                "quarter": quarter_str,
                "revenue": revenue,
                "net_income": net_income,
                "eps": eps,
                "roe": roe,
                "roce": roce,
                "debt_equity": debt_equity,
                "free_cash_flow": fcf,
            }
        )

    return records


if __name__ == "__main__":
    import sys

    test_sym = sys.argv[1] if len(sys.argv) > 1 else "LTIM.NS"
    print(f"Scraping fundamentals for {test_sym}...")
    res = scrape_screener_fundamentals(test_sym)
    if res:
        print(f"Found {len(res)} quarters:")
        for r in res[:5]:
            print(r)
