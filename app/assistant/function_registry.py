from typing import Dict, Any
import math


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


def _display_score_from_signal(signal: Dict[str, Any]) -> float:
    from services.portfolio import get_latest_scoring_date
    from services.recommendation import _get_total_stocks_on_date
    
    rank = signal.get("rank")
    comp = signal.get("composite_score", 0.0)
    
    # If we have a rank, use it for 0-100 mapping to match the 'list top stocks' UI
    if rank is not None:
        from app.database import get_db_context
        from app.models import Stock
        from sqlalchemy import select
        with get_db_context() as db:
            symbol = signal.get("symbol", "")
            market = "NSE" if symbol.endswith(".NS") else "NASDAQ"
            # Get total stocks for THIS market
            latest_date = signal.get("date")
            if not latest_date:
                latest_date = get_latest_scoring_date(market=market)
            from app.models import Score
            stmt = select(Score.stock_id).join(Stock, Stock.id == Score.stock_id).where(Score.date == latest_date)
            if market == "NSE":
                stmt = stmt.where(Stock.symbol.like("%.NS"))
            else:
                stmt = stmt.where(~Stock.symbol.like("%.NS"))
            total = len(db.execute(stmt).all())
            
        ds = _rank_to_0_100(rank, total)
        if ds is not None: return ds
        
    return _z_to_0_100(comp)

def get_stock_summary(params: Dict[str, Any]) -> Dict[str, Any]:
    from services.recommendation import get_stock_signal, generate_recommendation
    try:
        symbol = params.get("symbol")
        signal = get_stock_signal(symbol)
        if not signal:
            return {"error": f"Stock '{symbol}' not found or data missing."}
        
        scaled_score = _display_score_from_signal(signal)
        
        # Factor & Fundamental Fallback
        from app.database import get_db_context
        from app.models import Stock, Factor, Fundamental
        from sqlalchemy import select, desc
        from services.portfolio import get_latest_scoring_date
        from datetime import date as _date
        
        factors = {}
        fundamentals = {}
        with get_db_context() as db:
            try:
                latest_date = get_latest_scoring_date()
            except Exception:
                latest_date = _date.today()
            stock = db.execute(select(Stock).where(Stock.symbol == symbol)).scalars().first()
            if stock:
                # 1. Factors
                f = db.execute(select(Factor).where(Factor.stock_id == stock.id, Factor.date == latest_date)).scalars().first()
                if not f or (f.quality_score == 0 and f.value_score == 0 and f.growth_score == 0):
                    f = db.execute(select(Factor).where(Factor.stock_id == stock.id, Factor.quality_score > 0).order_by(Factor.date.desc())).scalars().first()
                if f:
                    factors = {
                        "quality": _z_to_0_100(f.quality_score),
                        "value": _z_to_0_100(f.value_score),
                        "growth": _z_to_0_100(f.growth_score)
                    }
                
                # 2. Fundamentals
                fund = db.execute(select(Fundamental).where(Fundamental.stock_id == stock.id).order_by(desc(Fundamental.quarter))).scalars().first()
                if fund:
                    fundamentals = {
                        "eps": fund.eps,
                        "roe": round(fund.roe * 100, 2) if fund.roe else None,
                        "debt_equity": round(fund.debt_equity, 4) if fund.debt_equity else None,
                        "period": fund.quarter,
                        "source": "database"
                    }
                else:
                    # Fallback to Live Fetch
                    from services.financial_utils import fetch_live_fundamentals
                    try:
                        fundamentals = fetch_live_fundamentals(symbol)
                    except Exception:
                        fundamentals = {"source": "unavailable"}

        rec = generate_recommendation(signal, risk_profile="moderate")
        return {
            "symbol": signal["symbol"],
            "composite_score": scaled_score,
            "composite_zscore": round(signal.get("composite_score", 0.0), 4),
            "rank": signal["rank"],
            "momentum": _z_to_0_100(signal.get("momentum_score", 0.0)),
            "volatility": _vol_risk_to_0_100(signal.get("volatility_score", 0.0)),
            "factors": factors,
            "fundamentals": fundamentals,
            "recommendation": rec["recommendation"],
            "suggested_allocation": rec["suggested_allocation_range"],
            "current_regime": signal["regime"]
        }
    except Exception as e:
        return {"error": str(e)}

def get_stock_research(params: Dict[str, Any]) -> Dict[str, Any]:
    from app.database import get_db_context
    from services.recommendation import get_stock_signal
    from app.models import Factor
    from sqlalchemy import select
    from datetime import date as _date
    try:
        symbol = params.get("symbol")
        signal = get_stock_signal(symbol)
        if not signal:
            return {"error": f"Stock '{symbol}' not found."}
            
        # Get factor & fundamental details
        with get_db_context() as db:
            from services.portfolio import get_latest_scoring_date
            try:
                latest_date = get_latest_scoring_date()
            except Exception:
                latest_date = _date.today()
            from app.models import Stock, Factor, Fundamental
            from sqlalchemy import desc
            stock = db.execute(select(Stock).where(Stock.symbol == symbol)).scalars().first()
            factors = {}
            fundamentals = {}
            data_date = str(latest_date)
            
            if stock:
                # 1. Try latest factors
                f = db.execute(select(Factor).where(Factor.stock_id == stock.id, Factor.date == latest_date)).scalars().first()
                if not f or (f.quality_score == 0 and f.value_score == 0 and f.growth_score == 0):
                    f = db.execute(select(Factor).where(Factor.stock_id == stock.id, Factor.quality_score > 0).order_by(Factor.date.desc())).scalars().first()
                    if f: data_date = str(f.date)
                
                if f:
                    factors = {
                        "quality": _z_to_0_100(f.quality_score), 
                        "value": _z_to_0_100(f.value_score), 
                        "growth": _z_to_0_100(f.growth_score)
                    }
                
                # 2. Get latest fundamentals
                fund = db.execute(select(Fundamental).where(Fundamental.stock_id == stock.id).order_by(desc(Fundamental.quarter))).scalars().first()
                if fund:
                    fundamentals = {
                        "eps": fund.eps,
                        "roe": round(fund.roe * 100, 2) if fund.roe else None,
                        "debt_equity": round(fund.debt_equity, 4) if fund.debt_equity else None,
                        "period": fund.quarter,
                        "source": "database"
                    }
                else:
                    # Fallback to Live Fetch
                    from services.financial_utils import fetch_live_fundamentals
                    try:
                        fundamentals = fetch_live_fundamentals(symbol)
                    except Exception:
                        fundamentals = {"source": "unavailable"}

        return {
            "symbol": symbol,
            "rank": signal.get("rank", "N/A"),
            "composite_score": _display_score_from_signal(signal),
            "composite_zscore": round(signal.get("composite_score", 0.0), 4),
            "factors": factors,
            "fundamentals": fundamentals,
            "trend": signal.get("trend_direction", "Stable"),
            "analysis_date": data_date
        }
    except Exception as e:
        return {"error": str(e)}

def get_stop_loss(params: Dict[str, Any]) -> Dict[str, Any]:
    from services.stop_loss_engine import analyze_stock_stop_loss
    from services.portfolio import get_latest_scoring_date
    try:
        symbol = params.get("symbol")
        latest_date = get_latest_scoring_date()
        # Lookup stock_id
        from app.database import get_db_context
        from app.models import Stock
        from sqlalchemy import select
        with get_db_context() as db:
            stock = db.execute(select(Stock).where(Stock.symbol == symbol)).scalars().first()
            if not stock:
                return {"error": f"Stock {symbol} not found."}
            
            # This service function returns the required dict
            profile = analyze_stock_stop_loss(latest_date, stock.id)
            return profile
    except Exception as e:
        return {"error": str(e)}

def get_hybrid_portfolio(params: Dict[str, Any] = None) -> Dict[str, Any]:
    params = params or {}
    from services.auto_diversified_portfolio import build_diversified_hybrid_portfolio
    from services.portfolio import get_latest_scoring_date
    try:
        latest = get_latest_scoring_date()
        risk = params.get("risk_profile", "moderate")
        top_n = params.get("top_n", "auto")

        # Map "moderate" risk profile to the service's expected values
        risk_map = {"low": "low", "moderate": "medium", "high": "high"}
        risk_profile = risk_map.get(risk, "medium")

        # Call the core service logic
        result = build_diversified_hybrid_portfolio(
            as_of_date=latest,
            risk_profile=risk_profile,
            top_n=top_n
        )

        # selected_stocks is a list of (stock_id, symbol) tuples
        selected = result.get("selected_stocks", [])
        symbols = [sym for _, sym in selected]

        # weights dict is keyed by stock_id (int); map to symbol for readability
        raw_weights = result.get("weights", {})
        id_to_sym = {sid: sym for sid, sym in selected}
        sym_weights = {
            id_to_sym.get(sid, str(sid)): round(w * 100, 2)
            for sid, w in raw_weights.items()
        }

        return {
            "date": str(latest),
            "stock_count": len(symbols),
            "expected_sharpe": round(result.get("expected_sharpe", 0.0), 3),
            "expected_volatility": round(result.get("expected_volatility", 0.0) * 100, 2),
            "avg_pairwise_corr": round(result.get("avg_pairwise_corr", 0.0), 3),
            "optimal_n": result.get("optimal_n"),
            "symbols": symbols[:15],           # Top 15 for context
            "weights_pct": sym_weights,        # Allocation in %
            "warnings": result.get("warnings", [])
        }
    except Exception as e:
        return {"error": str(e)}

def get_meta_portfolio(params: Dict[str, Any] = None) -> Dict[str, Any]:
    from services.portfolio_comparison import get_system_meta_portfolio
    try:
        # Get the standard system meta portfolio
        result = get_system_meta_portfolio()
        return result
    except Exception as e:
        return {"error": str(e)}

def compare_portfolios(payload: Dict[str, Any] = None) -> Dict[str, Any]:
    payload = payload or {}
    from services.portfolio_comparison import backtest_user_portfolios, UserPortfolio, compute_full_ratings
    from services.user_portfolios import load_user_portfolios
    import datetime
    try:
        # Try load for user 1 first, then fallback to global (user_id=None) if empty
        raw_portfolios = load_user_portfolios(user_id=1)
        if not raw_portfolios:
            raw_portfolios = load_user_portfolios(user_id=None)
            
        if not raw_portfolios:
            return {
                "error": "No saved portfolios found to compare.",
                "context": "You haven't saved any portfolios yet. Please use the 'Portfolio Comparison' tab to create and save at least two portfolios first."
            }
            
        # Convert to dataclasses expected by backtester
        ups = []
        for p in raw_portfolios:
            ups.append(UserPortfolio(
                name=p["name"],
                symbols=p["symbols"],
                strategy=p["strategy"],
                regime_mode=p.get("regime_mode", "volatility_targeting"),
                top_n=p["top_n"]
            ))

        start = payload.get("start_date", "2024-01-01")
        end = payload.get("end_date", datetime.date.today().isoformat())
        s_date = datetime.date.fromisoformat(start)
        e_date = datetime.date.fromisoformat(end)
        
        # Run comparison logic
        results = backtest_user_portfolios(ups, s_date, e_date, use_multiprocessing=False)
        full_r = compute_full_ratings(results, meta_result=None)
        ratings = full_r["ratings"]
        
        # Summarize for LLM to avoid context overflow
        summary = {}
        for name, v in results.items():
            m = v.get("metrics", {})
            r = ratings.get(name, {})
            summary[name] = {
                "cagr": round(m.get("CAGR", 0.0), 4),
                "sharpe": round(m.get("Sharpe", 0.0), 3),
                "max_dd": round(m.get("Max Drawdown", 0.0), 4),
                "composite_score": round(r.get("composite_score", 0.0), 1),
                "grade": r.get("grade", "N/A")
            }
            
        return {
            "comparison_summary": summary,
            "portfolio_count": len(ups),
            "period": f"{start} to {end}",
            "top_performer": full_r.get("top_name")
        }
    except Exception as e:
        return {"error": str(e)}

def get_governance(params: Dict[str, Any] = None) -> Dict[str, Any]:
    from services.model_governance import run_overfitting_diagnostics
    try:
        # We pass a simple mock since this is for general status
        mock_results = {"metrics": {"Sharpe": 1.2, "monthly_turnover": 0.15}}
        status = run_overfitting_diagnostics(mock_results)
        return status
    except Exception as e:
        return {"error": str(e)}

def get_auto_n_analysis(params: Dict[str, Any] = None) -> Dict[str, Any]:
    params = params or {}
    from services.research_validation import run_walk_forward
    try:
        symbols = params.get("symbols")
        top_n = int(params.get("top_n", 20))
        result = run_walk_forward(strategy="equal_weight", top_n=top_n, selected_symbols=symbols)
        # convert DataFrame to dict
        if hasattr(result, "to_dict"):
            result = result.to_dict(orient="records")
        return {"auto_n_results": result}
    except Exception as e:
        return {"error": str(e)}
        
