"""Who is signed in, from inside the Streamlit script (the cookie arrives with the websocket)."""
from __future__ import annotations

from .sessions import COOKIE_NAME, SessionUser


def current_user() -> SessionUser | None:
    """Resolved on every script run, so a switched-off user or a revoked session takes effect on
    the next interaction even if the browser tab stays open. None outside a Streamlit run."""
    try:
        import streamlit as st
        token = st.context.cookies.get(COOKIE_NAME)
    except Exception:
        return None
    if not token:
        return None
    from pip_api.db.base import session_scope
    from . import sessions
    with session_scope() as db:
        return sessions.resolve(db, token)


def require_user() -> SessionUser:
    import streamlit as st
    su = current_user()
    if su is None:
        st.warning("You're signed out. Sign in again to keep working.")
        st.markdown('<a href="/login" target="_self">Go to sign in</a>', unsafe_allow_html=True)
        st.stop()
    return su
