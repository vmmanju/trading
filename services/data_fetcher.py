"""
Phase 2: Data ingestion layer.

Fetches historical daily price data via yfinance and stores it in PostgreSQL.
Idempotent, incremental, no duplicates.
"""

import sys
from pathlib import Path

# Ensure project root is on path when run as script (e.g. python services/data_fetcher.py)
_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from datetime import date, datetime, timedelta

import pandas as pd
import yfinance as yf
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.config import settings
from app.database import get_db_context
from app.models import Price, Stock

# --- Pure fetch (no DB) ---


def get_default_price_history_years() -> int:
    """Return the initial fetch window for the current deployment target."""
    env = (settings.ENVIRONMENT or "local").strip().lower()
    if env in {"prod", "production", "web", "cloud", "cloudrun", "cloud_run"}:
        return max(1, int(settings.WEB_PRICE_HISTORY_YEARS))
    return max(1, int(settings.LOCAL_PRICE_HISTORY_YEARS))


def fetch_price_data_from_yfinance(
    symbol: str,
    start_date: date | None = None,
) -> pd.DataFrame:
    """Fetch historical OHLCV data directly using Yahoo v8 Chart API for maximum speed."""
    import json
    import urllib.parse
    import urllib.request

    if start_date is None:
        history_years = get_default_price_history_years()
        start_date = date.today() - timedelta(days=365 * history_years)

    p1 = int(datetime.combine(start_date, datetime.min.time()).timestamp())
    p2 = int(datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).timestamp())

    encoded = urllib.parse.quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&period1={p1}&period2={p2}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            d = json.loads(resp.read().decode("utf-8"))
            result = d["chart"]["result"][0]
            timestamps = result.get("timestamp", [])
            quote = result["indicators"]["quote"][0]
            opens = quote.get("open", [])
            highs = quote.get("high", [])
            lows = quote.get("low", [])
            closes = quote.get("close", [])
            volumes = quote.get("volume", [])

            rows = []
            for t, op, hi, lo, cl, vol in zip(timestamps, opens, highs, lows, closes, volumes):
                if t and cl is not None:
                    dt_val = datetime.fromtimestamp(t).date()
                    if dt_val >= start_date:
                        rows.append(
                            {
                                "date": dt_val,
                                "open": float(op) if op is not None else float(cl),
                                "high": float(hi) if hi is not None else float(cl),
                                "low": float(lo) if lo is not None else float(cl),
                                "close": float(cl),
                                "volume": float(vol) if vol is not None else 0.0,
                            }
                        )
            if rows:
                return pd.DataFrame(rows)
    except Exception:
        pass

    return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])


def fetch_price_data_from_hdfc(
    symbol: str,
    start_date: date | None = None,
) -> pd.DataFrame:
    """
    Attempt to fetch historical/EOD data from HDFC Securities API.
    Raises ValueError/RuntimeError if credentials or network requests fail.
    """
    import requests

    api_key = settings.HDFC_API_KEY
    api_secret = settings.HDFC_API_SECRET
    from app.database import get_hdfc_session_token

    session_token = get_hdfc_session_token()

    if not api_key or not session_token:
        raise ValueError(
            "HDFC API credentials (HDFC_API_KEY) or HDFC_SESSION_TOKEN not configured."
        )

    # Map NSE ticker formatting to standard HDFC symbol format (e.g., RELIANCE.NS -> RELIANCE)
    hdfc_symbol = symbol.replace(".NS", "")

    # Configure endpoint & parameters matching the Symphony/Interactive API spec
    url = "https://api.hdfcsec.com/interactive/historical/candle"

    if start_date is None:
        history_years = get_default_price_history_years()
        start_dt = datetime.now() - timedelta(days=365 * history_years)
    else:
        start_dt = datetime.combine(start_date, datetime.min.time())

    end_dt = datetime.now()

    headers = {
        "Content-Type": "application/json",
        "x-apikey": api_key,
        "Authorization": f"Bearer {session_token}",
    }

    params = {
        "symbol": hdfc_symbol,
        "resolution": "1D",
        "from": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "to": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
    }

    print(f"  Attempting HDFC API download for {symbol}...")
    try:
        response = requests.get(url, headers=headers, params=params, timeout=10)
    except requests.exceptions.SSLError:
        import urllib3

        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        response = requests.get(url, headers=headers, params=params, timeout=10, verify=False)

    if response.status_code != 200:
        raise RuntimeError(f"HDFC API returned HTTP {response.status_code}: {response.text}")

    payload = response.json()
    if not payload or payload.get("status") != "success" or "data" not in payload:
        raise RuntimeError(f"HDFC API payload parsing failed or returned error: {payload}")

    data_list = payload["data"]
    if not data_list:
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])

    # Expecting: [[timestamp_str, open, high, low, close, volume], ...]
    df = pd.DataFrame(data_list, columns=["date", "open", "high", "low", "close", "volume"])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def fetch_price_data(
    symbol: str,
    start_date: date | None = None,
) -> pd.DataFrame:
    """
    Fetch historical OHLCV data using the configured provider.
    Falls back gracefully to yfinance on any HDFC interface errors or unconfigured state.
    """
    provider = (settings.DATA_PROVIDER or "YFINANCE").strip().upper()

    if provider == "HYBRID" and symbol.endswith(".NS"):
        try:
            return fetch_price_data_from_hdfc(symbol, start_date)
        except Exception as e:
            print(
                f"  WARNING: HDFC API download failed for {symbol}: {e}. Falling back to yfinance."
            )

    return fetch_price_data_from_yfinance(symbol, start_date)


