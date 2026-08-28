from datetime import date, timedelta
from typing import Any

from .helpers import (
    _display_score_from_signal,
    _enrich_and_sort_by_fundamental,
    _rank_to_0_100,
    _vol_risk_to_0_100,
    _z_to_0_100,
)


def get_stock_summary(params: dict[str, Any]) -> dict[str, Any]:
    from services.recommendation import generate_recommendation, get_stock_signal

    try:
        symbol = params.get("symbol")
        signal = get_stock_signal(symbol)
        if not signal:
            return {"error": f"Stock '{symbol}' not found or data missing."}

        scaled_score = _display_score_from_signal(signal)

        # Factor & Fundamental Fallback
        from datetime import date as _date

        from sqlalchemy import desc, select

        from app.database import get_db_context
        from app.models import Factor, Fundamental, Stock
        from services.portfolio import get_latest_scoring_date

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
                f = (
                    db.execute(
                        select(Factor).where(
                            Factor.stock_id == stock.id, Factor.date == latest_date
                        )
                    )
                    .scalars()
                    .first()
                )
                if not f or (f.quality_score == 0 and f.value_score == 0 and f.growth_score == 0):
                    f = (
                        db.execute(
                            select(Factor)
                            .where(Factor.stock_id == stock.id, Factor.quality_score > 0)
                            .order_by(Factor.date.desc())
                        )
                        .scalars()
                        .first()
                    )
                if f:
                    factors = {
                        "quality": _z_to_0_100(f.quality_score),
                        "value": _z_to_0_100(f.value_score),
                        "growth": _z_to_0_100(f.growth_score),
                    }

                # 2. Fundamentals
                fund = (
                    db.execute(
                        select(Fundamental)
                        .where(Fundamental.stock_id == stock.id)
                        .order_by(desc(Fundamental.quarter))
                    )
                    .scalars()
                    .first()
                )
                if fund:
                    fundamentals = {
                        "eps": fund.eps,
                        "roe": round(fund.roe * 100, 2) if fund.roe else None,
                        "debt_equity": round(fund.debt_equity, 4) if fund.debt_equity else None,
                        "period": fund.quarter,
                        "source": "database",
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
            "current_regime": signal["regime"],
        }
    except Exception as e:
        return {"error": str(e)}


def get_stock_research(params: dict[str, Any]) -> dict[str, Any]:
    from datetime import date as _date

    from sqlalchemy import select

    from app.database import get_db_context
    from services.recommendation import get_stock_signal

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
            from sqlalchemy import desc

            from app.models import Factor, Fundamental, Stock

            stock = db.execute(select(Stock).where(Stock.symbol == symbol)).scalars().first()
            factors = {}
            fundamentals = {}
            data_date = str(latest_date)

            if stock:
                # 1. Try latest factors
                f = (
                    db.execute(
                        select(Factor).where(
                            Factor.stock_id == stock.id, Factor.date == latest_date
                        )
                    )
                    .scalars()
                    .first()
                )
                if not f or (f.quality_score == 0 and f.value_score == 0 and f.growth_score == 0):
                    f = (
                        db.execute(
                            select(Factor)
                            .where(Factor.stock_id == stock.id, Factor.quality_score > 0)
                            .order_by(Factor.date.desc())
                        )
                        .scalars()
                        .first()
                    )
                    if f:
                        data_date = str(f.date)

                if f:
                    factors = {
                        "quality": _z_to_0_100(f.quality_score),
                        "value": _z_to_0_100(f.value_score),
                        "growth": _z_to_0_100(f.growth_score),
                    }

                # 2. Get latest fundamentals
                fund = (
                    db.execute(
                        select(Fundamental)
                        .where(Fundamental.stock_id == stock.id)
                        .order_by(desc(Fundamental.quarter))
                    )
                    .scalars()
                    .first()
                )
                if fund:
                    fundamentals = {
                        "eps": fund.eps,
                        "roe": round(fund.roe * 100, 2) if fund.roe else None,
                        "debt_equity": round(fund.debt_equity, 4) if fund.debt_equity else None,
                        "period": fund.quarter,
                        "source": "database",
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
            "analysis_date": data_date,
        }
    except Exception as e:
        return {"error": str(e)}


def get_stop_loss(params: dict[str, Any]) -> dict[str, Any]:
    from services.portfolio import get_latest_scoring_date
    from services.stop_loss_engine import analyze_stock_stop_loss

    try:
        symbol = params.get("symbol")
        latest_date = get_latest_scoring_date()
        # Lookup stock_id
        from sqlalchemy import select

        from app.database import get_db_context
        from app.models import Stock

        with get_db_context() as db:
            stock = db.execute(select(Stock).where(Stock.symbol == symbol)).scalars().first()
            if not stock:
                return {"error": f"Stock {symbol} not found."}

            profile = analyze_stock_stop_loss(latest_date, stock.id)
            return profile
    except Exception as e:
        return {"error": str(e)}


