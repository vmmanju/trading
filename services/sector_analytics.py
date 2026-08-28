"""services/sector_analytics.py

Sector-level analytics for the Portfolio Comparison Lab.

Provides:
- Sector mapping from DB (Stock.sector)
- Sector relative performance (CAGR, Sharpe, Max DD per sector)
- Portfolio sector exposure breakdown
"""

import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

import logging
import math
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import func, select

from app.database import get_db_context
from app.models import Price, Score, Stock

_logger = logging.getLogger(__name__)

ANNUALIZE = 252


# ─────────────────────────────────────────────────────────────────────────────
# Sector Mapping
# ─────────────────────────────────────────────────────────────────────────────


def get_sector_map() -> dict[int, str]:
    """Return {stock_id: sector} for all stocks that have a sector assigned."""
    with get_db_context() as db:
        rows = db.execute(select(Stock.id, Stock.sector).where(Stock.sector.isnot(None))).all()
    return {r[0]: r[1] for r in rows}


def get_symbol_sector_map() -> dict[str, str]:
    """Return {symbol: sector} for all stocks that have a sector assigned."""
    with get_db_context() as db:
        rows = db.execute(select(Stock.symbol, Stock.sector).where(Stock.sector.isnot(None))).all()
    return {r[0]: r[1] for r in rows}


def get_stocks_by_sector() -> dict[str, list[dict[str, Any]]]:
    """Return {sector: [{stock_id, symbol, name}, ...]} grouped by sector."""
    with get_db_context() as db:
        rows = db.execute(
            select(Stock.id, Stock.symbol, Stock.name, Stock.sector)
            .where(Stock.sector.isnot(None))
            .order_by(Stock.sector, Stock.symbol)
        ).all()
    result: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        sector = r[3]
        if sector not in result:
            result[sector] = []
        result[sector].append(
            {
                "stock_id": r[0],
                "symbol": r[1],
                "name": r[2],
            }
        )
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Sector Relative Performance
# ─────────────────────────────────────────────────────────────────────────────


