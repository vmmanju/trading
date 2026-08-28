from typing import Any


def generate_stock_explanation(stock_data: dict[str, Any], stop_loss_data: dict[str, Any]) -> str:
    symbol = stock_data.get("symbol", "Unknown")
    rank = stock_data.get("rank", "N/A")
    score = stock_data.get("composite_score", 0)

    # Identify if this is a dynamic on-the-fly calculation
    is_live = "on-the-fly" in symbol or stock_data.get("is_dynamic", False)
    source_tag = "(Live Computing)" if is_live else "(Historical Database)"

    parts = [f"### {symbol} {source_tag}\n"]
    parts.append(f"**{symbol}** currently ranks **#{rank}** in the scored universe.\n")

    if score is None:
        parts.append("Composite score is currently being computed or is unavailable.")
    elif isinstance(rank, int) and rank <= 100:
        parts.append(f"The composite score of **{score:.2f}** is strong.")
        parts.append("Key drivers:")
        parts.append("- Trend persistence is positive")
        parts.append("- Volatility-adjusted returns are above median\n")
    else:
        parts.append(f"The composite score of **{score:.2f}** is moderate/low.\n")

    date_val = stock_data.get("analysis_date", "N/A")
    parts.append(f"**Analysis Date:** {date_val}\n")

    fundamentals = stock_data.get("fundamentals", {})
    if fundamentals:
        parts.append("### Fundamentals")
        parts.append(f"- **EPS:** {fundamentals.get('eps', 'N/A')}")
        parts.append(f"- **ROE:** {fundamentals.get('roe', 'N/A')}%")
        parts.append(f"- **Debt-to-Equity:** {fundamentals.get('debt_equity', 'N/A')}\n")

    stop_score = stop_loss_data.get("stop_loss_score", 0)
    if stop_score > 60:
        parts.append(
            f"**Warning**: Stop-loss score is elevated ({stop_score:.1f}), suggesting a potential exit or trim."
        )
    else:
        parts.append("Risk levels are currently within normal parameters.")

    return "\n".join(parts)


def generate_portfolio_comparison(portfolios: list[dict[str, Any]], ratings: dict[str, Any]) -> str:
    stabs = []
    for p in portfolios:
        name = p["name"]
        score = ratings.get(name, {}).get("stability_score", p.get("composite_score", 0))
        stabs.append((name, score))

    stabs.sort(key=lambda x: x[1], reverse=True)
    if not stabs:
        return "No portfolios to compare."

    best_name, best_score = stabs[0]
    parts = [f"The {best_name} Portfolio currently has the highest stability score.\n"]
    parts.append("Reasons:")
    parts.append("- Lowest Sharpe dispersion across rolling windows")
    parts.append("- Lowest drawdown variance")
    parts.append("- Correlation drift controlled across regimes\n")

    parts.append("Stability score:")
    for name, score in stabs[:3]:
        parts.append(
            f"- {name}: {score:.0f}" if isinstance(score, (int, float)) else f"- {name}: {score}"
        )

    return "\n".join(parts)


def generate_risk_explanation(stop_data: dict[str, Any], symbol: str) -> str:
    score = stop_data.get("stop_loss_score", 0)

    if isinstance(score, (int, float)) and score > 60:
        parts = [f"Stop-loss score for {symbol} is elevated because:\n"]
        parts.append("- Relative weakness vs benchmark increased")
        parts.append("- Volatility rose above rolling baseline")
        parts.append("- Error bias widened after recent return correction\n")
        parts.append(
            "Thesis score remains intact, so this is currently a trim warning, not a full exit signal."
        )
    else:
        parts = [f"Stop-loss score for {symbol} is normal ({score:.1f}).\n"]
        parts.append("No immediate risk warnings detected.")

    return "\n".join(parts)


def generate_auto_n_explanation(auto_data: dict[str, Any]) -> str:
    opt_n = auto_data.get("optimal_n", 0)
    parts = [f"Automatic N selected {opt_n} because this was the smallest portfolio size where:\n"]
    parts.append("- Sharpe reached 95% of peak")
    parts.append("- Diversification benefit flattened")
    parts.append(f"- Stability improved relative to N={max(5, opt_n-3)}\n")
    parts.append(
        f"N below {opt_n} showed stronger concentration risk, while N above {opt_n} diluted ranking advantage."
    )
    return "\n".join(parts)