def list_stocks(params: dict[str, Any] = None) -> dict[str, Any]:
    params = params or {}
    from services.portfolio import get_latest_scoring_date, load_ranked_stocks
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
                "composite_score": _rank_to_0_100(row["rank"], total)
                or _z_to_0_100(row["composite_score"]),
                "composite_zscore": round(float(row["composite_score"]), 4),
                "volatility_score": (
                    _vol_risk_to_0_100(row["volatility_score"])
                    if "volatility_score" in row and row["volatility_score"] is not None
                    else "N/A"
                ),
                "volatility_zscore": (
                    round(float(row["volatility_score"]), 4)
                    if "volatility_score" in row and row["volatility_score"] is not None
                    else "N/A"
                ),
                "rank": row["rank"],
                "risk": stock_risk,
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
                            "low": pm["low"],
                        }
                except Exception:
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
        return {
            "stocks": stocks,
            "count": len(stocks),
            "date": date_str,
            "risk": risk_filter,
            "sort_by": sort_by,
        }
    except Exception as e:
        return {"error": str(e)}


def get_price_movement(params: dict[str, Any]) -> dict[str, Any]:
    from services.data_fetcher import fetch_price_data

    try:
        symbol = params.get("symbol")
        days = int(params.get("days", 365))
        start_date = date.today() - timedelta(days=days)
        df = fetch_price_data(symbol, start_date=start_date)
        if df.empty:
            return {"error": f"No price data found for {symbol}"}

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
            "history": history,
        }
    except Exception as e:
        return {"error": str(e)}


def get_multi_stock_review(params: dict[str, Any]) -> dict[str, Any]:
    from services.recommendation import get_stock_signal

    try:
        symbols = params.get("symbols", [])
        top_n = params.get("top_n")
        market = params.get("market", "NSE")
        days = params.get("days") or 365

        if not symbols:
            from services.portfolio import get_latest_scoring_date, load_ranked_stocks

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
                    "risk": signal.get("risk_level", "Moderate"),
                }

                try:
                    pm = get_price_movement({"symbol": symbol, "days": days})
                    if "error" not in pm:
                        stock_data["price_movement"] = {
                            "start_price": pm["start_price"],
                            "end_price": pm["end_price"],
                            "pct_change": pm["pct_change"],
                            "period_days": pm["period_days"],
                        }
                except Exception:
                    pass

                results.append(stock_data)

        if not results and top_n:
            from services.portfolio import get_latest_scoring_date, load_ranked_stocks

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
                            "risk": signal.get("risk_level", "Moderate"),
                        }
                        try:
                            pm = get_price_movement({"symbol": symbol, "days": days})
                            if "error" not in pm:
                                stock_data["price_movement"] = {
                                    "start_price": pm["start_price"],
                                    "end_price": pm["end_price"],
                                    "pct_change": pm["pct_change"],
                                    "period_days": pm["period_days"],
                                }
                        except Exception:
                            pass
                        results.append(stock_data)

        return {"title": "Custom Stock Review", "stock_reviews": results, "days": days}
    except Exception as e:
        return {"error": str(e)}


