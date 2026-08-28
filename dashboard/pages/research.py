import math
from datetime import date as _date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.core.data_cache import (
    _cached_error_calibration,
    _cached_lightweight_analysis,
    _cached_regime_analysis,
    _cached_walk_forward,
    _cached_weight_sensitivity,
)
from dashboard.utils.formatters import _interp_text
from services.auto_diversified_portfolio import STRATEGY_AUTO_HYBRID


def render_error_calibration_section() -> None:
    """Render the '🔬 Model Error Calibration' expander inside Stock Mode and Research Mode."""
    _INTERVAL_MONTHS = 6
    FACTOR_NICE = {
        "momentum": "Momentum",
        "quality": "Quality",
        "value": "Value",
        "volatility": "Volatility",
    }

    with st.expander("🔬 Model Error Calibration", expanded=False):
        calib = _cached_error_calibration()
        source = calib.get("calibration_source", "none")

        if source == "none":
            st.warning(
                "No calibration record found in the database yet. "
                "Click **▶ Run Calibration** to compute error coefficients over the "
                "last 5 years. This may take a minute."
            )
            if st.button("▶ Run Calibration Now", key="calib_run_btn"):
                with st.spinner("Running 5-year error model calibration…"):
                    try:
                        from services.error_model import update_error_model_if_due

                        result = update_error_model_if_due(
                            current_date=_date.today(),
                            force=True,
                        )
                        status = result.get("updated", False)
                        if status:
                            st.success(
                                f"✅ Calibration complete!  "
                                f"N={result.get('n_observations', '?')}  "
                                f"R²={result.get('r_squared', float('nan')):.4f}"
                            )
                            _cached_error_calibration.clear()
                        else:
                            reason = result.get("reason", "unknown")
                            st.error(
                                f"Calibration did not complete: {reason}. "
                                "Check that you have at least 30 months of price and "
                                "score data in the database."
                            )
                    except Exception as _ce:
                        st.error(f"Calibration failed: {_ce}")
            return

        win_start = calib.get("window_start")
        win_end = calib.get("window_end")
        r2 = calib.get("r_squared", float("nan"))
        n_obs = calib.get("n_observations", 0)
        intercept = calib.get("intercept", float("nan"))
        blend_w = calib.get("blend_weight", float("nan"))
        coefs = calib.get("coefficients") or {}

        today = _date.today()
        is_stale = False
        next_update: _date | None = None
        if win_end:
            ny = win_end.year + (win_end.month + _INTERVAL_MONTHS - 1) // 12
            nm = (win_end.month + _INTERVAL_MONTHS - 1) % 12 + 1
            try:
                next_update = _date(ny, nm, min(win_end.day, 28))
            except ValueError:
                next_update = _date(ny, nm, 28)
            months_elapsed = (today.year - win_end.year) * 12 + (today.month - win_end.month)
            is_stale = months_elapsed >= _INTERVAL_MONTHS

        if is_stale:
            st.warning(
                f"⚠️ Calibration is **{months_elapsed} months** old (last updated {win_end}). "
                f"Next update was due on **{next_update}**. Consider triggering a manual recalibration."
            )
        else:
            st.success(
                "✅ Calibration is current.  "
                + (f"Next scheduled update: **{next_update}**" if next_update else "")
            )

        st.markdown("##### Calibration Window & Diagnostics")
        mc1, mc2, mc3, mc4, mc5 = st.columns(5)
        mc1.metric("Window Start", str(win_start) if win_start else "—")
        mc2.metric("Window End", str(win_end) if win_end else "—")
        mc3.metric(
            "R²",
            f"{r2:.4f}" if not (r2 is None or (isinstance(r2, float) and math.isnan(r2))) else "—",
        )
        mc4.metric("Observations (n)", str(n_obs) if n_obs else "—")
        mc5.metric(
            "Blend weight (w)",
            (
                f"{blend_w:.2f}"
                if not (blend_w is None or (isinstance(blend_w, float) and math.isnan(blend_w)))
                else "—"
            ),
        )

        intercept_str = (
            f"{intercept:+.6f}"
            if not (intercept is None or (isinstance(intercept, float) and math.isnan(intercept)))
            else "—"
        )
        icol = (
            "🟢"
            if (
                intercept is not None
                and not (isinstance(intercept, float) and math.isnan(intercept))
                and intercept >= 0
            )
            else "🔴"
        )
        st.markdown(f"**Intercept (β₀):** `{intercept_str}` {icol}")

        st.divider()

        st.markdown("##### Factor Coefficients β")
        labels, values, colours = [], [], []
        for fkey, fname in FACTOR_NICE.items():
            v = coefs.get(fkey)
            if v is None or (isinstance(v, float) and math.isnan(v)):
                v = 0.0
            labels.append(fname)
            values.append(float(v))
            colours.append("#4CAF50" if v >= 0 else "#F44336")

        fig_bar = go.Figure(
            go.Bar(
                x=labels,
                y=values,
                marker_color=colours,
                text=[f"{v:+.6f}" for v in values],
                textposition="outside",
                hovertemplate="%{x}<br>β = %{y:.6f}<extra></extra>",
            )
        )
        fig_bar.update_layout(
            title="Coefficient Magnitudes (β per factor)",
            yaxis_title="Coefficient value",
            xaxis_title="Factor",
            yaxis_zeroline=True,
            yaxis_zerolinecolor="#888",
            height=350,
            margin=dict(t=40, b=20, l=0, r=0),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_bar, use_container_width=True)

        st.markdown("##### Interpretation")
        for fkey, fname in FACTOR_NICE.items():
            v = coefs.get(fkey)
            if v is None or (isinstance(v, float) and math.isnan(v)):
                v = 0.0
            pct = abs(float(v))
            if float(v) > 1e-6:
                badge = '<span style="background:#1b5e20;color:#a5d6a7;padding:2px 8px;border-radius:4px;font-size:12px">▲ Positive bias</span>'
            elif float(v) < -1e-6:
                badge = '<span style="background:#b71c1c;color:#ef9a9a;padding:2px 8px;border-radius:4px;font-size:12px">▼ Negative bias</span>'
            else:
                badge = '<span style="background:#37474f;color:#cfd8dc;padding:2px 8px;border-radius:4px;font-size:12px">≈ Neutral</span>'

            interp = _interp_text(fkey, float(v))
            st.markdown(
                f"**{fname}** &nbsp; `β = {float(v):+.6f}` &nbsp; {badge}  \n" f"→ _{interp}_",
                unsafe_allow_html=True,
            )

        st.divider()
        st.caption(
            f"Calibration source: `{source}` &nbsp;|&nbsp; "
            f"Blend weight w={blend_w:.2f} means posterior = w×new + (1−w)×prior. &nbsp;|&nbsp; "
            f"Last DB write: {win_end}"
        )