def compute_sector_relative_performance(
    start_date: date,
    end_date: date,
    scoring_date: date | None = None,
) -> pd.DataFrame:
    """Compute per-sector performance metrics over [start_date, end_date].

    For each sector, builds an equal-weight portfolio of all sector members
    and computes CAGR, Sharpe, Max Drawdown, and average composite score.

    Returns DataFrame with columns:
        sector, n_stocks, cagr, sharpe, max_drawdown, volatility, avg_score
    Sorted by CAGR descending.
    """
    sector_map = get_sector_map()
    if not sector_map:
        return pd.DataFrame(
            columns=[
                "sector",
                "n_stocks",
                "cagr",
                "sharpe",
                "max_drawdown",
                "volatility",
                "avg_score",
            ]
        )

    # Group stock IDs by sector
    sector_stocks: dict[str, list[int]] = {}
    for sid, sector in sector_map.items():
        if sector not in sector_stocks:
            sector_stocks[sector] = []
        sector_stocks[sector].append(sid)

    # Load all prices in range
    all_stock_ids = list(sector_map.keys())
    with get_db_context() as db:
        stmt = (
            select(Price.date, Price.stock_id, Price.close)
            .where(
                Price.stock_id.in_(all_stock_ids),
                Price.date >= start_date,
                Price.date <= end_date,
            )
            .order_by(Price.date)
        )
        price_rows = db.execute(stmt).all()

    if not price_rows:
        return pd.DataFrame(
            columns=[
                "sector",
                "n_stocks",
                "cagr",
                "sharpe",
                "max_drawdown",
                "volatility",
                "avg_score",
            ]
        )

    pdf = pd.DataFrame(price_rows, columns=["date", "stock_id", "close"])
    pdf["date"] = pd.to_datetime(pdf["date"])
    prices_wide = pdf.pivot(index="date", columns="stock_id", values="close").sort_index()
    returns = prices_wide.pct_change().dropna(how="all")

    # Load composite scores if scoring_date provided
    score_map: dict[int, float] = {}
    if scoring_date is not None:
        with get_db_context() as db:
            score_rows = db.execute(
                select(Score.stock_id, Score.composite_score).where(Score.date == scoring_date)
            ).all()
        score_map = {r[0]: float(r[1]) if r[1] is not None else 0.0 for r in score_rows}

    results: list[dict[str, Any]] = []
    for sector, stock_ids in sector_stocks.items():
        # Filter to stocks that have return data
        valid_ids = [s for s in stock_ids if s in returns.columns]
        if not valid_ids or len(valid_ids) < 1:
            continue

        # Equal-weight sector return
        sector_ret = returns[valid_ids].mean(axis=1).dropna()
        if sector_ret.empty or len(sector_ret) < 5:
            continue

        n_days = len(sector_ret)
        n_years = n_days / ANNUALIZE

        cum = (1 + sector_ret).cumprod()
        total_ret = float(cum.iloc[-1] - 1.0) if n_days > 0 else 0.0
        cagr = (1 + total_ret) ** (1 / n_years) - 1.0 if n_years > 0 else 0.0
        ann_vol = float(sector_ret.std(ddof=0) * math.sqrt(ANNUALIZE)) if n_days > 1 else 0.0
        sharpe = float(sector_ret.mean() * ANNUALIZE) / ann_vol if ann_vol > 0 else 0.0

        run_max = cum.cummax()
        dd = (cum - run_max) / run_max
        max_dd = float(dd.min()) if n_days > 0 else 0.0

        # Average composite score for this sector
        sector_scores = [score_map.get(s, 0.0) for s in valid_ids if s in score_map]
        avg_score = float(np.mean(sector_scores)) if sector_scores else 0.0

        results.append(
            {
                "sector": sector,
                "n_stocks": len(valid_ids),
                "cagr": cagr,
                "sharpe": sharpe,
                "max_drawdown": max_dd,
                "volatility": ann_vol,
                "avg_score": avg_score,
            }
        )

    if not results:
        return pd.DataFrame(
            columns=[
                "sector",
                "n_stocks",
                "cagr",
                "sharpe",
                "max_drawdown",
                "volatility",
                "avg_score",
            ]
        )

    df = pd.DataFrame(results)
    return df.sort_values("cagr", ascending=False).reset_index(drop=True)


# ─────────────────────────────────────────────────────────────────────────────
# Portfolio Sector Exposure
# ─────────────────────────────────────────────────────────────────────────────


def compute_portfolio_sector_exposure(
    weights: dict[int, float],
) -> pd.DataFrame:
    """Compute sector allocation breakdown for a portfolio.

    Parameters
    ----------
    weights : dict mapping stock_id -> weight

    Returns
    -------
    DataFrame with columns: sector, weight, n_stocks, pct
    Sorted by weight descending.
    """
    if not weights:
        return pd.DataFrame(columns=["sector", "weight", "n_stocks", "pct"])

    sector_map = get_sector_map()

    sector_weights: dict[str, float] = {}
    sector_counts: dict[str, int] = {}
    unclassified_weight = 0.0
    unclassified_count = 0

    for sid, w in weights.items():
        sector = sector_map.get(sid)
        if sector:
            sector_weights[sector] = sector_weights.get(sector, 0.0) + w
            sector_counts[sector] = sector_counts.get(sector, 0) + 1
        else:
            unclassified_weight += w
            unclassified_count += 1

    rows = []
    total_w = sum(weights.values())
    for sector in sorted(sector_weights.keys(), key=lambda s: -sector_weights[s]):
        rows.append(
            {
                "sector": sector,
                "weight": sector_weights[sector],
                "n_stocks": sector_counts[sector],
                "pct": sector_weights[sector] / total_w * 100 if total_w > 0 else 0.0,
            }
        )

    if unclassified_count > 0:
        rows.append(
            {
                "sector": "Unclassified",
                "weight": unclassified_weight,
                "n_stocks": unclassified_count,
                "pct": unclassified_weight / total_w * 100 if total_w > 0 else 0.0,
            }
        )

    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Weekly Sector Trajectory Analytics (Past 1 Month)
