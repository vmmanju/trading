"""
Service to fetch and store quarterly fundamental data from yfinance.
Populates the 'fundamentals' table for stock analysis, AI Assistant ranking, and comparison.
Supports overwriting with the single latest quarter fundamentals to eliminate table bloat.
"""

import concurrent.futures
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

# Set global socket timeout to prevent hanging requests
socket.setdefaulttimeout(15)

import pandas as pd
import yfinance as yf
from sqlalchemy import and_, delete, select

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from app.database import get_db_context
from app.models import Fundamental, Stock


def get_quarter_str(dt: Any) -> str:
    """Map a datetime or Timestamp to a quarter string like '2026-Q2'."""
    if isinstance(dt, str):
        try:
            dt = pd.to_datetime(dt)
        except Exception:
            return "2026-Q2"
    year = dt.year
    month = dt.month
    if month <= 3:
        q = "Q1"
    elif month <= 6:
        q = "Q2"
    elif month <= 9:
        q = "Q3"
    else:
        q = "Q4"
    return f"{year}-{q}"


def safe_div(a: float | None, b: float | None) -> float | None:
    if a is not None and b is not None and b != 0:
        return float(a) / float(b)
    return None


def fetch_and_store_fundamentals(
    symbol: str,
    stock_id: int,
    overwrite_latest_only: bool = True,
) -> bool:
    """Fetch quarterly fundamental data from yfinance with Screener/Finology fallback.
    
    If overwrite_latest_only is True, removes all older historical quarter rows for this stock
    and saves only the latest available quarter result.
    """
    q_fin = None
    q_bs = None
    q_cf = None
    info = {}

    try:
        ticker = yf.Ticker(symbol)
        q_fin = ticker.quarterly_financials
        q_bs = ticker.quarterly_balance_sheet
        q_cf = ticker.quarterly_cashflow
        try:
            info = ticker.info or {}
        except Exception:
            info = {}
    except Exception as e:
        print(f"  {symbol}: yfinance fetch failed - {e}")

    # Fallback to Screener / Finology for Indian stocks if yfinance returned empty
    if (q_fin is None or q_fin.empty) and symbol.endswith(".NS"):
        from services.screener_scraper import scrape_screener_fundamentals

        screener_data = scrape_screener_fundamentals(symbol)
        if screener_data:
            with get_db_context() as db:
                if overwrite_latest_only:
                    db.execute(delete(Fundamental).where(Fundamental.stock_id == stock_id))
                    latest_item = screener_data[0]
                    new_f = Fundamental(
                        stock_id=stock_id,
                        quarter=latest_item["quarter"],
                        revenue=latest_item["revenue"],
                        net_income=latest_item["net_income"],
                        eps=latest_item["eps"],
                        roe=latest_item["roe"],
                        roce=latest_item["roce"],
                        debt_equity=latest_item["debt_equity"],
                        free_cash_flow=latest_item["free_cash_flow"],
                    )
                    db.add(new_f)
                else:
                    for q_dict in screener_data:
                        quarter_str = q_dict["quarter"]
                        stmt = select(Fundamental).where(
                            and_(
                                Fundamental.stock_id == stock_id,
                                Fundamental.quarter == quarter_str,
                            )
                        )
                        existing = db.execute(stmt).scalar_one_or_none()
                        if existing:
                            existing.revenue = q_dict["revenue"]
                            existing.net_income = q_dict["net_income"]
                            existing.eps = q_dict["eps"]
                            existing.roe = q_dict["roe"]
                            existing.roce = q_dict["roce"]
                            existing.debt_equity = q_dict["debt_equity"]
                            existing.free_cash_flow = q_dict["free_cash_flow"]
                        else:
                            new_f = Fundamental(
                                stock_id=stock_id,
                                quarter=quarter_str,
                                revenue=q_dict["revenue"],
                                net_income=q_dict["net_income"],
                                eps=q_dict["eps"],
                                roe=q_dict["roe"],
                                roce=q_dict["roce"],
                                debt_equity=q_dict["debt_equity"],
                                free_cash_flow=q_dict["free_cash_flow"],
                            )
                            db.add(new_f)
                db.commit()
            return True

    # If yfinance still empty, check if we have basic ratios from Finology
    if (q_fin is None or q_fin.empty) and symbol.endswith(".NS"):
        try:
            from scripts.fill_missing_fundamentals import scrape_finology_ratios

            fin_ratios = scrape_finology_ratios(symbol)
            if fin_ratios and any(v is not None for v in fin_ratios.values()):
                with get_db_context() as db:
                    if overwrite_latest_only:
                        db.execute(delete(Fundamental).where(Fundamental.stock_id == stock_id))
                    new_f = Fundamental(
                        stock_id=stock_id,
                        quarter="2026-Q2",
                        revenue=None,
                        net_income=None,
                        eps=None,
                        roe=fin_ratios.get("roe"),
                        roce=fin_ratios.get("roce"),
                        debt_equity=fin_ratios.get("debt_equity"),
                        free_cash_flow=None,
                    )
                    db.add(new_f)
                    db.commit()
                return True
        except Exception:
            pass

    if q_fin is None or q_fin.empty:
        # Check if info dict has any fundamental metrics
        if info and any(
            k in info for k in ["trailingEps", "returnOnEquity", "totalRevenue", "debtToEquity"]
        ):
            de_val = (
                info.get("debtToEquity") / 100.0
                if info.get("debtToEquity") is not None
                else None
            )
            with get_db_context() as db:
                if overwrite_latest_only:
                    db.execute(delete(Fundamental).where(Fundamental.stock_id == stock_id))
                new_f = Fundamental(
                    stock_id=stock_id,
                    quarter="2026-Q2",
                    revenue=info.get("totalRevenue"),
                    net_income=info.get("netIncomeToCommon"),
                    eps=info.get("trailingEps") or info.get("forwardEps"),
                    roe=info.get("returnOnEquity"),
                    roce=None,
                    debt_equity=de_val,
                    free_cash_flow=info.get("freeCashflow"),
                )
                db.add(new_f)
                db.commit()
            return True
        return False

    # Combine data - quarters are columns (Timestamps)
    all_quarters = sorted(
        list(
            set(q_fin.columns if q_fin is not None else [])
            | set(q_bs.columns if q_bs is not None else [])
            | set(q_cf.columns if q_cf is not None else [])
        ),
        reverse=True,
    )

    if not all_quarters:
        return False

    quarters_to_process = [all_quarters[0]] if overwrite_latest_only else all_quarters

    with get_db_context() as db:
        if overwrite_latest_only:
            # Clear all older records for this stock
            db.execute(delete(Fundamental).where(Fundamental.stock_id == stock_id))

        for q_date in quarters_to_process:
            quarter_str = get_quarter_str(q_date)

            def get_val(df, row_name):
                if (
                    df is not None
                    and not df.empty
                    and row_name in df.index
                    and q_date in df.columns
                ):
                    val = df.loc[row_name, q_date]
                    if pd.notna(val):
                        if isinstance(val, (pd.Series, pd.DataFrame)):
                            return float(val.iloc[0])
                        return float(val)
                return None

            revenue = get_val(q_fin, "Total Revenue") or info.get("totalRevenue")
            net_income = get_val(q_fin, "Net Income") or info.get("netIncomeToCommon")
            eps = (
                get_val(q_fin, "Basic EPS")
                or get_val(q_fin, "Diluted EPS")
                or info.get("trailingEps")
            )

            equity = get_val(q_bs, "Stockholders Equity")
            total_assets = get_val(q_bs, "Total Assets")
            total_debt = get_val(q_bs, "Total Debt")
            current_liabilities = get_val(q_bs, "Current Liabilities")
            ebit = get_val(q_fin, "EBIT")

            fcf = get_val(q_cf, "Free Cash Flow") or info.get("freeCashflow")

            roe = (
                safe_div(net_income, equity)
                if (net_income is not None and equity is not None)
                else info.get("returnOnEquity")
            )

            roce = None
            if ebit is not None and total_assets is not None:
                denom = total_assets - (current_liabilities or 0)
                roce = safe_div(ebit, denom)

            debt_equity = (
                safe_div(total_debt, equity)
                if (total_debt is not None and equity is not None)
                else (
                    (info.get("debtToEquity") / 100.0)
                    if info.get("debtToEquity") is not None
                    else None
                )
            )

            new_f = Fundamental(
                stock_id=stock_id,
                quarter=quarter_str,
                revenue=revenue,
                net_income=net_income,
                eps=eps,
                roe=roe,
                roce=roce,
                debt_equity=debt_equity,
                free_cash_flow=fcf,
            )
            db.add(new_f)

        db.commit()
    return True


