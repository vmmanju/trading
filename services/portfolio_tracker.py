"""Helpers for persisted portfolio tracker positions and live valuation."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

import pandas as pd
from sqlalchemy import delete, func, select

from app.database import engine, get_db_context
from app.models import PortfolioSale, PortfolioTrackerPosition, Price, Stock
from services.data_fetcher import fetch_price_data

TRACKER_COLUMNS = ["symbol", "invested_amount", "quantity"]


def normalize_symbol(s: str) -> str:
    """Normalize Indian equity tickers to standard NSE format (.NS)."""
    sym = str(s).strip().upper()
    if not sym:
        return ""
    if not sym.endswith(".NS") and not sym.endswith(".BO") and not sym.startswith("^"):
        return f"{sym}.NS"
    return sym


def _ensure_tracker_table() -> None:
    """Create the tracker table on-demand if the migration has not run yet."""
    PortfolioTrackerPosition.__table__.create(bind=engine, checkfirst=True)


def normalize_tracker_positions(
    rows: Iterable[dict[str, Any]] | pd.DataFrame | None,
) -> list[dict[str, float | str]]:
    """Normalize UI-edited tracker rows into validated tracker records."""
    if rows is None:
        return []

    if isinstance(rows, pd.DataFrame):
        df = rows.copy()
    else:
        df = pd.DataFrame(list(rows))

    if df.empty:
        return []

    for col in TRACKER_COLUMNS:
        if col not in df.columns:
            df[col] = None

    df = df[TRACKER_COLUMNS].copy()
    df["symbol"] = df["symbol"].fillna("").astype(str).str.strip().str.upper()
    df["invested_amount"] = pd.to_numeric(df["invested_amount"], errors="coerce")
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df = df[(df["symbol"] != "") & df["invested_amount"].notna() & df["quantity"].notna()]
    df = df[(df["invested_amount"] >= 0) & (df["quantity"] > 0)]
    df = df.drop_duplicates(subset=["symbol"], keep="last")
    if df.empty:
        return []
    return df.sort_values("symbol").to_dict("records")


def load_tracked_positions(user_id: int | None = None) -> list[dict[str, float | str]]:
    """Load persisted portfolio tracker rows for one user."""
    _ensure_tracker_table()
    with get_db_context() as db:
        stmt = select(
            PortfolioTrackerPosition.symbol,
            PortfolioTrackerPosition.invested_amount,
            PortfolioTrackerPosition.quantity,
        ).order_by(PortfolioTrackerPosition.symbol)
        if user_id is None:
            stmt = stmt.where(PortfolioTrackerPosition.user_id.is_(None))
        else:
            stmt = stmt.where(PortfolioTrackerPosition.user_id == user_id)
        rows = db.execute(stmt).all()

    return [
        {
            "symbol": row.symbol,
            "invested_amount": float(row.invested_amount or 0.0),
            "quantity": float(row.quantity or 0.0),
        }
        for row in rows
    ]



def save_tracked_positions(
    rows: Iterable[dict[str, Any]] | pd.DataFrame | None,
    user_id: int | None = None,
) -> list[dict[str, float | str]]:
    """Replace the tracked positions for a user with the provided normalized rows."""
    _ensure_tracker_table()
    positions = normalize_tracker_positions(rows)
    symbols = [row["symbol"] for row in positions]

    with get_db_context() as db:
        delete_stmt = delete(PortfolioTrackerPosition)
        if user_id is None:
            delete_stmt = delete_stmt.where(PortfolioTrackerPosition.user_id.is_(None))
        else:
            delete_stmt = delete_stmt.where(PortfolioTrackerPosition.user_id == user_id)
        db.execute(delete_stmt)

        stock_map: dict[str, int] = {}
        if symbols:
            all_search = set()
            for s in symbols:
                all_search.add(str(s))
                all_search.add(normalize_symbol(s))
                all_search.add(str(s).replace(".NS", ""))
            stock_rows = db.execute(
                select(Stock.id, Stock.symbol).where(Stock.symbol.in_(list(all_search)))
            ).all()
            for stock_id, symbol in stock_rows:
                stock_map[symbol] = stock_id
                stock_map[normalize_symbol(symbol)] = stock_id
                stock_map[str(symbol).replace(".NS", "")] = stock_id

        for row in positions:
            sym_str = str(row["symbol"])
            db.add(
                PortfolioTrackerPosition(
                    user_id=user_id,
                    stock_id=stock_map.get(sym_str) or stock_map.get(normalize_symbol(sym_str)) or stock_map.get(sym_str.replace(".NS", "")),
                    symbol=sym_str,
                    invested_amount=float(row["invested_amount"]),
                    quantity=float(row["quantity"]),
                )
            )

    return positions


def _load_latest_prices(symbols: list[str]) -> dict[str, dict[str, Any]]:
    if not symbols:
        return {}

    all_search_syms = set()
    for s in symbols:
        all_search_syms.add(str(s))
        all_search_syms.add(normalize_symbol(s))
        all_search_syms.add(str(s).replace(".NS", ""))

    latest_price_subquery = (
        select(
            Price.stock_id.label("stock_id"),
            func.max(Price.date).label("latest_date"),
        )
        .group_by(Price.stock_id)
        .subquery()
    )

    with get_db_context() as db:
        rows = db.execute(
            select(Stock.symbol, Price.close, Price.date)
            .join(latest_price_subquery, latest_price_subquery.c.stock_id == Stock.id)
            .join(
                Price,
                (Price.stock_id == latest_price_subquery.c.stock_id)
                & (Price.date == latest_price_subquery.c.latest_date),
            )
            .where(Stock.symbol.in_(list(all_search_syms)))
        ).all()

    res: dict[str, dict[str, Any]] = {}
    for sym, close, price_date in rows:
        p_info = {
            "current_price": float(close) if close is not None else None,
            "price_date": price_date,
            "price_source": "database",
        }
        res[sym] = p_info
        res[normalize_symbol(sym)] = p_info
        res[str(sym).replace(".NS", "")] = p_info
    return res


def _load_live_prices(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Fetch the latest available close directly from the upstream data source."""
    live_prices: dict[str, dict[str, Any]] = {}
    for symbol in symbols:
        try:
            norm_sym = normalize_symbol(symbol)
            df = None
            try:
                df = fetch_price_data(symbol)
            except Exception:
                pass

            if (df is None or df.empty) and norm_sym != symbol:
                try:
                    df = fetch_price_data(norm_sym)
                except Exception:
                    pass

            if df is None or df.empty:
                import yfinance as yf
                yf_data = yf.download(norm_sym, period="5d", interval="1d", progress=False, auto_adjust=False)
                if isinstance(yf_data.columns, pd.MultiIndex):
                    yf_data.columns = yf_data.columns.get_level_values(0)
                if not yf_data.empty:
                    df = yf_data.copy()
                    df.columns = [str(c).lower() for c in df.columns]
                    df["date"] = pd.to_datetime(df.index).strftime("%Y-%m-%d")

            if df is not None and not df.empty:
                close_col = "close" if "close" in df.columns else ("Close" if "Close" in df.columns else None)
                if close_col:
                    valid_close = df.dropna(subset=[close_col])
                    if not valid_close.empty:
                        latest_row = valid_close.iloc[-1]
                        close_value = latest_row.get(close_col)
                        price_date = latest_row.get("date", latest_row.name if hasattr(latest_row, "name") else None)
                        if isinstance(price_date, pd.Timestamp):
                            price_date = price_date.strftime("%Y-%m-%d")
                        elif isinstance(price_date, (datetime, date)):
                            price_date = price_date.isoformat()

                        p_info = {
                            "current_price": float(close_value),
                            "price_date": str(price_date) if price_date else None,
                            "price_source": "live",
                        }
                        live_prices[str(symbol)] = p_info
                        live_prices[norm_sym] = p_info
                        live_prices[str(symbol).replace(".NS", "")] = p_info
        except Exception as e_live:
            print(f"[PORTFOLIO TRACKER] Error fetching live price for {symbol}: {e_live}")
    return live_prices


