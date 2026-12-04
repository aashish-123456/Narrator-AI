"""Protocol Intelligence Platform — standalone app.

The same PDF-extraction workspace that lives inside the Healthcare Assistant, but
running on its own with no other tools around it. Everything real lives in the
shared modules; this file only owns the page shell:

    protocol_extractor.py  -> page config + render_pdf_extractor()
        pdf_extractor_ui    (screen)
        pdf_workspace       (split-pane viewer)
        table_render        (table HTML / PDF / JSON)
        pip_theme           (design system)
        pip_bridge          -> pip-platform/.../pip_api (the 18-agent pipeline)

Run it:
    venv\\Scripts\\streamlit.exe run protocol_extractor.py
or double-click run_extractor.bat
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
from pdf_extractor_ui import render_pdf_extractor  # noqa: E402

render_pdf_extractor()
