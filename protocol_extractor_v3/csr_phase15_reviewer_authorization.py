"""Phase 15 reviewer authorization.

Streamlit provides ``st.login`` / ``st.user`` for OpenID Connect. This app has no
``[auth]`` secrets and Authlib is not installed, so that mechanism is not operational.
A typed name is not a session. Identity promotion stays blocked.
"""
from __future__ import annotations

import html
import importlib.util
import json
import time
from pathlib import Path

import csr_phase14_reviewer_adjudication as phase14

PHASE15_VERSION = "CSR_PHASE15_REVIEWER_AUTHORIZATION_V1"
REVIEWER_ROLE = "evidence_identity_reviewer"
READ_ONLY = "READ_ONLY"
REQUIRED_OIDC_SETTINGS = (
    "redirect_uri", "cookie_secret", "client_id", "client_secret", "server_metadata_url",
)
QUEUE_PATH = phase14.QUEUE_PATH
_SECRET_CANDIDATES = (
    Path(__file__).resolve().parent / ".streamlit" / "secrets.toml",
    Path.home() / ".streamlit" / "secrets.toml",
)


def _auth_section_lines(text: str) -> list[tuple[str, str]]:
    """Return keys and raw values from [auth] sections. Callers must not log the values."""
    section = ""
    rows = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if section != "auth" and not section.startswith("auth."):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        rows.append((key.strip(), value.strip()))
    return rows


def oidc_setting_status(text: str | None = None) -> dict:
    """Classify required OIDC settings as absent, empty, or present. Values are not returned."""
    states = {key: "absent" for key in REQUIRED_OIDC_SETTINGS}
    redirect = "absent"
    if not text:
        return {"settings": states, "redirect_uri": redirect}
    for key, value in _auth_section_lines(text):
        bare = value.strip().strip('"').strip("'")
        if key in states:
            states[key] = "present" if bare else "empty"
        if key == "redirect_uri":
            if not bare:
                redirect = "empty"
            elif bare.endswith("/oauth2callback"):
                redirect = "configured"
            else:
                redirect = "missing_oauth2callback"
    return {"settings": states, "redirect_uri": redirect}


def _configured_text() -> str:
    chunks = []
    for path in _SECRET_CANDIDATES:
        if not path.exists():
            continue
        try:
            chunks.append(path.read_text(encoding="utf-8"))
        except OSError:
            continue
    return "\n".join(chunks)


def auth_configuration_status() -> dict:
    """Report whether Streamlit OIDC can run. Do not read secret values into the result."""
    inspected = oidc_setting_status(_configured_text())
    settings = inspected["settings"]
    complete = all(state == "present" for state in settings.values()) and inspected["redirect_uri"] == "configured"
    authlib_installed = importlib.util.find_spec("authlib") is not None
    operational = complete and authlib_installed
    missing = [key for key, state in settings.items() if state != "present"]
    if inspected["redirect_uri"] != "configured" and "redirect_uri" not in missing:
        missing.append("redirect_uri_oauth2callback")
    if not authlib_installed:
        missing.append("authlib")
    blocker = None if operational else (
        "OIDC submissions are disabled. Configuration is incomplete. Missing: "
        + ", ".join(missing)
        + ". No provider registration is available, and a typed reviewer name is not accepted."
    )
    return {
        "version": PHASE15_VERSION,
        "supported_mechanism": "streamlit_oidc",
        "streamlit_login_api": True,
        "authlib_installed": authlib_installed,
        "auth_secrets_configured": complete,
        "oidc_settings": settings,
        "redirect_uri": inspected["redirect_uri"],
        "operational": operational,
        "review_mode": "AUTHORIZED" if operational else READ_ONLY,
        "permitted_role": REVIEWER_ROLE,
        "enforcement_point": "persist_mapping",
        "identity_promotion_enabled": False,
        "blocker": blocker,
    }


def principal_from_claims(claims, *, now: int) -> dict | None:
    """Accept an OIDC claim set. A name string is not a principal."""
    if not isinstance(claims, dict):
        return None
    if claims.get("is_logged_in") is not True:
        return None
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        return None
    if "reviewer_name" in claims or "typed_name" in claims:
        return None
    roles = claims.get("roles")
    if isinstance(roles, str):
        roles = [roles]
    if not isinstance(roles, list) or REVIEWER_ROLE not in roles:
        return None
    exp = claims.get("exp")
    if not isinstance(exp, int) or exp <= int(now):
        return None
    return {
        "reviewer_identity": subject,
        "source": "streamlit_oidc",
        "role": REVIEWER_ROLE,
        "expires_at": exp,
    }


