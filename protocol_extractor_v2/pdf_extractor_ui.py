"""Protocol Intelligence Platform — the PDF Analysis screen.

Presentation only. All extraction is done by the 18-agent pipeline via
`pip_bridge`; all styling comes from `pip_theme`. Nothing here parses a PDF and
nothing here invents a colour.

Layout:
    header bar  -> product + live provider status
    drop zone   -> upload + Extract
    result head -> coverage ring, chips, stat tiles
    tabs        -> Workspace | Segments | Tables | Images | Index | Export | QA
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

_UI_ROOT = Path(__file__).resolve().parent
if str(_UI_ROOT) not in sys.path:
    sys.path.insert(0, str(_UI_ROOT))


def _esc(s) -> str:
    """Escape a short string for inline HTML (filenames, labels)."""
    return html.escape("" if s is None else str(s))


_SAFE_TAG_RE = None


def _safe_md(s) -> str:
    """M1: document / LLM text rendered with unsafe_allow_html. Escape ALL markup, then restore only
    attribute-free formatting tags (<br>, <b>, <i>, <sup> ...), so a crafted PDF cannot inject
    <img onerror=...> / <script> into a reviewer's session. Markdown syntax is untouched."""
    global _SAFE_TAG_RE
    if _SAFE_TAG_RE is None:
        import re as _re
        _SAFE_TAG_RE = _re.compile(r"&lt;(/?)(br|b|i|em|strong|u|sup|sub|p)\s*/?&gt;", _re.I)
    t = html.escape("" if s is None else str(s), quote=False)
    return _SAFE_TAG_RE.sub(lambda m: f"<{m.group(1)}{m.group(2).lower()}>", t)

import streamlit as st
import streamlit.components.v1 as components

import csr_assembly
import csr_builder
import csr_composition
import csr_export
import csr_figures
import csr_synopsis
import doc_identifier
import pip_theme
from pdf_workspace import MAX_EMBEDDED_PAGES, workspace_html
from pip_bridge import (
    CATEGORY_LABEL,
    ExtractionResult,
    crop_region,
    extract_pdf,
    list_library,
    load_document,
    provider_info,
    review_region,
    visible_tables,
)
from table_render import table_html, table_json, table_pdf
from csr_upload_service import process_upload, public_ingestion, upload_disposition
from csr_exc import swallow

STAGES = [
    ("classification", "Classify"), ("layout", "Layout"), ("text", "Text"),
    ("ocr", "OCR"), ("tables", "Tables"), ("visuals", "Images"),
    ("diagrams", "Diagrams"), ("captions", "Captions"), ("structure", "Index"),
    ("validation", "Validate"), ("export", "Export"),
]


# ======================================================================= entry
# Sidebar navigation: (key, label, icon). Maps the mockup's screens onto the
# app's real capabilities -- no fabricated dashboards.
# Monochrome glyphs (not emoji): they inherit the row's text colour, so an
# inactive row reads grey and the active row's icon turns indigo with its label.
NAV = [
    ("library",    "Study Library",      "home"),
    ("intake",     "Intake",             "up"),
    ("studio",     "Studio",             "studio"),
    ("tables",     "Tables",             "grid"),
    ("images",     "Images & Diagrams",  "image"),
    ("index",      "Index & Segments",   "list"),
    ("review",     "Review",             "shield"),
    ("csr",        "CSR Composer",       "pencil"),
    ("validation", "Validation",         "list"),
    ("exports",    "Package",            "download"),
    ("users",      "Users",              "shield"),
]
_NAV_CRUMB = {k: lbl for k, lbl, _ in NAV}

PAGE_META = {
    "users":      ("Users", "Create accounts for your team, reset passwords and choose who can see everyone's files."),
    "library":    ("Study Library", "Open a saved extraction or start a new intake."),
    "intake":     ("Intake", "Upload Protocol, SAP and TLF. The 18-agent pipeline classifies, extracts and validates every page."),
    "studio":     ("Extraction Studio", "Review the document beside its extracted content — text, tables, JSON and per-region provenance."),
    "tables":     ("Tables", "Every table reconstructed from the protocol, with structured HTML, CSV, JSON and PDF exports."),
    "images":     ("Images & Diagrams", "Figures, flowcharts and captions — with diagrams decomposed into node-and-edge graphs."),
    "index":      ("Index & Segments", "The document's table of contents and section structure, extracted separately."),
    "review":     ("Review Queue", "Regions the pipeline is not confident about, worst first. Accept and Fail are saved to the database."),
    "csr":        ("CSR Composer", "Build content from Protocol · TLF · SAP, then export the ICH E3 Word CSR (reference: Deucrictibant PHA022121-C306)."),
    "validation": ("Validation", "Per-page coverage, quality checks and the extracted document metadata."),
    "exports":    ("Package", "Download the full extraction as Markdown, JSON, segment PDFs, table files or a complete package."),
}


@st.cache_resource(show_spinner=False)
def _result_store() -> dict:
    """A process-global one-slot store for the last extraction result.

    The sidebar navigates with real ?nav= links, and clicking one triggers a full
    browser reload -> a brand-new Streamlit session with empty st.session_state.
    So the freshly-extracted result (kept in session_state) would vanish the first
    time you clicked Tables/Images. This cache_resource dict lives at process scope,
    survives those reloads, and lets us rehydrate session_state after one. Single
    local user, so one 'last' slot is the right model.
    """
    return {}


def _tenant_store() -> dict:
    """H1: the process-global store, partitioned per signed-in user ('local' on a laptop) so a
    reload never rehydrates another user's documents."""
    from narrator_auth.context import current_user
    _su = current_user()
    return _result_store().setdefault(_su.username if _su is not None else "local", {})


# --- typed multi-document state (Protocol / SAP / TLF) -----------------------
# The CSR Builder assembles from up to three document types, so the app holds a
# list of {kind, result, name} instead of a single result. The other tabs still
# operate on one "primary" document (the Protocol, or the most recent upload).
def _docs() -> list:
    return st.session_state.setdefault("pip_docs", [])


def _primary_result():
    docs = _docs()
    for d in docs:
        if d["kind"] == "protocol":
            return d["result"]
    return docs[-1]["result"] if docs else None


def _protocol_embeds_sap(proto_result) -> bool:
    """Whether the protocol document embeds SAP content (combined Protocol+SAP file). Cached per
    protocol identity so the deterministic classifier scan runs once, not every rerun."""
    if proto_result is None:
        return False
    try:
        import study_package_gate as _spg
        key = "_combined_sap::" + _spg._content_hash(proto_result)
        cache = st.session_state.setdefault("_combined_sap_cache", {})
        if key not in cache:
            cache[key] = bool(_spg._embeds_sap(proto_result))
        return cache[key]
    except Exception:
        return False


def _sap_source_result():
    """The SAP source document: the uploaded SAP if present, else the combined Protocol+SAP file.
    Used by the SAP-consuming build paths that read _docs() directly."""
    docs = _docs()
    sap = next((d["result"] for d in docs if d["kind"] == "sap"), None)
    if sap is not None:
        return sap
    proto = next((d["result"] for d in docs if d["kind"] == "protocol"), None)
    return proto if _protocol_embeds_sap(proto) else None


def _sync_store() -> None:
    st.session_state["pip_result"] = _primary_result()
    _tenant_store()["docs"] = _docs()
    _tenant_store()["last"] = st.session_state["pip_result"]


def _add_doc(kind: str, result, name: str) -> None:
    docs = _docs()
    if kind in ("protocol", "sap"):            # singular: one Protocol, one SAP
        docs[:] = [d for d in docs if d["kind"] != kind]
    docs.append({"kind": kind, "result": result, "name": name})
    _sync_store()


def _display_table_md(md: str) -> str:
    """Escape lone '*' footnote markers so Markdown renders them literally on screen,
    while preserving intentional **bold** section labels. Display-only -- the stored
    it.markdown stays raw so the Word export keeps the plain '*'."""
    out = []
    for line in md.split("\n"):
        # split on **bold** spans; escape asterisks only OUTSIDE them
        parts = re.split(r"(\*\*.*?\*\*)", line)
        out.append("".join(p if p.startswith("**") else p.replace("*", "\\*")
                           for p in parts))
    return "\n".join(out)


def render_pdf_extractor() -> None:
    pip_theme.inject()
    # Rehydrate the whole doc set after a reload-based nav click dropped the session.
    if not st.session_state.get("pip_docs"):
        stored = _tenant_store().get("docs")
        if stored:
            st.session_state["pip_docs"] = stored
    docs = _docs()

    # A clickable Study Library card navigates via ?open=<id>: load that stored extraction
    # into the session once, then _open_library_doc hands off to its landing view (review/studio).
    open_id = st.query_params.get("open")
    if open_id:
        del st.query_params["open"]
        try:
            row = next((x for x in list_library() if str(x["id"]) == str(open_id)), None)
        except Exception:
            row = None
        if row is not None:
            _open_library_doc(row)          # loads, adds to session, sets nav, reruns

    valid = {k for k, _, _ in NAV}
    active = st.query_params.get("nav") or st.session_state.get("pip_nav", "library")
    if active not in valid:
        active = "library"
    st.session_state.pip_nav = active

    # Keep the Protocol as the "primary" (CSR slug, cross-doc defaults).
    st.session_state["pip_result"] = _primary_result() or _tenant_store().get("last")

    # The active document the per-document views render, chosen by ?doc=<index> in
    # the sidebar's Sources group. Defaults to the Protocol, else the first upload.
    doc_idx = None
    active_result: ExtractionResult | None = None
    if docs:
        try:
            doc_idx = int(st.query_params.get("doc"))
        except (TypeError, ValueError):
            doc_idx = None
        if doc_idx is None or not (0 <= doc_idx < len(docs)):
            doc_idx = next((i for i, d in enumerate(docs) if d["kind"] == "protocol"), 0)
        active_result = docs[doc_idx]["result"]

    _sidebar(active_result, active, docs, doc_idx)
    _topbar(active_result, active)

    title, desc = PAGE_META.get(active, ("", ""))
    if title:
        pip_theme.page_header(title, desc)

    # After a browser reconnect (laptop lock, network blip) the new session has no job id; pick up
    # this user's own running / unconsumed build so progress and results show again (2026-12-29).
    try:
        import app_security as _aps_re
        import csr_ui_jobs as _cj_re
        _me = _aps_re.current_user_id()
        _cj_re.reattach(st.session_state, "csr_content_job_id", "CSR content", _me)
        _cj_re.reattach(st.session_state, "csr_export_job_id", "CSR Word export", _me)
    except Exception as _re_exc:  # never block the page
        from csr_exc import swallow as _sw_re
        _sw_re(_re_exc, "csr_job_reattach")
    _g_cjid = st.session_state.get("csr_content_job_id")
    _g_ejid = st.session_state.get("csr_export_job_id")
    if _g_cjid or _g_ejid:
        import csr_ui_jobs as _cj_global
        for _gjid, _glabel in ((_g_cjid, "content"), (_g_ejid, "Word export")):
            if not _gjid:
                continue
            _g_job = _cj_global.poll_job(_gjid)
            if _g_job and _g_job.status == "running":
                if active != "csr":
                    st.warning(
                        f"⏳ **CSR {_glabel} build in progress** "
                        f"(~{int((_g_job.progress_frac or 0) * 100)}%) — "
                        f"**{_esc(_g_job.phase or 'Working…')[:80]}**. "
                        "Open **CSR Composer** for the live progress bar and log.",
                        icon="ℹ️",
                    )
                    st.progress(_g_job.progress_frac or 0.0)
                elif not hasattr(st, "fragment") and _gjid == _g_cjid:
                    _cj_global.render_progress_panel(_g_job)

    if active == "library":
        _library_view()
    elif active == "users":
        from narrator_auth import users_view
        from narrator_auth.context import current_user
        users_view.render(current_user())
    elif active == "intake":
        _intake_view(active_result)
    elif active == "review" and st.query_params.get("preview") == "identity-queue":
        import csr_phase15_reviewer_authorization as phase15
        phase15.render_isolated_review()
    elif active == "csr":
        _csr(active_result)
    elif not docs:
        _need_document()
    elif active == "studio":
        _workspace(active_result)
    elif active == "tables":
        _tables(active_result)
    elif active == "images":
        _visuals(active_result)
    elif active == "index":
        _index(active_result)
        st.write("")
        _segments(active_result)
    elif active == "review":
        _review_view(active_result)
    elif active == "validation":
        _qa(active_result)
    elif active == "exports":
        _exports(active_result)


# Inline SVG line icons (Lucide-style), coloured via currentColor so a row's
# text colour drives its icon. Kept here so the sidebar is one self-contained unit.
_SVG = {
    "brand":  '<path d="M12 3l9 9-9 9-9-9z"/>',
    "home":   '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9 21v-6h6v6"/>',
    "studio": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
              '<path d="M14 3v5h5"/><circle cx="11.3" cy="15" r="2.2"/><path d="m15 18.7-1.3-1.3"/>',
    "grid":   '<rect x="3" y="3" width="18" height="18" rx="2.2"/>'
              '<path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
    "image":  '<rect x="3" y="3" width="18" height="18" rx="2.2"/>'
              '<circle cx="8.5" cy="8.5" r="1.6"/><path d="m21 15-5-5L5 21"/>',
    "list":   '<path d="M8 6h13M8 12h13M8 18h13"/><path d="M3.5 6h.01M3.5 12h.01M3.5 18h.01"/>',
    "pencil": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "shield": '<path d="M12 3l7 3v6c0 4.5-3 7.6-7 9-4-1.4-7-4.5-7-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "download": '<path d="M12 3v12"/><path d="m7 11 5 5 5-5"/><path d="M5 21h14"/>',
    "up":       '<path d="M12 19V5"/><path d="m5 12 7-7 7 7"/>',
    "chev":   '<path d="m6 9 6 6 6-6"/>',
    "sun":    '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4'
              'M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon":   '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
}


def _svg(name: str) -> str:
    return (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        f'stroke-linecap="round" stroke-linejoin="round">{_SVG[name]}</svg>'
    )


def _icon(name: str) -> str:
    return f'<span class="ic">{_svg(name)}</span>'


def _qp(nav: str, doc) -> str:
    """A ?nav=&doc= query string that preserves the active document across clicks."""
    return f"?nav={nav}" + (f"&doc={doc}" if doc is not None else "")


def _navlink(key: str, label: str, icon: str, active: str, doc, badge=None) -> str:
    """One nav row as a real link -- clicking sets ?nav=<key>&doc=<i>, read on rerun."""
    cls = "on" if key == active else ""
    b = f'<span class="bdg {badge[1]}">{badge[0]}</span>' if badge else ""
    return (
        f'<a href="{_qp(key, doc)}" target="_self" class="{cls}">'
        f'{_icon(icon)}<span class="tx">{label}</span>{b}</a>'
    )


def _source_subitems(docs, doc_idx, active) -> str:
    """Document switcher rows (Protocol / TLF / SAP) rendered inside the Extraction
    Studio sub-tree. Clicking one makes it the active document every extraction view
    renders; the current view (?nav) is preserved."""
    out = ""
    for i, d in enumerate(docs):
        on = "on" if i == doc_idx else ""
        out += (
            f'<a href="{_qp(active, i)}" target="_self" class="src {on}" '
            f'title="{_KIND_LABEL[d["kind"]]} — {_esc(d["name"])}">'
            f'<span class="k {d["kind"]}">{_KIND_LABEL[d["kind"]]}</span>'
            f'<span class="tx">{_esc(d["name"])}</span></a>'
        )
    if out:
        out = '<div class="pip-sublabel">Documents</div>' + out
    return out


def _open_review_count(result) -> int:
    if result is None:
        return 0
    return sum(
        1 for p in result.pages for r in p.regions
        if r.status in ("needs_review", "failed")
    )


@st.cache_data(show_spinner=False)
def _encode_logo(path: str, _mtime: float, mime: str) -> str:
    """Base64 data URI for the brand logo file. Cached on (path, mtime) so a newly-added or
    updated logo is picked up without an app restart, but re-encoded only when the file changes."""
    import base64
    with open(path, "rb") as f:
        return f"data:{mime};base64,{base64.b64encode(f.read()).decode()}"


def _brand_logo_uri() -> str:
    """The Narrator AI brand logo as a base64 data URI, from assets/narrator_logo.<ext>, or "" if
    none is present. Drop a PNG/JPG/WEBP/SVG named narrator_logo into protocol_extractor_v2/assets/
    to use it as the sidebar brand (the cheap glob runs each render; encoding is cached by mtime)."""
    import glob
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    mimes = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml"}
    for fp in sorted(glob.glob(os.path.join(here, "assets", "narrator_logo.*"))):
        ext = os.path.splitext(fp)[1].lower()
        if ext not in mimes:
            continue
        try:
            return _encode_logo(fp, os.path.getmtime(fp), mimes[ext])
        except Exception:
            continue
    return ""


def _brand_html() -> str:
    """The sidebar brand block: the Narrator AI logo image when assets/narrator_logo.* exists,
    else the built-in mark + wordmark fallback."""
    uri = _brand_logo_uri()
    if uri:
        return (f'<div class="pip-brandlogo"><img src="{uri}" alt="Narrator AI — '
                'Clinical Study Intelligence"/></div>')
    return (
        '<div class="pip-brandbox">'
        f'<div class="pip-logo2">{_svg("brand")}</div>'
        '<div class="pip-brandtxt"><div class="nm">Narrator AI</div>'
        '<div class="sub">Clinical Document AI</div></div></div>'
    )


@st.cache_data(ttl=60, show_spinner=False)
def _vision_on_cached() -> bool:
    """Whether a vision provider is configured, for the sidebar status line.

    Uses pip_bridge.vision_available() (build_provider only — NO network probe), not
    provider_info() (which calls the 8 s _ollama_ready() probe). The sidebar renders on first
    paint and on every rerun, so it must not block on the endpoint. Cached briefly on top so
    even the cheap settings read is not repeated on every interaction."""
    try:
        from pip_bridge import vision_available
        return bool(vision_available())
    except Exception:
        return False


def _sidebar(result, active: str, docs: list, doc_idx) -> None:
    """The branded nav rail (custom clickable HTML)."""
    vision_on = _vision_on_cached()

    n_rev = _open_review_count(result)
    val_badge = None
    if result is not None:
        if n_rev:
            val_badge = (f"Review ({n_rev})", "warn")
        elif result.coverage >= 99.99:
            val_badge = ("Ready", "ok")
        else:
            val_badge = (f"{result.coverage:.0f}%", "muted")

    brand = _brand_html()
    # Extraction Studio is a collapsible <details>: the summary is the studio link
    # + a chevron; everything (document switcher + views) lives in its sub-tree.
    studio_group = active in ("studio", "tables", "images", "index")
    grp_on = "on" if active == "studio" else ""
    studio = (
        f'<details class="pip-group"{" open" if (studio_group or docs) else ""}>'
        '<summary>'
        f'<a href="{_qp("studio", doc_idx)}" target="_self" class="grouplink {grp_on}">'
        f'{_icon("studio")}<span class="tx">Studio</span></a>'
        f'<span class="pip-chev2">{_svg("chev")}</span></summary>'
        '<div class="pip-sub">'
        + _source_subitems(docs, doc_idx, active)
        + '<div class="pip-sublabel">Views</div>'
        + _navlink("tables", "Tables", "grid", active, doc_idx)
        + _navlink("images", "Images &amp; Diagrams", "image", active, doc_idx)
        + _navlink("index", "Index &amp; Segments", "list", active, doc_idx)
        + "</div></details>"
    )
    rev_badge = (str(n_rev), "warn") if n_rev else None
    nav = (
        '<div class="pip-navlabel">Workspace</div><div class="pip-nav">'
        + _navlink("library", "Study Library", "home", active, doc_idx)
        + _navlink("intake", "Intake", "up", active, doc_idx)
        + studio
        + _navlink("review", "Review", "shield", active, doc_idx, rev_badge)
        + '<div class="pip-navdiv"></div>'
        + _navlink("csr", "CSR Composer", "pencil", active, doc_idx)
        + _navlink("validation", "Validation", "list", active, doc_idx, val_badge)
        + _navlink("exports", "Package", "download", active, doc_idx)
        + "</div>"
    )
    status = (
        ""
        if vision_on
        else '<div class="pip-side-status"><span class="dot"></span>'
        "No vision model configured</div>"
    )
    from narrator_auth.context import current_user
    _su = current_user()
    if _su is not None and _su.is_admin:
        nav += ('<div class="pip-navlabel">Admin</div><div class="pip-nav">'
                + _navlink("users", "Users", "shield", active, doc_idx) + "</div>")
    _nm = _su.display_name if _su is not None else "Local user"
    _ini = "".join(w[0] for w in _nm.split()[:2]).upper() or "?"
    _role = ("Administrator" if _su.is_admin else "User") if _su is not None else "Not signed in"
    user = (
        f'<div class="pip-userbox"><div class="pip-avatar">{_esc(_ini)}</div>'
        f'<div class="u"><div class="n">{_esc(_nm)}</div>'
        f'<div class="r">{_esc(_role)}</div></div>'
        + ('<a href="/logout" target="_self" style="font-size:13px;font-weight:600;color:#4f46e5;'
           'text-decoration:none;white-space:nowrap">Sign out</a>' if _su is not None else "")
        + '</div>'
    )

    st.sidebar.markdown(brand + nav + status + user, unsafe_allow_html=True)


def _topbar(result, active: str) -> None:
    """Slim breadcrumb bar. Shows the document + coverage once one is loaded."""
    crumb = _NAV_CRUMB.get(active, "")
    if result is not None:
        cov = result.coverage
        colour = "#16a34a" if cov >= 99.99 else ("#c98a04" if cov >= 90 else "#dc2626")
        right = (
            f'<span class="pip-status"><span class="dot"></span>'
            f'{result.filename[:42]}</span>'
            f'<span class="pip-plan" style="background:{colour}22;color:{colour};'
            f'border-color:{colour}55;">{cov:.0f}% coverage</span>'
        )
    else:
        right = '<span class="pip-status"><span class="dot off"></span>No document loaded</span>'
    extra = ""
    n_rev = _open_review_count(result)
    if n_rev:
        extra = (
            f'<span class="pip-plan" style="background:#fdf1dd;color:#bd7b00;'
            f'border-color:#f5d9a8;">Review {n_rev}</span>'
        )
    st.markdown(
        f'<div class="pip-top"><span class="pip-crumb">Extraction · <b>{crumb}</b></span>'
        f'<div class="spacer"></div>{right}{extra}</div>',
        unsafe_allow_html=True,
    )


def _need_document() -> None:
    st.markdown(
        '<div class="pip-empty">No document in this session. Open <b>Intake</b> to '
        "upload, or <b>Study Library</b> to reopen a saved extraction.</div>",
        unsafe_allow_html=True,
    )
    c1, c2, _ = st.columns([1, 1, 2])
    if c1.button("Go to Intake", type="primary"):
        st.session_state.pip_nav = "intake"
        st.query_params["nav"] = "intake"
        st.rerun()
    if c2.button("Study Library"):
        st.session_state.pip_nav = "library"
        st.query_params["nav"] = "library"
        st.rerun()


_KIND_ORDER = ["Protocol", "SAP", "TLF"]
_KIND_LABEL = {"protocol": "Protocol", "sap": "SAP", "tlf": "TLF"}


def _guess_kind(name: str) -> str:
    n = name.lower()
    if "sap" in n or "statistical analysis" in n:
        return "SAP"
    if any(k in n for k in ("tlf", "tables and figures", "listing", "tfl", "figures")):
        return "TLF"
    return "Protocol"


def _classify_upload(f):
    """Identify an uploaded file by its CONTENT (Document Identity Engine), cached per file so the
    scan runs once, not on every Streamlit rerun. Returns a doc_identifier.DocClass."""
    try:
        data = f.getvalue()                       # does not consume the stream (unlike .read())
    except Exception:
        return None
    key = f"cls_{f.name}_{len(data)}"
    cached = st.session_state.get(key)
    if cached is None:
        # Deterministic first (fingerprints + layout, no network), then escalate to the
        # semantic LLM layer ONLY when the fast read is genuinely unsure. The LLM path makes
        # a blocking gemma call per file, so running it unconditionally made the "Identifying
        # documents…" step hang (and the uploader feel unresponsive) whenever Ollama was slow
        # or unreachable. A confident protocol/SAP/TLF read now returns instantly.
        try:
            cached = doc_identifier.classify_document(data, f.name, use_llm=False)
            if cached is None or getattr(cached, "review_required", False) \
                    or (getattr(cached, "label", "") or "unknown") == "unknown":
                cached = doc_identifier.classify_document(data, f.name, use_llm=True)
        except Exception:
            cached = None
        st.session_state[key] = cached
    return cached


_ID_COLORS = {"protocol": "#2f6fed", "sap": "#8a4bd6", "tlf": "#1f9d6b", "unknown": "#9aa3b2"}


def _identity_badge(cls) -> None:
    """A compact identity read-out under a file row: suggested type, confidence, evidence for and
    against, and a review flag when the engine is not sure (or the document is a combined one)."""
    if cls is None:
        return
    color = _ID_COLORS.get(cls.dominant_purpose or cls.label, "#9aa3b2")
    name = cls.label_name
    inv = getattr(cls, "tlf_inventory", None) or {}
    components = ""
    if cls.label == "tlf" and inv.get("total"):
        components = (f"Tables: {inv.get('tables', 0)} · Figures: {inv.get('figures', 0)} · "
                     f"Listings: {inv.get('listings', 0)}")
    review = getattr(cls, "review_required", False) or cls.decision == "human_review" \
        or cls.label == "unknown"
    tag = ("⚠ confirm" if review else "auto") + (" · mixed" if cls.mixed else "")
    tagbg = "#fbeecb" if review else "#e8f0ff"
    tagfg = "#8a6d1a" if review else "#2f6fed"
    llm = " · semantic✓" if getattr(cls, "llm_used", False) else ""
    ev = ", ".join((cls.evidence.get(cls.dominant_purpose) or [])[:5]) \
        if cls.dominant_purpose in cls.evidence else ""
    against = ", ".join(cls.contradictions[:3]) if cls.contradictions else ""
    rules = ", ".join(getattr(cls, "rules_fired", [])[:6])
    body = (
        f'<div style="margin:2px 0 12px;padding:8px 12px;border-left:3px solid {color};'
        f'background:#f7f9fc;border-radius:6px;font-size:12px;color:#3a424e;">'
        f'<span style="font-weight:700;color:{color};">{_esc(name)}</span> '
        f'<span style="color:#5a626e;">· {cls.confidence:.0f}% confidence</span> '
        f'<span style="background:{tagbg};color:{tagfg};border-radius:10px;padding:1px 8px;'
        f'font-size:10.5px;font-weight:700;margin-left:6px;">{_esc(tag)}{llm}</span>'
    )
    if components:
        body += (f'<div style="margin-top:4px;color:#1f9d6b;font-weight:600;">'
                 f'Components — {_esc(components)}</div>')
    if ev:
        body += f'<div style="margin-top:4px;color:#4a525e;"><b>Evidence:</b> {_esc(ev)}</div>'
    if against:
        body += f'<div style="margin-top:2px;color:#9a6a2a;"><b>Against:</b> {_esc(against)}</div>'
    if getattr(cls, "rationale", ""):
        body += (f'<div style="margin-top:2px;color:#5a626e;">{_esc(cls.rationale[:320])}</div>')
    elif cls.note:
        body += f'<div style="margin-top:2px;color:#6a727e;font-style:italic;">{_esc(cls.note)}</div>'
    if rules:
        body += (f'<div style="margin-top:3px;color:#8b95a5;font-family:ui-monospace,Menlo,'
                 f'monospace;font-size:10.5px;">rules: {_esc(rules)}</div>')
    body += "</div>"
    st.markdown(body, unsafe_allow_html=True)


def _extract_batch(files) -> None:
    """Extract each uploaded file under the type the user tagged it with."""
    prog = st.progress(0.0, text="starting…")
    n = len(files)
    for i, f in enumerate(files):
        kind = st.session_state.get(f"kind_{f.name}", _guess_kind(f.name)).lower()
        if any(d["name"] == f.name and d["kind"] == kind for d in _docs()):
            continue  # already extracted under this type
        def cb(stage, frac, i=i, name=f.name):
            prog.progress(min(1.0, (i + frac) / n), text=f"{name} · {stage}")
        try:
            data = f.getvalue()
            ingested = process_upload(data, f.name, source_type=kind.upper())
            st.session_state.setdefault("csr_upload_ingestions", []).append(public_ingestion(ingested))
            disposition = upload_disposition(ingested, f.name)
            if disposition == "stop":
                st.error(f"{f.name} — {ingested.get('status')}. No password is stored, and extraction did not continue.")
                continue
            if disposition == "review_required":
                st.warning(f"{f.name} — REVIEW_REQUIRED. OCR did not read this file, and it was not treated as an empty result.")
                continue
            if disposition == "adapter_only":
                if ingested.get("status") == "EXTRACTED":
                    st.info(f"{f.name} was ingested by the document adapter. PDF studio extraction was not run.")
                else:
                    st.warning(f"{f.name} — {ingested.get('status')}.")
                continue
            if ingested.get("status") == "REVIEW_REQUIRED":
                st.warning(f"{f.name} has pages that need review. Existing PDF extraction will still run for pages that already have text.")
            _vsets = _protocol_version_sets(data, kind)
            if _vsets:
                st.info(f"{f.name}: {len(_vsets)} protocol versions detected — extracting each so a "
                        f"CSR can be built for every version (shared SAP/TLF).")
                for _lab, _vbytes, _rep in _vsets:
                    _vname = f"{f.name} [{_lab}]"
                    _vres = extract_pdf(_vbytes, _vname, cb)
                    _add_doc(kind, _vres, _vname)
                    _register_version_amendment(_vres, _rep)
            else:
                data = _strip_old_protocol_versions(data, f.name)
                res = extract_pdf(data, f.name, cb)
            _add_doc(kind, res, f.name)
        except Exception as e:
            import app_security as _aps
            st.error(_aps.user_error(f.name, e))
    prog.empty()
    primary = _primary_result()
    land = "review" if primary is not None and primary.review_count else "studio"
    st.session_state["pip_nav"] = land
    st.query_params["nav"] = land
    if "doc" in st.query_params:
        del st.query_params["doc"]
    st.rerun()


def _doc_set_panel() -> None:
    """The set of documents in the workspace, grouped by type."""
    docs = _docs()
    if not docs:
        st.markdown(
            '<div class="pip-card"><div class="t">One workspace, three sources</div>'
            '<div class="b">Upload the <b>Protocol</b>, the <b>SAP</b> and the '
            "<b>TLFs</b>, tag each file with its type, and extract. The CSR Builder "
            "then assembles a report from all three.</div></div>",
            unsafe_allow_html=True,
        )
        return
    rows = ""
    for d in docs:
        r = d["result"]
        rows += (
            f'<div class="pip-docrow"><span class="k {d["kind"]}">{_KIND_LABEL[d["kind"]]}</span>'
            f'<span class="nm">{_esc(d["name"])[:32]}</span>'
            f'<span class="cv">{r.page_count}p · {r.coverage:.0f}%</span></div>'
        )
    st.markdown(
        f'<div class="pip-card"><div class="t">Workspace documents</div>{rows}</div>',
        unsafe_allow_html=True,
    )
    if st.button("Clear all documents", key="clear_docs"):
        _docs().clear()
        _sync_store()
        st.rerun()


def _intake_view(result) -> None:
    """Typed multi-file upload, the six-stage tracker, and per-document insights."""
    _step_tracker(result)

    up, act = st.columns([3, 2])
    with up:
        st.markdown('<div class="pip-sec">Upload documents</div>', unsafe_allow_html=True)
        uploaded = st.file_uploader(
            "Upload documents",
            type=["pdf", "png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp", "docx", "xlsx"],
            accept_multiple_files=True,
            label_visibility="collapsed",
            help="Upload the Protocol, the SAP and the TLFs. PDF and images still use the "
                 "existing extraction path. DOCX and XLSX stay on the document adapter. "
                 "An encrypted PDF is not opened on this screen, and a password is never stored.",
        )
        if uploaded:
            st.markdown('<div class="pip-fieldlab">Detected type — confirm or override</div>',
                        unsafe_allow_html=True)
            with st.spinner("Identifying documents…"):
                classes = {}
                for f in uploaded:
                    if Path(f.name).suffix.lower() in {".docx", ".xlsx"}:
                        classes[f.name] = None
                    else:
                        classes[f.name] = _classify_upload(f)
            for f in uploaded:
                cls = classes.get(f.name)
                suggested = cls.ui_kind if cls is not None else _guess_kind(f.name)
                rc = st.columns([3, 2])
                rc[0].markdown(f'<div class="pip-filerow">📄 {_esc(f.name)[:34]}</div>',
                               unsafe_allow_html=True)
                rc[1].selectbox(
                    "type", _KIND_ORDER, index=_KIND_ORDER.index(suggested),
                    key=f"kind_{f.name}", label_visibility="collapsed",
                )
                _identity_badge(cls)
            if st.button(f"Extract {len(uploaded)} document(s)", type="primary",
                         use_container_width=True):
                _extract_batch(uploaded)

    with act:
        _doc_set_panel()

    if result is None:
        _hero()
        return

    _result_head(result)
    _insight_tiles(result)
    _detected_info(result)


def _step_tracker(result) -> None:
    """Six-stage narrative tracker (mockup-style), reflecting real state.

    Once a document is extracted, Upload -> Content Extraction are genuinely done;
    CSR Mapping and Generation stay pending because they are a separate action in
    the CSR Builder -- so the tracker never claims work that has not happened.
    """
    steps = [
        ("Upload", "Document received"),
        ("AI Understanding", "Classifying content"),
        ("Structure Detection", "Layout &amp; sections"),
        ("Content Extraction", "Text, tables, images"),
        ("CSR Mapping", "Template alignment"),
        ("CSR Generation", "Draft"),
    ]
    done_through = 4 if result is not None else 0   # first four complete after extraction
    now_idx = 4 if result is not None else 0        # next actionable step
    cells = []
    for i, (tl, ts) in enumerate(steps):
        if i < done_through:
            cls, mark = "done", "✓"
        elif i == now_idx:
            cls, mark = "now", str(i + 1)
        else:
            cls, mark = "", str(i + 1)
        cells.append(
            f'<div class="pip-tstep {cls}"><div class="pip-tnum">{mark}</div>'
            f'<div class="tl">{tl}</div><div class="ts">{ts}</div></div>'
        )
    st.markdown(f'<div class="pip-track">{"".join(cells)}</div>', unsafe_allow_html=True)


def _insight_tiles(result) -> None:
    """AI-insight count tiles -- every number is a real count from the extraction."""
    n_tables = sum(1 for p in result.pages for x in p.regions if x.kind == "table")
    n_images = sum(1 for p in result.pages for x in p.regions if x.category == "visual")
    n_diag = sum(1 for p in result.pages for x in p.regions if x.category == "diagram")
    n_caps = sum(1 for p in result.pages for x in p.regions if x.category == "caption")
    tiles = [
        (len(result.index), "Sections identified"),
        (n_tables, "Tables detected"),
        (n_images + n_diag, "Images &amp; diagrams"),
        (result.page_count, "Pages processed"),
        (n_caps, "Captions linked"),
        (result.review_count, "Regions to review"),
    ]
    cells = "".join(
        f'<div class="pip-instile"><div class="v">{v}</div><div class="l">{l}</div></div>'
        for v, l in tiles
    )
    st.markdown('<div class="pip-sec">AI insights</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="pip-insgrid">{cells}</div>', unsafe_allow_html=True)


def _detected_info(result) -> None:
    """The 'Detected Protocol Information' panel from the mockup, from real metadata."""
    meta = result.metadata or {}
    rows = [
        ("Protocol number", meta.get("protocol_number")),
        ("Study ID", meta.get("study_id")),
        ("Sponsor", meta.get("sponsor")),
        ("Phase", meta.get("phase")),
        ("Version", meta.get("version")),
        ("NCT", meta.get("nct_number")),
    ]
    rows = [(k, v) for k, v in rows if v]
    if not rows:
        return
    kv = "".join(
        f'<div><div class="k">{k}</div><div class="v">{v}</div></div>' for k, v in rows
    )
    st.markdown(
        f'<div class="pip-panel"><div class="ph">🧬 Detected protocol information</div>'
        f'<div class="pip-kv">{kv}</div></div>',
        unsafe_allow_html=True,
    )


def _open_library_doc(item: dict) -> None:
    """Load a stored extraction into the session. Does not re-run the pipeline."""
    try:
        result = load_document(item["id"])
    except Exception as e:
        import app_security as _aps
        st.error(_aps.user_error("Could not open", e))
        return
    kind = (item.get("document_type") or _guess_kind(item["filename"])).lower()
    if kind not in ("protocol", "sap", "tlf"):
        kind = _guess_kind(item["filename"]).lower()
    _add_doc(kind, result, item["filename"])
    land = "review" if result.review_count else "studio"
    st.session_state["pip_nav"] = land
    st.query_params["nav"] = land
    st.rerun()


_LIB_TYPE_LABELS = {"protocol": "Protocol", "sap": "SAP", "tlf": "TLF",
                    "literature": "Literature"}


def _lib_type(dt) -> tuple[str, str]:
    """(css-class, display-label) for a document type — drives the card's accent + type pill."""
    k = (dt or "").strip().lower()
    if k in _LIB_TYPE_LABELS:
        return k, _LIB_TYPE_LABELS[k]
    return "doc", "Document"


def _lib_status_html(review_count: int) -> str:
    if review_count:
        return (f'<span class="pip-st warn"><span class="dot"></span>'
                f'{review_count} to review</span>')
    return '<span class="pip-st ok"><span class="dot"></span>Ready</span>'


def _lib_card_html(it: dict) -> str:
    """One saved extraction as a whole-card link -> ?open=<id> (loaded on the next run).
    The card TITLE is the DOCUMENT NAME (filename) — the study library lists documents by name,
    not by their extracted protocol/study identifier."""
    cls, lab = _lib_type(it.get("document_type"))
    title = _esc(it["filename"] or it["protocol_number"])
    sub = ""
    chips = (f'<span class="pip-chip">{it["page_count"]} pages</span>'
             f'<span class="pip-chip ok">{it["coverage"]:.0f}% coverage</span>')
    return (
        f'<a class="pip-scard" href="?open={it["id"]}" target="_self">'
        f'<span class="acc {cls}"></span><span class="main">'
        f'<span class="r1"><span class="k {cls}">{lab}</span>'
        f'<span class="ttl">{title}</span>'
        f'<span class="date">{_esc(it["created_at"])}</span></span>'
        + (f'<span class="sub">{sub}</span>' if sub else "")
        + f'<span class="chips">{chips}{_lib_status_html(it["review_count"])}</span></span>'
        f'<span class="chev">&rsaquo;</span></a>'
    )


