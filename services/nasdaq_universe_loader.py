"""Universe loader for NASDAQ 100.

Provides a curated list of 100 major NASDAQ-listed stocks with sector
classifications.  Uses plain yfinance-compatible tickers (no suffix).

Public functions:
    load_nasdaq_100()        → list[dict] with symbol, name, sector
    sync_nasdaq_with_db()    → inserts missing stocks into the DB
"""


from services.universe_loader import sync_universe_with_db

# ── NASDAQ 100 constituents ──────────────────────────────────────────────────
# Curated list of 100 stocks, based on the NASDAQ-100 index.
# Symbols are native yfinance tickers (no suffix needed for US equities).

NASDAQ_100_STOCKS: list[dict[str, str]] = [
    # ── Technology ────────────────────────────────────────────────────────
    {"symbol": "AAPL", "name": "Apple Inc.", "sector": "Technology"},
    {"symbol": "MSFT", "name": "Microsoft Corporation", "sector": "Technology"},
    {"symbol": "NVDA", "name": "NVIDIA Corporation", "sector": "Technology"},
    {"symbol": "AVGO", "name": "Broadcom Inc.", "sector": "Technology"},
    {"symbol": "ADBE", "name": "Adobe Inc.", "sector": "Technology"},
    {"symbol": "CRM", "name": "Salesforce Inc.", "sector": "Technology"},
    {"symbol": "AMD", "name": "Advanced Micro Devices Inc.", "sector": "Technology"},
    {"symbol": "INTC", "name": "Intel Corporation", "sector": "Technology"},
    {"symbol": "QCOM", "name": "Qualcomm Inc.", "sector": "Technology"},
    {"symbol": "TXN", "name": "Texas Instruments Inc.", "sector": "Technology"},
    {"symbol": "AMAT", "name": "Applied Materials Inc.", "sector": "Technology"},
    {"symbol": "MU", "name": "Micron Technology Inc.", "sector": "Technology"},
    {"symbol": "LRCX", "name": "Lam Research Corporation", "sector": "Technology"},
    {"symbol": "ADI", "name": "Analog Devices Inc.", "sector": "Technology"},
    {"symbol": "KLAC", "name": "KLA Corporation", "sector": "Technology"},
    {"symbol": "SNPS", "name": "Synopsys Inc.", "sector": "Technology"},
    {"symbol": "CDNS", "name": "Cadence Design Systems Inc.", "sector": "Technology"},
    {"symbol": "MRVL", "name": "Marvell Technology Inc.", "sector": "Technology"},
    {"symbol": "NXPI", "name": "NXP Semiconductors N.V.", "sector": "Technology"},
    {"symbol": "ON", "name": "ON Semiconductor Corporation", "sector": "Technology"},
    # ── Communication Services ────────────────────────────────────────────
    {"symbol": "GOOGL", "name": "Alphabet Inc. (Class A)", "sector": "Communication Services"},
    {"symbol": "GOOG", "name": "Alphabet Inc. (Class C)", "sector": "Communication Services"},
    {"symbol": "META", "name": "Meta Platforms Inc.", "sector": "Communication Services"},
    {"symbol": "NFLX", "name": "Netflix Inc.", "sector": "Communication Services"},
    {"symbol": "CMCSA", "name": "Comcast Corporation", "sector": "Communication Services"},
    {"symbol": "TMUS", "name": "T-Mobile US Inc.", "sector": "Communication Services"},
    {"symbol": "CHTR", "name": "Charter Communications Inc.", "sector": "Communication Services"},
    # ── Consumer Discretionary ────────────────────────────────────────────
    {"symbol": "AMZN", "name": "Amazon.com Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "TSLA", "name": "Tesla Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "BKNG", "name": "Booking Holdings Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "ABNB", "name": "Airbnb Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "LULU", "name": "Lululemon Athletica Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "ROST", "name": "Ross Stores Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "ORLY", "name": "O'Reilly Automotive Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "CPRT", "name": "Copart Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "FAST", "name": "Fastenal Company", "sector": "Consumer Discretionary"},
    {"symbol": "EBAY", "name": "eBay Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "PAYX", "name": "Paychex Inc.", "sector": "Consumer Discretionary"},
    # ── Consumer Staples ──────────────────────────────────────────────────
    {"symbol": "PEP", "name": "PepsiCo Inc.", "sector": "Consumer Staples"},
    {"symbol": "COST", "name": "Costco Wholesale Corporation", "sector": "Consumer Staples"},
    {"symbol": "MDLZ", "name": "Mondelez International Inc.", "sector": "Consumer Staples"},
    {"symbol": "MNST", "name": "Monster Beverage Corporation", "sector": "Consumer Staples"},
    {"symbol": "KDP", "name": "Keurig Dr Pepper Inc.", "sector": "Consumer Staples"},
    {"symbol": "KHC", "name": "The Kraft Heinz Company", "sector": "Consumer Staples"},
    # ── Healthcare ────────────────────────────────────────────────────────
    {"symbol": "AMGN", "name": "Amgen Inc.", "sector": "Healthcare"},
    {"symbol": "GILD", "name": "Gilead Sciences Inc.", "sector": "Healthcare"},
    {"symbol": "VRTX", "name": "Vertex Pharmaceuticals Inc.", "sector": "Healthcare"},
    {"symbol": "REGN", "name": "Regeneron Pharmaceuticals Inc.", "sector": "Healthcare"},
    {"symbol": "ISRG", "name": "Intuitive Surgical Inc.", "sector": "Healthcare"},
    {"symbol": "MRNA", "name": "Moderna Inc.", "sector": "Healthcare"},
    {"symbol": "DXCM", "name": "DexCom Inc.", "sector": "Healthcare"},
    {"symbol": "ILMN", "name": "Illumina Inc.", "sector": "Healthcare"},
    {"symbol": "BIIB", "name": "Biogen Inc.", "sector": "Healthcare"},
    {"symbol": "AZN", "name": "AstraZeneca PLC", "sector": "Healthcare"},
    {"symbol": "IDXX", "name": "IDEXX Laboratories Inc.", "sector": "Healthcare"},
    # ── Industrials ───────────────────────────────────────────────────────
    {"symbol": "HON", "name": "Honeywell International Inc.", "sector": "Industrials"},
    {"symbol": "CSX", "name": "CSX Corporation", "sector": "Industrials"},
    {"symbol": "CTAS", "name": "Cintas Corporation", "sector": "Industrials"},
    {"symbol": "ODFL", "name": "Old Dominion Freight Line Inc.", "sector": "Industrials"},
    {"symbol": "VRSK", "name": "Verisk Analytics Inc.", "sector": "Industrials"},
    {"symbol": "BKR", "name": "Baker Hughes Company", "sector": "Industrials"},
    {"symbol": "ZS", "name": "Zscaler Inc.", "sector": "Industrials"},
    {"symbol": "ANSS", "name": "ANSYS Inc.", "sector": "Industrials"},
    # ── Financial Services ────────────────────────────────────────────────
    {"symbol": "PYPL", "name": "PayPal Holdings Inc.", "sector": "Financial Services"},
    {"symbol": "ADP", "name": "Automatic Data Processing Inc.", "sector": "Financial Services"},
    {"symbol": "FTNT", "name": "Fortinet Inc.", "sector": "Financial Services"},
    {"symbol": "COIN", "name": "Coinbase Global Inc.", "sector": "Financial Services"},
    # ── Software / IT Services ────────────────────────────────────────────
    {"symbol": "PANW", "name": "Palo Alto Networks Inc.", "sector": "Technology"},
    {"symbol": "CRWD", "name": "CrowdStrike Holdings Inc.", "sector": "Technology"},
    {"symbol": "WDAY", "name": "Workday Inc.", "sector": "Technology"},
    {"symbol": "TEAM", "name": "Atlassian Corporation", "sector": "Technology"},
    {"symbol": "DDOG", "name": "Datadog Inc.", "sector": "Technology"},
    {"symbol": "ZM", "name": "Zoom Video Communications Inc.", "sector": "Technology"},
    {"symbol": "SNOW", "name": "Snowflake Inc.", "sector": "Technology"},
    {"symbol": "TTD", "name": "The Trade Desk Inc.", "sector": "Technology"},
    {"symbol": "MELI", "name": "MercadoLibre Inc.", "sector": "Technology"},
    {"symbol": "DASH", "name": "DoorDash Inc.", "sector": "Technology"},
    # ── Utilities / Energy ────────────────────────────────────────────────
    {"symbol": "XEL", "name": "Xcel Energy Inc.", "sector": "Utilities"},
    {"symbol": "EXC", "name": "Exelon Corporation", "sector": "Utilities"},
    {"symbol": "AEP", "name": "American Electric Power Co.", "sector": "Utilities"},
    {"symbol": "CEG", "name": "Constellation Energy Corporation", "sector": "Utilities"},
    {"symbol": "FANG", "name": "Diamondback Energy Inc.", "sector": "Energy"},
    # ── Other / Diversified ───────────────────────────────────────────────
    {"symbol": "SBUX", "name": "Starbucks Corporation", "sector": "Consumer Discretionary"},
    {"symbol": "MAR", "name": "Marriott International Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "MCHP", "name": "Microchip Technology Inc.", "sector": "Technology"},
    {"symbol": "PCAR", "name": "PACCAR Inc.", "sector": "Industrials"},
    {"symbol": "GFS", "name": "GlobalFoundries Inc.", "sector": "Technology"},
    {"symbol": "ENPH", "name": "Enphase Energy Inc.", "sector": "Technology"},
    {"symbol": "LCID", "name": "Lucid Group Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "RIVN", "name": "Rivian Automotive Inc.", "sector": "Consumer Discretionary"},
    {
        "symbol": "TTWO",
        "name": "Take-Two Interactive Software Inc.",
        "sector": "Communication Services",
    },
    {"symbol": "EA", "name": "Electronic Arts Inc.", "sector": "Communication Services"},
    {"symbol": "WBD", "name": "Warner Bros. Discovery Inc.", "sector": "Communication Services"},
    {"symbol": "GEHC", "name": "GE HealthCare Technologies Inc.", "sector": "Healthcare"},
    {"symbol": "SMCI", "name": "Super Micro Computer Inc.", "sector": "Technology"},
    {"symbol": "ARM", "name": "Arm Holdings plc", "sector": "Technology"},
    {"symbol": "PLTR", "name": "Palantir Technologies Inc.", "sector": "Technology"},
    {"symbol": "APP", "name": "AppLovin Corporation", "sector": "Technology"},
    {"symbol": "MSTR", "name": "MicroStrategy Incorporated", "sector": "Technology"},
    {"symbol": "OKTA", "name": "Okta Inc.", "sector": "Technology"},
]


def load_nasdaq_100() -> list[dict[str, str]]:
    """Return the curated NASDAQ 100 stock list.

    Each dict contains: ``{"symbol": "AAPL", "name": "Apple Inc.", "sector": "Technology"}``

    Returns
    -------
    list[dict]
        100 stock definitions ready for ``bootstrap_stocks`` / ``sync_universe_with_db``.
    """
    return list(NASDAQ_100_STOCKS)


def sync_nasdaq_with_db(stock_list: list[dict[str, str]] | None = None) -> None:
    """Sync the NASDAQ 100 universe into the stocks table.

    Delegates to the shared ``sync_universe_with_db`` helper from
    ``universe_loader``.  If *stock_list* is ``None``, loads the default
    NASDAQ 100 list.
    """
    if stock_list is None:
        stock_list = load_nasdaq_100()
    sync_universe_with_db(stock_list)
