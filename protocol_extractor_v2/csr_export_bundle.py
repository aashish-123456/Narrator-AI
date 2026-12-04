"""Hybrid cloud→local Word-export bundle.

The CSR build splits at ``csr_composer_export.run_csr_word_export``: everything
before it (upload → extraction → content generation) is pure data and runs fine
on Linux / Streamlit Cloud; only the Word COM export (``win32com``) needs Windows
+ Microsoft Word.  This module serialises the exact inputs ``run_csr_word_export``
consumes into a single ``.zip`` the user downloads from the cloud app and feeds to
``narrator_local_export.py`` on their Windows machine, where the ``.docx`` is built.

Bundle layout (zip)::

    manifest.json   -- schema, git commit, slug, created_utc, template_name, flags
    payload.pkl     -- {"kwargs": {...run_csr_word_export kwargs...},
                        "session_flags": {csr_fast_build, csr_export_pdf_during_word}}
    template/<name> -- the DEFAULT_TEMPLATE file bytes (best-effort; absent on Linux)

Pickle is used deliberately: both ends run the *same* repo commit, so the app's own
dataclasses/pydantic models round-trip exactly.  ``manifest.json`` records the commit
so the local runner can warn on a mismatch before unpickling.
"""
from __future__ import annotations

import io
import json
import os
import pickle
import subprocess
import zipfile
from datetime import datetime, timezone

SCHEMA = "narrator-csr-export-bundle/1"

# The keyword arguments of csr_composer_export.run_csr_word_export (minus session/log/progress).
# Keep this list in lockstep with that signature.
_EXPORT_KW = (
    "slug", "page", "pkg_docs", "tlf_items", "figures", "synopsis", "objectives",
    "soa", "sap_doc", "sap_951", "sap_url", "sec5", "sec6", "sec912", "sec981",
    "centres", "sec945", "sec5_subs", "sec6_subs", "personnel", "signatures",
    "composition", "comp_version", "section95_model", "abbr_rows", "manual_fill",
    "package_confirmations", "use_composition",
)

# Session flags the export path reads (csr_speed.apply_build_env + run_csr_word_export).
_SESSION_FLAGS = ("csr_fast_build", "csr_export_pdf_during_word")


def _git_commit() -> str:
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        out = subprocess.run(
            ["git", "-C", here, "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return os.environ.get("NARRATOR_GIT_COMMIT", "unknown")


def _template_bytes() -> tuple[str, bytes | None]:
    """Return (name, bytes) for the Word template, or (name, None) if not present
    on this host (e.g. the cloud Linux box, where DEFAULT_TEMPLATE's Windows path
    does not exist — the local runner falls back to its own DEFAULT_TEMPLATE)."""
    try:
        import csr_export as ce
        path = ce.DEFAULT_TEMPLATE
        name = os.path.basename(path)
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                return name, fh.read()
        return name, None
    except Exception:
        return "", None


def make_bundle(session, **kwargs) -> bytes:
    """Serialise the export inputs into bundle zip bytes.

    ``session`` is the Streamlit session_state (or any ``.get``-able mapping);
    ``kwargs`` must supply every name in ``_EXPORT_KW`` (the same values the UI
    passes to ``run_csr_word_export``).  Returns the zip as ``bytes`` suitable for
    ``st.download_button``.
    """
    missing = [k for k in _EXPORT_KW if k not in kwargs]
    if missing:
        raise ValueError(f"make_bundle missing export kwargs: {missing}")
    export_kwargs = {k: kwargs[k] for k in _EXPORT_KW}

    def _sget(k):
        try:
            return session.get(k)
        except Exception:
            return None

    session_flags = {k: _sget(k) for k in _SESSION_FLAGS}

    payload = {"kwargs": export_kwargs, "session_flags": session_flags}
    try:
        pkl = pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception as e:  # surface the unpicklable field clearly
        raise RuntimeError(
            f"Could not serialise export inputs ({type(e).__name__}: {e}). "
            "An export input holds a non-picklable object.") from e

    tpl_name, tpl_bytes = _template_bytes()
    manifest = {
        "schema": SCHEMA,
        "app": "narrator-csr",
        "git_commit": _git_commit(),
        "slug": kwargs.get("slug") or "CSR",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "template_name": tpl_name,
        "template_embedded": bool(tpl_bytes),
        "session_flags": session_flags,
        "python": f"{os.sys.version_info.major}.{os.sys.version_info.minor}",
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        zf.writestr("payload.pkl", pkl)
        if tpl_bytes is not None and tpl_name:
            zf.writestr(f"template/{tpl_name}", tpl_bytes)
    return buf.getvalue()


def load_bundle(src) -> dict:
    """Read a bundle (path or bytes) → {manifest, kwargs, session_flags,
    template_name, template_bytes}.  Used by narrator_local_export.py."""
    if isinstance(src, (bytes, bytearray)):
        zf_src = io.BytesIO(src)
    else:
        zf_src = src  # path or file-like
    with zipfile.ZipFile(zf_src, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        payload = pickle.loads(zf.read("payload.pkl"))
        tpl_name = manifest.get("template_name") or ""
        tpl_bytes = None
        inner = f"template/{tpl_name}"
        if tpl_name and inner in zf.namelist():
            tpl_bytes = zf.read(inner)
    return {
        "manifest": manifest,
        "kwargs": payload["kwargs"],
        "session_flags": payload.get("session_flags") or {},
        "template_name": tpl_name,
        "template_bytes": tpl_bytes,
    }