def _session_card_html(d: dict, i: int) -> str:
    """A doc open in this session as a whole-card link -> its landing view (already loaded)."""
    r = d["result"]
    cls = (d["kind"] or "doc").lower()
    if cls not in ("protocol", "sap", "tlf"):
        cls = "doc"
    lab = _KIND_LABEL.get(d["kind"], "Document")
    land = "review" if r.review_count else "studio"
    chips = f'<span class="pip-chip ok">{r.coverage:.0f}% coverage</span>'
    return (
        f'<a class="pip-scard" href="?nav={land}&doc={i}" target="_self">'
        f'<span class="acc {cls}"></span><span class="main">'
        f'<span class="r1"><span class="k {cls}">{_esc(lab)}</span>'
        f'<span class="ttl">{_esc(d["name"])}</span>'
        f'<span class="date">{r.page_count} pages</span></span>'
        f'<span class="chips">{chips}{_lib_status_html(r.review_count)}</span></span>'
        f'<span class="chev">&rsaquo;</span></a>'
    )


def _library_view() -> None:
    """Saved studies from the v2 database, plus anything open in this session. Each study is a
    whole-card link (no separate Open button); a search box filters the saved list."""
    rows = []
    try:
        rows = list_library()
    except Exception as e:
        import app_security as _aps
        st.warning(_aps.user_error("Library unavailable", e))

    # Header row: search on the left, the primary New-study CTA on the right.
    _sp, act = st.columns([3, 1])
    with act:
        if st.button("➕  New study", type="primary", use_container_width=True):
            st.session_state.pip_nav = "intake"
            st.query_params["nav"] = "intake"
            st.rerun()

    session_docs = _docs()
    if session_docs:
        st.markdown('<div class="pip-sec">Open in this session</div>', unsafe_allow_html=True)
        st.markdown('<div class="pip-lib">'
                    + "".join(_session_card_html(d, i) for i, d in enumerate(session_docs))
                    + "</div>", unsafe_allow_html=True)

    try:
        import csr_extraction_supervisor as _supervisor
        _jobs = [
            _supervisor.library_row(job)
            for job in _supervisor.JobStore().reconcile().list_jobs()
            if job.get("state") != "COMPLETED"
        ]
        # H1: non-admins see only their own files in the job list
        from narrator_auth import library_view as _lv, ownership as _own
        from narrator_auth.context import current_user as _cu
        from pip_api.db.base import session_scope as _ss
        with _ss() as _jdb:
            _jobs = _lv.visible_jobs(_jobs, _own.owned_file_hashes(_jdb, _cu()))
    except Exception:
        _jobs = []
    if _jobs:
        st.markdown('<div class="pip-sec" style="margin-top:18px;">Extraction jobs</div>', unsafe_allow_html=True)
        st.dataframe(
            [{
                "file": job["filename"],
                "state": job["state"],
                "complete": job["shown_as_complete"],
                "reason": job["failure_class"] or job["coverage_reason"],
            } for job in _jobs],
            use_container_width=True,
        )

    st.markdown('<div class="pip-sec" style="margin-top:18px;">Saved extractions</div>',
                unsafe_allow_html=True)
    if not rows:
        st.markdown(
            '<div class="pip-empty">No saved extractions yet. Use <b>New study</b> '
            "and extract a Protocol / SAP / TLF — the pipeline is live.</div>",
            unsafe_allow_html=True,
        )
        return
    # Sign-in (2026-12-28): ownership-aware table -- admins see every file, users their own.
    from narrator_auth import library_view
    from narrator_auth.context import current_user
    library_view.render(rows, user=current_user())


def _review_items(result: ExtractionResult) -> list:
    items = []
    for p in result.pages:
        for r in p.regions:
            if r.status in ("needs_review", "failed"):
                items.append((p, r))
    items.sort(key=lambda t: t[1].confidence)
    return items


def _replace_result(fresh: ExtractionResult) -> None:
    docs = _docs()
    for d in docs:
        if d["result"].document_id == fresh.document_id:
            d["result"] = fresh
            d["name"] = fresh.filename
            break
    else:
        kind = _guess_kind(fresh.filename).lower()
        docs.append({"kind": kind, "result": fresh, "name": fresh.filename})
    _sync_store()
    st.session_state.pop("review_pick", None)


def _apply_review(result: ExtractionResult, region_id: str, status: str) -> None:
    try:
        review_region(region_id, status)
        fresh = load_document(result.document_id)
        _replace_result(fresh)
    except Exception as e:
        import app_security as _aps
        st.error(_aps.user_error("Could not save review", e))
        return
    st.rerun()


def _review_view(result: ExtractionResult) -> None:
    """Confidence-ordered queue. Accept / Fail write to the database."""
    import csr_content_intelligence as content_intelligence
    import csr_document_review as document_review
    import csr_evidence_coverage as evidence_coverage
    import csr_phase15_reviewer_authorization as phase15
    import csr_population_engine as population_engine
    import csr_quality_engine as quality_engine
    import csr_section_review as section_review
    document_review.render_loaded_review(result)
    # Production OIDC security panel hidden from the UI (compliance logic in csr_production_security
    # is left intact — it simply isn't rendered; the deterministic build never required OIDC).
    phase15.render_isolated_review()
    quality_engine.render_quality_dashboard(st.session_state.get("csr_quality_report"))
    population_engine.render_population_diagnostics(st.session_state.get("csr_population_diagnostics"))
    content_intelligence.render_content_review(st.session_state.get("csr_content_package"))
    evidence_coverage.render_workspace(st.session_state.get("csr_coverage_report"))
    section_review.render_review_queue(
        st.session_state.get("csr_section_review_items"),
        st.session_state.get("csr_section_review_ledger"),
    )
    items = _review_items(result)
    if not items:
        st.markdown(
            '<div class="pip-empty" style="color:#16a34a;background:#f0fdf4;'
            'border-color:#bbf7d0;">Queue is empty. Every flagged region has been '
            "accepted or failed.</div>",
            unsafe_allow_html=True,
        )
        c1, c2, _ = st.columns([1, 1, 2])
        if c1.button("Open Studio", type="primary"):
            st.query_params["nav"] = "studio"
            st.session_state.pip_nav = "studio"
            st.rerun()
        if c2.button("Validation report"):
            st.query_params["nav"] = "validation"
            st.session_state.pip_nav = "validation"
            st.rerun()
        return

    st.markdown(
        f'<div class="pip-prov"><b>{len(items)}</b> regions · worst confidence first · '
        "Accept / Fail is saved and coverage is re-scored.</div>",
        unsafe_allow_html=True,
    )
    st.write("")

    labels = [
        f"p.{p.number}  {r.kind}  ·  {r.confidence:.0f}%  ·  {r.agent}"
        for p, r in items
    ]
    pick = st.selectbox("Queue", range(len(items)), format_func=lambda i: labels[i],
                        label_visibility="collapsed", key="review_pick")
    page, reg = items[pick]

    left, mid, right = st.columns([1.1, 1.3, 1.1])
    with left:
        st.markdown('<div class="pip-sec">Queue</div>', unsafe_allow_html=True)
        for i, (p, r) in enumerate(items):
            cls = "on" if i == pick else ""
            st.markdown(
                f'<div class="pip-qitem {cls}"><div class="top">'
                f'<span>p.{p.number} {r.kind}</span>'
                f'<span class="conf">{r.confidence:.0f}%</span></div>'
                f'<div class="note">{_esc(r.notes or r.agent)} · {r.status}</div></div>',
                unsafe_allow_html=True,
            )
    with mid:
        st.markdown(
            f'<div class="pip-sec">Page {page.number} · region crop</div>',
            unsafe_allow_html=True,
        )
        try:
            crop = crop_region(result.pdf_bytes, page, reg.bbox)
            st.image(crop, use_container_width=True)
        except Exception:
            st.caption("Could not render crop — open Studio to inspect the page.")
    with right:
        st.markdown(f"**{reg.agent}**")
        st.caption(
            f"{reg.status} · bbox [{', '.join(f'{v:.3f}' for v in reg.bbox)}] · "
            f"{reg.confidence:.0f}%"
            + (" · vision" if reg.escalated else "")
        )
        if reg.table_grid:
            components.html(
                table_html(reg.table_grid, caption="", max_height=260, dark=False),
                height=280, scrolling=False,
            )
        elif reg.text:
            st.text_area("Extracted text", reg.text, height=180, disabled=True,
                         label_visibility="collapsed")
        elif reg.description:
            st.write(reg.description)
        a1, a2, a3 = st.columns(3)
        if a1.button("Accept", type="primary", use_container_width=True):
            _apply_review(result, reg.id, "extracted")
        if a2.button("Fail", use_container_width=True):
            _apply_review(result, reg.id, "failed")
        if a3.button("Studio", use_container_width=True):
            st.query_params["nav"] = "studio"
            st.session_state.pip_nav = "studio"
            st.rerun()
        if reg.kind == "table" and st.button("Open in Tables", use_container_width=True):
            st.query_params["nav"] = "tables"
            st.session_state.pip_nav = "tables"
            st.rerun()


def _hero() -> None:
    """Pre-upload landing: a capability panel, the way an enterprise console
    presents a workspace before the first job runs."""
    features = [
        ("◑", "Per-page coverage engine",
         "Every element the PDF declares is accounted for, or flagged — never silently dropped."),
        ("⧉", "Region-level provenance",
         "Each block traces to a page, bounding box, extracting agent and confidence score."),
        ("◫", "Multimodal escalation",
         "Scanned pages, borderless tables and vector flowcharts are routed to a vision model."),
        ("⤓", "Structured export",
         "Markdown, JSON, per-section PDFs, per-table PDFs/CSV, and a full ZIP package."),
    ]
    cards = "".join(
        f"""<div class="pip-feat">
              <div class="ic">{ic}</div>
              <div><div class="ft">{t}</div><div class="fd">{d}</div></div>
            </div>"""
        for ic, t, d in features
    )
    cats = "".join(
        f'<span class="pip-chip">{c}</span>'
        for c in ["Text &amp; tables", "Images", "Diagrams &amp; flowcharts",
                  "Captions", "Index / TOC", "Metadata"]
    )
    st.markdown(
        f"""
<div class="pip-hero">
  <div class="pip-hero-h">Upload a document to begin</div>
  <div class="pip-hero-s">
    Native, scanned, image-only or hybrid PDFs — clinical protocols, SAPs, IBs, CRFs and
    literature. Each page is classified, segmented and extracted by a dedicated agent, then
    validated to complete coverage.
  </div>
  <div class="pip-feats">{cards}</div>
  <div class="pip-sec" style="margin:18px 0 7px;">Categories extracted separately</div>
  <div class="pip-chips">{cats}</div>
</div>""",
        unsafe_allow_html=True,
    )


# ========================================================================= run
def _strip(active: str) -> str:
    done, cells = True, []
    for key, label in STAGES:
        if key == active or (active and active.startswith(key)):
            state, done = "on", False
        else:
            state = "ok" if done else ""
        cells.append(f'<div class="pip-stage {state}">{label}</div>')
    return f'<div class="pip-strip">{"".join(cells)}</div>'


def _strip_old_protocol_versions(data: bytes, name: str) -> bytes:
    """If an uploaded file bundles more than one version of the same protocol (an original plus a
    later amendment), track all versions so CSR generation can build separate CSR documents for
    each protocol version with the shared SAP and TLF. For the interactive preview, keep the latest
    protocol. No-op for a single-version file or a non-protocol file. Runs before extract_pdf."""
    try:
        import study_package_gate as _spg
        vers = _spg.list_protocol_versions(data)
        units = _spg.list_csr_build_units(data) if hasattr(_spg, "list_csr_build_units") else []
        if len(vers) >= 2 or len(units) >= 2:
            st.session_state["csr_detected_protocol_versions"] = vers
            st.session_state["csr_build_units"] = units or [
                {"kind": "version", "selector": v["label"], "label": v["label"].title(),
                 "pages": v["pages"], "protocol_number": ""}
                for v in vers
            ]
            st.session_state["csr_raw_protocol_bytes"] = data
            st.session_state["csr_raw_protocol_name"] = name
        sap_units = _spg.list_embedded_sap_units(data) if hasattr(_spg, "list_embedded_sap_units") else []
        if len(sap_units) >= 2:
            st.session_state["csr_embedded_sap_units"] = sap_units
        if hasattr(_spg, "plan_csr_builds"):
            st.session_state["csr_build_plans"] = _spg.plan_csr_builds(data)
        try:
            from composite_document_orchestrator import run_phase_a
            _ca = run_phase_a(data, source_filename=name)
            st.session_state["composite_analysis"] = _ca.to_dict()
            st.session_state.pop("tlf_intelligence", None)
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")
        cleaned, rep = _spg.strip_superseded_protocol_versions(data)
    except Exception:
        return data
    if rep.get("removed"):
        detail = ", ".join(f"{r['version']} (pp. {r['pages'][0]}–{r['pages'][1]})"
                           for r in rep["removed"])
        n_units = len(st.session_state.get("csr_build_units") or vers)
        st.info(f"{name}: multiple protocol documents detected ({n_units}) — "
                f"**{n_units} CSRs** will be produced on **Build CSR**, each with its own protocol "
                f"plus paired SAP and TLF (see pairing table under Build CSR). "
                f"Interactive workspace preview uses the latest ({rep.get('latest')}).")
        # Pre-fill §9.8.1 Protocol Amendments with a statement of the version used vs superseded,
        # unless the reviewer has already entered their own text.
        try:
            stmt = _spg.amendment_statement(rep)
            if stmt and not (st.session_state.get("csr_sec981") or "").strip():
                st.session_state["csr_sec981"] = stmt
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")
        return cleaned
    if len(st.session_state.get("csr_build_units") or []) >= 2:
        n_units = len(st.session_state["csr_build_units"])
        st.info(f"{name}: multiple protocol documents detected ({n_units}) — "
                f"**Build CSR** will emit one Word/PDF CSR per document (shared SAP/TLF where uploaded).")
    return data


def _protocol_version_sets(data: bytes, kind: str):
    """When a PROTOCOL file bundles more than one version of the same protocol, return one isolated
    byte-set PER version: [(label, cleaned_bytes, report), ...] (each keeps the shared SAP/TLF, only
    the protocol pages differ). Returns [] for a single-version file or a non-protocol upload, so the
    caller falls back to the normal single extraction."""
    if kind != "protocol":
        return []
    try:
        import study_package_gate as _spg
        vers = _spg.list_protocol_versions(data)
        if len(vers) < 2:
            return []
        out = []
        for v in vers:
            cleaned, rep = _spg.isolate_protocol_version(data, keep=v["label"])
            out.append((v["label"], cleaned, rep))
        return out
    except Exception:
        return []


def _register_version_amendment(result, rep) -> None:
    """Stash the §9.8.1 amendment statement for this protocol version's document, so the build uses
    the statement matching whichever version is active."""
    try:
        import study_package_gate as _spg
        stmt = _spg.amendment_statement(rep)
        if stmt:
            st.session_state.setdefault("csr_sec981_by_doc", {})[getattr(result, "document_id", "")] = stmt
    except Exception as _csr_exc:
        swallow(_csr_exc, "pdf_extractor_ui")


def _run(uploaded, *, kind: str = "protocol", force: bool = False) -> None:
    data = uploaded.read()
    ingested = process_upload(data, uploaded.name, source_type=kind.upper())
    st.session_state.setdefault("csr_upload_ingestions", []).append(public_ingestion(ingested))
    disposition = upload_disposition(ingested, uploaded.name)
    if disposition == "stop":
        st.error(f"{uploaded.name} — {ingested.get('status')}. No password is stored, and extraction did not continue.")
        return
    if disposition == "review_required":
        st.warning(f"{uploaded.name} — REVIEW_REQUIRED. OCR did not read this file, and it was not treated as an empty result.")
        return
    if disposition == "adapter_only":
        st.info(f"{uploaded.name} was ingested by the document adapter. PDF studio extraction was not run.")
        return

    strip = st.empty()
    bar = st.progress(0.0, text="starting…")

    def on_progress(stage: str, frac: float) -> None:
        key = stage.split("—")[-1].strip() if "—" in stage else stage
        key = key.split(":")[-1].strip()
        strip.markdown(_strip(key), unsafe_allow_html=True)
        bar.progress(min(1.0, frac), text=stage)

    try:
        # When the PROTOCOL file bundles MORE THAN ONE version of the same protocol, extract ONE
        # result per version (each keeps the shared SAP/TLF) so a CSR can be built for EACH version.
        _vsets = _protocol_version_sets(data, kind)
        if _vsets:
            st.info(f"{uploaded.name}: {len(_vsets)} protocol versions detected "
                    f"({', '.join(v[0] for v in _vsets)}) — extracting each so a CSR can be built "
                    f"for every version (all share the same SAP and TLF).")
            result = None
            for _lab, _vbytes, _rep in _vsets:
                _vname = f"{uploaded.name} [{_lab}]"
                _vres = extract_pdf(_vbytes, _vname, on_progress, force=force)
                _add_doc(kind, _vres, _vname)
                _register_version_amendment(_vres, _rep)
                result = _vres
        else:
            # force=True bypasses the content-addressed cache and re-runs the whole
            # pipeline. Needed when a prior result is stale -- e.g. it was extracted
            # before the vision model was fixed, so its scanned pages are marked
            # failed and reusing that row would just show the old failure forever.
            data = _strip_old_protocol_versions(data, uploaded.name)
            result = extract_pdf(data, uploaded.name, on_progress, force=force)
            _add_doc(kind, result, uploaded.name)
    except Exception as e:
        bar.empty()
        strip.empty()
        import app_security as _aps
        st.error(_aps.user_error("Extraction failed", e))
        return

    strip.empty()
    bar.empty()
    # Land the user in the Extraction Studio once a document is ready. The nav is
    # driven by the ?nav query param, so set that too (session_state alone would be
    # overwritten when _sidebar re-reads the still-"intake" param on the next run).
    land = "review" if result.review_count else "studio"
    st.session_state["pip_nav"] = land
    st.query_params["nav"] = land
    st.rerun()


# ================================================================ result head
def _result_head(r: ExtractionResult) -> None:
    counts = r.category_counts()
    regions = sum(len(p.regions) for p in r.pages)
    vision = sum(1 for p in r.pages for x in p.regions if x.escalated)

    chips = (
        f'<span class="pip-chip"><b>{r.document_type or "unknown"}</b></span>'
        f'<span class="pip-chip">{r.source_quality or "unknown"}</span>'
        + "".join(
            f'<span class="pip-chip">{CATEGORY_LABEL.get(k, k)} <b>{v}</b></span>'
            for k, v in sorted(counts.items())
        )
        + (f'<span class="pip-chip k">{vision} vision-escalated</span>' if vision else "")
    )
    tiles = [
        ("Confidence", f"{r.confidence:.0f}%", False),
        ("Pages", str(r.page_count), False),
        ("Regions", str(regions), False),
        ("Review", str(r.review_count), r.review_count > 0),
    ]
    tile_html = "".join(
        f'<div class="pip-tile {"alert" if alert else ""}">'
        f'<div class="l">{lab}</div><div class="v">{val}</div></div>'
        for lab, val, alert in tiles
    )

    st.markdown(
        f"""
<div class="pip-head">
  {pip_theme.ring(r.coverage)}
  <div class="pip-meta">
    <div class="name">{r.filename}</div>
    <div class="pip-chips">{chips}</div>
  </div>
  <div class="pip-tiles">{tile_html}</div>
</div>""",
        unsafe_allow_html=True,
    )


# =================================================================== workspace
def _workspace(r: ExtractionResult) -> None:
    window = 0
    if len(r.pages) > MAX_EMBEDDED_PAGES:
        n = (len(r.pages) + MAX_EMBEDDED_PAGES - 1) // MAX_EMBEDDED_PAGES
        w = st.selectbox(
            "Page range",
            range(n),
            format_func=lambda i: (
                f"Pages {i * MAX_EMBEDDED_PAGES + 1}–"
                f"{min((i + 1) * MAX_EMBEDDED_PAGES, len(r.pages))}"
            ),
        )
        window = w * MAX_EMBEDDED_PAGES

    html, embedded_all = workspace_html(r, window_start=window, height=940)
    components.html(html, height=955, scrolling=False)

    st.markdown(
        '<div class="pip-prov">'
        "<b>Left</b> drag to pan · scroll to zoom · ⟳ rotate · ◫ overlay · ◑ colour by "
        "status/category · click a region to inspect it.&nbsp;&nbsp; "
        "<b>Right</b> Markdown / Text / JSON / Tables / Images / Regions, per page or "
        "whole document.&nbsp;&nbsp; <span class='pip-vis'>◆</span> = escalated to vision."
        "</div>",
        unsafe_allow_html=True,
    )
    if not embedded_all:
        st.markdown(
            f'<div class="pip-note">This document has <b>{len(r.pages)} pages</b>, so it loads '
            f"{MAX_EMBEDDED_PAGES} at a time — embedding every page raster at once would put "
            "tens of megabytes into the browser. Use <b>Page range</b> to move between blocks; "
            "the <i>Whole document</i> scope still covers all pages.</div>",
            unsafe_allow_html=True,
        )


# ==================================================================== segments
def _segments(r: ExtractionResult) -> None:
    if not r.index:
        st.markdown(
            '<div class="pip-empty">No index or heading structure found, '
            "so no segments could be derived.</div>",
            unsafe_allow_html=True,
        )
        return

    st.markdown('<div class="pip-sec">Document structure</div>', unsafe_allow_html=True)
    rows = "".join(
        f'<div style="padding:7px 0;border-bottom:1px solid #e4e7ec;font-size:13px;'
        f'color:#101828;padding-left:{(e["level"] - 1) * 22}px;">'
        f'{"<b>" if e["level"] == 1 else ""}{_esc(e["title"])}{"</b>" if e["level"] == 1 else ""}'
        f'<span style="float:right;color:#8b96a5;font-size:11.5px;'
        f'font-family:ui-monospace,Menlo,monospace;">'
        f'{"p." + str(e["page"]) if e.get("page") else ""}</span></div>'
        for e in r.index
    )
    st.markdown(f'<div class="pip-card">{rows}</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="pip-prov">{len(r.index)} entries · source '
        f'<b>{_esc(r.index[0]["source"])}</b> · each level-1 section is downloadable as its own '
        "PDF from the <b>Export</b> tab.</div>",
        unsafe_allow_html=True,
    )


# ====================================================================== tables
# Lightweight table-type classifier for display (mirrors the engine's routing
# classifier). Runs on the recovered grid so every table shows its type, whether
# it came from pdfplumber or the vision path.
_TBL_SCHED = re.compile(r"\b(visit|screening|baseline|week\s*\d|day\s*\d|cycle\s*\d|"
                        r"end of study|follow[-\s]?up|procedure|assessment)\b", re.I)
_TBL_STAT = re.compile(r"\b(mean|median|\bsd\b|p[-\s]?value|95\s*%|\bci\b|odds ratio|"
                       r"hazard ratio|confidence interval|n\s*=)\b", re.I)
_TBL_SCI = re.compile(r"[±≤≥×·µμ°]|\b(mg|kg|ml|mmol|µg|ng|iu|mmhg)\b", re.I)


def _classify_grid(grid) -> str:
    g = grid or {}
    txt = " ".join(str(c) for row in g.get("rows", []) for c in row)
    txt += " " + " ".join(str(hh) for hh in g.get("headers", []))
    xm = len(re.findall(r"\b[xX]\b|[✓✔]", txt))
    if len(_TBL_SCHED.findall(txt)) >= 3 and xm >= 3:
        return "Schedule of assessments"
    if xm >= 6:
        return "Matrix"
    if len(_TBL_STAT.findall(txt)) >= 3:
        return "Statistical"
    if len(_TBL_SCI.findall(txt)) >= 4:
        return "Scientific"
    return "General"


def _tables(r: ExtractionResult) -> None:
    # Only the whole table per detection, never its nested header/body sub-regions.
    tables = [(p, x) for p in r.pages for x in visible_tables(p.regions)]
    if not tables:
        st.markdown('<div class="pip-empty">No tables detected.</div>', unsafe_allow_html=True)
        return

    n_vis = sum(1 for _, x in tables if x.escalated)
    n_con = sum(1 for _, x in tables if x.table_continues)
    st.markdown(
        f'<div class="pip-prov"><b>{len(tables)}</b> tables · '
        f"<b>{len(tables) - n_vis}</b> ruled (pdfplumber) · "
        f"<b>{n_vis}</b> borderless, detected structurally and reconstructed by the vision model"
        + (f" · <b>{n_con}</b> multi-page continuation" if n_con else "")
        + "</div>",
        unsafe_allow_html=True,
    )
    st.write("")

    for p, reg in tables:
        src = "borderless · vision" if reg.escalated else "ruled · native"
        cont = " · continuation" if reg.table_continues else ""
        ttype = _classify_grid(reg.table_grid)
        with st.expander(
            f"Page {p.number}  ·  {reg.table_rows}×{reg.table_cols}  ·  "
            f"{reg.confidence:.0f}%  ·  {src}  ·  {ttype}{cont}",
            expanded=True,
        ):
            components.html(
                table_html(
                    reg.table_grid,
                    caption=(
                        f"{reg.agent} · page {p.number} · "
                        f"bbox [{', '.join(f'{v:.3f}' for v in reg.bbox)}]"
                    ),
                    max_height=430,
                    dark=False,
                ),
                height=min(500, 130 + 30 * (reg.table_rows + 1)),
                scrolling=False,
            )

            base = f"page{p.number:03d}_table_{reg.id[:8]}"
            c = st.columns(5)
            if reg.table_markdown:
                c[0].download_button(
                    "Markdown", reg.table_markdown, f"{base}.md", "text/markdown",
                    key=f"md_{reg.id}", use_container_width=True,
                )
            c[1].download_button(
                "JSON",
                table_json(
                    reg.table_grid, page=p.number, region_id=reg.id, agent=reg.agent,
                    confidence=reg.confidence, bbox=reg.bbox, escalated=reg.escalated,
                    continues=reg.table_continues,
                ),
                f"{base}.json", "application/json",
                key=f"js_{reg.id}", use_container_width=True,
            )
            try:
                c[2].download_button(
                    "PDF",
                    table_pdf(
                        reg.table_grid,
                        title=f"Table — page {p.number}",
                        subtitle=(
                            f"{reg.table_rows}×{reg.table_cols} · {reg.agent} · "
                            f"{reg.confidence:.0f}% confidence"
                        ),
                    ),
                    f"{base}.pdf", "application/pdf",
                    key=f"pd_{reg.id}", use_container_width=True,
                )
            except Exception as e:
                c[2].caption(f"PDF failed: {e}")
            if reg.table_csv:
                c[3].download_button(
                    "CSV", reg.table_csv, f"{base}.csv", "text/csv",
                    key=f"cs_{reg.id}", use_container_width=True,
                )
            if reg.table_html:
                c[4].download_button(
                    "HTML", reg.table_html, f"{base}.html", "text/html",
                    key=f"ht_{reg.id}", use_container_width=True,
                )


# ===================================================================== visuals
def _visuals(r: ExtractionResult) -> None:
    vis = [(p, x) for p in r.pages for x in p.regions if x.category in ("visual", "diagram")]
    caps = [(p, x) for p in r.pages for x in p.regions if x.category == "caption"]

    if not vis and not caps:
        st.markdown(
            '<div class="pip-empty">No images, diagrams or captions detected.</div>',
            unsafe_allow_html=True,
        )
        return

    if vis:
        st.markdown(
            f'<div class="pip-sec">Images &amp; diagrams — {len(vis)}</div>',
            unsafe_allow_html=True,
        )
    for p, reg in vis:
        graph = reg.graph or {}
        nodes, edges = graph.get("nodes", []), graph.get("edges", [])
        badge = (
            f'<span class="pip-chip k">graph · {len(nodes)} nodes · {len(edges)} edges</span>'
            if nodes else ""
        )
        st.markdown(
            f"""
<div class="pip-card">
  <div class="t">Page {p.number} · {reg.kind} {badge}</div>
  <div class="s">{reg.agent} · {reg.confidence:.0f}% ·
       bbox [{', '.join(f'{v:.3f}' for v in reg.bbox)}]</div>
  <div class="b">{reg.description or "<i>stored, not interpreted — no vision model available</i>"}</div>
</div>""",
            unsafe_allow_html=True,
        )
        if nodes:
            # A flowchart as a graph is what makes a CONSORT diagram queryable
            # rather than just a picture.
            lines = ["flowchart TD"]
            for n in nodes:
                lines.append(f'    {n.get("id")}["{str(n.get("label", "")).replace(chr(34), "'")}"]')
            for e in edges:
                lbl = str(e.get("label") or "").replace('"', "'")
                arrow = f'-- "{lbl}" -->' if lbl else "-->"
                lines.append(f'    {e.get("from")} {arrow} {e.get("to")}')
            with st.expander("Mermaid graph", expanded=False):
                st.code("\n".join(lines), language="mermaid")

    if caps:
        st.markdown(
            f'<div class="pip-sec" style="margin-top:16px;">Captions — {len(caps)}</div>',
            unsafe_allow_html=True,
        )
        rows = "".join(
            f'<div style="padding:7px 0;border-bottom:1px solid #e4e7ec;font-size:12.5px;'
            f'color:#475467;"><b style="color:#8b96a5;font-family:ui-monospace,Menlo,monospace;'
            f'font-size:11px;">p{p.number}</b>&nbsp;&nbsp;{x.text or "—"}</div>'
            for p, x in caps
        )
        st.markdown(f'<div class="pip-card">{rows}</div>', unsafe_allow_html=True)


# ======================================================================= index
def _index(r: ExtractionResult) -> None:
    st.markdown(
        '<div class="pip-prov">The index / TOC is extracted as its own category, '
        "separate from body text.</div>",
        unsafe_allow_html=True,
    )
    if not r.index:
        st.markdown(
            '<div class="pip-empty">No table of contents, bookmarks or heading tree found.</div>',
            unsafe_allow_html=True,
        )
        return
    st.write("")
    st.dataframe(
        [
            {"Level": e["level"], "Title": e["title"], "Page": e.get("page"),
             "Source": e["source"]}
            for e in r.index
        ],
        use_container_width=True,
        hide_index=True,
    )


# ===================================================================== exports
def _protocol_slug(r: ExtractionResult) -> str:
    """A filesystem-safe protocol identifier for download filenames.

    Prefers the protocol number the Metadata agent extracted (that is what a
    reviewer files the package under), then the study ID, then the NCT number,
    and only falls back to the source filename when the document declared none
    of them.
    """
    meta = r.metadata or {}
    for field in ("protocol_number", "study_id", "nct_number", "eudract_number"):
        val = (meta.get(field) or "").strip()
        if val:
            raw = val
            break
    else:
        raw = Path(r.filename).stem  # no protocol id in the document

    # Keep it readable but safe: word chars, dot and dash; collapse the rest.
    slug = re.sub(r"[^\w.\-]+", "_", raw).strip("._-")
    return (slug or "document")[:60]


def _csr_population_llm_status() -> tuple[bool, str]:
    """Whether the configured LLM can serve §1 Title Page and §2 Synopsis population."""
    import pip_bridge

    return pip_bridge.population_llm_status()


@st.cache_data(ttl=60)
def _csr_production_status() -> dict:
    """Readiness banner. Cached so each rerun does not wait on local Ollama."""
    import csr_rulebook_build as _rb
    return _rb.production_status()