# --- DB helpers ---


def get_last_price_date(stock_id: int) -> date | None:
    """Return the latest stored date for the stock, or None if no prices."""
    with get_db_context() as db:
        stmt = (
            select(Price.date)
            .where(Price.stock_id == stock_id)
            .order_by(Price.date.desc())
            .limit(1)
        )
        row = db.execute(stmt).scalar_one_or_none()
        return row


def _to_date(d) -> date:
    """Normalize to Python date (handles pandas Timestamp, datetime, date)."""
    try:
        return d.date()
    except AttributeError:
        pass
    return d if isinstance(d, date) else date.fromisoformat(str(d))


def _existing_dates_for_stock(db, stock_id: int, dates: list[date]) -> set[date]:
    """Return set of dates that already exist for this stock_id."""
    if not dates:
        return set()
    stmt = select(Price.date).where(
        Price.stock_id == stock_id,
        Price.date.in_(dates),
    )
    return set(db.execute(stmt).scalars().all())


def store_price_data(stock_id: int, df: pd.DataFrame) -> tuple[int, int]:
    """
    Insert new price rows only. Skips duplicates (Unique(stock_id, date)).
    Uses bulk insert. Commits once per stock. Returns (inserted_count, skipped_count).
    """
    if df is None or df.empty:
        return 0, 0

    df = df.dropna(subset=["date"])
    if df.empty:
        return 0, 0

    dates = [_to_date(d) for d in df["date"].tolist()]

    with get_db_context() as db:
        existing = _existing_dates_for_stock(db, stock_id, dates)
        to_insert = df[~df["date"].apply(lambda d: _to_date(d) in existing)]
        if to_insert.empty:
            return 0, len(dates)

        rows = []
        for _, r in to_insert.iterrows():
            d = _to_date(r["date"])
            if d in existing:
                continue
            rows.append(
                {
                    "stock_id": stock_id,
                    "date": d,
                    "open": float(r["open"]) if pd.notna(r["open"]) else None,
                    "high": float(r["high"]) if pd.notna(r["high"]) else None,
                    "low": float(r["low"]) if pd.notna(r["low"]) else None,
                    "close": float(r["close"]) if pd.notna(r["close"]) else None,
                    "volume": float(r["volume"]) if pd.notna(r["volume"]) else None,
                }
            )
            existing.add(d)

        if not rows:
            return 0, len(dates)

        try:
            db.add_all([Price(**row) for row in rows])
            # commit happens on exiting get_db_context
        except IntegrityError:
            db.rollback()
            inserted = 0
            for row in rows:
                try:
                    with get_db_context() as inner_db:
                        inner_db.add(Price(**row))
                    inserted += 1
                except IntegrityError:
                    pass
            return inserted, len(dates) - inserted
        except SQLAlchemyError:
            db.rollback()
            raise

    return len(rows), len(dates) - len(rows)


def update_stock_prices(symbol: str) -> tuple[int, int]:
    """
    Fetch Stock from DB, get last stored date, fetch new data from next day,
    store only new rows. Returns (inserted, skipped). Safe to run repeatedly.
    """
    with get_db_context() as db:
        row = db.execute(select(Stock.id).where(Stock.symbol == symbol)).first()
    if row is None:
        print(f"  Skip {symbol}: not in DB")
        return 0, 0

    stock_id = row[0]
    last_date = get_last_price_date(stock_id)
    if last_date is not None:
        start_date = last_date + timedelta(days=1)
        from services.portfolio import get_last_trading_day

        target_max_date = get_last_trading_day(date.today())
        if start_date > target_max_date:
            print(f"  {symbol}: already up to date for last trading day ({target_max_date})")
            return 0, 0
    else:
        start_date = None

    try:
        df = fetch_price_data(symbol, start_date=start_date)
    except Exception as e:
        print(f"  {symbol}: fetch failed - {e}")
        return 0, 0

    if df.empty:
        print(f"  {symbol}: no new data")
        return 0, 0

    try:
        inserted, skipped = store_price_data(stock_id, df)
        print(f"  {symbol}: inserted={inserted}, skipped={skipped}")
        return inserted, skipped
    except SQLAlchemyError as e:
        print(f"  {symbol}: store failed - {e}")
        return 0, 0