def get_emergence_movers(params: dict[str, Any]) -> dict[str, Any]:
    import pandas as pd
    from sqlalchemy import func, select

    from app.database import get_db_context
    from app.models import Score, Stock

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

            current_data = [
                {
                    "stock_id": r[0],
                    "current_rank": r[1],
                    "current_score": r[2],
                    "symbol": r[3],
                    "name": r[4],
                }
                for r in db.execute(current_scores_query)
            ]
            df_current = pd.DataFrame(current_data)
            if df_current.empty:
                return {"error": "No stock data available for current date."}

            total_curr = len(df_current)
            df_current["pct_curr"] = (1.0 - (df_current["current_rank"] / total_curr)) * 100.0

            # Subquery for most recent score <= target_1m_date for each stock
            sub_1m = (
                select(
                    Score.stock_id,
                    Score.rank,
                    Score.composite_score,
                    func.row_number()
                    .over(partition_by=Score.stock_id, order_by=Score.date.desc())
                    .label("rn"),
                )
                .where(
                    Score.date <= target_1m_date, Score.date >= target_1m_date - timedelta(days=14)
                )
                .subquery()
            )
            q_1m = select(sub_1m.c.stock_id, sub_1m.c.rank, sub_1m.c.composite_score).where(
                sub_1m.c.rn == 1
            )
            df_1m = pd.DataFrame(
                [{"stock_id": r[0], "rank_1m": r[1], "score_1m": r[2]} for r in db.execute(q_1m)]
            )
            if not df_1m.empty:
                total_1m = len(df_1m)
                df_1m["pct_1m"] = (1.0 - (df_1m["rank_1m"] / total_1m)) * 100.0
            else:
                df_1m = pd.DataFrame(columns=["stock_id", "rank_1m", "score_1m", "pct_1m"])

            # Subquery for most recent score <= target_3m_date for each stock
            sub_3m = (
                select(
                    Score.stock_id,
                    Score.rank,
                    Score.composite_score,
                    func.row_number()
                    .over(partition_by=Score.stock_id, order_by=Score.date.desc())
                    .label("rn"),
                )
                .where(
                    Score.date <= target_3m_date, Score.date >= target_3m_date - timedelta(days=14)
                )
                .subquery()
            )
            q_3m = select(sub_3m.c.stock_id, sub_3m.c.rank, sub_3m.c.composite_score).where(
                sub_3m.c.rn == 1
            )
            df_3m = pd.DataFrame(
                [{"stock_id": r[0], "rank_3m": r[1], "score_3m": r[2]} for r in db.execute(q_3m)]
            )
            if not df_3m.empty:
                total_3m = len(df_3m)
                df_3m["pct_3m"] = (1.0 - (df_3m["rank_3m"] / total_3m)) * 100.0
            else:
                df_3m = pd.DataFrame(columns=["stock_id", "rank_3m", "score_3m", "pct_3m"])

            df_merged = pd.merge(
                df_current,
                df_1m[["stock_id", "pct_1m", "score_1m", "rank_1m"]],
                on="stock_id",
                how="left",
            )
            df_merged = pd.merge(
                df_merged,
                df_3m[["stock_id", "pct_3m", "score_3m", "rank_3m"]],
                on="stock_id",
                how="left",
            )

            df_merged["pct_gain_1m"] = df_merged["pct_curr"] - df_merged["pct_1m"]
            df_merged["pct_gain_3m"] = df_merged["pct_curr"] - df_merged["pct_3m"]
            df_merged["score_accel"] = df_merged["current_score"] - df_merged["score_1m"].fillna(
                df_merged["current_score"]
            )

            def _calc_emergence(row):
                g1 = row["pct_gain_1m"]
                g3 = row["pct_gain_3m"]
                curr = row["current_score"]
                if pd.notna(g1) and pd.notna(g3):
                    return 0.45 * g1 + 0.35 * g3 + 0.2 * curr
                elif pd.notna(g1):
                    return 0.80 * g1 + 0.2 * curr
                elif pd.notna(g3):
                    return 0.80 * g3 + 0.2 * curr
                return 0.0

            df_merged["emergence_score"] = df_merged.apply(_calc_emergence, axis=1)

            # Enforce positive model rating (current_score >= 0.0)
            positive_df = df_merged[df_merged["current_score"] >= 0.0].copy()
            if positive_df.empty:
                positive_df = df_merged.copy()

            emergence_movers = positive_df.sort_values(by="emergence_score", ascending=False).head(
                top_n
            )

            results = []
            for _, r in emergence_movers.iterrows():
                results.append(
                    {
                        "symbol": r["symbol"],
                        "name": r["name"],
                        "current_rank": int(r["current_rank"]),
                        "current_score": round(float(r["current_score"]), 4),
                        "rank_1m_ago": int(r["rank_1m"]) if pd.notna(r["rank_1m"]) else None,
                        "rank_3m_ago": int(r["rank_3m"]) if pd.notna(r["rank_3m"]) else None,
                        "pct_gain_1m": (
                            round(float(r["pct_gain_1m"]), 2)
                            if pd.notna(r["pct_gain_1m"])
                            else None
                        ),
                        "pct_gain_3m": (
                            round(float(r["pct_gain_3m"]), 2)
                            if pd.notna(r["pct_gain_3m"])
                            else None
                        ),
                        "emergence_score": round(float(r["emergence_score"]), 2),
                    }
                )

            return {
                "title": (
                    f"Top {top_n} Emergence Movers (US/NASDAQ)"
                    if market.upper() == "NASDAQ"
                    else f"Top {top_n} Emergence Movers (India/NSE)"
                ),
                "date": str(latest_date),
                "stocks": results,
            }
    except Exception as e:
        return {"error": str(e)}