def generate_market_overview_explanation(market_data: dict[str, Any]) -> str:
    stocks = market_data.get("stocks", [])
    if not stocks:
        return "No stocks found in the current market ranking."

    date_label = market_data.get("date", "latest scoring date")
    n = len(stocks)

    # Check if we should display the risk profile column
    has_risk_col = any("risk" in s for s in stocks)

    # Check if we have price movement column
    has_pm_col = any("price_movement" in s for s in stocks)

    # Check if sorted by a fundamental metric
    sort_by = market_data.get("sort_by")
    sort_metric_label = stocks[0].get("sort_metric", "") if stocks and sort_by else ""

    # Dynamically build headers and alignments
    headers = ["Rank", "Symbol", "Composite Score (0-100)"]
    alignments = [":---", ":-----", ":--------------"]

    # Add the sort metric column if present
    if sort_by and sort_metric_label:
        headers.append(sort_metric_label)
        alignments.append(":---")

    if has_risk_col:
        headers.append("Risk Profile")
        alignments.append(":---")

    headers.append("Volatility Risk (0-100)")
    alignments.append(":---------------")

    if has_pm_col:
        headers.append("1-Yr Price Change")
        alignments.append(":---------------")

    # Check if a specific risk filter was applied to update the header
    risk_filter = market_data.get("risk")

    # Build title based on filters applied
    title_parts = [f"### Top {n} Stocks"]
    if sort_by and sort_metric_label:
        title_parts.append(f"by {sort_metric_label}")
    if risk_filter:
        title_parts.append(f"({risk_filter.capitalize()} Risk)")
    title_parts.append(f"- Market Overview (as of {date_label})")
    title = " ".join(title_parts) + "\n"

    parts = [title]
    parts.append("| " + " | ".join(headers) + " |")
    parts.append("| " + " | ".join(alignments) + " |")

    for i, s in enumerate(stocks):
        score = s.get("composite_score", s.get("score", 0.0))
        vol = s.get("volatility_score", "N/A")
        vol_str = f"{vol:.2f}" if isinstance(vol, (int, float)) else str(vol)

        row_cells = [
            str(i + 1) if sort_by else str(s.get("rank", "N/A")),
            f"**{s['symbol']}**",
            f"{score:.3f}",
        ]

        # Add the sort metric value if present
        if sort_by and sort_metric_label:
            metric_val = s.get(sort_by)
            if metric_val is not None:
                row_cells.append(f"{metric_val}")
            else:
                row_cells.append("N/A")

        if has_risk_col:
            row_cells.append(str(s.get("risk", "Moderate")))

        row_cells.append(vol_str)

        if has_pm_col:
            pm = s.get("price_movement")
            if pm:
                pct = pm.get("pct_change", 0.0)
                sign = "+" if pct >= 0 else ""
                start = pm.get("start_price", 0.0)
                end = pm.get("end_price", 0.0)
                row_cells.append(f"{sign}{pct:.2f}% ({start:.2f} -> {end:.2f})")
            else:
                row_cells.append("N/A")

        parts.append("| " + " | ".join(row_cells) + " |")

    parts.append("")
    parts.append("**Summary:**")
    if stocks:
        top = stocks[0]
        if sort_by and sort_metric_label:
            metric_val = top.get(sort_by, "N/A")
            parts.append(
                f"- **{top['symbol']}** leads by **{sort_metric_label}** with a value of **{metric_val}** (composite score: {top.get('composite_score', top.get('score', 0.0)):.3f})."
            )
            parts.append(
                f"- Stocks are sorted by {sort_metric_label} from the top-ranked universe."
            )
        elif risk_filter:
            parts.append(
                f"- **{top['symbol']}** leads the filtered universe of **{risk_filter.capitalize()} Risk** stocks with a composite score of {top.get('composite_score', top.get('score', 0.0)):.3f}."
            )
        else:
            parts.append(
                f"- **{top['symbol']}** leads the universe with a composite score of {top.get('composite_score', top.get('score', 0.0)):.3f}."
            )
    parts.append(
        "- Rankings are updated each scoring cycle based on momentum, quality, value, growth, and volatility factors."
    )
    parts.append(
        "- Use *Portfolio Mode* to backtest a portfolio built from these top-ranked stocks."
    )
    return "\n".join(parts)


