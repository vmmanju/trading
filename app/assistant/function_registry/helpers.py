import math
import os
from typing import Any

# Metrics where lower values are better (ascending sort)
_ASCENDING_METRICS = {"debt_equity"}

# Human-readable labels for sort_by metrics
_METRIC_LABELS = {
    "roe": "ROE (%)",
    "eps": "EPS",
    "debt_equity": "Debt/Equity",
    "roce": "ROCE (%)",
    "revenue": "Revenue",
    "net_income": "Net Income",
    "free_cash_flow": "Free Cash Flow",
}


def _z_to_0_100(value: Any) -> float:
    """Map an unbounded z-score-like value to a bounded display score."""
    try:
        z = float(value)
    except (TypeError, ValueError):
        z = 0.0
    return round(50.0 * (1.0 + math.erf(z / math.sqrt(2.0))), 2)


def _vol_risk_to_0_100(value: Any) -> float:
    """Factor volatility_score is inverted: lower is riskier volatility."""
    return round(100.0 - _z_to_0_100(value), 2)


def _rank_to_0_100(rank: Any, total: int) -> float | None:
    try:
        rank_int = int(rank)
    except (TypeError, ValueError):
        return None
    if total <= 1:
        return None
    return round(max(0.0, min(100.0, 100.0 * (1.0 - (rank_int - 1) / (total - 1)))), 2)


def _display_score_from_signal(signal: dict[str, Any]) -> float:
    from services.portfolio import get_latest_scoring_date

    rank = signal.get("rank")
    comp = signal.get("composite_score", 0.0)

    # If we have a rank, use it for 0-100 mapping to match the 'list top stocks' UI
    if rank is not None:
        from sqlalchemy import select

        from app.database import get_db_context
        from app.models import Score, Stock

        with get_db_context() as db:
            symbol = signal.get("symbol", "")
            market = "NSE" if symbol.endswith(".NS") else "NASDAQ"
            # Get total stocks for THIS market
            latest_date = signal.get("date")
            if not latest_date:
                latest_date = get_latest_scoring_date(market=market)

            stmt = (
                select(Score.stock_id)
                .join(Stock, Stock.id == Score.stock_id)
                .where(Score.date == latest_date)
            )
            if market == "NSE":
                stmt = stmt.where(Stock.symbol.like("%.NS"))
            else:
                stmt = stmt.where(~Stock.symbol.like("%.NS"))
            total = len(db.execute(stmt).all())

        ds = _rank_to_0_100(rank, total)
        if ds is not None:
            return ds

    return _z_to_0_100(comp)


def _enrich_and_sort_by_fundamental(stocks: list, sort_by: str, top_n: int) -> list:
    """Enrich stock list with fundamental data and re-sort by the requested metric.

    Looks up fundamentals from the DB using batch queries first, falls back to yfinance live fetch
    only in non-production environments to avoid timeouts and crashes.
    Returns the top_n stocks sorted by the metric.
    """
    from sqlalchemy import desc, select

    from app.database import get_db_context
    from app.models import Fundamental, Stock
    from services.financial_utils import fetch_live_fundamentals

    # Map sort_by to Fundamental model attribute name
    # DB fields: eps, roe, roce, debt_equity, revenue, net_income, free_cash_flow
    valid_db_fields = {
        "roe",
        "eps",
        "roce",
        "debt_equity",
        "revenue",
        "net_income",
        "free_cash_flow",
    }
    if sort_by not in valid_db_fields:
        return stocks[:top_n]

    symbols = [s["symbol"] for s in stocks]
    fundamentals_map = {}

    # 1. Batch DB lookup for all candidate stocks
    try:
        with get_db_context() as db:
            # Query Stock objects for these symbols
            stock_rows = db.execute(
                select(Stock.symbol, Stock.id).where(Stock.symbol.in_(symbols))
            ).all()
            symbol_to_id = {row[0]: row[1] for row in stock_rows}
            stock_ids = list(symbol_to_id.values())

            if stock_ids:
                # Query all fundamentals for these stocks, ordered by stock_id and quarter desc
                fund_rows = (
                    db.execute(
                        select(Fundamental)
                        .where(Fundamental.stock_id.in_(stock_ids))
                        .order_by(Fundamental.stock_id, desc(Fundamental.quarter))
                    )
                    .scalars()
                    .all()
                )

                # Keep the first/latest quarter per stock_id and extract value
                for f in fund_rows:
                    if f.stock_id not in fundamentals_map:
                        raw_val = getattr(f, sort_by, None)
                        fundamentals_map[f.stock_id] = raw_val
    except Exception:
        # Log error or pass to fallback
        pass

    is_web = os.getenv("ENVIRONMENT") == "web"
    enriched = []

    for stock_data in stocks:
        symbol = stock_data["symbol"]
        metric_val = None
        stock_id = symbol_to_id.get(symbol) if "symbol_to_id" in locals() else None

        # 1. Extract from batch DB lookup
        if stock_id and stock_id in fundamentals_map:
            raw_val = fundamentals_map[stock_id]
            if raw_val is not None:
                if sort_by == "roe" or sort_by == "roce":
                    # DB stores as decimal (0.15 = 15%), display as %
                    metric_val = round(raw_val * 100, 2)
                elif sort_by == "debt_equity":
                    metric_val = round(raw_val, 4)
                else:
                    metric_val = round(float(raw_val), 2)

        # 2. Fallback: yfinance live fetch (only if DB didn't have value AND not on Cloud Run)
        if metric_val is None and not is_web:
            try:
                live = fetch_live_fundamentals(symbol)
                if live and sort_by in live and live[sort_by] is not None:
                    metric_val = live[sort_by]
                    if isinstance(metric_val, (int, float)):
                        metric_val = round(float(metric_val), 2)
            except Exception:
                pass

        # Attach the metric value to the stock data
        metric_label = _METRIC_LABELS.get(sort_by, sort_by)
        stock_data[sort_by] = metric_val
        stock_data["sort_metric"] = metric_label
        enriched.append(stock_data)

    # Filter out stocks where the metric is unavailable
    if sort_by == "debt_equity":
        # Exclude negative values as they indicate negative book equity (distressed net worth)
        with_metric = [s for s in enriched if s.get(sort_by) is not None and s.get(sort_by) >= 0]
        without_metric = [
            s
            for s in enriched
            if s.get(sort_by) is None or (s.get(sort_by) is not None and s.get(sort_by) < 0)
        ]
    else:
        with_metric = [s for s in enriched if s.get(sort_by) is not None]
        without_metric = [s for s in enriched if s.get(sort_by) is None]

    # Sort: ascending for debt (lower = better), descending for others (higher = better)
    ascending = sort_by in _ASCENDING_METRICS
    with_metric.sort(key=lambda s: s[sort_by], reverse=not ascending)

    # Take top_n from sorted, then append any without metric data
    result = with_metric[:top_n]
    remaining = top_n - len(result)
    if remaining > 0:
        result.extend(without_metric[:remaining])

    return result