def read_streamlit_user():
    """Return the signed-in Streamlit user claims, or None when no session exists."""
    try:
        import streamlit as st
        user = st.user
        logged_in = bool(getattr(user, "is_logged_in", False))
    except Exception:
        return None
    if not logged_in:
        return None
    claims = {"is_logged_in": True}
    try:
        keys = list(user)
    except Exception:
        return None
    for key in keys:
        if key == "tokens":
            continue
        try:
            claims[key] = user[key]
        except Exception:
            continue
    return claims


def authenticated_reviewer(*, now: int | None = None):
    """Resolve the current reviewer. Returns None when OIDC is not operational."""
    if not auth_configuration_status()["operational"]:
        return None
    claims = read_streamlit_user()
    if claims is None or now is None:
        return None
    return principal_from_claims(claims, now=now)


def persist_mapping(queue: dict, ledger: dict, submission: dict, claims, *, now: int, ledger_path: Path | None = None, session_source: str = "production") -> dict:
    """Persist a mapping decision only for an authorized, unexpired session.

    Production calls stay read-only until OIDC is configured. Tests pass
    ``session_source="claim-set"`` with an OIDC claim mapping. A typed name is still rejected.
    The evidence registry is not opened. Identity status is not changed.
    """
    if isinstance(submission, dict):
        submission = {
            "evidence_id": submission.get("evidence_id"),
            "mapping_decision": submission.get("mapping_decision"),
            "identity_decision": submission.get("identity_decision"),
            "rationale": submission.get("rationale"),
        }
    else:
        submission = {}
    principal = None
    if session_source == "claim-set" or auth_configuration_status()["operational"]:
        principal = principal_from_claims(claims, now=now)
    if principal is None:
        result = phase14.apply_decision(queue, ledger, submission, reviewer=None, timestamp=None)
        result["persisted"] = False
        result["review_mode"] = READ_ONLY
        return result
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(now)))
    result = phase14.apply_decision(
        queue,
        ledger,
        submission,
        reviewer={"reviewer_identity": principal["reviewer_identity"], "source": principal["source"]},
        timestamp=stamp,
    )
    result["persisted"] = False
    result["review_mode"] = "AUTHORIZED_SESSION"
    if result.get("applied") and result.get("reason") != "IDEMPOTENT_REPLAY" and ledger_path is not None:
        existing = []
        if ledger_path.exists():
            existing = json.loads(ledger_path.read_text(encoding="utf-8")).get("records") or []
        record = {
            "evidence_id": result.get("evidence_id"),
            "mapping_decision": submission.get("mapping_decision"),
            "identity_decision": None,
            "identity_status": phase14.UNASSESSED,
            "rationale": submission.get("rationale"),
            "reviewer_identity": principal["reviewer_identity"],
            "timestamp": stamp,
            "source_pdf_sha256": next(
                (item.get("source_pdf_sha256") for item in queue.get("candidates") or [] if item.get("evidence_id") == submission.get("evidence_id")),
                None,
            ),
            "audit_record_id": result.get("audit_record_id"),
            "policy_rule": result.get("policy_rule"),
        }
        existing.append(record)
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        ledger_path.write_text(json.dumps({"records": existing}, indent=2), encoding="utf-8")
        result["persisted"] = True
    return result


def review_cards(queue: dict) -> list[dict]:
    """Fields the isolated review screen must show. No PDF and no registry access."""
    cards = []
    for item in queue.get("candidates") or []:
        image = item.get("source_page_image")
        cards.append({
            "evidence_id": item.get("evidence_id"),
            "document_name": item.get("document_name"),
            "source_pdf_sha256": item.get("source_pdf_sha256"),
            "source_page": item.get("source_page"),
            "image_path": image,
            "image_exists": bool(image and Path(str(image)).exists()),
            "visible_table_labels": list(item.get("visible_table_labels") or []),
            "mapped_table_label": item.get("mapped_table_label"),
            "visible_identity_text": list(item.get("visible_identity_text") or []),
            "provenance": dict(item.get("provenance") or {}),
            "phase13_review_outcome": item.get("phase13_review_outcome"),
            "ambiguous_candidate": bool(item.get("ambiguous_candidate")),
            "identity_status": item.get("identity_status"),
            "decision_status": item.get("decision_status"),
            "mapping_observation_only": bool(item.get("mapping_observation_only")),
        })
    return cards