# =================================================================== csr page
def _csr(r: ExtractionResult) -> None:
    """CSR Composer: (1) build content from Protocol / TLF / SAP, preview by section;
    (2) Build CSR into the Word template. One content-build button runs protocol
    (§1/§2/§5/§6 seed), TLF summaries, SAP lifts, abbreviations, figures, etc.
    """
    import csr_speed as _cspd

    _cspd.apply_build_env(session=st.session_state)

    # FAST PROGRESS: if a CSR build is already running, show ONLY the live progress and
    # skip the heavy preview / table-composition rendering AND the embedded-TLF rescan
    # below. Otherwise the progress panel does not appear until the whole composer page
    # finishes re-rendering on the rerun after clicking Build (the lag the user sees). The
    # running worker already holds its inputs, so nothing here is needed while it runs.
    import csr_ui_jobs as _cjobs0
    _cjid0 = st.session_state.get("csr_content_job_id")
    _ejid0 = st.session_state.get("csr_export_job_id")
    _run0 = next((j for j in (_cjid0, _ejid0)
                  if j and getattr(_cjobs0.poll_job(j), "status", "") == "running"), None)
    if _run0:
        st.session_state.pop("_csr_live_console", None)
        st.markdown('<div class="pip-sec">CSR build — live progress</div>',
                    unsafe_allow_html=True)

        def _csr_live_only():
            running = False
            errored = ""
            for _j in (_cjid0, _ejid0):
                _job = _cjobs0.poll_job(_j) if _j else None
                if _job is None:
                    continue
                if _job.status == "running":
                    running = True
                    # render the panel DIRECTLY (not via render_csr_live_header, which draws
                    # nothing the instant no job is 'running') so the bar/tracker/log/time-note
                    # are always shown while the build is live.
                    _cjobs0.render_progress_panel(_job, key=f"live_{_j}", hero=True, log_tail=150)
                elif _job.status == "error":
                    errored = _job.error or "unknown error"
            if errored:
                st.error("CSR build failed:\n" + errored[:2500])
            if not running:
                # the build finished (done or error) -> leave this live-only view and re-render
                # the FULL composer so results, previews, downloads and the table composer show.
                st.rerun()
                return
            st.caption("Build in progress — the previews, table composer and downloads appear "
                       "when it finishes. Refreshing every 2s.")

        if hasattr(st, "fragment"):
            st.fragment(run_every=2)(_csr_live_only)()
        else:
            _csr_live_only()
        return

    docs = _docs()
    by = {"protocol": None, "sap": None, "tlf": []}
    for d in docs:
        if d["kind"] == "tlf":
            by["tlf"].append(d["result"])
        else:
            by[d["kind"]] = d["result"]
    # When a multi-version protocol file was split into one protocol doc PER version, build the CSR
    # for the ACTIVE version `r` (so switching the active protocol builds that version's CSR), not
    # just the last protocol doc. The shared SAP/TLF come from the same combined file either way.
    if r is not None and any(d.get("kind") == "protocol" and d.get("result") is r for d in docs):
        by["protocol"] = r
    # §9.8.1 amendment statement follows the active protocol version (set at extraction per document).
    try:
        _byd = st.session_state.get("csr_sec981_by_doc") or {}
        _stmt = _byd.get(getattr(by["protocol"], "document_id", "")) if by["protocol"] else ""
        if _stmt and not (st.session_state.get("csr_sec981") or "").strip():
            st.session_state["csr_sec981"] = _stmt
    except Exception as _csr_exc:
        swallow(_csr_exc, "pdf_extractor_ui")

    # COMBINED Protocol+SAP: when no separate SAP was uploaded but the protocol document embeds SAP
    # content, use that same document as the SAP source so every SAP-derived section (Synopsis
    # statistical methods, §9.5.1, §9.7.1, planned-context synthesis) is populated from it.
    if by["sap"] is None and by["protocol"] is not None and _protocol_embeds_sap(by["protocol"]):
        by["sap"] = by["protocol"]

    # COMBINED Protocol+SAP+TLF in ONE document: when no separate TLF was uploaded, treat TLF as
    # every page that contains a detected table and add that view for §12–§14 table routing.
    if not by["tlf"] and by["protocol"] is not None:
        try:
            import study_package_gate as _spg_tlf
            _tlf_view = _spg_tlf.embedded_tlf_view(
                by["protocol"], getattr(by["protocol"], "document_id", "DOC"))
            if _tlf_view is not None:
                by["tlf"].append(_tlf_view)
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")

    proto = by["protocol"]
    # Load .env + LLM bridge before any CSR build (Streamlit may import this module first).
    import pip_bridge  # noqa: F401 — side effect: dotenv, settings cache, run_sync loop

    # Every uploaded document -- the §4 abbreviations scan reads all of them.
    all_docs = [d for d in ([by["protocol"], by["sap"]] + by["tlf"]) if d is not None]

    try:
        from phase37_performance_optimization import phase37_ui as _p37_ui

        _p37_ui.render_performance_panel()
    except Exception as _csr_exc:
        swallow(_csr_exc, "pdf_extractor_ui")

    st.session_state.pop("_csr_live_console", None)
    _live_cjid = st.session_state.get("csr_content_job_id")
    _live_ejid = st.session_state.get("csr_export_job_id")
    import csr_ui_jobs as _cjobs_top
    if _live_cjid or _live_ejid:
        if hasattr(st, "fragment"):
            @st.fragment(run_every=2)
            def _csr_page_live_console():
                _cjobs_top.render_csr_live_header(_live_cjid, _live_ejid, log_tail=150)
                st.caption("Refreshing every 2s — newest log lines appear at the bottom.")
            _csr_page_live_console()
        else:
            _cjobs_top.render_csr_live_header(_live_cjid, _live_ejid, log_tail=150)

    # ---- build steps (invoked together by "Build — Protocol · TLF · SAP · Abbreviations") ----
    def _build_protocol():
        _tp = csr_builder.build_csr_title_page(proto, use_llm=True)
        st.session_state[f"csr_{proto.document_id}"] = _tp
        st.session_state[f"csr_syn_{proto.document_id}"] = csr_synopsis.build_csr_synopsis(
            proto, title_page=_tp, sap_result=by["sap"], use_llm=True)
        st.session_state["csr_population_llm_last"] = True
        st.session_state.pop(f"csr_syn_manual_{proto.document_id}", None)
        st.session_state[f"csr_obj_{proto.document_id}"] = csr_assembly.objectives_content(proto)
        _soa = csr_assembly.schedule_of_assessments(proto)
        if _soa is not None:
            csr_assembly.merge_soa_invest_plan_footnotes(_soa, proto)
        st.session_state[f"csr_soa_{proto.document_id}"] = _soa
        import csr_sections_56
        csr_sections_56.populate_sec56_session(
            st.session_state, proto, _tp, doc_id=proto.document_id)
        if not (st.session_state.get("csr_sec981") or "").strip():
            try:
                _981 = csr_builder.extract_sec981_protocol_text(proto, title_page=_tp)
                if _981:
                    st.session_state["csr_sec981"] = _981
            except Exception as _csr_exc:
                swallow(_csr_exc, "pdf_extractor_ui")

    def _build_tlf(progress=None, live_log=None):
        # Collect layout + vision tables (Table S*, protocol Table 1/II/14.1, …) from every source.
        _sources: list[tuple[str, object]] = []
        for _r in by["tlf"]:
            if _r is not None:
                _sources.append(("tlf", _r))
        if by["protocol"] is not None:
            _sources.append(("protocol", by["protocol"]))
        if by["sap"] is not None:
            _sources.append(("sap", by["sap"]))
        if live_log:
            live_log("Collecting TLF + protocol + SAP tables…")
        if progress:
            progress(0.02, "Collecting TLF + protocol + SAP tables…")
        items, _dropped = csr_assembly.collect_tlf_items(_sources, progress=progress)
        if live_log and items:
            live_log(f"Collected {len(items)} table(s) for CSR summaries")
        st.session_state["csr_tlf_dropped"] = _dropped
        _tlf_src = next((r for r in by["tlf"] if getattr(r, "pdf_bytes", None)), None)
        if _tlf_src and items:
            items = csr_assembly.enrich_table_captions_and_footnotes(items, _tlf_src)
        # Fill each table's CSR-narrative summary (cached by table key so re-builds are instant;
        # a model call per table). A SUMMARY_VERSION bump discards old cached summaries.
        if st.session_state.get("csr_summary_ver") != csr_assembly.SUMMARY_VERSION:
            st.session_state.pop("csr_tlf_summaries", None)
            st.session_state["csr_summary_ver"] = csr_assembly.SUMMARY_VERSION
        cache = st.session_state.setdefault("csr_tlf_summaries", {})
        # the study's OWN abbreviation meanings (ADR = adenoma detection rate, …) ground every
        # table summary so an acronym is never expanded from general knowledge (#27).
        try:
            glossary = csr_assembly.abbreviation_glossary(all_docs)
        except Exception:
            glossary = ""
        _canon, _tlf_st = {}, ""
        try:
            import study_package_gate as _spg

            _pg = st.session_state.get(f"csr_{proto.document_id}") if proto else None
            if proto is not None:
                _canon = _spg.canonical_fingerprint(proto)
            for _d in _docs():
                if _d.get("kind") == "tlf":
                    _fp = _spg.classify_document(
                        _canon, _d["result"], source_type="TLF",
                        document_id=getattr(_d["result"], "document_id", "tlf"),
                        filename=_d.get("name", "tlf.pdf"),
                    )
                    _tlf_st = _fp.identity_status
                    break
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")
        n = len(items) or 1
        # Apply cached summaries immediately; the uncached ones are independent text calls, so
        # summarise them CONCURRENTLY instead of one-after-another (cache keeps rebuilds instant).
        todo = []
        for it in items:
            c = cache.get(it.key)
            if c:
                it.summary = c
            else:
                todo.append(it)
        if progress:
            progress((n - len(todo)) / n, f"Writing {len(todo)} of {len(items)} CSR table summaries…")
        if todo:
            import os as _os
            from concurrent.futures import ThreadPoolExecutor, as_completed
            try:
                _tw = max(1, min(int(_os.environ.get("CSR_TABLE_WORKERS", "8")), len(todo)))
            except Exception:
                _tw = min(4, len(todo))

            def _summ(it):
                return csr_assembly.summarize_table(
                    it.name,
                    it.markdown,
                    glossary=glossary,
                    footnote=getattr(it, "footnote", "") or "",
                    formal_caption=getattr(it, "formal_caption", "") or "",
                    canonical=_canon,
                    tlf_package_status=_tlf_st,
                )
            done = 0
            with ThreadPoolExecutor(max_workers=_tw) as ex:
                futs = {ex.submit(_summ, it): it for it in todo}
                for fut in as_completed(futs):
                    it = futs[fut]
                    try:
                        it.summary = fut.result()
                    except Exception:
                        it.summary = ""
                    if it.summary:            # cache only a real summary (a blank = transient fail)
                        cache[it.key] = it.summary
                    done += 1
                    _tn = (it.name or it.key or "table").strip().replace("\n", " ")[:100]
                    if live_log:
                        live_log(f"Table summary {done}/{len(todo)}: {_tn}")
            if progress:
                        progress((n - len(todo) + done) / n,
                                 f"Writing CSR table summaries… {done}/{len(todo)}")
            # SECOND PASS: any table still blank is a TRANSIENT failure under concurrency (a cloud
            # rate-limit during the parallel burst). Retry those SERIALLY -- with the successful ones
            # now out of the way there is no concurrency pressure -- so EVERY captured table gets a
            # summary in ONE build instead of needing a manual rebuild.
            # Only RETRY tables that can actually yield a summary. A degenerate grid returns "" from
            # summarize_table every time, so re-calling it just burns an API call (and, under a real
            # rate-limit, pushes the genuine tables further back); it is intentionally left blank and
            # renders as a placeholder instead.
            def _retryable(_it):
                try:
                    return not csr_assembly._grid_is_degenerate(getattr(_it, "markdown", "") or "")
                except Exception:
                    return True
            _blank = [
                it for it in todo
                if not (getattr(it, "summary", "") or "").strip() and _retryable(it)]
            import time as _time
            for _bi, it in enumerate(_blank, 1):
                if live_log:
                    live_log(f"Retry table summary {_bi}/{len(_blank)}: {(it.name or it.key or '')[:80]}")
                if progress:
                    progress(1.0, f"Retrying {_bi}/{len(_blank)} table summaries that rate-limited…")
                # Two serial attempts with a short backoff: a transient cloud rate-limit during the
                # parallel burst usually clears within a second once the pressure is gone, so a genuine
                # table gets its summary in ONE build instead of needing a manual rebuild.
                for _attempt in range(2):
                    try:
                        it.summary = _summ(it)
                    except Exception:
                        it.summary = ""
                    if (it.summary or "").strip():
                        cache[it.key] = it.summary
                        break
                    if _attempt == 0:
                        try:
                            _rb = float(_os.environ.get("CSR_LLM_RETRY_BASE", "1.5"))
                        except ValueError:
                            _rb = 1.5
                        _time.sleep(max(0.5, min(8.0, _rb)))
        st.session_state["csr_tlf_built"] = items

    def _build_figures_collect():
        # Step 1: collect every figure from the protocol + SAP + TLFs (study_ctx gates out embedded
        # wrong-study figures). Explanation happens LATER, after the variable model attaches each
        # figure's Protocol+SAP context, so the narrative synthesises all three sources.
        _pg = st.session_state.get(f"csr_{proto.document_id}") if proto is not None else None
        _sctx = getattr(_pg, "study_context", None) if _pg is not None else None
        st.session_state["csr_figures"] = csr_figures.collect_figures(
            by["protocol"], by["tlf"], by["sap"], _sctx)

    def _build_s95_model():
        # Step 2: §9.5.3 unified efficacy-variable model (Protocol + SAP + TLF). This also maps
        # figures -> variables and ATTACHES each figure's protocol_context + sap_context.
        pg = st.session_state.get(f"csr_{proto.document_id}") if proto is not None else None
        if pg is None:
            return
        import csr_section95_model
        st.session_state["csr_95_model"] = csr_section95_model.build_variable_model(
            getattr(pg, "section95", {}), by["sap"],
            st.session_state.get("csr_tlf_built", []),
            st.session_state.get("csr_figures", []),
            getattr(pg, "study_context", None))

    def _build_figures_explain(progress=None, live_log=None):
        # Step 3: generate each figure's own explanation — now synthesising Protocol (why) + SAP
        # (how) + the TLF figure itself (what). Cached by figure id + whether it carries context,
        # so a context-enriched figure re-explains once and is then instant on re-builds.
        import os as _os
        _env_on = _os.environ.get("CSR_EXPLAIN_FIGURES", "1").strip().lower() not in ("0", "false", "no", "off")
        _ui_on = st.session_state.get("csr_explain_figs", True)
        if not (_env_on and _ui_on):
            # Skipped for a faster draft build: figures stay collected/rendered, just without the
            # generated narrative. A later rebuild with the toggle on fills the explanations.
            if progress:
                progress(1.0, "Figure explanations skipped (toggle off)")
            return
        figs = st.session_state.get("csr_figures", []) or []
        cache = st.session_state.setdefault("csr_fig_expl", {})
        n = len(figs) or 1

        def _ck(f):
            return f.figure_id + ("+ctx" if f.protocol_context else "")

        # Apply cached explanations immediately; only the UNCACHED figures need a model call,
        # and those are independent, so they run concurrently instead of one-after-another.
        todo = []
        for f in figs:
            c = cache.get(_ck(f))
            if c and len(c) == 10:
                (f.para1, f.para2, f.short_explanation, f.key_takeaway, f.confidence,
                 f.review_status, f.figure_type, f.reasoning, f.word_target, f.layman) = c
            else:
                todo.append(f)
        _cached_n = len(figs) - len(todo)
        if progress:
            progress(_cached_n / n, f"Explaining {len(todo)} of {len(figs)} figures…")
        if todo:
            import os
            try:
                _fig_workers = int(os.environ.get("CSR_FIGURE_WORKERS", "6"))
            except ValueError:
                _fig_workers = 4

            def _on_done(done, total):
                if live_log:
                    live_log(f"Figure narrative {done}/{total}")
                if progress:
                    progress((len(figs) - len(todo) + done) / n,
                             f"Explaining figures… {done} of {total}")
            csr_figures.explain_figures(todo, "14", max_workers=_fig_workers, on_done=_on_done)
            for f in todo:                                # freshly explained -> cache
                cache[_ck(f)] = (f.para1, f.para2, f.short_explanation, f.key_takeaway,
                             f.confidence, f.review_status, f.figure_type,
                             f.reasoning, f.word_target, f.layman)
        try:
            csr_figures.cross_validate(figs, st.session_state.get("csr_tlf_built", []))
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")

    def _build_sap():
        # SAP §3.10 (Efficacy Endpoints) + §3.11 (Safety Analyses) -> CSR §9.5.1.
        st.session_state["csr_sap_951"] = csr_assembly.sap_analysis_items(by["sap"])
        st.session_state["csr_sap_built"] = True

    def _build_abbr():
        st.session_state["csr_abbr"] = csr_assembly.abbreviations_table(all_docs)

    # ---- Step 1: build CSR content (protocol · TLF · SAP · abbreviations) ----
    import csr_ui_jobs as _cjobs

    def _csr_content_session_snapshot() -> dict:
        """Copy CSR content keys from session (background thread → main-thread merge)."""
        snap: dict = {}
        _pid = getattr(proto, "document_id", None) if proto is not None else None
        for k in list(st.session_state.keys()):
            if not isinstance(k, str):
                continue
            if k.startswith("csr_") or (_pid and k.endswith(_pid)):
                try:
                    snap[k] = st.session_state[k]
                except Exception as _csr_exc:
                    swallow(_csr_exc, "pdf_extractor_ui")
        return snap

    def _apply_csr_content_snapshot(snap: dict | None) -> None:
        if not snap:
            return
        for k, v in snap.items():
            st.session_state[k] = v

    def _content_build_worker(log, progress) -> dict:
        """Same steps as the inline Build button; safe to run off the UI thread."""
        import csr_build_timing as _cbt
        import csr_phase37_bridge as _p37
        import csr_speed as _cspd

        _cspd.apply_build_env(session=st.session_state)
        _p37_rec = _p37.begin_session_recorder(st.session_state, "CSR content")
        _timer = _cbt.BuildTimer("CSR content")
        log("Workers: " + ", ".join(
            f"{k}={v}" for k, v in _timer.worker_env().items() if v))
        progress(0.02, "Protocol — title page, synopsis, objectives, SoA…")
        if proto is not None:
            _bok, _bdet = _csr_population_llm_status()
            if not _bok:
                log(f"LLM note: {_bdet}")
            _build_protocol()
            _tp_b = st.session_state.get(f"csr_{proto.document_id}")
            _syn_b = st.session_state.get(f"csr_syn_{proto.document_id}")
            st.session_state["csr_population_status"] = {
                "title_llm_used": bool(_tp_b and getattr(_tp_b, "llm_used", False)),
                "title_error": (getattr(_tp_b, "error", "") or "").strip() if _tp_b else "",
                "synopsis_auto_filled": getattr(_syn_b, "filled_count", 0) if _syn_b else 0,
            }
        progress(0.14, "Protocol — done")
        _timer.mark("protocol_title_synopsis")
        _p37.sync_mark(_p37_rec, _timer, role="content")
        if by["tlf"]:
            progress(0.16, "TLF — tables + summaries…")

            def _tlf_prog(f, t):
                progress(0.16 + 0.48 * float(f), t)
                if t:
                    log(t)

            _build_tlf(progress=_tlf_prog, live_log=log)
        progress(0.66, "TLF — done")
        _timer.mark("tlf_summaries")
        _p37.sync_mark(_p37_rec, _timer, role="content")
        _have_figsrc = by["tlf"] or by["protocol"] is not None or by["sap"] is not None
        if _have_figsrc:
            progress(0.68, "Figures (§14) — collecting…")
            _build_figures_collect()
        if proto is not None:
            progress(0.74, "§9.5.3 efficacy-variable model…")
            _build_s95_model()
        if _have_figsrc:
            progress(0.78, "Figure narratives (§14)…")

            def _fig_prog(f, t):
                progress(0.78 + 0.12 * float(f), t)
                if t:
                    log(t)

            _build_figures_explain(progress=_fig_prog, live_log=log)
        _timer.mark("figures_sap_95_abbr")
        _p37.sync_mark(_p37_rec, _timer, role="content")
        if by["sap"] is not None:
            progress(0.92, "SAP sections…")
            _build_sap()
        progress(0.96, "Abbreviations (§4)…")
        _build_abbr()
        progress(1.0, "Content build finished.")
        _timer.mark("content_done")
        _p37.sync_mark(_p37_rec, _timer, role="content")
        timing = _timer.to_dict()
        timing_md = _timer.summary_md()
        try:
            _cbt.write_report(_timer)
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")
        _p37_dir = _p37.finish_session_recorder(
            _p37_rec, _timer, st.session_state, role="content")
        if _p37_dir is not None:
            log(f"Phase 37 telemetry: {_p37_dir}")
        for line in _timer.summary_lines():
            log(line)
        snap = _csr_content_session_snapshot()
        _tlf_items = snap.get("csr_tlf_built") or []
        # A degenerate grid (header-only / generic colN placeholders / serialized-key leak) has its
        # summary suppressed BY DESIGN — it renders as a "[Table could not be extracted…]" placeholder,
        # not a summarized table — so it must NOT be counted as a failed LLM summary. Counting it would
        # fire the "fix API credits" warning when the real issue is an unparseable source grid.
        try:
            import csr_assembly as _casm_q

            def _summary_expected(_it):
                try:
                    return not _casm_q._grid_is_degenerate(getattr(_it, "markdown", "") or "")
                except Exception:
                    return True
        except Exception:
            def _summary_expected(_it):  # noqa: E306
                return True
        _blank_items = [
            it for it in _tlf_items
            if not (getattr(it, "summary", None) or "").strip()]
        _blank_summ = sum(1 for it in _blank_items if _summary_expected(it))
        _blank_degenerate = len(_blank_items) - _blank_summ
        if _blank_degenerate:
            log(
                f"INFO: {_blank_degenerate} table(s) have no summary by design "
                "(grid could not be parsed — shown as a placeholder, not an API failure).")
        if by["tlf"] and _blank_summ:
            log(
                f"WARNING: {_blank_summ}/{len(_tlf_items)} table(s) have empty LLM summaries "
                "(credits, rate limits, or CSR_FAST_BUILD).")
        log(
            f"Snapshot: {len(snap)} session keys, "
            f"TLF={len(_tlf_items)}, "
            f"figs={len(snap.get('csr_figures') or [])}")
        return {
            "session": snap,
            "timing": timing,
            "timing_md": timing_md,
            "llm_quality": {
                "tlf_tables": len(_tlf_items),
                "blank_table_summaries": _blank_summ,
            },
            "phase37_build_dir": str(_p37_dir) if _p37_dir else "",
        }

    _cjid = st.session_state.get("csr_content_job_id")
    _cjob = _cjobs.poll_job(_cjid)
    if _cjob:
        if _cjob.status == "done":
            _payload = _cjob.result if isinstance(_cjob.result, dict) else {}
            _apply_csr_content_snapshot(_payload.get("session"))
            if _payload.get("timing"):
                st.session_state["csr_content_timing"] = _payload["timing"]
            if _payload.get("timing_md"):
                st.session_state["csr_content_timing_md"] = _payload["timing_md"]
            _lq = _payload.get("llm_quality") or {}
            if _lq.get("blank_table_summaries"):
                st.warning(
                    f"**{_lq['blank_table_summaries']}** of **{_lq.get('tlf_tables', '?')}** "
                    "TLF tables have **empty LLM summaries** — fix API credits or turn off "
                    "fast/draft mode, then rebuild Step 1.",
                    icon="⚠️",
                )
            if _payload.get("phase37_build_dir"):
                st.session_state["csr_phase37_build_dir"] = _payload["phase37_build_dir"]
            st.session_state["csr_content_built"] = True
            _cjobs.clear_job(_cjid)
            st.session_state.pop("csr_content_job_id", None)
            _n_tlf = len(st.session_state.get("csr_tlf_built") or [])
            if _n_tlf > 0:
                st.success(
                    f"CSR content build complete — **{_n_tlf}** TLF table(s) in session.",
                    icon="✅",
                )
            else:
                st.warning(
                    "Build finished but **previews are empty** (session sync). "
                    "Uncheck background build and run Step 1 again, or reload CSR Composer.",
                    icon="⚠️",
                )
            _ctm = st.session_state.get("csr_content_timing")
            if _ctm and _ctm.get("stages"):
                with st.expander("Step 1 build timing", expanded=False):
                    st.markdown(
                        st.session_state.get("csr_content_timing_md")
                        or "\n".join(
                            f"- {s['delta_s']}s — {s['stage']}" for s in _ctm["stages"]))
        elif _cjob.status == "error":
            st.error("Content build failed:\n" + (_cjob.error or "")[:2500])
            st.session_state.pop("csr_content_job_id", None)
            _cjobs.clear_job(_cjid)
        elif _cjob.status == "running":
            if hasattr(st, "fragment"):
                @st.fragment(run_every=2)
                def _csr_content_job_poll():
                    _cjobs.poll_job(_cjid)
                    _cjobs.render_progress_panel(_cjobs.get_job(_cjid))
                    st.caption(
                        "Auto-refreshing every 2s · keep the Streamlit server running.")
                _csr_content_job_poll()
            else:
                _cjobs.render_progress_panel(_cjob)

    st.markdown('<div class="pip-sec">1 · Build CSR content</div>', unsafe_allow_html=True)
    _wk = _cspd.table_worker_cap()
    import os as _os_wk
    _opt_off = _os_wk.environ.get("CSR_OPTIMIZED_BUILD", "").strip().lower() in (
        "0", "false", "no", "off",
    )
    st.caption(
        f"Parallel pool: **{_wk}** table workers · "
        f"figure **{_os_wk.environ.get('CSR_FIGURE_WORKERS', '8')}** · "
        f"LLM concurrency **{_os_wk.environ.get('CSR_LLM_CONCURRENCY', str(_wk))}** · "
        f"PDF in Word **{'on' if _os_wk.environ.get('CSR_EXPORT_PDF', '0').strip().lower() in ('1', 'true', 'yes', 'on') else 'off'}** "
        f"(`run_v2.cmd`: free tier uses 6 workers; paid tier → `CSR_OPTIMIZED_BUILD=1`)."
    )
    if _opt_off:
        st.caption(
            "Step 1 is **throttled** (`CSR_OPTIMIZED_BUILD=0`) to reduce API 429s — first content "
            "build may take **45–90+ min**; Word export is often **60–90 min** more. "
            "See **Build timing** under §4 after a build.")
    st.checkbox(
        "Run builds in background (recommended — survives tab switch / screen lock)",
        value=st.session_state.get("csr_bg_build", True),
        key="csr_bg_build",
        help="Step 1 and Build CSR run on a server worker thread so Streamlit can refresh "
             "without cancelling the job. **Windows sleep/hibernate still pauses the PC** — "
             "for long builds, stay plugged in and set Power to never sleep.",
    )
    _llm_ok, _llm_detail = _csr_population_llm_status()
    if _llm_ok:
        st.caption(f"§1 Title Page & §2 Synopsis will use LLM: **{_esc(_llm_detail)}**")
    else:
        st.warning(
            f"§1/§2 LLM is **not available** — {_esc(_llm_detail)}. "
            "Build will still run but only deterministic/metadata fields will fill until the LLM is up.",
            icon="⚠️",
        )

    st.checkbox(
        "Explain figures in §14 (AI narratives)", value=True, key="csr_explain_figs",
        help="On: every figure gets its AI explanation (slower — one vision read per figure). "
             "Off: a faster draft build that still collects and renders the figures, without the "
             "generated narrative. You can turn it on later and rebuild to fill the explanations.")
    _build_running = bool(_cjid and _cjob and _cjob.status == "running")
    if st.button(
            "Build — Protocol · TLF · SAP · Abbreviations",
            type="primary",
            use_container_width=True,
            disabled=not all_docs or _build_running,
            key="csr_build_content",
                 help=None if all_docs else "Upload documents in Intake first."):
        import csr_speed as _cspd

        _cspd.apply_build_env(session=st.session_state)
        for _k in ("csr_export", "csr_export_job_id", "csr_export_timing",
                   "csr_export_timing_md", "csr_section_validation",
                   "csr_section_validation_md", "csr_tlf_placement_audit",
                   "csr_tlf_placement_audit_md"):
            st.session_state.pop(_k, None)
        if st.session_state.get("csr_bg_build", False):
            import app_security as _aps_job
            st.session_state["csr_content_job_id"] = _cjobs.start_job(
                "CSR content", _content_build_worker, owner=_aps_job.current_user_id())
            st.rerun()
        else:
            with st.status("Building CSR content…", expanded=True) as status:
                if proto is not None:
                    status.write("🔹 **Protocol** — §1, §2, §5/§6 seed, objectives, SoA…")
                    try:
                        _bok, _bdet = _csr_population_llm_status()
                        if not _bok:
                            status.write(f"⚠ §1/§2 LLM offline — {_bdet}")
                        _build_protocol()
                        _tp_b = st.session_state.get(f"csr_{proto.document_id}")
                        _syn_b = st.session_state.get(f"csr_syn_{proto.document_id}")
                        _t_err = (getattr(_tp_b, "error", "") or "").strip() if _tp_b else ""
                        st.session_state["csr_population_status"] = {
                            "title_llm_used": bool(_tp_b and getattr(_tp_b, "llm_used", False)),
                            "title_error": _t_err,
                            "synopsis_auto_filled": getattr(_syn_b, "filled_count", 0) if _syn_b else 0,
                        }
                        if _tp_b and getattr(_tp_b, "llm_used", False):
                            status.write("✅ Protocol — done (§1/§2 used LLM)")
                        elif _t_err:
                            status.write(f"⚠ Protocol — §1 LLM did not run: {_esc(_t_err)}")
                        elif _bok:
                            status.write("✅ Protocol — done (§1/§2 deterministic — LLM did not run)")
                        else:
                            status.write("✅ Protocol — done (deterministic — LLM unavailable)")
                    except Exception as e:
                        status.write(f"❌ Protocol — {type(e).__name__}: {e}")
                else:
                    status.write("⏭️ Protocol — not uploaded, skipped")

                if by["tlf"]:
                    status.write("🔹 **TLF** — processing…")
                    prog = st.progress(0.0, text="Writing CSR summaries…")
                    try:
                        _build_tlf(progress=lambda f, t: prog.progress(f, text=t))
                        status.write("✅ TLF — done")
                    except Exception as e:
                        status.write(f"❌ TLF — {type(e).__name__}: {e}")
                    prog.empty()
                else:
                    status.write("⏭️ TLF — not uploaded, skipped")

                _have_figsrc = by["tlf"] or by["protocol"] is not None or by["sap"] is not None
                if _have_figsrc:
                    status.write("🔹 **Figures (§14)** — collecting…")
                    try:
                        _build_figures_collect()
                    except Exception as e:
                        status.write(f"❌ Figures collect — {type(e).__name__}: {e}")

                if proto is not None:
                    status.write("🔹 **§9.5.3 efficacy-variable model** — Protocol + SAP + TLF…")
                    try:
                        _build_s95_model()
                        nv = len(st.session_state.get("csr_95_model", []) or [])
                        status.write(f"✅ §9.5.3 model — {nv} efficacy variable(s)")
                    except Exception as e:
                        status.write(f"❌ §9.5.3 model — {type(e).__name__}: {e}")

                if _have_figsrc:
                    status.write("🔹 **Figure narratives (§14)** — Protocol · SAP · TLF synthesis…")
                    fprog = st.progress(0.0, text="Explaining figures…")
                    try:
                        _build_figures_explain(progress=lambda f, t: fprog.progress(f, text=t))
                        nfig = len(st.session_state.get("csr_figures", []))
                        status.write(f"✅ Figures — {nfig} explained")
                    except Exception as e:
                        status.write(f"❌ Figure narratives — {type(e).__name__}: {e}")
                    fprog.empty()

                if by["sap"] is not None:
                    status.write("🔹 **SAP** — processing…")
                    try:
                        _build_sap()
                        status.write("✅ SAP — done")
                    except Exception as e:
                        status.write(f"❌ SAP — {type(e).__name__}: {e}")
                else:
                    status.write("⏭️ SAP — not uploaded, skipped")

                status.write("🔹 **Abbreviations (§4)** — processing…")
                try:
                    _build_abbr()
                    status.write("✅ Abbreviations — done")
                except Exception as e:
                    status.write(f"❌ Abbreviations — {type(e).__name__}: {e}")
                status.update(label="CSR content build complete ✅", state="complete", expanded=True)
                st.session_state["csr_content_built"] = True
                st.rerun()

    if st.session_state.get("csr_content_built"):
        _ps = st.session_state.get("csr_population_status") or {}
        if _ps.get("title_llm_used"):
            st.success(
                f"CSR content built — §1/§2 used LLM. Synopsis auto-fields: "
                f"{_ps.get('synopsis_auto_filled', '—')}. Review previews below.",
                icon="✅",
            )
        else:
            st.warning(
                "CSR content built, but **§1 Title Page did not use the LLM** — "
                + (_esc(_ps.get("title_error") or "LLM unavailable or model returned no JSON."))
                + " Fix the LLM (see warning above) and run **Build** again.",
                icon="⚠️",
            )
    elif not all_docs:
        st.caption("Upload Protocol, TLF, and/or SAP in Intake, then run the build above.")
    else:
        st.caption("Run **Build — Protocol · TLF · SAP · Abbreviations** to populate the previews below.")

    st.write("")

    # ---- gather what has been built ----
    page = mkey = manual = None
    syn = synkey = synmanual = None
    if proto is not None:
        page = st.session_state.get(f"csr_{proto.document_id}")
        if page is not None:
            mkey = f"csr_manual_{proto.document_id}"
            manual = st.session_state.setdefault(mkey, {})
            page = csr_builder.apply_manual(page, manual)
        syn = st.session_state.get(f"csr_syn_{proto.document_id}")
        if syn is not None:
            synkey = f"csr_syn_manual_{proto.document_id}"
            synmanual = st.session_state.setdefault(synkey, {})
            syn = csr_synopsis.apply_synopsis_overrides(
                syn, csr_synopsis.load_synopsis_overrides())
            syn = csr_synopsis.apply_synopsis_overrides(syn, synmanual)
    obj = st.session_state.get(f"csr_obj_{proto.document_id}") if proto is not None else None
    soa = st.session_state.get(f"csr_soa_{proto.document_id}") if proto is not None else None
    tlf_items = st.session_state.get("csr_tlf_built", [])
    sap_951 = st.session_state.get("csr_sap_951", [])   # SAP 3.10/3.11 -> §9.5.1
    if st.session_state.get("csr_content_built") and proto is not None:
        if page is None:
            st.warning(
                "§1 Title page missing from session after build — **re-run Step 1** "
                "(keep CSR Composer open until it finishes).",
                icon="⚠️",
            )
        elif not tlf_items and by["tlf"]:
            st.warning(
                "No TLF tables in session after build — confirm **Tables_and_figures** "
                "is in Intake, then **re-run Step 1**.",
                icon="⚠️",
            )

    # ---- Protocol: dropdown + full editable preview (the primary CSR page) ----
    st.write("")
    if page is not None:
        st.markdown('<div class="pip-fieldlab">Protocol</div>', unsafe_allow_html=True)
        pc, _ = st.columns([2, 3])
        with pc:
            proto_view = st.selectbox(
                "Protocol", ["Title Page  ·  Section 1", "Synopsis  ·  Section 2",
                             "List of Abbreviations  ·  Section 4",
                             "Ethics & Regulatory Approval  ·  Section 5",
                             "Investigators & Administrative Structure  ·  Section 6",
                             "Introduction  ·  Section 7", "Study Objectives  ·  Section 8",
                             "Overall Study Design  ·  Section 9.1",
                             "Study Location  ·  Section 9.1.2",
                             "Study Population  ·  Section 9.3",
                             "Treatments  ·  Section 9.4",
                             "Schedule of Assessments  ·  Section 9.5.1",
                             "Efficacy & Safety Variables  ·  Section 9.5",
                             "Data Quality Assurance  ·  Section 9.6",
                             "Disposition & Protocol Deviations  ·  Section 10",
                             "Efficacy Evaluations  ·  Section 11",
                             "Extent of Exposure  ·  Section 12.1",
                             "Adverse Events  ·  Section 12.2",
                             "Serious Adverse Events  ·  Section 12.3",
                             "Deaths  ·  Section 12.4",
                             "Protocol Amendments  ·  Section 9.8.1",
                             "Signature Pages  ·  Signatories"],
                label_visibility="collapsed", key=f"csr_view_{proto.document_id}")
        if proto_view.startswith("Title"):
            _csr_title_view(proto, page, mkey, manual)
        elif proto_view.startswith("Synopsis"):
            _csr_synopsis_view(proto, syn, synkey, synmanual)
        elif proto_view.startswith("List of Abbreviations"):
            _csr_abbrev_view(all_docs)
        elif proto_view.startswith("Ethics"):
            _csr_sec5_view()
        elif proto_view.startswith("Investigators"):
            _csr_sec6_view()
        elif proto_view.startswith("Introduction"):
            _csr_introduction_view(proto, page)
        elif proto_view.startswith("Study Objectives"):
            _csr_objectives_view(proto, obj)
        elif proto_view.startswith("Overall Study Design"):
            _csr_study_design_view(proto, page)
        elif proto_view.startswith("Study Location"):
            _csr_freetext_view("9.1.2", "Study Location", "csr_sec912",
                               "Countries, number of sites, and where the study was conducted… "
                               "(auto-extracted from the protocol when a clear section exists; "
                               "type here to override or supply it)")
        elif proto_view.startswith("Study Population"):
            _csr_population_view(proto, page)
        elif proto_view.startswith("Treatments"):
            _csr_treatments_view(proto, page)
        elif proto_view.startswith("Schedule of Assessments"):
            _csr_soa_view(proto, soa)
        elif proto_view.startswith("Efficacy & Safety Variables"):
            _csr_section95_view(proto, page)
        elif proto_view.startswith("Efficacy Evaluations"):
            _csr_section11_view(proto, page)
        elif proto_view.startswith("Disposition"):
            _csr_studypop_view(proto, page)
        elif proto_view.startswith("Extent of Exposure"):
            _csr_concomitant_view(proto, page)
        elif proto_view.startswith("Adverse Events"):
            _csr_adverse_events_view(proto, page)
        elif proto_view.startswith("Serious Adverse Events"):
            _csr_serious_ae_view(proto, page)
        elif proto_view.startswith("Deaths"):
            _csr_deaths_view(proto, page)
        elif proto_view.startswith("Protocol Amendments"):
            _csr_freetext_view("9.8.1", "Protocol Amendments", "csr_sec981",
                               "List of protocol amendments with dates and a brief description "
                               "of each…")
        elif proto_view.startswith("Signature Pages"):
            _csr_signatures_view()
        else:
            _csr_data_quality_view(proto, page)
    else:
        st.markdown('<div class="pip-empty">Build the protocol CSR pages to preview and '
                    "edit the Title Page and Study Population.</div>", unsafe_allow_html=True)

    _csr_empty_sections_panel(page, syn, tlf_items, soa, obj,
                              st.session_state.get("csr_abbr", []))

    # ---- TLF: collapsible; the dropdown lists §9.5 sections, tables show under 9.5 ----
    st.write("")
    with st.expander("TLF  ·  Section 9.5 Efficacy and Safety Variables",
                     expanded=bool(tlf_items)):
        if not tlf_items:
            st.markdown('<div class="pip-empty sm">Build the TLF CSR pages.</div>',
                        unsafe_allow_html=True)
        else:
            labels = [csr_assembly.section_label(n, nm) for n, nm in csr_assembly.TLF_SECTIONS]
            sec = st.selectbox("TLF section", labels, label_visibility="collapsed",
                               key="csr_tlf_sec")
            num, name = csr_assembly.TLF_SECTIONS[labels.index(sec)]
            st.markdown(f'<div class="pip-csrhead">{num}&nbsp;&nbsp;{_esc(name.upper())}</div>',
                        unsafe_allow_html=True)
            if num == "9.5":
                # Each table: Title -> CSR-narrative Summary -> Table -> Footnote.
                for it in tlf_items:
                    st.markdown(f'<div class="pip-tbltitle">{_esc(it.name)}</div>',
                                unsafe_allow_html=True)                 # Title
                    if it.summary:
                        st.markdown(f'<div class="pip-tblsummary">{_esc(it.summary)}</div>',
                                    unsafe_allow_html=True)             # Summary
                    # unsafe_allow_html so <br> in multi-value cells (e.g. a stacked
                    # list of countries) renders as line breaks, not literal "<br>".
                    # Escape lone footnote asterisks (Other*, Adjusted*, 1*£) for DISPLAY
                    # only -- so Markdown shows the '*' literally instead of treating it as
                    # emphasis -- while keeping **bold** section labels and leaving
                    # it.markdown untouched for the Word export.
                    st.markdown(_safe_md(_display_table_md(it.markdown)), unsafe_allow_html=True)
                    # Table
                    if it.footnote:
                        st.markdown(f'<div class="pip-tblnote">{_esc(it.footnote)}</div>',
                                    unsafe_allow_html=True)             # Caption below
                    st.markdown('<div class="pip-tblgap"></div>', unsafe_allow_html=True)
            else:
                st.caption("No tables mapped to this subsection yet — give me the "
                           "placement rule and I'll route them here.")

    # ---- SAP: collapsible; shows §9.5.1 (SAP 3.10/3.11) only ----
    sap_doc = by["sap"]
    sap_url = ""   # §9.7.1 now inlines the full SAP content, so no external link is needed
    sap_built = bool(st.session_state.get("csr_sap_built"))
    st.write("")
    with st.expander("SAP  ·  §9.5.1, §9.7.1, §9.7.2, §9.8 (lifted from the SAP)",
                     expanded=sap_built):
        if sap_doc is None:
            st.markdown('<div class="pip-empty sm">Upload the SAP in Intake first.</div>',
                        unsafe_allow_html=True)
        elif not sap_built:
            st.markdown('<div class="pip-empty sm">Click “Build SAP CSR pages” above to '
                        "preview §9.5.1 / §9.7.1 / §9.7.2 / §9.8 from the SAP.</div>",
                        unsafe_allow_html=True)
        # §9.7.1 Statistical and Analytical Plans -> the full SAP content, inline (only after build).
        if sap_doc is not None and sap_built:
            st.markdown(
                '<div class="pip-csrhead">9.7.1&nbsp;&nbsp;STATISTICAL AND ANALYTICAL PLANS</div>'
                '<div class="pip-prov">The full Statistical Analysis Plan uploaded into the '
                "tool, included in full as this section's content.</div>",
                unsafe_allow_html=True,
            )
            # cache the parsed full-SAP content by document id (parsing the whole SAP each
            # rerun is wasteful); rebuilt automatically for a different SAP.
            fkey = f"csr_sap971_full_{getattr(sap_doc, 'document_id', 'sap')}"
            sap_full = st.session_state.get(fkey)
            if sap_full is None:
                sap_full = csr_assembly.sap_full_content(sap_doc)
                st.session_state[fkey] = sap_full
            if sap_full is not None and sap_full.markdown.strip():
                st.markdown(sap_full.markdown, unsafe_allow_html=True)
            else:
                st.caption("No readable text found in the uploaded SAP.")
            st.download_button(
                f"📄 Download the SAP — {getattr(sap_doc, 'filename', 'SAP.pdf')}",
                sap_doc.pdf_bytes,
                getattr(sap_doc, "filename", "SAP.pdf"), "application/pdf",
                key="csr_sap_971_link", use_container_width=True,
            )
            st.markdown('<div class="pip-tblgap"></div>', unsafe_allow_html=True)
        if sap_built and sap_951:
            # the distinct CSR sections the SAP content maps to (9.5.1, 9.7.2, 9.8), in
            # order -> a dropdown; each shows its re-numbered SAP sections.
            secs, seen = [], set()
            for it in sap_951:
                if it.section not in seen:
                    seen.add(it.section)
                    secs.append((it.section, it.section_name))
            labels = [csr_assembly.section_label(n, nm) for n, nm in secs]
            sel = st.selectbox("SAP section", labels, label_visibility="collapsed",
                               key="csr_sap_sec")
            num, name = secs[labels.index(sel)]
            st.markdown(f'<div class="pip-csrhead">{num}&nbsp;&nbsp;{_esc(name.upper())}</div>',
                        unsafe_allow_html=True)
            for it in sap_951:
                if it.section == num:
                    st.markdown(it.markdown, unsafe_allow_html=True)
                    st.markdown('<div class="pip-tblgap"></div>', unsafe_allow_html=True)

    # (§4 List of Abbreviations and §5 / §6 manual entry now live under the Protocol dropdown
    #  above -- §4 is built with "Build protocol CSR pages", §5/§6 are edited in their views.)

    # (§9.1.2 Study Location and §9.8.1 Protocol Amendments now live under the Protocol dropdown;
    #  §9.4.5 manual entry lives inside the Treatments · §9.4 dropdown view.)

    # ---- §9.1.2 Enrolling-centres table: reuse the TLF item already built for §9.5.1 (it
    #      carries the AI summary + the table + its caption), so §9.1.2 gets the full package. ----
    centres = None
    for it in tlf_items:
        if re.search(r"enrol|enrolling\s+cent", it.name or "", re.I):
            centres = it
            break

    # ---- Figures (§14): every figure from the protocol + TLFs with its AI explanation. ----
    _csr_figures_view()

    # ---- Table Review & Composition: choose the final table set per CSR section (drag/drop,
    #      add/remove/restore, reorder, preview, versioning) BEFORE the export consumes it. ----
    st.write("")
    composition, comp_version = _csr_table_review_panel(tlf_items, page, proto)

    # ---- Export: fill the Word CSR template with what we built (using the finalized
    #      table composition when the reviewer has one) ----
    _csr_export(page, tlf_items, sap_951, sap_doc, sap_url,
                st.session_state.get("csr_abbr", []), syn,
                st.session_state.get("csr_sec5", ""), st.session_state.get("csr_sec6", ""),
                obj, soa, st.session_state.get("csr_sec912", ""),
                st.session_state.get("csr_sec981", ""), centres,
                st.session_state.get("csr_sec945", ""),
                st.session_state.get("csr_sec5_subs", []),
                st.session_state.get("csr_sec6_subs", []), _sec6_personnel(),
                _signatures_data(), composition=composition, comp_version=comp_version,
                figures=st.session_state.get("csr_figures", []),
                section95_model=st.session_state.get("csr_95_model"))