def render_research_mode() -> None:
    st.subheader("Institutional Model Governance & Research Console")
    strategy = st.session_state.strategy
    top_n = st.session_state.top_n
    start = st.session_state.start_date
    end = st.session_state.end_date
    selected = st.session_state.get("selected_stocks") or None
    regime_mode = st.session_state.get("regime_mode", "static")

    _param_key = (strategy, top_n, str(start), str(end), str(sorted(selected or [])))

    _lw_key = "rm_lw_result"
    _lw_pkey = "rm_lw_param_key"
    if st.session_state.get(_lw_pkey) != _param_key:
        st.session_state.pop(_lw_key, None)

    if st.session_state.get(_lw_key) is None:
        st.info(
            "Click **▶ Run Governance Analysis** to compile lightweight portfolio metrics for the current settings."
        )
        if not st.button("▶ Run Governance Analysis", key="btn_run_governance"):
            portfolio_results = {}
            base_res = None
        else:
            with st.spinner("Compiling Lightweight Metrics..."):
                base_res = _cached_lightweight_analysis(
                    strategy,
                    top_n,
                    start,
                    end,
                    selected,
                    regime_mode,
                    st.session_state.use_multiprocessing,
                )
            st.session_state[_lw_key] = base_res
            st.session_state[_lw_pkey] = _param_key
    else:
        base_res = st.session_state[_lw_key]

    portfolio_results = {}
    if base_res and "Current Model" in base_res:
        cm = base_res["Current Model"]
        portfolio_results["metrics"] = cm.get("metrics", {})
        portfolio_results["ratings"] = cm.get("ratings", {})
        portfolio_results["avg_pairwise_corr"] = cm.get("avg_pairwise_corr", 0.5)
        portfolio_results["rrc_score"] = cm.get("rrc_score", 50.0)
        portfolio_results["warnings"] = cm.get("warnings", [])

    if base_res is None:
        return

    _wf_key = "rm_wf_result"
    _wf_pkey = "rm_wf_param_key"
    if st.session_state.get(_wf_pkey) != _param_key:
        st.session_state.pop(_wf_key, None)
    wf_data = st.session_state.get(_wf_key)
    if wf_data is not None:
        portfolio_results["walk_forward"] = wf_data

    _ws_key = "rm_ws_result"
    _ws_pkey = "rm_ws_param_key"
    if st.session_state.get(_ws_pkey) != _param_key:
        st.session_state.pop(_ws_key, None)
    ws_data = st.session_state.get(_ws_key)
    if ws_data is not None:
        portfolio_results["sensitivity"] = ws_data

    _rg_key = "rm_rg_result"
    _rg_pkey = "rm_rg_param_key"
    if st.session_state.get(_rg_pkey) != _param_key:
        st.session_state.pop(_rg_key, None)
    rg_data = st.session_state.get(_rg_key)
    if rg_data is not None:
        portfolio_results["regime"] = rg_data

    from services.model_governance import (
        compute_model_governance_score,
        run_conservative_bias_check,
        run_overfitting_diagnostics,
    )

    is_hybrid = str(strategy).lower() == STRATEGY_AUTO_HYBRID.lower()

    if is_hybrid:
        overfit = run_overfitting_diagnostics(portfolio_results)
        conservative = run_conservative_bias_check(portfolio_results)
        stability = portfolio_results.get("ratings", {}).get("stability_score", 50.0)
        gov_score_val = compute_model_governance_score(overfit, conservative, stability)
        gov_score_text = f"{gov_score_val:.1f} / 100"
    else:
        overfit = {"overfitting_risk": "N/A", "flags": [], "metrics": {}}
        conservative = {"conservative_bias": False, "classification": "N/A", "flags": []}
        gov_score_text = "N/A (Check Hybrid Strategy)"

    st.markdown(f"### Governance Health Score: **{gov_score_text}**")

    left_panel, right_panel = st.columns([1, 1])

    with left_panel:
        st.markdown("#### Research Tests")

        o_status = overfit["overfitting_risk"] if is_hybrid else "na"
        o_color = (
            "🟢"
            if o_status == "Low"
            else "🟡" if o_status == "Moderate" else "🔴" if o_status == "High" else "⚪"
        )
        with st.expander(f"{o_color} Overfitting Diagnostics"):
            st.write(f"**Risk Level:** {o_status}")
            if is_hybrid and overfit.get("flags"):
                for f in overfit["flags"]:
                    st.write(f"- {f}")
            elif is_hybrid:
                st.write("- No critical overfitting flags detected.")
            else:
                st.info(
                    "Switch Global Strategy to 'Auto Diversified Hybrid' to enable governance scoring."
                )

        c_status = conservative["classification"] if is_hybrid else "na"
        c_color = "🔴" if (conservative.get("conservative_bias") and is_hybrid) else "🟢"
        if not is_hybrid:
            c_color = "⚪"

        with st.expander(f"{c_color} Conservative Bias Check"):
            st.write(f"**Classification:** {c_status}")
            if is_hybrid:
                if conservative.get("flags"):
                    for f in conservative["flags"]:
                        st.write(f"- {f}")
                else:
                    st.write("- Model is balanced.")
            else:
                st.info(
                    "Switch Global Strategy to 'Auto Diversified Hybrid' to enable governance scoring."
                )

        with st.expander("Walk-Forward Gap"):
            if wf_data is not None:
                gap = (wf_data["train_Sharpe"] - wf_data["test_Sharpe"]).mean()
                wf_color = "🔴" if gap > 1.0 else "🟢"
                st.write(f"{wf_color} **Mean Gap:** {gap:.2f}")
                st.dataframe(wf_data, use_container_width=True)
            else:
                st.info("Heavy computation. Click below to run advanced analysis.")

        with st.expander("Sensitivity Stability"):
            if ws_data is not None:
                sharpes = ws_data["Sharpe"].values
                chg = (
                    (sharpes.max() - sharpes.min()) / abs(sharpes.max()) if sharpes.max() > 0 else 0
                )
                s_color = "🔴" if chg > 0.25 else "🟢"
                st.write(f"{s_color} **Sharpe Variation:** {chg*100:.1f}%")
                fig = go.Figure(
                    data=[
                        go.Scatter(
                            x=ws_data["momentum_weight"], y=ws_data["Sharpe"], mode="lines+markers"
                        )
                    ]
                )
                fig.update_layout(
                    xaxis_title="Momentum weight",
                    yaxis_title="Sharpe",
                    height=200,
                    margin=dict(l=0, r=0, t=20, b=0),
                )
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Heavy computation. Click below to run advanced analysis.")

        with st.expander("Regime Robustness"):
            if rg_data is not None:
                h_cagr = rg_data.get("cagr_high_vol", 0)
                l_cagr = rg_data.get("cagr_low_vol", 0)
                st.write(f"**High Vol CAGR:** {h_cagr:.2%}")
                st.write(f"**Low Vol CAGR:** {l_cagr:.2%}")
            else:
                st.info("Heavy computation. Click below to run advanced analysis.")

        st.markdown("##### Advanced Analysis Controls")
        if st.button("▶ Run Heavy Analysis (Walk-Forward, Sensitivity, Regime)", key="btn_heavy"):
            with st.spinner("Executing Heavy Diagnostics..."):
                wf = _cached_walk_forward(
                    strategy,
                    top_n,
                    start,
                    end,
                    selected_symbols=selected,
                    use_multiprocessing=st.session_state.use_multiprocessing,
                )
                st.session_state[_wf_key] = wf
                st.session_state[_wf_pkey] = _param_key

                ws = _cached_weight_sensitivity(
                    strategy,
                    top_n,
                    selected_symbols=selected,
                    use_multiprocessing=st.session_state.use_multiprocessing,
                )
                st.session_state[_ws_key] = ws
                st.session_state[_ws_pkey] = _param_key

                rg = _cached_regime_analysis(strategy, top_n, selected_symbols=selected)
                st.session_state[_rg_key] = rg
                st.session_state[_rg_pkey] = _param_key
                st.rerun()

    with right_panel:
        st.markdown("#### Factor Analytics & Interpretation")
        m = portfolio_results.get("metrics", {})
        r = portfolio_results.get("ratings", {})

        d = {
            "Metric": [
                "Sharpe",
                "Volatility",
                "Max Drawdown",
                "Stability Score",
                "Composite Rating",
                "Beta",
                "Turnover",
                "Stop-Loss Score",
                "RRC",
            ],
            "Value": [
                f"{m.get('Sharpe', 0.0):.2f}" if m else "na",
                f"{m.get('Volatility', 0.0):.2%}" if m else "na",
                f"{m.get('MaxDrawdown', 0.0):.2%}" if m else "na",
                f"{r.get('stability_score', 0.0):.1f}/100" if r else "na",
                f"{r.get('composite_score', 0.0):.1f}/100" if r else "na",
                f"{m.get('Beta', 0.0):.2f}" if m else "na",
                f"{m.get('monthly_turnover', 0.0):.1%}" if m else "na",
                f"{r.get('stop_loss_score', 0.0):.1f}/100" if r else "na",
                f"{r.get('components', {}).get('rrc_component', 50.0):.1f}/100" if r else "na",
            ],
        }
        st.table(pd.DataFrame(d))

        st.markdown("##### Interpretation Ranges")
        st.caption("Sharpe: < 0.5 → Weak | 0.5–1 → Acceptable | 1–2 → Strong | > 2 → Exceptional")
        st.caption("Volatility: < 8% → Defensive | 8–15% → Moderate | 15–25% → Aggressive")
        st.caption("Stability Score: < 40 → Unstable | 40–70 → Moderate | > 70 → Strong")
        st.caption(
            "Composite Rating: < 60 → Weak | 60–75 → Acceptable | 75–90 → Strong | > 90 → Excellent"
        )

        st.markdown("##### Contextual Explanations")
        st.info(
            "- Sharpe > 2 with low stability may indicate overfitting.\n- Low volatility + low CAGR suggests conservative bias.\n- High RRC improves resilience during regime shifts."
        )

    st.divider()
    col_n1, col_n2, col_n3 = st.columns([3, 1, 1])
    with col_n1:
        st.markdown("### Automatic N Selection")
    with col_n2:
        run_n = st.button("Load N", key="load_n")
    with col_n3:
        force_n = st.button("Force Recompute (N)", key="force_n")

    if run_n or force_n:
        with st.spinner("Loading optimal portfolio breadth (N)..."):
            from services.auto_n_selector import update_optimal_n_if_due

            n_res = update_optimal_n_if_due(
                as_of_date=end,
                min_score=st.session_state.get("hybrid_min_score", 0.0),
                max_corr=st.session_state.get("hybrid_max_corr", 0.80),
                regime_mode=st.session_state.get("regime_mode", "volatility_targeting"),
                risk_profile=st.session_state.get("risk_profile", "medium"),
                force=force_n,
                user_id=st.session_state.get("user_id"),
            )
            st.session_state["_auto_n_result"] = n_res
    else:
        n_res = st.session_state.get("_auto_n_result")
        if not n_res:
            st.info(
                "Automatic N selection is available on demand. Click **Load N** to use cached calibration, or **Force Recompute (N)** for a fresh run."
            )
            st.divider()
            render_error_calibration_section()
            return

    n_star = n_res.get("optimal_n", 15)
    df_eval = n_res.get("evaluation_table", pd.DataFrame())
    diag = n_res.get("diagnostics", {})

    col_nl, col_nr = st.columns([1, 1.5])
    with col_nl:
        st.markdown(f"**Selected Optimal N:** `{n_star}`")
        if n_res.get("calibration_source") == "cached":
            st.caption(f"Last updated: {n_res.get('last_run_date', 'Unknown')} (Cached)")
        else:
            st.caption("Status: Computed Fresh")

        st.markdown("#### Diagnostics")
        st.write(f"- Concentration Flag: {'🔴 Yes' if diag.get('concentration_flag') else '🟢 No'}")
        st.write(f"- Overfit Risk Flag: {'🔴 Yes' if diag.get('overfit_flag') else '🟢 No'}")
        st.write(
            f"- Regime Adjustment Applied: {'Yes' if diag.get('regime_adjustment_applied') else 'No'}"
        )
        st.write(f"- Regime Note: *{diag.get('regime_note', 'Normal')}*")
        if diag.get("stability_guardrail_triggered"):
            st.warning(
                "⚠️ **Stability Guardrail Triggered:** Increased N above mathematical peak to ensure robustness."
            )

    with col_nr:
        st.markdown("#### Benefit vs N Curve")
        if not df_eval.empty and "n" in df_eval.columns:
            _fig_n = go.Figure()
            _fig_n.add_trace(
                go.Scatter(
                    x=df_eval["n"],
                    y=df_eval.get("PortfolioBenefit", []),
                    mode="lines+markers",
                    name="Net Benefit",
                    line=dict(width=3),
                )
            )
            _fig_n.add_trace(
                go.Scatter(
                    x=df_eval["n"],
                    y=df_eval.get("sharpe_normalized", []),
                    mode="lines+markers",
                    line=dict(dash="dot", width=1),
                    name="Norm Sharpe",
                )
            )
            _fig_n.add_trace(
                go.Scatter(
                    x=df_eval["n"],
                    y=df_eval.get("diversification_score", []),
                    mode="lines+markers",
                    line=dict(dash="dot", width=1),
                    name="Diversification",
                )
            )

            _fig_n.add_vline(
                x=n_star,
                line_width=2,
                line_dash="dash",
                line_color="green",
                annotation_text=f"  N*={n_star}",
            )
            _fig_n.update_layout(
                xaxis_title="Number of Stocks (N)",
                yaxis_title="Score / Benefit",
                height=300,
                margin=dict(l=0, r=0, t=30, b=0),
                hovermode="x unified",
            )
            st.plotly_chart(_fig_n, use_container_width=True)

            st.caption(
                "**Interpretation:** Selects maximum benefit. If curve is very steep, it's highly sensitive to concentration. If flat, shows stable diversification."
            )
        else:
            st.warning("No valid evaluation data to display.")

    st.divider()
    render_error_calibration_section()
