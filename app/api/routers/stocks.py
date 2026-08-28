
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from datetime import datetime
import pytz

from app.api.dependencies import get_db
from app.api.schemas.stock import StockListResponse, StockResearchResponse, StockResponse
from app.models import Factor, Score, Stock
from services.portfolio import get_latest_scoring_date, load_ranked_stocks
from services.recommendation import generate_recommendation, get_stock_signal

router = APIRouter(prefix="/stocks", tags=["stocks"])


def _z_to_0_100(value: float) -> float:
    import math

    try:
        z = float(value)
    except (TypeError, ValueError):
        z = 0.0
    return round(50.0 * (1.0 + math.erf(z / math.sqrt(2.0))), 2)


def _vol_risk_to_0_100(value: float) -> float:
    """Factor volatility_score is inverted: lower is riskier volatility."""
    return round(100.0 - _z_to_0_100(value), 2)


def _rank_to_0_100(rank: int, total: int) -> float:
    if total <= 1:
        return 50.0
    return round(max(0.0, min(100.0, 100.0 * (1.0 - (int(rank) - 1) / (total - 1)))), 2)


def _total_scores_on_latest_date() -> int:
    latest_date = get_latest_scoring_date()
    if not latest_date:
        return 0
    df = load_ranked_stocks(latest_date)
    return len(df)


@router.get("/top", response_model=StockListResponse)
def get_top_stocks(
    market: str = Query("india", description="'india', 'india_top', 'india_emerging', 'us', 'us_top', 'us_emerging'"),
    limit: int = Query(10, ge=1, le=50),
):
    market_lc = market.lower()
    is_us_market = "us" in market_lc or market_lc == "nasdaq"
    market_filter = "NASDAQ" if is_us_market else ("NSE" if "india" in market_lc else None)

    latest_date = get_latest_scoring_date(market=market_filter)
    if not latest_date:
        latest_date = get_latest_scoring_date()
    if not latest_date:
        return StockListResponse(stocks=[], total_count=0)

    ist = pytz.timezone('Asia/Kolkata')
    today_ist = datetime.now(ist).date()
    cache_key = f"{today_ist}_{latest_date}_{market}_{limit}"

    global _top_stocks_cache
    if "_top_stocks_cache" not in globals():
        _top_stocks_cache = {}

    if cache_key in _top_stocks_cache:
        return _top_stocks_cache[cache_key]

    df = load_ranked_stocks(latest_date, market=market_filter)
    if df.empty:
        return StockListResponse(stocks=[], total_count=0)

    total = len(df)
    df = df.copy()
    df["composite_display_score"] = df["rank"].apply(lambda r: _rank_to_0_100(r, total))
    df["volatility_display_score"] = df["volatility_score"].apply(_vol_risk_to_0_100)

    is_india = df["symbol"].str.endswith(".NS") | df["symbol"].str.endswith(".BO")
    is_us = ~is_india & (
        ~df["symbol"].str.contains(r"\.[A-Z]{2,}$", regex=True, na=False)
        | (~df["symbol"].str.contains(r"\.", na=False))
    )

    if market_lc in ("india", "india_top"):
        df_filtered = df[is_india].sort_values("rank").head(limit)
    elif market_lc == "india_emerging":
        # Emerging Indian stocks: High-potential emerging growth stocks in next tier
        df_india = df[is_india].sort_values("rank")
        df_filtered = df_india.iloc[limit : limit + limit] if len(df_india) > limit else df_india.head(limit)
    elif market_lc in ("us", "us_top"):
        df_filtered = df[is_us].sort_values("rank").head(limit)
    elif market_lc == "us_emerging":
        # Emerging US stocks: High-potential growth / innovative stocks in next tier
        df_us = df[is_us].sort_values("rank")
        df_filtered = df_us.iloc[limit : limit + limit] if len(df_us) > limit else df_us.head(limit)
    elif market_lc == "emerging":
        mask = (
            df["symbol"].str.contains(r"\.", na=False)
            & ~df["symbol"].str.endswith(".NS")
            & ~df["symbol"].str.endswith(".BO")
        )
        df_filtered = df[mask].sort_values("rank").head(limit)
    else:
        df_filtered = df.sort_values("rank").head(limit)

    stocks = []
    for _, row in df_filtered.iterrows():
        score_val = float(row["composite_display_score"])
        stocks.append(
            StockResponse(
                symbol=row["symbol"],
                composite_score=score_val,
                rank=int(row["rank"]),
                momentum=_z_to_0_100(row.get("momentum_score", 0.0) or 0.0),
                volatility=float(row.get("volatility_display_score", 50.0) or 50.0),
                stop_loss_score=50.0,
                rrc=50.0,
                recommendation="Strong Buy" if score_val >= 85 else ("Buy" if score_val >= 65 else "Hold"),
                suggested_allocation=(0.0, 0.0),
                current_regime="low_vol",
            )
        )
    
    response = StockListResponse(stocks=stocks, total_count=len(stocks))
    _top_stocks_cache[cache_key] = response
    return response


