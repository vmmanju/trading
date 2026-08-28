"""Authentication helpers for multi-user support.

Uses Streamlit's native OIDC auth (v1.42+) with Google provider.
The `require_login()` function should be called at the top of the dashboard
to gate access. It returns the DB User object for the logged-in user.
"""

from datetime import datetime

from sqlalchemy import select

from app.database import get_db_context
from app.models import User


def get_or_create_user(
    email: str,
    name: str | None = None,
    picture_url: str | None = None,
    skip_update: bool = False,
) -> User:
    """Find existing user by email or create a new one.

    On login (when skip_update=False), updates last_login timestamp and profile fields.
    Returns a lightweight UserInfo object.
    """
    with get_db_context() as db:
        user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()

        if user is None:
            user = User(
                email=email,
                name=name,
                picture_url=picture_url,
            )
            db.add(user)
            db.flush()  # Assign ID
        elif not skip_update:
            # Update profile only if requested (avoid redundant writes on every rerun)
            user.last_login = datetime.utcnow()
            if name:
                user.name = name
            if picture_url:
                user.picture_url = picture_url

        user_id = user.id
        user_email = user.email
        user_name = user.name
        user_picture = user.picture_url

    # Return a lightweight dict-like namespace (avoid detached ORM issues)
    class UserInfo:
        def __init__(self, id, email, name, picture_url):
            self.id = id
            self.email = email
            self.name = name
            self.picture_url = picture_url

        def __repr__(self):
            return f"<UserInfo(id={self.id}, email={self.email!r})>"

    return UserInfo(user_id, user_email, user_name, user_picture)


def require_login():
    """Gate function for Streamlit dashboard.

    Call at the top of main(). Returns UserInfo if logged in, or
    shows login button and calls st.stop() to halt rendering.
    """
    import streamlit as st

    # 1. Check if we have persistent login query parameters (from localStorage auto-login redirect)
    saved_email = st.query_params.get("saved_email")
    if saved_email:
        saved_name = st.query_params.get("saved_name", "")
        saved_picture = st.query_params.get("saved_picture", "")

        # Clear query parameters to keep URL clean and prevent redirects in loops
        st.query_params.clear()

        # Save persistent login state in session state
        st.session_state["saved_login_active"] = True
        st.session_state["saved_email"] = saved_email
        st.session_state["saved_name"] = saved_name
        st.session_state["saved_picture"] = saved_picture
        st.session_state["auth_updated"] = True

        # Log the user in directly!
        user_info = get_or_create_user(saved_email, saved_name, saved_picture, skip_update=True)
        return user_info

    # 2. Check if we have an active persistent session in session state
    if st.session_state.get("saved_login_active") and st.session_state.get("saved_email"):
        return get_or_create_user(
            st.session_state["saved_email"],
            st.session_state.get("saved_name"),
            st.session_state.get("saved_picture"),
            skip_update=True,
        )

    # 3. Check if user is logged in via native Streamlit OIDC
    if not st.user or not getattr(st.user, "is_logged_in", False):
        st.title("🔐 AI Stock Engine")
        st.markdown("Please sign in with your Google account to continue.")

        # Display the "Keep me signed in on this device" checkbox on the login page
        save_login = st.checkbox("Keep me signed in on this device", value=True)

        # Update browser localStorage preference in real-time
        save_login_val = "true" if save_login else "false"
        st.markdown(
            f"""
            <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" onload='
                try {{
                    localStorage.setItem("save_login_preference", "{save_login_val}");
                }} catch(e) {{
                    console.error("Auth localStorage error:", e);
                }}
            ' style="display:none;">
        """,
            unsafe_allow_html=True,
        )

        # Silent localStorage checker: if a saved session exists, redirect locally to trigger auto-login
        st.markdown(
            """
            <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" onload='
                try {
                    const pref = localStorage.getItem("save_login_preference");
                    const active = localStorage.getItem("saved_login_active");
                    if (active === "true" && pref !== "false") {
                        const email = localStorage.getItem("saved_email");
                        const name = localStorage.getItem("saved_name");
                        const picture = localStorage.getItem("saved_picture");
                        if (email) {
                            window.location.search = "?saved_email=" + encodeURIComponent(email) + 
                                                     "&saved_name=" + encodeURIComponent(name || "") + 
                                                     "&saved_picture=" + encodeURIComponent(picture || "");
                        }
                    }
                } catch(e) {
                    console.error("Auth localStorage check error:", e);
                }
            ' style="display:none;">
        """,
            unsafe_allow_html=True,
        )

        st.login("google")
        st.stop()

    # User is logged in via Google OIDC — get or create DB record
    email = st.user.email
    name = getattr(st.user, "name", None) or getattr(st.user, "given_name", None)
    picture = getattr(st.user, "picture", None)

    # Inject Javascript to save details in localStorage if preference is enabled
    st.markdown(
        f"""
        <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" onload='
            try {{
                const pref = localStorage.getItem("save_login_preference");
                if (pref !== "false") {{
                    localStorage.setItem("saved_email", "{email}");
                    localStorage.setItem("saved_name", "{name or ''}");
                    localStorage.setItem("saved_picture", "{picture or ''}");
                    localStorage.setItem("saved_login_active", "true");
                }} else {{
                    localStorage.removeItem("saved_email");
                    localStorage.removeItem("saved_name");
                    localStorage.removeItem("saved_picture");
                    localStorage.removeItem("saved_login_active");
                }}
            }} catch(e) {{
                console.error("Auth localStorage save error:", e);
            }}
        ' style="display:none;">
    """,
        unsafe_allow_html=True,
    )

    # Performance: only update DB timestamps once per session
    skip_upd = st.session_state.get("auth_updated", False)
    user_info = get_or_create_user(email, name, picture, skip_update=skip_upd)

    if not skip_upd:
        st.session_state["auth_updated"] = True

    return user_info