def build_tracker_snapshot(
    rows: Iterable[dict[str, Any]] | pd.DataFrame | None = None,
    user_id: int | None = None,
    prefer_live: bool = False,
) -> dict[str, Any]:
    """Build a valuation snapshot using DB prices or optional live price overlays."""
    _ensure_tracker_table()
    positions = normalize_tracker_positions(
        rows if rows is not None else load_tracked_positions(user_id=user_id)
    )
    if not positions:
        empty_df = pd.DataFrame(
            columns=[
                "Symbol",
                "Invested Amount",
                "Quantity",
                "Average Cost",
                "Current Price",
                "Current Amount",
                "P&L",
                "P&L %",
                "Price Date",
                "Price Source",
            ]
        )
        return {"positions_df": empty_df, "summary": {}, "missing_prices": []}

    price_map = _load_latest_prices([str(row["symbol"]) for row in positions])
    if prefer_live:
        live_price_map = _load_live_prices([str(row["symbol"]) for row in positions])
        price_map.update(live_price_map)
    else:
        # Automatic live fallback for any stock missing from database
        missing_syms = [
            str(row["symbol"])
            for row in positions
            if str(row["symbol"]) not in price_map or price_map[str(row["symbol"])].get("current_price") is None
        ]
        if missing_syms:
            live_price_map = _load_live_prices(missing_syms)
            price_map.update(live_price_map)

    display_rows: list[dict[str, Any]] = []
    missing_prices: list[str] = []

    for row in positions:
        symbol = str(row["symbol"])
        invested = float(row["invested_amount"])
        quantity = float(row["quantity"])
        price_info = price_map.get(symbol) or price_map.get(normalize_symbol(symbol)) or price_map.get(symbol.replace(".NS", "")) or {}
        current_price = price_info.get("current_price")
        current_amount = current_price * quantity if current_price is not None else None
        pnl = current_amount - invested if current_amount is not None else None
        pnl_pct = (pnl / invested) if (pnl is not None and invested > 0) else None
        if current_price is None:
            missing_prices.append(symbol)

        display_rows.append(
            {
                "Symbol": symbol,
                "Invested Amount": invested,
                "Quantity": quantity,
                "Average Cost": invested / quantity if quantity > 0 else None,
                "Current Price": current_price,
                "Current Amount": current_amount,
                "P&L": pnl,
                "P&L %": pnl_pct,
                "Price Date": price_info.get("price_date"),
                "Price Source": price_info.get("price_source", "database"),
            }
        )

    positions_df = pd.DataFrame(display_rows).sort_values("Symbol").reset_index(drop=True)
    total_invested = float(positions_df["Invested Amount"].fillna(0).sum())
    total_current = float(positions_df["Current Amount"].fillna(0).sum())
    total_pnl = total_current - total_invested
    priced_positions = int(positions_df["Current Price"].notna().sum())
    total_positions = len(positions_df)
    latest_price_date = None
    if positions_df["Price Date"].notna().any():
        latest_price_date = positions_df["Price Date"].dropna().max()

    summary = {
        "total_invested": total_invested,
        "total_current": total_current,
        "total_pnl": total_pnl,
        "total_pnl_pct": (total_pnl / total_invested) if total_invested > 0 else None,
        "priced_positions": priced_positions,
        "total_positions": total_positions,
        "latest_price_date": latest_price_date,
    }
    return {"positions_df": positions_df, "summary": summary, "missing_prices": missing_prices}


