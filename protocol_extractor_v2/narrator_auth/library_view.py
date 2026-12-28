"""Study Library table (design: Narrator_AI_library_mockup.png). Administrators see every file
and can narrow to their own or one uploader; users see only the files they own."""
from __future__ import annotations

import html

_TYPE_LABEL = {"protocol": "Protocol", "sap": "SAP", "tlf": "TLF"}
_AVATAR = ("#0e7490", "#7c3aed", "#b45309", "#4f46e5", "#be185d", "#15803d")

CSS = """<style>
.nl-tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:6px 0 14px}
.nl-tile{background:#fff;border:1px solid #e3e6ef;border-radius:12px;padding:14px 16px}
.nl-tile small{color:#5b6478;font-size:13px}.nl-tile b{display:block;font-size:22px;color:#14164a;margin-top:2px}
.nl-info{background:#eef0ff;border:1px solid #dcdffd;color:#2d2a8c;border-radius:10px;padding:10px 14px;margin:4px 0 12px;font-size:13.5px}
.nl-tbl{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e3e6ef;border-radius:12px;overflow:hidden}
.nl-tbl th{text-align:left;font-size:12.5px;color:#5b6478;font-weight:600;padding:11px 14px;border-bottom:1px solid #e3e6ef;background:#fafbfd;white-space:nowrap}
.nl-tbl td{padding:12px 14px;border-bottom:1px solid #eef0f5;vertical-align:middle;font-size:14px}
.nl-tbl tr:last-child td{border-bottom:0}
.nl-doc b{display:block;color:#0f172a}.nl-doc small{color:#5b6478;font-size:12.5px}
.nl-study{font-weight:600;color:#14164a;white-space:nowrap}
.nl-kind{font-size:12.5px;font-weight:600;padding:3px 8px;border-radius:6px;background:#f1f3f9;color:#3a4160;white-space:nowrap}
.nl-who{display:flex;align-items:center;gap:8px;white-space:nowrap}
.nl-av{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;color:#fff;font-size:11px;font-weight:600}
.nl-pill{display:inline-block;padding:3px 9px;border-radius:999px;font-size:12.5px;font-weight:600;white-space:nowrap}
.nl-ok{background:#e7f7ec;color:#16a34a}.nl-warn{background:#fdf1dd;color:#b45309}
.nl-open{display:inline-block;padding:6px 12px;border-radius:8px;border:1px solid #e3e6ef;color:#2b3150!important;font-weight:600;font-size:13px;text-decoration:none!important}
.nl-muted{color:#5b6478;white-space:nowrap}
</style>"""