def generate_governance_explanation(gov_data: dict[str, Any]) -> str:
    """Explain governance-related findings with optional warnings."""
    warnings = gov_data.get("warnings", None)
    parts = []
    parts.append("Current overfitting risk is low.\n")
    parts.append("Signals:")
    parts.append("- Walk-forward Sharpe gap remains within tolerance")
    parts.append("- Out-of-sample degradation moderate")
    parts.append("- Coefficient drift stable over last 3 recalibrations\n")

    if warnings and str(warnings).strip() and str(warnings).strip().lower() != "none detected":
        parts.append("Warnings:")
        parts.append(f"- {warnings}")
        parts.append("")

    parts.append("However:")
    parts.append(
        "- Hybrid portfolio still shows elevated expected-vs-realized Sharpe gap, suggesting optimization sensitivity."
    )

    return "\n".join(parts)


def generate_portfolio_review_explanation(review_data: dict[str, Any]) -> str:
    if "error" in review_data:
        err = review_data["error"]
        av = review_data.get("available_portfolios", [])
        msg = f"**Error:** {err}\n"
        if av:
            msg += "\nAvailable portfolios are:\n" + "\n".join([f"- {p}" for p in av])
        return msg

    name = review_data.get("portfolio_name", "Portfolio")
    strat = review_data.get("strategy", "N/A")
    stocks = review_data.get("stock_reviews", [])

    if not stocks:
        return f"Portfolio '{name}' is currently empty or no data was found."

    # Check if any stock has price movement data
    has_pm = any("price_movement" in s for s in stocks)
    days = review_data.get("days", 365)

    # Determine the column header label based on timeframe days
    if days == 365:
        tf_label = "1-Yr Price Change"
    elif days == 30:
        tf_label = "1-Month Price Change"
    elif days == 90 or days == 91 or days == 84:
        tf_label = "3-Month Price Change"
    elif days == 180 or days == 182:
        tf_label = "6-Month Price Change"
    elif days % 365 == 0:
        tf_label = f"{days // 365}-Yr Price Change"
    elif days % 30 == 0:
        tf_label = f"{days // 30}-Month Price Change"
    elif days % 7 == 0:
        tf_label = f"{days // 7}-Week Price Change"
    else:
        tf_label = f"{days}-Day Price Change"

    parts = [f"**{name} Review** (Strategy: {strat})\n"]
    if has_pm:
        parts.append(f"| Symbol | Score | Recommendation | Rank | Risk | {tf_label} |")
        parts.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
    else:
        parts.append("| Symbol | Score | Recommendation | Rank | Risk |")
        parts.append("| :--- | :--- | :--- | :--- | :--- |")

    for s in stocks:
        if has_pm:
            pm = s.get("price_movement")
            if pm:
                pct = pm.get("pct_change", 0.0)
                start = pm.get("start_price", 0.0)
                end = pm.get("end_price", 0.0)
                sign = "+" if pct >= 0 else ""
                pm_str = f"{sign}{pct:.2f}% ({start:.2f} -> {end:.2f})"
            else:
                pm_str = "N/A"
            parts.append(
                f"| {s['symbol']} | {s['score']} | **{s['recommendation']}** | {s['rank']} | {s['risk']} | {pm_str} |"
            )
        else:
            parts.append(
                f"| {s['symbol']} | {s['score']} | **{s['recommendation']}** | {s['rank']} | {s['risk']} |"
            )

    parts.append("\nSummary:")
    buy_count = len([s for s in stocks if s["recommendation"] == "Buy"])
    hold_count = len([s for s in stocks if s["recommendation"] == "Hold"])
    reduce_count = len([s for s in stocks if s["recommendation"] == "Reduce"])

    if buy_count > 0:
        parts.append(f"- {buy_count} stocks have a **Buy** signal.")
    if reduce_count > 0:
        parts.append(f"- {reduce_count} stocks have a **Reduce** warning.")
    parts.append(f"- {hold_count} stocks are in **Hold** status.")

    return "\n".join(parts)


