"""App-level security helpers for the Streamlit UI.

Sign-in itself lives in ``narrator_auth`` (login pages, sessions, Users screen; design 2026-12-28).
This module keeps the deployment defaults and the HTML-escape helper:

* ``ENVIRONMENT`` other than ``local``: CSR_ALLOW_FOREIGN_POPULATION=1 (study-isolation bypass)
  logs a warning, and the fill-input pickle snapshot defaults OFF.
* ``current_user_id`` / ``current_user_label`` return the signed-in user ("local" outside a
  signed-in Streamlit run).
"""
from __future__ import annotations

import html
import os

_TRUE = ("1", "true", "yes", "on")


def environment() -> str:
    return (os.environ.get("ENVIRONMENT") or "local").strip().lower()


def is_local() -> bool:
    return environment() == "local"


def apply_deployment_defaults() -> None:
    """Hosted deployments: safe defaults + refuse known-unsafe flags (M8, H6). Idempotent."""
    if is_local():
        return
    if os.environ.get("CSR_ALLOW_FOREIGN_POPULATION", "").strip().lower() in _TRUE:
        # M8: warn only (USER Dec-28: security changes must not change how the tool works)
        print(f"[security] WARNING: CSR_ALLOW_FOREIGN_POPULATION=1 in ENVIRONMENT={environment()} lets "
              "another study's documents into a CSR -- intended for local debugging only.", flush=True)
    os.environ.setdefault("CSR_SNAPSHOT_FILL_INPUTS", "0")


def current_user_id() -> str:
    """Signed-in username ('local' outside a signed-in Streamlit run)."""
    from narrator_auth.context import current_user
    su = current_user()
    return su.username if su is not None else "local"


def current_user_label() -> str:
    from narrator_auth.context import current_user
    su = current_user()
    return su.display_name if su is not None else "local user"


def user_error(prefix: str, exc: BaseException) -> str:
    """Error text for the screen (security review L4). On a laptop the technical detail is shown,
    as before; on a hosted copy it goes to the server log and the screen gets a plain sentence."""
    detail = f"{type(exc).__name__}: {exc}"
    if is_local():
        return f"{prefix} — {detail}"
    print(f"[error] {prefix}: {detail}", flush=True)
    return f"{prefix}. The details were written to the server log."


def esc(value) -> str:
    """HTML-escape a value before interpolating it into unsafe_allow_html markup (M1)."""
    return html.escape("" if value is None else str(value), quote=True)
