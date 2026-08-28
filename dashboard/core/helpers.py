import time
import streamlit as st


def _safe_rerun() -> None:
    """Safely request a Streamlit rerun across Streamlit versions."""
    try:
        st.rerun()
        return
    except AttributeError:
        pass
    except Exception as e:
        if "RerunException" in str(type(e)):
            raise e

    try:
        # Preferred API when available
        st.experimental_rerun()
        return
    except Exception:
        pass

    try:
        params = st.experimental_get_query_params() or {}
        params["_rerun"] = [str(int(time.time()))]
        st.experimental_set_query_params(**params)
        return
    except Exception:
        pass

    # Final fallback: toggle a session_state key and stop execution
    st.session_state["_rerun_toggle"] = not st.session_state.get("_rerun_toggle", False)
    try:
        st.stop()
    except Exception:
        return