def get_stability_analysis(params: Dict[str, Any] = None) -> Dict[str, Any]:
    params = params or {}
    from services.research_validation import run_weight_sensitivity
    try:
        symbols = params.get("symbols")
        top_n = int(params.get("top_n", 10))
        result = run_weight_sensitivity(strategy="equal_weight", top_n=top_n, selected_symbols=symbols)
        if hasattr(result, "to_dict"):
            result = result.to_dict(orient="records")
        return {"stability_metrics": result}
    except Exception as e:
        return {"error": str(e)}

# Metrics where lower values are better (ascending sort)
_ASCENDING_METRICS = {"debt_equity"}
# Human-readable labels for sort_by metrics
_METRIC_LABELS = {
    "roe": "ROE (%)", "eps": "EPS", "debt_equity": "Debt/Equity",
    "roce": "ROCE (%)", "revenue": "Revenue", "net_income": "Net Income",
    "free_cash_flow": "Free Cash Flow",
}


def _enrich_and_sort_by_fundamental(
    stocks: list, sort_by: str, top_n: int
) -> list:
    """Enrich stock list with fundamental data and re-sort by the requested metric.
    
    Looks up fundamentals from the DB using batch queries first, falls back to yfinance live fetch
    only in non-production environments to avoid timeouts and crashes.
    Returns the top_n stocks sorted by the metric.
    """
    import os
    from app.database import get_db_context
    from app.models import Stock, Fundamental
    from sqlalchemy import select, desc
    from services.financial_utils import fetch_live_fundamentals

    # Map sort_by to Fundamental model attribute name
    # DB fields: eps, roe, roce, debt_equity, revenue, net_income, free_cash_flow
    valid_db_fields = {"roe", "eps", "roce", "debt_equity", "revenue", "net_income", "free_cash_flow"}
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
                fund_rows = db.execute(
                    select(Fundamental)
                    .where(Fundamental.stock_id.in_(stock_ids))
                    .order_by(Fundamental.stock_id, desc(Fundamental.quarter))
                ).scalars().all()

                # Keep the first/latest quarter per stock_id and extract value
                for f in fund_rows:
                    if f.stock_id not in fundamentals_map:
                        raw_val = getattr(f, sort_by, None)
                        fundamentals_map[f.stock_id] = raw_val
    except Exception as e:
        # Log error or pass to fallback
        pass

    is_web = os.getenv("ENVIRONMENT") == "web"
    enriched = []

    for stock_data in stocks:
        symbol = stock_data["symbol"]
        metric_val = None
        stock_id = symbol_to_id.get(symbol) if 'symbol_to_id' in locals() else None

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
        without_metric = [s for s in enriched if s.get(sort_by) is None or (s.get(sort_by) is not None and s.get(sort_by) < 0)]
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


def list_stocks(params: Dict[str, Any] = None) -> Dict[str, Any]:
    params = params or {}
    from services.portfolio import load_ranked_stocks, get_latest_scoring_date
    from services.recommendation import get_stock_signal
    try:
        top_n = int(params.get("top_n", 10))
        sector = params.get("sector")
        market = params.get("market", "NSE")
        include_price_movement = params.get("include_price_movement", False)
        risk_filter = params.get("risk")
        sort_by = params.get("sort_by")  # e.g. "roe", "eps", "debt_equity"
        if risk_filter:
            risk_filter = risk_filter.strip().lower()
            
        latest = get_latest_scoring_date(market=market)
        df = load_ranked_stocks(latest, sector=sector, market=market)
        total = len(df)
        
        # When sort_by is requested, fetch a larger candidate pool to re-sort
        candidate_limit = max(top_n * 5, 50) if sort_by else top_n
        
        stocks = []
        for _, row in df.iterrows():
            symbol = row["symbol"]
            
            # Fetch signal to determine dynamic stop-loss risk level
            signal = get_stock_signal(symbol)
            stock_risk = signal.get("risk_level", "Moderate") if signal else "Moderate"
            
            # Apply dynamic risk level filter if specified
            if risk_filter and stock_risk.lower() != risk_filter:
                continue
                
            stock_data = {
                "symbol": symbol,
                "composite_score": _rank_to_0_100(row["rank"], total) or _z_to_0_100(row["composite_score"]),
                "composite_zscore": round(float(row["composite_score"]), 4),
                "volatility_score": _vol_risk_to_0_100(row["volatility_score"]) if "volatility_score" in row and row["volatility_score"] is not None else "N/A",
                "volatility_zscore": round(float(row["volatility_score"]), 4) if "volatility_score" in row and row["volatility_score"] is not None else "N/A",
                "rank": row["rank"],
                "risk": stock_risk
            }
            if include_price_movement:
                try:
                    pm = get_price_movement({"symbol": symbol, "days": 365})
                    if "error" not in pm:
                        stock_data["price_movement"] = {
                            "start_price": pm["start_price"],
                            "end_price": pm["end_price"],
                            "pct_change": pm["pct_change"],
                            "high": pm["high"],
                            "low": pm["low"]
                        }
                except Exception as e:
                    pass
            stocks.append(stock_data)
            if len(stocks) >= candidate_limit:
                break
        
        # If sort_by is specified, enrich with fundamentals and re-sort
        if sort_by and stocks:
            stocks = _enrich_and_sort_by_fundamental(stocks, sort_by, top_n)
                
        # If no sort_by, just trim to top_n (already limited in loop above)
        if not sort_by:
            stocks = stocks[:top_n]
                
        date_str = latest.isoformat() if latest else "N/A"
        return {"stocks": stocks, "count": len(stocks), "date": date_str, "risk": risk_filter, "sort_by": sort_by}
    except Exception as e:
        return {"error": str(e)}


def get_price_movement(params: Dict[str, Any]) -> Dict[str, Any]:
    from services.data_fetcher import fetch_price_data
    from datetime import date, timedelta
    try:
        symbol = params.get("symbol")
        days = int(params.get("days", 365))
        start_date = date.today() - timedelta(days=days)
        df = fetch_price_data(symbol, start_date=start_date)
        if df.empty:
            return {"error": f"No price data found for {symbol}"}
        
        # We return the data for the chart, but also summary stats for the LLM
        history = [{"date": str(d), "close": float(c)} for d, c in zip(df["date"], df["close"])]
        
        start_price = float(df["close"].iloc[0])
        end_price = float(df["close"].iloc[-1])
        pct_change = ((end_price / start_price) - 1.0) * 100
        
        return {
            "symbol": symbol,
            "period_days": days,
            "start_price": round(start_price, 2),
            "end_price": round(end_price, 2),
            "pct_change": round(pct_change, 2),
            "high": round(float(df["close"].max()), 2),
            "low": round(float(df["close"].min()), 2),
            "history": history # Full data for plotting
        }
    except Exception as e:
        return {"error": str(e)}

def get_portfolio_review(params: Dict[str, Any]) -> Dict[str, Any]:
    from services.user_portfolios import load_user_portfolios
    from services.recommendation import get_stock_signal
    try:
        query_name = params.get("portfolio_name", "").strip().lower()
        # Fallback search: user 1 -> global
        portfolios = load_user_portfolios(user_id=1)
        if not portfolios:
            portfolios = load_user_portfolios(user_id=None)
        
        # 1. Try exact match
        target = None
        for p in portfolios:
            if p["name"].lower() == query_name:
                target = p
                break
        
        # 2. Try partial match if no exact match (e.g. "Meta" matches "Meta Portfolio")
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
                "available_portfolios": available
            }
        
        results = []
        for symbol in target["symbols"]:
            signal = get_stock_signal(symbol)
            if signal:
                results.append({
                    "symbol": symbol,
                    "score": _display_score_from_signal(signal),
                    "score_zscore": round(signal.get("composite_score", 0), 4),
                    "recommendation": signal.get("recommendation", "Hold"),
                    "rank": signal.get("rank", "N/A"),
                    "risk": signal.get("risk_level", "Moderate")
                })
        
        return {
            "portfolio_name": target["name"],
            "strategy": target["strategy"],
            "stock_count": len(target["symbols"]),
            "stock_reviews": results
        }
    except Exception as e:
        return {"error": str(e)}

def get_multi_stock_review(params: Dict[str, Any]) -> Dict[str, Any]:
    from services.recommendation import get_stock_signal
    try:
        symbols = params.get("symbols", [])
        top_n = params.get("top_n")
        market = params.get("market", "NSE")
        days = params.get("days") or 365
        
        if not symbols:
            from services.portfolio import load_ranked_stocks, get_latest_scoring_date
            limit = int(top_n) if top_n else 10
            latest = get_latest_scoring_date(market=market)
            df = load_ranked_stocks(latest, market=market)
            if not df.empty:
                df_top = df.head(limit)
                symbols = df_top["symbol"].tolist()
            else:
                return {"error": f"No ranked stocks found in the database for market {market}."}
                
        results = []
        for symbol in symbols:
            signal = get_stock_signal(symbol)
            if signal:
                stock_data = {
                    "symbol": symbol,
                    "score": _display_score_from_signal(signal),
                    "score_zscore": round(signal.get("composite_score", 0), 4),
                    "recommendation": signal.get("recommendation", "Hold"),
                    "rank": signal.get("rank", "N/A"),
                    "risk": signal.get("risk_level", "Moderate")
                }
                
                # Fetch price movement for custom timeframe if requested
                try:
                    pm = get_price_movement({"symbol": symbol, "days": days})
                    if "error" not in pm:
                        stock_data["price_movement"] = {
                            "start_price": pm["start_price"],
                            "end_price": pm["end_price"],
                            "pct_change": pm["pct_change"],
                            "period_days": pm["period_days"]
                        }
                except Exception:
                    pass
                    
                results.append(stock_data)
                
        # If no valid stock reviews were found from the provided symbols, and top_n was specified, fallback to Top-N stocks!
        if not results and top_n:
            from services.portfolio import load_ranked_stocks, get_latest_scoring_date
            limit = int(top_n)
            latest = get_latest_scoring_date(market=market)
            df = load_ranked_stocks(latest, market=market)
            if not df.empty:
                df_top = df.head(limit)
                fallback_symbols = df_top["symbol"].tolist()
                for symbol in fallback_symbols:
                    signal = get_stock_signal(symbol)
                    if signal:
                        stock_data = {
                            "symbol": symbol,
                            "score": _display_score_from_signal(signal),
                            "score_zscore": round(signal.get("composite_score", 0), 4),
                            "recommendation": signal.get("recommendation", "Hold"),
                            "rank": signal.get("rank", "N/A"),
                            "risk": signal.get("risk_level", "Moderate")
                        }
                        try:
                            pm = get_price_movement({"symbol": symbol, "days": days})
                            if "error" not in pm:
                                stock_data["price_movement"] = {
                                    "start_price": pm["start_price"],
                                    "end_price": pm["end_price"],
                                    "pct_change": pm["pct_change"],
                                    "period_days": pm["period_days"]
                                }
                        except Exception:
                            pass
                        results.append(stock_data)
        
        return {
            "title": "Custom Stock Review",
            "stock_reviews": results,
            "days": days
        }
    except Exception as e:
        return {"error": str(e)}