def update_all_stocks() -> tuple[int, int, int]:
    """
    Update prices for all stocks in DB. Fails per stock, not entire batch.
    Returns (stocks_processed, total_inserted, total_skipped).
    """
    # Backwards compatible: call the new update_selected_stocks with None
    return update_selected_stocks(None)


def batch_fetch_yfinance(symbols: list[str], start_date: date) -> dict[str, pd.DataFrame]:
    """Fetch price data for multiple symbols in vectorized batch calls, chunked to prevent rate limits."""
    import random
    import time

    if not symbols:
        return {}

    start_str = start_date.isoformat()
    end_str = (date.today() + timedelta(days=1)).isoformat()

    results = {}
    chunk_size = 25
    chunks = [symbols[i : i + chunk_size] for i in range(0, len(symbols), chunk_size)]

    for i, chunk in enumerate(chunks):
        try:
            data = yf.download(
                chunk,
                start=start_str,
                end=end_str,
                progress=False,
                auto_adjust=True,
                threads=False,  # Disable threads to avoid concurrent IP throttling
                group_by="ticker",
            )
            if data is None or data.empty:
                continue

            for sym in chunk:
                try:
                    if len(chunk) == 1:
                        df = data.copy()
                    else:
                        if sym not in data.columns.levels[0]:
                            continue
                        df = data[sym].copy()

                    # Clean and normalize columns
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0).str.lower()
                    else:
                        df.columns = [c.lower() for c in df.columns]

                    df = df.dropna(how="all")
                    if df.empty:
                        continue

                    col_map = {
                        "open": "open",
                        "high": "high",
                        "low": "low",
                        "close": "close",
                        "volume": "volume",
                    }
                    df = df.rename(columns=col_map)
                    required = ["open", "high", "low", "close", "volume"]
                    for c in required:
                        if c not in df.columns:
                            df[c] = None
                    df = df[required].copy()

                    df.index = pd.to_datetime(df.index)
                    if df.index.tz is not None:
                        df.index = df.index.tz_localize(None)
                    df["date"] = df.index.date
                    df = df[["date", "open", "high", "low", "close", "volume"]]
                    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
                    df["date"] = pd.to_datetime(df["date"]).dt.date
                    if not df.empty:
                        results[sym] = df
                except Exception:
                    pass
        except Exception as e:
            print(f"Batch yfinance download failed for chunk {i}: {e}")

        # Jitter delay between chunks to respect rate limits
        if i < len(chunks) - 1:
            time.sleep(random.uniform(2.0, 4.0))

    return results


def update_selected_stocks(symbols: list[str] | None) -> tuple[int, int, int]:
    """Update prices for given list of `symbols` (formatted SYMBOL.NS).

    If `symbols` is None, update all stocks in DB.
    Returns: (stocks_processed, total_inserted, total_skipped)
    """
    from services.portfolio import get_last_trading_day

    target_max_date = get_last_trading_day(date.today())

    with get_db_context() as db:
        if symbols is None:
            rows = db.execute(select(Stock.id, Stock.symbol)).all()
        else:
            rows = db.execute(select(Stock.id, Stock.symbol).where(Stock.symbol.in_(symbols))).all()

    if not rows:
        print("No matching stocks found in DB.")
        return 0, 0, 0

    stock_map = {r[1]: r[0] for r in rows}
    symbols_to_update = []
    min_start_date = None

    for sym, s_id in stock_map.items():
        last_d = get_last_price_date(s_id)
        if last_d is not None:
            s_date = last_d + timedelta(days=1)
            if s_date > target_max_date:
                continue
        else:
            history_years = get_default_price_history_years()
            s_date = date.today() - timedelta(days=365 * history_years)

        symbols_to_update.append((sym, s_id, s_date))
        if min_start_date is None or s_date < min_start_date:
            min_start_date = s_date

    print(
        f"Updating prices for {len(rows)} stock(s) ({len(symbols_to_update)} require new data)..."
    )

    total_inserted = 0
    total_skipped = 0
    processed = len(rows)

    if symbols_to_update and min_start_date:
        provider = (settings.DATA_PROVIDER or "YFINANCE").strip().upper()

        # Fast batch download for YFINANCE provider
        if provider == "YFINANCE" and len(symbols_to_update) > 1:
            sym_list = [item[0] for item in symbols_to_update]
            print(f"Executing batch yfinance download for {len(sym_list)} symbols...")
            batch_results = batch_fetch_yfinance(sym_list, min_start_date)

            for sym, s_id, s_date in symbols_to_update:
                df = batch_results.get(sym)
                if df is not None and not df.empty:
                    df = df[df["date"] >= s_date]
                    if not df.empty:
                        try:
                            ins, skp = store_price_data(s_id, df)
                            total_inserted += ins
                            total_skipped += skp
                            continue
                        except Exception:
                            pass
                # Fallback to single stock update if batch didn't return data for this symbol
                ins, skp = update_stock_prices(sym)
                total_inserted += ins
                total_skipped += skp
        else:
            for sym, s_id, s_date in symbols_to_update:
                ins, skp = update_stock_prices(sym)
                total_inserted += ins
                total_skipped += skp

    return processed, total_inserted, total_skipped