# ─────────────────────────────────────────────────────────────────────────────


def compute_weekly_sector_rankings_last_month(
    anchor_date: date | None = None,
) -> dict[str, pd.DataFrame]:
    """Compute weekly sector performance, rankings, and composite scores over 4 weeks.

    Parameters
    ----------
    anchor_date : date, optional
        End date of the 4-week window. Defaults to latest Price date in DB or today.

    Returns
    -------
    dict with keys:
        - "rank_matrix": DataFrame of sector ranks per week
        - "return_matrix": DataFrame of sector returns (%) per week
        - "score_matrix": DataFrame of sector average composite scores per week
        - "detailed": Combined DataFrame of all weekly observations
    """
    if anchor_date is None:
        with get_db_context() as db:
            anchor_date = db.execute(select(func.max(Price.date))).scalar()
        if anchor_date is None:
            from services.portfolio import get_last_trading_day

            anchor_date = get_last_trading_day(date.today())

    sector_map = get_sector_map()
    if not sector_map:
        empty_df = pd.DataFrame()
        return {
            "rank_matrix": empty_df,
            "return_matrix": empty_df,
            "score_matrix": empty_df,
            "detailed": empty_df,
        }

    # Fetch available scoring dates
    with get_db_context() as db:
        score_dates = (
            db.execute(select(Score.date).distinct().order_by(Score.date.desc())).scalars().all()
        )

    # Define 4 weekly intervals ending at anchor_date
    periods = []
    end = anchor_date
    for i in range(4):
        w_end = end - timedelta(days=(3 - i) * 7)
        w_start = w_end - timedelta(days=7)
        scoring_dt = next(
            (d for d in score_dates if d <= w_end), score_dates[0] if score_dates else w_end
        )
        w_label = f"Week {i + 1} ({w_start.strftime('%b %d')} - {w_end.strftime('%b %d')})"
        periods.append(
            {"week": w_label, "start": w_start, "end": w_end, "scoring_date": scoring_dt}
        )

    sector_stocks: dict[str, list[int]] = {}
    for sid, sec in sector_map.items():
        if sec not in sector_stocks:
            sector_stocks[sec] = []
        sector_stocks[sec].append(sid)

    all_stock_ids = list(sector_map.keys())

    all_weekly = []
    pivot_ranks: dict[str, dict[str, int]] = {}
    pivot_returns: dict[str, dict[str, float]] = {}
    pivot_scores: dict[str, dict[str, float]] = {}

    for p in periods:
        w_lbl = p["week"]
        w_start, w_end = p["start"], p["end"]

        with get_db_context() as db:
            stmt = (
                select(Price.date, Price.stock_id, Price.close)
                .where(
                    Price.stock_id.in_(all_stock_ids),
                    Price.date >= w_start,
                    Price.date <= w_end,
                )
                .order_by(Price.date)
            )
            price_rows = db.execute(stmt).all()

            score_rows = db.execute(
                select(Score.stock_id, Score.composite_score).where(Score.date == p["scoring_date"])
            ).all()
            score_map = {r[0]: float(r[1]) if r[1] is not None else 0.0 for r in score_rows}

        if not price_rows:
            continue

        pdf = pd.DataFrame(price_rows, columns=["date", "stock_id", "close"])
        pdf["date"] = pd.to_datetime(pdf["date"])
        prices_wide = pdf.pivot(index="date", columns="stock_id", values="close").sort_index()

        results = []
        for sector, s_ids in sector_stocks.items():
            valid_ids = [
                s for s in s_ids if s in prices_wide.columns and prices_wide[s].notna().sum() >= 2
            ]
            if not valid_ids:
                continue

            sub_p = prices_wide[valid_ids].ffill().bfill()
            first_r = sub_p.iloc[0]
            valid_stocks = first_r[first_r > 0].index.tolist()
            if not valid_stocks:
                continue

            norm_p = sub_p[valid_stocks] / sub_p[valid_stocks].iloc[0]
            sec_idx = norm_p.mean(axis=1)

            if len(sec_idx) < 2:
                continue

            week_ret = float(sec_idx.iloc[-1] - 1.0) * 100.0
            sec_daily_rets = sec_idx.pct_change().dropna()
            ann_vol = (
                float(sec_daily_rets.std(ddof=0) * np.sqrt(252)) if len(sec_daily_rets) > 1 else 0.0
            )
            sharpe = float(sec_daily_rets.mean() * 252) / ann_vol if ann_vol > 0 else 0.0

            scores = [score_map.get(s, 0.0) for s in valid_stocks if s in score_map]
            avg_score = float(np.mean(scores)) if scores else 0.0

            results.append(
                {
                    "sector": sector,
                    "n_stocks": len(valid_stocks),
                    "weekly_return_pct": round(week_ret, 2),
                    "sharpe": round(sharpe, 2),
                    "avg_score": round(avg_score, 3),
                }
            )

        if not results:
            continue

        df_w = (
            pd.DataFrame(results)
            .sort_values("weekly_return_pct", ascending=False)
            .reset_index(drop=True)
        )
        df_w["week"] = w_lbl
        df_w["rank"] = range(1, len(df_w) + 1)
        all_weekly.append(df_w)

        for _, r in df_w.iterrows():
            sec = r["sector"]
            if sec not in pivot_ranks:
                pivot_ranks[sec] = {}
                pivot_returns[sec] = {}
                pivot_scores[sec] = {}
            pivot_ranks[sec][w_lbl] = int(r["rank"])
            pivot_returns[sec][w_lbl] = r["weekly_return_pct"]
            pivot_scores[sec][w_lbl] = r["avg_score"]

    detailed_df = pd.concat(all_weekly, ignore_index=True) if all_weekly else pd.DataFrame()
    return {
        "rank_matrix": pd.DataFrame.from_dict(pivot_ranks, orient="index"),
        "return_matrix": pd.DataFrame.from_dict(pivot_returns, orient="index"),
        "score_matrix": pd.DataFrame.from_dict(pivot_scores, orient="index"),
        "detailed": detailed_df,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Monthly Sector Trajectory Analytics (Past 3 Months)
# ─────────────────────────────────────────────────────────────────────────────


def compute_monthly_sector_rankings_last_3_months(
    anchor_date: date | None = None,
) -> dict[str, pd.DataFrame]:
    """Compute monthly sector performance, rankings, and composite scores over 3 months.

    Parameters
    ----------
    anchor_date : date, optional
        End date of the 3-month window. Defaults to latest Price date in DB or today.

    Returns
    -------
    dict with keys:
        - "rank_matrix": DataFrame of sector ranks per month
        - "return_matrix": DataFrame of sector returns (%) per month
        - "score_matrix": DataFrame of sector average composite scores per month
        - "detailed": Combined DataFrame of all monthly observations
    """
    if anchor_date is None:
        with get_db_context() as db:
            anchor_date = db.execute(select(func.max(Price.date))).scalar()
        if anchor_date is None:
            anchor_date = date.today()

    sector_map = get_sector_map()
    if not sector_map:
        empty_df = pd.DataFrame()
        return {
            "rank_matrix": empty_df,
            "return_matrix": empty_df,
            "score_matrix": empty_df,
            "detailed": empty_df,
        }

    with get_db_context() as db:
        score_dates = (
            db.execute(select(Score.date).distinct().order_by(Score.date.desc())).scalars().all()
        )

    # Define 3 monthly intervals ending at anchor_date
    periods = []
    end = anchor_date
    for i in range(3):
        m_end = end - timedelta(days=(2 - i) * 30)
        m_start = m_end - timedelta(days=30)
        scoring_dt = next(
            (d for d in score_dates if d <= m_end), score_dates[0] if score_dates else m_end
        )
        m_label = f"Month {i + 1} ({m_start.strftime('%b %d')} - {m_end.strftime('%b %d')})"
        periods.append(
            {"month": m_label, "start": m_start, "end": m_end, "scoring_date": scoring_dt}
        )

    sector_stocks: dict[str, list[int]] = {}
    for sid, sec in sector_map.items():
        if sec not in sector_stocks:
            sector_stocks[sec] = []
        sector_stocks[sec].append(sid)

    all_stock_ids = list(sector_map.keys())

    all_monthly = []
    pivot_ranks: dict[str, dict[str, int]] = {}
    pivot_returns: dict[str, dict[str, float]] = {}
    pivot_scores: dict[str, dict[str, float]] = {}

    for p in periods:
        m_lbl = p["month"]
        m_start, m_end = p["start"], p["end"]

        with get_db_context() as db:
            stmt = (
                select(Price.date, Price.stock_id, Price.close)
                .where(
                    Price.stock_id.in_(all_stock_ids),
                    Price.date >= m_start,
                    Price.date <= m_end,
                )
                .order_by(Price.date)
            )
            price_rows = db.execute(stmt).all()

            score_rows = db.execute(
                select(Score.stock_id, Score.composite_score).where(Score.date == p["scoring_date"])
            ).all()
            score_map = {r[0]: float(r[1]) if r[1] is not None else 0.0 for r in score_rows}

        if not price_rows:
            continue

        pdf = pd.DataFrame(price_rows, columns=["date", "stock_id", "close"])
        pdf["date"] = pd.to_datetime(pdf["date"])
        prices_wide = pdf.pivot(index="date", columns="stock_id", values="close").sort_index()

        results = []
        for sector, s_ids in sector_stocks.items():
            valid_ids = [
                s for s in s_ids if s in prices_wide.columns and prices_wide[s].notna().sum() >= 5
            ]
            if not valid_ids:
                continue

            sub_p = prices_wide[valid_ids].ffill().bfill()
            first_r = sub_p.iloc[0]
            valid_stocks = first_r[first_r > 0].index.tolist()
            if not valid_stocks:
                continue

            norm_p = sub_p[valid_stocks] / sub_p[valid_stocks].iloc[0]
            sec_idx = norm_p.mean(axis=1)

            if len(sec_idx) < 5:
                continue

            month_ret = float(sec_idx.iloc[-1] - 1.0) * 100.0
            sec_daily_rets = sec_idx.pct_change().dropna()
            ann_vol = (
                float(sec_daily_rets.std(ddof=0) * np.sqrt(252)) if len(sec_daily_rets) > 1 else 0.0
            )
            sharpe = float(sec_daily_rets.mean() * 252) / ann_vol if ann_vol > 0 else 0.0

            scores = [score_map.get(s, 0.0) for s in valid_stocks if s in score_map]
            avg_score = float(np.mean(scores)) if scores else 0.0

            results.append(
                {
                    "sector": sector,
                    "n_stocks": len(valid_stocks),
                    "monthly_return_pct": round(month_ret, 2),
                    "sharpe": round(sharpe, 2),
                    "avg_score": round(avg_score, 3),
                }
            )

        if not results:
            continue

        df_m = (
            pd.DataFrame(results)
            .sort_values("monthly_return_pct", ascending=False)
            .reset_index(drop=True)
        )
        df_m["month"] = m_lbl
        df_m["rank"] = range(1, len(df_m) + 1)
        all_monthly.append(df_m)

        for _, r in df_m.iterrows():
            sec = r["sector"]
            if sec not in pivot_ranks:
                pivot_ranks[sec] = {}
                pivot_returns[sec] = {}
                pivot_scores[sec] = {}
            pivot_ranks[sec][m_lbl] = int(r["rank"])
            pivot_returns[sec][m_lbl] = r["monthly_return_pct"]
            pivot_scores[sec][m_lbl] = r["avg_score"]

    detailed_df = pd.concat(all_monthly, ignore_index=True) if all_monthly else pd.DataFrame()
    return {
        "rank_matrix": pd.DataFrame.from_dict(pivot_ranks, orient="index"),
        "return_matrix": pd.DataFrame.from_dict(pivot_returns, orient="index"),
        "score_matrix": pd.DataFrame.from_dict(pivot_scores, orient="index"),
        "detailed": detailed_df,
    }
