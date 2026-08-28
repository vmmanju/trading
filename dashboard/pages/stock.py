import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import select

from app.database import get_db_context
from app.models import Factor, Score, Stock
from dashboard.core.data_cache import (
    RISK_MAP,
    _cached_analyze_stock_stop_loss,
    _cached_analyze_universe_stop_loss,
)
from dashboard.utils.formatters import _add_display_scores, _recommendation_color
from services.portfolio import get_latest_scoring_date, load_ranked_stocks
from services.recommendation import generate_recommendation, get_stock_signal


def render_stock_mode() -> None:
    st.subheader("Stock recommendation mode")
    risk_ui = st.session_state.risk_profile
    risk_backend = RISK_MAP.get(risk_ui, "moderate")

    symbol = st.text_input("Stock symbol", value="", placeholder="e.g. RELIANCE.NS").strip()
    if not symbol:
        st.caption("Enter a symbol and press Enter.")
        _render_stock_mode_footer()
        return

    signal = get_stock_signal(symbol)
    if signal is None:
        st.error(f"No data for symbol: {symbol}")
        _render_stock_mode_footer()
        return

    rec_dict = generate_recommendation(signal, risk_profile=risk_backend)

    stock_id = None
    factor_vals = {}
    df_trend = pd.DataFrame()

    with get_db_context() as db:
        stock_id = db.execute(select(Stock.id).where(Stock.symbol == symbol)).scalars().first()

        if stock_id:
            latest_score_date = (
                db.execute(
                    select(Score.date)
                    .where(Score.stock_id == stock_id)
                    .order_by(Score.date.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )

            if latest_score_date:
                frow = db.execute(
                    select(
                        Factor.momentum_score,
                        Factor.quality_score,
                        Factor.value_score,
                        Factor.volatility_score,
                    ).where(Factor.stock_id == stock_id, Factor.date == latest_score_date)
                ).first()
                if frow:
                    factor_vals = {
                        "Momentum": frow[0] or 0,
                        "Quality": frow[1] or 0,
                        "Value": frow[2] or 0,
                        "Low-Vol Z": frow[3] or 0,
                    }

            start = st.session_state.start_date
            end = st.session_state.end_date
            trend_rows = db.execute(
                select(Score.date, Score.composite_score)
                .where(
                    Score.stock_id == stock_id,
                    Score.date >= start,
                    Score.date <= end,
                )
                .order_by(Score.date)
            ).all()
            if trend_rows:
                df_trend = pd.DataFrame(trend_rows, columns=["date", "composite_score"])

    rec_text = rec_dict.get("recommendation", "Hold")
    color = _recommendation_color(rec_text)
    st.markdown(
        f'### Recommendation: <span style="color: {color}; font-weight: bold;">{rec_text}</span>',
        unsafe_allow_html=True,
    )
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Conviction", rec_dict.get("conviction", ""))
    col2.metric("Rank", signal.get("rank", "—"))

    f_score = rec_dict.get("final_stock_score", signal.get("composite_score", 0))
    col3.metric("Final Score", f"{f_score:.3f}")

    sls_score = rec_dict.get("stop_loss_score", 50.0)
    col4.metric("Stop Risk", f"{sls_score:.1f}/100")

    alloc_range = rec_dict.get("suggested_allocation_range", (0, 0))
    st.caption(f"Suggested allocation range: {alloc_range[0]:.1%} – {alloc_range[1]:.1%}")

    with st.expander("Factor breakdown"):
        if not factor_vals:
            factor_vals = {
                "Momentum": signal.get("momentum_score") or 0,
                "Quality": 0,
                "Value": 0,
                "Low-Vol Z": signal.get("volatility_score") or 0,
            }
        fig = go.Figure(data=[go.Bar(x=list(factor_vals.keys()), y=list(factor_vals.values()))])
        fig.update_layout(title="Factor scores (z-score)", yaxis_title="Score")
        st.plotly_chart(fig, use_container_width=True)

    with st.expander("Risk Responsiveness"):
        rrc = signal.get("rrc_score", 50.0)
        fig_rrc = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=rrc,
                domain={"x": [0, 1], "y": [0, 1]},
                title={"text": "RRC Score"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "darkblue"},
                    "steps": [
                        {"range": [0, 40], "color": "lightcoral"},
                        {"range": [40, 60], "color": "lightyellow"},
                        {"range": [60, 100], "color": "lightgreen"},
                    ],
                },
            )
        )
        fig_rrc.update_layout(height=250, margin=dict(l=20, r=20, t=30, b=20))
        st.plotly_chart(fig_rrc, use_container_width=True)

        st.markdown("**Stress-Period Behavior Summary**")
        if rrc > 60:
            st.success(
                "This stock adapts well during volatility spikes. It shows positive correlation drift and speedy recovery traits."
            )
        elif rrc < 40:
            st.error(
                "This stock shows delayed or weak response to rising risk. High drawdown risk during systematic stress."
            )
        else:
            st.info("This stock has a neutral responsiveness to market volatility spikes.")

    with st.expander("Score trend"):
        if not df_trend.empty:
            fig = go.Figure(
                data=[
                    go.Scatter(
                        x=df_trend["date"], y=df_trend["composite_score"], mode="lines+markers"
                    )
                ]
            )
            fig.update_layout(
                title="Composite score over time", xaxis_title="Date", yaxis_title="Score"
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No historical score trend available for selected date range.")

    with st.expander("Risk context"):
        st.write("**Regime:**", signal.get("regime", "—"))
        st.write("**Risk commentary:**", rec_dict.get("risk_commentary", ""))
        st.write("**Explanation:**", rec_dict.get("explanation", ""))

    if stock_id:
        st.divider()
        st.markdown("#### Stop-Loss Risk Diagnostics")
        latest_date = get_latest_scoring_date()
        if latest_date:
            sls_profile = _cached_analyze_stock_stop_loss(latest_date, stock_id)
            if sls_profile:
                sl_score = sls_profile.get("stop_loss_score", 0.0)
                sl_risk = sls_profile.get("risk_level", "Unknown")

                if sl_score >= 80:
                    sl_color = "red"
                    st.error(
                        f"🚨 CRITICAL DOWNSIDE RISK (SLS = {sl_score:.1f}). Immediate Exit Subroutine Triggered."
                    )
                elif sl_score >= 70:
                    sl_color = "orange"
                    if sl_score > 75:
                        st.warning(
                            f"⚠️ High Stop-Loss Risk detected (SLS = {sl_score:.1f}). Consider reducing exposure."
                        )
                elif sl_score >= 40:
                    sl_color = "gold"
                else:
                    sl_color = "green"

                col_g1, col_g2, col_g3 = st.columns([1, 1, 1.5])

                with col_g1:
                    fig_gauge = go.Figure(
                        go.Indicator(
                            mode="gauge+number",
                            value=sl_score,
                            title={"text": "SLS Score", "font": {"size": 14}},
                            gauge={
                                "axis": {
                                    "range": [0, 100],
                                    "tickwidth": 1,
                                    "tickcolor": "darkblue",
                                },
                                "bar": {"color": sl_color},
                                "steps": [
                                    {"range": [0, 40], "color": "rgba(0, 255, 0, 0.1)"},
                                    {"range": [40, 70], "color": "rgba(255, 215, 0, 0.1)"},
                                    {"range": [70, 80], "color": "rgba(255, 165, 0, 0.1)"},
                                    {"range": [80, 100], "color": "rgba(255, 0, 0, 0.1)"},
                                ],
                            },
                        )
                    )
                    fig_gauge.update_layout(height=180, margin=dict(t=40, b=10, l=20, r=20))
                    st.plotly_chart(fig_gauge, use_container_width=True)

                with col_g2:
                    comps = sls_profile.get("components", {})
                    st.metric("Risk Level", sl_risk)
                    st.metric("Current Drawdown", f"{sls_profile.get('raw_drawdown', 0):.2%}")
                    st.metric(
                        "Suggested Stop Trigger", f"₹ {sls_profile.get('trigger_threshold', 0):.2f}"
                    )
                    st.metric(
                        "Regime Multiplier",
                        "High" if comps.get("regime_stress_score", 0) > 0 else "Low",
                    )

                with col_g3:
                    if comps:
                        fig_bar = go.Figure(
                            go.Bar(
                                x=list(comps.values()),
                                y=["Drawdown", "Volatility Z", "Momentum", "Error Bias", "Regime"],
                                orientation="h",
                                marker_color=sl_color,
                            )
                        )
                        fig_bar.update_layout(
                            title="Component Breakdown (0-100 scale)",
                            height=180,
                            margin=dict(t=30, b=20, l=10, r=20),
                            xaxis=dict(range=[0, 100]),
                        )
                        st.plotly_chart(fig_bar, use_container_width=True)

    _render_stock_mode_footer()


def _render_stock_mode_footer() -> None:
    from dashboard.pages.research import render_error_calibration_section

    st.divider()
    st.subheader("🏆 Top 10 Ranked Stocks")
    st.caption("Cross-sectional rank across all factors. Based on latest scoring date.")

    latest_date = get_latest_scoring_date()
    if not latest_date:
        st.info("No scoring date found. Run the data update script first.")
        return

    all_top = load_ranked_stocks(latest_date)
    if all_top.empty:
        st.info("No ranking data available for the latest date.")
        return

    nse_top = all_top[all_top["symbol"].str.endswith(".NS")].nsmallest(10, "rank").copy()
    nasdaq_top = all_top[~all_top["symbol"].str.endswith(".NS")].nsmallest(10, "rank").copy()

    tab1, tab2 = st.tabs(["🇮🇳 NSE (India)", "🇺🇸 NASDAQ (US)"])

    def _color_risk_level(val):
        if val == "Low":
            return "background-color: #d4edda; color: #155724"
        elif val == "Medium":
            return "background-color: #fff3cd; color: #856404"
        elif val == "High":
            return "background-color: #f8d7da; color: #721c24"
        return ""

    def _render_top_table(df, key_prefix):
        if df.empty:
            st.info("No stocks found for this market.")
            return

        df = _add_display_scores(df)
        display_cols = ["rank", "symbol", "composite_display_score", "vol_risk_display_score"]

        show_risk = st.button(
            f"🔍 Analyze Risk Metrics - {key_prefix}", key=f"btn_enrich_{key_prefix}"
        )

        if show_risk or st.session_state.get(f"{key_prefix}_risk_loaded"):
            st.session_state[f"{key_prefix}_risk_loaded"] = True
            with st.spinner("Analyzing risk..."):
                stock_ids = df["stock_id"].astype(int).tolist()
                try:
                    sls_profiles = _cached_analyze_universe_stop_loss(latest_date, stock_ids)
                    risk_levels = [
                        sls_profiles.get(sid, {}).get("risk_level", "Unknown") for sid in stock_ids
                    ]
                    df["Risk Level"] = risk_levels
                    display_cols.append("Risk Level")
                except Exception as e:
                    st.error(f"Risk analysis failed: {e}")

        df_disp = df[display_cols].copy()
        df_disp.rename(
            columns={
                "rank": "Rank",
                "symbol": "Symbol",
                "composite_display_score": "Score",
                "vol_risk_display_score": "Risk",
            },
            inplace=True,
        )

        st.dataframe(
            df_disp.style.map(
                _color_risk_level, subset=["Risk Level"] if "Risk Level" in df_disp.columns else []
            ),
            use_container_width=True,
            hide_index=True,
        )
        st.caption(f"Latest scoring: {latest_date}")

    with tab1:
        _render_top_table(nse_top, "nse")
    with tab2:
        _render_top_table(nasdaq_top, "nasdaq")

    st.divider()
    render_error_calibration_section()
