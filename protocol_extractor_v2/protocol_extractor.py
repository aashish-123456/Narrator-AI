"""Narrator AI — full app entry point (sign-in + Study Library + CSR workspace).

    venv\\Scripts\\streamlit.exe run protocol_extractor_v2\\protocol_extractor.py

Same app as narrator_app.py (both work). Streamlit sees the `app = st.App(...)` line below and serves
the page script (narrator_page.py) with the sign-in routes (/login, /setup, /change-password,
/logout, /auth/google...) and the gate that sends signed-out browsers to /login.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import pip_bridge  # noqa: E402,F401  -- loads .env and the app database settings first
import streamlit as st  # noqa: E402
from starlette.middleware import Middleware  # noqa: E402

from narrator_auth import web  # noqa: E402
from narrator_auth.headers import SecurityHeaders  # noqa: E402

app = st.App(str(_HERE / "narrator_page.py"), routes=web.auth_routes(),
             middleware=[Middleware(SecurityHeaders), Middleware(web.AuthGate)])
