from datetime import date

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_current_user
from app.api.schemas.portfolio import (
    HybridPortfolioResponse,
    MetaPortfolioResponse,
    PortfolioCompareRequest,
    PortfolioCompareResponse,
    PortfolioHistoryResponse,
)
from services import portfolio_comparison as pc
from services.auto_diversified_portfolio import STRATEGY_AUTO_HYBRID

router = APIRouter(prefix="/portfolio", tags=["portfolios"])



@router.get("/hybrid", response_model=HybridPortfolioResponse)
def get_hybrid_portfolio(
    start_date: str, end_date: str, risk_profile: str = "moderate", top_n: str = "auto"
):
    try:
        s_date = date.fromisoformat(start_date)
        e_date = date.fromisoformat(end_date)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, use YYYY-MM-DD")

    p = pc.UserPortfolio(
        name="Auto Hybrid",
        symbols=[],
        strategy=STRATEGY_AUTO_HYBRID,
        regime_mode="volatility_targeting",
        top_n="auto" if top_n.lower() == "auto" else int(top_n),
    )

    results = pc.backtest_user_portfolios([p], s_date, e_date, use_multiprocessing=False)
    if not results or "Auto Hybrid" not in results:
        raise HTTPException(status_code=500, detail="Backtest failed for hybrid portfolio")

    res = results["Auto Hybrid"]
    metrics = res.get("metrics", {})
    weights_series = res.get("final_weights", pd.Series())

    return HybridPortfolioResponse(
        selected_stocks=list(weights_series.index),
        weights=weights_series.to_dict(),
        optimal_n_used=metrics.get("optimal_n", p.top_n),
        expected_metrics=metrics,
        stop_loss_summary={},
    )


@router.get("/meta", response_model=MetaPortfolioResponse)
def get_meta_portfolio():
    # Stub: Meta portfolio blending service should be called here
    return MetaPortfolioResponse(
        portfolio_weights={"Current Model": 0.5, "Auto Hybrid": 0.5},
        component_portfolios=["Current Model", "Auto Hybrid"],
        composite_rating=85.5,
        stability_score=90.0,
    )


@router.post("/compare", response_model=PortfolioCompareResponse)
def compare_portfolios(req: PortfolioCompareRequest):
    try:
        s_date = date.fromisoformat(req.start_date)
        e_date = date.fromisoformat(req.end_date)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, use YYYY-MM-DD")

    ups = []
    for p in req.portfolios:
        ups.append(
            pc.UserPortfolio(
                name=p.name,
                symbols=p.symbols,
                strategy=p.strategy,
                regime_mode=p.regime_mode,
                top_n=p.top_n,
            )
        )

    results = pc.backtest_user_portfolios(
        ups, s_date, e_date, use_multiprocessing=req.use_multiprocessing
    )
    full_r = pc.compute_full_ratings(results, meta_result=None)
    ratings = full_r["ratings"]

    comparison_table = []
    for name, v in results.items():
        m = v.get("metrics", {})
        r = ratings.get(name, {})
        comparison_table.append(
            {
                "name": name,
                "cagr": m.get("CAGR", 0.0),
                "sharpe": m.get("Sharpe", 0.0),
                "max_drawdown": m.get("Max Drawdown", 0.0),
                "composite_score": r.get("composite_score", 0.0),
                "grade": r.get("grade", "N/A"),
                "rank": r.get("rank", 0),
            }
        )

    # Placeholder for correlation matrix
    corr_matrix = {}
    if len(ups) > 1:
        corr_matrix = {ups[0].name: {ups[1].name: 0.85}, ups[1].name: {ups[0].name: 0.85}}

    return PortfolioCompareResponse(
        comparison_table=comparison_table,
        ratings=ratings,
        correlation_matrix=corr_matrix,
        meta_portfolio_suggestion=None,
    )


@router.get("/{portfolio_name}/history", response_model=PortfolioHistoryResponse)
def get_portfolio_history(portfolio_name: str):
    return PortfolioHistoryResponse(
        monthly_allocations=[], metrics_history={"CAGR": 0.15, "Sharpe": 1.2}, stability_trend=[]
    )


# ─── Custom User Portfolios ───────────────────────────────────────────────────

from services import user_portfolios as up_store