def isolated_review_html(queue: dict) -> str:
    """Render the queue to HTML for the isolated preview. This is not a browser session."""
    parts = [
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>Identity review queue</title></head><body>",
        "<h1>Oncology table identity</h1>",
        "<p>Read-only. An authorized reviewer session is not operational. CSR status remains REVIEW_REQUIRED.</p>",
    ]
    for card in review_cards(queue):
        labels = ", ".join(card["visible_table_labels"]) or "No supplementary title on this page"
        identity = ", ".join(card["visible_identity_text"]) or "none on this page"
        provenance = html.escape(json.dumps(card["provenance"], ensure_ascii=False))
        image = ""
        if card["image_exists"]:
            image = f'<img alt="source page {card["source_page"]}" src="{html.escape(str(card["image_path"]))}">'
        note = "Ambiguous. Row order is not evidence." if card["ambiguous_candidate"] else ""
        if card["mapping_observation_only"]:
            note = (note + " The 6a label is a mapping observation.").strip()
        parts.append(
            f'<article data-evidence-id="{html.escape(str(card["evidence_id"]))}">'
            f"<h2>{html.escape(str(card['evidence_id']))} · page {html.escape(str(card['source_page']))}</h2>"
            f"<p>PDF {html.escape(str(card['document_name'] or ''))}</p>"
            f"<p>SHA-256 {html.escape(str(card['source_pdf_sha256'] or ''))}</p>"
            f"<p>Visible label: {html.escape(labels)}</p>"
            f"<p>Mapped label: {html.escape(str(card['mapped_table_label'] or ''))}</p>"
            f"<p>Visible identity text: {html.escape(identity)}</p>"
            f"<p>Provenance: {provenance}</p>"
            f"<p>Phase 13: {html.escape(str(card['phase13_review_outcome'] or ''))}</p>"
            f"<p>Identity status: {html.escape(str(card['identity_status'] or ''))}</p>"
            f"<p>Decision status: {html.escape(str(card['decision_status'] or ''))}</p>"
            f"<p>{html.escape(note)}</p>"
            f"{image}</article>"
        )
    parts.append("</body></html>")
    return "".join(parts)


def render_isolated_review(queue_path: Path | None = None) -> None:
    """Streamlit preview of the saved queue. Does not extract a PDF or open the evidence registry."""
    import streamlit as st

    status = auth_configuration_status()
    st.markdown('<div class="pip-sec">Oncology table identity</div>', unsafe_allow_html=True)
    st.warning(
        "Review mode is read-only. "
        + (status["blocker"] or "Sign-in is not available.")
    )
    path = queue_path or QUEUE_PATH
    if not path.exists():
        st.caption("The Phase 14 review queue has not been prepared.")
        return
    queue = json.loads(path.read_text(encoding="utf-8"))
    st.caption(f"{len(review_cards(queue))} candidates. CSR status remains REVIEW_REQUIRED.")
    ledger = st.session_state.setdefault("phase15_ledger", phase14.empty_ledger())
    for card in review_cards(queue):
        label = card["mapped_table_label"] or (card["visible_table_labels"] or ["No supplementary title on this page"])[0]
        with st.expander(f"{card['evidence_id']} · page {card['source_page']} · {label}"):
            st.markdown(
                f"**PDF:** `{card['document_name'] or ''}`  \n"
                f"**SHA-256:** `{card['source_pdf_sha256'] or ''}`  \n"
                f"**Identity status:** `{card['identity_status']}`  \n"
                f"**Decision status:** `{card['decision_status']}`  \n"
                f"**Phase 13:** `{card['phase13_review_outcome']}`"
            )
            if card["image_exists"]:
                st.image(card["image_path"])
            else:
                st.caption("Source-page image is not available.")
            identity_text = card["visible_identity_text"] or ["none on this page"]
            st.markdown("**Visible identity text:** " + "; ".join(identity_text))
            st.markdown("**Provenance**")
            st.json(card["provenance"])
            if card["ambiguous_candidate"]:
                st.caption("This candidate stays ambiguous. Row order is not evidence.")
            if card["mapping_observation_only"]:
                st.caption("The 6a label is a mapping observation. It does not establish study identity.")
            choice = st.selectbox("Mapping decision", ["", *phase14.MAPPING_DECISIONS], key=f"phase15_mapping_{card['evidence_id']}")
            rationale = st.text_area("Rationale", key=f"phase15_rationale_{card['evidence_id']}")
            if st.button("Submit decision", key=f"phase15_submit_{card['evidence_id']}"):
                result = persist_mapping(
                    queue,
                    ledger,
                    {
                        "evidence_id": card["evidence_id"],
                        "mapping_decision": choice,
                        "identity_decision": None,
                        "rationale": rationale,
                        "reviewer_name": rationale,
                    },
                    read_streamlit_user(),
                    now=int(time.time()),
                )
                st.warning(f"{result['reason']}. Identity status remains {result['identity_status_after']}.")