def update_all_fundamentals(
    limit: int | None = None,
    force_refresh: bool = True,
    overwrite_latest_only: bool = True,
    max_workers: int = 8,
) -> dict[str, Any]:
    """Update fundamentals across all stocks using parallel execution."""
    with get_db_context() as db:
        stocks = db.execute(select(Stock.id, Stock.symbol).order_by(Stock.symbol)).all()
        if not force_refresh:
            existing_stock_ids = set(
                db.execute(select(Fundamental.stock_id).distinct()).scalars().all()
            )
        else:
            existing_stock_ids = set()

    if not stocks:
        print("No stocks found in DB.")
        return {"processed": 0, "successful": 0}

    stocks_to_update = [(sid, sym) for sid, sym in stocks if sid not in existing_stock_ids]
    if limit:
        stocks_to_update = stocks_to_update[:limit]

    print("=========================================================================")
    print(" EXECUTING LATEST QUARTER FUNDAMENTAL UPDATE PIPELINE")
    print("=========================================================================")
    print(f"Total stocks in DB:                  {len(stocks)}")
    print(f"Stocks to process:                   {len(stocks_to_update)}")
    print(f"Mode:                                {'Overwrite with Latest Quarter Only' if overwrite_latest_only else 'Keep All Quarters'}")
    print(f"Parallel Workers:                    {max_workers}")
    print("-------------------------------------------------------------------------")

    processed = 0
    successful = 0
    t0 = time.time()

    def _worker(item):
        stock_id, symbol = item
        try:
            ok = fetch_and_store_fundamentals(
                symbol=symbol,
                stock_id=stock_id,
                overwrite_latest_only=overwrite_latest_only,
            )
            return symbol, ok, None
        except Exception as err:
            return symbol, False, str(err)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_worker, item): item for item in stocks_to_update}
        for future in concurrent.futures.as_completed(futures):
            processed += 1
            symbol, ok, err = future.result()
            if ok:
                successful += 1
            if processed % 25 == 0 or processed == len(stocks_to_update):
                pct = (processed / len(stocks_to_update)) * 100.0
                elapsed = time.time() - t0
                print(f"  [{processed:3d}/{len(stocks_to_update):3d}] ({pct:5.1f}%) | Successful: {successful:3d} | Elapsed: {elapsed:.1f}s")

    elapsed_total = time.time() - t0
    print("\n-------------------------------------------------------------------------")
    print(f" Fundamental Update Complete in {elapsed_total:.1f}s")
    print(f" Total Processed:   {processed}")
    print(f" Total Successful:  {successful} ({(successful/processed*100.0 if processed else 0):.1f}%)")
    print("=========================================================================\n")

    return {
        "processed": processed,
        "successful": successful,
        "elapsed_seconds": round(elapsed_total, 2),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Update stock fundamentals with latest quarter results")
    parser.add_argument("--limit", type=int, default=None, help="Optional stock limit")
    parser.add_argument("--symbol", type=str, default=None, help="Target specific symbol")
    parser.add_argument("--workers", type=int, default=8, help="Number of parallel worker threads")
    parser.add_argument("--keep-history", action="store_true", help="Keep historical quarters instead of overwriting")
    args = parser.parse_args()

    overwrite = not args.keep_history

    if args.symbol:
        with get_db_context() as db:
            s = db.execute(select(Stock.id).where(Stock.symbol == args.symbol)).first()
            if s:
                ok = fetch_and_store_fundamentals(
                    args.symbol,
                    s[0],
                    overwrite_latest_only=overwrite,
                )
                print(f"{args.symbol}: {'Success' if ok else 'Failed'}")
            else:
                print(f"Symbol {args.symbol} not found in DB.")
    else:
        update_all_fundamentals(
            limit=args.limit,
            force_refresh=True,
            overwrite_latest_only=overwrite,
            max_workers=args.workers,
        )
