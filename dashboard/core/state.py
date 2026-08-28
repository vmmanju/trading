from datetime import date
import streamlit as st

from dashboard.core.data_cache import _get_score_date_range
from services import portfolio_tracker as pt_store
from services import user_portfolios as up_store
from services.backtest import STRATEGY_EQUAL_WEIGHT


def _init_session_state() -> None:
    default_start, default_end = _get_score_date_range()
    preferred = date(2024, 7, 2)
    if "start_date" not in st.session_state:
        start_choice = preferred
        start_choice = max(start_choice, default_start)
        start_choice = min(start_choice, default_end)
        st.session_state.start_date = start_choice
    if "end_date" not in st.session_state or st.session_state.end_date < default_end:
        st.session_state.end_date = default_end
    if "strategy" not in st.session_state:
        st.session_state.strategy = STRATEGY_EQUAL_WEIGHT
    if "regime_mode" not in st.session_state:
        st.session_state.regime_mode = "static"
    if "risk_profile" not in st.session_state:
        st.session_state.risk_profile = "medium"
    if "top_n" not in st.session_state:
        st.session_state.top_n = 5
    if "mode" not in st.session_state:
        st.session_state.mode = "Portfolio Mode"
    if "selected_stocks" not in st.session_state:
        st.session_state.selected_stocks = None
    if "user_portfolios" not in st.session_state:
        try:
            _uid = st.session_state.get("user_id")
            loaded = up_store.load_user_portfolios(user_id=_uid)
            st.session_state.user_portfolios = loaded or []
        except Exception:
            st.session_state.user_portfolios = []
    if "pm_portfolios" not in st.session_state:
        try:
            _uid = st.session_state.get("user_id")
            loaded = up_store.load_user_portfolios(user_id=_uid)
            st.session_state.pm_portfolios = loaded or []
        except Exception:
            st.session_state.pm_portfolios = []
    if "pm_last_refresh" not in st.session_state:
        st.session_state.pm_last_refresh = {}
    if "pm_allocations" not in st.session_state:
        st.session_state.pm_allocations = {}
    if "pm_backtest_results" not in st.session_state:
        st.session_state.pm_backtest_results = {}
    if "pm_tracker_rows" not in st.session_state:
        try:
            _uid = st.session_state.get("user_id")
            st.session_state.pm_tracker_rows = pt_store.load_tracked_positions(user_id=_uid)
        except Exception:
            st.session_state.pm_tracker_rows = []
    if "include_hybrid_portfolio" not in st.session_state:
        st.session_state.include_hybrid_portfolio = False
    if "hybrid_top_n" not in st.session_state:
        st.session_state.hybrid_top_n = "auto"
    if "hybrid_auto_n" not in st.session_state:
        st.session_state.hybrid_auto_n = True
    if "hybrid_max_corr" not in st.session_state:
        st.session_state.hybrid_max_corr = 0.80
    if "hybrid_min_score" not in st.session_state:
        st.session_state.hybrid_min_score = 0.0
    if "use_multiprocessing" not in st.session_state:
        st.session_state.use_multiprocessing = False


@st.cache_resource
def _startup_auto_calibrate() -> None:
    """Intentionally a no-op — calibration is user-triggered."""
    pass


def _queue_assistant_prompt(prompt: str) -> None:
    st.session_state["assistant_pending_prompt"] = prompt