def _publish_sap_static(sap_doc) -> str:
    """Copy the uploaded SAP PDF into the app's static folder and return a copyable browser
    URL for it (served by Streamlit's static file serving). Empty string if unavailable.

    The URL is a localhost link that works while this app is running -- the user can copy it
    into a browser, and it is embedded as the clickable §9.7.1 link in the Word/PDF export."""
    if sap_doc is None or not getattr(sap_doc, "pdf_bytes", None):
        return ""
    import os
    try:
        static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        os.makedirs(static_dir, exist_ok=True)
        did = re.sub(r"[^A-Za-z0-9]", "", str(getattr(sap_doc, "document_id", "sap")))[:24]
        name = f"sap_{did or 'file'}.pdf"
        with open(os.path.join(static_dir, name), "wb") as f:
            f.write(sap_doc.pdf_bytes)
        return f"http://localhost:8501/app/static/{name}"
    except Exception:
        return ""


def _csr_figures_view() -> None:
    """§14 Figures: preview every collected figure with its AI explanation, and let the reviewer
    EDIT the text or REGENERATE it (optionally with an instruction). Edits/regenerations update the
    session figure list that the export renders under §14 (after the tables)."""
    figs = st.session_state.get("csr_figures", []) or []
    with st.expander(f"🖼  Figures (§14)  —  {len(figs)} figure(s) with explanations",
                     expanded=False):
        if not figs:
            st.caption("Build the CSR (or TLF/Protocol) first — figures and their explanations are "
                       "collected during the build and placed under §14 after the tables.")
            return
        st.caption("Each figure gets its own source-grounded explanation, placed under §14 after "
                   "the tables. Edit the text or regenerate it below; changes are used in the build.")
        nrev = sum(1 for f in figs if str(getattr(f, "review_status", "")).upper()
                   == "REVIEW_REQUIRED")
        if nrev:
            st.info(f"{nrev} figure(s) flagged for review (low confidence or fallback text).")
        def _cache(f):
            ck = f.figure_id + ("+ctx" if getattr(f, "protocol_context", "") else "")
            st.session_state.setdefault("csr_fig_expl", {})[ck] = (
                f.para1, f.para2, f.short_explanation, f.key_takeaway, f.confidence,
                f.review_status, f.figure_type, getattr(f, "reasoning", {}),
                getattr(f, "word_target", ""), getattr(f, "layman", ""))
        for i, f in enumerate(figs):
            badges = []
            if getattr(f, "vision_read", False):
                badges.append("👁 vision-read")
            if str(getattr(f, "validation_status", "")).upper() == "FIGURE_TABLE_CONFLICT":
                badges.append("⚠ figure/table conflict")
            if str(getattr(f, 'review_status', '')).upper() == "REVIEW_REQUIRED":
                badges.append("⚠ review")
            if getattr(f, "variable", ""):
                badges.append(f"→ {f.variable}")
            if getattr(f, "word_target", ""):
                badges.append(f"≈ {f.word_target}")
            st.markdown(f"**{_esc(f.caption)}**  ·  _{f.figure_type}_  ·  "
                        f"{_esc(f.source_document)} p{f.page}"
                        + ("  ·  " + "  ·  ".join(_esc(b) for b in badges) if badges else ""))
            try:
                if getattr(f, "png", None):
                    st.image(f.png, width=430)
            except Exception as _csr_exc:
                swallow(_csr_exc, "pdf_extractor_ui")
            # #11 structured figure-understanding — the checklist answers behind the prose (audit).
            rz = getattr(f, "reasoning", {}) or {}
            if rz:
                _labels = [("endpoint", "Endpoint"), ("population", "Population"),
                           ("population_n", "N"), ("treatment_groups", "Groups"),
                           ("timeframe", "Timeframe"), ("x_axis", "X-axis"), ("y_axis", "Y-axis"),
                           ("unit", "Unit/measure"), ("statistical_measure", "Statistic"),
                           ("main_pattern", "Main pattern"), ("key_findings", "Key findings"),
                           ("important_timepoints", "Key timepoints"), ("magnitude", "Magnitude"),
                           ("statistical_results", "Statistics shown"), ("outliers", "Outliers"),
                           ("consistent_with_endpoint", "Consistent w/ endpoint"),
                           ("clinical_context", "Clinical context"), ("limitations", "Limitations")]
                with st.expander("🔎 Figure understanding (checklist answers)", expanded=False):
                    for k, lab in _labels:
                        v = rz.get(k)
                        if v in (None, "", [], {}):
                            continue
                        v = "; ".join(str(x) for x in v) if isinstance(v, list) else str(v)
                        st.markdown(f"<div style='font-size:.82rem'><b>{lab}:</b> {_esc(v)}</div>",
                                    unsafe_allow_html=True)
            # SHORT reference (used in §9.5) vs FULL explanation (used in §14) — edited separately.
            sh = st.text_input("Short reference (Section 9.5)", value=f.short_explanation,
                               key=f"figsh_{f.figure_id}")
            p1 = st.text_area("Full — Paragraph 1 (description, Section 14)", value=f.para1,
                              key=f"figp1_{f.figure_id}", height=90)
            p2 = st.text_area("Full — Paragraph 2 (relevance, Section 14)", value=f.para2,
                              key=f"figp2_{f.figure_id}", height=90)
            lay = st.text_area("In plain language (layman explanation, Section 14)",
                               value=getattr(f, "layman", ""), key=f"figlay_{f.figure_id}", height=70)
            if p1 != f.para1 or p2 != f.para2 or sh != f.short_explanation or lay != getattr(f, "layman", ""):
                f.para1, f.para2, f.short_explanation, f.layman = p1, p2, sh, lay
                f.review_status = "EDITED"
                _cache(f)
            c1, c2 = st.columns([3, 1])
            instr = c1.text_input("Regenerate instruction (optional)",
                                  key=f"figinstr_{f.figure_id}",
                                  placeholder="e.g. make it more concise; focus on clinical relevance")
            if c2.button("♻ Regenerate", key=f"figregen_{f.figure_id}",
                         use_container_width=True):
                if instr.strip():
                    f.surrounding = f"[Reviewer instruction: {instr.strip()}]\n" + f.surrounding
                # Regenerate must genuinely re-run the model, not return the cached answer.
                csr_figures.explain_figure(f, "14", force_fresh=True)
                _cache(f)
                st.rerun()
            st.markdown("<hr style='margin:6px 0;border:none;border-top:1px solid #eee'>",
                        unsafe_allow_html=True)


def _comp_study_key(page, proto) -> str:
    """A stable study identity for persisting composition snapshots. Prefers the study
    context's study id, falls back to the protocol slug."""
    sc = getattr(page, "study_context", None) if page is not None else None
    for attr in ("study_key", "study_id", "protocol_id"):
        v = getattr(sc, attr, "") if sc is not None else ""
        if v:
            return str(v)
    return _protocol_slug(proto) if proto is not None else "CSR"


def _comp_label(t, label_to_id: dict) -> str:
    """A unique, human-readable drag label for a table (title + short id so duplicate titles
    stay distinct and reverse-map exactly)."""
    short = str(t.table_id)[-6:]
    base = (t.table_title or t.table_id)[:70]
    lbl = f"{base}   ·  {short}"
    n = 2
    while lbl in label_to_id and label_to_id[lbl] != t.table_id:
        lbl = f"{base}   ·  {short}#{n}"; n += 1
    label_to_id[lbl] = t.table_id
    return lbl


def _csr_table_review_panel(tlf_items, page, proto):
    """CSR Table Review & Composition — surface EVERY extracted table, show the AI
    recommendation, and let the reviewer compose the final set (select / remove / restore /
    move / reorder via drag-and-drop, add from inventory, preview, bulk, undo/redo, version
    history, finalize). Returns (sections_map | None, version) for the export to consume.

    The extracted inventory is never destroyed: removing a table EXCLUDES it (restorable).
    The export uses the LIVE composition; Finalize writes an immutable snapshot to disk.
    """
    if not tlf_items:
        return None, None
    import copy as _copy

    study_key = _comp_study_key(page, proto)
    # (#31/#32) STUDY-IDENTITY GATE: reject wrong-study tables from the usable inventory before
    # the reviewer ever sees them, so a foreign-study table can never be composed into the CSR
    # (identity-based, same gate the export uses; when identity is unknown, nothing is filtered).
    rejected = []
    try:
        import study_context as _sc
        _sctx = getattr(page, "study_context", None) if page is not None else None
        if _sctx is not None and getattr(_sctx, "known", False):
            tlf_items, rejected = _sc.gate_items(tlf_items, _sctx, section="12")
    except Exception:
        rejected = []
    if not tlf_items:
        return None, None

    # (re)build the composition when the extracted table set changes (a fresh TLF build).
    sig = tuple(sorted(getattr(it, "key", getattr(it, "name", "")) for it in tlf_items))
    if (st.session_state.get("csr_comp_sig") != sig
            or st.session_state.get("csr_comp") is None):
        st.session_state["csr_comp"] = csr_composition.build_composition(
            tlf_items, page=page, study_key=study_key)
        st.session_state["csr_comp_sig"] = sig
        st.session_state["csr_comp_undo"] = []
        st.session_state["csr_comp_redo"] = []
        st.session_state["csr_comp_saved_ver"] = None
    comp = st.session_state["csr_comp"]

    def _push_undo():
        st.session_state["csr_comp_undo"].append(_copy.deepcopy(comp))
        st.session_state["csr_comp_undo"] = st.session_state["csr_comp_undo"][-30:]
        st.session_state["csr_comp_redo"] = []

    with st.expander("🧩  Table Review & Composition  —  choose the tables for each CSR "
                     "section before building", expanded=False):
        st.caption("Every extracted table is shown under its AI-recommended CSR section. "
                   "Drag a table to move it between sections or reorder it; drag into "
                   "**Excluded** to keep it out of the CSR (it is never deleted). The built "
                   "CSR contains exactly the tables you leave selected here.")

        if rejected:
            st.caption(f"✕ {len(rejected)} table(s) rejected — source study identity does not "
                       "match this study (kept out of the composable inventory).")
        total = len(comp.tables)
        sel = sum(1 for t in comp.tables.values() if t.status == csr_composition.ST_SELECTED)
        exc = total - sel
        dirty = st.session_state.get("csr_comp_saved_ver") != comp.version
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Extracted", total)
        m2.metric("Selected", sel)
        m3.metric("Excluded", exc)
        m4.metric("Version", f"v{comp.version}" + ("  ●" if dirty else ""))

        # ---- version controls: undo / redo / reset ----
        b1, b2, b3, _ = st.columns([1, 1, 1.4, 3])
        if b1.button("↶ undo", disabled=not st.session_state.get("csr_comp_undo"),
                     use_container_width=True, key="csr_comp_undo_btn"):
            st.session_state["csr_comp_redo"].append(_copy.deepcopy(comp))
            st.session_state["csr_comp"] = st.session_state["csr_comp_undo"].pop()
            st.rerun()
        if b2.button("redo↷", disabled=not st.session_state.get("csr_comp_redo"),
                     use_container_width=True, key="csr_comp_redo_btn"):
            st.session_state["csr_comp_undo"].append(_copy.deepcopy(comp))
            st.session_state["csr_comp"] = st.session_state["csr_comp_redo"].pop()
            st.rerun()
        if b3.button("↺ Reset to AI recommendation", use_container_width=True,
                     key="csr_comp_reset_btn"):
            _push_undo()
            st.session_state["csr_comp"] = csr_composition.build_composition(
                tlf_items, page=page, study_key=study_key)
            st.rerun()

        sections = comp.sections_present()

        # ---- PRIMARY UI: one card per CSR section. Each card lists its tables (✕ to remove)
        #      and has a clear ➕ Add button to pull in any other TLF table (#5/#8/#12). ----
        st.markdown("**Tables in each CSR section** — use **➕ Add** to put a TLF table into a "
                    "section, or **✕** to take one out. The build uses exactly what is listed here.")

        def _loc(t):
            return ("Excluded" if t.status != csr_composition.ST_SELECTED
                    else f"§{t.target_section}")

        for secnum, title in sections:
            sel_rows = comp.ordered(secnum)
            with st.container(border=True):
                h1, h2 = st.columns([5, 1.5])
                h1.markdown(f"**{secnum}&nbsp;&nbsp;{_esc(title)}** &nbsp;·&nbsp; "
                            f"{len(sel_rows)} table(s)", unsafe_allow_html=True)
                # the ➕ Add control -- a popover with a searchable list of every TLF table that
                # is NOT already in this section (in another section, or excluded). Adding one
                # moves it here (single placement), which is also how you move a table between
                # sections without dragging.
                with h2.popover("➕ Add table", use_container_width=True):
                    cands = [t for t in comp.tables.values()
                             if t.target_section != secnum
                             or t.status != csr_composition.ST_SELECTED]
                    if not cands:
                        st.caption("Every TLF table is already in this section.")
                    else:
                        opts = {f"{t.table_title}  ·  (now: {_loc(t)})  ·  {str(t.table_id)[-6:]}":
                                t.table_id for t in cands}
                        add_sel = st.multiselect(
                            f"Add to §{secnum}", list(opts), key=f"csr_add_{secnum}",
                            placeholder="Search TLF tables…", label_visibility="collapsed")
                        if st.button("Add selected", key=f"csr_addbtn_{secnum}",
                                     disabled=not add_sel, use_container_width=True,
                                     type="primary"):
                            _push_undo()
                            warns = []
                            for lbl in add_sel:
                                tid = opts[lbl]
                                w = csr_composition.semantic_mismatch(comp, tid, secnum)
                                if w:
                                    warns.append(w)
                                csr_composition.move(comp, tid, secnum)
                            st.session_state["csr_comp_move_warnings"] = warns
                            st.rerun()

                # table rows: name (+ source number) with a ✕ remove button each
                if sel_rows:
                    for t in sel_rows:
                        num = f"  ·  {t.source_table_number}" if t.source_table_number else ""
                        rc1, rc2 = st.columns([9, 1])
                        rc1.markdown(f"• {_esc(t.table_title)}{_esc(num)}",
                                     unsafe_allow_html=True)
                        if rc2.button("✕", key=f"csr_rm_{secnum}_{t.table_id}",
                                      help="Remove this table from the CSR"):
                            _push_undo()
                            csr_composition.deselect(comp, t.table_id)
                            st.rerun()
                else:
                    st.caption("No tables in this section yet — use ➕ Add table.")

        # non-blocking semantic warnings from the last add / move (#29/#30)
        for w in st.session_state.get("csr_comp_move_warnings", []) or []:
            st.warning("⚠ " + w, icon="⚠️")

        # ---- OPTIONAL: drag board to move / reorder tables by dragging (advanced) ----
        try:
            import streamlit_sortables as _sortables
        except Exception:
            _sortables = None
        if _sortables is not None:
            with st.expander("↕  Drag board (optional) — move & reorder tables by dragging",
                             expanded=False):
                label_to_id: dict[str, str] = {}
                containers, idx_to_section = [], []
                for secnum, title in sections:
                    rows = comp.ordered(secnum)
                    containers.append({"header": f"{secnum}  {title}   ({len(rows)})",
                                       "items": [_comp_label(t, label_to_id) for t in rows]})
                    idx_to_section.append(secnum)
                exc_rows = comp.excluded()
                containers.append({"header": f"🗑  Excluded — not in CSR   ({len(exc_rows)})",
                                   "items": [_comp_label(t, label_to_id) for t in exc_rows]})
                idx_to_section.append(csr_composition.EXCLUDED)
                new = _sortables.sort_items(containers, multi_containers=True,
                                            direction="vertical",
                                            key=f"csr_sortable_v{comp.version}")
                desired = {idx_to_section[ci]: [label_to_id[l] for l in cont["items"]
                                                if l in label_to_id]
                           for ci, cont in enumerate(new)}
                current = {sec: [t.table_id for t in comp.ordered(sec)]
                           for sec in idx_to_section if sec != csr_composition.EXCLUDED}
                current[csr_composition.EXCLUDED] = [t.table_id for t in comp.excluded()]
                if desired != current:                  # a real drag happened -> apply once
                    _push_undo()
                    warn_moves = []
                    for sec, ids in desired.items():
                        if sec == csr_composition.EXCLUDED:
                            for tid in ids:
                                csr_composition.deselect(comp, tid)
                        else:
                            for order, tid in enumerate(ids):
                                t = comp.tables.get(tid)
                                if t is None:
                                    continue
                                if (t.status != csr_composition.ST_SELECTED
                                        or t.target_section != sec):
                                    w = csr_composition.semantic_mismatch(comp, tid, sec)
                                    if w:
                                        warn_moves.append(w)
                                    csr_composition.move(comp, tid, sec, order)
                            csr_composition.reorder(comp, sec, ids)
                    st.session_state["csr_comp_move_warnings"] = warn_moves
                    st.rerun()

        # ---- restore excluded tables (bulk) ----
        exc_now = comp.excluded()
        if exc_now:
            with st.expander(f"🗑  Excluded tables ({len(exc_now)}) — restore any", expanded=False):
                ropts = {f"{t.table_title}  ·  (was §{t.original_section})": t.table_id
                         for t in exc_now}
                rsel = st.multiselect("Excluded", list(ropts), label_visibility="collapsed",
                                      key="csr_comp_restore_sel", placeholder="Excluded tables…")
                rc1, rc2 = st.columns([2, 1])
                rdest = rc1.selectbox(
                    "Restore to", [n for n, _ in csr_composition.SECTION_CATALOG],
                    format_func=lambda n: f"{n}  {csr_composition.SECTION_TITLES.get(n,'')}",
                    key="csr_comp_restore_dest", label_visibility="collapsed")
                if rc2.button("Restore", use_container_width=True, disabled=not rsel,
                              key="csr_comp_restore_btn"):
                    _push_undo()
                    for lbl in rsel:
                        csr_composition.restore(comp, ropts[lbl], rdest)
                    st.rerun()

        # ---- preview any table (title, type, provenance, the table itself) ----
        with st.popover("🔍  Preview a table"):
            popts = {f"{t.table_title}  ·  {str(t.table_id)[-6:]}": t.table_id
                     for t in comp.tables.values()}
            psel = st.selectbox("Table", list(popts), key="csr_comp_prev_sel")
            if psel:
                t = comp.tables[popts[psel]]
                it = next((i for i in tlf_items
                           if getattr(i, "key", getattr(i, "name", "")) == t.table_id), None)
                st.markdown(f"**{_esc(t.table_title)}**")
                st.caption(f"Type: {t.table_type}  ·  Recommended §{t.original_section}  ·  "
                           f"Now §{t.target_section}  ·  {t.status}  ·  "
                           f"{'AI-recommended' if t.ai_recommended else 'manual'}"
                           + (f"  ·  {t.source_table_number}" if t.source_table_number else ""))
                if it is not None and getattr(it, "markdown", ""):
                    st.markdown(_safe_md(_display_table_md(it.markdown)), unsafe_allow_html=True)

        # ---- finalize: immutable snapshot + history ----
        f1, f2 = st.columns([1.4, 3])
        if f1.button("✔ Finalize & save snapshot", type="primary",
                     use_container_width=True, key="csr_comp_finalize_btn"):
            snap = csr_composition.finalize_snapshot(comp)
            try:
                csr_composition.save_snapshot(snap)
            except Exception as _csr_exc:
                swallow(_csr_exc, "pdf_extractor_ui")
            st.session_state["csr_comp_saved_ver"] = comp.version
            st.success(f"Finalized composition {snap['composition_version']} "
                       f"({sel} table(s) selected) — the CSR build will use this selection.")
        hist = []
        try:
            hist = csr_composition.load_snapshots(study_key)
        except Exception:
            hist = []
        if hist:
            f2.caption("Saved versions: " + " · ".join(
                f"{h.get('composition_version','?')} "
                f"({sum(1 for x in h.get('tables',[]) if x.get('selected'))} sel)"
                for h in hist[:6]))

        # ---- FINAL TABLE COMPOSITION summary (#35): exactly what the CSR build will contain ----
        st.markdown("---")
        st.markdown("**Final table composition** — the CSR build will contain these tables:")
        export_map = csr_composition.sections_for_export(comp, tlf_items)
        total_sel = 0
        for secnum, title in csr_composition.SECTION_CATALOG:
            items = export_map.get(secnum) or []
            if not items:
                continue
            total_sel += len(items)
            names = ", ".join((getattr(i, "name", "") or "")[:48] for i in items[:4])
            more = f" +{len(items) - 4} more" if len(items) > 4 else ""
            st.markdown(
                f"<div style='margin:.15rem 0'>"
                f"<b>{secnum}</b> {_esc(title)} &nbsp;—&nbsp; <b>{len(items)}</b> selected"
                f"<div style='color:#6b7280;font-size:.82rem;margin-left:1.2rem'>"
                f"{_esc(names)}{more}</div></div>", unsafe_allow_html=True)
        st.markdown(f"**Total selected tables: {total_sel}**")

    return csr_composition.sections_for_export(comp, tlf_items), comp.version


def _study_package_integrity_panel():
    """🔐 Study Package Integrity — HARD gate before CSR generation (P0 cross-study contamination).
    Anchors the canonical study on the Protocol and classifies every SAP/TLF MATCH/FOREIGN/UNKNOWN.
    Returns (ok_to_generate, block_reason). Deterministic identity check — no model call, fast.
    Caches the assessment per package hash so it only recomputes when the uploaded set changes."""
    docs = _docs()
    if not docs or not any(d.get("kind") == "protocol" for d in docs):
        return True, ""           # no protocol anchor yet — normal "build pages first" guard applies
    try:
        import study_package_gate as _spg
    except Exception as e:
        st.caption(f"Study package integrity gate unavailable — {type(e).__name__}: {e}")
        return True, ""
    confirmations = st.session_state.get("pkg_confirmations", [])
    # cache keyed on the uploaded set AND the confirmations; recompute when either changes
    sig = "|".join(f"{d.get('kind')}:{d.get('name')}" for d in docs) + "#" + str(len(confirmations)) \
        + "|" + ",".join(sorted(c.get("document_hash", "")[:8] for c in confirmations))
    cached = st.session_state.get("pkg_assessment")
    if cached is None or st.session_state.get("pkg_assessment_sig") != sig:
        try:
            cached = _spg.assess_package(docs, confirmations=confirmations)
        except Exception as e:
            st.caption(f"Study package assessment error — {type(e).__name__}: {e}")
            return True, ""        # fail-open on an assessment crash (never block on a bug)
        st.session_state["pkg_assessment"] = cached
        st.session_state["pkg_assessment_sig"] = sig
        # a changed package invalidates cross-study caches (spec §28/§29/§31)
        for k in ("section_bundles", "s11_5_bundle", "section13_result"):
            st.session_state.pop(k, None)

    a = cached
    ok, reason = a.can_generate()
    import os as _os
    _enforce_gate = _os.environ.get("CSR_ENFORCE_STUDY_PACKAGE", "0").strip().lower() in (
        "1", "true", "yes", "on")
    _allow_foreign = _os.environ.get("CSR_ALLOW_FOREIGN_POPULATION", "0").strip().lower() in (
        "1", "true", "yes", "on")
    icon = {"VALID": "✅", "INVALID": "⛔", "REVIEW_REQUIRED": "🟧", "INCOMPLETE": "◻"}.get(
        a.package_status, "")
    with st.expander(f"🔐 Study Package Integrity — {icon} {a.package_status}",
                     expanded=(a.package_status in ("INVALID", "REVIEW_REQUIRED"))):
        c = a.canonical
        import csr_package_readiness as _ready
        _dep = _ready.dependency_report(a)
        st.caption(
            f"Verified protocol: {_dep['verified_protocol']}. "
            f"Matched SAP: {_dep['matched_sap']}. "
            f"Matched TLF: {_dep['matched_tlf']}. "
            f"Unresolved conflicts: {len(_dep['unresolved_conflicts'])}. "
            f"Enforcement: {_dep['enforcement_mode']}."
        )
        st.markdown(f"**Canonical study:** `{_esc(c.get('study_id') or c.get('protocol_number') or '—')}`"
                    + (f"  ·  Sponsor: {_esc(c.get('sponsor'))}" if c.get("sponsor") else "")
                    + (f"  ·  Product: {_esc(c.get('investigational_product'))}" if c.get("investigational_product") else "")
                    + (f"  ·  Indication: {_esc(c.get('indication'))}" if c.get("indication") else ""))
        st.markdown("Protocol &nbsp; ✅ anchor")
        # document topology: one physical file may expose multiple logical sources (e.g. an embedded SAP)
        _emb = [s for s in getattr(a, "logical_sources", [])
                if getattr(s, "source_origin", "") == "EMBEDDED"]
        if _emb:
            st.markdown("**Document topology**")
            for s in a.logical_sources:
                if s.source_origin == "EMBEDDED":
                    st.markdown(f"&nbsp;&nbsp;└─ Embedded **{s.logical_role}** &nbsp; pages "
                                f"{s.page_start}–{s.page_end} &nbsp; conf {s.confidence:.2f} "
                                f"&nbsp; _{s.precedence}_", unsafe_allow_html=True)
                elif s.logical_role == "PROTOCOL":
                    st.markdown(f"&nbsp;&nbsp;├─ **Protocol** &nbsp; pages {s.page_start}–{s.page_end}",
                                unsafe_allow_html=True)
        _si = {"MATCH": "✅", "FOREIGN": "⛔", "UNKNOWN": "🟧", "AMBIGUOUS": "🟧",
               "ACCEPTED_FOR_PACKAGE": "✅"}
        canon_id = c.get("study_id") or c.get("protocol_number") or ""
        for d in a.documents:
            line = (f"{d.source_type} &nbsp; {_si.get(d.identity_status,'')} {d.identity_status} "
                    f"— _{_esc(d.filename)}_")
            if d.mismatched_fields:
                line += f"  ·  mismatch: {', '.join(d.mismatched_fields)}"
            if d.study_id_candidates:
                line += f"  ·  detected id: {', '.join(_esc(x) for x in d.study_id_candidates[:2])}"
            st.markdown(line, unsafe_allow_html=True)
            # explicit human confirmation for an id-less UNKNOWN/AMBIGUOUS doc (never for FOREIGN)
            if d.identity_status in ("UNKNOWN", "AMBIGUOUS"):
                st.caption(f"No machine-readable study identifier detected in {_esc(d.filename)}. "
                           f"Confirm it belongs to {_esc(canon_id)} only if you have verified it.")
                cc = st.columns([1, 1, 3])
                if cc[0].button(f"✅ Accept for {canon_id}", key=f"pkg_acc_{d.document_id}_{d.content_hash[:8]}"):
                    confs = st.session_state.setdefault("pkg_confirmations", [])
                    confs.append(_spg.make_confirmation(
                        canon_id, d.content_hash,
                        reason=f"Human confirmation of id-less {d.source_type}"))
                    st.session_state["pkg_assessment"] = None     # force reassess next run
                    st.rerun()
                if cc[1].button("⛔ Reject / Quarantine", key=f"pkg_rej_{d.document_id}_{d.content_hash[:8]}"):
                    confs = st.session_state.get("pkg_confirmations", [])
                    st.session_state["pkg_confirmations"] = [
                        x for x in confs if x.get("document_hash") != d.content_hash]
                    st.session_state["pkg_assessment"] = None
                    st.rerun()
            elif d.identity_status == "ACCEPTED_FOR_PACKAGE":
                st.caption(f"✅ Human-confirmed for {_esc(canon_id)} (hash-scoped). "
                           "Changing the file revokes this confirmation.")
        if not ok:
            if _allow_foreign:
                # TESTING BYPASS: foreign/unmatched documents are deliberately allowed in and
                # populated as-is (CSR_ALLOW_FOREIGN_POPULATION=1). Generation is NOT blocked.
                st.warning(
                    f"🧪 Testing bypass active (CSR_ALLOW_FOREIGN_POPULATION=1): {reason} — "
                    "these documents are INCLUDED as-is and generation is NOT blocked. "
                    "Cross-study content is not quarantined in this mode; unset the flag to "
                    "restore study-isolation.")
                ok = True                               # downstream treats the package as allowed
            elif not _enforce_gate:
                # Gate is advisory (default): surface the finding but do not block generation.
                st.warning(
                    f"🔐 Study Package Integrity: {reason} — generation is NOT blocked (advisory). "
                    "Foreign/unmatched content is QUARANTINED (kept out of §13/§14) unless you set "
                    "`CSR_ALLOW_FOREIGN_POPULATION=1`. Set `CSR_ENFORCE_STUDY_PACKAGE=1` to hard-block.")
            else:
                st.error(f"⛔ CSR GENERATION BLOCKED — {reason}", icon="⛔")
                if a.foreign():
                    st.caption("Foreign documents are quarantined and will NOT enter the Evidence "
                               "Registry, §13 or §14. Remove or replace them, then rebuild the pages.")
        else:
            st.caption("All sources are identity-compatible with the canonical study.")
    return ok, reason


def _composite_document_workspace() -> None:
    """Phase A composite intelligence UI (inventory + boundaries + readiness)."""
    comp = st.session_state.get("composite_analysis")
    if not comp:
        return
    with st.expander("Composite Document Workspace (Phase A — inventory & boundaries)", expanded=False):
        st.caption("Evidence-first pipeline: analysis runs on protocol upload; CSR build still uses "
                   "existing assembly until Phases C–E are complete.")
        bnd = comp.get("boundaries") or {}
        comps = bnd.get("components") or []
        st.markdown(f"**Source:** `{comp.get('source_filename', '—')}` · "
                    f"{bnd.get('page_count', 0)} physical pages · "
                    f"hash `{comp.get('source_hash', '')[:12]}…`")
        if comps:
            rows = []
            for c in comps:
                rows.append({
                    "ID": c.get("component_id"),
                    "Type": c.get("document_type"),
                    "Pages": f"{c.get('physical_page_start')}–{c.get('physical_page_end')}",
                    "Protocol": c.get("protocol_number") or "—",
                    "Version": c.get("version") or "—",
                    "Date": c.get("document_date") or "—",
                    "Region": c.get("regional_applicability") or "—",
                })
            st.dataframe(rows, use_container_width=True, hide_index=True)
        try:
            from csr_generation_readiness import assess_from_composite
            from document_relationship_graph import build_relationship_graph
            readiness = assess_from_composite(comp, package_valid=True)
            st.markdown("**Generation readiness (explicit gates)**")
            for key, val in readiness.get("status", {}).items():
                if key == "COMPOSITE_ANALYSIS_READY" or not val.get("ready"):
                    icon = "✅" if val.get("ready") else "⛔"
                    st.caption(f"{icon} **{key}**: {', '.join(val.get('blockers') or []) or 'ready'}")
            graph = build_relationship_graph(comp.get("classifications") or [])
            if graph.get("edges"):
                st.markdown("**Document relationships**")
                for e in graph["edges"][:8]:
                    st.caption(f"{e['from']} —{e['type']}→ {e['to']}")
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")
        _blob = comp
        import json as _json
        st.download_button(
            "⬇ document_boundaries.json",
            _json.dumps(bnd, indent=2).encode("utf-8"),
            "document_boundaries.json",
            "application/json",
            key="dl_document_boundaries",
        )


def _tlf_intelligence_workspace(pkg_docs: list) -> None:
    """Advanced TLF intelligence: structural inventory vs results-TLF candidates."""
    ti = st.session_state.get("tlf_intelligence")
    combined = st.session_state.get("csr_raw_protocol_bytes")
    if not ti and combined:
        with st.spinner("Analyzing tables (multi-signal, local)…"):
            try:
                from tlf_intelligence_orchestrator import run_tlf_intelligence
                comp = st.session_state.get("composite_analysis")
                ti = run_tlf_intelligence(
                    combined,
                    source_filename=st.session_state.get("csr_raw_protocol_name", "protocol.pdf"),
                    composite_analysis=comp,
                ).to_dict()
                st.session_state["tlf_intelligence"] = ti
            except Exception as exc:
                st.caption(f"TLF intelligence unavailable ({type(exc).__name__}).")
                return
    if not ti:
        return
    sm = ti.get("summary") or {}
    man = ti.get("selection_manifest") or {}
    st.markdown("#### Table intelligence (structural inventory vs results TLF)")
    st.caption(man.get("distinction") or (
        "ALL_TABLE_PAGES = every detected grid page in component boundaries. "
        "RESULTS_TLF = semantically classified clinical/supplementary results — not all tables."
    ))
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Tables detected", sm.get("total_detected_tables", 0))
    c2.metric("Results TLF candidates", sm.get("results_tlf_candidates", 0))
    c3.metric("ALL_TABLE pages", sm.get("all_table_pages_count", 0))
    c4.metric("RESULTS_TLF pages", sm.get("results_tlf_pages_count", 0))
    c5.metric("Review required", sm.get("review_required", 0))
    st.caption(
        f"Protocol design: {sm.get('protocol_design_tables', 0)} · "
        f"SAP methodology: {sm.get('sap_methodology_tables', 0)} · "
        f"Supplementary results: {sm.get('supplementary_results_tables', 0)} · "
        f"Unresolved: {sm.get('unresolved_tables', 0)} · "
        f"Continuation groups: {sm.get('continuation_groups', 0)} · "
        f"Fallback pages: {sm.get('fallback_pages', 0)}"
    )
    if combined and st.checkbox("Shadow: ALL_TABLE_PAGES vs RESULTS_TLF", key="ti_shadow", value=False):
        try:
            from tlf_shadow_routing import shadow_routing_comparison
            sh = shadow_routing_comparison(combined, man)
            st.caption(sh.get("note", ""))
            st.json(sh.get("document_level", {}))
            if sh.get("by_csr"):
                st.dataframe(sh["by_csr"], use_container_width=True, hide_index=True)
        except Exception as _sh_exc:
            st.caption(f"Shadow comparison unavailable ({type(_sh_exc).__name__}).")
    with st.expander("Table review workspace", expanded=False):
        recs = ti.get("records") or []
        if not recs:
            st.info("No table records.")
            return
        labels = [f"{r.get('table_id')} · p.{(r.get('physical_pages') or ['?'])[0]} · {r.get('table_category')}"
                  for r in recs[:200]]
        pick = st.selectbox("Select table", range(len(labels)), format_func=lambda i: labels[i], key="ti_pick")
        r = recs[pick]
        st.markdown(f"**Caption:** {r.get('caption') or '—'}")
        st.markdown(f"**Table number:** {r.get('table_number') or '—'}")
        st.markdown(f"**Section:** {r.get('section_heading') or '—'}")
        st.markdown(f"**Component:** {r.get('component_type')} `{r.get('component_id')}` "
                    f"({r.get('component_version') or '—'})")
        if r.get("regional_applicability"):
            st.markdown(f"**Regional:** {r['regional_applicability']}")
        st.markdown("**Confidence (separate scores, not a single approval)**")
        st.write({
            "structural": r.get("structural_confidence"),
            "semantic": r.get("semantic_confidence"),
            "identity": r.get("identity_confidence"),
            "extraction": r.get("extraction_confidence"),
        })
        st.markdown("**Classification rationale**")
        for line in r.get("classification_rationale") or []:
            st.caption(f"• {line}")
        st.markdown("**Identity evidence**")
        for line in r.get("identity_evidence") or []:
            st.caption(f"• {line}")
        st.markdown(f"**Results TLF class:** `{r.get('results_tlf_classification')}` · "
                      f"**Review status:** `{r.get('review_status')}`")
        if r.get("continuation_group_id"):
            st.markdown(f"**Continuation group:** `{r['continuation_group_id']}`")
        phys = int((r.get("physical_pages") or [0])[0])
        st.markdown(f"**Physical page:** {phys} (printed page numbers may differ from PDF index)")
        if combined and phys >= 1:
            try:
                import fitz
                _tdoc = fitz.open(stream=combined, filetype="pdf")
                if phys <= _tdoc.page_count:
                    _pg = _tdoc[phys - 1]
                    _pix = _pg.get_pixmap(matrix=fitz.Matrix(0.55, 0.55), alpha=False)
                    st.image(_pix.tobytes("png"), caption=f"Source PDF page {phys}")
                    _tabs = list(_pg.find_tables().tables)
                    if _tabs:
                        for _ti, _tbl in enumerate(_tabs[:3]):
                            _rows = (_tbl.extract() or [])[:12]
                            if _rows:
                                st.caption(f"Grid {_ti + 1} (fitz find_tables, preview rows)")
                                st.dataframe(_rows, use_container_width=True)
                    elif r.get("bbox"):
                        st.caption("Bounding box recorded; no renderable grid on this page.")
                    else:
                        st.caption("No structural grid preview — may be borderless/heuristic/OCR candidate.")
                _tdoc.close()
            except Exception as _pv_exc:
                st.caption(f"Page preview unavailable ({type(_pv_exc).__name()}).")
        inc_key = f"ti_inc_{r.get('table_id')}"
        excl_key = f"ti_excl_{r.get('table_id')}"
        st.text_area("Reviewer rationale (optional)", key=f"ti_rat_{r.get('table_id')}", height=68)
        bc1, bc2 = st.columns(2)
        if bc1.button("Mark include (review)", key=inc_key):
            st.session_state.setdefault("tlf_review_decisions", {})[r.get("table_id")] = "INCLUDE"
        if bc2.button("Mark exclude (review)", key=excl_key):
            st.session_state.setdefault("tlf_review_decisions", {})[r.get("table_id")] = "EXCLUDE"
        dec = (st.session_state.get("tlf_review_decisions") or {}).get(r.get("table_id"))
        if dec:
            st.info(f"Reviewer decision recorded: **{dec}** (not clinical acceptance).")
        det = r.get("detection_methods") or []
        if det:
            st.caption("Detection methods: " + ", ".join(det))


