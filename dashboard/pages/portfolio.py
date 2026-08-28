from datetime import date as _date
from datetime import datetime, time
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from sqlalchemy import select

from app.database import get_db_context
from dashboard.core.data_cache import (
    _cached_analyze_universe_stop_loss,
    _cached_available_symbols,
    _cached_backtest,
)
from dashboard.core.helpers import _safe_rerun
from services import portfolio_tracker as pt_store
from services import user_portfolios as up_store
from services.backtest import STRATEGY_EQUAL_WEIGHT, STRATEGY_INVERSE_VOL


def render_portfolio_mode() -> None:
    """Portfolio Mode: manage user-defined portfolio with custom weights and Stop-Loss diagnostics."""
    st.subheader("📁 Portfolio Mode — My Custom Portfolio")
    st.caption(
        "Define your own portfolio with specific stocks and weights. "
        "Run full performance analysis and view Stop-Loss Risk diagnostics."
    )

    available = _cached_available_symbols()
    today_str = str(_date.today())
    user_id = st.session_state.get("user_id")

    pm_portfolios: list = st.session_state.get("pm_portfolios", [])
    if not pm_portfolios:
        try:
            loaded = up_store.load_user_portfolios(user_id=st.session_state.get("user_id"))
            if loaded:
                pm_portfolios = [loaded[0]]
        except Exception:
            pass

    if not pm_portfolios:
        pm_portfolios = [
            {
                "name": "My Custom Portfolio",
                "symbols": [],
                "strategy": "custom",
                "weights": {},
                "regime_mode": "static",
                "top_n": 50,
            }
        ]

    p = pm_portfolios[0]
    pname = p.get("name", "My Custom Portfolio")

    pm_last_refresh: dict = st.session_state.get("pm_last_refresh", {})
    pm_allocations: dict = st.session_state.get("pm_allocations", {})
    pm_backtest_results: dict = st.session_state.get("pm_backtest_results", {})

    start_date = st.session_state.get("start_date")
    end_date = st.session_state.get("end_date")

    st.markdown("##### Portfolio Tracker")
    st.caption(
        "Track your invested amount against the latest value in the database. "
        "Quantity is used to calculate the current amount for each stock."
    )

    tracker_seed = st.session_state.get("pm_tracker_rows", [])
    tracker_df = pd.DataFrame(tracker_seed)
    if tracker_df.empty:
        tracker_df = pd.DataFrame(columns=pt_store.TRACKER_COLUMNS)
    for _col in pt_store.TRACKER_COLUMNS:
        if _col not in tracker_df.columns:
            tracker_df[_col] = None
    tracker_df = tracker_df[pt_store.TRACKER_COLUMNS]

    with st.expander("📌 Tracked Holdings", expanded=True):
        edited_tracker_df = st.data_editor(
            tracker_df,
            hide_index=True,
            num_rows="dynamic",
            use_container_width=True,
            key="pm_tracker_editor",
            column_config={
                "symbol": st.column_config.SelectboxColumn(
                    "Stock",
                    options=available,
                    required=False,
                    help="Pick a stock available in the analyzer universe.",
                ),
                "invested_amount": st.column_config.NumberColumn(
                    "Invested Amount",
                    min_value=0.0,
                    step=100.0,
                    format="%.2f",
                    help="Total capital invested in this stock.",
                ),
                "quantity": st.column_config.NumberColumn(
                    "Quantity",
                    min_value=0.0001,
                    step=1.0,
                    format="%.4f",
                    help="Number of shares or units held.",
                ),
            },
        )
        tracker_rows = pt_store.normalize_tracker_positions(edited_tracker_df)
        st.session_state.pm_tracker_rows = tracker_rows

        tc1, tc2 = st.columns(2)
        if tc1.button("💾 Save Tracker"):
            try:
                saved_positions = pt_store.save_tracked_positions(tracker_rows, user_id=user_id)
                st.session_state.pm_tracker_rows = saved_positions
                st.success(f"Saved {len(saved_positions)} tracked position(s).")
            except Exception as exc:
                st.error(f"Tracker save failed: {exc}")
        if tc2.button("🔄 Reload Tracker"):
            try:
                st.session_state.pm_tracker_rows = pt_store.load_tracked_positions(user_id=user_id)
                _safe_rerun()
            except Exception as exc:
                st.error(f"Tracker reload failed: {exc}")

    use_live_tracker_prices = st.checkbox(
        "Use live prices for tracker valuation",
        value=False,
        help="Fetch the latest available close on demand for the tracked symbols instead of only using stored DB prices.",
        key="pm_use_live_prices",
    )

    tracker_snapshot = pt_store.build_tracker_snapshot(
        tracker_rows,
        user_id=user_id,
        prefer_live=use_live_tracker_prices,
    )
    tracker_positions_df = tracker_snapshot.get("positions_df", pd.DataFrame())
    tracker_summary = tracker_snapshot.get("summary", {})
    missing_tracker_prices = tracker_snapshot.get("missing_prices", [])

    if not tracker_positions_df.empty:
        tm1, tm2, tm3, tm4 = st.columns(4)
        total_pnl = tracker_summary.get("total_pnl", 0.0)
        pnl_pct = tracker_summary.get("total_pnl_pct")
        pnl_delta = f"{pnl_pct:.2%}" if pnl_pct is not None else None
        tm1.metric("Total Invested", f"₹{tracker_summary.get('total_invested', 0.0):,.2f}")
        tm2.metric("Current Value", f"₹{tracker_summary.get('total_current', 0.0):,.2f}")
        tm3.metric("Profit / Loss", f"₹{total_pnl:,.2f}", delta=pnl_delta)
        tm4.metric(
            "Priced Positions",
            f"{tracker_summary.get('priced_positions', 0)}/{tracker_summary.get('total_positions', 0)}",
        )
        latest_price_date = tracker_summary.get("latest_price_date")
        if latest_price_date:
            price_mode = "Live" if use_live_tracker_prices else "Database"
            st.caption(f"{price_mode} price snapshot: `{latest_price_date}`")
        if missing_tracker_prices:
            st.warning(
                "Latest prices are missing for: " + ", ".join(sorted(missing_tracker_prices))
            )

        tracker_fig = go.Figure()
        tracker_fig.add_trace(
            go.Bar(
                name="Invested Amount",
                x=tracker_positions_df["Symbol"],
                y=tracker_positions_df["Invested Amount"],
                marker_color="#1f77b4",
            )
        )
        tracker_fig.add_trace(
            go.Bar(
                name="Current Amount",
                x=tracker_positions_df["Symbol"],
                y=tracker_positions_df["Current Amount"].fillna(0.0),
                marker_color="#2ca02c",
            )
        )
        tracker_fig.update_layout(
            barmode="group",
            height=380,
            margin=dict(t=30, b=20),
            yaxis_title="Amount (INR)",
            legend_title_text="",
        )
        st.plotly_chart(tracker_fig, use_container_width=True)

        st.dataframe(
            tracker_positions_df.style.format(
                {
                    "Invested Amount": "₹{:,.2f}",
                    "Quantity": "{:,.4f}",
                    "Average Cost": "₹{:,.2f}",
                    "Current Price": "₹{:,.2f}",
                    "Current Amount": "₹{:,.2f}",
                    "P&L": "₹{:,.2f}",
                    "P&L %": "{:.2%}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Add tracked stocks above to compare invested amount with current value.")

    st.divider()

    # --- Sales Tracking Section ---
    st.markdown("##### 💰 Record Sale & Realized P/L")

    active_symbols = [row["symbol"] for row in tracker_rows] if tracker_rows else []
    if active_symbols:
        with st.expander("Record a Sale", expanded=False):
            sale_col1, sale_col2, sale_col3, sale_col4, sale_col5 = st.columns(5)
            with sale_col1:
                sale_symbol = st.selectbox(
                    "Symbol to Sell", options=active_symbols, key="sale_symbol"
                )
            with sale_col2:
                current_qty = 0.0
                for r in tracker_rows:
                    if r["symbol"] == sale_symbol:
                        current_qty = float(r["quantity"])
                        break
                sale_qty = st.number_input(
                    "Quantity",
                    min_value=0.0001,
                    max_value=float(current_qty),
                    step=1.0,
                    value=float(current_qty),
                    format="%.4f",
                    key="sale_qty",
                )
            with sale_col3:
                total_sale_value = st.number_input(
                    "Total Sale Value", min_value=0.01, step=10.0, format="%.2f", key="sale_total"
                )
            with sale_col4:
                sale_date = st.date_input("Sale Date", value=_date.today(), key="sale_date")
            with sale_col5:
                st.write("")
                st.write("")
                if st.button("Submit Sale"):
                    try:
                        dt_sale = datetime.combine(sale_date, time.min)
                        pt_store.record_sale(
                            user_id=user_id,
                            symbol=sale_symbol,
                            quantity_sold=sale_qty,
                            total_sale_amount=total_sale_value,
                            sell_date=dt_sale,
                        )
                        st.success(
                            f"Recorded sale of {sale_qty} {sale_symbol} for ₹{total_sale_value}."
                        )
                        st.session_state.pm_tracker_rows = pt_store.load_tracked_positions(
                            user_id=user_id
                        )
                        _safe_rerun()
                    except Exception as e:
                        st.error(f"Error recording sale: {e}")

    try:
        sales_df = pt_store.load_sales_history(user_id=user_id)
        if not sales_df.empty:
            total_realized_pnl = sales_df["Realized P&L"].sum()
            st.metric(
                "Total Realized P&L",
                f"₹{total_realized_pnl:,.2f}",
                delta=f"₹{total_realized_pnl:,.2f}" if total_realized_pnl != 0 else None,
            )

            with st.expander("Sales History", expanded=False):
                st.dataframe(
                    sales_df.style.format(
                        {
                            "Quantity": "{:,.4f}",
                            "Total Amount": "₹{:,.2f}",
                            "Realized P&L": "₹{:,.2f}",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

                st.write("---")
                del_c1, del_c2, del_c3 = st.columns([2, 1, 3])
                with del_c1:
                    sale_id_to_del = st.number_input(
                        "Sale ID to Delete", min_value=0, step=1, key="sale_id_to_del"
                    )
                with del_c2:
                    st.write("")
                    st.write("")
                    if st.button("🗑️ Delete"):
                        if sale_id_to_del > 0:
                            try:
                                pt_store.delete_sale(sale_id=sale_id_to_del, user_id=user_id)
                                st.success(f"Sale {sale_id_to_del} deleted and position restored.")
                                st.session_state.pm_tracker_rows = pt_store.load_tracked_positions(
                                    user_id=user_id
                                )
                                _safe_rerun()
                            except Exception as e:
                                st.error(f"Failed to delete sale: {e}")
    except Exception as e:
        st.warning(f"Could not load sales history: {e}")

    st.divider()

    with st.expander(f"⚙️ {pname} Configuration", expanded=True):
        new_name = st.text_input("Portfolio Name", value=pname, help="Name used to store in DB.")

        chosen_symbols = st.multiselect(
            "Stocks in this portfolio",
            options=available,
            default=[s for s in (p.get("symbols") or []) if s in available],
            help="Choose the stocks for this portfolio.",
        )

        strategy_sel = st.selectbox(
            "Weighting strategy",
            ["custom", STRATEGY_EQUAL_WEIGHT, STRATEGY_INVERSE_VOL],
            index=(
                0
                if p.get("strategy", "custom") == "custom"
                else (1 if p.get("strategy") == STRATEGY_EQUAL_WEIGHT else 2)
            ),
            help="Select how stocks should be weighted.",
        )

        new_weights = p.get("weights", {})
        if strategy_sel == "custom" and chosen_symbols:
            st.write("Customize Weights (will be re-normalized to sum to 1.0)")
            default_w = 1.0 / len(chosen_symbols)
            custom_data = []
            for s in chosen_symbols:
                w = new_weights.get(s, default_w)
                custom_data.append({"symbol": s, "weight": float(w)})

            custom_df = pd.DataFrame(custom_data)
            edited_df = st.data_editor(custom_df, hide_index=True, use_container_width=True)
            new_weights = {row["symbol"]: float(row["weight"]) for _, row in edited_df.iterrows()}

        pm_portfolios[0] = {
            "name": new_name,
            "symbols": chosen_symbols,
            "strategy": strategy_sel,
            "regime_mode": "static",
            "top_n": 50,
            "weights": new_weights,
        }
        st.session_state.pm_portfolios = pm_portfolios

        c_save, c_refresh = st.columns(2)
        if c_save.button("💾 Save to DB"):
            try:
                pid = up_store.save_user_portfolio(
                    pm_portfolios[0], user_id=st.session_state.get("user_id")
                )
                st.success(f"✅ Portfolio saved (id={pid}).")
            except Exception as e:
                st.error(f"Save failed: {e}")

        if c_refresh.button("🔄 Refresh Today's Allocation"):
            if not chosen_symbols:
                st.warning("Add at least one stock before refreshing allocation.")
            else:
                with st.spinner("Computing allocation…"):
                    result = up_store.refresh_portfolio_allocation(pm_portfolios[0])
                if result.get("error"):
                    st.error(f"Refresh failed: {result['error']}")
                else:
                    pm_last_refresh[new_name] = today_str
                    pm_allocations[new_name] = result
                    st.session_state.pm_last_refresh = pm_last_refresh
                    st.session_state.pm_allocations = pm_allocations
                    st.success(f"✅ Allocation refreshed for **{new_name}**.")

    st.divider()

    alloc_result = pm_allocations.get(new_name)
    if alloc_result and alloc_result.get("allocation_df") is not None:
        adf = alloc_result["allocation_df"]
        if not adf.empty:
            st.markdown(f"**Current allocation & Stop-Loss** as of `{alloc_result['date']}`")

            enriched_adf = adf.copy()
            if "stock_id" in enriched_adf.columns:
                stock_ids = enriched_adf["stock_id"].astype(int).tolist()
                try:
                    sls_profiles = _cached_analyze_universe_stop_loss(
                        alloc_result["date"], stock_ids
                    )

                    with get_db_context() as db:
                        from app.models import Price

                        p_rows = db.execute(
                            select(Price.stock_id, Price.close, Price.date)
                            .where(
                                Price.stock_id.in_(stock_ids), Price.date <= alloc_result["date"]
                            )
                            .order_by(Price.stock_id, Price.date.desc())
                        ).all()

                        p_lookup = {}
                        p_dates = {}
                        for pid, pclose, pdate in p_rows:
                            if pid not in p_lookup:
                                p_lookup[pid] = pclose
                                p_dates[pid] = pdate

                    risk_levels = []
                    triggers = []
                    db_prices = []
                    db_dates = []

                    for sid in stock_ids:
                        prof = sls_profiles.get(sid, {})
                        risk_levels.append(prof.get("risk_level", "Unknown"))
                        r_trig = prof.get("trigger_threshold")
                        triggers.append(f"{r_trig:.2f}" if pd.notna(r_trig) and r_trig else "N/A")

                        db_prices.append(p_lookup.get(sid))
                        db_dates.append(p_dates.get(sid))

                    enriched_adf["Risk Level"] = risk_levels
                    enriched_adf["Suggested Stop Trigger"] = triggers
                    enriched_adf["Existing Price (DB)"] = db_prices
                    enriched_adf["Price Date"] = db_dates

                except Exception as e:
                    st.error(f"Error computing Stop-Loss metrics: {e}")

                enriched_adf = enriched_adf.drop(columns=["stock_id"])

            rename_map = {
                "symbol": "Stock",
                "weight": "Weight",
                "composite_display_score": "Composite Score (0-100)",
                "vol_risk_display_score": "Volatility Risk (0-100)",
                "composite_score": "Composite Z-Score",
                "volatility_score": "Low-Vol Z-Score",
            }
            enriched_adf = enriched_adf.rename(columns=rename_map)

            def risk_color(val):
                if val == "Critical":
                    return "background-color: #b71c1c; color: white"
                elif val == "High":
                    return "background-color: #e65100; color: white"
                elif val == "Moderate":
                    return "background-color: #f57f17; color: black"
                elif val == "Low":
                    return "background-color: #1b5e20; color: white"
                return ""

            format_dict = {}
            if "Weight" in enriched_adf.columns:
                format_dict["Weight"] = "{:.2%}"
            if "Composite Score (0-100)" in enriched_adf.columns:
                format_dict["Composite Score (0-100)"] = "{:.2f}"
            if "Volatility Risk (0-100)" in enriched_adf.columns:
                format_dict["Volatility Risk (0-100)"] = "{:.2f}"
            if "Composite Z-Score" in enriched_adf.columns:
                format_dict["Composite Z-Score"] = "{:.3f}"
            if "Low-Vol Z-Score" in enriched_adf.columns:
                format_dict["Low-Vol Z-Score"] = "{:.3f}"
            if "Existing Price (DB)" in enriched_adf.columns:
                format_dict["Existing Price (DB)"] = "₹{:,.2f}"

            style_subset = ["Risk Level"] if "Risk Level" in enriched_adf.columns else []
            styled_df = enriched_adf.style.map(risk_color, subset=style_subset).format(format_dict)
            st.dataframe(styled_df, use_container_width=True)
        else:
            st.info("No allocation data available. Click 'Refresh Today's Allocation'.")
    else:
        st.info("Allocation not yet computed for today. Click **🔄 Refresh Today** above.")

    st.divider()

    st.markdown("##### 📊 Performance Analysis")
    st.caption(f"Backtest period: **{start_date}** → **{end_date}**  | Strategy: `{strategy_sel}`")

    if st.button("▶ Run Analysis"):
        if not chosen_symbols:
            st.warning("Add at least one stock before running analysis.")
        elif start_date is None or end_date is None:
            st.warning("Set a date range in the sidebar first.")
        else:
            with st.spinner("Running backtest…"):
                try:
                    curve_bt, summary_bt = _cached_backtest(
                        start_date,
                        end_date,
                        strategy_sel,
                        "static",
                        50,
                        selected_symbols=tuple(chosen_symbols),
                        custom_weights=new_weights if strategy_sel == "custom" else None,
                    )
                    pm_backtest_results[new_name] = {
                        "curve": curve_bt,
                        "summary": summary_bt,
                    }
                    st.session_state.pm_backtest_results = pm_backtest_results
                except Exception as exc:
                    st.error(f"Backtest failed: {exc}")

    bt_result = pm_backtest_results.get(new_name)
    if bt_result:
        summary_bt = bt_result.get("summary") or {}
        curve_bt = bt_result.get("curve")

        if summary_bt:
            m1, m2, m3, m4, m5, m6 = st.columns(6)
            m1.metric("CAGR", f"{summary_bt.get('CAGR', 0):.2%}")
            m2.metric("Volatility", f"{summary_bt.get('Volatility', 0):.2%}")
            m3.metric("Sharpe", f"{summary_bt.get('Sharpe', 0):.2f}")
            m4.metric("Max Drawdown", f"{summary_bt.get('Max Drawdown', 0):.2%}")
            m5.metric("Total Return", f"{summary_bt.get('Total Return', 0):.2%}")
            m6.metric("Win Rate", f"{summary_bt.get('Win Rate', 0):.1%}")

        if curve_bt is not None and not curve_bt.empty and "date" in curve_bt.columns:
            fig_bt = make_subplots(
                rows=2,
                cols=1,
                shared_xaxes=True,
                row_heights=[0.65, 0.35],
                vertical_spacing=0.06,
                subplot_titles=("Cumulative Return", "Drawdown"),
            )
            curve_bt_ = curve_bt.copy()
            curve_bt_["date"] = pd.to_datetime(curve_bt_["date"])
            fig_bt.add_trace(
                go.Scatter(
                    x=curve_bt_["date"],
                    y=curve_bt_["cumulative_return"],
                    name="Cumulative Return",
                    line=dict(color="#4CAF50", width=2),
                    fill="tozeroy",
                    fillcolor="rgba(76,175,80,0.08)",
                ),
                row=1,
                col=1,
            )
            fig_bt.add_trace(
                go.Scatter(
                    x=curve_bt_["date"],
                    y=curve_bt_["drawdown"],
                    name="Drawdown",
                    line=dict(color="#F44336", width=1.5),
                    fill="tozeroy",
                    fillcolor="rgba(244,67,54,0.10)",
                ),
                row=2,
                col=1,
            )
            fig_bt.update_yaxes(title_text="Return", tickformat=".1%", row=1, col=1)
            fig_bt.update_yaxes(title_text="Drawdown", tickformat=".1%", row=2, col=1)
            fig_bt.update_xaxes(title_text="Date", row=2, col=1)
            fig_bt.update_layout(
                height=480,
                margin=dict(t=40, b=20, l=0, r=0),
                legend=dict(orientation="h", y=1.04),
                hovermode="x unified",
            )
            st.plotly_chart(fig_bt, use_container_width=True)