def _ensure_sales_table() -> None:
    PortfolioSale.__table__.create(bind=engine, checkfirst=True)


def record_sale(
    user_id: int | None,
    symbol: str,
    quantity_sold: float,
    total_sale_amount: float,
    sell_date: datetime | None = None,
) -> dict[str, Any]:
    """Record a sale, calculate realized PnL, and update the existing tracker position."""
    _ensure_tracker_table()
    _ensure_sales_table()

    if sell_date is None:
        sell_date = datetime.utcnow()

    symbol = symbol.strip().upper()

    with get_db_context() as db:
        # Find the existing position
        stmt = select(PortfolioTrackerPosition).where(PortfolioTrackerPosition.symbol == symbol)
        if user_id is None:
            stmt = stmt.where(PortfolioTrackerPosition.user_id.is_(None))
        else:
            stmt = stmt.where(PortfolioTrackerPosition.user_id == user_id)

        position = db.execute(stmt).scalar_one_or_none()

        if not position:
            raise ValueError(f"Cannot record sale: No existing position found for {symbol}")

        if quantity_sold > position.quantity:
            raise ValueError(
                f"Cannot sell {quantity_sold} shares: Only {position.quantity} shares held."
            )

        # Calculate Average Cost and Realized P/L
        average_cost = (
            position.invested_amount / position.quantity if position.quantity > 0 else 0.0
        )
        realized_pnl = total_sale_amount - (average_cost * quantity_sold)

        # Create sale record
        sale = PortfolioSale(
            user_id=user_id,
            stock_id=position.stock_id,
            symbol=symbol,
            sell_date=sell_date,
            quantity=quantity_sold,
            total_sale_amount=total_sale_amount,
            realized_pnl=realized_pnl,
        )
        db.add(sale)

        # Update or delete position
        new_quantity = position.quantity - quantity_sold
        if new_quantity <= 1e-6:  # Close enough to zero
            db.delete(position)
        else:
            # Proportionally reduce the invested amount
            position.invested_amount = position.invested_amount - (average_cost * quantity_sold)
            position.quantity = new_quantity

        db.commit()

        return {
            "symbol": symbol,
            "quantity_sold": quantity_sold,
            "total_sale_amount": total_sale_amount,
            "realized_pnl": realized_pnl,
            "remaining_quantity": new_quantity if new_quantity > 1e-6 else 0.0,
        }