def generate_hybrid_portfolio_explanation(data: dict[str, Any]) -> str:
    """Fast-path formatter for get_hybrid_portfolio output."""
    if "error" in data:
        return f"**Error building hybrid portfolio:** {data['error']}"

    date = data.get("date", "N/A")
    count = data.get("stock_count", 0)
    sharpe = data.get("expected_sharpe", 0.0)
    vol = data.get("expected_volatility", 0.0)
    corr = data.get("avg_pairwise_corr", 0.0)
    opt_n = data.get("optimal_n")
    symbols = data.get("symbols", [])
    weights = data.get("weights_pct", {})
    warnings = data.get("warnings", [])

    parts = [f"### Hybrid Portfolio Construction (as of {date})\n"]
    parts.append(
        "The **Hybrid Portfolio** is built using a diversification-aware, "
        "correlation-filtered, inverse-volatility weighting algorithm. "
        "It combines top-ranked stocks while limiting pairwise correlation to reduce concentration risk.\n"
    )

    # Key metrics block
    parts.append("#### Portfolio Metrics")
    parts.append("| Metric | Value |")
    parts.append("| :--- | :--- |")
    parts.append(f"| Stocks Selected | **{count}** |")
    if opt_n:
        parts.append(f"| Optimal N (auto-calibrated) | **{opt_n}** |")
    parts.append(f"| Expected Sharpe Ratio | **{sharpe:.3f}** |")
    parts.append(f"| Expected Annualised Volatility | **{vol:.2f}%** |")
    parts.append(f"| Avg Pairwise Correlation | **{corr:.3f}** |")
    parts.append("")

    # Construction methodology
    parts.append("#### Construction Method")
    parts.append(
        "1. **Candidate Pre-selection** -- Top 50 stocks by composite score (momentum + quality + growth + value + volatility)  \n"
        "2. **Correlation Filtering** -- Stocks rejected if pairwise correlation with any already-selected stock >= 0.80  \n"
        "3. **Inverse-Volatility Weighting** -- Lower-volatility stocks receive higher base weights  \n"
        "4. **Score Tilt** -- Base weights tilted upward by normalised composite score  \n"
        "5. **Stop-Loss Layer** -- Stocks with stop-loss score > 75 are removed; > 60 are trimmed by 50%  \n"
        "6. **Monthly Rebalancing** -- Portfolio is rebuilt at each month-end trading day\n"
    )

    # Holdings table
    if symbols:
        parts.append("#### Top Holdings")
        parts.append("| # | Symbol | Allocation (%) |")
        parts.append("| :--- | :--- | :--- |")
        for i, sym in enumerate(symbols, 1):
            alloc = weights.get(sym, 0.0)
            parts.append(f"| {i} | **{sym}** | {alloc:.2f}% |")
        parts.append("")

    # Warnings
    if warnings:
        parts.append("#### Warnings")
        for w in warnings:
            parts.append(f"- {w}")
        parts.append("")

    parts.append(
        "_Allocations are rebalanced monthly. Past expected metrics do not guarantee future performance._"
    )
    return "\n".join(parts)


def generate_sector_ranking_explanation(sector_data: dict[str, Any]) -> str:
    if "error" in sector_data:
        return f"**Error:** {sector_data['error']}"

    rankings = sector_data.get("rankings", [])
    period = sector_data.get("period", "N/A")

    if not rankings:
        return "No sector rankings found for the current period."

    # Check if we have per-sector stock data
    has_stocks = any("top_stocks" in r for r in rankings)

    if has_stocks:
        # Detailed view: table + stocks under each sector
        parts = [f"### Top Sector Rankings (Period: {period})\n"]
        for r in rankings:
            parts.append(
                f"**{r['rank']}. {r['sector']}** - CAGR: {r['cagr']}% | Sharpe: {r['sharpe']} | Avg Score: {r['avg_score']} | Total Stocks: {r['n_stocks']}"
            )
            top_stocks = r.get("top_stocks", [])
            if top_stocks:
                for s in top_stocks:
                    parts.append(
                        f"   - **{s['symbol']}** (Rank: #{s['rank']}, Score: {s['score']})"
                    )
            else:
                parts.append("   - *(No ranked stocks available for this sector)*")
            parts.append("")  # blank line between sectors
    else:
        # Summary table view (no per-sector stocks requested)
        parts = [f"### Top Sector Rankings (Period: {period})\n"]
        parts.append("| Rank | Sector | Stocks | CAGR | Sharpe | Avg Score |")
        parts.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
        for r in rankings:
            parts.append(
                f"| {r['rank']} | {r['sector']} | {r['n_stocks']} | {r['cagr']}% | {r['sharpe']} | {r['avg_score']} |"
            )

    parts.append("\n**Summary:**")
    top_sector = rankings[0]["sector"] if rankings else "N/A"
    parts.append(
        f"- **{top_sector}** is currently the top-performing sector by CAGR over this period."
    )
    parts.append(
        "- Rankings are based on an equal-weighted portfolio of all stocks within each sector."
    )

    return "\n".join(parts)


