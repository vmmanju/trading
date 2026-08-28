import time
from datetime import date as _date_cls
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from dashboard.core.data_cache import _get_score_date_range
from dashboard.utils.formatters import _log_execution_time
from services import portfolio_comparison as pc
from services import sector_analytics as sa
from services.auto_diversified_portfolio import STRATEGY_AUTO_HYBRID
from services.backtest import STRATEGY_EQUAL_WEIGHT


def render_portfolio_comparison() -> None:
    st.subheader("Portfolio Comparison Lab")
    user_defs = st.session_state.get("user_portfolios", [])
    if not user_defs:
        st.info("Create up to 5 portfolios in the sidebar to begin comparison.")
        st.caption(
            "Expand a portfolio in the sidebar, pick stocks and settings, then come back here and click 'Run comparison'."
        )
        return

    pc_run = st.session_state.get("_pc_run", False)
    pc_auto = st.session_state.get("_pc_auto", False)
    if not pc_run and not pc_auto:
        st.info("Ready to run comparison. Add stocks to portfolios and click 'Run comparison'.")
        c_run, c_auto = st.columns([2, 1])
        if c_run.button("Run comparison"):
            st.session_state["_pc_run"] = True
            pc_run = True
        pc_auto = c_auto.checkbox("Auto-run on changes", value=False, key="_pc_auto")
        if not pc_run and not pc_auto:
            return

    ups = []
    for p in user_defs:
        ups.append(
            pc.UserPortfolio(
                name=p.get("name", "Unnamed"),
                symbols=p.get("symbols", []),
                strategy=p.get("strategy", STRATEGY_EQUAL_WEIGHT),
                regime_mode=p.get("regime_mode", "static"),
                top_n=p.get("top_n", 5),
            )
        )

    _hybrid_name = "Auto Diversified Hybrid"
    if st.session_state.get("include_hybrid_portfolio"):
        ups.append(
            pc.UserPortfolio(
                name=_hybrid_name,
                symbols=[],
                strategy=STRATEGY_AUTO_HYBRID,
                regime_mode="volatility_targeting",
                top_n=st.session_state.get("hybrid_top_n", 15),
            )
        )

    start = st.session_state.start_date
    end = st.session_state.end_date

    with st.spinner("Backtesting portfolios…"):
        t0 = time.time()
        results = pc.backtest_user_portfolios(
            ups, start, end, use_multiprocessing=st.session_state.use_multiprocessing
        )
        _log_execution_time("Backtest User Portfolios", t0)

    if not results:
        st.warning("No backtest results. Check your portfolio definitions and date range.")
        return

    from services.portfolio_rating import grade_colour as _gc

    full_r = pc.compute_full_ratings(results, meta_result=None)
    ratings = full_r["ratings"]
    top_name = full_r["top_name"]
    rated_df = full_r["rated_df"]

    st.markdown("**Section 1 – Composite Rating Table**")

    if top_name:
        top_r = ratings.get(top_name, {})
        top_sc = top_r.get("composite_score", 0)
        top_gr = top_r.get("grade", "")
        badge_col = _gc(top_gr)
        st.markdown(
            f"<div style='background:linear-gradient(90deg,#1e293b,#0f172a);border-radius:10px;"
            f"padding:14px 20px;margin-bottom:12px;border-left:5px solid {badge_col};'>"
            f"<span style='font-size:22px'>🏆</span>"
            f" <b style='color:{badge_col};font-size:18px'>{top_name}</b>"
            f"<span style='color:#94a3b8;font-size:14px'> ranked #1 with composite score "
            f"<b style='color:white'>{top_sc:.1f}/100 ({top_gr})</b></span></div>",
            unsafe_allow_html=True,
        )

    rows = []
    for name, v in results.items():
        m = v.get("metrics", {})
        warn = ", ".join(v.get("warnings", [])) if v.get("warnings") else ""
        r = ratings.get(name, {})
        sc = r.get("composite_score", 0.0)
        gr = r.get("grade", "—")
        rnk = r.get("rank", "—")
        stab = r.get("stability_score", v.get("stability", {}).get("stability_score", 0.0))
        sgr = r.get("stability_grade", "—")
        _mapped_u = next((u for u in ups if u.name == name), None)
        _top_n_val = _mapped_u.top_n if _mapped_u else "N/A"

        if _top_n_val == "auto" or (name == _hybrid_name and str(_top_n_val).lower() == "auto"):
            _metrics_n = v.get("metrics", {}).get("optimal_n")
            if _metrics_n is not None:
                _top_n_val = f"{_metrics_n} (Auto)"
        rows.append(
            {
                "Rank 🏅": rnk,
                "Portfolio": name,
                "N Used": str(_top_n_val),
                "CAGR": f"{m.get('CAGR', 0):.2%}",
                "Sharpe": f"{m.get('Sharpe', 0):.3f}",
                "Max DD": f"{m.get('Max Drawdown', 0):.2%}",
                "Calmar": f"{m.get('Calmar', 0):.3f}",
                "Stability 📊": f"{stab:.1f} ({sgr})",
                "RRC 📈": f"{r.get('components', {}).get('rrc_component', 50):.1f}/100",
                "Composite ⭐": f"{sc:.1f}/100",
                "Grade": gr,
                "Warnings": warn,
            }
        )

    df_comp = pd.DataFrame(rows).sort_values("Rank 🏅")
    st.dataframe(df_comp, use_container_width=True)

    with st.expander("🔍 Composite Rating Component Breakdown", expanded=False):
        comp_rows = []
        for name, r in ratings.items():
            comps = r.get("components", {})
            comp_rows.append(
                {
                    "Portfolio": name,
                    "Grade": r.get("grade", "—"),
                    "Composite": f"{r.get('composite_score', 0):.1f}",
                    "Sharpe (30%)": f"{comps.get('sharpe_component', 0):.1f}",
                    "Drawdown (20%)": f"{comps.get('drawdown_component', 0):.1f}",
                    "Stability (15%)": f"{comps.get('stability_component', 0):.1f}",
                    "Regime (10%)": f"{comps.get('regime_component', 0):.1f}",
                    "Diversif (15%)": f"{comps.get('diversif_component', 0):.1f}",
                    "RRC (10%)": f"{comps.get('rrc_component', 0):.1f}",
                }
            )
        if comp_rows:
            st.dataframe(pd.DataFrame(comp_rows), use_container_width=True)

        categories = ["Sharpe", "Drawdown", "Stability", "Regime", "Diversif", "RRC"]
        fig_radar = go.Figure()
        for name, r in ratings.items():
            comps = r.get("components", {})
            vals = [
                comps.get("sharpe_component", 0),
                comps.get("drawdown_component", 0),
                comps.get("stability_component", 0),
                comps.get("regime_component", 0),
                comps.get("diversif_component", 0),
            ]
            vals_closed = vals + [vals[0]]
            fig_radar.add_trace(
                go.Scatterpolar(
                    r=vals_closed,
                    theta=categories + [categories[0]],
                    fill="toself",
                    name=name,
                    opacity=0.5,
                )
            )
        fig_radar.update_layout(
            polar=dict(radialaxis=dict(visible=True, range=[0, 100])),
            showlegend=True,
            height=420,
            margin=dict(t=20, b=20),
            title="5-Component Rating Radar",
        )
        st.plotly_chart(fig_radar, use_container_width=True)

    st.markdown("**Section 2 – Equity Curve Overlay**")
    fig = make_subplots(specs=[[{"secondary_y": False}]])
    for name, v in results.items():
        eq = v.get("equity_curve")
        if eq is None or eq.empty:
            continue
        try:
            eq_dt = eq.copy()
            eq_dt["date"] = pd.to_datetime(eq_dt["date"])
            is_top = name == top_name
            fig.add_trace(
                go.Scatter(
                    x=eq_dt["date"],
                    y=eq_dt["cumulative_return"],
                    name=name + (" 🏆" if is_top else ""),
                    line=dict(width=3 if is_top else 1.5),
                )
            )
        except Exception:
            continue
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("**Section 3 – Correlation Heatmap**")
    corr, cov = pc.compute_portfolio_correlation(results)
    if corr is None:
        st.caption("Insufficient return series to compute correlations.")
    else:
        hm = go.Figure(
            data=go.Heatmap(
                z=corr.values, x=corr.columns, y=corr.index, colorscale="RdBu", zmin=-1, zmax=1
            )
        )
        hm.update_layout(title="Daily return correlation")
        st.plotly_chart(hm, use_container_width=True)

    st.markdown("**Section 4 – Rating Summary**")
    _summary_cols = [
        c
        for c in ["Rank 🏅", "Portfolio", "Composite ⭐", "Grade", "Stability 📊", "Warnings"]
        if c in df_comp.columns
    ]
    st.dataframe(df_comp[_summary_cols], use_container_width=True)

    st.markdown("**Meta Portfolio (Blended)**")
    with st.spinner("Constructing meta-portfolio…"):
        meta = pc.construct_meta_portfolio(
            results, portfolios=ups, start_date=start, end_date=end, user_ratings=ratings
        )

    weights = meta.get("weights", {})
    if weights:
        wdf = pd.DataFrame([{"Portfolio": k, "Weight": v} for k, v in weights.items()])
        st.table(wdf)
        mm = meta.get("meta_metrics", {})
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Meta CAGR", f"{mm.get('CAGR', 0):.2%}")
        c2.metric("Meta Sharpe", f"{mm.get('Sharpe', 0):.2f}")
        c3.metric("Meta Max Drawdown", f"{mm.get('Max Drawdown', 0):.2%}")
        c4.metric("Stop Risk Score", f"{meta.get('meta_stop_loss_score', 0):.1f}/100")

        meq = meta.get("meta_equity_curve")
        if meq is not None and not meq.empty:
            figm = go.Figure()
            try:
                meq_dt = meq.copy()
                meq_dt["date"] = pd.to_datetime(meq_dt["date"])
                figm.add_trace(
                    go.Scatter(
                        x=meq_dt["date"], y=meq_dt["cumulative_return"], name="Meta cumulative"
                    )
                )
                st.plotly_chart(figm, use_container_width=True)
            except Exception:
                st.caption("Could not render meta equity curve")

        winner = meta.get("winner", {})
        meta_score = meta.get("meta_stock_rating") or meta.get("meta_portfolio_rating") or 0.0
        best_name = winner.get("best_user_name")
        best_score = winner.get("best_user_score", 0.0)
        if winner.get("winner_type") == "meta":
            try:
                delta = float(meta_score) - float(best_score)
            except Exception:
                delta = 0.0
            st.success(
                f"Blended (meta) portfolio outperforms best user portfolio '{best_name}' by {delta:.3f} rating points."
            )
        else:
            st.info(
                f"Best user-defined portfolio is '{best_name}' with rating {best_score:.3f}. The blended portfolio does not outperform it."
            )

        stock_weights = meta.get("stock_weights")
        if stock_weights:
            try:
                sw_df = pd.DataFrame([{"Symbol": k, "Weight": v} for k, v in stock_weights.items()])
                st.markdown("**Meta Stock-level Allocation**")
                st.table(sw_df.sort_values("Weight", ascending=False).head(50))
            except Exception:
                pass
    else:
        st.caption("Meta-portfolio could not be constructed (insufficient data).")

    if st.session_state.get("include_hybrid_portfolio") and _hybrid_name in results:
        st.divider()
        st.markdown("**🤖 Auto Diversified Hybrid — Portfolio Detail**")
        from services.auto_diversified_portfolio import (
            _load_rebalance_state,
            build_diversified_hybrid_portfolio,
            rebalance_only_if_new_month,
        )
        from services.backtest import get_latest_score_date_on_or_before

        _h_top_n = st.session_state.get("hybrid_top_n", 15)
        _h_max_corr = st.session_state.get("hybrid_max_corr", 0.80)
        _h_min_score = st.session_state.get("hybrid_min_score", 0.0)

        _rs = _load_rebalance_state()
        _last_reb = _rs.get("last_rebalance_date", "Never")
        _history: list = _rs.get("history", [])

        _sc1, _sc2 = st.columns([3, 1])
        _sc1.info(
            f"📅 Last rebalance: **{_last_reb}**  |  Runs automatically when month changes on page load."
        )

        _today = _date_cls.today()
        _needs_rebalance = _last_reb == "Never" or (
            _last_reb != "Never"
            and (
                _date_cls.fromisoformat(_last_reb).year != _today.year
                or _date_cls.fromisoformat(_last_reb).month != _today.month
            )
        )
        if _needs_rebalance:
            st.warning(
                f"⚠️ A new month has started since the last rebalance ({_last_reb}). "
                "Click **🔄 Trigger Rebalance** below to run the monthly rebalance."
            )

        _bc1, _bc2, _ = st.columns([2, 2, 4])
        if _bc1.button(
            "🔄 Trigger Rebalance",
            key="hybrid_manual_reb",
            help="Rebalances if month has changed; no-op if already done this month",
        ):
            with st.spinner("Running monthly rebalance check…"):
                _man_result = rebalance_only_if_new_month(
                    top_n=_h_top_n,
                    max_corr=_h_max_corr,
                    min_score=_h_min_score,
                    user_id=st.session_state.get("user_id"),
                )
            if _man_result["status"] == "rebalanced":
                st.success(f"✅ {_man_result['message']}")
                _last_reb = str(_man_result["rebalanced_on"])
            elif _man_result["status"] == "skipped":
                st.info(f"ℹ️ {_man_result['message']}")
            else:
                st.error(f"❌ {_man_result['message']}")
            _rs = _load_rebalance_state()
            _history = _rs.get("history", [])

        if _bc2.button(
            "🔁 Force Rebalance",
            key="hybrid_force_reb",
            help="Force a fresh rebalance even if one already ran this month",
        ):
            with st.spinner("Forcing hybrid rebalance…"):
                _force_result = rebalance_only_if_new_month(
                    top_n=_h_top_n,
                    max_corr=_h_max_corr,
                    min_score=_h_min_score,
                    force=True,
                    user_id=st.session_state.get("user_id"),
                )
            if _force_result["status"] == "rebalanced":
                st.success(f"✅ {_force_result['message']}")
                _last_reb = str(_force_result["rebalanced_on"])
            else:
                st.error(f"❌ {_force_result['message']}")
            _rs = _load_rebalance_state()
            _history = _rs.get("history", [])

        if _history:
            with st.expander("📋 Rebalance history (last 36 months)", expanded=False):
                _hist_rows = [
                    {
                        "Date": h.get("date"),
                        "Build date": h.get("build_date"),
                        "Stocks": h.get("n_stocks"),
                        "Exp Vol": f"{h.get('expected_volatility', 0):.1%}",
                        "Exp Sharpe": f"{h.get('expected_sharpe', 0):.2f}",
                        "Forced": "✓" if h.get("forced") else "",
                        "Warnings": ", ".join(h.get("warnings", [])) or "—",
                    }
                    for h in reversed(_history)
                ]
                st.dataframe(pd.DataFrame(_hist_rows), use_container_width=True)

        _h_top_n = st.session_state.get("hybrid_top_n", 15)
        _h_max_corr = st.session_state.get("hybrid_max_corr", 0.80)
        _h_min_score = st.session_state.get("hybrid_min_score", 0.0)

        with st.spinner("Loading hybrid snapshot…"):
            try:
                _latest_score_d = get_latest_score_date_on_or_before(end)
                _snapshot = build_diversified_hybrid_portfolio(
                    as_of_date=_latest_score_d or end,
                    top_n=_h_top_n,
                    max_corr=_h_max_corr,
                    min_score=_h_min_score,
                )
            except Exception as _exc:
                _snapshot = None
                st.error(f"Hybrid snapshot failed: {_exc}")

        if _snapshot and _snapshot.get("selected_stocks"):
            _h_warn = _snapshot.get("warnings", [])
            if _h_warn:
                for _w in _h_warn:
                    st.warning(f"🚨 {_w}")

            _hc1, _hc2, _hc3 = st.columns(3)
            _hc1.metric("Selected stocks", len(_snapshot["selected_stocks"]))
            _hc2.metric("Expected Vol (ann.)", f"{_snapshot.get('expected_volatility', 0):.1%}")
            _hc3.metric("Expected Sharpe (est.)", f"{_snapshot.get('expected_sharpe', 0):.2f}")
            st.caption(
                f"Avg pairwise correlation: **{_snapshot.get('avg_pairwise_corr', 0):.2f}**  —  Snapshot date: `{_snapshot.get('rebalance_date')}`"
            )

            with st.expander("📊 Selected stocks & weights", expanded=True):
                _sw = _snapshot.get("weights", {})
                _syms = {int(sid): sym for sid, sym in _snapshot["selected_stocks"]}
                _rows = [
                    {"Symbol": _syms.get(int(sid), str(sid)), "Weight": f"{w:.3%}"}
                    for sid, w in sorted(_sw.items(), key=lambda x: x[1], reverse=True)
                ]
                st.dataframe(pd.DataFrame(_rows), use_container_width=True)

            with st.expander("📊 Weight distribution", expanded=False):
                _bar_syms = [
                    _syms.get(int(sid), str(sid))
                    for sid in sorted(_sw, key=lambda x: _sw[x], reverse=True)
                ]
                _bar_vals = [_sw[sid] for sid in sorted(_sw, key=lambda x: _sw[x], reverse=True)]
                _fig_bar = go.Figure(go.Bar(x=_bar_syms, y=_bar_vals, marker_color="#4CAF50"))
                _fig_bar.update_layout(
                    yaxis_tickformat=".1%",
                    xaxis_title="Symbol",
                    yaxis_title="Weight",
                    height=320,
                    margin=dict(t=20, b=10),
                )
                st.plotly_chart(_fig_bar, use_container_width=True)

            with st.expander("🔥 Correlation heatmap (selected stocks)", expanded=False):
                _h_eq = results[_hybrid_name].get("equity_curve")
                if _h_eq is not None and not _h_eq.empty:
                    _h_sid_list = [sid for sid, _ in _snapshot["selected_stocks"]]
                    from services.auto_diversified_portfolio import _load_returns_up_to

                    _h_ret = _load_returns_up_to(_h_sid_list, _latest_score_d or end)
                    if not _h_ret.empty and len(_h_ret.columns) >= 2:
                        _h_corr = _h_ret.rename(
                            columns={int(sid): sym for sid, sym in _snapshot["selected_stocks"]}
                        ).corr()
                        _fig_hm = go.Figure(
                            go.Heatmap(
                                z=_h_corr.values,
                                x=list(_h_corr.columns),
                                y=list(_h_corr.index),
                                colorscale="RdBu",
                                zmin=-1,
                                zmax=1,
                            )
                        )
                        _fig_hm.update_layout(
                            title="Pairwise return correlation", height=420, margin=dict(t=40, b=10)
                        )
                        st.plotly_chart(_fig_hm, use_container_width=True)
                    else:
                        st.caption("Insufficient return data for correlation heatmap.")
                else:
                    st.caption("No equity data available.")

            _h_stab = results[_hybrid_name].get("stability", {})
            if _h_stab and _h_stab.get("stability_score", 0) > 0:
                with st.expander("📈 Stability Score Breakdown", expanded=True):
                    _ss = _h_stab["stability_score"]
                    _sg = _h_stab.get("grade", "N/A")
                    _suf = _h_stab.get("data_sufficiency", "")

                    _stab_c1, _stab_c2, _stab_c3 = st.columns(3)
                    _stab_c1.metric("Stability Score", f"{_ss:.1f}/100")
                    _stab_c2.metric("Stability Grade", _sg)
                    _stab_c3.metric("Data", _suf.capitalize() if _suf else "—")

                    st.markdown("**Component breakdown**")
                    for _comp_name, _comp_val in _h_stab.get("components", {}).items():
                        _bar_col = (
                            "#22c55e"
                            if _comp_val >= 70
                            else "#f59e0b" if _comp_val >= 40 else "#ef4444"
                        )
                        st.markdown(
                            f"<div style='display:flex;align-items:center;gap:10px;margin-bottom:4px'>"
                            f"<span style='width:230px;font-size:13px'>{_comp_name}</span>"
                            f"<div style='flex:1;background:#e5e7eb;border-radius:4px;height:14px'>"
                            f"<div style='width:{_comp_val:.1f}%;background:{_bar_col};border-radius:4px;height:14px'></div></div>"
                            f"<span style='width:45px;text-align:right;font-size:13px'><b>{_comp_val:.1f}</b></span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )

                    _rm = _h_stab.get("rolling_metrics", pd.DataFrame())
                    if not _rm.empty and "rolling_sharpe" in _rm.columns:
                        _rs_data = _rm["rolling_sharpe"].dropna()
                        if len(_rs_data) > 0:
                            st.markdown("**Rolling 12-month Sharpe**")
                            _fig_rs = go.Figure()
                            _fig_rs.add_trace(
                                go.Scatter(
                                    x=_rs_data.index,
                                    y=_rs_data.values,
                                    mode="lines",
                                    name="Rolling Sharpe",
                                    line=dict(color="#6366f1", width=2),
                                    fill="tozeroy",
                                    fillcolor="rgba(99,102,241,0.1)",
                                )
                            )
                            _fig_rs.add_hline(y=0, line_dash="dot", line_color="gray")
                            _fig_rs.update_layout(
                                height=240, margin=dict(t=10, b=10), showlegend=False
                            )
                            st.plotly_chart(_fig_rs, use_container_width=True)

                    _summ = _h_stab.get("summary", {})
                    if _summ.get("regime_sharpe_high") is not None:
                        st.markdown("**Regime Sharpe comparison**")
                        _rg_c1, _rg_c2, _rg_c3 = st.columns(3)
                        _rg_c1.metric(
                            "High-vol Sharpe", f"{_summ.get('regime_sharpe_high', 0):.3f}"
                        )
                        _rg_c2.metric("Low-vol Sharpe", f"{_summ.get('regime_sharpe_low', 0):.3f}")
                        _rg_c3.metric(
                            "Gap", f"{_summ.get('regime_sharpe_gap', 0):.3f}", delta_color="inverse"
                        )
        else:
            st.info(
                "Hybrid portfolio could not be built — check that scores and price data exist for the selected date range."
            )

    with st.expander("📊 Sector Analysis", expanded=False):
        try:
            sector_map = sa.get_sector_map()
            if not sector_map:
                st.warning(
                    "No sector data available. Run `populate_sectors()` from `data_fetcher.py` first."
                )
            else:
                st.markdown("### Sector Relative Performance")
                _sd_range = _get_score_date_range()
                if _sd_range and _sd_range[0] and _sd_range[1]:
                    _scoring_dt = _sd_range[1]
                    _sector_perf = sa.compute_sector_relative_performance(
                        start_date=_sd_range[0],
                        end_date=_sd_range[1],
                        scoring_date=_scoring_dt,
                    )
                    if not _sector_perf.empty:
                        _disp = _sector_perf.copy()
                        _disp["CAGR"] = _disp["cagr"].apply(lambda x: f"{x * 100:.1f}%")
                        _disp["Sharpe"] = _disp["sharpe"].apply(lambda x: f"{x:.2f}")
                        _disp["Max DD"] = _disp["max_drawdown"].apply(lambda x: f"{x * 100:.1f}%")
                        _disp["Vol"] = _disp["volatility"].apply(lambda x: f"{x * 100:.1f}%")
                        _disp["Avg Score"] = _disp["avg_score"].apply(lambda x: f"{x:.3f}")
                        _disp = _disp.rename(columns={"sector": "Sector", "n_stocks": "# Stocks"})
                        st.dataframe(
                            _disp[
                                [
                                    "Sector",
                                    "# Stocks",
                                    "CAGR",
                                    "Sharpe",
                                    "Max DD",
                                    "Vol",
                                    "Avg Score",
                                ]
                            ],
                            use_container_width=True,
                            hide_index=True,
                        )

                        _fig_sec = go.Figure()
                        _colors = ["#22c55e" if v >= 0 else "#ef4444" for v in _sector_perf["cagr"]]
                        _fig_sec.add_trace(
                            go.Bar(
                                x=_sector_perf["sector"],
                                y=_sector_perf["cagr"] * 100,
                                marker_color=_colors,
                                text=[f"{v:.1f}%" for v in _sector_perf["cagr"] * 100],
                                textposition="outside",
                            )
                        )
                        _fig_sec.update_layout(
                            title="Sector CAGR (%)",
                            yaxis_title="CAGR %",
                            height=350,
                            margin=dict(t=40, b=40),
                            showlegend=False,
                        )
                        st.plotly_chart(_fig_sec, use_container_width=True)
                    else:
                        st.caption("Not enough price data for sector performance.")
                else:
                    st.caption("Score date range unavailable.")

                st.markdown("### Portfolio Sector Exposure")
                _hybrid_weights = None
                if "_latest_hybrid_result" in st.session_state:
                    _hybrid_weights = st.session_state["_latest_hybrid_result"].get("weights", {})
                elif "_pc_results" in st.session_state:
                    for _pname, _pdata in st.session_state["_pc_results"].items():
                        if isinstance(_pdata, dict) and "weights" in _pdata:
                            _hybrid_weights = _pdata["weights"]
                            break

                if _hybrid_weights:
                    _exp_df = sa.compute_portfolio_sector_exposure(_hybrid_weights)
                    if not _exp_df.empty:
                        _fig_exp = go.Figure()
                        _fig_exp.add_trace(
                            go.Bar(
                                y=_exp_df["sector"],
                                x=_exp_df["pct"],
                                orientation="h",
                                marker_color="#6366f1",
                                text=[f"{p:.1f}%" for p in _exp_df["pct"]],
                                textposition="outside",
                            )
                        )
                        _fig_exp.update_layout(
                            title="Hybrid Portfolio — Sector Allocation",
                            xaxis_title="Allocation %",
                            height=max(250, len(_exp_df) * 35 + 80),
                            margin=dict(l=150, t=40, b=30),
                            showlegend=False,
                        )
                        st.plotly_chart(_fig_exp, use_container_width=True)
                    else:
                        st.caption("No sector data for portfolio stocks.")
                else:
                    st.caption("Run the Hybrid portfolio to see sector exposure.")
        except Exception as _sec_err:
            st.error(f"Sector analysis error: {_sec_err}")