@router.get("/custom")
@router.get("")
def get_user_portfolios(current_user: dict = Depends(get_current_user)):
    """Load custom portfolio definitions for the authenticated user."""
    try:
        user_id = current_user.get("id") or current_user.get("user_id") if current_user else None
        return up_store.load_user_portfolios(user_id=user_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading portfolios: {e}")


@router.post("/custom")
@router.post("")
def save_user_portfolios(portfolios: list[dict], current_user: dict = Depends(get_current_user)):
    """Save custom portfolio definitions for the authenticated user."""
    try:
        user_id = current_user.get("id") or current_user.get("user_id") if current_user else None
        return up_store.save_portfolios(portfolios, user_id=user_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving portfolios: {e}")


# ─── Portfolio Tracker & Sales History ────────────────────────────────────────

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_current_user
from app.api.schemas.portfolio import (
    RecordSaleRequest,
    SalesHistoryResponse,
    TrackerSaveRequest,
    TrackerSnapshotResponse,
)
from services import portfolio_tracker as pt_store



@router.get("/tracker", response_model=TrackerSnapshotResponse)
def get_portfolio_tracker(prefer_live: bool = False, current_user: dict = Depends(get_current_user)):
    """Load tracked positions with current valuation snapshot."""
    try:
        user_id = current_user.get("id") or current_user.get("user_id") if current_user else None
        snapshot = pt_store.build_tracker_snapshot(user_id=user_id, prefer_live=prefer_live)
        pos_df = snapshot.get("positions_df", pd.DataFrame())
        positions = pos_df.to_dict(orient="records") if not pos_df.empty else []
        # Ensure NaN values are serialized as None for clean JSON
        for p in positions:
            for k, v in list(p.items()):
                if pd.isna(v):
                    p[k] = None
        summary = snapshot.get("summary", {})
        for k, v in list(summary.items()):
            if pd.isna(v):
                summary[k] = None
        return TrackerSnapshotResponse(
            positions=positions,
            summary=summary,
            missing_prices=snapshot.get("missing_prices", []),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading tracker: {e}")


@router.post("/tracker", response_model=TrackerSnapshotResponse)
def save_portfolio_tracker(req: TrackerSaveRequest, current_user: dict = Depends(get_current_user)):
    """Save user tracked positions and return updated valuation."""
    try:
        user_id = current_user.get("id") or current_user.get("user_id") if current_user else None
        rows = [p.dict() for p in req.positions]
        pt_store.save_tracked_positions(rows, user_id=user_id)
        return get_portfolio_tracker(prefer_live=False, current_user=current_user)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving tracker positions: {e}")


@router.get("/sales", response_model=SalesHistoryResponse)
def get_sales_history(current_user: dict = Depends(get_current_user)):
    """Load logged portfolio sales and realized P&L."""
    try:
        user_id = current_user.get("id") or current_user.get("user_id") if current_user else None
        df = pt_store.load_sales_history(user_id=user_id)
        if df.empty:
            return SalesHistoryResponse(sales=[], total_realized_pnl=0.0)
        sales = df.to_dict(orient="records")
        for s in sales:
            for k, v in list(s.items()):
                if pd.isna(v):
                    s[k] = None
                elif isinstance(v, (pd.Timestamp, date)):
                    s[k] = v.isoformat()
        total_pnl = float(df["Realized P&L"].sum()) if "Realized P&L" in df.columns else 0.0
        return SalesHistoryResponse(sales=sales, total_realized_pnl=round(total_pnl, 2))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading sales history: {e}")


@router.post("/sales", response_model=SalesHistoryResponse)
def record_portfolio_sale(req: RecordSaleRequest, current_user: dict = Depends(get_current_user)):
    """Record a sale of tracked shares and calculate realized P&L."""
    try:
        user_id = current_user.get("id") or current_user.get("user_id") if current_user else None
        from datetime import datetime
        dt_sale = datetime.fromisoformat(req.sell_date) if req.sell_date else datetime.utcnow()
        pt_store.record_sale(
            user_id=user_id,
            symbol=req.symbol,
            quantity_sold=req.quantity_sold,
            total_sale_amount=req.total_sale_amount,
            sell_date=dt_sale,
        )
        return get_sales_history(current_user=current_user)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error recording sale: {e}")


@router.delete("/sales/{sale_id}", response_model=SalesHistoryResponse)
def delete_portfolio_sale(sale_id: int, current_user: dict = Depends(get_current_user)):
    """Delete a recorded sale and restore the position quantity."""
    try:
        user_id = current_user.get("id") or current_user.get("user_id") if current_user else None
        pt_store.delete_sale(sale_id=sale_id, user_id=user_id)
        return get_sales_history(current_user=current_user)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting sale: {e}")