# --- Sector data population ---


# Hardcoded fallback for common NSE-100 stocks (used if yfinance fails)
_NSE_SECTOR_FALLBACK: dict[str, str] = {
    "RELIANCE.NS": "Energy",
    "ONGC.NS": "Energy",
    "BPCL.NS": "Energy",
    "IOC.NS": "Energy",
    "GAIL.NS": "Energy",
    "HINDPETRO.NS": "Energy",
    "TCS.NS": "Technology",
    "INFY.NS": "Technology",
    "WIPRO.NS": "Technology",
    "HCLTECH.NS": "Technology",
    "TECHM.NS": "Technology",
    "LTIM.NS": "Technology",
    "PERSISTENT.NS": "Technology",
    "COFORGE.NS": "Technology",
    "MPHASIS.NS": "Technology",
    "HDFCBANK.NS": "Financial Services",
    "ICICIBANK.NS": "Financial Services",
    "KOTAKBANK.NS": "Financial Services",
    "AXISBANK.NS": "Financial Services",
    "SBIN.NS": "Financial Services",
    "BAJFINANCE.NS": "Financial Services",
    "BAJAJFINSV.NS": "Financial Services",
    "INDUSINDBK.NS": "Financial Services",
    "BANKBARODA.NS": "Financial Services",
    "PNB.NS": "Financial Services",
    "HDFCLIFE.NS": "Financial Services",
    "SBILIFE.NS": "Financial Services",
    "ICICIPRULI.NS": "Financial Services",
    "SUNPHARMA.NS": "Healthcare",
    "DRREDDY.NS": "Healthcare",
    "CIPLA.NS": "Healthcare",
    "DIVISLAB.NS": "Healthcare",
    "APOLLOHOSP.NS": "Healthcare",
    "BIOCON.NS": "Healthcare",
    "LUPIN.NS": "Healthcare",
    "TORNTPHARM.NS": "Healthcare",
    "TATAMOTORS.NS": "Automobile",
    "M&M.NS": "Automobile",
    "MARUTI.NS": "Automobile",
    "BAJAJ-AUTO.NS": "Automobile",
    "HEROMOTOCO.NS": "Automobile",
    "EICHERMOT.NS": "Automobile",
    "TVSMOTOR.NS": "Automobile",
    "TATASTEEL.NS": "Metals & Mining",
    "HINDALCO.NS": "Metals & Mining",
    "JSWSTEEL.NS": "Metals & Mining",
    "VEDL.NS": "Metals & Mining",
    "COALINDIA.NS": "Metals & Mining",
    "NMDC.NS": "Metals & Mining",
    "ITC.NS": "Consumer Staples",
    "HINDUNILVR.NS": "Consumer Staples",
    "NESTLEIND.NS": "Consumer Staples",
    "BRITANNIA.NS": "Consumer Staples",
    "DABUR.NS": "Consumer Staples",
    "GODREJCP.NS": "Consumer Staples",
    "MARICO.NS": "Consumer Staples",
    "COLPAL.NS": "Consumer Staples",
    "TATACONSUM.NS": "Consumer Staples",
    "TITAN.NS": "Consumer Discretionary",
    "TRENT.NS": "Consumer Discretionary",
    "LT.NS": "Industrials",
    "ADANIENT.NS": "Industrials",
    "ADANIPORTS.NS": "Industrials",
    "SIEMENS.NS": "Industrials",
    "ABB.NS": "Industrials",
    "HAL.NS": "Industrials",
    "BEL.NS": "Industrials",
    "NTPC.NS": "Utilities",
    "POWERGRID.NS": "Utilities",
    "TATAPOWER.NS": "Utilities",
    "ADANIGREEN.NS": "Utilities",
    "ULTRACEMCO.NS": "Materials",
    "SHREECEM.NS": "Materials",
    "AMBUJACEM.NS": "Materials",
    "GRASIM.NS": "Materials",
    "PIDILITIND.NS": "Materials",
    "UPL.NS": "Materials",
    "BHARTIARTL.NS": "Communication Services",
    "IDEA.NS": "Communication Services",
    "ASIANPAINT.NS": "Materials",
    "DMART.NS": "Consumer Staples",
    "ZOMATO.NS": "Consumer Discretionary",
    "NAUKRI.NS": "Communication Services",
}


