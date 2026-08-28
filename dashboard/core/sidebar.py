import streamlit as st

from dashboard.core.data_cache import _cached_available_symbols, _get_score_date_range
from dashboard.core.helpers import _safe_rerun
from services import user_portfolios as up_store
from services.auto_diversified_portfolio import STRATEGY_AUTO_HYBRID
from services.backtest import STRATEGY_EQUAL_WEIGHT, STRATEGY_INVERSE_VOL


def _sidebar() -> None:
    st.sidebar.header("Global parameters")

    st.session_state.mode = st.sidebar.radio(
        "Mode",
        ["Home", "Portfolio Mode", "Portfolio Comparison", "Assistant", "chADi Settings"],
        index=0,
    )
    if st.sidebar.button("🧹 Clear App Cache"):
        st.cache_data.clear()
        st.cache_resource.clear()
        st.success("App cache cleared.")
        _safe_rerun()
    st.sidebar.divider()

    default_start, default_end = _get_score_date_range()

    st.session_state.start_date = st.sidebar.date_input(
        "Start date",
        value=st.session_state.get("start_date", default_start),
        min_value=default_start,
        max_value=default_end,
    )
    st.session_state.end_date = st.sidebar.date_input(
        "End date",
        value=st.session_state.get("end_date", default_end),
        min_value=st.session_state.start_date,
        max_value=default_end,
    )

    st.sidebar.divider()
    st.session_state.strategy = st.sidebar.selectbox(
        "Strategy",
        [STRATEGY_EQUAL_WEIGHT, STRATEGY_INVERSE_VOL, STRATEGY_AUTO_HYBRID],
        index=0,
    )
    st.session_state.regime_mode = st.sidebar.selectbox(
        "Regime strategy",
        ["static", "volatility_targeting", "regime_adaptive"],
        index=0,
        help="regime_adaptive: placeholder for future",
    )

    st.sidebar.divider()
    st.session_state.risk_profile = st.sidebar.selectbox(
        "Risk profile",
        ["low", "medium", "high"],
        index=1,
    )
    st.session_state.top_n = st.sidebar.slider(
        "Top N", min_value=5, max_value=50, value=st.session_state.get("top_n", 5), step=1
    )
    st.session_state.selected_stocks = None

    available = _cached_available_symbols()

    st.sidebar.divider()
    st.sidebar.header("Portfolio Comparison Lab")
    st.sidebar.markdown(
        "Expand a portfolio below to pick stocks and settings. "
        "When ready, switch to **Portfolio Comparison** mode and press **Run comparison**."
    )

    c_add, c_spacer = st.sidebar.columns([3, 1])
    if c_add.button("➕ Add Portfolio"):
        cur = st.session_state.get("user_portfolios", [])
        if len(cur) >= 5:
            st.sidebar.warning("Maximum 5 portfolios reached.")
        else:
            cur.append(
                {
                    "name": f"Portfolio {len(cur) + 1}",
                    "symbols": [],
                    "strategy": st.session_state.get("strategy", STRATEGY_EQUAL_WEIGHT),
                    "regime_mode": st.session_state.get("regime_mode", "static"),
                    "top_n": st.session_state.get("top_n", 5),
                }
            )
            st.session_state.user_portfolios = cur

    up_list = st.session_state.get("user_portfolios", [])

    def clear_stocks_cb(idx: int):
        st.session_state[f"pf_symbols_{idx}"] = []
        st.session_state["_pc_run"] = False

    def remove_portfolio_cb(idx: int, name: str):
        try:
            up_store.delete_user_portfolio_by_name(name, user_id=st.session_state.get("user_id"))
        except Exception:
            pass
        lst = st.session_state.get("user_portfolios", [])
        if idx < len(lst):
            lst.pop(idx)
            st.session_state.user_portfolios = lst
            for j in range(idx, len(lst) + 1):
                for field in ["name", "symbols", "strategy", "regime", "topn"]:
                    k = f"pf_{field}_{j}"
                    if k in st.session_state:
                        del st.session_state[k]

    for i, p in enumerate(list(up_list)):
        title = p.get("name", f"Portfolio {i+1}")
        with st.sidebar.expander(title, expanded=False):
            name = st.text_input(
                "Name", value=p.get("name", f"Portfolio {i+1}"), key=f"pf_name_{i}"
            )
            syms = st.multiselect(
                "Stocks",
                options=available,
                default=[s for s in p.get("symbols", []) if s in available],
                key=f"pf_symbols_{i}",
            )
            strategy_sel = st.selectbox(
                "Strategy",
                [STRATEGY_EQUAL_WEIGHT, STRATEGY_INVERSE_VOL],
                index=0 if p.get("strategy", STRATEGY_EQUAL_WEIGHT) == STRATEGY_EQUAL_WEIGHT else 1,
                key=f"pf_strategy_{i}",
            )
            regime_sel = st.selectbox(
                "Regime mode",
                ["static", "volatility_targeting", "regime_adaptive"],
                index=["static", "volatility_targeting", "regime_adaptive"].index(
                    p.get("regime_mode", "static")
                ),
                key=f"pf_regime_{i}",
            )
            topn_sel = st.slider(
                "Top N", min_value=5, max_value=50, value=p.get("top_n", 5), key=f"pf_topn_{i}"
            )

            st.button("Clear stocks", key=f"pf_clear_{i}", on_click=clear_stocks_cb, args=(i,))
            name_to_remove = st.session_state.get(f"pf_name_{i}", p.get("name"))
            st.button(
                "Remove Portfolio",
                key=f"pf_remove_{i}",
                on_click=remove_portfolio_cb,
                args=(i, name_to_remove),
            )

    new_list = []
    for i in range(len(st.session_state.get("user_portfolios", []))):
        new_list.append(
            {
                "name": st.session_state.get(f"pf_name_{i}", f"Portfolio {i+1}"),
                "symbols": st.session_state.get(f"pf_symbols_{i}", []),
                "strategy": st.session_state.get(f"pf_strategy_{i}", STRATEGY_EQUAL_WEIGHT),
                "regime_mode": st.session_state.get(f"pf_regime_{i}", "static"),
                "top_n": st.session_state.get(f"pf_topn_{i}", st.session_state.get("top_n", 5)),
            }
        )

    _current_global_state = {
        "start": st.session_state.start_date,
        "end": st.session_state.end_date,
        "hybrid_on": st.session_state.get("include_hybrid_portfolio", False),
        "hybrid_top_n": st.session_state.get("hybrid_top_n", 15),
    }

    if new_list != st.session_state.get(
        "user_portfolios", []
    ) or _current_global_state != st.session_state.get("_pc_global_state", {}):
        st.session_state["_pc_run"] = False
        st.session_state["_pc_global_state"] = _current_global_state

    st.session_state.user_portfolios = new_list

    c_save, c_load = st.sidebar.columns([1, 1])
    if c_save.button("Save to DB"):
        try:
            saved = up_store.save_portfolios(new_list, user_id=st.session_state.get("user_id"))
            st.sidebar.success(f"Saved {len(saved)} portfolios to DB.")
        except Exception as e:
            st.sidebar.error(f"Save failed: {e}")
    if c_load.button("Load from DB"):
        try:
            loaded = up_store.load_user_portfolios(user_id=st.session_state.get("user_id"))
            st.session_state.user_portfolios = loaded or []
            _safe_rerun()
        except Exception as e:
            st.sidebar.error(f"Load failed: {e}")

    st.sidebar.divider()
    st.sidebar.markdown("**🤖 Auto Diversified Hybrid**")
    st.sidebar.checkbox(
        "Include in comparison",
        value=st.session_state.get("include_hybrid_portfolio", False),
        key="include_hybrid_portfolio",
        help="Adds a correlation-filtered, inverse-vol + score-tilted monthly portfolio to the comparison",
    )
    if st.session_state.get("include_hybrid_portfolio"):
        with st.sidebar.expander("⚙️ Hybrid settings", expanded=False):
            st.checkbox(
                "Automatic N Selection",
                value=st.session_state.get("hybrid_auto_n", True),
                key="hybrid_auto_n",
            )
            if not st.session_state.get("hybrid_auto_n", True):
                st.slider(
                    "Top N stocks",
                    10,
                    20,
                    (
                        st.session_state.get("hybrid_top_n", 15)
                        if isinstance(st.session_state.get("hybrid_top_n"), int)
                        else 15
                    ),
                    1,
                    key="hybrid_top_n",
                )
            else:
                st.session_state.hybrid_top_n = "auto"
            st.slider(
                "Max pairwise corr",
                0.50,
                0.95,
                st.session_state.get("hybrid_max_corr", 0.80),
                0.05,
                key="hybrid_max_corr",
            )
            st.number_input(
                "Min raw composite z-score",
                0.0,
                2.0,
                st.session_state.get("hybrid_min_score", 0.0),
                0.05,
                key="hybrid_min_score",
            )

    st.sidebar.divider()
    st.session_state.use_multiprocessing = st.sidebar.checkbox(
        "Enable Multiprocessing",
        value=st.session_state.use_multiprocessing,
        help="Use multiprocessing to speed up intensive backtests across multiple cores.",
    )