def _e(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def _type_label(t) -> str:
    t = (t or "").strip().lower()
    return _TYPE_LABEL.get(t, t.upper() if len(t) <= 4 else t.title()) or "Document"


def _initials(name: str) -> str:
    parts = [p for p in (name or "?").replace(".", " ").replace("_", " ").split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


def filter_rows(rows, *, user, scope: str = "everyone", uploaded_by: str = "", doc_type: str = "",
                query: str = "") -> list:
    out = list(rows)
    if user is not None and not user.is_admin:
        out = [r for r in out if user.username in (r.get("owners") or [])]
    elif scope == "mine" and user is not None:
        out = [r for r in out if user.username in (r.get("owners") or [])]
    if uploaded_by:
        out = [r for r in out if r.get("uploaded_by") == uploaded_by]
    if doc_type:
        out = [r for r in out if (r.get("document_type") or "").lower() == doc_type.lower()]
    q = (query or "").strip().lower()
    if q:
        out = [r for r in out if q in " ".join(str(r.get(k) or "") for k in
                                               ("filename", "protocol_number", "sponsor", "document_type",
                                                "uploaded_by")).lower()]
    return out


def visible_jobs(jobs, owned_hashes) -> list:
    """Extraction-job rows a user may see: their own files only (owned_hashes None = all, admins)."""
    if owned_hashes is None:
        return list(jobs)
    return [j for j in jobs if j.get("source_sha256") in owned_hashes]


def stats(rows) -> dict:
    return {"documents": len(rows),
            "studies": len({r.get("protocol_number") for r in rows if r.get("protocol_number")}),
            "pages_to_review": sum(int(r.get("review_count") or 0) for r in rows)}


def tiles_html(s: dict) -> str:
    return ("<div class='nl-tiles'>"
            f"<div class='nl-tile'><small>Documents</small><b>{s['documents']}</b></div>"
            f"<div class='nl-tile'><small>Studies</small><b>{s['studies']}</b></div>"
            f"<div class='nl-tile'><small>Pages waiting for review</small><b>{s['pages_to_review']}</b></div></div>")


def table_html(rows, *, user) -> str:
    show_owner = user is None or user.is_admin
    head = ("<tr><th>Document</th><th>Study</th><th>Type</th>"
            + ("<th>Uploaded by</th>" if show_owner else "") + "<th>Uploaded</th><th>Review</th><th></th></tr>")
    body = []
    for r in rows:
        who = r.get("uploaded_by") or ""
        color = _AVATAR[sum(map(ord, who)) % len(_AVATAR)] if who else "#9ca3af"
        n = int(r.get("review_count") or 0)
        pill = (f"<span class='nl-pill nl-warn'>{n} page{'s' if n != 1 else ''} to review</span>" if n
                else "<span class='nl-pill nl-ok'>Ready</span>")
        owner = (f"<td><div class='nl-who'><span class='nl-av' style='background:{color}'>{_e(_initials(who))}</span>"
                 f"{_e(who or '—')}</div></td>") if show_owner else ""
        body.append(
            "<tr>"
            f"<td class='nl-doc'><b>{_e(r.get('filename') or r.get('protocol_number'))}</b>"
            f"<small>{int(r.get('page_count') or 0)} pages</small></td>"
            f"<td class='nl-study'>{_e(r.get('protocol_number') or '—')}</td>"
            f"<td><span class='nl-kind'>{_e(_type_label(r.get('document_type')))}</span></td>"
            f"{owner}<td class='nl-muted'>{_e(r.get('created_at'))}</td><td>{pill}</td>"
            f"<td><a class='nl-open' href='?open={_e(r.get('id'))}' target='_self'>Open</a></td></tr>")
    return f"<table class='nl-tbl'>{head}{''.join(body)}</table>"


def render(rows, *, user) -> None:
    """Draw the library for `user` (None = local/no sign-in context: behaves like an admin)."""
    import streamlit as st
    is_admin = user is None or user.is_admin
    st.markdown(CSS + tiles_html(stats(rows)), unsafe_allow_html=True)
    scope, who = "everyone", ""
    cols = st.columns([1.3, 2.6, 1.4, 1.1]) if is_admin else st.columns([3.9, 1.1])
    if is_admin:
        with cols[0]:
            pick = st.segmented_control("Show", ["Everyone's files", "My files"], default="Everyone's files",
                                        key="nl_scope", label_visibility="collapsed")
            scope = "mine" if pick == "My files" else "everyone"
    with cols[1 if is_admin else 0]:
        q = st.text_input("Search", key="nl_search", label_visibility="collapsed",
                          placeholder="Search by file name, study or protocol number")
    if is_admin:
        uploaders = sorted({r.get("uploaded_by") for r in rows if r.get("uploaded_by")})
        with cols[2]:
            who = st.selectbox("Uploaded by", ["All users"] + uploaders, key="nl_who",
                               label_visibility="collapsed")
            who = "" if who == "All users" else who
    types = sorted({(r.get("document_type") or "").lower() for r in rows if r.get("document_type")})
    with cols[-1]:
        t = st.selectbox("Type", ["All types"] + [_type_label(x) for x in types], key="nl_type",
                         label_visibility="collapsed")
        t = "" if t == "All types" else next((x for x in types if _type_label(x) == t), "")
    shown = filter_rows(rows, user=user, scope=scope, uploaded_by=who, doc_type=t, query=q)
    if is_admin and user is not None:
        n_users = len({u for r in rows for u in (r.get("owners") or [])})
        st.markdown(f"<div class='nl-info'>You see files from all {n_users} user{'s' if n_users != 1 else ''} "
                    "because you're an administrator. Other users see only the files they uploaded.</div>",
                    unsafe_allow_html=True)
    if not shown:
        st.markdown("<div class='pip-empty'>No documents match. Clear the search or filters, "
                    "or upload a new study from Intake.</div>", unsafe_allow_html=True)
        return
    st.markdown(table_html(shown, user=user), unsafe_allow_html=True)
    st.caption(f"Showing {len(shown)} of {len(rows)} documents")
    if is_admin and user is not None:
        _change_owner_panel(shown)


def _change_owner_panel(rows) -> None:
    import streamlit as st
    from pip_api.db.base import session_scope
    from . import accounts, ownership
    with st.expander("Change owner…"):
        with session_scope() as db:
            people = accounts.list_accounts(db)
        docs = {f"{r.get('filename')} ({r.get('uploaded_by') or 'no owner'})": r["id"] for r in rows}
        names = {f"{p['full_name']} ({p['username']})": p["user_id"] for p in people if p["status"] != "off"}
        d = st.selectbox("Document", list(docs), key="nl_co_doc")
        u = st.selectbox("New owner", list(names), key="nl_co_user")
        if st.button("Change owner", key="nl_co_go"):
            import uuid
            from .context import current_user
            me = current_user()
            with session_scope() as db:
                ownership.change_owner(db, uuid.UUID(str(docs[d])), names[u], actor_id=me.user_id if me else None)
            st.success(f"{u} now owns {d.split(' (')[0]}.")
            st.rerun()