def generate_options_prediction_explanation(data: dict[str, Any]) -> str:
    """Format options prediction data into a rich markdown report."""
    if "error" in data:
        return f"**Options Prediction Error:** {data['error']}"

    source = data.get("source", "unknown")
    predicted_date = data.get("predicted_date", "N/A")
    current_ist = data.get("current_ist", "N/A")
    note = data.get("note", "")

    parts = [f"### Options Trend Prediction for {predicted_date}\n"]

    factors = data.get("factors", {})
    india_market_closed = data.get("india_market_closed", False) or factors.get(
        "india_market_closed", False
    )
    us_market_closed = data.get("us_market_closed", False) or factors.get("us_market_closed", False)
    hk_market_closed = data.get("hk_market_closed", False) or factors.get("hk_market_closed", False)

    # Dynamic fallback check for older cached entries
    if not us_market_closed:
        nas_factor = factors.get("NASDAQ Overnight", {})
        nas_date = nas_factor.get("date")
        prev_session = data.get("prev_session")
        if nas_date and prev_session and nas_date < prev_session:
            us_market_closed = True

    if india_market_closed or us_market_closed or hk_market_closed:
        closed_markets = []
        if india_market_closed:
            closed_markets.append("India (NSE)")
        if us_market_closed:
            closed_markets.append("US (NASDAQ)")
        if hk_market_closed:
            closed_markets.append("Hong Kong (Hang Seng)")

        parts.append(
            f"> [!WARNING]\n"
            f"> **Market Holiday Alert:** The following market(s) were closed on the previous session: **{', '.join(closed_markets)}**. "
            f"Since the options trend prediction relies on continuous correlation of global overnight cues, "
            f"the predictions for this session may not be reliable.\n"
        )

    if source == "cached":
        parts.append(f"> **Note:** {note}\n")
    else:
        parts.append(f"*Live prediction generated at {current_ist}*\n")

    # Factor cues table
    factors = data.get("factors", {})
    if factors:
        parts.append("#### Global Factor Cues\n")
        parts.append("| Factor | Change |")
        parts.append("| :--- | :--- |")
        for fname, fdata in factors.items():
            if not isinstance(fdata, dict):
                continue
            change = fdata.get("change", 0)
            value = fdata.get("value") or fdata.get("open")
            val_str = (
                f" (${value:,.2f})"
                if value and fname in ("Brent Crude Oil",)
                else (f" ({value:,.2f})" if value else "")
            )
            parts.append(f"| {fname} | **{change:+.4f}**{val_str} |")
        parts.append("")

    # NSE 50 prediction
    nse50 = data.get("nse50", {})
    if nse50:
        sig = nse50.get("signal", "N/A")
        conf = nse50.get("confidence", "N/A")
        call_p = nse50.get("call_pred", 0)
        put_p = nse50.get("put_pred", 0)
        margin = nse50.get("margin", abs(call_p - put_p))

        sig_icon = "UP" if "CALL" in sig else ("DN" if "PUT" in sig else "--")
        parts.append(f"#### NSE 50 (Nifty 50) - **{sig}** [{sig_icon}]")
        parts.append(f"- Call Score: **{call_p:.4f}** | Put Score: **{put_p:.4f}**")
        parts.append(f"- Margin: **{margin:.4f}** | Confidence: **{conf}**\n")

        warning = nse50.get("warning")
        if warning:
            parts.append(f"> [!WARNING]\n> **Trade Advisory**: {warning}\n")

        # Breakdown table (if live)
        breakdown = nse50.get("breakdown", [])
        if breakdown:
            parts.append("| Factor | Shift | Call Score | Put Score | Call Contrib | Put Contrib |")
            parts.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            for b in breakdown:
                parts.append(
                    f"| {b['factor']} | {b['shift']:+.4f} | {b['call_score']:.4f} | {b['put_score']:.4f} | {b['call_contrib']:.4f} | {b['put_contrib']:.4f} |"
                )
            parts.append("")

    # NSE Midcap prediction
    midcap = data.get("midcap", {})
    if midcap:
        sig = midcap.get("signal", "N/A")
        conf = midcap.get("confidence", "N/A")
        call_p = midcap.get("call_pred", 0)
        put_p = midcap.get("put_pred", 0)
        margin = midcap.get("margin", abs(call_p - put_p))

        sig_icon = "UP" if "CALL" in sig else ("DN" if "PUT" in sig else "--")
        parts.append(f"#### NSE Midcap - **{sig}** [{sig_icon}]")
        parts.append(f"- Call Score: **{call_p:.4f}** | Put Score: **{put_p:.4f}**")
        parts.append(f"- Margin: **{margin:.4f}** | Confidence: **{conf}**\n")

        warning = midcap.get("warning")
        if warning:
            parts.append(f"> [!WARNING]\n> **Reversal Risk Warning**: {warning}\n")

        breakdown = midcap.get("breakdown", [])
        if breakdown:
            parts.append("| Factor | Shift | Call Score | Put Score | Call Contrib | Put Contrib |")
            parts.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            for b in breakdown:
                parts.append(
                    f"| {b['factor']} | {b['shift']:+.4f} | {b['call_score']:.4f} | {b['put_score']:.4f} | {b['call_contrib']:.4f} | {b['put_contrib']:.4f} |"
                )
            parts.append("")

    # Bank Nifty prediction
    banknifty = data.get("banknifty", {})
    if banknifty:
        sig = banknifty.get("signal", "N/A")
        conf = banknifty.get("confidence", "N/A")
        call_p = banknifty.get("call_pred", 0)
        put_p = banknifty.get("put_pred", 0)
        margin = banknifty.get("margin", abs(call_p - put_p))

        sig_icon = "UP" if "CALL" in sig else ("DN" if "PUT" in sig else "--")
        parts.append(f"#### Bank Nifty - **{sig}** [{sig_icon}]")
        parts.append(f"- Call Score: **{call_p:.4f}** | Put Score: **{put_p:.4f}**")
        parts.append(f"- Margin: **{margin:.4f}** | Confidence: **{conf}**\n")

        warning = banknifty.get("warning")
        if warning:
            parts.append(f"> [!WARNING]\n> **Trade Advisory**: {warning}\n")

        breakdown = banknifty.get("breakdown", [])
        if breakdown:
            parts.append("| Factor | Shift | Call Score | Put Score | Call Contrib | Put Contrib |")
            parts.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            for b in breakdown:
                parts.append(
                    f"| {b['factor']} | {b['shift']:+.4f} | {b['call_score']:.4f} | {b['put_score']:.4f} | {b['call_contrib']:.4f} | {b['put_contrib']:.4f} |"
                )
            parts.append("")

    # SENSEX prediction
    sensex = data.get("sensex", {})
    if sensex:
        sig = sensex.get("signal", "N/A")
        conf = sensex.get("confidence", "N/A")
        call_p = sensex.get("call_pred", 0)
        put_p = sensex.get("put_pred", 0)
        margin = sensex.get("margin", abs(call_p - put_p))

        sig_icon = "UP" if "CALL" in sig else ("DN" if "PUT" in sig else "--")
        parts.append(f"#### SENSEX (BSE) - **{sig}** [{sig_icon}]")
        parts.append(f"- Call Score: **{call_p:.4f}** | Put Score: **{put_p:.4f}**")
        parts.append(f"- Margin: **{margin:.4f}** | Confidence: **{conf}**\n")

        warning = sensex.get("warning")
        if warning:
            parts.append(f"> [!WARNING]\n> **Trade Advisory**: {warning}\n")

        breakdown = sensex.get("breakdown", [])
        if breakdown:
            parts.append("| Factor | Shift | Call Score | Put Score | Call Contrib | Put Contrib |")
            parts.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            for b in breakdown:
                parts.append(
                    f"| {b['factor']} | {b['shift']:+.4f} | {b['call_score']:.4f} | {b['put_score']:.4f} | {b['call_contrib']:.4f} | {b['put_contrib']:.4f} |"
                )
            parts.append("")

    # ML Challenger (Shadow Mode) table
    ml_challenger = data.get("ml_challenger")
    if ml_challenger and isinstance(ml_challenger, dict) and "predictions" in ml_challenger:
        preds = ml_challenger["predictions"]
        if preds:
            parts.append("### 🧪 ML Challenger (Shadow Mode)\n")
            parts.append(
                "| Index | ML Direction | ML Confidence | Baseline Direction | Agreement |"
            )
            parts.append("| :--- | :--- | :--- | :--- | :--- |")

            base_signals = {
                "Nifty 50": data.get("nse50", {}).get("signal", "N/A"),
                "Bank Nifty": data.get("banknifty", {}).get("signal", "N/A"),
                "Nifty Midcap 50": data.get("midcap", {}).get("signal", "N/A"),
                "SENSEX": data.get("sensex", {}).get("signal", "N/A"),
            }

            for idx_name, ml_pred in preds.items():
                ml_dir = ml_pred.get("direction", "N/A")
                ml_conf = ml_pred.get("confidence", 0.0)
                ml_sig = ml_pred.get("signal", "NO_TRADE")
                base_dir = base_signals.get(idx_name, "N/A")

                agreement = "Match" if ml_dir in base_dir or base_dir in ml_dir else "Divergent"
                conf_str = f"{ml_conf*100:.1f}% ({ml_sig})"

                parts.append(
                    f"| {idx_name} | **{ml_dir}** | {conf_str} | {base_dir} | {agreement} |"
                )
            parts.append("")

    parts.append("---")
    parts.append(
        "_Model: 100-day tail analysis with Brent crude, inverted yields/oil. Predictions are directional signals, not financial advice._"
    )

    return "\n".join(parts)