def populate_sectors() -> tuple[int, int]:
    """Populate sector data for all stocks where sector is NULL.

    Uses yfinance Ticker.info to fetch sector. Falls back to
    _NSE_SECTOR_FALLBACK for known symbols.

    Returns (updated_count, failed_count).
    """
    import time

    with get_db_context() as db:
        rows = db.execute(select(Stock.id, Stock.symbol).where(Stock.sector.is_(None))).all()

    if not rows:
        print("All stocks already have sector data.")
        return 0, 0

    print(f"Populating sectors for {len(rows)} stocks...")
    updated = 0
    failed = 0

    for stock_id, symbol in rows:
        sector = None

        # Try yfinance first
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info
            sector = info.get("sector") or info.get("industry")
            time.sleep(0.3)  # Rate-limit-safe delay
        except Exception as e:
            print(f"  {symbol}: yfinance lookup failed - {e}")

        # Fallback to hardcoded mapping
        if not sector:
            sector = _NSE_SECTOR_FALLBACK.get(symbol)

        if sector:
            try:
                with get_db_context() as db:
                    stock = db.execute(
                        select(Stock).where(Stock.id == stock_id)
                    ).scalar_one_or_none()
                    if stock:
                        stock.sector = sector
                updated += 1
                print(f"  {symbol}: {sector}")
            except Exception as e:
                print(f"  {symbol}: DB update failed - {e}")
                failed += 1
        else:
            print(f"  {symbol}: no sector found")
            failed += 1

    print(f"Sector population: updated={updated}, failed={failed}")
    return updated, failed


# --- Bootstrap ---


def bootstrap_stocks(stock_list: list[dict]) -> int:
    """
    Insert stocks only if symbol not already present. Do not overwrite.
    Each dict: {"symbol": "...", "name": "...", "sector": "..."}.
    Returns count of newly inserted stocks.
    """
    if not stock_list:
        return 0

    inserted = 0
    with get_db_context() as db:
        for item in stock_list:
            symbol = item.get("symbol")
            if not symbol:
                continue
            existing = db.execute(select(Stock).where(Stock.symbol == symbol)).scalar_one_or_none()
            if existing is not None:
                continue
            db.add(
                Stock(
                    symbol=symbol,
                    name=item.get("name"),
                    sector=item.get("sector"),
                )
            )
            inserted += 1
    return inserted


# --- CLI ---


def _run_cli() -> None:
    """Bootstrap sample stocks and update prices, factors, and scores."""
    SAMPLE_STOCKS = [
        {"symbol": "RELIANCE.NS", "name": "Reliance Industries", "sector": "Energy"},
        {"symbol": "TCS.NS", "name": "Tata Consultancy Services", "sector": "Technology"},
        {"symbol": "HDFCBANK.NS", "name": "HDFC Bank", "sector": "Financials"},
        {"symbol": "INFY.NS", "name": "Infosys", "sector": "Technology"},
        {"symbol": "ICICIBANK.NS", "name": "ICICI Bank", "sector": "Financials"},
    ]

    print("Bootstrapping sample stocks...")
    added = bootstrap_stocks(SAMPLE_STOCKS)
    print(f"  New stocks added: {added}")

    from services.stock_update_pipeline import update_stocks_and_scores

    summary = update_stocks_and_scores(force_recompute=True)

    print()
    print("--- Validation checklist ---")
    print(f"  Total stocks processed: {summary['processed']}")
    print(f"  Total rows inserted:    {summary['inserted']}")
    print(f"  Total skipped:          {summary['skipped']}")
    print(f"  Factors/scores refreshed: {summary['recomputed']}")
    print("---")


if __name__ == "__main__":
    _run_cli()
