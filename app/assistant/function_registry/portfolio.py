import datetime
import re
from typing import Any

from .helpers import _display_score_from_signal


def get_hybrid_portfolio(params: dict[str, Any] = None) -> dict[str, Any]:
    params = params or {}
    from services.auto_diversified_portfolio import build_diversified_hybrid_portfolio
    from services.portfolio import get_latest_scoring_date

    try:
        latest = get_latest_scoring_date()
        risk = params.get("risk_profile", "moderate")
        top_n = params.get("top_n", "auto")

        risk_map = {"low": "low", "moderate": "medium", "high": "high"}
        risk_profile = risk_map.get(risk, "medium")

        result = build_diversified_hybrid_portfolio(
            as_of_date=latest, risk_profile=risk_profile, top_n=top_n
        )

        selected = result.get("selected_stocks", [])
        symbols = [sym for _, sym in selected]

        raw_weights = result.get("weights", {})
        id_to_sym = {sid: sym for sid, sym in selected}
        sym_weights = {
            id_to_sym.get(sid, str(sid)): round(w * 100, 2) for sid, w in raw_weights.items()
        }

        return {
            "date": str(latest),
            "stock_count": len(symbols),
            "expected_sharpe": round(result.get("expected_sharpe", 0.0), 3),
            "expected_volatility": round(result.get("expected_volatility", 0.0) * 100, 2),
            "avg_pairwise_corr": round(result.get("avg_pairwise_corr", 0.0), 3),
            "optimal_n": result.get("optimal_n"),
            "symbols": symbols[:15],
            "weights_pct": sym_weights,
            "warnings": result.get("warnings", []),
        }
    except Exception as e:
        return {"error": str(e)}


def get_meta_portfolio(params: dict[str, Any] = None) -> dict[str, Any]:
    from services.portfolio_comparison import get_system_meta_portfolio

    try:
        result = get_system_meta_portfolio()
        return result
    except Exception as e:
        return {"error": str(e)}


def compare_portfolios(payload: dict[str, Any] = None) -> dict[str, Any]:
    payload = payload or {}

    from services.portfolio_comparison import (
        UserPortfolio,
        backtest_user_portfolios,
        compute_full_ratings,
    )
    from services.user_portfolios import load_user_portfolios

    try:
        raw_portfolios = load_user_portfolios(user_id=1)
        if not raw_portfolios:
            raw_portfolios = load_user_portfolios(user_id=None)

        if not raw_portfolios:
            return {
                "error": "No saved portfolios found to compare.",
                "context": "You haven't saved any portfolios yet. Please use the 'Portfolio Comparison' tab to create and save at least two portfolios first.",
            }

        ups = []
        for p in raw_portfolios:
            ups.append(
                UserPortfolio(
                    name=p["name"],
                    symbols=p["symbols"],
                    strategy=p["strategy"],
                    regime_mode=p.get("regime_mode", "volatility_targeting"),
                    top_n=p["top_n"],
                )
            )

        start = payload.get("start_date", "2024-01-01")
        end = payload.get("end_date", datetime.date.today().isoformat())
        s_date = datetime.date.fromisoformat(start)
        e_date = datetime.date.fromisoformat(end)

        results = backtest_user_portfolios(ups, s_date, e_date, use_multiprocessing=False)
        full_r = compute_full_ratings(results, meta_result=None)
        ratings = full_r["ratings"]

        summary = {}
        for name, v in results.items():
            m = v.get("metrics", {})
            r = ratings.get(name, {})
            summary[name] = {
                "cagr": round(m.get("CAGR", 0.0), 4),
                "sharpe": round(m.get("Sharpe", 0.0), 3),
                "max_dd": round(m.get("Max Drawdown", 0.0), 4),
                "composite_score": round(r.get("composite_score", 0.0), 1),
                "grade": r.get("grade", "N/A"),
            }

        return {
            "comparison_summary": summary,
            "portfolio_count": len(ups),
            "period": f"{start} to {end}",
            "top_performer": full_r.get("top_name"),
        }
    except Exception as e:
        return {"error": str(e)}


def get_portfolio_review(params: dict[str, Any]) -> dict[str, Any]:
    from services.recommendation import get_stock_signal
    from services.user_portfolios import load_user_portfolios

    try:
        query_name = params.get("portfolio_name", "").strip().lower()
        portfolios = load_user_portfolios(user_id=1)
        if not portfolios:
            portfolios = load_user_portfolios(user_id=None)

        target = None
        for p in portfolios:
            if p["name"].lower() == query_name:
                target = p
                break

        if not target and query_name:
            for p in portfolios:
                p_name_low = p["name"].lower()
                if query_name in p_name_low or p_name_low in query_name:
                    target = p
                    break

        if not target:
            available = [p["name"] for p in portfolios]
            return {
                "error": f"Portfolio '{params.get('portfolio_name')}' not found.",
                "context": "Available portfolios in the database are listed below. Please ask for one of these specifically.",
                "available_portfolios": available,
            }

        results = []
        for symbol in target["symbols"]:
            signal = get_stock_signal(symbol)
            if signal:
                results.append(
                    {
                        "symbol": symbol,
                        "score": _display_score_from_signal(signal),
                        "score_zscore": round(signal.get("composite_score", 0), 4),
                        "recommendation": signal.get("recommendation", "Hold"),
                        "rank": signal.get("rank", "N/A"),
                        "risk": signal.get("risk_level", "Moderate"),
                    }
                )

        return {
            "portfolio_name": target["name"],
            "strategy": target["strategy"],
            "stock_count": len(target["symbols"]),
            "stock_reviews": results,
        }
    except Exception as e:
        return {"error": str(e)}


