"""Narrator AI page script (the CSR workspace). Started by protocol_extractor.py / narrator_app.py,
which wrap it in st.App with the sign-in pages — do not `streamlit run` this file directly.

Protocol Intelligence Platform — standalone app.

The same PDF-extraction workspace that lives inside the Healthcare Assistant, but
running on its own with no other tools around it. Everything real lives in the
shared modules; this file only owns the page shell:

    narrator_page.py       -> page config + render_pdf_extractor()
        pdf_extractor_ui    (screen)
        pdf_workspace       (split-pane viewer)
        table_render        (table HTML / PDF / JSON)
        pip_theme           (design system)
        pip_bridge          -> pip-platform/.../pip_api (the 18-agent pipeline)

Run it (full app with sign-in):
    venv\\Scripts\\streamlit.exe run protocol_extractor_v2\\protocol_extractor.py
"""
from __future__ import annotations

import sys
from pathlib import Path

_V2_ROOT = Path(__file__).resolve().parent
if str(_V2_ROOT) not in sys.path:
    sys.path.insert(0, str(_V2_ROOT))

import streamlit as st

st.set_page_config(
    page_title="Protocol Intelligence Platform",
    page_icon="📄",
    # Wide + collapsed sidebar: standalone, there is no tool-picker to show, so
    # the whole viewport goes to the document workspace.
    layout="wide",
    initial_sidebar_state="expanded",
)

# Imported after set_page_config: Streamlit requires the page config call to be
# the first Streamlit command in the script, and the UI module touches st at
# import time via the theme.
import app_security  # noqa: E402

app_security.apply_deployment_defaults()

# pip_bridge puts the extraction engine (pip_api) on sys.path; the sign-in code below needs it.
# The entry point already imported it (no-op then).
import pip_bridge  # noqa: E402,F401

# Sign-in (2026-12-28): narrator_app.py serves the login pages and blocks signed-out browsers;
# this check stops the page if the session ended while the tab was open.
from narrator_auth.context import require_user  # noqa: E402

require_user()

from pdf_extractor_ui import render_pdf_extractor  # noqa: E402

render_pdf_extractor()