def _reference_csr_pdf() -> tuple[bytes | None, str]:
    """Reference Deucrictibant CSR PDF for layout comparison (if present on disk)."""
    roots = [
        Path(r"c:\Users\aashish\Downloads"),
        Path(
            r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
            r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
        ),
    ]
    patterns = (
        "A_Phase_3*CSR*.pdf",
        "A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744*.pdf",
    )
    for root in roots:
        if not root.is_dir():
            continue
        for pat in patterns:
            for p in sorted(root.glob(pat), key=lambda x: x.stat().st_mtime, reverse=True):
                if p.is_file():
                    try:
                        return p.read_bytes(), p.name
                    except OSError:
                        continue
    return None, ""


def _csr_composer_hero(proto, all_docs: list) -> None:
    study_label = ""
    if proto is not None:
        _tp = st.session_state.get(f"csr_{proto.document_id}")
        if _tp is not None and getattr(_tp, "study_title", None) is not None:
            study_label = (getattr(_tp.study_title, "value", "") or "").strip()
    if not study_label and proto is not None:
        study_label = getattr(proto, "filename", "") or "Protocol"
    n_tlf = len(st.session_state.get("csr_tlf_built") or [])
    built = bool(st.session_state.get("csr_content_built"))
    st.markdown(
        f'<div class="pip-csr-hero">'
        f"<h3>{_esc(study_label or 'Clinical Study Report')}</h3>"
        '<div class="pip-hero-s">Two-step workflow: <b>Build content</b> (Protocol · TLF · SAP · '
        "abbreviations), then <b>Build CSR</b> into the fixed ICH E3 Word template — same assembly "
        "path used for the Oct/Nov 2026 reference CSR builds (automatic TLF routing by default).</div>"
        f'<div class="pip-csr-steps">'
        f'<div class="pip-csr-step"><div class="n">STEP 1</div><div class="t">Build content</div>'
        f'<div class="d">§1/§2 LLM · TLF summaries · SAP lifts · §4 abbreviations</div></div>'
        f'<div class="pip-csr-step"><div class="n">STEP 2</div><div class="t">Preview &amp; edit</div>'
        f'<div class="d">Protocol dropdown · table review · manual fields</div></div>'
        f'<div class="pip-csr-step"><div class="n">STEP 3</div><div class="t">Build CSR</div>'
        f'<div class="d">Word (.docx) + background PDF</div></div>'
        f'<div class="pip-csr-step"><div class="n">STEP 4</div><div class="t">Download &amp; verify</div>'
        f'<div class="d">.docx to Downloads · optional PDF · section validation</div></div>'
        f"</div></div>",
        unsafe_allow_html=True,
    )
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Package documents", len(all_docs))
    m2.metric("TLF tables ready", n_tlf)
    m3.metric("Content built", "Yes" if built else "Run Step 1")
    m4.metric("CSR exported", "Yes" if st.session_state.get("csr_export", {}).get("docx") else "After Step 3")
    ref_bytes, ref_name = _reference_csr_pdf()
    if ref_bytes:
        with st.expander("Reference CSR — layout benchmark", expanded=False):
            st.caption(
                f"Compare structure and table placement against **{_esc(ref_name)}** after export.")
            st.download_button(
                "⬇ Reference CSR (PDF)", ref_bytes, ref_name, "application/pdf",
                key="dl_reference_csr_pdf", use_container_width=True)