def add_portfolio(params: dict[str, Any] = None) -> dict[str, Any]:
    params = params or {}
    from services.user_portfolios import save_user_portfolio

    try:
        name = params.get("portfolio_name")
        query = params.get("query", "")

        if not name and query:
            name_match = re.search(r"(?i)(?:named|called|as)\s+['\"]?([a-zA-Z0-9_ ]+)['\"]?", query)
            if name_match:
                name = name_match.group(1).strip()
            if not name:
                name = "New Portfolio"

        symbols = params.get("symbols", [])
        if not symbols and query:
            sym_match = re.search(r"(?i)with\s+(?:stocks?\s+)?([a-zA-Z0-9,\s&.]+)", query)
            if sym_match:
                s_str = sym_match.group(1).strip()
                words = [s.strip() for s in s_str.replace(" and ", ",").split(",") if s.strip()]
                for w in words:
                    if not w.upper().endswith(".NS"):
                        w += ".NS"
                    symbols.append(w.upper())
            if not symbols:
                from app.assistant.intent_router import IntentRouter

                s1 = IntentRouter.extract_symbol(query)
                if s1 != "UNKNOWN":
                    symbols = [s1]

        defn = {
            "name": name,
            "symbols": symbols,
            "strategy": "equal_weight",
            "regime_mode": "volatility_targeting",
            "top_n": len(symbols) if symbols else 10,
        }
        pid = save_user_portfolio(defn, user_id=None)
        return {"success": True, "portfolio_id": pid, "portfolio_name": name, "symbols": symbols}
    except Exception as e:
        return {"error": str(e)}


def delete_portfolio(params: dict[str, Any] = None) -> dict[str, Any]:
    params = params or {}
    from services.user_portfolios import delete_user_portfolio_by_name

    try:
        name = params.get("portfolio_name")
        query = params.get("query", "")

        if not name and query:
            name_match = re.search(
                r"(?i)(?:delete|remove)\s+['\"]?([a-zA-Z0-9_ ]+)['\"]?\s*(?:portfolio)?", query
            )
            if name_match:
                name = name_match.group(1).strip()
                if name.lower() == "portfolio":
                    name = ""

        if not name:
            return {"error": "Portfolio name not found in request."}

        rows = delete_user_portfolio_by_name(name, user_id=None)
        if rows > 0:
            return {"success": True, "message": f"Portfolio '{name}' deleted."}

        rows = delete_user_portfolio_by_name(name, user_id=1)
        if rows > 0:
            return {"success": True, "message": f"Portfolio '{name}' deleted."}

        return {"error": f"Portfolio '{name}' not found."}
    except Exception as e:
        return {"error": str(e)}


def rebalance_portfolio(params: dict[str, Any] = None) -> dict[str, Any]:
    params = params or {}
    from services.user_portfolios import load_user_portfolios, refresh_portfolio_allocation

    try:
        name = params.get("portfolio_name")
        query = params.get("query", "")

        if not name and query:
            name_match = re.search(
                r"(?i)(?:rebalance|update|refresh)\s+['\"]?([a-zA-Z0-9_ ]+)['\"]?\s*(?:portfolio)?",
                query,
            )
            if name_match:
                name = name_match.group(1).strip()
                if name.lower() == "portfolio":
                    name = ""

        if not name:
            return {"error": "Portfolio name not found in request."}

        portfolios = load_user_portfolios(user_id=None)
        if not portfolios:
            portfolios = load_user_portfolios(user_id=1)

        target = None
        for p in portfolios:
            p_name_low = p["name"].lower()
            if name.lower() in p_name_low or p_name_low in name.lower():
                target = p
                break

        if not target:
            for p in portfolios:
                if p["name"] == name:
                    target = p

        if not target:
            return {"error": f"Portfolio '{name}' not found."}

        result = refresh_portfolio_allocation(target)
        if result.get("error"):
            return {"error": result["error"]}
        return {
            "success": True,
            "portfolio_name": target["name"],
            "inserted": result.get("inserted"),
            "date": str(result.get("date")),
        }
    except Exception as e:
        return {"error": str(e)}
