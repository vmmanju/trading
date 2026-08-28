from datetime import date, timedelta
from typing import Any

import pandas as pd

from .helpers import _rank_to_0_100, _z_to_0_100


def get_governance(params: dict[str, Any] = None) -> dict[str, Any]:
    from services.model_governance import run_overfitting_diagnostics

    try:
        mock_results = {"metrics": {"Sharpe": 1.2, "monthly_turnover": 0.15}}
        status = run_overfitting_diagnostics(mock_results)
        return status
    except Exception as e:
        return {"error": str(e)}


def get_auto_n_analysis(params: dict[str, Any] = None) -> dict[str, Any]:
    params = params or {}
    from services.research_validation import run_walk_forward

    try:
        symbols = params.get("symbols")
        top_n = int(params.get("top_n", 20))
        result = run_walk_forward(strategy="equal_weight", top_n=top_n, selected_symbols=symbols)
        if hasattr(result, "to_dict"):
            result = result.to_dict(orient="records")
        return {"auto_n_results": result}
    except Exception as e:
        return {"error": str(e)}


def get_stability_analysis(params: dict[str, Any] = None) -> dict[str, Any]:
    params = params or {}
    from services.research_validation import run_weight_sensitivity

    try:
        symbols = params.get("symbols")
        top_n = int(params.get("top_n", 10))
        result = run_weight_sensitivity(
            strategy="equal_weight", top_n=top_n, selected_symbols=symbols
        )
        if hasattr(result, "to_dict"):
            result = result.to_dict(orient="records")
        return {"stability_metrics": result}
    except Exception as e:
        return {"error": str(e)}


def get_latest_calibration(params: dict[str, Any] = None) -> dict[str, Any]:
    from app.api.routers.calibration import get_latest_calibration as get_cal

    try:
        resp = get_cal()
        return resp.model_dump()
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e!s}"}


def get_sector_rankings(params: dict[str, Any] = None) -> dict[str, Any]:
    from services.portfolio import get_latest_scoring_date, load_ranked_stocks
    from services.sector_analytics import compute_sector_relative_performance

    from .stocks import get_price_movement

    try:
        top_n = int(params.get("top_n", 10)) if params else 10
        stocks_per_sector = int(params.get("stocks_per_sector", 0)) if params else 0
        market = params.get("market", "NSE") if params else "NSE"
        include_price_movement = params.get("include_price_movement", False) if params else False
        latest = get_latest_scoring_date(market=market)
        if not latest:
            latest = date.today()

        start_date = latest - timedelta(days=180)

        df = compute_sector_relative_performance(
            start_date=start_date, end_date=latest, scoring_date=latest
        )

        if df.empty:
            return {"error": "No sector data available for the requested period."}

        ranked_df = pd.DataFrame()
        if stocks_per_sector > 0:
            ranked_df = load_ranked_stocks(latest, market=market)

        df_top = df.head(top_n)
        rankings = []
        for i, row in df_top.iterrows():
            sector_name = row["sector"]
            sector_info = {
                "rank": i + 1,
                "sector": sector_name,
                "n_stocks": int(row["n_stocks"]),
                "cagr": round(float(row["cagr"]) * 100, 2),
                "sharpe": round(float(row["sharpe"]), 2),
                "max_drawdown": round(float(row["max_drawdown"]) * 100, 2),
                "avg_score": _z_to_0_100(row["avg_score"]),
            }

            if stocks_per_sector > 0 and not ranked_df.empty:
                s_df = ranked_df[ranked_df["sector"] == sector_name].head(stocks_per_sector)
                top_stocks = []
                for _, s_row in s_df.iterrows():
                    stock_data = {
                        "symbol": s_row["symbol"],
                        "rank": s_row["rank"],
                        "score": _rank_to_0_100(s_row["rank"], len(ranked_df))
                        or _z_to_0_100(s_row["composite_score"]),
                    }
                    if include_price_movement:
                        try:
                            pm = get_price_movement({"symbol": s_row["symbol"], "days": 365})
                            if "error" not in pm:
                                stock_data["price_movement"] = {
                                    "start_price": pm["start_price"],
                                    "end_price": pm["end_price"],
                                    "pct_change": pm["pct_change"],
                                }
                        except Exception:
                            pass
                    top_stocks.append(stock_data)
                sector_info["top_stocks"] = top_stocks

            rankings.append(sector_info)

        return {"rankings": rankings, "period": f"{start_date} to {latest}", "count": len(rankings)}
    except Exception as e:
        return {"error": str(e)}


def get_weekly_sector_rankings(params: dict[str, Any] = None) -> dict[str, Any]:
    """Return weekly sector rankings and returns (%) for each of the last 4 weeks."""
    from services.sector_analytics import compute_weekly_sector_rankings_last_month

    try:
        data = compute_weekly_sector_rankings_last_month()
        if data["rank_matrix"].empty:
            return {"error": "No sector data available for weekly calculation."}

        weeks = list(data["rank_matrix"].columns)
        results = []
        for sec in data["rank_matrix"].index:
            sec_info = {"sector": sec}
            for w in weeks:
                rank_val = data["rank_matrix"].loc[sec, w]
                ret_val = (
                    data["return_matrix"].loc[sec, w]
                    if not data["return_matrix"].empty
                    and sec in data["return_matrix"].index
                    and w in data["return_matrix"].columns
                    else None
                )
                sec_info[w] = {
                    "rank": int(rank_val) if pd.notna(rank_val) else None,
                    "weekly_return_pct": float(ret_val) if pd.notna(ret_val) else None,
                }
            results.append(sec_info)

        return {"weeks": weeks, "sectors_count": len(results), "weekly_rankings": results}
    except Exception as e:
        return {"error": str(e)}


def get_monthly_sector_rankings(params: dict[str, Any] = None) -> dict[str, Any]:
    """Return monthly sector rankings and returns (%) for each of the last 3 months."""
    from services.sector_analytics import compute_monthly_sector_rankings_last_3_months

    try:
        data = compute_monthly_sector_rankings_last_3_months()
        if data["rank_matrix"].empty:
            return {"error": "No sector data available for monthly calculation."}

        months = list(data["rank_matrix"].columns)
        results = []
        for sec in data["rank_matrix"].index:
            sec_info = {"sector": sec}
            for m in months:
                rank_val = data["rank_matrix"].loc[sec, m]
                ret_val = (
                    data["return_matrix"].loc[sec, m]
                    if not data["return_matrix"].empty
                    and sec in data["return_matrix"].index
                    and m in data["return_matrix"].columns
                    else None
                )
                sec_info[m] = {
                    "rank": int(rank_val) if pd.notna(rank_val) else None,
                    "monthly_return_pct": float(ret_val) if pd.notna(ret_val) else None,
                }
            results.append(sec_info)

        return {"months": months, "sectors_count": len(results), "monthly_rankings": results}
    except Exception as e:
        return {"error": str(e)}