def _multi_csr_build_plan_panel(pkg_docs: list) -> None:
    """Show how many CSRs will be built and protocol ↔ SAP ↔ TLF pairing."""
    import study_package_gate as _spg
    combined = st.session_state.get("csr_raw_protocol_bytes")
    if not combined:
        _pd = next((d for d in (pkg_docs or []) if d.get("kind") == "protocol"), None)
        combined = getattr(_pd.get("result"), "pdf_bytes", None) if _pd else None
    if not combined:
        return
    try:
        plans = _spg.plan_csr_builds_from_docs(pkg_docs, combined_protocol_bytes=combined)
        if len(plans) < 2:
            ident = _spg.identify_multi_csr_build(combined)
            if not ident.get("multi_csr_required"):
                return
            plans = _spg.plan_csr_builds(combined)
    except Exception:
        plans = st.session_state.get("csr_build_plans") or []
    if len(plans) < 2:
        return
    st.info(
        f"**{len(plans)} CSRs will be generated** — one per protocol version in this package. "
        "Each CSR uses its own protocol slice with the **paired SAP and TLF** identified below. "
        "**ALL_TABLE_PAGES (structural TLF)** = table-grid pages in each protocol window (existing build path). "
        "**RESULTS_TLF** = subset classified as clinical/supplementary results (see Table intelligence below).",
        icon="ℹ️",
    )
    rows = [
        {
            "CSR": f"{p.get('index', i) + 1}",
            "Protocol": p.get("label") or f"Protocol {i + 1}",
            "Pairing": p.get("pairing_notes") or p.get("csr_role") or "",
        }
        for i, p in enumerate(plans)
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.session_state["csr_build_plans"] = [
        {k: v for k, v in p.items() if k not in ("protocol_bytes", "sap_bytes", "tlf_bytes")}
        for p in plans
    ]


def _csr_export(page, tlf_items, sap_951=None, sap_doc=None, sap_url="", abbr_rows=None,
                synopsis=None, sec5="", sec6="", objectives=None, soa=None,
                sec912="", sec981="", centres=None, sec945="", sec5_subs=None,
                sec6_subs=None, personnel=None, signatures=None, composition=None,
                comp_version=None, figures=None, section95_model=None) -> None:
    """Fill the CSR Word template with the built sections and offer .docx / .pdf.

    `composition` is the reviewer's finalized {section -> [CSRItem]} table map from the Table
    Review panel (or None to use the automatic routing). `comp_version` stamps the build so a
    later change to the composition can flag the exported CSR as outdated (#48)."""
    st.write("")
    st.markdown('<div class="pip-sec">2 · Build CSR document</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="pip-note">Uses the <b>mature Word export</b> (ICH E3 template, early TLF '
        "placement, automatic routing by default). <b>Section logic</b> keeps all post–Nov 9 fixes "
        "(§9.3 criteria, §11 routing, §9.8.1, integrity passes in <code>csr_export</code>) — "
        "only the Composer <i>workflow</i> matches the older reference build style.",
        unsafe_allow_html=True,
    )
    import csr_rulebook_build as _rb_status
    with st.expander("Study conduct metadata (optional — never invented)", expanded=False):
        st.caption(
            "Ethics dates, actual FPFV/LPLV, legal sponsor, registry IDs and signatories are not "
            "in the protocol. Type only facts you have. Empty fields stay [DATA REQUIRED]. "
            "These values fill §5.1/§5.4, the ethics table, title page dates and synopsis §2."
        )
        _conduct = dict(st.session_state.get("csr_conduct_metadata") or {})
        for _key, _label in _rb_status.CONDUCT_FIELDS:
            _conduct[_key] = st.text_input(
                _label, value=_conduct.get(_key, ""), key=f"csr_conduct_{_key}",
            )
        if st.button("Save conduct metadata", key="save_csr_conduct"):
            st.session_state["csr_conduct_metadata"] = {
                k: v.strip() for k, v in _conduct.items() if (v or "").strip()
            }
            st.success("Saved. Empty fields were not filled with assumed values.")

    import csr_manual_fill as _mf_export
    _manual_fill = _mf_export.saved_texts(st.session_state)
    _pkg_docs = _docs()
    with st.expander("Advanced — multi-protocol · table intelligence · composite", expanded=False):
        _composite_document_workspace()
        _multi_csr_build_plan_panel(_pkg_docs)
        _tlf_intelligence_workspace(_pkg_docs)
    _proto_doc = next((d for d in _pkg_docs if d.get("kind") == "protocol"), None)
    _has_proto_pdf = bool(_proto_doc and getattr(_proto_doc.get("result"), "pdf_bytes", None))
    can_export = _has_proto_pdf

    # P0 STUDY PACKAGE INTEGRITY GATE — a HARD prerequisite: a foreign-study SAP/TLF (cross-study
    # contamination) must never reach CSR generation. Deterministic identity check (no LLM, fast).
    pkg_ok, pkg_reason = _study_package_integrity_panel()
    import os as _os
    _enforce_pkg = _os.environ.get("CSR_ENFORCE_STUDY_PACKAGE", "0").strip().lower() in (
        "1", "true", "yes", "on")
    if can_export and not pkg_ok:
        if _enforce_pkg:
            can_export = False                     # hard block (gate enforced)
        else:
            st.warning("🔐 Study Package Integrity: " + (pkg_reason or "package is not VALID")
                       + "  —  generation is **not blocked** (advisory). Set "
                       "`CSR_ENFORCE_STUDY_PACKAGE=1` to restore the hard block.")

    _content_ready = _has_proto_pdf or bool(_manual_fill)
    _step1_done = bool(st.session_state.get("csr_content_built"))
    _n_tlf_ready = len(tlf_items or [])
    if _content_ready and not _step1_done:
        st.warning(
            "Run **Step 1 — Build — Protocol · TLF · SAP · Abbreviations** before **Build CSR**. "
            "Without it, §9.3.1 inclusion, TLF tables, and SAP sections stay empty.",
            icon="⚠️",
        )
    elif _step1_done and _n_tlf_ready == 0:
        st.warning(
            "No TLF tables in session — re-run Step 1 with your **Tables_and_figures** PDF in Intake.",
            icon="⚠️",
        )
    st.checkbox(
        "Use Table Review selections (advanced)",
        value=st.session_state.get("csr_use_composition", False),
        key="csr_use_composition",
        help="Off (default): automatic TLF placement like the Nov 9 reference build. "
             "On: Table Review overrides routing. Section text/placement rules in csr_export "
             "are unchanged either way.",
    )
    _default_pdf = _os.environ.get("CSR_EXPORT_PDF", "0").strip().lower() in (
        "1", "true", "yes", "on",
    )
    if "csr_export_pdf_during_word" not in st.session_state:
        st.session_state["csr_export_pdf_during_word"] = _default_pdf
    st.checkbox(
        "Export PDF during Word build (slower)",
        key="csr_export_pdf_during_word",
        help="Off (recommended): save .docx only — PDF can be rendered on demand below. "
             "On: Word exports PDF inside fill_template (adds tens of minutes on large CSRs).",
    )
    _confs = st.session_state.get("pkg_confirmations", [])
    _can_build = can_export and _content_ready and _step1_done and _n_tlf_ready > 0

    import csr_composer_export as _cref
    import csr_ui_jobs as _cjobs_export

    def _apply_csr_export_payload(payload: dict | None) -> None:
        if not payload:
            return
        st.session_state["csr_export"] = payload["csr_export"]
        if payload.get("csr_section_validation"):
            st.session_state["csr_section_validation"] = payload["csr_section_validation"]
        if payload.get("csr_section_validation_md"):
            st.session_state["csr_section_validation_md"] = payload["csr_section_validation_md"]
        if payload.get("csr_multi_exports"):
            st.session_state["csr_multi_exports"] = payload["csr_multi_exports"]
        if payload.get("csr_build_plans"):
            st.session_state["csr_build_plans"] = payload["csr_build_plans"]
        if payload.get("build_timing"):
            st.session_state["csr_export_timing"] = payload["build_timing"]
        if payload.get("build_timing_md"):
            st.session_state["csr_export_timing_md"] = payload["build_timing_md"]
        if payload.get("e2e_manifest"):
            st.session_state["csr_e2e_manifest"] = payload["e2e_manifest"]
        if payload.get("phase37_build_dir"):
            st.session_state["csr_phase37_build_dir"] = payload["phase37_build_dir"]
        if payload.get("tlf_placement_audit"):
            st.session_state["csr_tlf_placement_audit"] = payload["tlf_placement_audit"]
        if payload.get("tlf_placement_audit_md"):
            st.session_state["csr_tlf_placement_audit_md"] = payload["tlf_placement_audit_md"]
        _dp = payload.get("download_path") or ""
        _ex_p = payload.get("csr_export") or {}
        if _ex_p.get("partial"):
            st.warning(
                f"Word crashed during the export ({_ex_p.get('export_error', '')}). The document saved at "
                f"stage **{_ex_p.get('partial_stage', '')}** was kept"
                + (f" → **{_dp}**" if _dp else "")
                + ". Update the TOC in Word. For the full document WITHOUT rebuilding, run "
                "`python csr_tool/reexport_last_build.py` (re-runs only the Word step from the saved inputs).",
                icon="⚠️")
        elif _dp:
            st.success(f"CSR saved to **{_dp}**", icon="✅")
        elif payload.get("csr_export", {}).get("docx"):
            st.success("CSR build complete — download below.", icon="✅")

    def _csr_document_build_worker(log, progress):
        pr = st.session_state.get("pip_result")
        slug = _protocol_slug(pr) if pr is not None else "CSR"
        return _cref.run_csr_word_export(
            st.session_state,
            slug=slug,
            page=page,
            pkg_docs=_pkg_docs,
            tlf_items=tlf_items,
            figures=figures,
            synopsis=synopsis,
            objectives=objectives,
            soa=soa,
            sap_doc=sap_doc,
            sap_951=sap_951,
            sap_url=sap_url,
            sec5=sec5,
            sec6=sec6,
            sec912=sec912,
            sec981=sec981,
            centres=centres,
            sec945=sec945,
            sec5_subs=sec5_subs,
            sec6_subs=sec6_subs,
            personnel=personnel,
            signatures=signatures,
            composition=composition,
            comp_version=comp_version,
            section95_model=section95_model,
            abbr_rows=abbr_rows,
            manual_fill=_manual_fill,
            package_confirmations=_confs,
            use_composition=bool(st.session_state.get("csr_use_composition", False)),
            log=log,
            progress=progress,
        )

    _ejid = st.session_state.get("csr_export_job_id")
    _ejob = _cjobs_export.poll_job(_ejid)
    if _ejob:
        if _ejob.status == "done":
            _apply_csr_export_payload(_ejob.result if isinstance(_ejob.result, dict) else None)
            _cjobs_export.clear_job(_ejid)
            st.session_state.pop("csr_export_job_id", None)
        elif _ejob.status == "error":
            st.error("CSR Word export failed:\n" + (_ejob.error or "")[:2500])
            st.session_state.pop("csr_export_job_id", None)
            _cjobs_export.clear_job(_ejid)
        elif _ejob.status == "running":
            if hasattr(st, "fragment"):
                @st.fragment(run_every=2)
                def _csr_export_job_poll():
                    _cjobs_export.poll_job(_ejid)
                    _cjobs_export.render_progress_panel(_cjobs_export.get_job(_ejid), key="csr_export_job")
                    st.caption(
                        "Build runs on the server — you can switch tabs or lock the screen; "
                        "re-open **CSR Composer** to watch progress. Avoid Windows **Sleep**.")
                _csr_export_job_poll()
            else:
                _cjobs_export.render_progress_panel(_ejob, key="csr_export_job")

    _export_running = bool(_ejid and _ejob and _ejob.status == "running")
    _have_export = bool((st.session_state.get("csr_export") or {}).get("docx"))
    _build_csr_label = "Rebuild CSR" if _have_export and not _export_running else "Build CSR"
    if _have_export and not _export_running:
        st.caption("A CSR export is already in this session — downloads are in **§4** below. "
                   "Use **Rebuild CSR** only when Step 1 content or TLF routing changed.")
    if st.button(_build_csr_label, type="primary",
                 disabled=not _can_build or _export_running,
                 help=(None if _can_build and not _export_running else (
                     "A CSR export is already running in the background."
                     if _export_running else (
                     "Complete Step 1 (content build) and upload protocol + TLF in Intake."
                     if not _step1_done or not _content_ready else (
                         "Add TLF in Intake" if _n_tlf_ready == 0 else (pkg_reason or "Cannot export."))))))\
            and (pkg_ok or not _enforce_pkg):
        if st.session_state.get("csr_bg_build", True):
            import app_security as _aps_job
            st.session_state["csr_export_job_id"] = _cjobs_export.start_job(
                "CSR Word export", _csr_document_build_worker, owner=_aps_job.current_user_id())
            st.rerun()
        else:
            with st.spinner("Building CSR — Word template (sections → TLF → figures)…"):
                try:
                    _payload = _csr_document_build_worker(lambda _m: None, lambda _f, _t: None)
                    _apply_csr_export_payload(_payload)
                except (csr_export.StudyPackageBlocked, csr_export.StudyPackageRequired) as e:
                    st.error(f"⛔ {e}", icon="⛔")
                except Exception as e:
                    st.error(f"CSR build failed — {type(e).__name__}: {e}")

    # ---- Experimental: the Zuality rulebook engine (requires OIDC + a production LLM; without
    #      them it emits only its template fallbacks, so it is NOT the default build path). ----
    with st.expander("Rulebook engine (experimental — needs OIDC + production LLM)", expanded=False):
        st.caption(
            "ingest → split → segment → resolve → compose → render → QC. Without an operational "
            "OIDC session and a reachable production LLM this produces an unpopulated skeleton."
        )
        if st.button("Build CSR with Rulebook engine", key="build_rulebook_csr_btn",
                     disabled=not (can_export and _content_ready)) and (pkg_ok or not _enforce_pkg):
            import tempfile
            import csr_rulebook_build as _rb
            pr = st.session_state.get("pip_result")
            slug = _protocol_slug(pr) if pr is not None else "CSR"
            with st.spinner("Rulebook engine: ingest → resolve → compose → QC…"):
                try:
                    outdir = tempfile.mkdtemp()
                    sap_doc_up = next((d for d in _pkg_docs if d.get("kind") == "sap"), None)
                    tlf_up = [
                        {"bytes": getattr(d.get("result"), "pdf_bytes", None),
                         "name": d.get("name", "tlf.pdf")}
                        for d in _pkg_docs if d.get("kind") == "tlf"
                    ]
                    res = _rb.build_rulebook_csr(
                        protocol_bytes=getattr(_proto_doc.get("result"), "pdf_bytes", None)
                        if _proto_doc else None,
                        protocol_name=(_proto_doc or {}).get("name", "protocol.pdf"),
                        tlf_docs=tlf_up,
                        sap_bytes=(getattr(sap_doc_up.get("result"), "pdf_bytes", None)
                                   if sap_doc_up else None),
                        sap_name=(sap_doc_up or {}).get("name", "sap.pdf"),
                        out_dir=outdir,
                        name=f"{slug}_CSR",
                        manual_fill=_manual_fill,
                        metadata=st.session_state.get("csr_conduct_metadata") or {},
                    )
                    doc_bytes = open(res["docx"], "rb").read() if res.get("docx") else None
                    pdf_bytes = open(res["pdf"], "rb").read() if res.get("pdf") else None
                    st.session_state["csr_export"] = {
                        "docx": doc_bytes, "pdf": pdf_bytes,
                        "placed": [
                            f"rulebook {res.get('engine')}",
                            f"PROTOCOL {res.get('protocol_blocks')} blocks",
                            f"SAP {res.get('sap_blocks')} blocks",
                            f"TLF {res.get('tlf_blocks')} blocks",
                        ],
                        "missing": [],
                        "slug": slug,
                        "build_tag": __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M%S"),
                        "comp_version": comp_version,
                        "rulebook": res,
                    }
                    st.session_state["csr_content_built"] = True
                except (csr_export.StudyPackageBlocked, csr_export.StudyPackageRequired) as e:
                    st.error(f"⛔ {e}", icon="⛔")
                except Exception as e:
                    st.error(f"Rulebook build failed — {type(e).__name__}: {e}")

    _tlf_aud = st.session_state.get("csr_tlf_placement_audit")
    if _tlf_aud:
        with st.expander("TLF placement audit (P0)", expanded=_tlf_aud.get("status") != "PASS"):
            if _tlf_aud.get("status") == "FAIL":
                st.error(
                    f"**{_tlf_aud.get('n_inserted', 0)}** Word inserts from "
                    f"**{_tlf_aud.get('n_collected', 0)}** collected tables — review before submission.",
                    icon="⛔",
                )
            elif _tlf_aud.get("status") == "WARN":
                st.warning(
                    f"Partial TLF placement: **{_tlf_aud.get('n_inserted', 0)}** / "
                    f"**{_tlf_aud.get('n_collected', 0)}** inserts.",
                    icon="⚠️",
                )
            else:
                st.success(
                    f"TLF placement OK — **{_tlf_aud.get('n_inserted', 0)}** Word inserts "
                    f"from **{_tlf_aud.get('n_collected', 0)}** collected.",
                    icon="✅",
                )
            for _iss in _tlf_aud.get("issues") or []:
                st.caption(f"• {_iss}")
            _tmd = st.session_state.get("csr_tlf_placement_audit_md")
            if _tmd:
                st.markdown(_tmd)

    st.markdown('<div class="pip-sec">4 · Download &amp; verify</div>', unsafe_allow_html=True)
    ex = st.session_state.get("csr_export")
    _ejid_dl = st.session_state.get("csr_export_job_id")
    if _ejid_dl and not (ex or {}).get("docx"):
        st.info(
            "Step 3 still running — Word assembly can take **15–40 minutes**. "
            "Progress updates in the live log above; when it finishes, downloads appear here.",
            icon="ℹ️",
        )
    elif not (ex or {}).get("docx"):
        st.caption("After **Step 3 — Build CSR** completes, download Word/PDF here and open "
                   "**Build CSR timing** / **Section validation** expanders below.")
    if ex and ex.get("docx"):
        slug = ex.get("slug", "CSR")
        # Unique per-build download name so multiple CSRs saved locally are easy to tell apart
        # (e.g. "Deucrictibant_CSR_20261111_143052.docx"). Falls back to the slug-only name.
        _btag = ex.get("build_tag", "")
        _csr_base = f"{slug}_CSR_{_btag}" if _btag else f"{slug}_CSR"
        # (#48) the composition changed since this CSR was built -> flag it as outdated.
        if comp_version is not None and ex.get("comp_version") not in (None, comp_version):
            st.warning("⚠ **CSR needs regeneration** — your table composition has changed "
                       "since the last CSR build. Rebuild to reflect the current selection.",
                       icon="⚠️")
        c1, c2 = st.columns(2)
        c1.download_button(
            "⬇ CSR — Word (.docx)", ex["docx"], f"{_csr_base}.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            type="primary", use_container_width=True)
        if ex.get("pdf"):
            c2.download_button("⬇ CSR — PDF", ex["pdf"], f"{_csr_base}.pdf",
                               "application/pdf", use_container_width=True)
        elif ex.get("docx_path"):
            # The PDF renders in the BACKGROUND (parallel to this view). Poll the job every ~2s and
            # surface the download the moment it is ready; offer a manual fallback if it failed.
            def _pdf_ready_into_session(path):
                try:
                    ex["pdf"] = open(path, "rb").read()
                    st.session_state["csr_export"] = ex
                    return True
                except Exception:
                    return False

            def _pdf_poll_body(container):
                job = ex.get("pdf_job")
                status = csr_export.pdf_job_status(job) if job else {"status": "unknown"}
                if status.get("status") == "done" and status.get("pdf_path"):
                    if _pdf_ready_into_session(status["pdf_path"]):
                        st.rerun()  # full rerun -> the normal PDF button renders, polling stops
                    else:
                        container.caption("PDF rendered; reopen to download.")
                elif status.get("status") == "error" or status.get("status") == "unknown":
                    if container.button("⬇ Generate PDF", use_container_width=True, key="csr_make_pdf"):
                        with st.spinner("Rendering PDF from the .docx…"):
                            _pp = None
                            try:
                                _pp = csr_export.export_pdf_from_docx(ex["docx_path"])
                            except Exception:
                                _pp = None
                        if _pp and _pdf_ready_into_session(_pp):
                            st.rerun()
                        else:
                            container.warning("PDF render failed — the .docx is available above.")
                else:
                    container.caption("⏳ Rendering PDF in the background — the .docx is ready above.")

            # Auto-refreshing fragment when available (polls without a click); else a manual refresh.
            if hasattr(st, "fragment"):
                @st.fragment(run_every=2)
                def _pdf_poll_fragment():
                    _pdf_poll_body(c2)
                _pdf_poll_fragment()
            else:
                _pdf_poll_body(c2)
                c2.button("↻ Refresh PDF status", key="csr_pdf_refresh",
                          on_click=lambda: None, use_container_width=True)
        if _btag:
            st.caption(f"Saved as **{_csr_base}** — each build gets a unique name so multiple "
                       "CSRs on your machine stay distinct.")
        if ex.get("placed"):
            st.caption("Placed into the template: " + " · ".join(ex["placed"]))
        if ex.get("missing"):
            st.caption("⚠ Heading not found (left unchanged): " + " · ".join(ex["missing"]))
        import csr_build_timing as _cbt_ui
        _ct_raw = st.session_state.get("csr_content_timing")
        _et_raw = st.session_state.get("csr_export_timing")
        if _ct_raw or _et_raw:
            with st.expander("Build timing (Step 1 LLM vs Word export)", expanded=True):
                st.markdown(
                    _cbt_ui.composer_e2e_timing_md(_ct_raw, _et_raw))
        _etm = st.session_state.get("csr_export_timing_md")
        if _etm:
            with st.expander("Word export stages (detail)", expanded=False):
                st.markdown(_etm)
        _ctm = st.session_state.get("csr_content_timing_md")
        if _ctm:
            with st.expander("Step 1 content stages (detail)", expanded=False):
                st.markdown(_ctm)
        _vmd = st.session_state.get("csr_section_validation_md")
        if _vmd:
            with st.expander("Section-by-section validation (nested §1–§14)", expanded=False):
                st.caption("Population status from the content build and TLF routing — not clinical sign-off.")
                st.download_button(
                    "⬇ Validation report (.md)", _vmd.encode("utf-8"),
                    f"{slug}_section_validation.md", "text/markdown",
                    key="dl_section_validation",
                )
                _vsum = (st.session_state.get("csr_section_validation") or {}).get("summary") or {}
                if _vsum.get("status_counts"):
                    st.json(_vsum["status_counts"])
        mex = st.session_state.get("csr_multi_exports")
        if mex and len(mex) >= 2:
            st.markdown("---")
            st.markdown("#### 📥 Multi-Protocol CSR Documents")
            st.caption(
                "One CSR per protocol version/amendment; TLF = all table-bearing pages paired to "
                "that protocol window (see pairing notes)."
            )
            for _vkey, _mitem in mex.items():
                st.markdown(f"**{_mitem['label']}**")
                if _mitem.get("pairing_notes"):
                    st.caption(_mitem["pairing_notes"])
                mc1, mc2 = st.columns(2)
                if _mitem.get("docx"):
                    _m_base = f"{_mitem['slug']}_CSR_{_btag}" if _btag else f"{_mitem['slug']}_CSR"
                    mc1.download_button(
                        f"⬇ CSR — {_mitem['label']} (Word .docx)",
                        _mitem["docx"],
                        f"{_m_base}.docx",
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        type="primary",
                        key=f"dl_docx_{_vkey}",
                        use_container_width=True,
                    )
                if _mitem.get("pdf"):
                    _m_base = f"{_mitem['slug']}_CSR_{_btag}" if _btag else f"{_mitem['slug']}_CSR"
                    mc2.download_button(
                        f"⬇ CSR — {_mitem['label']} (PDF)",
                        _mitem["pdf"],
                        f"{_m_base}.pdf",
                        "application/pdf",
                        key=f"dl_pdf_{_vkey}",
                        use_container_width=True,
                    )
        rb = ex.get("rulebook") or {}
        if rb:
            qc = (rb.get("qc") or {}).get("summary") or {}
            if rb.get("automatic_qc_approval"):
                st.success(
                    f"Automatic QC approval: **{rb.get('qc_status')}**. "
                    f"QC1-5 findings: {sum(int(qc.get(k, 0) or 0) for k in ('QC1','QC2','QC3','QC4','QC5'))}. "
                    f"Open gaps (QC6): {qc.get('QC6', 0)}. "
                    "POPULATED is still **false** — an authenticated reviewer must accept this exact content version.",
                    icon="✅",
                )
            else:
                st.warning(
                    f"Automatic QC approval did not pass ({rb.get('qc_status')}). "
                    f"{rb.get('reason', '')} POPULATED is **false**.",
                    icon="⚠️",
                )
            st.caption(
                f"Engine {rb.get('engine')} · study {rb.get('study_id') or 'unspecified'} · "
                f"worked-example pack: {rb.get('used_worked_example')} · "
                f"structured TLFs: {rb.get('tlf_structured_count', 0)} · "
                f"accepted_for_population: {rb.get('accepted_for_population')}"
            )
            prod = rb.get("production") or {}
            if prod:
                st.caption(
                    f"OIDC: {prod.get('oidc')} · local LLM: {prod.get('local_llm_detail')} · "
                    f"production_ready: {prod.get('production_ready')} · "
                    f"{prod.get('reason')}"
                )


def _csr_title_view(r: ExtractionResult, page, mkey: str, manual: dict) -> None:
    if page.error:
        st.warning(f"**Only the metadata fields could be filled** — {page.error}", icon="⚠️")
    elif page.llm_used and page.filled_count <= 3:
        st.info(
            f"The model read {page.front_matter_chars:,} characters of front matter but "
            "filled few fields. If this protocol states them, they may sit beyond the "
            "front-matter window — tell me and I'll widen it.",
            icon="ℹ️",
        )

    components.html(csr_builder.render_html(page), height=760, scrolling=True)
    _csr_manual_form(r, page, mkey, manual)

    slug = _protocol_slug(r)
    d1, d2 = st.columns(2)
    try:
        d1.download_button(
            "Download CSR title page (PDF)",
            csr_builder.render_pdf(page),
            f"{slug}_CSR_title_page.pdf", "application/pdf",
            type="primary", use_container_width=True,
        )
    except Exception as e:
        d1.caption(f"PDF failed: {e}")
    d2.download_button(
        "Download Markdown",
        csr_builder.render_markdown(page),
        f"{slug}_CSR_title_page.md", "text/markdown",
        use_container_width=True,
    )


def _csr_synopsis_view(r: ExtractionResult, syn, synkey, synmanual) -> None:
    """CSR Section 2 Synopsis: design fields auto-filled from the protocol, results/conduct
    fields entered by the writer -- both populate the CSR synopsis table live."""
    if syn is None:
        st.markdown('<div class="pip-empty">Click “Build protocol CSR pages” to extract the '
                    "Section 2 Synopsis from the protocol.</div>", unsafe_allow_html=True)
        return
    st.markdown(
        '<div class="pip-prov">Section 2 <b>Synopsis</b> — the design fields are read from the '
        "protocol; the results/conduct fields (study dates, number analysed, publication, "
        "final investigators) are not in a protocol and are entered below. Both populate the "
        "synopsis table.</div>", unsafe_allow_html=True)
    st.markdown(
        f'<div class="pip-chips" style="margin-bottom:8px;">'
        f'<span class="pip-chip k">{syn.filled_count}/{len(csr_synopsis.AUTO_FIELDS)} design '
        f'fields from protocol</span>'
        f'<span class="pip-chip">{len(csr_synopsis.MANUAL_FIELDS)} results fields — manual '
        f'entry</span></div>', unsafe_allow_html=True)

    st.markdown(csr_synopsis.synopsis_html_preview(syn), unsafe_allow_html=True)
    _csr_synopsis_form(r, syn, synkey, synmanual)

    slug = _protocol_slug(r)
    st.download_button(
        "Download Synopsis (Markdown)", csr_synopsis.synopsis_markdown(syn),
        f"{slug}_CSR_synopsis.md", "text/markdown", use_container_width=True)


def _csr_synopsis_form(r: ExtractionResult, syn, synkey, synmanual) -> None:
    """Manual entry for the results/conduct fields, plus a folded correction pane for the
    protocol-read design fields. A typed value wins; clearing a box restores the extraction."""
    st.markdown(
        '<div class="pip-sec" style="margin-top:18px;">Complete from external sources '
        "(study results / conduct)</div>", unsafe_allow_html=True)
    st.caption(
        "Before export you can also save "
        "**phase38_1/csr_synopsis_overrides.json** (or set env "
        "**CSR_SYNOPSIS_OVERRIDES**) — see "
        "**csr_synopsis_overrides.example.json**."
    )
    with st.form(f"csr_syn_form_{r.document_id}"):
        edits: dict[str, str] = {}
        for key in csr_synopsis.MANUAL_FIELDS:
            label = csr_synopsis.SYNOPSIS_FIELDS[key]
            hint = csr_synopsis.EXTERNAL_HINTS.get(key, "Not stated in the protocol")
            cur = synmanual.get(key, "")
            if key in csr_synopsis.MULTILINE:
                edits[key] = st.text_area(label, value=cur, help=hint, height=70,
                                          key=f"synin_{r.document_id}_{key}")
            else:
                edits[key] = st.text_input(label, value=cur, help=hint, placeholder=hint,
                                           key=f"synin_{r.document_id}_{key}")

        st.markdown("**§2 Table 2 (before build)** — replaces *[to be entered]* placeholders")
        for t2key in csr_synopsis.TABLE2_BUILD_OVERRIDE_KEYS:
            hint = csr_synopsis.TABLE2_BUILD_HINTS.get(t2key, "")
            box_key = f"table2_{t2key}"
            cur_t2 = synmanual.get(box_key, syn.build_overrides.get(t2key, ""))
            if t2key in ("conclusion", "efficacy", "safety", "results_line"):
                edits[box_key] = st.text_area(
                    t2key.replace("_", " ").title(),
                    value=cur_t2,
                    help=hint,
                    height=70 if t2key != "report_date" else 50,
                    key=f"synin_t2_{r.document_id}_{t2key}",
                )
            else:
                edits[box_key] = st.text_input(
                    t2key.replace("_", " ").title(),
                    value=cur_t2,
                    help=hint,
                    key=f"synin_t2_{r.document_id}_{t2key}",
                )

        with st.expander("Review / correct values read from the protocol", expanded=False):
            st.caption("Extracted from the protocol — edit to correct, clear a box to restore "
                       "the protocol's own wording.")
            for key in csr_synopsis.AUTO_FIELDS:
                label = csr_synopsis.SYNOPSIS_FIELDS[key]
                ex = syn.extracted.get(key)
                ph = (ex.value[:400] if ex else "")
                shown = synmanual.get(key, "")
                if key in csr_synopsis.MULTILINE:
                    edits[key] = st.text_area(label, value=shown, placeholder=ph, height=70,
                                              key=f"synin_{r.document_id}_{key}")
                else:
                    edits[key] = st.text_input(label, value=shown, placeholder=ph,
                                               key=f"synin_{r.document_id}_{key}")

        c1, c2 = st.columns(2)
        apply_it = c1.form_submit_button("Apply to synopsis", type="primary",
                                         use_container_width=True)
        clear_it = c2.form_submit_button("Clear manual entries", use_container_width=True)

    if apply_it:
        st.session_state[synkey] = {
            k: v for k, v in edits.items() if (v or "").strip()
        }
        st.rerun()
    if clear_it:
        st.session_state[synkey] = {}
        st.rerun()


def _csr_population_view(r: ExtractionResult, page) -> None:
    """CSR Section 9.3, populated verbatim from the protocol's own criteria."""
    st.markdown(
        '<div class="pip-prov">Section 9.3 <b>Selection of study population</b>, lifted '
        "verbatim from the protocol's inclusion and exclusion criteria sections.</div>",
        unsafe_allow_html=True,
    )
    ok = page.inclusion.filled and page.exclusion.filled
    st.markdown(
        f'<div class="pip-chips" style="margin-bottom:8px;">'
        f'<span class="pip-chip {"k" if page.inclusion.filled else ""}">Inclusion '
        f'{"✓ from protocol" if page.inclusion.filled else "not found"}</span>'
        f'<span class="pip-chip {"k" if page.exclusion.filled else ""}">Exclusion '
        f'{"✓ from protocol" if page.exclusion.filled else "not found"}</span></div>',
        unsafe_allow_html=True,
    )

    if not ok:
        st.warning(
            "One or both criteria sections were not found under a recognised heading in "
            "this protocol.",
            icon="⚠️",
        )
        if not page.inclusion.filled:
            _csr_write_box("9.3.1", "Inclusion Criteria", populated=False, suffix="pop")
        if not page.exclusion.filled:
            _csr_write_box("9.3.2", "Exclusion Criteria", populated=False, suffix="pop")

    components.html(csr_builder.render_population_html(page), height=620, scrolling=True)

    slug = _protocol_slug(r)
    d1, d2 = st.columns(2)
    try:
        d1.download_button(
            "Download Study Population (PDF)",
            csr_builder.render_population_pdf(page),
            f"{slug}_CSR_study_population.pdf", "application/pdf",
            type="primary", use_container_width=True,
        )
    except Exception as e:
        d1.caption(f"PDF failed: {e}")
    d2.download_button(
        "Download Markdown",
        csr_builder.render_population_markdown(page),
        f"{slug}_CSR_study_population.md", "text/markdown",
        use_container_width=True,
    )


def _csr_abbrev_view(all_docs) -> None:
    """CSR §4 List of Abbreviations & Definition of Terms — scanned from EVERY uploaded document,
    built as part of "Build protocol CSR pages" (no separate build button)."""
    st.markdown(
        '<div class="pip-prov">Section 4 <b>List of Abbreviations &amp; Definition of Terms</b> — '
        "scanned from every uploaded document (verbatim where the document defines a term; AI fills "
        "an undefined acronym, marked †). Use the <b>Build Abbreviations (§4)</b> button after all "
        "documents are uploaded to get the complete cross-document list.</div>",
        unsafe_allow_html=True,
    )
    abbr_rows = st.session_state.get("csr_abbr", [])
    if not abbr_rows:
        if not all_docs:
            st.info("Upload documents in Intake first.")
        else:
            st.warning("Not built yet — click “Build Abbreviations (§4)” above.", icon="⚠️")
        return
    n_ai = sum(1 for r in abbr_rows if len(r) > 2 and r[2] == "ai")
    st.caption(f"{len(abbr_rows)} abbreviations / terms — {len(abbr_rows) - n_ai} from the "
               f"documents (verbatim), {n_ai} AI-supplied (marked † — review once).")
    st.markdown(_safe_md(csr_assembly.abbreviations_markdown(abbr_rows)), unsafe_allow_html=True)


# Default sub-headings the template ships for §5 (used only to SEED the editor -- every one is
# removable, and the user can add their own).
_SEC5_SEED = ["Independent Ethics Committee Approval", "Ethical Conduct of the Study",
              "Patient Information and Consent", "Regulatory Approval"]


def _new_sub(title: str = "") -> dict:
    import uuid
    return {"id": uuid.uuid4().hex[:8], "title": title, "body": "", "children": []}


def _drop_sub_keys(node: dict, state_key: str) -> None:
    """Recursively forget a removed node's (and descendants') widget keys."""
    st.session_state.pop(f"{state_key}_{node['id']}_t", None)
    st.session_state.pop(f"{state_key}_{node['id']}_b", None)
    for ch in node.get("children") or []:
        _drop_sub_keys(ch, state_key)


def _render_subs(nodes: list, state_key: str, prefix: str, depth: int) -> None:
    """Render one level of the sub-section TREE. Each node can hold its own children, so the user
    can nest to any depth (5.1 -> 5.1.1 -> 5.1.1.1 ...). Numbering follows position; Add-sub / ✕
    remove act on this node. (Indentation is shown via the number + a left margin -- Streamlit
    forbids deep column nesting, so the recursion renders each level at the top level.)"""
    for i, node in enumerate(list(nodes)):
        num = f"{prefix}.{i + 1}"
        node.setdefault("children", [])
        tkey, bkey = f"{state_key}_{node['id']}_t", f"{state_key}_{node['id']}_b"
        st.session_state.setdefault(tkey, node.get("title", ""))
        st.session_state.setdefault(bkey, node.get("body", ""))
        pad = depth * 22
        c1, c2, c3 = st.columns([8, 1, 1])
        with c1:
            st.markdown(f"<div style='margin-left:{pad}px;color:#2f6fed;font-weight:700;'>"
                        f"{num}</div>", unsafe_allow_html=True)
            st.text_input(f"{num} heading", key=tkey, label_visibility="collapsed",
                          placeholder="Sub-section title…")
            st.text_area(f"{num} content", key=bkey, height=70, label_visibility="collapsed",
                         placeholder="Content (optional)…")
        with c2:
            st.write("")
            if depth < 5 and st.button("➕", key=f"{state_key}_{node['id']}_add",
                                       help="Add a sub-section UNDER this one"):
                node["children"].append(_new_sub())
                st.rerun()
        with c3:
            st.write("")
            if st.button("✕", key=f"{state_key}_{node['id']}_rm",
                         help="Remove this sub-section and everything under it"):
                _drop_sub_keys(node, state_key)
                nodes.pop(i)
                st.rerun()
        node["title"] = st.session_state[tkey]
        node["body"] = st.session_state[bkey]
        if node["children"]:                             # recurse (top-level, not nested columns)
            _render_subs(node["children"], state_key, num, depth + 1)


def _manual_subs_editor(state_key: str, sec_num: str, seed: list | None = None) -> list:
    """A dynamic, NESTABLE add/remove sub-section editor for a manual CSR section. Every node can
    hold its own children to any depth, so the user can create sub-sections under §5, under 5.1,
    under 5.1.1, and so on -- none compulsory. State lives in session_state[state_key] as a tree
    of {id, title, body, children}. Returns the current tree."""
    nodes = st.session_state.get(state_key)
    if nodes is None:                                    # first visit: seed (all removable)
        nodes = [_new_sub(t) for t in (seed or [])]
        st.session_state[state_key] = nodes
    _render_subs(nodes, state_key, sec_num, 0)
    st.write("")
    if st.button(f"➕ Add a top-level §{sec_num} sub-section", key=f"{state_key}_add_root"):
        nodes.append(_new_sub())
        st.rerun()
    return nodes


def _csr_sec5_view() -> None:
    """CSR §5 Ethics and Regulatory Approval — dynamic sub-sections (seeded from the template's
    5.1-5.4, all removable; the user can add more). Fill only what applies."""
    st.markdown(
        '<div class="pip-prov">Section 5 <b>Ethics and Regulatory Approval</b> — add or remove '
        "sub-sections freely (seeded from the template's 5.1–5.4). **Build CSR** keeps the "
        "<b>fixed wording from your CSR Word template</b> (§5.1–5.4 boilerplate and Table I) and "
        "fills only template placeholders ([insert], SPONSOR, EudraCT, Table I cells) from the "
        "protocol. Use these boxes for review/override notes; they do not replace the template "
        "unless you enable a custom §5 export.</div>",
        unsafe_allow_html=True,
    )
    _manual_subs_editor("csr_sec5_subs", "5", seed=_SEC5_SEED)


# The roles the template's §6 "Principal study personnel" table lists (Title column), in order.
# The table repeats Principal Investigator and Sponsor; occurrence numbering keeps them distinct.
_SEC6_PERSONNEL = [
    "Principal Investigator", "Principal Investigator", "Sponsor", "Sponsor",
    "Project Managers", "Project Leaders", "Clinical Research Associate(s)",
    "Medical Adviser", "Laboratory investigator", "Data Management",
]


def _csr_sec6_view() -> None:
    """CSR §6 Investigators and Study Administrative Structure — the template's "Principal study
    personnel" table (Name and affiliation per role) is filled in here, plus optional narrative
    sub-sections the user can add/remove."""
    st.markdown(
        '<div class="pip-prov">Section 6 <b>Investigators and Study Administrative Structure</b> — '
        "fill the <b>Principal study personnel</b> table below (Name and affiliation per role), and "
        "add any narrative sub-sections you need. Sponsor rows default to the captured sponsor "
        "name; blanks are left empty.</div>",
        unsafe_allow_html=True,
    )
    st.markdown("**Table II — Principal study personnel**")
    counts: dict = {}
    for role in _SEC6_PERSONNEL:
        counts[role] = counts.get(role, 0) + 1
        key = csr_export.personnel_key(role, counts[role])
        label = role if _SEC6_PERSONNEL.count(role) == 1 else f"{role}  ({counts[role]})"
        skey = f"csr_pers_{key}"
        st.text_input(label, value=st.session_state.get(skey, ""), key=f"{skey}_in",
                      placeholder="Name and affiliation…")
    if st.button("Save personnel", key="save_personnel"):
        c2: dict = {}
        for role in _SEC6_PERSONNEL:
            c2[role] = c2.get(role, 0) + 1
            skey = f"csr_pers_{csr_export.personnel_key(role, c2[role])}"
            st.session_state[skey] = st.session_state.get(f"{skey}_in", "")
        st.success("Saved — the personnel table will be filled in the CSR document.")
    st.divider()
    st.markdown("**Additional §6 sub-sections** (optional)")
    _manual_subs_editor("csr_sec6_subs", "6", seed=[])


def _sec6_personnel() -> dict:
    """The saved §6 personnel-table values, keyed for the export (role + occurrence). Includes the
    fixed UI rows AND any extra roles the protocol extraction stored (e.g. a named statistician /
    deputy PI) so nothing extracted is dropped before export; _fill_personnel_table fills only the
    rows the template actually has, so keys without a matching row are harmless."""
    out: dict = {}
    # every value the extraction / UI stored under csr_pers_* (skip the _in text-input mirrors)
    for skey, val in list(st.session_state.items()):
        if not isinstance(skey, str) or not skey.startswith("csr_pers_") or skey.endswith("_in"):
            continue
        if isinstance(val, str) and val.strip():
            out[skey[len("csr_pers_"):]] = val
    # AUTO-EXTRACT from the protocol so Table II populates without manual entry — a user-typed value
    # (already in `out`) always wins; the extraction only fills rows the writer left blank. Keys are
    # already in personnel_key() form (role#occurrence), matching the template rows.
    try:
        import csr_sections_56 as _s6
        _proto = _primary_result()
        if _proto is not None:
            for k, v in (_s6.extract_section6_personnel_from_protocol(_proto) or {}).items():
                if v and str(v).strip():
                    out.setdefault(k, str(v).strip())
    except Exception as _csr_exc:
        swallow(_csr_exc, "pdf_extractor_ui")
    # ensure the fixed table rows are present (even if blank) so their status is explicit
    counts: dict = {}
    for role in _SEC6_PERSONNEL:
        counts[role] = counts.get(role, 0) + 1
        key = csr_export.personnel_key(role, counts[role])
        out.setdefault(key, st.session_state.get(f"csr_pers_{key}", ""))
    return out


def _csr_freetext_view(num: str, title: str, state_key: str, placeholder: str) -> None:
    """A manual-entry CSR section (e.g. §5 Ethics, §6 Investigators) edited inline under the
    Protocol dropdown. Sponsor-supplied text saved to session state and inserted on export."""
    st.markdown(
        f'<div class="pip-prov">Section {num} <b>{_esc(title)}</b> — sponsor-supplied text '
        "(manual entry). It is inserted under the matching heading when you build the CSR "
        "document.</div>",
        unsafe_allow_html=True,
    )
    txt = st.text_area(f"{num}  {title}", value=st.session_state.get(state_key, ""),
                       height=220, key=f"{state_key}_in", placeholder=placeholder)
    if st.button(f"Save §{num}", use_container_width=True, key=f"save_{state_key}"):
        st.session_state[state_key] = txt
        import csr_manual_fill as _mf
        _mf.set_text(st.session_state, num, txt)
        st.success(f"Saved — this will populate §{num} in the CSR document.")


def _csr_write_form(sid: str, title: str, existing: str, suffix: str) -> None:
    """One save/clear form for a heading. Does not set POPULATED."""
    import csr_manual_fill as _mf
    widget = f"csr_mf_{sid}_{suffix}"
    st.text_area(
        f"§{sid}  {title}",
        value=existing,
        height=140,
        key=widget,
        placeholder="Type the text for this heading…",
    )
    c1, c2 = st.columns(2)
    if c1.button(f"Save §{sid}", key=f"save_mf_{sid}_{suffix}", use_container_width=True):
        _mf.set_text(st.session_state, sid, st.session_state.get(widget, ""))
        st.success(
            f"Saved §{sid}. Writer-supplied draft text only — the report is not approved "
            "and is not marked populated."
        )
        st.rerun()
    if c2.button(f"Clear §{sid}", key=f"clr_mf_{sid}_{suffix}", use_container_width=True):
        _mf.set_text(st.session_state, sid, "")
        st.rerun()


def _csr_write_box(sid: str, title: str, *, populated: bool, suffix: str = "view") -> None:
    """Offer a write box when a heading has no extracted content."""
    import csr_manual_fill as _mf
    existing = _mf.get_text(st.session_state, sid)
    if populated and not existing:
        with st.expander(f"Write §{sid} yourself", expanded=False):
            st.caption(
                "Optional override. Saving this does not approve the report or mark it populated."
            )
            _csr_write_form(sid, title, existing, suffix)
        return
    if populated and existing:
        with st.expander(f"§{sid} has writer-supplied text — edit", expanded=False):
            _csr_write_form(sid, title, existing, suffix)
        return
    st.info(
        f"No content was populated for **§{sid} {title}**. You can write it here. "
        "This is draft text only — it does not approve the report."
    )
    _csr_write_form(sid, title, existing, suffix)


def _csr_empty_sections_panel(page, syn, tlf_items, soa, obj, abbr_rows) -> None:
    """Every empty heading in the template tree, including nested subsections."""
    import csr_manual_fill as _mf
    rows = _mf.catalog()
    empty, filled, written = [], [], []
    for row in rows:
        has_manual = bool(_mf.get_text(st.session_state, row["id"]))
        has_auto = _mf.is_populated(
            row["id"], st.session_state, page=page, synopsis=syn,
            tlf_items=tlf_items, soa=soa, objectives=obj, abbr_rows=abbr_rows,
        )
        if has_manual:
            written.append(row)
        if has_auto and not has_manual:
            filled.append(row)
        if not has_auto and not has_manual:
            empty.append(row)
    label = (
        f"Write empty sections  ·  {len(empty)} empty"
        + (f", {len(written)} written" if written else "")
    )
    with st.expander(label, expanded=bool(empty) and not bool(page)):
        st.caption(
            "If a section, subsection, or nested heading was not populated, pick it and type "
            "the text. Saved text is inserted under that heading when you build the CSR. "
            "It does not approve the report and does not mark it populated."
        )
        if written:
            st.success(
                f"{len(written)} heading(s) have writer-supplied text: "
                + ", ".join(f"§{r['id']}" for r in written[:12])
                + ("…" if len(written) > 12 else "")
            )
        if empty:
            labels = [f"§{r['id']}  {r['heading']}" for r in empty]
            pick = st.selectbox("Empty heading", labels, key="csr_mf_empty_pick")
            row = empty[labels.index(pick)]
            if row.get("purpose"):
                st.caption(row["purpose"][:280])
            _csr_write_box(row["id"], row["heading"], populated=False, suffix="panel")
        else:
            st.caption("No empty headings. Extracted or writer-supplied text is present.")
        with st.expander("Write a heading that already has content", expanded=False):
            choices = filled + [r for r in written if r not in filled]
            if not choices:
                st.caption("No populated headings yet.")
            else:
                olabels = [f"§{r['id']}  {r['heading']}" for r in choices]
                opick = st.selectbox("Heading", olabels, key="csr_mf_override_pick")
                orow = choices[olabels.index(opick)]
                _csr_write_box(orow["id"], orow["heading"], populated=False, suffix="override")


def _new_sig_id() -> int:
    """A fresh, stable id for a signatory row (so its widget keys survive add/remove reruns)."""
    nid = st.session_state.get("csr_sig_next_id", 0)
    st.session_state["csr_sig_next_id"] = nid + 1
    return nid


def _csr_signatures_view() -> None:
    """CSR "Signature pages for clinical study report" — a dynamic list of signatories. For each,
    the user uploads a signature IMAGE (affixed in the signature space after "Signed:") and types
    the print name, affiliation, address and date. Filled into the template's signature blocks on
    export; blocks with no signatory stay blank."""
    st.markdown(
        '<div class="pip-prov"><b>Signature pages</b> — add a signatory for each person who signs '
        "the report. Upload their signature as an image (it is affixed in the signature space after "
        "“Signed:”); type the print name, affiliation, address and date. The template provides "
        "<b>5</b> signature blocks — signatories fill them in order. Nothing here is compulsory.</div>",
        unsafe_allow_html=True,
    )
    ids = st.session_state.get("csr_sig_ids")
    if ids is None:
        ids = [_new_sig_id()]                              # start with one signatory row
        st.session_state["csr_sig_ids"] = ids

    remove = None
    for n, sid in enumerate(ids, start=1):
        with st.container(border=True):
            hc1, hc2 = st.columns([6, 1])
            hc1.markdown(f"**Signatory {n}**")
            if hc2.button("✕", key=f"csr_sig_del_{sid}", help="Remove this signatory"):
                remove = sid
            up = st.file_uploader("Signature image (PNG / JPG)", type=["png", "jpg", "jpeg"],
                                  key=f"csr_sig_img_{sid}")
            if up is not None:
                try:
                    st.session_state[f"csr_sig_bytes_{sid}"] = up.getvalue()
                except Exception as _csr_exc:
                    swallow(_csr_exc, "pdf_extractor_ui")
            if st.session_state.get(f"csr_sig_bytes_{sid}"):
                st.image(st.session_state[f"csr_sig_bytes_{sid}"], width=180,
                         caption="Affixed after “Signed:”")
            c1, c2 = st.columns(2)
            c1.text_input("Print name", key=f"csr_sig_name_{sid}", placeholder="Full name")
            c2.text_input("Date", key=f"csr_sig_date_{sid}", placeholder="e.g. 12 / 06 / 2026")
            st.text_input("Affiliation", key=f"csr_sig_aff_{sid}",
                          placeholder="Institution / company")
            st.text_input("Address", key=f"csr_sig_addr_{sid}", placeholder="Postal address")

    if remove is not None:
        ids.remove(remove)
        st.session_state.pop(f"csr_sig_bytes_{remove}", None)   # only the non-widget key is popped
        st.rerun()
    if st.button("➕ Add a signatory", key="csr_sig_add"):
        ids.append(_new_sig_id())
        st.rerun()


def _signatures_data() -> list:
    """The signatories entered above, as a list of dicts for the export (in order). Fully-empty
    rows are dropped so real signatories land in the template's first signature blocks."""
    out = []
    for sid in st.session_state.get("csr_sig_ids", []) or []:
        entry = {
            "name": st.session_state.get(f"csr_sig_name_{sid}", ""),
            "affiliation": st.session_state.get(f"csr_sig_aff_{sid}", ""),
            "address": st.session_state.get(f"csr_sig_addr_{sid}", ""),
            "date": st.session_state.get(f"csr_sig_date_{sid}", ""),
            "sig_bytes": st.session_state.get(f"csr_sig_bytes_{sid}"),
        }
        if any((entry[k] or "").strip() for k in ("name", "affiliation", "address", "date")) \
                or entry["sig_bytes"]:
            out.append(entry)
    return out


def _csr_treatments_view(r: ExtractionResult, page) -> None:
    """CSR §9.4 TREATMENTS — 9.4.1–9.4.4, 9.4.6, 9.4.7 semantically extracted/consolidated from
    the protocol (treatment, product, assignment, dose-rationale, blinding, prior/concomitant
    content wherever it appears); 9.4.5 is manual (expander below)."""
    st.markdown(
        '<div class="pip-prov">Section 9.4 <b>Treatments</b> — each subsection is classified from '
        "the protocol by clinical meaning (not heading matching), across treatment / product / "
        "assignment / dose-rationale / blinding / prior-concomitant content. Empty where the "
        "protocol is silent; nothing is invented. §9.4.5 is manual (expander below).</div>",
        unsafe_allow_html=True,
    )
    if page is None or not getattr(page, "treatments", None):
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    tx = page.treatments

    def _block(title, key):
        st.markdown(f"**{title}**")
        cv = tx.get(key)
        if cv is None or not (cv.value or "").strip():
            st.warning((getattr(cv, "note", "") or "Not stated in the protocol."), icon="⚠️")
            sid = {
                "treatments_administered": ("9.4.1", "Treatments Administered"),
                "investigational_products": ("9.4.2", "Description of Investigational Products"),
                "assignment_method": ("9.4.3", "Method of Assigning Patients to Treatment Groups"),
                "dose_selection": ("9.4.4", "Selection of Doses in the Study"),
                "blinding": ("9.4.6", "Blinding"),
                "prior_concomitant": ("9.4.7", "Prior and Concomitant Therapy"),
                "compliance": ("9.4.8", "Treatment Compliance"),
            }.get(key)
            if sid:
                _csr_write_box(sid[0], sid[1], populated=False, suffix="tx")
            return
        for para in cv.value.split("\n"):
            if para.strip():
                st.markdown(para)
        st.write("")

    _block("9.4.1  Treatments Administered", "treatments_administered")
    _block("9.4.2  Description of Investigational Products", "investigational_products")
    _block("9.4.3  Method of Assigning Patients to Treatment Groups", "assignment_method")
    _block("9.4.4  Selection of Doses in the Study", "dose_selection")
    # 9.4.5 is a manual field (per-patient dose decisions are a study-conduct outcome) -- edited
    # here, inline, so all of §9.4 lives in this one view.
    st.markdown("**9.4.5  Selection and Timing of Dose for Individual Patients**  · manual")
    st.text_area(
        "9.4.5", value=st.session_state.get("csr_sec945", ""), key="csr_sec945_in",
        height=110, label_visibility="collapsed",
        placeholder="How and when each patient's dose was selected/adjusted during the study…")
    if st.button("Save §9.4.5", key="save_csr_sec945"):
        st.session_state["csr_sec945"] = st.session_state["csr_sec945_in"]
        st.success("Saved — this will populate §9.4.5 in the CSR document.")
    st.write("")
    _block("9.4.6  Blinding", "blinding")
    _block("9.4.7  Prior and Concomitant Therapy", "prior_concomitant")


def _csr_studypop_view(r: ExtractionResult, page) -> None:
    """CSR §10 STUDY POPULATION — 10.1 Disposition of Patients and 10.2 Protocol Deviations,
    semantically extracted/consolidated from the protocol (enrollment / screening / completion /
    withdrawal / discontinuation / follow-up content for 10.1; protocol-deviation / compliance /
    violation content for 10.2), wherever it appears. This is the protocol's PLANNED framework —
    no actual patient counts are invented; the template's Table IV/V result placeholders remain."""
    st.markdown(
        '<div class="pip-prov">Section 10 <b>Study Population</b> — <b>10.1 Disposition of '
        "Patients</b> (planned participant flow, completion, withdrawal, discontinuation and "
        "lost-to-follow-up handling) and <b>10.2 Protocol Deviations</b> (what constitutes a "
        "deviation/violation, examples, severity, reporting) are classified from the protocol by "
        "clinical meaning, not heading matching. This is the protocol's <b>planned</b> framework — "
        "actual result counts are never invented (the template's Table IV/V stay for the writer). "
        "Empty where the protocol is silent.</div>",
        unsafe_allow_html=True,
    )
    if page is None or not getattr(page, "study_population_10", None):
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    sp = page.study_population_10

    def _block(title, key):
        st.markdown(f"**{title}**")
        cv = sp.get(key)
        if cv is None or not (cv.value or "").strip():
            st.warning((getattr(cv, "note", "") or "Not stated in the protocol."), icon="⚠️")
            sid = {
                "disposition": ("10.1", "Disposition of Patients"),
                "protocol_deviations": ("10.2", "Protocol Deviations"),
            }.get(key)
            if sid:
                _csr_write_box(sid[0], sid[1], populated=False, suffix="sp")
            return
        for para in cv.value.split("\n"):
            if para.strip():
                st.markdown(para)
        st.write("")

    _block("10.1  Disposition of Patients", "disposition")
    _block("10.2  Protocol Deviations", "protocol_deviations")


def _csr_context_synth_panel(page) -> None:
    """Protocol+SAP synthesised context paragraphs (master prompt: dynamic §10/11/12 context). Per
    §12 subsection: a 10-12 line PLANNED-context paragraph (Protocol=what/why, SAP=how) synthesised
    from all relevant passages, ending in an explicit transition to the validated TLF tables shown
    beneath — progressively specific, no fabricated results. Preview here; feeds the CSR narrative."""
    if page is None:
        return
    proto = next((d["result"] for d in _docs() if d["kind"] == "protocol"), None)
    sap = _sap_source_result()        # combined Protocol+SAP falls back to the protocol document
    tlf = st.session_state.get("csr_tlf_built", []) or []
    with st.expander("🧩 Protocol+SAP context synthesis (§12 planned context → TLF)", expanded=False):
        if proto is None:
            st.caption("Upload/build the Protocol to synthesise context paragraphs.")
            return
        st.caption("Each §10/§11/§12 subsection gets one synthesised 10-12 line PLANNED-context "
                   "paragraph (Protocol = what/why, SAP = how) ending in an explicit transition to "
                   "the validated tables beneath. Planned context only — no observed results are "
                   "invented. These paragraphs are inserted above each subsection's tables on export.")
        c1, c2 = st.columns([3, 1])
        use_llm = c1.checkbox("Use AI synthesis (understanding-based; uncheck for a fast "
                              "deterministic preview)", value=True, key="ctxsynth_llm")
        if c2.button("↻ Regenerate", key="ctxsynth_regen", use_container_width=True):
            st.session_state.pop("_ctx_cache", None)
            st.rerun()
        try:
            with st.spinner("Synthesising Protocol+SAP context paragraphs…" if use_llm else ""):
                ctxs = _build_contexts(page, proto, sap, tlf, use_llm=use_llm)
        except Exception as e:
            st.caption(f"Context synthesis unavailable — {type(e).__name__}: {e}")
            return
        for sec, cp in ctxs.items():
            badge = {"GENERATED": "🟢 AI", "FALLBACK": "🟡 deterministic",
                     "NO_SOURCE_CONTEXT": "⚪ no source"}.get(cp.status, "")
            warn = "  ·  ⚠ no validated TLF" if cp.tlf_present is False else ""
            st.markdown(f"**{sec}  {_esc(cp.heading)}**  ·  {badge}{warn}")
            st.markdown(f"<div style='font-size:.9rem'>{_esc(cp.text)}</div>",
                        unsafe_allow_html=True)
            st.caption(f"Sources: {len(cp.protocol_sources)} protocol · {len(cp.sap_sources)} SAP "
                       f"passage(s) synthesised.")
            st.markdown("<hr style='margin:6px 0;border:none;border-top:1px solid #eee'>",
                        unsafe_allow_html=True)


def _build_contexts(page, proto, sap, tlf, *, use_llm: bool = False) -> dict:
    """Flat {subsection -> ContextParagraph} across §10/§11/§12 for the panel and the export. TLF
    names per subsection: §12 from the Phase-3 findings, §11 from efficacy routing (§10 leaves have
    no structured routing yet, so they carry the no-table transition). Cached per (use_llm, proto,
    sap, #tlf) so the AI synthesis runs once, not on every Streamlit rerun."""
    import csr_context_synth as _CS
    ck = (f"ctxc_{use_llm}_{getattr(proto,'document_id','')}_{getattr(sap,'document_id','')}"
          f"_{len(tlf or [])}")
    cache = st.session_state.setdefault("_ctx_cache", {})
    if ck in cache:
        return cache[ck]
    tlf_by_section: dict = {}
    s12 = _safe_extract_section12(page, tlf)
    for sec, d in (s12.get("subsections", {}) if s12 else {}).items():
        names = []
        for f in (d.get("results") or []):
            tid = (f.get("source", {}) or {}).get("table_id", "")
            if tid and tid not in names:
                names.append(tid)
        tlf_by_section[sec] = names
    try:
        import csr_section11 as _s11
        route = _s11.efficacy_tlf_routing(tlf, study_ctx=getattr(page, "study_context", None))
        for sec, items in route.items():
            tlf_by_section[sec] = [getattr(it, "name", "") for it in items]
    except Exception as _csr_exc:
        swallow(_csr_exc, "pdf_extractor_ui")
    try:
        import csr_subsection_tlf_coverage as _cov

        cov = _cov.build_subsection_tlf_coverage(
            tlf, study_ctx=getattr(page, "study_context", None)
        )
        tlf_by_section = _cov.merge_tlf_by_section(
            _cov.tlf_names_by_section(cov), tlf_by_section
        )
    except Exception as _csr_exc:
        swallow(_csr_exc, "pdf_extractor_ui")
    out: dict = {}
    for top in ("10", "11", "12"):
        out.update(_CS.build_section_contexts(top, proto, sap, tlf_by_section, use_llm=use_llm))
    cache[ck] = out
    return out


def _safe_extract_section12(page, tlf):
    try:
        import section12_extractor as _s12x
        return _s12x.extract_section12(page, tlf)
    except Exception:
        return {}


def _csr_validation_dashboard(page) -> None:
    """End-to-end §10/11/12 validation report (master-prompt §38/§40/§41/§44): runs the existing
    engines over the active study and shows the consolidated quality gate, metrics, contamination,
    reconciliation, MACE and claim-evidence grounding. Reuses already-generic engines — no
    study-specific logic."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    proto = next((d["result"] for d in _docs() if d["kind"] == "protocol"), None)
    dup = len(st.session_state.get("csr_tlf_dropped", []) or [])
    try:
        import csr_validation as _V
        rep = _V.validate_study(page, tlf, protocol_result=proto, duplicates_removed=dup)
    except Exception as e:
        st.caption(f"Validation dashboard unavailable — {type(e).__name__}: {e}")
        return
    gate = rep["quality_gate"]["status"]
    icon = {"PASS": "✅", "PASS_WITH_WARNINGS": "🟨", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔"}.get(gate, "")
    with st.expander(f"🧪 CSR §10/11/12 validation report  ·  quality gate {icon} {gate}",
                     expanded=(gate in ("FAIL", "REVIEW_REQUIRED"))):
        m = rep.get("metrics", {})
        c = st.columns(4)
        c[0].metric("Grounding", f"{m.get('evidence_grounding_rate', 1.0) * 100:.0f}%")
        c[1].metric("Contamination", f"{m.get('contamination_rate', 0.0) * 100:.0f}%"
                    + ("" if m.get("contamination_verified") else "*"))
        c[2].metric("TLF accepted", m.get("tlf_tables_accepted", 0))
        c[3].metric("Dupes removed", m.get("duplicates_removed", 0))
        if not m.get("contamination_verified"):
            st.caption("*contamination rate is UNVERIFIED — the active study has no detected "
                       "identifier, so identity gating is OFF.")
        for f in rep["quality_gate"]["failures"]:
            st.error(f"⛔ {_esc(f)}", icon="⛔")
        for w in rep["quality_gate"]["warnings"]:
            st.warning(f"⚠ {_esc(w)}", icon="⚠️")
        # per-section snapshot
        s12 = rep.get("section_12", {})
        st.markdown(f"**§11** — {rep.get('section_11', {}).get('tables_found', 0)} efficacy table(s) "
                    "routed  ·  **§12** — status `" + _esc(str(s12.get("status"))) + "`, subsections "
                    + ", ".join(s12.get("subsections_found", []) or ["none"]))
        ce = rep.get("claim_evidence")
        if ce:
            st.caption(f"Claim–evidence: {ce['grounded_claims']}/{ce['total_claims']} grounded · "
                       f"unsupported {ce['unsupported_claim_count']} · overall {ce['overall']}")
        cont = rep.get("contamination_validation", {})
        if cont.get("rejected"):
            st.markdown(f"**{cont['rejected']} foreign-study table(s) rejected** (kept out of the CSR):")
            for r in cont.get("rejected_items", [])[:6]:
                st.markdown(f"- ❌ _{_esc(str(r.get('id')))}_ — {', '.join(r.get('reasons') or [])}")
        st.caption("This report runs the same generic engines used for generation; it adds no "
                   "study-specific rules. A FAIL/REVIEW gate should block export.")


# Standard ICH-E3 CSR subsection headings the semantic router serves (CSR STRUCTURE, not study
# content — no study ids / table numbers / treatment names here). §12.x routing is already handled
# by the Phase-1-4 engine; these extend relevance routing to §§9-11 on-demand.
_ROUTER_TARGETS = [
    ("9.4.1", "Treatments Administered"),
    ("9.5.3", "Efficacy and Safety Variables"),
    ("10.1", "Disposition of Patients"),
    ("10.2", "Protocol Deviations"),
    ("11.2", "Demographic and Baseline Characteristics"),
    ("11.3", "Measurements of Treatment Compliance"),
    ("11.5", "Efficacy Results and Tabulations"),
    ("12.1", "Extent of Exposure"),
    ("12.2.2", "Incidence of Adverse Events"),
    ("12.3", "Serious Adverse Events"),
    ("12.4", "Deaths"),
    ("12.5", "Clinical Laboratory Evaluation"),
    ("12.6", "Vital Signs and Physical Findings"),
]


def _semantic_routing_panel(page) -> None:
    """🧭 Semantic Evidence Routing (§§5-13) — ON-DEMAND, READ-ONLY, ADVISORY.

    Routes the Evidence Registry (TLF tables + figures) to CSR subsections by SEMANTIC MEANING,
    never by source section number. Deterministic candidate retrieval narrows the registry first;
    GPT-OSS:20B then assigns PRIMARY/SECONDARY/CONTEXT_ONLY and flags false positives + missing
    relevant evidence. It never determines numbers and never edits the document. Degrades
    gracefully if GPT-OSS is unavailable."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import evidence_router as _er
    except Exception as e:
        st.caption(f"Semantic router unavailable — {type(e).__name__}: {e}")
        return
    ctx = getattr(page, "study_context", None)
    gid = f"route_{len(tlf)}_{len(figs)}_{getattr(ctx, 'study_key', '') or 'nostudy'}"
    cache_k = f"s513_routes_{gid}"

    with st.expander("🧭 Semantic Evidence Routing (§§5–13) — advisory, on-demand", expanded=False):
        st.caption("Routes TLF tables & figures to CSR subsections by meaning (not source section "
                   "number). GPT-OSS:20B decides relevance only — never numbers, never edits Word. "
                   "Advisory: it does not change what the CSR renders.")
        if st.button("🧭 Run semantic evidence routing", key=f"btn_{cache_k}"):
            try:
                import csr_reasoning as _cr
                rc = _cr.client()
            except Exception:
                rc = None
            profiles = _er.profiles_from(tlf_items=tlf, figures=figs)
            bar = st.progress(0.0, "Routing…")
            res = _er.route_sections(
                _ROUTER_TARGETS, profiles, study_ctx=ctx, generation_id=gid, rc=rc,
                progress=lambda f, m: bar.progress(min(1.0, f), m))
            bar.empty()
            st.session_state[cache_k] = {s: r.to_dict() for s, r in res.items()}

        routes = st.session_state.get(cache_k)
        if not routes:
            st.info("Not run yet. Each subsection calls GPT-OSS:20B once (~2–4 min total, cached).")
            return
        agg = _er.aggregate_routing(
            {s: _dict_to_route(d) for s, d in routes.items()})
        oi = {"PASS": "✅", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔"}.get(agg["overall"], "")
        c = st.columns(3)
        c[0].metric("Overall", f"{oi} {agg['overall']}")
        c[1].metric("PASS", agg["counts"].get("PASS", 0))
        c[2].metric("Review", agg["counts"].get("REVIEW_REQUIRED", 0))
        if not any(r.get("reasoning_available") for r in routes.values()):
            st.warning("Semantic reasoning was unavailable — deterministic candidate retrieval only; "
                       "ambiguous routing needs manual review.", icon="⚠️")
        for row in agg["rows"]:
            r = routes[row["csr_section"]]
            si = {"PASS": "✅", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔"}.get(row["status"], "")
            with st.expander(f"{si} {row['csr_section']} {_esc(row['heading'])}  ·  "
                             f"{row['evidence_found']} artifact(s)  ·  conf {row['confidence']:.2f}",
                             expanded=False):
                for lab, key in (("PRIMARY", "primary_evidence"), ("SECONDARY", "secondary_evidence"),
                                 ("CONTEXT", "context_evidence")):
                    items = r.get(key) or []
                    if items:
                        st.markdown(f"**{lab}**")
                        for it in items[:8]:
                            st.markdown(f"- `{it.get('source_role')}` {_esc(it.get('title') or it.get('evidence_id'))}"
                                        + (f" — {_esc(it.get('reason'))}" if it.get("reason") else ""))
                if r.get("false_positives_filtered"):
                    st.markdown("**Filtered (not relevant)**")
                    for it in r["false_positives_filtered"][:6]:
                        st.markdown(f"- 🚫 {_esc(it.get('title') or it.get('evidence_id'))} — {_esc(it.get('reason'))}")
                if r.get("missing_expected_evidence"):
                    st.markdown("**Missing relevant evidence**")
                    for m in r["missing_expected_evidence"][:6]:
                        st.markdown(f"- ⚠ {_esc(m)}")


def _dict_to_route(d: dict):
    """Rehydrate a cached routing dict into a RouteResult-shaped object for aggregate_routing."""
    import types as _t
    return _t.SimpleNamespace(
        routing_status=d.get("routing_status", "REVIEW_REQUIRED"),
        heading=d.get("heading", ""), confidence=d.get("confidence", 0.0),
        reasoning_available=d.get("reasoning_available", False),
        primary_evidence=d.get("primary_evidence", []),
        secondary_evidence=d.get("secondary_evidence", []),
        context_evidence=d.get("context_evidence", []))


def _section14_audit_panel(page) -> None:
    """📚 Section 14 Complete Artifact Audit — DETERMINISTIC (no model call).

    §14 is a COMPLETE validated artifact repository, not a semantic destination. This audit shows
    expected → validated → rendered counts per category (TABLES / FIGURES / LISTINGS), plus
    artifacts excluded for wrong study, flagged for review (unknown identity), or dropped as
    duplicates. An artifact reused in §10/§11/§12 STILL belongs in §14."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import s14_collector as _s14
        ctx = getattr(page, "study_context", None)
        coll = _s14.collect(tlf, figs, study_ctx=ctx)
    except Exception as e:
        st.caption(f"§14 audit unavailable — {type(e).__name__}: {e}")
        return
    a = coll.audit
    icon = {"INCLUDED": "✅", "REVIEW_REQUIRED": "🟧"}.get(coll.overall, "")
    with st.expander(f"📚 Section 14 Complete Artifact Audit  ·  {icon} {coll.overall}",
                     expanded=(coll.overall == _s14.REVIEW_REQUIRED)):
        st.caption("§14 includes EVERY validated study-specific TLF artifact — even those already "
                   "shown in §10/§11/§12. Inclusion = validity, not 'unused elsewhere'. Deterministic.")
        cols = st.columns(3)
        for col, (cat, key) in zip(cols, (("TABLES", "tables"), ("FIGURES / GRAPHS", "figures"),
                                          ("LISTINGS", "listings"))):
            col.metric(cat, f"{a['rendered'][key]} rendered",
                       f"exp {a['expected'][key]} · val {a['validated'][key]}")
        if a["identity_gating"] == "OFF":
            st.caption("*Identity gating is OFF — the active study has no detected identifier "
                       "(single-study upload); all artifacts are included and flagged for review.")
        if a["excluded_wrong_study"]:
            st.markdown(f"**Excluded — wrong study ({len(a['excluded_wrong_study'])})**")
            for r in a["excluded_wrong_study"][:8]:
                st.markdown(f"- ❌ {_esc(r.get('title') or r['evidence_id'])} "
                            f"— {', '.join(r.get('reasons') or [])}")
        if a["missing"]:
            st.markdown(f"**Not rendered ({len(a['missing'])})**")
            for r in a["missing"][:8]:
                st.markdown(f"- ⚠ `{_esc(r['evidence_id'])}` ({r['artifact_type']}) — {r['reason']}")
        if a["review_required"]:
            st.markdown(f"**Review required — unknown identity ({len(a['review_required'])})**")
            for r in a["review_required"][:8]:
                st.markdown(f"- 🟧 {_esc(r.get('title') or r['evidence_id'])}")
        if a["duplicates_removed"]:
            st.caption(f"{a['duplicates_removed']} genuine duplicate artifact(s) removed "
                       "(identical content; continuation pages are preserved).")
        st.caption("This audit mirrors what export renders into §14; it never drops an artifact "
                   "silently — every exclusion is listed with a reason.")


def _section_11_5_routing_panel(page) -> None:
    """🎯 §11.5 Efficacy Results — Semantic Routing (PRODUCTION, on-demand).

    Unlike the advisory §§5-13 panel, this one BUILDS the bundle that actually CONTROLS what §11.5
    renders at export: the semantic router selects the complete efficacy TLF tables/figures, hard-
    excludes any safety artifact (false-positive guard), and recovers efficacy tables the
    deterministic routing missed (false-negative). Numbers/tables are never rewritten — only
    selected. Cached; export consumes the stored bundle (no GPT-OSS call during export)."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import evidence_router as _er
    except Exception as e:
        st.caption(f"§11.5 router unavailable — {type(e).__name__}: {e}")
        return
    ctx = getattr(page, "study_context", None)
    gid = f"s115_{len(tlf)}_{len(figs)}_{getattr(ctx, 'study_key', '') or 'nostudy'}"
    with st.expander("🎯 §11.5 Efficacy Results — Semantic Evidence Routing (controls generation)",
                     expanded=False):
        st.caption("Builds the evidence bundle that CONTROLS §11.5 at export. Router selects "
                   "efficacy tables/figures; safety artifacts are excluded; numbers never change.")
        if st.button("🎯 Build §11.5 semantic evidence bundle", key=f"btn_{gid}"):
            try:
                import csr_reasoning as _cr
                rc = _cr.client()
            except Exception:
                rc = None
            with st.spinner("Routing efficacy evidence (GPT-OSS:20B, ~2–3 min; cached)…"):
                b = _er.build_section_11_5_bundle(tlf, figs, study_ctx=ctx, generation_id=gid, rc=rc)
            st.session_state["s11_5_bundle"] = b
            st.session_state["s11_5_bundle_summary"] = b.summary()
            st.session_state.setdefault("section_bundles", {})["11.5"] = b
        b = st.session_state.get("s11_5_bundle")
        if b is None:
            st.info("Not built yet. §11.5 will use the deterministic routing until you build this. "
                    "Building makes the semantic router control §11.5 at export.")
            return
        s = b.summary()
        icon = {"PASS": "✅", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔"}.get(s["validation_status"], "")
        c = st.columns(4)
        c[0].metric("Status", f"{icon} {s['validation_status']}")
        c[1].metric("Selected tables", s["selected_tables"])
        c[2].metric("Selected figures", s["selected_figures"])
        c[3].metric("Excluded", s["excluded"])
        c2 = st.columns(4)
        c2[0].metric("Primary", s["primary"])
        c2[1].metric("Secondary", s["secondary"])
        c2[2].metric("Context", s["context"])
        c2[3].metric("Confidence", f"{s['confidence'] * 100:.0f}%")
        if not b.reasoning_available:
            st.warning("Semantic reasoning unavailable — deterministic §11.5 selection used "
                       "(safe fallback).", icon="⚠️")
        if b.routing_errors:
            st.markdown("**Routing errors (false positives excluded)**")
            for e in b.routing_errors[:8]:
                st.markdown(f"- ⛔ `{_esc(str(e.get('evidence_id')))}` — {_esc(e.get('reason'))}")
        for lab, key in (("PRIMARY", "primary_evidence"), ("SECONDARY", "secondary_evidence"),
                         ("CONTEXT", "context_evidence")):
            items = getattr(b, key, []) or []
            if items:
                with st.expander(f"{lab} ({len(items)})", expanded=False):
                    for it in items[:12]:
                        st.markdown(f"- `{it.get('source_role')}` {_esc(it.get('title') or it.get('evidence_id'))}"
                                    + (f" — {_esc(it.get('reason'))}" if it.get("reason") else ""))
        if b.missing_expected_evidence:
            with st.expander(f"MISSING / RECOVERED ({len(b.missing_expected_evidence)})", expanded=False):
                for m in b.missing_expected_evidence[:12]:
                    st.markdown(f"- ⚠ {_esc(m)}")
        st.caption("This bundle is passed to export; §11.5 renders exactly these complete artifacts. "
                   "A FAIL status falls back to the safe deterministic selection.")


def _bundle_metrics(st_cols, b) -> None:
    """Shared compact metric row for a SectionEvidenceBundle (reused by the §10/§11.5 panels)."""
    s = b.summary()
    icon = {"PASS": "✅", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔"}.get(s["validation_status"], "")
    st_cols[0].metric("Status", f"{icon} {s['validation_status']}")
    st_cols[1].metric("Tables", s["selected_tables"])
    st_cols[2].metric("Figures", s["selected_figures"])
    st_cols[3].metric("Excluded", s["excluded"])


def _bundle_detail(b) -> None:
    """Shared expander detail for a SectionEvidenceBundle."""
    if not b.reasoning_available:
        st.warning("Semantic reasoning unavailable — deterministic selection used (safe fallback).",
                   icon="⚠️")
    if b.routing_errors:
        st.markdown("**Routing errors (false positives excluded)**")
        for e in b.routing_errors[:8]:
            st.markdown(f"- ⛔ `{_esc(str(e.get('evidence_id')))}` — {_esc(e.get('reason'))}")
    for lab, key in (("PRIMARY", "primary_evidence"), ("SECONDARY", "secondary_evidence"),
                     ("CONTEXT", "context_evidence")):
        items = getattr(b, key, []) or []
        if items:
            with st.expander(f"{lab} ({len(items)})", expanded=False):
                for it in items[:12]:
                    st.markdown(f"- `{it.get('source_role')}` {_esc(it.get('title') or it.get('evidence_id'))}"
                                + (f" — {_esc(it.get('reason'))}" if it.get("reason") else ""))
    if b.missing_expected_evidence:
        with st.expander(f"MISSING / RECOVERED ({len(b.missing_expected_evidence)})", expanded=False):
            for m in b.missing_expected_evidence[:12]:
                st.markdown(f"- ⚠ {_esc(m)}")


def _section_10_routing_panel(page) -> None:
    """🎯 §10 Study Population — Semantic Routing (PRODUCTION, on-demand). Uses the GENERIC bundle
    builder to select disposition tables/figures into §10.1 and deviation tables/listings into §10.2,
    excluding safety & efficacy artifacts. Numbers/tables never rewritten; export consumes the
    cached bundles; §11.5 and §14 untouched."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import evidence_router as _er
    except Exception as e:
        st.caption(f"§10 router unavailable — {type(e).__name__}: {e}")
        return
    ctx = getattr(page, "study_context", None)
    gid = f"s10_{len(tlf)}_{len(figs)}_{getattr(ctx, 'study_key', '') or 'nostudy'}"
    with st.expander("🎯 §10 Study Population — Semantic Evidence Routing (controls generation)",
                     expanded=False):
        st.caption("Routes disposition evidence → §10.1 and deviation evidence → §10.2; safety & "
                   "efficacy artifacts are excluded. Complete tables/figures, numbers unchanged.")
        if st.button("🎯 Build §10 semantic evidence bundles", key=f"btn_{gid}"):
            try:
                import csr_reasoning as _cr
                rc = _cr.client()
            except Exception:
                rc = None
            targets = [("10.1", "Disposition of Patients"), ("10.2", "Protocol Deviations")]
            store = st.session_state.setdefault("section_bundles", {})
            bar = st.progress(0.0, "Routing §10…")
            for i, (sec, head) in enumerate(targets):
                with st.spinner(f"Routing {sec} (GPT-OSS:20B; cached)…"):
                    b = _er.build_section_evidence_bundle(
                        sec, head, tlf, figs, study_ctx=ctx, generation_id=gid, rc=rc)
                store[sec] = b
                bar.progress((i + 1) / len(targets), f"{sec} done")
            bar.empty()
        store = st.session_state.get("section_bundles", {})
        any10 = False
        for sec, head in (("10.1", "Disposition of Patients"), ("10.2", "Protocol Deviations")):
            b = store.get(sec)
            if b is None:
                continue
            any10 = True
            st.markdown(f"**{sec} {head}**")
            _bundle_metrics(st.columns(4), b)
            _bundle_detail(b)
        if not any10:
            st.info("Not built yet. §10 keeps its protocol-narrative behaviour until you build this; "
                    "building lets the router add disposition/deviation tables & figures to §10.")


def _section_13_synthesis_panel(page) -> None:
    """🧩 §13 Discussion & Overall Conclusions — Evidence Synthesis (PRODUCTION, on-demand).
    Synthesizes VALIDATED §7-§12 evidence into a traceable discussion. Every claim (deterministic or
    GPT-OSS-proposed) is re-validated by section13_validator — benefit-risk / planned-vs-observed /
    numeric / identity guards — before it can be rendered. No GPT-OSS runs during export; §14 and the
    detailed §11/§12 sections are not duplicated."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import section13_synthesis as _s13
    except Exception as e:
        st.caption(f"§13 synthesis unavailable — {type(e).__name__}: {e}")
        return
    ctx = getattr(page, "study_context", None)
    key = "section13_result"
    with st.expander("🧩 §13 Discussion & Overall Conclusions — Evidence Synthesis (traceable)",
                     expanded=False):
        st.caption("Synthesizes validated §7–§12 evidence into a discussion; every claim is "
                   "re-validated (benefit-risk, planned-vs-observed, numeric, identity). Unsupported "
                   "conclusions are rejected, not rendered. §11/§12 detail and §14 are not duplicated.")
        if st.button("🧩 Build §13 evidence synthesis", key="btn_s13"):
            try:
                import csr_reasoning as _cr
                rc = _cr.client()
            except Exception:
                rc = None
            with st.spinner("Synthesizing §13 from validated evidence (GPT-OSS:20B; cached)…"):
                b = _s13.build_section13(ctx, tlf, figs, protocol_page=page, rc=rc,
                                         use_llm=st.session_state.get("ctxsynth_llm", True))
            st.session_state[key] = b
        b = st.session_state.get(key)
        if b is None:
            st.info("Not built yet. §13 stays empty until you build this; building synthesizes a "
                    "traceable discussion from the validated §7–§12 evidence graph.")
            return
        s = b.summary()
        icon = {"PASS": "✅", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔"}.get(s["validation_status"], "")
        c = st.columns(4)
        c[0].metric("Status", f"{icon} {s['validation_status']}")
        c[1].metric("Validated claims", s["validated"])
        c[2].metric("Review", s["review"])
        c[3].metric("Rejected", s["rejected"])
        c2 = st.columns(4)
        c2[0].metric("Efficacy nodes", s["efficacy"])
        c2[1].metric("Safety nodes", s["safety"])
        c2[2].metric("Population nodes", s["population"])
        c2[3].metric("Confidence", f"{s['confidence'] * 100:.0f}%")
        if not b.reasoning_available:
            st.warning("Semantic synthesis unavailable — deterministic grounded claims only.", icon="⚠️")
        if b.validated_claims:
            with st.expander(f"Validated claims ({len(b.validated_claims)})", expanded=False):
                for cl in b.validated_claims:
                    st.markdown(f"- **[{cl.get('claim_type')}]** {_esc(cl.get('text'))}  "
                                f"<span style='color:#888'>· {', '.join(cl.get('evidence_ids', [])[:4])} "
                                f"· {cl.get('evidence_state')}</span>", unsafe_allow_html=True)
        if b.review_claims:
            with st.expander(f"Review required ({len(b.review_claims)})", expanded=False):
                for cl in b.review_claims:
                    st.markdown(f"- 🟧 {_esc(cl.get('text'))} — "
                                f"{', '.join(cl.get('validation', {}).get('reasons', []))}")
        if b.rejected_claims:
            with st.expander(f"Rejected claims ({len(b.rejected_claims)})", expanded=False):
                for cl in b.rejected_claims:
                    st.markdown(f"- ⛔ {_esc(cl.get('text'))} — "
                                f"{', '.join(cl.get('validation', {}).get('reasons', []))}")
        if b.missing_expected_evidence:
            st.caption("Missing expected evidence: " + "; ".join(b.missing_expected_evidence[:6]))
        st.caption("Export renders ONLY the validated claims; rejected/review claims never reach the "
                   "CSR. This bundle is consumed deterministically at export.")


def _section_5_8_routing_panel(page) -> None:
    """🎯 §5–§8 Front Matter — Semantic Routing (PRODUCTION, on-demand). §5 Ethics/§6 Investigators
    keep their manual authoring; §7 Introduction/§8 Objectives are Protocol prose. This builds a
    generic bundle per section to route the few relevant artifacts (investigator/centre tables→§6,
    background figures→§7) and EXCLUDE efficacy/safety result tables (a result table is never an
    objective). Manual workflows and §9–§14 untouched."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import evidence_router as _er
    except Exception as e:
        st.caption(f"§5–§8 router unavailable — {type(e).__name__}: {e}")
        return
    ctx = getattr(page, "study_context", None)
    gid = f"s58_{len(tlf)}_{len(figs)}_{getattr(ctx, 'study_key', '') or 'nostudy'}"
    with st.expander("🎯 §5–§8 Front Matter — Semantic Evidence Routing (augments §5–§8)",
                     expanded=False):
        st.caption("Routes investigator/centre tables→§6 and background figures→§7; excludes safety "
                   "& efficacy RESULT tables from §5–§8 (objective ≠ result). Manual §5/§6 authoring "
                   "and §7/§8 prose are preserved.")
        if st.button("🎯 Build §5–§8 semantic evidence bundles", key=f"btn_{gid}"):
            try:
                import csr_reasoning as _cr
                rc = _cr.client()
            except Exception:
                rc = None
            store = st.session_state.setdefault("section_bundles", {})
            bar = st.progress(0.0, "Routing §5–§8 (GPT-OSS:20B; cached)…")
            bundles = _er.build_section5_8_bundles(
                tlf, figs, study_ctx=ctx, generation_id=gid, rc=rc,
                progress=lambda f, m: bar.progress(min(1.0, f), m))
            store.update(bundles)
            bar.empty()
        store = st.session_state.get("section_bundles", {})
        shown = False
        for t in _er.SECTION5_8_TARGETS:
            sec, head = t[0], t[1]
            b = store.get(sec)
            if b is None:
                continue
            shown = True
            st.markdown(f"**{sec} {head}**")
            _bundle_metrics(st.columns(4), b)
            _bundle_detail(b)
        if not shown:
            st.info("Not built yet. §5–§8 keep their existing manual/prose behaviour until you build "
                    "this; building lets the router place investigator/centre tables & background "
                    "figures and guard against result-table leaks.")


def _section_9_routing_panel(page) -> None:
    """🎯 §9 Investigational Plan — Semantic Routing (PRODUCTION, on-demand). §9 is mostly Protocol/
    SAP prose (existing extractors own it); this builds a generic bundle per §9 subsection to route
    the few relevant TLF tables/figures (design schema→9.1, randomization→9.4.3, efficacy→9.5.3,
    centres→9.1.2) and EXCLUDE efficacy/safety result tables from §9 plan sections (cross-family FP
    guard). The existing §9 extraction/rendering, §9.4.5 manual text, and §9.2 rationale guard remain
    authoritative; §10/§11.5/§12/§14 untouched."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import evidence_router as _er
    except Exception as e:
        st.caption(f"§9 router unavailable — {type(e).__name__}: {e}")
        return
    ctx = getattr(page, "study_context", None)
    gid = f"s9_{len(tlf)}_{len(figs)}_{getattr(ctx, 'study_key', '') or 'nostudy'}"
    with st.expander("🎯 §9 Investigational Plan — Semantic Evidence Routing (augments §9)",
                     expanded=False):
        st.caption("Routes design/timing/location/treatment/randomization/efficacy-variable evidence "
                   "to the right §9 subsection; safety & efficacy RESULT tables are excluded from the "
                   "plan sections. §9 prose, §9.4.5 manual and the §9.2 rationale guard are unchanged.")
        if st.button("🎯 Build §9 semantic evidence bundles", key=f"btn_{gid}"):
            try:
                import csr_reasoning as _cr
                rc = _cr.client()
            except Exception:
                rc = None
            store = st.session_state.setdefault("section_bundles", {})
            bar = st.progress(0.0, "Routing §9 (GPT-OSS:20B; cached)…")
            bundles = _er.build_section9_bundles(
                tlf, figs, study_ctx=ctx, generation_id=gid, rc=rc,
                progress=lambda f, m: bar.progress(min(1.0, f), m))
            store.update(bundles)
            bar.empty()
        store = st.session_state.get("section_bundles", {})
        shown = False
        for t in _er.SECTION9_TARGETS:
            sec, head = t[0], t[1]
            b = store.get(sec)
            if b is None:
                continue
            shown = True
            st.markdown(f"**{sec} {head}**")
            _bundle_metrics(st.columns(4), b)
            _bundle_detail(b)
        if not shown:
            st.info("Not built yet. §9 keeps its existing behaviour until you build this; building "
                    "lets the router place design/efficacy figures & tables into §9 and guard against "
                    "safety/efficacy result-table leaks. ~18 subsections × GPT-OSS (cached).")


def _section_12_routing_panel(page) -> None:
    """🎯 §12 Safety Evaluation — Semantic Routing (PRODUCTION, on-demand). Builds a generic bundle
    per §12 subsection (12.1/12.2.2/12.2.3/12.2.4/12.3/12.4/12.5/12.6) whose deterministic baseline
    is the EXISTING §12 structural routing. The router only ADDS a missed safety table (FN recovery)
    or EXCLUDES a cross-family artifact (FP guard); the existing §12 extractor/generator/reconciler/
    validator/reviewer and §12.7 safety-conclusion guard stay authoritative. §14 untouched."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    if not tlf and not figs:
        return
    try:
        import evidence_router as _er
    except Exception as e:
        st.caption(f"§12 router unavailable — {type(e).__name__}: {e}")
        return
    ctx = getattr(page, "study_context", None)
    gid = f"s12_{len(tlf)}_{len(figs)}_{getattr(ctx, 'study_key', '') or 'nostudy'}"
    with st.expander("🎯 §12 Safety Evaluation — Semantic Evidence Routing (augments §12 engine)",
                     expanded=False):
        st.caption("Routes AE→12.2.2, treatment-related→12.2.3, listings→12.2.4, SAE→12.3, "
                   "deaths→12.4, labs→12.5, vitals→12.6; efficacy/population excluded. Additive only "
                   "— the existing §12 safety engine stays authoritative; numbers never change.")
        if st.button("🎯 Build §12 semantic evidence bundles", key=f"btn_{gid}"):
            try:
                import csr_reasoning as _cr
                rc = _cr.client()
            except Exception:
                rc = None
            store = st.session_state.setdefault("section_bundles", {})
            bar = st.progress(0.0, "Routing §12 (GPT-OSS:20B; cached)…")
            bundles = _er.build_section12_bundles(
                tlf, figs, study_ctx=ctx, generation_id=gid, rc=rc,
                progress=lambda f, m: bar.progress(min(1.0, f), m))
            store.update(bundles)
            bar.empty()
        store = st.session_state.get("section_bundles", {})
        shown = False
        for sec, head in _er.SECTION12_TARGETS:
            b = store.get(sec)
            if b is None:
                continue
            shown = True
            st.markdown(f"**{sec} {head}**")
            _bundle_metrics(st.columns(4), b)
            _bundle_detail(b)
        if not shown:
            st.info("Not built yet. §12 keeps its existing structural routing until you build this; "
                    "building lets the router recover missed safety tables and guard cross-domain "
                    "leaks. The §12 safety engine and §12.7 guard are unchanged.")


def _study_isolation_panel(page) -> None:
    """Phase 1 source-isolation: show the active study identity and, live, which uploaded TLF
    tables would be rejected as belonging to another study (cross-study contamination) before
    Section-12 routing. Identity-based, not keyword-based."""
    ctx = getattr(page, "study_context", None) if page is not None else None
    if ctx is None:
        return
    tlf = st.session_state.get("csr_tlf_built", [])
    with st.expander("🔒 Study identity & source isolation  ·  cross-study contamination guard",
                     expanded=False):
        st.caption("Active study: **" + _esc(ctx.summary()) + "**"
                   + ("" if getattr(ctx, "known", False) else
                      "  — no study/protocol identifier detected, so identity gating is OFF "
                      "(nothing is filtered)."))
        # duplicate-table audit (master-prompt #36): duplicate/renamed/re-extracted uploads removed
        dropped = st.session_state.get("csr_tlf_dropped", []) or []
        if dropped:
            st.markdown(f"**{len(dropped)} duplicate table(s) removed** (identical content from "
                        "duplicate / renamed / re-extracted uploads):")
            for d in dropped[:8]:
                st.markdown(f"- 🗐 _{_esc(d['name'] or d['key'])}_ — duplicate of "
                            f"**{_esc(d['duplicate_of'])}**")
        if not (getattr(ctx, "known", False) and tlf):
            return
        try:
            import study_context as _sc
            audit = _sc.AuditTrail()
            acc, rej = _sc.gate_items(tlf, ctx, section="12", audit=audit)
        except Exception:
            return
        st.markdown(f"**{len(acc)} accepted · {len(rej)} rejected** (of {len(tlf)} TLF table(s))")
        if rej:
            st.markdown("**Rejected — foreign study identity:**")
            for r in audit.rejected:
                st.markdown(f"- ❌ _{_esc(r['candidate_id'])}_ — "
                            f"{', '.join(r['reason_codes'])}"
                            + (f"  · detected id(s): {', '.join(r['evidence'])}" if r['evidence'] else ""))
            st.caption("These tables carry an explicit study/protocol identifier different from the "
                       "active study, so they are excluded from Section 12. Generic adverse-event "
                       "terminology alone never causes rejection.")
        else:
            st.caption("No foreign-study tables detected — all uploaded tables pass identity "
                       "validation (same study or no identifier present).")


def _section12_debug_panel(page) -> None:
    """Phase 2 debug view (§36): per §12 subsection — semantic contract, protocol→CSR mapping, and
    each TLF candidate's source-role / table-type / study-identity / section validation. Preparation
    only (no final prose). Kept in a debug expander."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", [])
    try:
        import section12_contracts as _s12c
        rep = _s12c.build_phase2_report(
            tlf, getattr(page, "study_context", None),
            protocol_mapping=getattr(page, "section12_protocol_map", None))
    except Exception as e:
        return
    with st.expander("🧭 Section 12 semantic map & evidence classification  ·  Phase 2 debug",
                     expanded=False):
        st.caption("Preparation layer: correct section · contract · protocol mapping · source-role · "
                   "table-type · study identity. No final text is generated here.")
        for sec, d in rep["sections"].items():
            status = d["status"]
            icon = {"FOUND": "✅", "PROTOCOL_ONLY": "📘", "NO_VALID_SOURCE_EVIDENCE": "⚠️"}.get(status, "")
            st.markdown(f"**{sec} {d['title']}**  ·  {icon} `{status}`")
            st.caption("Purpose: " + d["purpose"])
            pm = d["protocol_mapping"]
            if pm:
                st.markdown("Protocol mapping (definition channel): "
                            + " · ".join(f"§{r['protocol_section']} {r['protocol_title'][:26]} "
                                         f"({r['source_role'].replace('PROTOCOL_','').lower()})" for r in pm))
            rows = d["result_evidence"]
            if rows:
                for r in rows:
                    mark = "✅" if r["accepted"] else ("🟨" if r["secondary"] else "❌")
                    st.markdown(f"- {mark} _{_esc(r['candidate'])}_ — role `{r['source_role']}`, "
                                f"type `{r['table_type']}`, study_match={r['study_match']}"
                                + (f" · {', '.join(r['reasons'])}" if r["reasons"] else ""))
            else:
                st.caption("No TLF result candidates uploaded yet.")
            st.divider()


def _section12_results_panel(page) -> None:
    """Phase 3 view: the structured, validated Section-12 RESULT layer — per subsection status,
    findings (numbers/arms/denominators preserved), protocol definitions (separate channel), and
    rejected evidence with reasons. Structured evidence, not final prose (Phase 4)."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", [])
    try:
        import section12_extractor as _s12x
        r = _s12x.extract_section12(page, tlf)
    except Exception:
        return
    with st.expander("📦 Section 12 structured results & evidence  ·  Phase 3", expanded=False):
        st.caption(f"Study `{r.get('study_id')}` · status **{r.get('status')}** · "
                   f"{r['audit']['accepted']} findings accepted · {r['audit']['rejected']} rejected. "
                   "Numbers, treatment arms and denominators are preserved exactly; nothing inferred.")
        # deterministic n/N/% + cross-subsection reconciliation (quality gate)
        try:
            import section12_reconcile as _s12rec
            rec = _s12rec.reconcile(r)
            if rec["status"] == "FAIL":
                st.error(f"⚠ Reconciliation: {rec['summary']} — review required.", icon="⚠️")
                for c in rec["numeric_conflicts"][:8]:
                    st.markdown(f"- **{_esc(c.get('reason','NUMERIC_CONFLICT'))}** §{c['section']} "
                                f"`{_esc(c['concept'])}` ({_esc(c['table'])}): {_esc(c['detail'])}")
                for c in rec["cross_conflicts"][:6]:
                    st.markdown(f"- **GLOBAL_SAFETY_CONFLICT**: {_esc(c['detail'])}")
                for c in rec.get("population_conflicts", [])[:8]:
                    st.markdown(f"- **POPULATION_CONFLICT** (§{'/§'.join(c['sections'])}): "
                                f"{_esc(c['detail'])}")
            else:
                st.caption(f"✅ Reconciliation PASS — {rec['arms_checked']} arm(s) checked "
                           "(n/N/% arithmetic + impossible-count + cross-section population + "
                           "cross-subsection death counts).")
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")
        # MACE reconstruction (#23): protocol MACE definition → components located across validated
        # §12 findings (distributed tables). Study-independent; counts only from the TLF.
        try:
            import mace_reconstruct as _mace
            _proto = next((d["result"] for d in _docs() if d["kind"] == "protocol"), None)
            if _proto is not None:
                mr = _mace.reconstruct(_proto, r).to_dict()
                if mr["status"] != "NO_MACE_DEFINITION":
                    icon = {"RECONSTRUCTED": "✅", "PARTIAL": "🟨",
                            "NO_VALID_EVIDENCE": "⛔"}.get(mr["status"], "")
                    st.markdown(f"**MACE reconstruction** — {icon} `{mr['status']}` "
                                f"· {mr['found']}/{mr['total']} component(s) located")
                    if mr["definition"]:
                        st.caption(f"Protocol definition: {_esc(mr['definition'][:280])}")
                    for c in mr["components"]:
                        mk = "✓" if c["status"] == "FOUND" else "✗"
                        where = ", ".join(sorted({f"§{m['section']}" for m in c["matched_findings"]}))
                        st.markdown(f"<div style='font-size:.82rem'>{mk} <b>{_esc(c['phrase'])}</b>"
                                    + (f" — {where}" if where else " — <i>no validated result</i>")
                                    + "</div>", unsafe_allow_html=True)
        except Exception as _csr_exc:
            swallow(_csr_exc, "pdf_extractor_ui")
        for sec, d in r["subsections"].items():
            icon = {"EXTRACTED": "✅", "PARTIAL": "🟨", "PROTOCOL_ONLY": "📘",
                    "SOURCE_CONFLICT": "⚠️", "NO_VALID_SOURCE_EVIDENCE": "⛔"}.get(d["status"], "")
            st.markdown(f"**{sec} {d['title']}** — {icon} `{d['status']}`"
                        + (f"  · _{d['review_status']}_" if d['review_status'] not in
                           ('AUTO_ACCEPTED', d['status']) else ""))
            if d["results"]:
                st.caption(f"{len(d['results'])} finding(s) · numeric validation: "
                           f"{d['validation']['numeric_validation']}")
                for f in d["results"][:6]:
                    v = f["value"]
                    if isinstance(v, dict) and "arms" in v:
                        arms = " · ".join(f"{k}: {a.get('raw','')}" for k, a in v["arms"].items())
                        lbl = v.get("preferred_term") or v.get("soc") or ""
                        st.markdown(f"- `{f['concept']}` **{_esc(lbl)}** — {_esc(arms)}  "
                                    f"_(conf {f['confidence']})_")
                    else:
                        st.markdown(f"- `{f['concept']}` {_esc(str(v)[:90])}")
                if len(d["results"]) > 6:
                    st.caption(f"… +{len(d['results'])-6} more")
            if d["protocol_definitions"]:
                st.caption("Protocol definition channel: " + " · ".join(
                    f"§{p['protocol_section']} {p['protocol_title'][:24]}" for p in d["protocol_definitions"]))
            if d["evidence_rejected"]:
                st.caption("Rejected: " + " · ".join(
                    f"{r0['candidate_id'][:22]} ({','.join(r0['reasons'][:2])})"
                    for r0 in d["evidence_rejected"][:4]))
            st.divider()


def _section12_generated_panel(page) -> None:
    """Phase 4 view: the evidence-grounded, generated Section 12 (narrative + reconstructed tables +
    citations) with the final validation report. Every fact traces to a Phase-3 finding; nothing is
    invented. Shown as a preview with the validation status."""
    if page is None:
        return
    tlf = st.session_state.get("csr_tlf_built", [])
    try:
        import section12_extractor as _s12x, section12_generator as _s12g
        s12r = _s12x.extract_section12(page, tlf)
        gen = _s12g.generate_section12(page, s12r)
        md = _s12g.render_markdown(gen)
    except Exception:
        return
    val = gen.get("validation", {})
    ok = val.get("overall_status") == "PASS"
    with st.expander("📝 Section 12 generated (evidence-grounded)  ·  Phase 4", expanded=False):
        st.caption(("✅ Validation PASS" if ok else "❌ Validation FAIL")
                   + f" · unsupported claims: {val.get('unsupported_claim_count', 0)}"
                   + f" · claims: {len(gen.get('claim_ledger', []))}"
                   + " · every fact traces to a Phase-3 finding; nothing invented.")
        failed = [k for k, v in (val.get("checks") or {}).items() if v != "PASS"]
        if failed:
            st.warning("Failed checks: " + ", ".join(failed), icon="⚠️")
        st.markdown(md)

        # --- Independent GPT-OSS:20B review (reasoning layer, read-only; master prompt §55) ------
        # On-demand (the reasoning model is slow) — does NOT change what is rendered; it is a
        # second, independent opinion on relevance/grounding/source-role, cached per generation.
        st.markdown("---")
        try:
            import csr_reasoning as _R
            rc = _R.client()
        except Exception:
            rc = None
        if rc is None or not rc.available():
            st.caption("🧠 Independent second-model review — off (NVIDIA-only mode).")
        else:
            gid = (gen.get("generation_metadata", {}) or {}).get("generation_id") \
                or (s12r.get("study_id") or "s12")
            ckey = f"s12_gptoss_review_{gid}"
            cached = st.session_state.get(ckey)
            if st.button("🧠 Run independent GPT-OSS:20B review of §12", key=f"s12rev_{gid}",
                         help="A second, independent model checks relevance, grounding and "
                              "Protocol/SAP/TLF roles (not the numbers). Takes ~1-2 minutes."):
                # compact evidence bundle from the Phase-3 findings (ids/concepts/roles only)
                bundle = {"section": "12", "subsections": []}
                for sec, d in (s12r.get("subsections", {}) or {}).items():
                    concepts, tids = [], []
                    for f in (d.get("results") or [])[:12]:
                        c = str(f.get("concept", "") or "")[:60]
                        if c:
                            concepts.append(c)
                        tid = (f.get("source", {}) or {}).get("table_id", "")
                        if tid and tid not in tids:
                            tids.append(tid)
                    bundle["subsections"].append(
                        {"section": sec, "status": d.get("status"),
                         "finding_concepts": concepts, "table_ids": tids})
                with st.spinner("GPT-OSS:20B reviewing §12 (independent reasoning)…"):
                    cached = rc.validate_section("12 Safety Evaluation", md, bundle) \
                        or {"status": "CSR_REASONING_UNAVAILABLE"}
                st.session_state[ckey] = cached
            if cached:
                stt = cached.get("status", "?")
                icon = {"PASS": "✅", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔"}.get(stt, "⚪")
                st.markdown(f"**GPT-OSS:20B verdict: {icon} {stt}**"
                            + (f"  ·  confidence {cached.get('confidence')}"
                               if cached.get("confidence") is not None else ""))
                for lab, key in (("Issues", "issues"), ("Unsupported claims", "unsupported_claims"),
                                 ("Missing evidence", "missing_evidence"),
                                 ("Routing errors", "routing_errors")):
                    items = [x for x in (cached.get(key) or []) if str(x).strip()]
                    for it in items[:6]:
                        st.markdown(f"- **{lab}:** {_esc(str(it))}")
                st.caption("Independent reasoning opinion (gpt-oss:20b) — advisory; the rendered "
                           "§12 above is unchanged. Numbers are validated separately/deterministically.")

            # --- PER-SUBSECTION independent review (read-only, on-demand, cached per subsection) ---
            st.markdown("**🔍 Per-subsection review**")
            subs_out = gen.get("subsections", {}) or {}
            pkey = f"s12_gptoss_subrev_{gid}"
            pcache = st.session_state.setdefault(pkey, {})
            if st.button("🔍 Run per-subsection GPT-OSS:20B review", key=f"s12subrev_{gid}",
                         help="Reviews each §12 subsection independently (grounding, relevance, "
                              "source role, unsupported claims). Slow — ~1-3 min per subsection; "
                              "each result is cached so re-runs only process changed subsections."):
                targets = [(sec, d) for sec, d in subs_out.items()
                           if (d.get("narrative") or d.get("status"))]
                prog = st.progress(0.0, text="starting…")
                for i, (sec, d) in enumerate(targets):
                    narr = " ".join(n.get("text", "") for n in (d.get("narrative") or []))
                    import hashlib as _h
                    nh = _h.sha256((narr + str(d.get("status"))).encode("utf-8", "ignore")).hexdigest()[:16]
                    if pcache.get(sec, {}).get("_nh") == nh:
                        prog.progress((i + 1) / len(targets), text=f"{sec} (cached)")
                        continue
                    s12sub = (s12r.get("subsections", {}) or {}).get(sec, {})
                    concepts = [str(f.get("concept", ""))[:60] for f in (s12sub.get("results") or [])[:12]
                                if f.get("concept")]
                    tids = []
                    for f in (s12sub.get("results") or []):
                        t = (f.get("source", {}) or {}).get("table_id", "")
                        if t and t not in tids:
                            tids.append(t)
                    prov = [{"claim": n.get("text", "")[:200], "evidence_ids": n.get("evidence_ids", [])}
                            for n in (d.get("narrative") or [])][:12]
                    ev = {"finding_concepts": concepts, "table_ids": tids,
                          "phase3_status": d.get("status")}
                    prog.progress(i / len(targets), text=f"reviewing {sec} {d.get('title','')}…")
                    res = rc.validate_subsection(sec, d.get("title", ""), d.get("status", ""),
                                                 narr, evidence=ev, claim_provenance=prov)
                    if res is None:
                        res = {"verdict": "OTHER", "review_summary": "reviewer unavailable"}
                    res["_nh"] = nh
                    pcache[sec] = res
                    prog.progress((i + 1) / len(targets), text=f"{sec} done")
                st.session_state[pkey] = pcache
                prog.empty()
            if pcache:
                import csr_reasoning as _R2
                agg = _R2.aggregate_verdict({k: v for k, v in pcache.items()})
                c = agg["counts"]
                aic = {"FAIL": "⛔", "REVIEW_REQUIRED": "🟧", "PASS": "✅"}.get(agg["overall"], "⚪")
                st.markdown(f"{agg['reviewed']} subsection(s) reviewed · ✅ {c['PASS']} · "
                            f"🟧 {c['REVIEW_REQUIRED']} · ⛔ {c['FAIL']}  →  **Overall {aic} "
                            f"{agg['overall']}** (deterministic aggregate)")
                if agg["failing"] or agg["review"]:
                    st.caption("Highest-priority: "
                               + ", ".join(f"§{s}" for s in (agg["failing"] + agg["review"])[:6]))
                _vic = {"PASS": "✅", "REVIEW_REQUIRED": "🟧", "FAIL": "⛔", "OTHER": "⚪"}
                for sec in sorted(pcache, key=lambda s: [int(x) for x in s.split(".")]):
                    v = pcache[sec]
                    vd = v.get("verdict", "OTHER")
                    title = (subs_out.get(sec, {}) or {}).get("title", "")
                    with st.expander(f"{_vic.get(vd,'⚪')} {sec} {title} — {vd}"
                                     + (f" · conf {v.get('confidence')}" if v.get("confidence") is not None else ""),
                                     expanded=(vd == "FAIL")):
                        if v.get("review_summary"):
                            st.markdown(_esc(str(v["review_summary"])))
                        for lab, key in (("Issues", "issues"),
                                         ("Unsupported claims", "unsupported_claims"),
                                         ("Missing evidence", "missing_evidence"),
                                         ("Routing errors", "routing_errors")):
                            for it in [x for x in (v.get(key) or []) if str(x).strip()][:5]:
                                txt = it if isinstance(it, str) else (it.get("claim") or it.get("description") or str(it))
                                st.markdown(f"- **{lab}:** {_esc(str(txt))}")
                        aligns = [(a, v.get(a)) for a in ("source_role_alignment",
                                  "planned_vs_observed_status", "population_alignment",
                                  "treatment_alignment", "endpoint_alignment") if v.get(a)]
                        if aligns:
                            st.caption(" · ".join(f"{a.replace('_',' ')}: {val}" for a, val in aligns))


def _render_evidence_blocks(blocks) -> bool:
    """Render CSR Section 12 VERBATIM evidence blocks (csr_section12_evidence.EvidenceBlock) exactly
    as the export does: each block under a provenance caption (the protocol section it was lifted
    from + its match type), with the source content shown AS-IS — headings, bullets, real tables and
    figures preserved (nothing summarised/rewritten). Returns True if anything was rendered."""
    if not blocks:
        return False
    for b in blocks:
        mt = (getattr(b, "match_type", "") or "").replace("_", " ").title()
        st.caption("🔎 " + (getattr(b, "provenance", "") or "")
                   + (" · " + mt if mt else ""))
        st.markdown(getattr(b, "markdown", "") or "", unsafe_allow_html=True)
    return True


def _csr_concomitant_view(r: ExtractionResult, page) -> None:
    """CSR §12.1 EXTENT OF EXPOSURE — treatment exposure. Protocol = the planned exposure framework
    (dose / regimen / duration / dose modification) lifted VERBATIM by direct-heading match; TLF =
    the actual exposure tables (name contains 'exposure' / 'duration'). Concomitant medications are
    NOT §12.1 — they belong to §9.4.7."""
    st.markdown(
        '<div class="pip-prov">Section 12.1 <b>Extent of Exposure</b> — the protocol\'s planned '
        "<b>exposure</b> framework (dose, regimen, treatment duration, dose modification) is located "
        "by <b>direct-heading match</b> and lifted <b>verbatim</b>; the actual exposure results "
        "(duration by arm, doses, % exposed) come from the uploaded <b>TLF</b> tables whose name "
        "contains an exposure term. <b>Concomitant medications are not placed here</b> (they are "
        "§9.4.7). Exposure duration = time from first to last administration of study drug.</div>",
        unsafe_allow_html=True,
    )
    if page is None:
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    st.markdown("**Extent of Exposure framework**  · verbatim protocol source")
    blocks = (getattr(page, "section12_evidence", {}) or {}).get("exposure") or []
    if not _render_evidence_blocks(blocks):
        st.warning("No treatment-exposure section found in the protocol.", icon="⚠️")
        _csr_write_box("12.1", "Extent of Exposure", populated=False, suffix="121")

    st.divider()
    st.markdown("**Exposure TLF tables → §12.1**  · gated on the table name containing an exposure term")
    tlf = st.session_state.get("csr_tlf_built", [])
    if not tlf:
        st.info("Build the TLF CSR pages to detect and route exposure tables into §12.1.")
        return
    route = csr_assembly.exposure_tlf_routing(tlf)
    tables = (route.get("tables") or []) + (route.get("listing") or [])
    if tables:
        for it in tables:
            st.markdown(f"- {_esc(it.name)}")
    else:
        st.caption("No exposure tables detected — §12.1 uses the verbatim protocol source above. "
                   "(Concomitant-medication tables are not exposure and are not placed here.)")


def _csr_adverse_events_view(r: ExtractionResult, page) -> None:
    """CSR §12.2 Adverse Events. §12.2.1 = the protocol's PLANNED AE/SAE framework (semantic, from
    the protocol); §12.2.2/12.2.3/12.2.4 = the uploaded TLF AE tables routed by clinical ROLE
    (incidence / treatment-related / patient listing), NOT by table number. Protocol tells us the
    AE definitions; the TLFs provide the actual results — never invented."""
    st.markdown(
        '<div class="pip-prov">Section 12.2 <b>Adverse Events</b> — <b>12.2.1</b> the protocol\'s '
        "AE/SAE framework section is located by <b>direct-heading match</b> and lifted <b>verbatim</b> "
        "(source content AS-IS — paragraphs, bullets, tables preserved, nothing summarised); "
        "<b>12.2.2 / 12.2.3 / 12.2.4</b> are populated from the uploaded <b>TLF</b> tables routed by "
        "clinical role (incidence / treatment-related / patient listing) — the actual results, never "
        "invented. Build the TLF pages so the AE tables are detected and routed.</div>",
        unsafe_allow_html=True,
    )
    if page is None:
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    _study_isolation_panel(page)      # Phase 1: cross-study contamination guard (identity-based)
    _section12_debug_panel(page)      # Phase 2: semantic contracts + evidence classification
    _section12_results_panel(page)    # Phase 3: structured, validated result findings
    _section12_generated_panel(page)  # Phase 4: evidence-grounded generated Section 12
    _csr_validation_dashboard(page)   # End-to-end §10/11/12 validation report + quality gate
    _semantic_routing_panel(page)     # §§5-13 semantic evidence router (advisory, on-demand)
    _section_5_8_routing_panel(page)  # §5-§8 PRODUCTION routing (generic bundle) — augments §5-§8
    _section_9_routing_panel(page)    # §9 PRODUCTION routing (generic bundle) — augments §9 gen
    _section_10_routing_panel(page)   # §10 PRODUCTION routing (generic bundle) — controls §10 gen
    _section_12_routing_panel(page)   # §12 PRODUCTION routing — augments existing §12 safety engine
    _section_13_synthesis_panel(page) # §13 evidence synthesis — traceable discussion/conclusions
    _section_11_5_routing_panel(page) # §11.5 PRODUCTION routing — controls §11.5 generation
    _section14_audit_panel(page)      # §14 complete-artifact completeness audit (deterministic)
    _csr_context_synth_panel(page)    # Protocol+SAP synthesised context paragraphs per subsection
    ae_ctx = getattr(page, "ae_context_text", "") or ""
    st.markdown("**12.2.1  Brief Summary of Adverse Events**  · verbatim protocol source")
    ae_blocks = (getattr(page, "section12_evidence", {}) or {}).get("ae") or []
    if not _render_evidence_blocks(ae_blocks):
        st.warning("No adverse-event framework section found in the protocol.", icon="⚠️")
        _csr_write_box("12.2.1", "Brief Summary of Adverse Events", populated=False, suffix="ae")

    st.divider()
    st.markdown("**Adverse-event TLF tables → §12.2 subsections**  · routed by clinical role")
    tlf = st.session_state.get("csr_tlf_built", [])
    if not tlf:
        st.info("Build the TLF CSR pages to detect and route adverse-event tables into "
                "§12.2.2 / §12.2.3 / §12.2.4.")
        return
    routing = csr_assembly.ae_tlf_routing(tlf, ae_context=ae_ctx)
    any_hit = False
    for lab, key in (("12.2.2  Incidence of Adverse Events", "incidence"),
                     ("12.2.3  Treatment Related Adverse Events", "treatment_related"),
                     ("12.2.4  Listing of Adverse Events by Patients", "listing")):
        group = routing.get(key) or []
        st.markdown(f"**{lab}**")
        if not group:
            if key == "treatment_related":
                st.caption("— no table reports a relationship/causality to study treatment. "
                           "Treatment-emergent (timing) tables are NOT inferred as related; "
                           "they display under §12.2.2. —")
                _csr_write_box("12.2.3", "Treatment Related Adverse Events",
                               populated=False, suffix="ae")
            elif key == "incidence":
                st.caption("— no matching AE table detected —")
                _csr_write_box("12.2.2", "Incidence of Adverse Events",
                               populated=False, suffix="ae")
            else:
                st.caption("— no matching AE table detected —")
                _csr_write_box("12.2.4", "Listing of Adverse Events by Patients",
                               populated=False, suffix="ae")
            continue
        any_hit = True
        for it in group:
            reason = csr_assembly.ae_candidate_reason(it, ae_ctx)
            if reason.startswith("contextual:"):
                concept = reason.split(":", 1)[1]
                st.markdown(f"- {_esc(it.name)}")
                st.caption(f"   ↳ recognised as AE-related via the study's safety context "
                           f"(concept “{_esc(concept)}” is handled as an adverse event in the "
                           "protocol) — the title has no explicit ‘adverse event’ wording.")
            else:
                st.markdown(f"- {_esc(it.name)}")
    extra = routing.get("summary") or []
    if extra:
        st.caption("Also detected (AE overview → informs the 12.2.1 summary): "
                   + " · ".join(_esc(it.name) for it in extra))
    if not any_hit and not extra:
        st.caption("No adverse-event tables detected in the uploaded TLF package.")

    # Explicit TLF ↔ sideheading map (many-to-many): each table with ALL its §12.2 roles.
    smap = csr_assembly.ae_sideheading_matches(tlf, ae_context=ae_ctx)
    if smap:
        with st.expander("TLF ↔ §12.2 sideheading map  ·  why each table goes where"):
            st.caption("A table can DISPLAY under one sideheading and still SUPPORT the §12.2.1 "
                       "narrative — evidence usage is separate from where the table is rendered.")
            for row in smap:
                st.markdown(f"**{_esc(row['item'].name)}**"
                            + ("  · _contextual AE_" if row["ae_reason"].startswith("contextual")
                               else ""))
                for m in row["matches"]:
                    st.markdown(
                        f"- **{m['section']}** — {m['role']} · {m['usage']} "
                        f"({m['confidence']}): {m['reason']}")


def _csr_serious_ae_view(r: ExtractionResult, page) -> None:
    """CSR §12.3 Serious Adverse Events and Other Significant Adverse Events. Protocol = the SAE /
    significant-event section(s) lifted VERBATIM by direct-heading match (definitions, seriousness
    criteria, reporting, AESI); TLF = the actual SAE results (SAE-specific tables), routed by clinical
    role, not table number. The general AE table stays in §12.2 — only SAE-specific tables land here."""
    st.markdown(
        '<div class="pip-prov">Section 12.3 <b>Serious Adverse Events and Other Significant '
        "Adverse Events</b> — the protocol's SAE / significant-event section(s) are located by "
        "<b>direct-heading match</b> and lifted <b>verbatim</b> (source AS-IS — definitions, "
        "seriousness criteria, reporting/follow-up, AESI — nothing summarised); the actual SAE "
        "results (SAE-specific tables) come from the uploaded <b>TLF</b>. The general adverse-event "
        "table stays in §12.2 — only SAE-specific tables are placed here.</div>",
        unsafe_allow_html=True,
    )
    if page is None:
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    st.markdown("**Serious-adverse-event framework**  · verbatim protocol source")
    sae_blocks = (getattr(page, "section12_evidence", {}) or {}).get("sae") or []
    if not _render_evidence_blocks(sae_blocks):
        st.warning("No serious-adverse-event / significant-event section found in the protocol.",
                   icon="⚠️")
        _csr_write_box("12.3", "Serious Adverse Events and Other Significant Adverse Events",
                       populated=False, suffix="sae")

    tlf = st.session_state.get("csr_tlf_built", [])

    st.divider()
    st.markdown("**Serious-adverse-event TLF tables → §12.3**  · routed by clinical role")
    if not tlf:
        st.info("Build the TLF CSR pages to detect and route SAE-specific tables into §12.3.")
        return
    route = csr_assembly.sae_tlf_routing(tlf)
    tables = (route.get("tables") or [])
    listing = (route.get("listing") or [])
    if tables:
        st.markdown("**SAE / death / significant-event tables**")
        for it in tables:
            st.markdown(f"- {_esc(it.name)}")
    if listing:
        st.markdown("**Patient-level SAE listings**")
        for it in listing:
            st.markdown(f"- {_esc(it.name)}")
    if not tables and not listing:
        st.caption("No SAE-specific tables detected — §12.3 uses the verbatim protocol source above.")


def _csr_deaths_view(r: ExtractionResult, page) -> None:
    """CSR §12.4 Deaths. Protocol = the death / fatal-event section(s) lifted VERBATIM by
    direct-heading match (definition, reporting, cause of death, adjudication, follow-up); TLF =
    the actual death results (death tables), routed by clinical role. CRITICAL: death AS A SAFETY
    EVENT is placed here; MORTALITY AS AN EFFICACY ENDPOINT (time-to-event / hazard-ratio /
    sensitivity analyses) is NOT."""
    st.markdown(
        '<div class="pip-prov">Section 12.4 <b>Deaths</b> — the protocol\'s death / fatal-event '
        "section(s) are located by <b>direct-heading match</b> and lifted <b>verbatim</b> (source "
        "AS-IS — definition/classification, reporting, cause of death, adjudication, follow-up — "
        "nothing summarised); the actual death results (death-specific tables/listings) come from "
        "the uploaded <b>TLF</b>. <b>Death as a safety event</b> is placed here; <b>mortality as an "
        "efficacy endpoint</b> (time-to-event / hazard-ratio / sensitivity mortality analyses) is "
        "deliberately excluded.</div>",
        unsafe_allow_html=True,
    )
    if page is None:
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    st.markdown("**Death / fatal-event framework**  · verbatim protocol source")
    dth_blocks = (getattr(page, "section12_evidence", {}) or {}).get("deaths") or []
    if not _render_evidence_blocks(dth_blocks):
        st.warning("No death / fatal-event section found in the protocol.", icon="⚠️")
        _csr_write_box("12.4", "Deaths", populated=False, suffix="dth")

    tlf = st.session_state.get("csr_tlf_built", [])

    # ---- Death Evidence Map (concept-driven): classified findings + explicit statuses ----
    try:
        import csr_deaths
        dmap = csr_deaths.build_death_map(r, tlf_items=tlf)
        with st.expander("🔎  Death Evidence Map — concept-driven discovery, classification & status",
                         expanded=False):
            c1, c2, c3 = st.columns(3)
            c1.metric("Framework", dmap.framework_status.replace("_", " ").title())
            c2.metric("Results", dmap.results_status.replace("_", " ").title())
            c3.metric("Overall", dmap.overall_status.replace("_", " ").title())
            st.caption("Death is discovered by CONCEPT across the whole protocol (not by a "
                       "'Deaths' heading). Each mention is classified and screened so "
                       "life-threatening events, generic SAE examples, withdrawal/termination "
                       "criteria, MACE composites and epidemiology are NOT counted as deaths. "
                       "Actual death counts come only from the TLF, never the protocol.")
            if dmap.themes:
                st.markdown("**Planned framework themes** (with protocol sections):")
                for name, secs in dmap.themes:
                    st.markdown(f"- **{name}** — §{', §'.join(secs) if secs else '—'}")
            usable = [f for f in dmap.findings if f.usable_framework]
            rejected = [f for f in dmap.findings if not f.usable_framework]
            if usable:
                st.markdown("**Usable death findings**")
                for f in usable[:20]:
                    st.markdown(f"<div style='font-size:.85rem'>`{f.classification}` "
                                f"(conf {f.confidence:.2f}, §{f.source_section or '—'}) — "
                                f"{_esc(f.source_text[:140])}</div>", unsafe_allow_html=True)
            if rejected:
                with st.popover(f"Rejected look-alikes ({len(rejected)})"):
                    for f in rejected[:30]:
                        st.markdown(f"<div style='font-size:.82rem'>`{f.classification}` "
                                    f"§{f.source_section or '—'} — {_esc(f.source_text[:130])}</div>",
                                    unsafe_allow_html=True)
    except Exception as _e:
        st.caption(f"(Death evidence map unavailable: {type(_e).__name__})")

    st.divider()
    st.markdown("**Death TLF tables → §12.4**  · routed by clinical role")
    if not tlf:
        st.info("Build the TLF CSR pages to detect and route death-specific tables into §12.4.")
        return
    route = csr_assembly.death_tlf_routing(tlf)
    tables = route.get("tables") or []
    listing = route.get("listing") or []
    if tables:
        st.markdown("**Death / fatal-event tables**")
        for it in tables:
            st.markdown(f"- {_esc(it.name)}")
    if listing:
        st.markdown("**Patient-level death listings**")
        for it in listing:
            st.markdown(f"- {_esc(it.name)}")
    if not tables and not listing:
        st.caption("No death-specific safety tables detected — §12.4 uses the verbatim protocol "
                   "source above. (Efficacy mortality analyses, if any, are not placed here.)")


def _csr_study_design_view(r: ExtractionResult, page) -> None:
    """CSR §9.1 Overall Study Design and Plan (+ §9.1.1 Study Timing), lifted from the protocol's
    Study Design and Study Duration/Timing sections. §9.1.2 Study Location and §9.8.1 Protocol
    Amendments are manual (entered in the manual-entry expander below the preview)."""
    st.markdown(
        '<div class="pip-prov">Section 9.1 <b>Overall Study Design and Plan</b> and §9.1.1 '
        "<b>Study Timing</b> are lifted from the protocol's Study Design and Study "
        "Duration/Timing sections (the whole design section, incl. any subparts). §9.1.2 Study "
        "Location and §9.8.1 Protocol Amendments are entered manually (expander below).</div>",
        unsafe_allow_html=True,
    )
    if page is None:
        st.info("Build the protocol CSR pages first (use the button above).")
        return

    def _block(title, val, missing):
        st.markdown(f"**{title}**")
        if val is None or not (getattr(val, "value", "") or "").strip():
            st.warning((getattr(val, "note", "") or missing), icon="⚠️")
            return
        for para in val.value.split("\n"):
            if para.strip():
                st.markdown(para)

    _block("9.1  Overall Study Design and Plan", getattr(page, "study_design", None),
           "No Study Design section found under a recognised heading in this protocol.")
    st.write("")
    _block("9.1.1  Study Timing", getattr(page, "study_timing", None),
           "No distinct Study Duration/Timing content found (some protocols state it inside the "
           "study-design paragraph — see §9.1).")
    st.caption("On export, §9.1.1 also gets the full Schedule of Assessments table; §9.1.2 gets "
               "the Enrolling-centres TLF table (caption + summary + table) — build the TLF pages "
               "first; §9.2 gets the entire Study Design section.")


def _csr_section11_view(r: ExtractionResult, page) -> None:
    """CSR §11 Efficacy Evaluations — protocol narrative (11.1 data sets, 11.4 study duration,
    11.5.6 conclusions note) + the study's efficacy/demographic/compliance TLF tables routed to
    11.2/11.3/11.4/11.5 by content, study-identity gated. Actual results come from the TLF."""
    st.markdown(
        '<div class="pip-prov">Section 11 <b>Efficacy Evaluations</b> — the protocol supplies '
        "context (11.1 data sets analysed, 11.4 study duration); the actual results come from the "
        "TLF, routed by content: demographics/baseline → 11.2, treatment compliance → 11.3, "
        "efficacy results → 11.5. Wrong-study tables are rejected by identity.</div>",
        unsafe_allow_html=True,
    )
    if page is None:
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    s11 = getattr(page, "section11", {}) or {}
    tlf = st.session_state.get("csr_tlf_built", [])
    try:
        import csr_section11 as _s11
        route = _s11.efficacy_tlf_routing(tlf, study_ctx=getattr(page, "study_context", None))
    except Exception:
        route = {}
    st.markdown('<div class="pip-csrhead">11.1&nbsp;&nbsp;DATA SETS ANALYSED</div>',
                unsafe_allow_html=True)
    if not _render_evidence_blocks(s11.get("11.1") or []):
        st.caption("No analysis-populations / data-sets section found in the protocol (usually in "
                   "the SAP → §9.7.1).")
    for num, title, key in [("11.2", "DEMOGRAPHIC AND BASELINE CHARACTERISTICS", "11.2"),
                            ("11.3", "MEASUREMENTS OF TREATMENT COMPLIANCE", "11.3"),
                            ("11.4", "STUDY DURATION", "11.4"),
                            ("11.5", "EFFICACY RESULTS AND TABULATIONS", "11.5")]:
        st.markdown(f'<div class="pip-csrhead">{num}&nbsp;&nbsp;{_esc(title)}</div>',
                    unsafe_allow_html=True)
        if num == "11.4" and (s11.get("11.4")):
            _render_evidence_blocks(s11.get("11.4"))
        # 11.5: per-variable efficacy-results narrative (endpoint → protocol definition → SAP
        # method → actual TLF result), reusing the §9.5.3 variable model; the observed result is
        # taken verbatim from each linked TLF table's own CSR summary.
        if num == "11.5":
            model = st.session_state.get("csr_95_model") or []
            if model:
                try:
                    import csr_section95_model as _m
                    md = _m.render_efficacy_results(model, tlf)
                    if md.strip():
                        st.markdown(md)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "pdf_extractor_ui")
            else:
                st.caption("Build the §9.5.3 efficacy-variable model to generate the per-variable "
                           "efficacy-results narrative here.")
        tabs = route.get(key) or []
        if tabs:
            for it in tabs:
                st.markdown(f"- {_esc(it.name)}")
        else:
            st.caption("No matching study TLF table routed here.")
    st.markdown('<div class="pip-csrhead">11.5.6&nbsp;&nbsp;EFFICACY CONCLUSIONS</div>',
                unsafe_allow_html=True)
    _render_evidence_blocks(s11.get("11.5.6") or [])


def _csr_section95_view(r: ExtractionResult, page) -> None:
    """CSR §9.5 Efficacy and Safety Variables — the PROTOCOL narrative lifted verbatim:
    §9.5.1 measurements assessed (efficacy + safety), §9.5.2 appropriateness (explicit rationale or
    a NOT_STATED note), §9.5.3 efficacy variables (endpoints). The SAP's statistical analysis stays
    under §9.5.1 and the result tables live under §14 / §12."""
    st.markdown(
        '<div class="pip-prov">Section 9.5 <b>Efficacy and Safety Variables</b> — the protocol '
        "narrative: <b>9.5.1</b> the efficacy/safety measurements assessed (above the Schedule of "
        "Assessments), <b>9.5.2</b> appropriateness of measurements (only where the protocol states "
        "it), <b>9.5.3</b> the efficacy variables / endpoints. Lifted verbatim by direct-heading "
        "match; the SAP analysis (§9.5.1) and the result tables (§14 / §12) are separate.</div>",
        unsafe_allow_html=True,
    )
    if page is None:
        st.info("Build the protocol CSR pages first (use the button above).")
        return
    s95 = getattr(page, "section95", {}) or {}
    for num, title in [("9.5.1", "Efficacy and Safety Measurements Assessed"),
                       ("9.5.2", "Appropriateness of Measurements"),
                       ("9.5.3", "Efficacy Variables")]:
        st.markdown(f'<div class="pip-csrhead">{num}&nbsp;&nbsp;{_esc(title.upper())}</div>',
                    unsafe_allow_html=True)
        # §9.5.3 shows the UNIFIED variable model (Protocol + SAP + TLF) when available.
        if num == "9.5.3":
            model = st.session_state.get("csr_95_model") or []
            if model:
                _render_s95_model(model)
                continue
        blocks = s95.get(num) or []
        if not blocks:
            st.caption("No matching protocol section found. "
                       + ("The efficacy variables may appear under 9.5.1 instead."
                          if num == "9.5.3" else
                          "The measurements may appear under 9.5.3 (endpoints) instead."
                          if num == "9.5.1" else ""))
            continue
        if not _render_evidence_blocks(blocks):
            st.caption("—")


def _render_s95_model(model) -> None:
    """§9.5.3 unified efficacy-variable model: each variable with its protocol definition, SAP
    analysis (HOW), and linked TLF tables/figures (WHERE) — the reviewer can remove a wrongly-linked
    output (✕) or add another TLF table/figure. Edits update the model the export uses."""
    tlf = st.session_state.get("csr_tlf_built", []) or []
    figs = st.session_state.get("csr_figures", []) or []
    _order = {"PRIMARY": 0, "SECONDARY": 1, "EXPLORATORY": 2, "OTHER": 3}
    for vi, v in enumerate(sorted(model, key=lambda x: (_order.get(x.classification, 3),
                                                        x.name.lower()))):
        st.markdown(f"**{_esc(v.name)}**  ·  _{v.classification}_"
                    + ("  ·  ⚠ no related TLF" if v.status == "NO_RELATED_TLF_FOUND" else "")
                    + ("  ·  ⚠ SOURCE CONFLICT" if v.status == "SOURCE_CONFLICT" else ""))
        if v.status == "SOURCE_CONFLICT" and getattr(v, "conflict_note", ""):
            st.warning(v.conflict_note, icon="⚠️")
        if v.definition:
            st.caption(f"Definition (protocol): {v.definition}")
        if v.sap_analysis:
            pop = f"  ·  population: {v.sap_population}" if v.sap_population else ""
            st.caption(f"Analysis (SAP): {v.sap_analysis}{pop}")
        for li, t in enumerate(list(v.related_tables) + list(v.related_figures)):
            c1, c2 = st.columns([9, 1])
            note = f" · <i>{_esc(getattr(t, 'note', '') or '')}</i>" if getattr(t, "note", "") else ""
            c1.markdown(f"<div style='font-size:.85rem'>{t.kind.title()} — "
                        f"{_esc(t.name)} <span style='color:#888'>({t.relationship})</span>{note}"
                        "</div>", unsafe_allow_html=True)
            if c2.button("✕", key=f"s95rm_{vi}_{li}", help="Unlink this output"):
                if t in v.related_tables:
                    v.related_tables.remove(t)
                elif t in v.related_figures:
                    v.related_figures.remove(t)
                st.rerun()
        # add another TLF table / figure to this variable
        import csr_section95_model as _m
        opts = {f"T · {getattr(it,'name','')[:70]}": ("TABLE", it) for it in tlf}
        opts.update({f"F · {getattr(f,'caption', getattr(f,'title',''))[:70]}": ("FIGURE", f)
                     for f in figs})
        with st.popover("➕ Link a table/figure"):
            sel = st.multiselect("TLF outputs", list(opts), key=f"s95add_{vi}",
                                  label_visibility="collapsed", placeholder="Search TLF…")
            if st.button("Link selected", key=f"s95addbtn_{vi}", disabled=not sel):
                for lbl in sel:
                    kind, obj = opts[lbl]
                    rel = _m._rel(v.classification)
                    if kind == "TABLE":
                        v.related_tables.append(_m.TLFLink("TABLE", getattr(obj, "name", ""),
                                                           rel, key=getattr(obj, "key", "")))
                    else:
                        v.related_figures.append(_m.TLFLink(
                            "FIGURE", getattr(obj, "caption", getattr(obj, "title", "")),
                            rel, key=getattr(obj, "figure_id", "")))
                if v.related_tables or v.related_figures:
                    v.status = "VALIDATED"
                st.rerun()
        st.markdown("<hr style='margin:5px 0;border:none;border-top:1px solid #eee'>",
                    unsafe_allow_html=True)


def _csr_soa_view(r: ExtractionResult, soa) -> None:
    """CSR Section 9.5.1 Schedule of Assessments — the protocol's own SoA / Study Procedure
    Overview table (procedures x visits, X marks + footnotes), kept as an image so the grid's
    merged/rotated cells and superscripts stay faithful. Replaces the template placeholder."""
    st.markdown(
        '<div class="pip-prov">Section 9.5.1 <b>Efficacy and Safety Measurements Assessed</b> — '
        "the protocol's Schedule of Assessments (Schedule of Activities / Study Procedure "
        "Overview / Visit evaluation schedule) table replaces the template's empty placeholder.</div>",
        unsafe_allow_html=True,
    )
    if soa is None or not getattr(soa, "markdown", "").strip():
        st.warning("No Schedule of Assessments table was found in this protocol (it may be a "
                   "borderless grid the detector can't read, or under an unusual heading).",
                   icon="⚠️")
        _csr_write_box("9.5.1", "Efficacy and Safety Measurements Assessed",
                       populated=False, suffix="soa")
        return
    st.markdown(soa.markdown, unsafe_allow_html=True)


def _csr_objectives_view(r: ExtractionResult, obj) -> None:
    """CSR Section 8 Study Objectives, lifted from the protocol's objectives section
    (primary/secondary/other, with any Objective|Endpoint table or figure preserved)."""
    st.markdown(
        '<div class="pip-prov">Section 8 <b>Study Objectives</b>, lifted from the protocol\'s '
        "own objectives section (Study Objectives / Objectives and endpoints / OBJECTIVES / "
        "Primary and Secondary Objectives) — with any table or figure kept as-is.</div>",
        unsafe_allow_html=True,
    )
    if obj is None or not getattr(obj, "markdown", "").strip():
        st.warning("No objectives section was found under a recognised heading in this protocol "
                   "(some protocols state objectives only in the synopsis — see §2).", icon="⚠️")
        _csr_write_box("8", "Study Objectives", populated=False, suffix="obj")
        return
    st.markdown(obj.markdown, unsafe_allow_html=True)
    slug = _protocol_slug(r)
    st.download_button("Download Study Objectives (Markdown)", obj.markdown,
                       f"{slug}_CSR_study_objectives.md", "text/markdown",
                       use_container_width=True)


def _csr_introduction_view(r: ExtractionResult, page) -> None:
    """CSR Section 7 Introduction, lifted from the protocol's Introduction / Background section."""
    st.markdown(
        '<div class="pip-prov">Section 7 <b>Introduction</b>, lifted from the protocol\'s own '
        "Introduction / Background / Background Information section (whichever it uses).</div>",
        unsafe_allow_html=True,
    )
    found = page.introduction.filled
    st.markdown(
        f'<div class="pip-chips" style="margin-bottom:8px;">'
        f'<span class="pip-chip {"k" if found else ""}">Introduction '
        f'{"✓ from protocol" if found else "not found"}</span></div>',
        unsafe_allow_html=True,
    )
    if not found:
        st.warning("No Introduction/Background section was found under a recognised heading in "
                   "this protocol — enter §7 manually.", icon="⚠️")
        _csr_write_box("7.1", "Therapeutic area", populated=False, suffix="intro")
        _csr_write_box("7.2", "Rationale for the Study", populated=False, suffix="intro")
    components.html(csr_builder.render_introduction_html(page), height=620, scrolling=True)
    slug = _protocol_slug(r)
    st.download_button(
        "Download Introduction (Markdown)", csr_builder.render_introduction_markdown(page),
        f"{slug}_CSR_introduction.md", "text/markdown", use_container_width=True)


def _csr_data_quality_view(r: ExtractionResult, page) -> None:
    """CSR Section 9.6 Data Quality Assurance, lifted from the protocol's own
    quality-control / monitoring / data-management section."""
    st.markdown(
        '<div class="pip-prov">Section 9.6 <b>Data Quality Assurance</b>, lifted from the '
        "protocol's quality control/assurance, monitoring and data-management section.</div>",
        unsafe_allow_html=True,
    )
    dq = page.data_quality
    st.markdown(
        f'<div class="pip-chips" style="margin-bottom:8px;">'
        f'<span class="pip-chip {"k" if dq.filled else ""}">Data Quality Assurance '
        f'{"✓ from protocol" if dq.filled else "not found"}</span></div>',
        unsafe_allow_html=True,
    )
    if not dq.filled:
        st.warning(
            "No Data Quality Assurance section was found under a recognised heading "
            "(Data Quality Assurance, Quality Control and Quality Assurance, Database "
            "management and quality control, Data Safety Monitoring, Quality Control/"
            "Assurance Procedures, or a standalone Quality Control/Assurance heading).",
            icon="⚠️",
        )
        _csr_write_box("9.6", "Data Quality Assurance", populated=False, suffix="dq")

    components.html(csr_builder.render_data_quality_html(page), height=620, scrolling=True)

    slug = _protocol_slug(r)
    d1, d2 = st.columns(2)
    try:
        d1.download_button(
            "Download Data Quality Assurance (PDF)",
            csr_builder.render_data_quality_pdf(page),
            f"{slug}_CSR_data_quality.pdf", "application/pdf",
            type="primary", use_container_width=True,
        )
    except Exception as e:
        d1.caption(f"PDF failed: {e}")
    d2.download_button(
        "Download Markdown",
        csr_builder.render_data_quality_markdown(page),
        f"{slug}_CSR_data_quality.md", "text/markdown",
        use_container_width=True,
    )


def _csr_manual_form(r: ExtractionResult, page, mkey: str, manual: dict) -> None:
    """Manual entry for values that live outside the protocol.

    Split deliberately: the fields a protocol cannot supply come first, because
    those are the ones the writer MUST source elsewhere. Corrections to what the
    model read are available too, but folded away so they do not compete for
    attention with the genuine gaps.
    """
    st.markdown(
        '<div class="pip-sec" style="margin-top:18px;">Complete from external sources</div>',
        unsafe_allow_html=True,
    )

    todo_keys = [k for k in csr_builder.FIELD_LABELS
                 if page.get(k).source in (csr_builder.SRC_TODO, csr_builder.SRC_MANUAL)]
    done_keys = [k for k in csr_builder.FIELD_LABELS if k not in todo_keys]

    with st.form(f"csr_form_{r.document_id}"):
        edits: dict[str, str] = {}

        for key in todo_keys:
            label = csr_builder.FIELD_LABELS[key]
            hint = csr_builder.EXTERNAL_HINTS.get(key, "Not stated in the protocol")
            cur = manual.get(key, "")
            if key in csr_builder.MULTILINE:
                edits[key] = st.text_area(label, value=cur, help=hint, height=80,
                                          key=f"csrin_{r.document_id}_{key}")
            else:
                edits[key] = st.text_input(label, value=cur, help=hint,
                                           placeholder=hint,
                                           key=f"csrin_{r.document_id}_{key}")

        if done_keys:
            with st.expander("Correct a value read from the protocol", expanded=False):
                st.caption(
                    "These were extracted from the document. Type here only to "
                    "override; clear a box to restore the protocol's own wording."
                )
                for key in done_keys:
                    label = csr_builder.FIELD_LABELS[key]
                    extracted_val = page.extracted.get(key)
                    shown = manual.get(key, "")
                    ph = (extracted_val.value[:120] if extracted_val else "")
                    if key in csr_builder.MULTILINE:
                        edits[key] = st.text_area(label, value=shown, placeholder=ph, height=80,
                                                  key=f"csrin_{r.document_id}_{key}")
                    else:
                        edits[key] = st.text_input(label, value=shown, placeholder=ph,
                                                   key=f"csrin_{r.document_id}_{key}")

        a1, a2 = st.columns([1, 1])
        apply_it = a1.form_submit_button("Apply to title page", type="primary",
                                         use_container_width=True)
        clear_it = a2.form_submit_button("Clear manual entries", use_container_width=True)

    if apply_it:
        st.session_state[mkey] = {k: v for k, v in edits.items() if (v or "").strip()}
        st.rerun()
    if clear_it:
        st.session_state[mkey] = {}
        st.rerun()


# (fmt -> title, mime, short badge label, format-colour class) for the Package screen.
_EXPORT_FMT = {
    "markdown":    ("Markdown", "text/markdown", "MD", "fx-md"),
    "json":        ("JSON — full provenance", "application/json", "JSON", "fx-json"),
    "segment_pdf": ("Segment PDFs — one per section", "application/pdf", "PDF", "fx-pdf"),
    "csv":         ("Table CSVs", "text/csv", "CSV", "fx-csv"),
}


def _file_card_html(name: str, size_kb: float, badge: str, fx: str) -> str:
    """One downloadable file rendered as a file-manager row: a format-coloured icon square,
    the filename, and its type + size."""
    return (
        f'<div class="pip-fcard"><span class="ic {fx}">{badge}</span>'
        f'<span class="fmeta"><span class="fn">{_esc(name)}</span>'
        f'<span class="fsz">{badge} · {size_kb:.1f} KB</span></span></div>'
    )


def _exports(r: ExtractionResult) -> None:
    slug = _protocol_slug(r)

    z = next((e for e in r.exports if e.fmt == "zip"), None)
    if z:
        st.markdown('<div class="pip-sec">Complete package</div>', unsafe_allow_html=True)
        # Name the download after the protocol, not the generic artifact name --
        # a folder of "extraction_package.zip" files is unfileable.
        zip_name = f"{slug}_extraction_package.zip"
        chips = "".join(f"<span>{c}</span>" for c in
                        ("Markdown", "JSON", "Segment PDFs", "Table CSVs",
                         "Figures", "Coverage report"))
        st.markdown(
            f'<div class="pip-pkg"><span class="picon">{_svg("download")}</span>'
            f'<span class="pm"><span class="pt">{_esc(zip_name)}</span>'
            f'<span class="psz">ZIP archive · {z.size_bytes / 1024:.0f} KB · '
            "everything below, in one download</span>"
            f'<span class="pcon">{chips}</span></span></div>',
            unsafe_allow_html=True,
        )
        st.download_button(
            f"⬇  Download complete package  ·  {z.size_bytes / 1024:.0f} KB",
            z.data, zip_name, "application/zip",
            type="primary", use_container_width=True,
        )
        st.divider()

    st.markdown('<div class="pip-sec">Section-by-section</div>', unsafe_allow_html=True)
    any_files = False
    for fmt, (title, mime, badge, fx) in _EXPORT_FMT.items():
        items = [e for e in r.exports if e.fmt == fmt]
        if not items:
            continue
        any_files = True
        st.markdown(
            f'<div class="pip-grouphead"><span class="gi {fx}">{badge}</span>'
            f'<span class="gt">{title}</span>'
            f'<span class="gc">· {len(items)} file(s)</span></div>',
            unsafe_allow_html=True,
        )
        for e in items:
            fc, bc = st.columns([7, 1.7], vertical_alignment="center")
            fc.markdown(_file_card_html(e.filename, e.size_bytes / 1024, badge, fx),
                        unsafe_allow_html=True)
            bc.download_button("⬇  Download", e.data, e.filename, mime,
                               key=f"ex_{e.fmt}_{e.filename}", use_container_width=True)
    if not any_files:
        st.markdown('<div class="pip-empty">No section files were produced for this document.</div>',
                    unsafe_allow_html=True)

    md = next((e for e in r.exports if e.fmt == "markdown"), None)
    if md:
        st.write("")
        with st.expander("Preview Markdown"):
            st.code(md.data.decode("utf-8")[:9000], language="markdown")


# ========================================================================== qa
def _qa(r: ExtractionResult) -> None:
    # Summary dashboard: turn the raw tables below into a "screen" with the headline numbers.
    issues = (r.qa or {}).get("issues", [])
    pages = r.pages or []
    avg_cov = (sum(p.coverage for p in pages) / len(pages)) if pages else 0.0
    avg_conf = (sum(p.confidence for p in pages) / len(pages)) if pages else 0.0
    n_regions = sum(len(p.regions) for p in pages)
    cov_cls = "" if avg_cov >= 99.99 else "alert"
    stats = [
        ("Pages processed", f"{r.page_count}", ""),
        ("Avg coverage", f"{avg_cov:.0f}%", cov_cls),
        ("Avg confidence", f"{avg_conf:.0f}%", ""),
        ("Regions", f"{n_regions}", ""),
        ("To review", f"{r.review_count}", "alert" if r.review_count else ""),
        ("QA issues", f"{len(issues)}", "alert" if issues else ""),
    ]
    cells = "".join(
        f'<div class="pip-stat"><div class="lab">{lab}</div>'
        f'<div class="val"{" style=color:#d18e00" if cls else ""}>{val}</div></div>'
        for lab, val, cls in stats
    )
    st.markdown(f'<div class="pip-stats" style="grid-template-columns:repeat(6,1fr);">'
                f'{cells}</div>', unsafe_allow_html=True)

    st.markdown('<div class="pip-sec">Per-page coverage</div>', unsafe_allow_html=True)
    st.dataframe(
        [
            {
                "Page": p.number,
                "Kind": p.kind,
                "Coverage %": round(p.coverage, 2),
                "Confidence %": round(p.confidence, 1),
                "Regions": len(p.regions),
                "Text %": p.coverage_detail.get("text"),
                "Tables %": p.coverage_detail.get("tables"),
                "Images %": p.coverage_detail.get("images"),
                "Orphans recovered": p.coverage_detail.get("orphans_recovered", 0),
            }
            for p in r.pages
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.markdown(
        f'<div class="pip-sec" style="margin-top:16px;">Quality assurance — '
        f"{len(issues)} issue(s)</div>",
        unsafe_allow_html=True,
    )
    if not issues:
        st.markdown(
            '<div class="pip-empty" style="color:#16a34a;background:#f0fdf4;'
            'border-color:#bbf7d0;">No duplicates, orphan captions, failed regions '
            "or coverage gaps.</div>",
            unsafe_allow_html=True,
        )
    else:
        st.dataframe(issues, use_container_width=True, hide_index=True)

    if r.metadata:
        st.markdown(
            '<div class="pip-sec" style="margin-top:16px;">Document metadata</div>',
            unsafe_allow_html=True,
        )
        st.dataframe(
            [{"Field": k.replace("_", " ").title(), "Value": v}
             for k, v in r.metadata.items() if v],
            use_container_width=True,
            hide_index=True,
        )