def get_emergence_movers(params: Dict[str, Any]) -> Dict[str, Any]:
    from app.database import get_db_context
    from app.models import Score, Stock
    from sqlalchemy import select, func
    from datetime import timedelta
    import pandas as pd
    try:
        top_n = int(params.get("top_n", 10))
        market = params.get("market", "NSE")
        
        with get_db_context() as db:
            latest_date_query = select(func.max(Score.date)).join(Stock, Score.stock_id == Stock.id)
            if market.upper() == "NSE":
                latest_date_query = latest_date_query.where(Stock.symbol.like("%.NS"))
            elif market.upper() == "NASDAQ":
                latest_date_query = latest_date_query.where(~Stock.symbol.like("%.NS"))

            latest_date = db.execute(latest_date_query).scalar()
            if not latest_date: 
                return {"error": f"No scoring data available for market {market}."}

            target_1m_date = latest_date - timedelta(days=30)
            target_3m_date = latest_date - timedelta(days=90)
            
            current_scores_query = (
                select(Score.stock_id, Score.rank, Score.composite_score, Stock.symbol, Stock.name)
                .join(Stock, Score.stock_id == Stock.id)
                .where(Score.date == latest_date)
            )
            if market.upper() == "NSE":
                current_scores_query = current_scores_query.where(Stock.symbol.like("%.NS"))
            elif market.upper() == "NASDAQ":
                current_scores_query = current_scores_query.where(~Stock.symbol.like("%.NS"))

            current_data = [{'stock_id': r[0], 'current_rank': r[1], 'current_score': r[2], 'symbol': r[3], 'name': r[4]} for r in db.execute(current_scores_query)]
            df_current = pd.DataFrame(current_data)
            if df_current.empty:
                return {"error": "No stock data available for current date."}

            total_curr = len(df_current)
            df_current['pct_curr'] = (1.0 - (df_current['current_rank'] / total_curr)) * 100.0
            
            # Subquery for most recent score <= target_1m_date for each stock
            sub_1m = (
                select(
                    Score.stock_id,
                    Score.rank,
                    Score.composite_score,
                    func.row_number().over(
                        partition_by=Score.stock_id,
                        order_by=Score.date.desc()
                    ).label("rn")
                )
                .where(Score.date <= target_1m_date, Score.date >= target_1m_date - timedelta(days=14))
                .subquery()
            )
            q_1m = select(sub_1m.c.stock_id, sub_1m.c.rank, sub_1m.c.composite_score).where(sub_1m.c.rn == 1)
            df_1m = pd.DataFrame([{'stock_id': r[0], 'rank_1m': r[1], 'score_1m': r[2]} for r in db.execute(q_1m)])
            if not df_1m.empty:
                total_1m = len(df_1m)
                df_1m['pct_1m'] = (1.0 - (df_1m['rank_1m'] / total_1m)) * 100.0
            else:
                df_1m = pd.DataFrame(columns=['stock_id', 'rank_1m', 'score_1m', 'pct_1m'])

            # Subquery for most recent score <= target_3m_date for each stock
            sub_3m = (
                select(
                    Score.stock_id,
                    Score.rank,
                    Score.composite_score,
                    func.row_number().over(
                        partition_by=Score.stock_id,
                        order_by=Score.date.desc()
                    ).label("rn")
                )
                .where(Score.date <= target_3m_date, Score.date >= target_3m_date - timedelta(days=14))
                .subquery()
            )
            q_3m = select(sub_3m.c.stock_id, sub_3m.c.rank, sub_3m.c.composite_score).where(sub_3m.c.rn == 1)
            df_3m = pd.DataFrame([{'stock_id': r[0], 'rank_3m': r[1], 'score_3m': r[2]} for r in db.execute(q_3m)])
            if not df_3m.empty:
                total_3m = len(df_3m)
                df_3m['pct_3m'] = (1.0 - (df_3m['rank_3m'] / total_3m)) * 100.0
            else:
                df_3m = pd.DataFrame(columns=['stock_id', 'rank_3m', 'score_3m', 'pct_3m'])

            df_merged = pd.merge(df_current, df_1m[['stock_id', 'pct_1m', 'score_1m', 'rank_1m']], on='stock_id', how='left')
            df_merged = pd.merge(df_merged, df_3m[['stock_id', 'pct_3m', 'score_3m', 'rank_3m']], on='stock_id', how='left')

            df_merged['pct_gain_1m'] = df_merged['pct_curr'] - df_merged['pct_1m']
            df_merged['pct_gain_3m'] = df_merged['pct_curr'] - df_merged['pct_3m']
            df_merged['score_accel'] = df_merged['current_score'] - df_merged['score_1m'].fillna(df_merged['current_score'])

            def _calc_emergence(row):
                g1 = row['pct_gain_1m']
                g3 = row['pct_gain_3m']
                curr = row['current_score']
                if pd.notna(g1) and pd.notna(g3):
                    return 0.45 * g1 + 0.35 * g3 + 0.2 * curr
                elif pd.notna(g1):
                    return 0.80 * g1 + 0.2 * curr
                elif pd.notna(g3):
                    return 0.80 * g3 + 0.2 * curr
                return 0.0

            df_merged['emergence_score'] = df_merged.apply(_calc_emergence, axis=1)
            
            # Enforce positive model rating (current_score >= 0.0)
            positive_df = df_merged[df_merged['current_score'] >= 0.0].copy()
            if positive_df.empty:
                positive_df = df_merged.copy()

            emergence_movers = positive_df.sort_values(by='emergence_score', ascending=False).head(top_n)
            
            results = []
            for _, r in emergence_movers.iterrows():
                results.append({
                    "symbol": r["symbol"],
                    "name": r["name"],
                    "current_rank": int(r["current_rank"]),
                    "current_score": round(float(r["current_score"]), 4),
                    "rank_1m_ago": int(r["rank_1m"]) if pd.notna(r["rank_1m"]) else None,
                    "rank_3m_ago": int(r["rank_3m"]) if pd.notna(r["rank_3m"]) else None,
                    "pct_gain_1m": round(float(r["pct_gain_1m"]), 2) if pd.notna(r["pct_gain_1m"]) else None,
                    "pct_gain_3m": round(float(r["pct_gain_3m"]), 2) if pd.notna(r["pct_gain_3m"]) else None,
                    "emergence_score": round(float(r["emergence_score"]), 2)
                })
                
            return {
                "title": f"Top {top_n} Emergence Movers (US/NASDAQ)" if market.upper() == "NASDAQ" else f"Top {top_n} Emergence Movers (India/NSE)",
                "date": str(latest_date),
                "stocks": results
            }
    except Exception as e:
        return {"error": str(e)}

def get_sector_rankings(params: Dict[str, Any] = None) -> Dict[str, Any]:
    from services.sector_analytics import compute_sector_relative_performance
    from services.portfolio import get_latest_scoring_date, load_ranked_stocks
    from datetime import date, timedelta
    import pandas as pd
    try:
        top_n = int(params.get("top_n", 10)) if params else 10
        stocks_per_sector = int(params.get("stocks_per_sector", 0)) if params else 0
        market = params.get("market", "NSE") if params else "NSE"
        include_price_movement = params.get("include_price_movement", False) if params else False
        latest = get_latest_scoring_date(market=market)
        if not latest:
            latest = date.today()
            
        # Default lookback of 180 days for sector performance
        start_date = latest - timedelta(days=180)
        
        df = compute_sector_relative_performance(
            start_date=start_date,
            end_date=latest,
            scoring_date=latest
        )
        
        if df.empty:
            return {"error": "No sector data available for the requested period."}
            
        # If requested, fetch top stocks per sector
        ranked_df = pd.DataFrame()
        if stocks_per_sector > 0:
            ranked_df = load_ranked_stocks(latest, market=market)
            
        # Filter to top_n and convert to list of dicts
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
                "avg_score": _z_to_0_100(row["avg_score"])
            }
            
            if stocks_per_sector > 0 and not ranked_df.empty:
                s_df = ranked_df[ranked_df["sector"] == sector_name].head(stocks_per_sector)
                top_stocks = []
                for _, s_row in s_df.iterrows():
                    stock_data = {
                        "symbol": s_row["symbol"],
                        "rank": s_row["rank"],
                        "score": _rank_to_0_100(s_row["rank"], len(ranked_df)) or _z_to_0_100(s_row["composite_score"])
                    }
                    if include_price_movement:
                        try:
                            pm = get_price_movement({"symbol": s_row["symbol"], "days": 365})
                            if "error" not in pm:
                                stock_data["price_movement"] = {
                                    "start_price": pm["start_price"],
                                    "end_price": pm["end_price"],
                                    "pct_change": pm["pct_change"]
                                }
                        except Exception as e:
                            pass
                    top_stocks.append(stock_data)
                sector_info["top_stocks"] = top_stocks
                
            rankings.append(sector_info)
            
        return {
            "rankings": rankings,
            "period": f"{start_date} to {latest}",
            "count": len(rankings)
        }
    except Exception as e:
        return {"error": str(e)}


def get_weekly_sector_rankings(params: Dict[str, Any] = None) -> Dict[str, Any]:
    """Return weekly sector rankings and returns (%) for each of the last 4 weeks."""
    from services.sector_analytics import compute_weekly_sector_rankings_last_month
    import pandas as pd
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
                ret_val = data["return_matrix"].loc[sec, w] if not data["return_matrix"].empty and sec in data["return_matrix"].index and w in data["return_matrix"].columns else None
                sec_info[w] = {
                    "rank": int(rank_val) if pd.notna(rank_val) else None,
                    "weekly_return_pct": float(ret_val) if pd.notna(ret_val) else None
                }
            results.append(sec_info)
            
        return {
            "weeks": weeks,
            "sectors_count": len(results),
            "weekly_rankings": results
        }
    except Exception as e:
        return {"error": str(e)}


def get_monthly_sector_rankings(params: Dict[str, Any] = None) -> Dict[str, Any]:
    """Return monthly sector rankings and returns (%) for each of the last 3 months."""
    from services.sector_analytics import compute_monthly_sector_rankings_last_3_months
    import pandas as pd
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
                ret_val = data["return_matrix"].loc[sec, m] if not data["return_matrix"].empty and sec in data["return_matrix"].index and m in data["return_matrix"].columns else None
                sec_info[m] = {
                    "rank": int(rank_val) if pd.notna(rank_val) else None,
                    "monthly_return_pct": float(ret_val) if pd.notna(ret_val) else None
                }
            results.append(sec_info)
            
        return {
            "months": months,
            "sectors_count": len(results),
            "monthly_rankings": results
        }
    except Exception as e:
        return {"error": str(e)}

def get_latest_calibration(params: Dict[str, Any] = None) -> Dict[str, Any]:
    from app.api.routers.calibration import get_latest_calibration as get_cal
    try:
        resp = get_cal()
        return resp.model_dump()
    except Exception as e:
        return {"error": f"{type(e).__name__}: {str(e)}"}

def add_portfolio(params: Dict[str, Any] = None) -> Dict[str, Any]:
    params = params or {}
    from services.user_portfolios import save_user_portfolio
    try:
        name = params.get("portfolio_name")
        query = params.get("query", "")
        import re
        if not name and query:
            name_match = re.search(r"(?i)(?:named|called|as)\s+['\"]?([a-zA-Z0-9_ ]+)['\"]?", query)
            if name_match: name = name_match.group(1).strip()
            if not name: name = "New Portfolio"
        
        symbols = params.get("symbols", [])
        if not symbols and query:
            sym_match = re.search(r"(?i)with\s+(?:stocks?\s+)?([a-zA-Z0-9,\s&.]+)", query)
            if sym_match:
                s_str = sym_match.group(1).strip()
                words = [s.strip() for s in s_str.replace(' and ', ',').split(',') if s.strip()]
                # normalize symbols
                for w in words:
                    if not w.upper().endswith('.NS'): w += '.NS'
                    symbols.append(w.upper())
            if not symbols:
                from app.assistant.intent_router import IntentRouter
                s1 = IntentRouter.extract_symbol(query)
                if s1 != "UNKNOWN": symbols = [s1]
            
        defn = {
            "name": name,
            "symbols": symbols,
            "strategy": "equal_weight",
            "regime_mode": "volatility_targeting",
            "top_n": len(symbols) if symbols else 10
        }
        # Save globally for backward compatibility / tests
        pid = save_user_portfolio(defn, user_id=None)
        return {"success": True, "portfolio_id": pid, "portfolio_name": name, "symbols": symbols}
    except Exception as e:
        return {"error": str(e)}

def delete_portfolio(params: Dict[str, Any] = None) -> Dict[str, Any]:
    params = params or {}
    from services.user_portfolios import delete_user_portfolio_by_name
    try:
        name = params.get("portfolio_name")
        query = params.get("query", "")
        import re
        if not name and query:
            name_match = re.search(r"(?i)(?:delete|remove)\s+['\"]?([a-zA-Z0-9_ ]+)['\"]?\s*(?:portfolio)?", query)
            if name_match:
                name = name_match.group(1).strip()
                if name.lower() == "portfolio": name = ""
        
        if not name:
            return {"error": "Portfolio name not found in request."}
            
        rows = delete_user_portfolio_by_name(name, user_id=None)
        if rows > 0:
            return {"success": True, "message": f"Portfolio '{name}' deleted."}
            
        # Try fallback to user 1
        rows = delete_user_portfolio_by_name(name, user_id=1)
        if rows > 0:
            return {"success": True, "message": f"Portfolio '{name}' deleted."}
            
        return {"error": f"Portfolio '{name}' not found."}
    except Exception as e:
        return {"error": str(e)}

def rebalance_portfolio(params: Dict[str, Any] = None) -> Dict[str, Any]:
    params = params or {}
    from services.user_portfolios import load_user_portfolios, refresh_portfolio_allocation
    try:
        name = params.get("portfolio_name")
        query = params.get("query", "")
        import re
        if not name and query:
            name_match = re.search(r"(?i)(?:rebalance|update|refresh)\s+['\"]?([a-zA-Z0-9_ ]+)['\"]?\s*(?:portfolio)?", query)
            if name_match:
                name = name_match.group(1).strip()
                if name.lower() == "portfolio": name = ""
        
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
             # exact fallback without lower matching
             for p in portfolios:
                 if p["name"] == name: target = p
                 
        if not target:
            return {"error": f"Portfolio '{name}' not found."}
            
        result = refresh_portfolio_allocation(target)
        if result.get("error"):
            return {"error": result["error"]}
        return {
            "success": True, 
            "portfolio_name": target["name"], 
            "inserted": result.get("inserted"), 
            "date": str(result.get("date"))
        }
    except Exception as e:
        return {"error": str(e)}