@router.get("", response_model=StockListResponse)
def list_stocks(
    top_n: int | None = Query(50, ge=1),
    min_score: float | None = Query(None, ge=0.0, le=100.0),
    sector: str | None = None,
    regime: str | None = None,
):
    top_n_val = top_n.default if hasattr(top_n, "default") else top_n
    min_score_val = min_score.default if hasattr(min_score, "default") else min_score

    latest_date = get_latest_scoring_date()
    if not latest_date:
        return StockListResponse(stocks=[], total_count=0)

    df = load_ranked_stocks(latest_date)
    if df.empty:
        return StockListResponse(stocks=[], total_count=0)

    if sector:
        df = df[df["sector"].str.lower() == sector.lower()]
    total = len(df)
    if total:
        df = df.copy()
        df["composite_display_score"] = df["rank"].apply(lambda r: _rank_to_0_100(r, total))
        df["volatility_display_score"] = df["volatility_score"].apply(_vol_risk_to_0_100)
    if min_score_val is not None:
        df = df[df["composite_display_score"] >= min_score_val]

    df = df.head(top_n_val)

    stocks = []
    for _, row in df.iterrows():
        score_val = float(row["composite_display_score"])
        stocks.append(
            StockResponse(
                symbol=row["symbol"],
                composite_score=score_val,
                rank=int(row["rank"]),
                momentum=_z_to_0_100(row.get("momentum_score", 0.0) or 0.0),
                volatility=float(row.get("volatility_display_score", 50.0) or 50.0),
                stop_loss_score=50.0,
                rrc=50.0,
                recommendation="Strong Buy" if score_val >= 85 else ("Buy" if score_val >= 65 else "Hold"),
                suggested_allocation=(0.0, 0.0),
                current_regime="low_vol",
            )
        )

    return StockListResponse(stocks=stocks, total_count=len(stocks))


@router.get("/{symbol}/research", response_model=StockResearchResponse)
def get_stock_research(symbol: str, db: Session = Depends(get_db)):
    stock = db.execute(select(Stock).where(Stock.symbol == symbol)).scalars().first()
    if not stock:
        raise HTTPException(status_code=404, detail="Stock not found")

    is_us = not (stock.symbol.endswith(".NS") or stock.symbol.endswith(".BO"))
    market_filter = "NASDAQ" if is_us else "NSE"
    latest_date = get_latest_scoring_date(market=market_filter)
    if not latest_date:
        latest_date = get_latest_scoring_date()
    if not latest_date:
        raise HTTPException(status_code=404, detail="No scoring data available")

    factor_row = (
        db.execute(select(Factor).where(Factor.stock_id == stock.id, Factor.date == latest_date))
        .scalars()
        .first()
    )
    factor_breakdown = {}
    if factor_row:
        factor_breakdown = {
            "quality": factor_row.quality_score or 0.0,
            "value": factor_row.value_score or 0.0,
            "momentum": factor_row.momentum_score or 0.0,
            "growth": factor_row.growth_score or 0.0,
            "volatility": _vol_risk_to_0_100(factor_row.volatility_score or 0.0),
            "volatility_zscore": factor_row.volatility_score or 0.0,
        }

    scores = (
        db.execute(
            select(Score).where(Score.stock_id == stock.id).order_by(Score.date.desc()).limit(126)
        )
        .scalars()
        .all()
    )

    score_trend = [
        {"date": s.date.isoformat(), "composite": s.composite_score} for s in reversed(scores)
    ]

    return StockResearchResponse(
        symbol=symbol,
        factor_breakdown=factor_breakdown,
        score_trend=score_trend,
        error_coefficients={},
        governance_diagnostics={},
        calibration_date=latest_date.isoformat(),
    )


@router.get("/{symbol}", response_model=StockResponse)
def get_stock(symbol: str):
    signal = get_stock_signal(symbol)
    if not signal:
        raise HTTPException(status_code=404, detail="Stock not found or data missing")

    rec = generate_recommendation(signal, risk_profile="moderate")
    total = _total_scores_on_latest_date()

    return StockResponse(
        symbol=signal["symbol"],
        composite_score=(
            _rank_to_0_100(signal["rank"], total)
            if total
            else _z_to_0_100(signal["composite_score"])
        ),
        rank=signal["rank"],
        momentum=_z_to_0_100(signal.get("momentum_score", 0.0) or 0.0),
        volatility=_vol_risk_to_0_100(signal.get("volatility_score", 0.0) or 0.0),
        stop_loss_score=signal.get("stop_loss_score", 50.0),
        rrc=signal.get("rrc_score", 50.0),
        recommendation=rec["recommendation"],
        suggested_allocation=rec["suggested_allocation_range"],
        current_regime=signal["regime"],
    )

