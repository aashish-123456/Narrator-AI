"""Narrator AI entry point with sign-in (design 2026-12-28).

    streamlit run narrator_app.py

Wraps the unchanged page script (protocol_extractor.py) in st.App with the sign-in routes
(/login, /setup, /change-password, /logout, /auth/google...) and the gate that sends signed-out
browsers to /login and refuses their websocket.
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

app = st.App(str(_HERE / "protocol_extractor.py"), routes=web.auth_routes(),
             middleware=[Middleware(SecurityHeaders), Middleware(web.AuthGate)])