def delete_sale(sale_id: int, user_id: int | None = None) -> bool:
    """Delete a sale and restore the tracked position accordingly."""
    _ensure_tracker_table()
    _ensure_sales_table()

    with get_db_context() as db:
        stmt = select(PortfolioSale).where(PortfolioSale.id == sale_id)
        if user_id is None:
            stmt = stmt.where(PortfolioSale.user_id.is_(None))
        else:
            stmt = stmt.where(PortfolioSale.user_id == user_id)

        sale = db.execute(stmt).scalar_one_or_none()
        if not sale:
            raise ValueError(f"Sale {sale_id} not found.")

        cost_of_sold_shares = sale.total_sale_amount - sale.realized_pnl

        # Restore position
        pos_stmt = select(PortfolioTrackerPosition).where(
            PortfolioTrackerPosition.symbol == sale.symbol
        )
        if user_id is None:
            pos_stmt = pos_stmt.where(PortfolioTrackerPosition.user_id.is_(None))
        else:
            pos_stmt = pos_stmt.where(PortfolioTrackerPosition.user_id == user_id)

        position = db.execute(pos_stmt).scalar_one_or_none()

        if position:
            position.quantity += sale.quantity
            position.invested_amount += cost_of_sold_shares
        else:
            new_pos = PortfolioTrackerPosition(
                user_id=user_id,
                stock_id=sale.stock_id,
                symbol=sale.symbol,
                invested_amount=cost_of_sold_shares,
                quantity=sale.quantity,
            )
            db.add(new_pos)

        db.delete(sale)
        db.commit()
    return True


def load_sales_history(user_id: int | None = None) -> pd.DataFrame:
    """Load sales history and return as a DataFrame."""
    _ensure_sales_table()

    data = []
    with get_db_context() as db:
        stmt = select(PortfolioSale).order_by(
            PortfolioSale.sell_date.desc(), PortfolioSale.id.desc()
        )
        if user_id is None:
            stmt = stmt.where(PortfolioSale.user_id.is_(None))
        else:
            stmt = stmt.where(PortfolioSale.user_id == user_id)

        rows = db.execute(stmt).scalars().all()

        for row in rows:
            data.append(
                {
                    "Sale ID": row.id,
                    "Symbol": row.symbol,
                    "Sell Date": row.sell_date.strftime("%Y-%m-%d %H:%M") if row.sell_date else "",
                    "Quantity": float(row.quantity),
                    "Total Amount": float(row.total_sale_amount),
                    "Realized P&L": float(row.realized_pnl),
                }
            )

    df = pd.DataFrame(data)
    if df.empty:
        df = pd.DataFrame(
            columns=["Sale ID", "Symbol", "Sell Date", "Quantity", "Total Amount", "Realized P&L"]
        )
    return df


__all__ = [
    "TRACKER_COLUMNS",
    "build_tracker_snapshot",
    "delete_sale",
    "load_sales_history",
    "load_tracked_positions",
    "normalize_tracker_positions",
    "record_sale",
    "save_tracked_positions",
]
