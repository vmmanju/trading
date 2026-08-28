import time
from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st
from sqlalchemy import select

from app.database import get_db_context
from app.models import Score, Stock
from dashboard.utils.formatters import _add_display_scores, _log_execution_time
from services.backtest import STRATEGY_EQUAL_WEIGHT, run_backtest
from services.portfolio import (
    construct_equal_weight_portfolio,
    construct_inverse_vol_portfolio,
    get_latest_scoring_date,
    load_ranked_stocks,
)
from services.research_validation import (
    run_regime_analysis,
    run_walk_forward,
    run_weight_sensitivity,
)
from services.universe_loader import load_nse_top_100, sync_universe_with_db

# Risk profile UI -> backend
RISK_MAP = {"low": "conservative", "medium": "moderate", "high": "aggressive"}


@st.cache_data(ttl=60)
def _get_score_date_range() -> tuple[date, date]:
    """Earliest and latest score dates."""
    with get_db_context() as db:
        min_row = db.execute(select(Score.date).order_by(Score.date).limit(1)).scalars().first()
        max_row = (
            db.execute(select(Score.date).order_by(Score.date.desc()).limit(1)).scalars().first()
        )
    if min_row is None or max_row is None:
        today = date.today()
        return today - timedelta(days=365), today
    return min_row, max_row


@st.cache_data(ttl=300)
def _cached_backtest(
    start_date: date,
    end_date: date,
    strategy: str,
    regime_mode: str,
    top_n: int,
    selected_symbols: list[str] | None = None,
    custom_weights: dict[str, float] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    target_vol = 0.15 if regime_mode == "volatility_targeting" else None
    return run_backtest(
        strategy=strategy,
        top_n=top_n,
        start_date=start_date,
        end_date=end_date,
        target_vol=target_vol,
        selected_symbols=selected_symbols,
        custom_weights=custom_weights,
    )


@st.cache_data(ttl=600)
def _cached_available_symbols() -> list[str]:
    """Return sorted list of symbols from DB; if empty, attempt NSE Top 100 fetch+sync."""
    with get_db_context() as db:
        rows = db.execute(select(Stock.symbol)).scalars().all()
    if rows:
        return sorted(rows)

    try:
        lst = load_nse_top_100()
        if lst:
            sync_universe_with_db(lst)
            with get_db_context() as db:
                rows = db.execute(select(Stock.symbol)).scalars().all()
            return sorted(rows) if rows else []
    except Exception:
        return []
    return []


@st.cache_data(ttl=300)
def _get_current_allocation(
    strategy: str, top_n: int, selected_symbols: list[str] | None = None
) -> pd.DataFrame:
    latest = get_latest_scoring_date()
    if latest is None:
        return pd.DataFrame(
            columns=[
                "symbol",
                "weight",
                "composite_score",
                "volatility_score",
                "composite_display_score",
                "vol_risk_display_score",
            ]
        )
    if strategy == STRATEGY_EQUAL_WEIGHT:
        alloc = construct_equal_weight_portfolio(
            latest, top_n=top_n, selected_symbols=selected_symbols
        )
    else:
        alloc = construct_inverse_vol_portfolio(
            latest, top_n=top_n, selected_symbols=selected_symbols
        )
    if alloc.empty:
        return pd.DataFrame(
            columns=[
                "symbol",
                "weight",
                "composite_score",
                "volatility_score",
                "composite_display_score",
                "vol_risk_display_score",
            ]
        )
    ranked = load_ranked_stocks(latest, selected_symbols=selected_symbols)
    ranked = _add_display_scores(ranked)
    merged = alloc.merge(
        ranked[
            [
                "stock_id",
                "symbol",
                "composite_score",
                "volatility_score",
                "composite_display_score",
                "vol_risk_display_score",
            ]
        ],
        on="stock_id",
        how="left",
    )
    return merged[
        [
            "symbol",
            "weight",
            "composite_score",
            "volatility_score",
            "composite_display_score",
            "vol_risk_display_score",
        ]
    ].sort_values("weight", ascending=False)


@st.cache_data(ttl=600)
def _cached_error_calibration() -> dict:
    """Fetch the latest model calibration record from DB, cached for 10 minutes."""
    try:
        from services.error_model import get_current_coefficients

        return get_current_coefficients()
    except Exception as exc:
        return {
            "calibration_source": "none",
            "reason": f"Could not load calibration: {exc}",
            "intercept": float("nan"),
            "coefficients": {
                f: float("nan") for f in ["momentum", "quality", "value", "volatility"]
            },
            "r_squared": float("nan"),
            "n_observations": 0,
            "window_start": None,
            "window_end": None,
            "blend_weight": float("nan"),
        }


@st.cache_data(ttl=600)
def _cached_walk_forward(
    strategy: str,
    top_n: int,
    start_date: date,
    end_date: date,
    selected_symbols: list[str] | None = None,
    use_multiprocessing: bool = True,
) -> pd.DataFrame:
    t0 = time.time()
    res = run_walk_forward(
        strategy=strategy,
        top_n=top_n,
        use_rolling=False,
        start_date=start_date,
        end_date=end_date,
        selected_symbols=selected_symbols,
        use_multiprocessing=use_multiprocessing,
    )
    _log_execution_time("Walk-Forward Validation", t0)
    return res


@st.cache_data(ttl=600)
def _cached_weight_sensitivity(
    strategy: str,
    top_n: int,
    selected_symbols: list[str] | None = None,
    use_multiprocessing: bool = True,
) -> pd.DataFrame:
    t0 = time.time()
    res = run_weight_sensitivity(
        strategy=strategy,
        top_n=top_n,
        selected_symbols=selected_symbols,
        use_multiprocessing=use_multiprocessing,
    )
    _log_execution_time("Weight Sensitivity Analysis", t0)
    return res


@st.cache_data(ttl=600)
def _cached_regime_analysis(
    strategy: str, top_n: int, selected_symbols: list[str] | None = None
) -> dict:
    return run_regime_analysis(strategy=strategy, top_n=top_n, selected_symbols=selected_symbols)


@st.cache_data(ttl=600)
def _cached_analyze_stock_stop_loss(as_of_date: date, stock_id: int) -> dict:
    from services.stop_loss_engine import analyze_stock_stop_loss

    return analyze_stock_stop_loss(as_of_date, stock_id)


@st.cache_data(ttl=600)
def _cached_analyze_universe_stop_loss(as_of_date: date, stock_ids: list[int]) -> dict[int, dict]:
    from services.stop_loss_engine import analyze_universe_stop_loss

    return analyze_universe_stop_loss(as_of_date, list(stock_ids))


@st.cache_data(ttl=600)
def _cached_lightweight_analysis(
    strategy: str,
    top_n: int,
    start_date: date,
    end_date: date,
    selected_symbols: list[str] | None,
    regime_mode: str,
    use_multiprocessing: bool,
) -> dict:
    import services.portfolio_comparison as pc

    p = pc.UserPortfolio(
        name="Current Model",
        symbols=selected_symbols or [],
        strategy=strategy,
        regime_mode=regime_mode,
        top_n=top_n,
    )
    t0 = time.time()
    res = pc.backtest_user_portfolios(
        [p], start_date, end_date, use_multiprocessing=use_multiprocessing
    )
    _log_execution_time("Lightweight Metrics Analysis", t0)

    if res and "Current Model" in res:
        ratings = pc.compute_full_ratings(res)
        res["Current Model"]["ratings"] = ratings["ratings"].get("Current Model", {})
    return res