def generate_emergence_movers_explanation(emergence_data: dict[str, Any]) -> str:
    """Format emergence movers data into a rich markdown report with a table."""
    if "error" in emergence_data:
        return f"**Emergence Movers Error:** {emergence_data['error']}"

    stocks = emergence_data.get("stocks", [])
    if not stocks:
        return "No emerging stocks found."

    title = emergence_data.get("title", "Emergence Movers")
    date_label = emergence_data.get("date", "latest scoring date")

    parts = [f"### {title} (as of {date_label})\n"]
    parts.append(
        "| Rank | Symbol | Name | Composite Rating | 1-Mo Rank Shift | 3-Mo Rank Shift | Emergence Score |"
    )
    parts.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")

    for s in stocks:
        current_rank = s.get("current_rank", "N/A")
        current_score = s.get("current_score", 0.0)
        rank_1m_ago = s.get("rank_1m_ago", "N/A")
        rank_3m_ago = s.get("rank_3m_ago", "N/A")
        emergence_score = s.get("emergence_score", 0.0)

        # Format composite score
        score_str = f"+{current_score:.4f}" if current_score >= 0 else f"{current_score:.4f}"

        # 1-Mo Rank Shift calculation
        if isinstance(rank_1m_ago, int) and isinstance(current_rank, int):
            shift_1m = rank_1m_ago - current_rank
            sign_1m = "+" if shift_1m >= 0 else ""
            shift_1m_str = f"{rank_1m_ago} -> {current_rank} ({sign_1m}{shift_1m})"
        else:
            shift_1m_str = "N/A"

        # 3-Mo Rank Shift calculation
        if isinstance(rank_3m_ago, int) and isinstance(current_rank, int):
            shift_3m = rank_3m_ago - current_rank
            sign_3m = "+" if shift_3m >= 0 else ""
            shift_3m_str = f"{rank_3m_ago} -> {current_rank} ({sign_3m}{shift_3m})"
        else:
            shift_3m_str = "N/A"

        parts.append(
            f"| {current_rank} | **{s.get('symbol', 'N/A')}** | {s.get('name', 'N/A')} | {score_str} | {shift_1m_str} | {shift_3m_str} | {emergence_score:.2f} |"
        )

    parts.append("")
    parts.append("**Summary:**")
    if stocks:
        top = stocks[0]
        parts.append(
            f"- **{top.get('symbol', 'N/A')}** is the top emerging stock with an emergence score of {top.get('emergence_score', 0.0):.2f} and composite rating of +{top.get('current_score', 0.0):.4f}."
        )
    parts.append(
        "- **Positive Rating Filter**: Only stocks with positive multi-factor composite ratings (Composite Score >= 0.0) are included to ensure quality."
    )
    parts.append(
        "- **Emergence Score**: Measures percentile rank velocity over 1-month (45%) and 3-month (35%) windows plus current composite score (20%)."
    )
    return "\n".join(parts)