def get_options_prediction(params: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Computes Call/Put predictions for NSE 50 and NSE Midcap using hardcoded
    model parameters from the 100-day tail analysis.
    
    If within the valid pre-market window (7:00-9:15 AM IST), fetches live
    global cue data. Otherwise, returns the latest prediction from the
    persisted daily_predictions.csv.
    """
    import os
    import re
    import xml.etree.ElementTree as ET
    import pandas as pd
    import yfinance as yf
    import requests
    from datetime import datetime, timedelta, timezone
    
    vix_t1 = None

    # Hardcoded model parameters (from 100-day tail analysis)
    NSE50_PARAMS = {
        "NASDAQ Overnight": {"neg_range": (-0.0201, 0.0171), "call_coeff": 0.2500, "put_coeff": 0.1500},
        "US Bond Yields": {"neg_range": (-0.0251, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1000},
        "Crude Oil Price": {"neg_range": (-0.1024, 0.1156), "call_coeff": 0.1500, "put_coeff": 0.0500},
        "Hang Seng Overnight": {"neg_range": (-0.0197, 0.0132), "call_coeff": 0.4500, "put_coeff": 0.1500},
        "Iran War Sentiment": {"neg_range": (-1.0000, 2.0000), "call_coeff": 0.0000, "put_coeff": 0.2500},
        "FII Net Daily Change": {"neg_range": (-2743.76, 6478.17), "call_coeff": 0.0500, "put_coeff": 0.2500},
        "Regime Change": {"neg_range": (-0.0233, 0.0221), "call_coeff": 0.1000, "put_coeff": 0.0500},
    }
    MIDCAP_PARAMS = {
        "NASDAQ Overnight": {"neg_range": (-0.0201, 0.0218), "call_coeff": 0.2000, "put_coeff": 0.1500},
        "US Bond Yields": {"neg_range": (-0.0251, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1000},
        "Crude Oil Price": {"neg_range": (-0.0784, 0.1156), "call_coeff": 0.1800, "put_coeff": 0.2000},
        "Hang Seng Overnight": {"neg_range": (-0.0100, 0.0146), "call_coeff": 0.3700, "put_coeff": 0.5000},
        "Prev Close Change": {"neg_range": (-0.0326, 0.0172), "call_coeff": 0.1500, "put_coeff": 0.0000},
        "Regime Change": {"neg_range": (-0.0233, 0.0221), "call_coeff": 0.1000, "put_coeff": 0.0500},
    }
    BANKNIFTY_PARAMS = {
        "NASDAQ Overnight": {"neg_range": (-0.0151, 0.0171), "call_coeff": 0.2000, "put_coeff": 0.3500},
        "US Bond Yields": {"neg_range": (-0.0215, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1200},
        "Crude Oil Price": {"neg_range": (-0.1024, 0.1156), "call_coeff": 0.1200, "put_coeff": 0.0400},
        "Hang Seng Overnight": {"neg_range": (-0.0197, 0.0087), "call_coeff": 0.5000, "put_coeff": 0.1400},
        "FII Net Daily Change": {"neg_range": (-2213.32, 6478.17), "call_coeff": 0.0800, "put_coeff": 0.3000},
        "Regime Change": {"neg_range": (-0.0233, 0.0221), "call_coeff": 0.1000, "put_coeff": 0.0500},
    }
    SENSEX_PARAMS = {
        "NASDAQ Overnight": {"neg_range": (-0.0159, 0.0280), "call_coeff": 0.1111, "put_coeff": 0.3636},
        "US Bond Yields": {"neg_range": (-0.0132, 0.0166), "call_coeff": 0.0000, "put_coeff": 0.5000},
        "Crude Oil Price": {"neg_range": (-0.0722, 0.1532), "call_coeff": 0.1111, "put_coeff": 0.0909},
        "Hang Seng Overnight": {"neg_range": (-0.0197, 0.0132), "call_coeff": 0.7778, "put_coeff": 0.0455},
        "Prev Close Change": {"neg_range": (-0.0326, 0.0395), "call_coeff": 0.0000, "put_coeff": 0.0000},
        "FII Net Daily Change": {"neg_range": (-6795.7600, 10883.4800), "call_coeff": 0.0000, "put_coeff": 0.0000},
        "Iran War Sentiment": {"neg_range": (-1.0, 1.0), "call_coeff": 0.0000, "put_coeff": 0.0000},
    }

    def _compute_score(x, a, b, is_call=True):
        m = (a + b) / 2
        if is_call:
            return max(0.0, min(1.0, (x - m) / (b - m))) if b != m else 0.0
        else:
            return max(0.0, min(1.0, (m - x) / (m - a))) if m != a else 0.0

    def _flatten_yf(df):
        if df is None or df.empty:
            return df
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.columns = [str(c).title() for c in df.columns]
        return df

    def _recent_closes(df, count=2, max_date=None):
        if df is None or df.empty:
            return []
        df = _flatten_yf(df)
        col = 'Adj Close' if 'Adj Close' in df.columns else 'Close'
        closes = df[col].dropna()
        if max_date:
            closes = closes[closes.index.map(lambda d: d.date().isoformat() < max_date)]
        closes = closes.tail(count)
        return [(d.date().isoformat(), v) for d, v in zip(closes.index, closes.values)]


    def _hsi_gap(df):
        if df is None or df.empty:
            return None, None, None
        df = _flatten_yf(df)
        df = df.sort_index()
        if len(df) < 2:
            return None, None, None
        latest = df.iloc[-1]
        prev = df.iloc[-2]
        return latest.get('Open'), (prev.get('Close') or prev.get('Adj Close')), df.index[-1].date().isoformat()

    def _iran_sentiment(dates):
        url = "https://news.google.com/rss/search?q=Iran+war+OR+Iran+Israel+OR+Iran+conflict&hl=en-IN&gl=IN&ceid=IN:en"
        peace_words = ["peace", "ceasefire", "truce", "diplomatic", "de-escalat", "negotiation", "dialog", "calm", "agreements", "deal"]
        violence_words = ["strike", "attack", "missile", "drone", "war", "violence", "conflict", "clash", "retaliat", "death", "casualties", "dead", "bomb", "blast", "fire", "threat", "escalat", "military", "tension", "fight"]
        sent = {dt: {"score": 1.0, "count": 0, "peace": 0, "violence": 0} for dt in dates}
        try:
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                root = ET.fromstring(r.text)
                for item in root.findall('.//item'):
                    te = item.find('title')
                    pe = item.find('pubDate')
                    if te is None or pe is None:
                        continue
                    dm = re.search(r'\d{1,2}\s+[A-Za-z]{3}\s+\d{4}', pe.text)
                    if dm:
                        dt_iso = datetime.strptime(dm.group(0), "%d %b %Y").date().isoformat()
                        if dt_iso in sent:
                            tl = te.text.lower()
                            if any(w in tl for w in peace_words): sent[dt_iso]["peace"] += 1
                            if any(w in tl for w in violence_words): sent[dt_iso]["violence"] += 1
                            sent[dt_iso]["count"] += 1
        except Exception:
            pass
        for dt, d in sent.items():
            total = d["peace"] + d["violence"]
            d["score"] = round((d["peace"] - d["violence"]) / total, 2) if total > 0 else 1.0
        return sent

    def _get_fii_dii_data():
        url = "https://www.niftytrader.in/fii-dii-activity/"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        }
        try:
            import json
            r = requests.get(url, headers=headers, timeout=15)
            print("DEBUG: Scraper HTTP status =", r.status_code)
            if r.status_code == 200:
                from bs4 import BeautifulSoup
                soup = BeautifulSoup(r.text, 'html.parser')
                next_data_script = soup.find('script', id='__NEXT_DATA__')
                print("DEBUG: next_data_script found =", next_data_script is not None)
                if next_data_script:
                    data = json.loads(next_data_script.string)
                    print("DEBUG: data props keys =", list(data.get("props", {}).keys()))
                    print("DEBUG: data pageProps keys =", list(data.get("props", {}).get("pageProps", {}).keys()))
                    try:
                        fii_dii_list = data["props"]["pageProps"]["series"]
                        if fii_dii_list and isinstance(fii_dii_list, list):
                            records = {}
                            for item in fii_dii_list:
                                dt = item.get("created_at")
                                if dt:
                                    date_str = dt[:10]
                                    records[date_str] = {
                                        "fii_net": item.get("fii_net_value", 0.0),
                                        "dii_net": item.get("dii_net_value", 0.0)
                                    }
                            return records
                    except KeyError:
                        pass
                    try:
                        fii_dii_list = data["props"]["pageProps"]["initialChartData"]["data"]["fii_dii_data"]
                        records = {}
                        for item in fii_dii_list:
                            dt = item.get("created_at")
                            if dt:
                                date_str = dt[:10]
                                records[date_str] = {
                                    "fii_net": item.get("fii_net_value", 0.0),
                                    "dii_net": item.get("dii_net_value", 0.0)
                                }
                        return records
                    except KeyError:
                        try:
                            indices_data = data["props"]["pageProps"]["initialDatesData"]["data"]["indices_data"]
                            records = {}
                            for item in indices_data:
                                dt = item.get("created_at")
                                if dt:
                                    date_str = dt[:10]
                                    records[date_str] = {
                                        "fii_net": item.get("fii_net_value", 0.0),
                                        "dii_net": item.get("dii_net_value", 0.0)
                                    }
                            return records
                        except Exception:
                            pass
        except Exception as e:
            print("DEBUG Scraper Exception:", e)
        return {}

    # Check time window
    IST = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(IST)
    hour_min = now_ist.hour * 60 + now_ist.minute
    in_window = 420 <= hour_min <= 555 and now_ist.weekday() < 5  # 7:00-9:15 AM on weekdays
    if os.environ.get("MOCK_IN_WINDOW") == "True":
        in_window = True
    is_weekday = now_ist.weekday() < 5
    today_iso = now_ist.date().isoformat()

    # Determine if this is a delayed same-day calculation (Rule 2)
    # (Checking after 9:15 AM on a weekday, and no prediction has been saved yet)
    is_delayed_today_calc = (is_weekday and hour_min > 555)

    # Try to load CSV data
    csv_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "daily_predictions.csv")
    csv_today_pred = None
    csv_future_pred = None
    csv_data = None
    
    def _parse_csv_row(csv_row):
        try:
            from services.confidence_classifier import classify_empirical_confidence
            call_p = float(csv_row.get("NSE50_CallPred", 0))
            put_p = float(csv_row.get("NSE50_PutPred", 0))
            mid_call = float(csv_row.get("Midcap_CallPred", 0))
            mid_put = float(csv_row.get("Midcap_PutPred", 0))
            bnk_call = float(csv_row.get("Banknifty_CallPred", 0))
            bnk_put = float(csv_row.get("Banknifty_PutPred", 0))
            return {
                "source": "cached",
                "note": "Showing locked prediction loaded from local CSV cache.",
                "current_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "predicted_date": str(csv_row.get("Date")),
                "india_market_closed": bool(csv_row.get("India_Market_Closed", False)),
                "us_market_closed": bool(csv_row.get("US_Market_Closed", False)),
                "hk_market_closed": bool(csv_row.get("HK_Market_Closed", False)),
                "factors": {
                    "NASDAQ Overnight": {"change": float(csv_row.get("NASDAQ_Change", 0))},
                    "Brent Crude Oil": {"change": float(csv_row.get("CrudeOil_Change", 0))},
                    "Hang Seng Overnight": {"change": float(csv_row.get("HangSeng_Change", 0))},
                    "US Bond Yields": {"change": float(csv_row.get("USBondYield_Change", 0))},
                    "Iran War Sentiment": {"change": float(csv_row.get("IranSentiment_Change", 0))},
                    "Prev Close Change": {"change": float(csv_row.get("NSE50_PrevCloseChange", 0))},
                    "FII Net Daily Change": {"change": float(csv_row.get("FII_Net_Change", 0))},
                    "Regime Change": {"change": float(csv_row.get("RegimeChange_Change", 0))},
                },
                "nse50": {
                    "call_pred": round(call_p, 4),
                    "put_pred": round(put_p, 4),
                    "signal": csv_row.get("NSE50_Signal", "N/A"),
                    "confidence": classify_empirical_confidence("Nifty 50", csv_row.get("NSE50_Signal", "CALL"), call_p - put_p)[0],
                },
                "midcap": {
                    "call_pred": round(mid_call, 4),
                    "put_pred": round(mid_put, 4),
                    "signal": csv_row.get("Midcap_Signal", "N/A"),
                    "confidence": classify_empirical_confidence("Nifty Midcap 50", csv_row.get("Midcap_Signal", "CALL"), mid_call - mid_put)[0],
                },
                "banknifty": {
                    "call_pred": round(bnk_call, 4),
                    "put_pred": round(bnk_put, 4),
                    "signal": csv_row.get("Banknifty_Signal", "N/A"),
                    "confidence": classify_empirical_confidence("Bank Nifty", csv_row.get("Banknifty_Signal", "CALL"), bnk_call - bnk_put)[0],
                },
            }
        except Exception:
            return None

    # Helper to check DB for a specific date
    def _check_db_for_date(target_date):
        try:
            with get_db_context() as db:
                stmt = select(OptionsPrediction).where(OptionsPrediction.predicted_date == target_date)
                row = db.execute(stmt).scalar_one_or_none()
                if row:
                    facs = json.loads(row.factors_json)
                    return {
                        "source": "cached",
                        "note": f"Showing locked prediction computed for today's session ({target_date.isoformat()}).",
                        "current_ist": row.current_ist,
                        "predicted_date": row.predicted_date.isoformat(),
                        "india_market_closed": facs.get("india_market_closed", False),
                        "us_market_closed": facs.get("us_market_closed", False),
                        "hk_market_closed": facs.get("hk_market_closed", False),
                        "factors": facs,
                        "nse50": json.loads(row.nse50_json),
                        "midcap": json.loads(row.midcap_json),
                        "banknifty": json.loads(row.banknifty_json) if row.banknifty_json else {},
                        "sensex": json.loads(row.sensex_json) if getattr(row, "sensex_json", None) else {}
                    }
                
                # Dual-layer fallback: Check OptionsTraderState active_state predictions
                from app.models import OptionsTraderState
                stmt_state = select(OptionsTraderState.state_json).where(OptionsTraderState.key == "active_state")
                state_res = db.execute(stmt_state).scalar()
                if state_res:
                    state_data = json.loads(state_res)
                    t_str = target_date.isoformat()
                    t_pred = state_data.get("predictions", {}).get(t_str)
                    if t_pred:
                        def map_item(p_data):
                            sig = p_data.get("signal")
                            sig_db = "UNDECIDED"
                            if sig == "CALL":
                                sig_db = "CALL (UP)"
                            elif sig == "PUT":
                                sig_db = "PUT (DOWN)"
                            return {
                                "call_pred": float(p_data.get("call_score", 0.0)),
                                "put_pred": float(p_data.get("put_score", 0.0)),
                                "signal": sig_db,
                                "confidence": p_data.get("confidence", "LOW"),
                                "margin": abs(float(p_data.get("call_score", 0.0)) - float(p_data.get("put_score", 0.0)))
                            }
                        return {
                            "source": "cached",
                            "note": f"Showing locked prediction from active trading state for {t_str}.",
                            "current_ist": datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
                            "predicted_date": t_str,
                            "india_market_closed": False,
                            "us_market_closed": False,
                            "hk_market_closed": False,
                            "factors": {},
                            "nse50": map_item(t_pred.get("Nifty 50", {})),
                            "midcap": map_item(t_pred.get("NSE Midcap", {})),
                            "banknifty": map_item(t_pred.get("Bank Nifty", {})),
                            "sensex": map_item(t_pred.get("SENSEX", {}))
                        }
        except Exception:
            pass
        return None

    # Helper to check CSV for a specific date
    def _check_csv_for_date(target_date_str):
        if os.path.exists(csv_path):
            try:
                df_csv = pd.read_csv(csv_path)
                if not df_csv.empty:
                    df_csv["Date"] = df_csv["Date"].astype(str)
                    df_today = df_csv[df_csv["Date"] == target_date_str]
                    if not df_today.empty:
                        parsed = _parse_csv_row(df_today.iloc[-1].to_dict())
                        if parsed:
                            parsed["note"] = f"Showing locked prediction loaded from local CSV cache for {target_date_str}."
                            return parsed
            except Exception:
                pass
        return None

    # ── CACHING PRIORITY & RETRIEVAL LOGIC ──
    cached_entry = None
    is_weekend = now_ist.weekday() >= 5
    friday_iso = None
    is_web = os.getenv("ENVIRONMENT") == "web"

    if is_web:
        # Web environment: always load from cache to prevent yfinance multi-threading segfaults (Signal 11) and timeouts.
        if is_weekend:
            friday_offset = 1 if now_ist.weekday() == 5 else 2
            friday_date = (now_ist - timedelta(days=friday_offset)).date()
            friday_iso = friday_date.isoformat()
            cached_entry = _check_db_for_date(friday_date) or _check_csv_for_date(friday_iso)
            if cached_entry:
                cached_entry["note"] = f"Showing locked prediction loaded from cache for Friday's session ({friday_iso})."
        else:
            limit_date = now_ist.date()
            # Try loading exact today's prediction or latest available prediction up to today
            cached_entry = _check_db_for_date(limit_date) or _check_csv_for_date(today_iso)
            if not cached_entry:
                try:
                    from sqlalchemy import desc
                    with get_db_context() as db:
                        stmt = select(OptionsPrediction).where(OptionsPrediction.predicted_date <= limit_date).order_by(desc(OptionsPrediction.predicted_date)).limit(1)
                        row = db.execute(stmt).scalar_one_or_none()
                        if row:
                            facs = json.loads(row.factors_json)
                            cached_entry = {
                                "source": "cached",
                                "note": f"Showing latest prediction for {row.predicted_date.isoformat()} (Cloud Cache).",
                                "current_ist": row.current_ist,
                                "predicted_date": row.predicted_date.isoformat(),
                                "india_market_closed": facs.get("india_market_closed", False),
                                "us_market_closed": facs.get("us_market_closed", False),
                                "hk_market_closed": facs.get("hk_market_closed", False),
                                "factors": facs,
                                "nse50": json.loads(row.nse50_json),
                                "midcap": json.loads(row.midcap_json),
                                "banknifty": json.loads(row.banknifty_json) if row.banknifty_json else {},
                                "sensex": json.loads(row.sensex_json) if getattr(row, "sensex_json", None) else {}
                            }
                except Exception:
                    pass
    elif is_weekend:
        friday_offset = 1 if now_ist.weekday() == 5 else 2
        friday_date = (now_ist - timedelta(days=friday_offset)).date()
        friday_iso = friday_date.isoformat()
        cached_entry = _check_db_for_date(friday_date) or _check_csv_for_date(friday_iso)
        if cached_entry:
            cached_entry["note"] = f"Showing locked prediction loaded from cache for Friday's session ({friday_iso})."
    elif in_window:
        # Rule 1: Always recalculate within pre-market window. No cache lookup.
        pass
    else:
        # Outside pre-market window
        if is_delayed_today_calc:
            # Rule 3: Checks after pre-market window. If already computed, return cached entry.
            cached_entry = _check_db_for_date(now_ist.date()) or _check_csv_for_date(today_iso)
        else:
            # Before 7:00 AM weekday: limit date is yesterday; otherwise today.
            # We want the latest available prediction up to this limit date.
            if is_weekday and hour_min < 420:
                limit_date = (now_ist - timedelta(days=1)).date()
            else:
                limit_date = now_ist.date()

            try:
                from sqlalchemy import desc
                with get_db_context() as db:
                    stmt = select(OptionsPrediction).where(OptionsPrediction.predicted_date <= limit_date).order_by(desc(OptionsPrediction.predicted_date)).limit(1)
                    row = db.execute(stmt).scalar_one_or_none()
                    if row:
                        facs = json.loads(row.factors_json)
                        cached_entry = {
                            "source": "cached",
                            "note": f"Showing locked prediction for {row.predicted_date.isoformat()}.",
                            "current_ist": row.current_ist,
                            "predicted_date": row.predicted_date.isoformat(),
                            "india_market_closed": facs.get("india_market_closed", False),
                            "us_market_closed": facs.get("us_market_closed", False),
                            "hk_market_closed": facs.get("hk_market_closed", False),
                            "factors": facs,
                            "nse50": json.loads(row.nse50_json),
                            "midcap": json.loads(row.midcap_json),
                            "banknifty": json.loads(row.banknifty_json) if row.banknifty_json else {},
                            "sensex": json.loads(row.sensex_json) if getattr(row, "sensex_json", None) else {}
                        }
            except Exception:
                pass

            if not cached_entry and os.path.exists(csv_path):
                try:
                    df_csv = pd.read_csv(csv_path)
                    if not df_csv.empty:
                        df_csv["Date"] = df_csv["Date"].astype(str)
                        df_filtered = df_csv[df_csv["Date"] <= limit_date.isoformat()].sort_values(by="Date", ascending=False)
                        if not df_filtered.empty:
                            cached_entry = _parse_csv_row(df_filtered.iloc[0].to_dict())
                except Exception:
                    pass

    def _sanitize_cached_entry(entry):
        if not entry or not isinstance(entry, dict):
            return entry
        from services.confidence_classifier import classify_empirical_confidence
        
        index_map = [
            ("nse50", "Nifty 50"),
            ("midcap", "Nifty Midcap 50"),
            ("banknifty", "Bank Nifty"),
            ("sensex", "SENSEX")
        ]
        
        for key, idx_name in index_map:
            d = entry.get(key)
            if isinstance(d, dict) and "call_pred" in d and "put_pred" in d:
                c_score = float(d.get("call_pred", 0.0))
                p_score = float(d.get("put_pred", 0.0))
                diff = c_score - p_score
                sig = str(d.get("signal", ""))
                raw_sig = "CALL" if "CALL" in sig else ("PUT" if "PUT" in sig else "UNDECIDED")
                conf_raw, low_no_trade = classify_empirical_confidence(idx_name, raw_sig, diff)
                if low_no_trade or d.get("confidence") == "NO TRADE":
                    d["confidence"] = "NO TRADE"
                else:
                    d["confidence"] = conf_raw
        return entry

    if cached_entry:
        return _sanitize_cached_entry(cached_entry)

    # ── LIVE PREDICTION (within valid window, or Rule 2 delayed calculation) ──
    try:
        today_dt = now_ist
        today_iso = today_dt.date().isoformat()

        # Determine predicted_date
        predicted_date = today_iso
        if is_weekend:
            predicted_date = friday_iso
        elif is_delayed_today_calc:
            predicted_date = today_iso
        else:
            # Check ^NSEI sessions to see if we should shift target date (e.g. on weekends or after hours)
            nse_temp = yf.download("^NSEI", start=(today_dt - timedelta(days=10)).date().isoformat(),
                                   end=(today_dt + timedelta(days=1)).date().isoformat(), progress=False, threads=False)
            if not nse_temp.empty:
                nse_closes_temp = _recent_closes(nse_temp, count=2)
                if len(nse_closes_temp) >= 1:
                    t_minus_1_temp = nse_closes_temp[-1][0]
                    if today_iso == t_minus_1_temp:
                        if today_dt.weekday() == 4:  # Friday
                            predicted_date = (today_dt + timedelta(days=3)).date().isoformat()
                        elif today_dt.weekday() == 5:  # Saturday
                            predicted_date = (today_dt + timedelta(days=2)).date().isoformat()
                        elif today_dt.weekday() == 6:  # Sunday
                            predicted_date = (today_dt + timedelta(days=1)).date().isoformat()
                        else:
                            predicted_date = (today_dt + timedelta(days=1)).date().isoformat()

        # Set strict yfinance fetch boundaries matching 9:15 AM pre-market snapshot
        # For NASDAQ overnight cues, Bond Yields, Brent Crude, and NSE baseline closes:
        # download up to predicted_date (exclusive), which retrieves all data settled before today's bell.
        global_end = predicted_date
        
        # For Hang Seng morning gap, HSI opens at 7:00 AM IST on predicted_date.
        # So we download HSI up to predicted_date + 1 day (exclusive) to capture today's opening tick.
        hsi_end = (datetime.strptime(predicted_date, "%Y-%m-%d") + timedelta(days=1)).date().isoformat()

        # Fetch NSE sessions
        nse_hist = yf.download("^NSEI", start=(datetime.strptime(predicted_date, "%Y-%m-%d") - timedelta(days=15)).date().isoformat(),
                               end=global_end, progress=False, threads=False)
        if nse_hist.empty:
            return {"error": "Cannot fetch NSE index data from Yahoo Finance."}

        nse_closes = _recent_closes(nse_hist, count=3)
        if len(nse_closes) < 3:
            return {"error": "Insufficient NSE trading sessions found."}

        t_minus_1_dt, t_minus_1_cl = nse_closes[-1]
        t_minus_2_dt, t_minus_2_cl = nse_closes[-2]

        prev_close_change = (t_minus_1_cl - t_minus_2_cl) / t_minus_2_cl

        # Midcap prev close change
        midcap_hist = yf.download("^NSEMDCP50", start=(datetime.strptime(t_minus_2_dt, "%Y-%m-%d") - timedelta(days=2)).date().isoformat(),
                                   end=(datetime.strptime(t_minus_1_dt, "%Y-%m-%d") + timedelta(days=1)).date().isoformat(), progress=False, threads=False)
        midcap_closes = _recent_closes(midcap_hist, count=2)
        mid_prev_change = prev_close_change
        if len(midcap_closes) >= 2:
            mid_prev_change = (midcap_closes[-1][1] - midcap_closes[-2][1]) / midcap_closes[-2][1]

        # Bank Nifty prev close data
        banknifty_hist = yf.download("^NSEBANK", start=(datetime.strptime(t_minus_2_dt, "%Y-%m-%d") - timedelta(days=2)).date().isoformat(),
                                     end=(datetime.strptime(t_minus_1_dt, "%Y-%m-%d") + timedelta(days=1)).date().isoformat(), progress=False, threads=False)
        banknifty_closes = _recent_closes(banknifty_hist, count=2)
        bnk_prev_change = prev_close_change
        bnk_prev_cl = 0.0
        bnk_prev2_cl = 0.0
        if len(banknifty_closes) >= 2:
            bnk_prev_change = (banknifty_closes[-1][1] - banknifty_closes[-2][1]) / banknifty_closes[-2][1]
            bnk_prev_cl = banknifty_closes[-1][1]
            bnk_prev2_cl = banknifty_closes[-2][1]

        # Global tickers
        tickers = {"NASDAQ": "^IXIC", "US Bond Yields": "^TNX", "Crude Oil": "BZ=F", "Hang Seng": "^HSI", "India VIX": "^INDIAVIX", "SENSEX": "^BSESN"}
        gd = {}
        for name, ticker in tickers.items():
            end_date = hsi_end if name == "Hang Seng" else global_end
            gd[name] = yf.download(ticker, start=(datetime.strptime(predicted_date, "%Y-%m-%d") - timedelta(days=10)).date().isoformat(),
                                    end=end_date, progress=False, threads=False)

        # Expected previous weekday to verify holiday closures (Rule 4)
        pred_date_obj = datetime.strptime(predicted_date, "%Y-%m-%d")
        if pred_date_obj.weekday() == 0:  # Monday
            expected_prev_date = (pred_date_obj - timedelta(days=3)).date().isoformat()  # Friday
        else:
            expected_prev_date = (pred_date_obj - timedelta(days=1)).date().isoformat()  # Previous day

        # 2026 Trading Holidays
        NSE_HOLIDAYS_2026 = {
            "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
            "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14",
            "2026-10-02", "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25"
        }
        HSI_HOLIDAYS_2026 = {
            "2026-01-01", "2026-02-17", "2026-02-18", "2026-02-19", "2026-04-03",
            "2026-04-06", "2026-04-07", "2026-05-01", "2026-05-25", "2026-06-19",
            "2026-07-01", "2026-10-01", "2026-10-19", "2026-12-25"
        }
        US_HOLIDAYS_2026 = {
            "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
            "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25"
        }

        def _is_market_closed(df, prev_date_str, market_name=None):
            try:
                dt_obj = datetime.strptime(prev_date_str, "%Y-%m-%d")
                if dt_obj.weekday() >= 5:  # Saturday or Sunday
                    return True
            except Exception:
                pass

            # If data is in the df, it was open
            if df is not None and not df.empty:
                df = _flatten_yf(df)
                dates = [d.date().isoformat() for d in df.index]
                if prev_date_str in dates:
                    return False

            # Check holiday lists
            if market_name == "NSE" and prev_date_str in NSE_HOLIDAYS_2026:
                return True
            elif market_name == "Hang Seng" and prev_date_str in HSI_HOLIDAYS_2026:
                return True
            elif market_name == "NASDAQ" and prev_date_str in US_HOLIDAYS_2026:
                return True

            # Fallback check of reliable individual stock to bypass yfinance API index lags
            fallback_ticker = None
            if market_name == "NSE":
                fallback_ticker = "RELIANCE.NS"
            elif market_name == "Hang Seng":
                fallback_ticker = "0700.HK"
            elif market_name == "NASDAQ":
                fallback_ticker = "AAPL"

            if fallback_ticker:
                try:
                    start_val = (datetime.strptime(prev_date_str, "%Y-%m-%d") - timedelta(days=3)).date().isoformat()
                    end_val = (datetime.strptime(prev_date_str, "%Y-%m-%d") + timedelta(days=2)).date().isoformat()
                    fallback_df = yf.download(fallback_ticker, start=start_val, end=end_val, progress=False, threads=False)
                    if fallback_df is not None and not fallback_df.empty:
                        fallback_df = _flatten_yf(fallback_df)
                        fallback_dates = [d.date().isoformat() for d in fallback_df.index]
                        if prev_date_str in fallback_dates:
                            return False
                except Exception:
                    pass

            return True

        # Rule 4: Holiday Warnings Detection
        india_market_closed = _is_market_closed(nse_hist, expected_prev_date, "NSE")
        us_market_closed = _is_market_closed(gd["NASDAQ"], expected_prev_date, "NASDAQ")
        hk_market_closed = _is_market_closed(gd["Hang Seng"], expected_prev_date, "Hang Seng")

        # NASDAQ
        nc = _recent_closes(gd["NASDAQ"], 2, predicted_date)
        nas_shift = (nc[-1][1] - nc[-2][1]) / nc[-2][1] if len(nc) >= 2 else 0.0

        # Yields (inverted)
        yc = _recent_closes(gd["US Bond Yields"], 2, predicted_date)
        yld_shift = (yc[-2][1] - yc[-1][1]) / yc[-1][1] if len(yc) >= 2 else 0.0

        # Crude (inverted, Brent)
        oc = _recent_closes(gd["Crude Oil"], 2, predicted_date)
        oil_shift = (oc[-2][1] - oc[-1][1]) / oc[-1][1] if len(oc) >= 2 else 0.0

        # Hang Seng gap
        h_op, h_prev_cl, h_dt = _hsi_gap(gd["Hang Seng"])
        hsi_shift = (h_op - h_prev_cl) / h_prev_cl if h_op and h_prev_cl else 0.0

        # India VIX
        vc = _recent_closes(gd["India VIX"], 1, predicted_date)
        vix_t1 = vc[-1][1] if len(vc) >= 1 else None
        vix_is_fresh = False
        if len(vc) >= 1:
            vix_dt1 = vc[-1][0]
            vix_is_fresh = (vix_dt1 == expected_prev_date) or india_market_closed

        # Iran sentiment
        sd = _iran_sentiment([t_minus_1_dt, predicted_date])
        s_t1 = sd.get(t_minus_1_dt, {}).get("score", 1.0)
        s_t = sd.get(predicted_date, {}).get("score", 1.0)
        sent_shift = s_t - s_t1

        # FII Net Daily Change
        fii_recs = _get_fii_dii_data()
        f_t1 = fii_recs.get(t_minus_1_dt, {}).get("fii_net", 0.0)
        f_t2 = fii_recs.get(t_minus_2_dt, {}).get("fii_net", 0.0)
        fii_shift = f_t1 - f_t2

        # Regime Change (Indian Consumer Sectors T-1)
        regime_change_shift = 0.0
        try:
            from services.sector_analytics import get_stocks_by_sector
            sec_map = get_stocks_by_sector()
            indian_cd_ids = []
            exclude_us = {"AMZN", "TSLA", "BKNG", "ABNB", "LULU", "ROST", "ORLY", "CPRT", "FAST", "EBAY", "PAYX", "SBUX", "MAR", "LCID", "RIVN"}
            for sec_name in ["Consumer Durables", "Consumer Services", "Consumer Staples", "Automobile and Auto Components"]:
                for item in sec_map.get(sec_name, []):
                    sym = str(item.get("symbol", ""))
                    if sym.endswith(".NS") or sym not in exclude_us:
                        indian_cd_ids.append(item["stock_id"])
            if indian_cd_ids:
                with get_db_context() as db:
                    stmt = select(Price.date, Price.stock_id, Price.close).where(Price.stock_id.in_(indian_cd_ids), Price.date < predicted_date).order_by(Price.date)
                    p_rows = db.execute(stmt).all()
                if p_rows:
                    pdf = pd.DataFrame(p_rows, columns=["date", "stock_id", "close"])
                    prices_w = pdf.pivot(index="date", columns="stock_id", values="close").sort_index()
                    s_rets = prices_w.pct_change()
                    sec_d = s_rets.mean(axis=1).dropna()
                    if not sec_d.empty:
                        regime_change_shift = float(sec_d.iloc[-1])
        except Exception:
            pass

        shifts = {
            "NASDAQ Overnight": nas_shift, "US Bond Yields": yld_shift,
            "Crude Oil Price": oil_shift, "Hang Seng Overnight": hsi_shift,
            "Iran War Sentiment": sent_shift, "Prev Close Change": prev_close_change,
            "FII Net Daily Change": fii_shift, "Regime Change": regime_change_shift,
        }

        # Track missing factors
        missing_factors = []
        if len(nc) < 2:
            missing_factors.append("NASDAQ Overnight")
        if len(yc) < 2:
            missing_factors.append("US Bond Yields")
        if len(oc) < 2:
            missing_factors.append("Crude Oil Price")
        if h_op is None or h_prev_cl is None:
            missing_factors.append("Hang Seng Overnight")
        if not fii_recs or t_minus_1_dt not in fii_recs or t_minus_2_dt not in fii_recs:
            missing_factors.append("FII Net Daily Change")
        if len(nse_closes) < 3:
            missing_factors.append("Prev Close Change")

        # Extract yesterday's High, Low, and Close for Nifty 50 (to calculate S1 and R1 pivot points)
        y_high, y_low, y_close = None, None, None
        try:
            nse_hist_flat = _flatten_yf(nse_hist)
            y_row = nse_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            y_high = float(y_row["High"])
            y_low = float(y_row["Low"])
            y_close = float(y_row["Close"])
        except Exception:
            pass

        # Try to download today's Open price for Nifty 50
        today_open = None
        if y_high is not None and y_low is not None and y_close is not None:
            try:
                today_df = yf.download("^NSEI", start=predicted_date, progress=False)
                if not today_df.empty:
                    today_df_flat = _flatten_yf(today_df)
                    target_dt = pd.to_datetime(predicted_date)
                    if target_dt in today_df_flat.index:
                        today_row = today_df_flat.loc[target_dt]
                        if pd.notna(today_row.get("Open")):
                            today_open = float(today_row["Open"])
            except Exception:
                pass

        # Calculate S1, R1, and multipliers
        call_mul, put_mul = 1.0, 1.0
        n50_pos = None
        if today_open is not None and y_high is not None and y_low is not None and y_close is not None:
            try:
                p_pivot = (y_high + y_low + y_close) / 3.0
                s1_support = (2.0 * p_pivot) - y_high
                r1_resistance = (2.0 * p_pivot) - y_low
                range_width = r1_resistance - s1_support
                if range_width > 0:
                    n50_pos = (today_open - s1_support) / range_width
                    pos_clamped = max(0.0, min(1.0, n50_pos))
                    call_mul = pos_clamped
                    put_mul = 1.0 - pos_clamped
            except Exception:
                pass

        # Extract Bank Nifty open and yesterday values to calculate relative position
        bnk_pos = None
        try:
            bnk_hist_flat = _flatten_yf(banknifty_hist)
            y_row = bnk_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            bnk_high = float(y_row["High"])
            bnk_low = float(y_row["Low"])
            bnk_close = float(y_row["Close"])
            
            p_pivot = (bnk_high + bnk_low + bnk_close) / 3.0
            bnk_s1 = (2.0 * p_pivot) - bnk_high
            bnk_r1 = (2.0 * p_pivot) - bnk_low
            bnk_range = bnk_r1 - bnk_s1
            
            bnk_open = None
            today_df = yf.download("^NSEBANK", start=predicted_date, progress=False)
            if not today_df.empty:
                today_df_flat = _flatten_yf(today_df)
                target_dt = pd.to_datetime(predicted_date)
                if target_dt in today_df_flat.index:
                    today_row = today_df_flat.loc[target_dt]
                    if pd.notna(today_row.get("Open")):
                        bnk_open = float(today_row["Open"])
            if bnk_open is not None and bnk_range > 0:
                bnk_pos = (bnk_open - bnk_s1) / bnk_range
        except Exception:
            pass

        # Extract Midcap open and yesterday values to calculate relative position
        mid_pos = None
        mid_open = None
        try:
            mid_hist_flat = _flatten_yf(midcap_hist)
            y_row = mid_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            mid_high = float(y_row["High"])
            mid_low = float(y_row["Low"])
            mid_close = float(y_row["Close"])
            
            p_pivot = (mid_high + mid_low + mid_close) / 3.0
            mid_s1 = (2.0 * p_pivot) - mid_high
            mid_r1 = (2.0 * p_pivot) - mid_low
            mid_range = mid_r1 - mid_s1
            
            mid_open = None
            today_df = yf.download("^NSEMDCP50", start=predicted_date, progress=False)
            if not today_df.empty:
                today_df_flat = _flatten_yf(today_df)
                target_dt = pd.to_datetime(predicted_date)
                if target_dt in today_df_flat.index:
                    today_row = today_df_flat.loc[target_dt]
                    if pd.notna(today_row.get("Open")):
                        mid_open = float(today_row["Open"])
            if mid_open is not None and mid_range > 0:
                mid_pos = (mid_open - mid_s1) / mid_range
        except Exception:
            pass

        # Extract SENSEX open and yesterday values to calculate relative position
        bsesn_pos = None
        bsesn_call_mul, bsesn_put_mul = 1.0, 1.0
        try:
            bsesn_hist_flat = _flatten_yf(gd["SENSEX"])
            y_row = bsesn_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            y_high = float(y_row["High"])
            y_low = float(y_row["Low"])
            y_close = float(y_row["Close"])
            
            p_pivot = (y_high + y_low + y_close) / 3.0
            s1_support = (2.0 * p_pivot) - y_high
            r1_resistance = (2.0 * p_pivot) - y_low
            range_width = r1_resistance - s1_support
            
            bsesn_open = None
            today_df = yf.download("^BSESN", start=predicted_date, progress=False, threads=False)
            if not today_df.empty:
                today_df_flat = _flatten_yf(today_df)
                target_dt = pd.to_datetime(predicted_date)
                if target_dt in today_df_flat.index:
                    today_row = today_df_flat.loc[target_dt]
                    if pd.notna(today_row.get("Open")):
                        bsesn_open = float(today_row["Open"])
            if bsesn_open is not None and range_width > 0:
                bsesn_pos = (bsesn_open - s1_support) / range_width
                pos_clamped = max(0.0, min(1.0, bsesn_pos))
                bsesn_call_mul = pos_clamped
                bsesn_put_mul = 1.0 - pos_clamped
        except Exception:
            pass

        # Compute NSE 50 predictions
        n50_call, n50_put = 0.0, 0.0
        n50_details = []
        for f, p in NSE50_PARAMS.items():
            x = shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            n50_call += cc
            n50_put += pc
            n50_details.append({"factor": f, "shift": round(x, 4), "call_score": round(cs, 4), "put_score": round(ps, 4), "call_contrib": round(cc, 4), "put_contrib": round(pc, 4)})

        # Apply S&R Pivot multipliers if today's Open price was available
        if call_mul != 1.0 or put_mul != 1.0:
            n50_call *= call_mul
            n50_put *= put_mul
            for item in n50_details:
                item["call_contrib"] = round(item["call_contrib"] * call_mul, 4)
                item["put_contrib"] = round(item["put_contrib"] * put_mul, 4)

        n50_missing = [f for f in NSE50_PARAMS.keys() if f in missing_factors]
        if n50_missing:
            n50_sig = "UNRELIABLE / SKIPPED"
        else:
            n50_sig = "CALL (UP)" if n50_call > n50_put else ("PUT (DOWN)" if n50_put > n50_call else "UNDECIDED")
        n50_margin = abs(n50_call - n50_put)


        # Compute Midcap predictions
        mid_shifts = shifts.copy()
        mid_shifts["Prev Close Change"] = mid_prev_change
        mid_call, mid_put = 0.0, 0.0
        mid_details = []
        for f, p in MIDCAP_PARAMS.items():
            x = mid_shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            mid_call += cc
            mid_put += pc
            mid_details.append({"factor": f, "shift": round(x, 4), "call_score": round(cs, 4), "put_score": round(ps, 4), "call_contrib": round(cc, 4), "put_contrib": round(pc, 4)})

        midcap_missing = [f for f in MIDCAP_PARAMS.keys() if f in missing_factors]
        if midcap_missing:
            mid_sig = "UNRELIABLE / SKIPPED"
        else:
            mid_sig = "CALL (UP)" if mid_call > mid_put else ("PUT (DOWN)" if mid_put > mid_call else "UNDECIDED")
        mid_margin = abs(mid_call - mid_put)

        # Compute Bank Nifty predictions
        banknifty_call, banknifty_put = 0.0, 0.0
        banknifty_details = []
        for f, p in BANKNIFTY_PARAMS.items():
            x = shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            banknifty_call += cc
            banknifty_put += pc
            banknifty_details.append({"factor": f, "shift": round(x, 4), "call_score": round(cs, 4), "put_score": round(ps, 4), "call_contrib": round(cc, 4), "put_contrib": round(pc, 4)})

        banknifty_missing = [f for f in BANKNIFTY_PARAMS.keys() if f in missing_factors]
        if banknifty_missing:
            banknifty_sig = "UNRELIABLE / SKIPPED"
        else:
            banknifty_sig = "CALL (UP)" if banknifty_call > banknifty_put else ("PUT (DOWN)" if banknifty_put > banknifty_call else "UNDECIDED")
        banknifty_margin = abs(banknifty_call - banknifty_put)

        # Compute SENSEX predictions
        sensex_shifts = shifts.copy()
        sensex_call, sensex_put = 0.0, 0.0
        sensex_details = []
        for f, p in SENSEX_PARAMS.items():
            x = sensex_shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            sensex_call += cc
            sensex_put += pc
            sensex_details.append({"factor": f, "shift": round(x, 4), "call_score": round(cs, 4), "put_score": round(ps, 4), "call_contrib": round(cc, 4), "put_contrib": round(pc, 4)})

        # Apply S&R Pivot multipliers if SENSEX Open price was available
        if bsesn_call_mul != 1.0 or bsesn_put_mul != 1.0:
            sensex_call *= bsesn_call_mul
            sensex_put *= bsesn_put_mul
            for item in sensex_details:
                item["call_contrib"] = round(item["call_contrib"] * bsesn_call_mul, 4)
                item["put_contrib"] = round(item["put_contrib"] * bsesn_put_mul, 4)

        sensex_missing = [f for f in SENSEX_PARAMS.keys() if f in missing_factors]
        if sensex_missing:
            sensex_sig = "UNRELIABLE / SKIPPED"
        else:
            sensex_sig = "CALL (UP)" if sensex_call > sensex_put else ("PUT (DOWN)" if sensex_put > sensex_call else "UNDECIDED")
        sensex_margin = abs(sensex_call - sensex_put)

        from services.confidence_classifier import classify_empirical_confidence

        # Extract raw signals
        n50_raw_sig = "CALL" if "CALL" in n50_sig else ("PUT" if "PUT" in n50_sig else "UNDECIDED")
        mid_raw_sig = "CALL" if "CALL" in mid_sig else ("PUT" if "PUT" in mid_sig else "UNDECIDED")
        bnk_raw_sig = "CALL" if "CALL" in banknifty_sig else ("PUT" if "PUT" in banknifty_sig else "UNDECIDED")
        snx_raw_sig = "CALL" if "CALL" in sensex_sig else ("PUT" if "PUT" in sensex_sig else "UNDECIDED")

        # Compute empirical confidence levels and NO TRADE flags
        n50_conf_raw, n50_low_no_trade = classify_empirical_confidence("Nifty 50", n50_raw_sig, n50_call - n50_put)
        mid_conf_raw, mid_low_no_trade = classify_empirical_confidence("Nifty Midcap 50", mid_raw_sig, mid_call - mid_put)
        bnk_conf_raw, bnk_low_no_trade = classify_empirical_confidence("Bank Nifty", bnk_raw_sig, banknifty_call - banknifty_put)
        snx_conf_raw, snx_low_no_trade = classify_empirical_confidence("SENSEX", snx_raw_sig, sensex_call - sensex_put)

        # Fetch ML / Bayesian fusion model directions for agreement check
        ml_preds = {}
        try:
            from services.same_day_options_predictor.inference import predict_same_day
            ml_res = predict_same_day(as_of_date=predicted_date, use_cache=True)
            if ml_res and "predictions" in ml_res:
                ml_preds = ml_res["predictions"]
        except Exception:
            pass

        n50_ml_dir = ml_preds.get("Nifty 50", {}).get("direction", "UNDECIDED")
        mid_ml_dir = ml_preds.get("Nifty Midcap 50", {}).get("direction", "UNDECIDED")
        bnk_ml_dir = ml_preds.get("Bank Nifty", {}).get("direction", "UNDECIDED")
        snx_ml_dir = ml_preds.get("SENSEX", {}).get("direction", "UNDECIDED")

        n50_disagree = (n50_raw_sig in ["CALL", "PUT"] and n50_ml_dir in ["CALL", "PUT"] and n50_raw_sig != n50_ml_dir)

        # Evaluate NO TRADE conditions (Consensus / Directional Tie-Breaker is enforced ONLY for Nifty 50 based on Experiment 4)
        n50_no_trade = n50_low_no_trade or n50_disagree or (n50_sig == "CALL (UP)" and n50_pos is not None and n50_pos < 0.75) or (n50_sig == "PUT (DOWN)" and n50_pos is not None and n50_pos > 0.15)
        mid_no_trade = mid_low_no_trade or (mid_sig == "CALL (UP)" and mid_pos is not None and mid_pos < 0.85)
        bnk_no_trade = bnk_low_no_trade or (banknifty_sig == "PUT (DOWN)" and bnk_pos is not None and bnk_pos > 0.15)
        snx_no_trade = snx_low_no_trade

        res_dict = {
            "source": "live",
            "current_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "predicted_date": predicted_date,
            "prev_session": t_minus_1_dt,
            "india_market_closed": india_market_closed,
            "us_market_closed": us_market_closed,
            "hk_market_closed": hk_market_closed,
            "factors": {
                "NASDAQ Overnight": {"change": round(nas_shift, 4), "value": round(nc[-1][1], 2) if len(nc) >= 2 else None, "date": nc[-1][0] if len(nc) >= 1 else None},
                "Brent Crude Oil": {"change": round(oil_shift, 4), "value": round(oc[-1][1], 2) if len(oc) >= 2 else None},
                "Hang Seng Overnight": {"change": round(hsi_shift, 4), "open": round(h_op, 2) if h_op else None},
                "US Bond Yields": {"change": round(yld_shift, 4), "value": round(yc[-1][1], 2) if len(yc) >= 2 else None},
                "Iran War Sentiment": {"change": round(sent_shift, 4)},
                "Prev Close Change": {"change": round(prev_close_change, 4)},
                "FII Net Daily Change": {"change": round(fii_shift, 4), "value": round(f_t1, 2)},
                "Regime Change": {"change": round(regime_change_shift, 4)},
            },
            "nse50": {
                "call_pred": round(n50_call, 4),
                "put_pred": round(n50_put, 4),
                "signal": n50_sig,
                "ml_direction": n50_ml_dir,
                "model_agreement": not n50_disagree,
                "confidence": "NO TRADE" if n50_no_trade else n50_conf_raw,
                "margin": round(n50_margin, 4),
                "breakdown": n50_details,
                "warning": f"Trade suppressed due to DUAL-MODEL DISAGREEMENT (Math={n50_raw_sig} vs ML={n50_ml_dir})." if n50_disagree else ("CALL signal generated but index opened below breakout threshold (Pos < 0.75), exposing trade to resistance rejection risk." if (n50_sig == "CALL (UP)" and n50_pos is not None and n50_pos < 0.75) else ("PUT signal generated but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk." if (n50_sig == "PUT (DOWN)" and n50_pos is not None and n50_pos > 0.15) else ("Trade suppressed due to LOW empirical confidence level." if n50_low_no_trade else None))),
            },
            "midcap": {
                "call_pred": round(mid_call, 4),
                "put_pred": round(mid_put, 4),
                "signal": mid_sig,
                "ml_direction": mid_ml_dir,
                "model_agreement": True,
                "confidence": "NO TRADE" if mid_no_trade else mid_conf_raw,
                "margin": round(mid_margin, 4),
                "breakdown": mid_details,
                "warning": ("CALL predicted but index opened below breakout threshold (Pos < 0.85), exposing trade to resistance rejection risk." if (mid_sig == "CALL (UP)" and mid_pos is not None and mid_pos < 0.85) else (
                            "VIX >= 16 there could be a bullish reversal." if (vix_t1 is not None and vix_is_fresh and vix_t1 >= 16.0 and "PUT" in mid_sig and not mid_no_trade) 
                            else ("VIX < 16, there could be bearish reversal." if (vix_t1 is not None and vix_is_fresh and vix_t1 < 16.0 and "CALL" in mid_sig and not mid_no_trade) else ("Trade suppressed due to LOW empirical confidence level." if mid_low_no_trade else None)))),
            },
            "banknifty": {
                "call_pred": round(banknifty_call, 4),
                "put_pred": round(banknifty_put, 4),
                "signal": banknifty_sig,
                "ml_direction": bnk_ml_dir,
                "model_agreement": True,
                "confidence": "NO TRADE" if bnk_no_trade else bnk_conf_raw,
                "margin": round(banknifty_margin, 4),
                "breakdown": banknifty_details,
                "warning": ("PUT signal generated but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk." if (banknifty_sig == "PUT (DOWN)" and bnk_pos is not None and bnk_pos > 0.15) else ("Trade suppressed due to LOW empirical confidence level." if bnk_low_no_trade else None)),
            },
            "sensex": {
                "call_pred": round(sensex_call, 4),
                "put_pred": round(sensex_put, 4),
                "signal": sensex_sig,
                "ml_direction": snx_ml_dir,
                "model_agreement": True,
                "confidence": "NO TRADE" if snx_no_trade else snx_conf_raw,
                "margin": round(sensex_margin, 4),
                "breakdown": sensex_details,
                "warning": ("PUT signal generated but SENSEX opened above support zone (Pos > 0.15), exposing trade to support bounce risk." if (sensex_sig == "PUT (DOWN)" and bsesn_pos is not None and bsesn_pos > 0.15) else ("Trade suppressed due to LOW empirical confidence level." if snx_low_no_trade else None)),
            },
        }

        # ── PERSIST TO DB & CSV ──
        # We always save newly computed live predictions to the cache so that subsequent runs are cached
        if True:
            try:
                from app.database import get_db_context
                from app.models import OptionsPrediction
                from sqlalchemy import select
                import json

                with get_db_context() as db:
                    stmt = select(OptionsPrediction).where(OptionsPrediction.predicted_date == datetime.strptime(predicted_date, "%Y-%m-%d").date())
                    existing = db.execute(stmt).scalar_one_or_none()
                    # Inject market closure flags into factors_json for DB caching
                    factors_to_save = res_dict["factors"].copy()
                    factors_to_save["india_market_closed"] = india_market_closed
                    factors_to_save["us_market_closed"] = us_market_closed
                    factors_to_save["hk_market_closed"] = hk_market_closed
                    
                    if existing:
                        existing.current_ist = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
                        existing.factors_json = json.dumps(factors_to_save)
                        existing.nse50_json = json.dumps(res_dict["nse50"])
                        existing.midcap_json = json.dumps(res_dict["midcap"])
                        existing.banknifty_json = json.dumps(res_dict["banknifty"])
                        existing.sensex_json = json.dumps(res_dict["sensex"])
                    else:
                        new_pred = OptionsPrediction(
                            predicted_date=datetime.strptime(predicted_date, "%Y-%m-%d").date(),
                            current_ist=now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                            factors_json=json.dumps(factors_to_save),
                            nse50_json=json.dumps(res_dict["nse50"]),
                            midcap_json=json.dumps(res_dict["midcap"]),
                            banknifty_json=json.dumps(res_dict["banknifty"]),
                            sensex_json=json.dumps(res_dict["sensex"])
                        )
                        db.add(new_pred)

                    # Upsert into OptionsPredictionAccuracy for rolling accuracy tracking
                    try:
                        from app.models import OptionsPredictionAccuracy
                        
                        accuracy_mappings = [
                            {
                                "name": "Nifty 50",
                                "res": res_dict["nse50"],
                                "open": today_open if 'today_open' in locals() else None,
                                "prev_close": t_minus_1_cl if 't_minus_1_cl' in locals() else 0.0,
                                "pos": n50_pos if 'n50_pos' in locals() else None,
                                "prev_close_shift": prev_close_change if 'prev_close_change' in locals() else 0.0
                            },
                            {
                                "name": "Bank Nifty",
                                "res": res_dict["banknifty"],
                                "open": bnk_open if 'bnk_open' in locals() else None,
                                "prev_close": bnk_prev_cl if 'bnk_prev_cl' in locals() else 0.0,
                                "pos": bnk_pos if 'bnk_pos' in locals() else None,
                                "prev_close_shift": bnk_prev_change if 'bnk_prev_change' in locals() else 0.0
                            },
                            {
                                "name": "Nifty Midcap 50",
                                "res": res_dict["midcap"],
                                "open": mid_open if 'mid_open' in locals() else None,
                                "prev_close": midcap_closes[-1][1] if ('midcap_closes' in locals() and midcap_closes and len(midcap_closes) >= 1) else 0.0,
                                "pos": mid_pos if 'mid_pos' in locals() else None,
                                "prev_close_shift": mid_prev_change if 'mid_prev_change' in locals() else 0.0
                            },
                            {
                                "name": "SENSEX",
                                "res": res_dict["sensex"],
                                "open": bsesn_open if 'bsesn_open' in locals() else None,
                                "prev_close": bsesn_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]["Close"] if ('bsesn_hist_flat' in locals() and bsesn_hist_flat is not None and pd.to_datetime(t_minus_1_dt) in bsesn_hist_flat.index) else 0.0,
                                "pos": bsesn_pos if 'bsesn_pos' in locals() else None,
                                "prev_close_shift": prev_close_change if 'prev_close_change' in locals() else 0.0
                            }
                        ]
                        
                        target_date_obj = datetime.strptime(predicted_date, "%Y-%m-%d").date()
                        
                        for item in accuracy_mappings:
                            idx_name = item["name"]
                            res_data = item["res"]
                            if not res_data:
                                continue
                                
                            stmt_acc = select(OptionsPredictionAccuracy).where(
                                OptionsPredictionAccuracy.trade_date == target_date_obj,
                                OptionsPredictionAccuracy.index_name == idx_name
                            )
                            existing_acc = db.execute(stmt_acc).scalar_one_or_none()
                            
                            margin_val = abs(float(res_data.get("call_pred", 0.0)) - float(res_data.get("put_pred", 0.0)))
                            
                            if existing_acc:
                                existing_acc.call_score = round(float(res_data.get("call_pred", 0.0)), 4)
                                existing_acc.put_score = round(float(res_data.get("put_pred", 0.0)), 4)
                                existing_acc.margin = round(float(margin_val), 4)
                                existing_acc.predicted_signal = str(res_data.get("signal", "UNDECIDED"))
                                existing_acc.confidence = str(res_data.get("confidence", "LOW"))
                                existing_acc.no_trade_triggered = bool(res_data.get("confidence") == "NO TRADE")
                                existing_acc.warning_msg = str(res_data.get("warning")) if res_data.get("warning") else None
                                if item["open"] is not None:
                                    existing_acc.open_price = round(float(item["open"]), 2)
                                existing_acc.prev_close = round(float(item["prev_close"]), 2)
                                if item["pos"] is not None:
                                    existing_acc.pos = round(float(item["pos"]), 4)
                                existing_acc.nasdaq_shift = round(float(nas_shift), 4)
                                existing_acc.us_bond_shift = round(float(yld_shift), 4)
                                existing_acc.crude_oil_shift = round(float(oil_shift), 4)
                                existing_acc.hang_seng_shift = round(float(hsi_shift), 4)
                                existing_acc.iran_sentiment_shift = round(float(sent_shift), 4)
                                existing_acc.prev_close_shift = round(float(item["prev_close_shift"]), 4)
                                existing_acc.fii_net_shift = round(float(fii_shift), 4)
                                existing_acc.india_vix_val = round(float(vix_t1), 4) if vix_t1 is not None else None
                                existing_acc.vix_is_fresh = bool(vix_is_fresh)
                            else:
                                new_row = OptionsPredictionAccuracy(
                                    trade_date=target_date_obj,
                                    index_name=idx_name,
                                    call_score=round(float(res_data.get("call_pred", 0.0)), 4),
                                    put_score=round(float(res_data.get("put_pred", 0.0)), 4),
                                    margin=round(float(margin_val), 4),
                                    predicted_signal=str(res_data.get("signal", "UNDECIDED")),
                                    confidence=str(res_data.get("confidence", "LOW")),
                                    no_trade_triggered=bool(res_data.get("confidence") == "NO TRADE"),
                                    warning_msg=str(res_data.get("warning")) if res_data.get("warning") else None,
                                    open_price=round(float(item["open"]), 2) if item["open"] is not None else None,
                                    prev_close=round(float(item["prev_close"]), 2),
                                    pos=round(float(item["pos"]), 4) if item["pos"] is not None else None,
                                    nasdaq_shift=round(float(nas_shift), 4),
                                    us_bond_shift=round(float(yld_shift), 4),
                                    crude_oil_shift=round(float(oil_shift), 4),
                                    hang_seng_shift=round(float(hsi_shift), 4),
                                    iran_sentiment_shift=round(float(sent_shift), 4),
                                    prev_close_shift=round(float(item["prev_close_shift"]), 4),
                                    fii_net_shift=round(float(fii_shift), 4),
                                    india_vix_val=round(float(vix_t1), 4) if vix_t1 is not None else None,
                                    vix_is_fresh=bool(vix_is_fresh)
                                )
                                db.add(new_row)
                    except Exception as ex:
                        print(f"Error saving options prediction accuracy in function registry: {ex}")
            except Exception as db_err:
                print(f"Error in DB saving: {db_err}")

            # ── PERSIST TO LOCAL CSV CACHE ──
            try:
                row_data = {
                    "Date": predicted_date,
                    "NASDAQ_Close": round(nc[-1][1], 2) if len(nc) >= 2 else 0.0,
                    "NASDAQ_PrevClose": round(nc[-2][1], 2) if len(nc) >= 2 else 0.0,
                    "NASDAQ_Change": round(nas_shift, 4),
                    "CrudeOil_Close": round(oc[-1][1], 2) if len(oc) >= 2 else 0.0,
                    "CrudeOil_PrevClose": round(oc[-2][1], 2) if len(oc) >= 2 else 0.0,
                    "CrudeOil_Change": round(oil_shift, 4),
                    "HangSeng_Open": round(h_op, 2) if h_op else 0.0,
                    "HangSeng_PrevClose": round(h_prev_cl, 2) if h_prev_cl else 0.0,
                    "HangSeng_Change": round(hsi_shift, 4),
                    "USBondYield_Close": round(yc[-1][1], 3) if len(yc) >= 2 else 0.0,
                    "USBondYield_PrevClose": round(yc[-2][1], 3) if len(yc) >= 2 else 0.0,
                    "USBondYield_Change": round(yld_shift, 4),
                    "IranSentiment_Today": round(s_t, 2),
                    "IranSentiment_Prev": round(s_t1, 2),
                    "IranSentiment_Change": round(sent_shift, 4),
                    "NSE50_PrevClose": round(t_minus_1_cl, 2),
                    "NSE50_Prev2Close": round(t_minus_2_cl, 2),
                    "NSE50_PrevCloseChange": round(prev_close_change, 4),
                    "Midcap_PrevClose": round(midcap_closes[-1][1], 2) if ('midcap_closes' in locals() and midcap_closes and len(midcap_closes) >= 1) else 0.0,
                    "Midcap_Prev2Close": round(midcap_closes[-2][1], 2) if ('midcap_closes' in locals() and midcap_closes and len(midcap_closes) >= 2) else 0.0,
                    "Midcap_PrevCloseChange": round(mid_prev_change, 4),
                    "RegimeChange_Change": round(regime_change_shift, 4),
                    "NSE50_CallPred": round(n50_call, 4),
                    "NSE50_PutPred": round(n50_put, 4),
                    "NSE50_Signal": n50_sig,
                    "Midcap_CallPred": round(mid_call, 4),
                    "Midcap_PutPred": round(mid_put, 4),
                    "Midcap_Signal": mid_sig,
                    "Banknifty_PrevClose": round(bnk_prev_cl, 2),
                    "Banknifty_Prev2Close": round(bnk_prev2_cl, 2),
                    "Banknifty_PrevCloseChange": round(bnk_prev_change, 4),
                    "Banknifty_CallPred": round(banknifty_call, 4),
                    "Banknifty_PutPred": round(banknifty_put, 4),
                    "Banknifty_Signal": banknifty_sig,
                    "FII_Net_Flow": round(f_t1, 2),
                    "FII_Net_Change": round(fii_shift, 2),
                    "India_Market_Closed": india_market_closed,
                    "US_Market_Closed": us_market_closed,
                    "HK_Market_Closed": hk_market_closed,
                }
                if os.path.exists(csv_path):
                    df_csv = pd.read_csv(csv_path)
                    df_csv = df_csv[df_csv["Date"] != predicted_date]
                    df_csv = pd.concat([df_csv, pd.DataFrame([row_data])], ignore_index=True)
                else:
                    df_csv = pd.DataFrame([row_data])
                df_csv.to_csv(csv_path, index=False)
            except Exception:
                pass


            # ── SHADOW MODE: ML CHALLENGER (PHASE 7) ──
            try:
                from services.same_day_options_predictor.inference import predict_same_day
                ml_predictions = predict_same_day(as_of_date=predicted_date, use_cache=True)
                res_dict["ml_challenger"] = ml_predictions
            except Exception as ml_err:
                print(f"[Shadow Mode] ML challenger inference warning: {ml_err}")

        return res_dict
    except Exception as e:
        return {"error": f"Options prediction failed: {str(e)}"}


REGISTRY = {
    "get_stock_summary": get_stock_summary,
    "get_stock_research": get_stock_research,
    "get_stop_loss": get_stop_loss,
    "get_hybrid_portfolio": get_hybrid_portfolio,
    "get_meta_portfolio": get_meta_portfolio,
    "compare_portfolios": compare_portfolios,
    "get_governance": get_governance,
    "get_auto_n_analysis": get_auto_n_analysis,
    "get_stability_analysis": get_stability_analysis,
    "get_latest_calibration": get_latest_calibration,
    "list_stocks": list_stocks,
    "get_price_movement": get_price_movement,
    "get_portfolio_review": get_portfolio_review,
    "get_multi_stock_review": get_multi_stock_review,
    "get_sector_rankings": get_sector_rankings,
    "get_weekly_sector_rankings": get_weekly_sector_rankings,
    "get_monthly_sector_rankings": get_monthly_sector_rankings,
    "add_portfolio": add_portfolio,
    "delete_portfolio": delete_portfolio,
    "rebalance_portfolio": rebalance_portfolio,
    "get_options_prediction": get_options_prediction,
    "get_daily_options_prediction": get_options_prediction,
    "get_options_prediction_metrics": get_options_prediction,
    "get_emergence_movers": get_emergence_movers
}
