"""
Phase 9: Interactive Research Interface (Streamlit).

Modularized entry point for the AI Stock Engine dashboard.
"""

import json
from pathlib import Path
import sys
import time

import pandas as pd
import streamlit as st

_root = Path(__file__).resolve().parent.parent
_root_str = str(_root)
if _root_str not in sys.path:
    sys.path.insert(0, _root_str)
else:
    sys.path.remove(_root_str)
    sys.path.insert(0, _root_str)

from app.auth import require_login
from app.config import settings
from dashboard.core import _init_session_state, _sidebar, _startup_auto_calibrate
from dashboard.pages import (
    render_assistant_mode,
    render_chadi_mode,
    render_home_mode,
    render_portfolio_comparison,
    render_portfolio_mode,
    render_research_mode,
    render_stock_mode,
)


def main() -> None:
    # ── Page Config MUST be first ──
    st.set_page_config(page_title="AI Stock Engine", layout="wide")

    # Hide Streamlit connection warning banner for silent auto-reconnection
    st.markdown(
        """
        <style>
        div[data-testid="stConnectionStatus"] {
            display: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # ── Data Health Sanity Check Warning ──
    try:
        health_file = Path(_root_str) / "data_health.json"
        if health_file.exists():
            with open(health_file, "r") as f:
                health_status = json.load(f)
            if not health_status.get("is_healthy", True):
                pct = health_status.get("coverage_pct", 0)
                dt = health_status.get("target_date", "Unknown")
                st.error(
                    f"⚠️ **Database Health Alert**: Market data for {dt} is critically incomplete ({pct:.1f}% coverage). Top 10 rankings and recent scores may be severely distorted due to missing price data."
                )
    except Exception:
        pass

    # ── Canonical Domain Redirect (Fix for OAuth MismatchingStateError) ──
    if settings.ENVIRONMENT == "web":
        try:
            host = st.context.headers.get("host", "")
            if host == "jooju.in":
                st.markdown(
                    '<meta http-equiv="refresh" content="0; url=https://www.jooju.in/">',
                    unsafe_allow_html=True,
                )
                st.stop()
        except Exception:
            pass

    # ── Auth gate ──
    if settings.ENVIRONMENT == "web":
        try:
            auth_sec = st.secrets.get("auth")
            _has_auth = auth_sec is not None and "cookie_secret" in auth_sec
        except Exception:
            _has_auth = False

        if _has_auth:
            user_info = require_login()
            st.session_state["user_id"] = user_info.id
            st.session_state["user_email"] = user_info.email
            st.session_state["user_name"] = user_info.name
        else:
            st.error("Authentication missing for Web Mode.")
            st.stop()
    else:
        if "user_id" not in st.session_state or st.session_state["user_id"] is None:
            st.session_state["user_id"] = 2
            st.session_state["user_email"] = "admin@localhost"
            st.session_state["user_name"] = "Local Admin"

        st.sidebar.success("💻 Running Local Analyzer (Full Dataset)")

    _startup_auto_calibrate()
    _init_session_state()
    _sidebar()

    # ── User info in sidebar ──
    if st.session_state.get("user_email"):
        with st.sidebar:
            st.divider()
            st.markdown(f"👤 **{st.session_state.get('user_name', '')}**")
            st.caption(st.session_state["user_email"])
            if st.button("🚪 Logout", key="logout_btn"):
                st.markdown(
                    """
                    <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" onload='
                        try {
                            localStorage.removeItem("saved_email");
                            localStorage.removeItem("saved_name");
                            localStorage.removeItem("saved_picture");
                            localStorage.removeItem("saved_login_active");
                            localStorage.setItem("save_login_preference", "false");
                        } catch(e) {
                            console.error("Logout localStorage clear error:", e);
                        }
                    ' style="display:none;">
                """,
                    unsafe_allow_html=True,
                )

                st.session_state.pop("saved_login_active", None)
                st.session_state.pop("saved_email", None)
                st.session_state.pop("saved_name", None)
                st.session_state.pop("saved_picture", None)

                st.logout()

    st.title("AI Stock Engine – Research Interface (V2)")
    st.caption("Portfolio | Stock recommendation | Research validation | Assistant Enabled")

    # --- LIVE PERFORMANCE PROFILER OVERLAY ---
    if "prof_rerun_count" not in st.session_state:
        st.session_state.prof_rerun_count = 0
        st.session_state.prof_page_times = {}
        st.session_state.prof_last_mode = None

    st.session_state.prof_rerun_count += 1

    current_mode = st.session_state.mode
    if st.session_state.prof_last_mode != current_mode:
        st.session_state.prof_last_mode = current_mode
        st.session_state.prof_page_times[current_mode] = []

    t_render_start = time.time()

    if st.session_state.mode == "Home":
        render_home_mode()
    elif st.session_state.mode == "Portfolio Mode":
        render_portfolio_mode()
    elif st.session_state.mode == "Stock Mode":
        render_stock_mode()
    elif st.session_state.mode == "Research Mode":
        render_research_mode()
    elif st.session_state.mode == "Portfolio Comparison":
        render_portfolio_comparison()
    elif st.session_state.mode == "Assistant":
        render_assistant_mode()
    elif st.session_state.mode == "chADi Settings":
        render_chadi_mode()
    else:
        render_home_mode()

    t_render_end = time.time()
    render_elapsed = t_render_end - t_render_start
    st.session_state.prof_page_times[current_mode].append(render_elapsed)

    st.divider()
    with st.expander("⚡ Antigravity Live Performance Profiler Diagnostics", expanded=False):
        c_p1, c_p2, c_p3 = st.columns(3)
        c_p1.metric("Total App Reruns", st.session_state.prof_rerun_count)
        c_p2.metric("Last Page Render Time", f"{render_elapsed:.4f}s")

        history = st.session_state.prof_page_times.get(current_mode, [render_elapsed])
        avg_render = sum(history) / len(history) if history else render_elapsed
        c_p3.metric("Avg Page Render Time", f"{avg_render:.4f}s")

        state_serialized = {}
        total_bytes = 0
        unserializable_keys = []
        for k, v in st.session_state.items():
            try:
                ser = json.dumps(v, default=str)
                state_serialized[k] = len(ser)
                total_bytes += len(ser)
            except Exception:
                weight = sys.getsizeof(v)
                state_serialized[k] = weight
                total_bytes += weight
                unserializable_keys.append(k)

        c_m1, c_m2 = st.columns(2)
        c_m1.metric("Session State Memory Size", f"{total_bytes / 1024:.2f} KB")
        c_m2.metric("State Object Keys Count", len(st.session_state.keys()))

        st.markdown("##### Session State Memory Breakdown")
        breakdown_df = pd.DataFrame(
            [
                {
                    "Key": k,
                    "Serialized Size (Bytes)": w,
                    "JSON Serializable": (
                        "Yes" if k not in unserializable_keys else "No (Fallback standard size)"
                    ),
                }
                for k, w in sorted(state_serialized.items(), key=lambda x: x[1], reverse=True)
            ]
        )
        st.dataframe(breakdown_df, use_container_width=True, hide_index=True)

        st.markdown("##### Streamlit Native Cache Stats")
        st.caption("Includes both `@st.cache_data` and `@st.cache_resource` memory spaces.")
        try:
            from streamlit.runtime.caching.cache_data_api import _cache_info as data_info
            from streamlit.runtime.caching.cache_resource_api import _cache_info as resource_info

            cache_rows = []
            for func_info in (
                data_info.get_stats_stats() if hasattr(data_info, "get_stats_stats") else []
            ):
                cache_rows.append(
                    {
                        "Type": "cache_data",
                        "Name": func_info.function_name,
                        "Hits": func_info.hit_count,
                        "Misses": func_info.miss_count,
                    }
                )
            for func_info in (
                resource_info.get_stats_stats() if hasattr(resource_info, "get_stats_stats") else []
            ):
                cache_rows.append(
                    {
                        "Type": "cache_resource",
                        "Name": func_info.function_name,
                        "Hits": func_info.hit_count,
                        "Misses": func_info.miss_count,
                    }
                )

            if cache_rows:
                st.dataframe(pd.DataFrame(cache_rows), use_container_width=True, hide_index=True)
            else:
                st.info(
                    "No cache stats retrieved. Trigger some options/backtests first to populate caches."
                )
        except Exception:
            st.caption(
                "Cache statistics API not fully exposed in this Streamlit version. Use '🧹 Clear App Cache' in the sidebar to reset manually."
            )

        st.markdown("##### Active Rerun Triggers & Widget states")
        st.json(
            {
                k: v
                for k, v in st.session_state.items()
                if not k.startswith("prof_") and k != "user_portfolios" and k != "pm_portfolios"
            }
        )


if __name__ == "__main__":
    main()
