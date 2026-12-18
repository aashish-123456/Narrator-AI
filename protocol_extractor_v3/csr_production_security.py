"""Production OIDC security.

Streamlit sign-in stays fail-closed until a real [auth] configuration is present.
This module checks issuer, audience, HTTPS, and secret strength. It does not create
credentials, accept a typed name, or set accepted_for_population.
"""
from __future__ import annotations

import importlib.util

import csr_phase15_reviewer_authorization as phase15

PRODUCTION_SECURITY_VERSION = "CSR_PRODUCTION_SECURITY_V1"
_PLACEHOLDER_MARKERS = (
    "changeme", "replace-me", "replace_me", "replace-with", "your-client", "your_client",
    "your-host", "your-issuer", "example.com", "example-secret", ".example", "todo-secret",
)


def _values(text: str | None) -> dict[str, str]:
    found = {}
    for key, value in phase15._auth_section_lines(text or ""):
        found[key] = value.strip().strip('"').strip("'")
    return found


def _placeholder(value: str) -> bool:
    low = (value or "").strip().lower()
    if low in {"changeme", "secret", "password", "todo", "xxx", "xxxxx"}:
        return True
    return any(marker in low for marker in _PLACEHOLDER_MARKERS)


def _control(name: str, ok: bool, detail: str) -> dict:
    return {"control": name, "status": "PASS" if ok else "FAIL", "detail": detail}


def assess_text(text: str | None) -> dict:
    """Classify a secrets document. Secret values are not copied into the result."""
    values = _values(text)
    oidc = phase15.oidc_setting_status(text)
    settings_ok = all(state == "present" for state in oidc["settings"].values()) and oidc["redirect_uri"] == "configured"
    redirect = values.get("redirect_uri") or ""
    metadata = values.get("server_metadata_url") or ""
    issuer = values.get("issuer") or ""
    audience = values.get("audience") or ""
    cookie = values.get("cookie_secret") or ""
    client_secret = values.get("client_secret") or ""
    client_id = values.get("client_id") or ""
    redirect_https = redirect.startswith("https://") and oidc["redirect_uri"] == "configured"
    issuer_https = issuer.startswith("https://") and not _placeholder(issuer)
    metadata_https = metadata.startswith("https://") and not _placeholder(metadata)
    audience_ok = bool(audience) and not _placeholder(audience)
    cookie_ok = len(cookie) >= 32 and not _placeholder(cookie)
    secret_ok = len(client_secret) >= 16 and not _placeholder(client_secret)
    client_ok = bool(client_id) and not _placeholder(client_id)
    placeholders_clear = not any(_placeholder(values.get(key) or "") for key in (
        "redirect_uri", "cookie_secret", "client_id", "client_secret", "server_metadata_url", "issuer", "audience",
    ))
    authlib = importlib.util.find_spec("authlib") is not None
    production_ready = all((
        settings_ok, authlib, redirect_https, issuer_https, metadata_https,
        audience_ok, cookie_ok, secret_ok, client_ok, placeholders_clear,
    ))
    if not settings_ok or not authlib:
        reason = "BLOCKED_NOT_CONFIGURED"
    elif not production_ready:
        reason = "PRODUCTION_SECURITY_INCOMPLETE"
    else:
        reason = "PRODUCTION_READY"
    return {
        "version": PRODUCTION_SECURITY_VERSION,
        "features_implemented": True,
        "production_ready": production_ready,
        "reason": reason,
        "secret_values_recorded": False,
        "accepted_for_population": False,
        "populates_csr": False,
        "typed_name_accepted": False,
        "controls": [
            _control("oidc_settings", settings_ok and authlib, "Five Streamlit [auth] settings and Authlib."),
            _control("redirect_https", redirect_https, "redirect_uri must be https and end in /oauth2callback."),
            _control("issuer_https", issuer_https, "issuer must be an https URL and not a placeholder."),
            _control("metadata_https", metadata_https, "server_metadata_url must be https."),
            _control("audience", audience_ok, "audience must be set and not a placeholder."),
            _control("cookie_secret_strength", cookie_ok, "cookie_secret length must be at least 32."),
            _control("client_secret_strength", secret_ok and client_ok, "client_secret length must be at least 16."),
            _control("placeholder_rejection", placeholders_clear, "Placeholder secrets are rejected."),
            _control("population_gate", True, "This module cannot set accepted_for_population."),
        ],
    }


def assess() -> dict:
    """Assess the secrets files on this machine. Values stay in the file."""
    return assess_text(phase15._configured_text())


def _bind(claims, values: dict, *, now: int) -> dict:
    refused = {"accepted": False, "principal": None, "accepted_for_population": False, "approves_csr": False}
    if not isinstance(claims, dict):
        return {**refused, "reason": "REVIEWER_NOT_AUTHORIZED"}
    if "reviewer_name" in claims or "typed_name" in claims:
        return {**refused, "reason": "TYPED_NAME_REJECTED"}
    issuer = claims.get("iss")
    audience = claims.get("aud")
    if issuer != values.get("issuer"):
        return {**refused, "reason": "ISSUER_MISMATCH"}
    expected = values.get("audience")
    audiences = audience if isinstance(audience, list) else [audience]
    if expected not in audiences:
        return {**refused, "reason": "AUDIENCE_MISMATCH"}
    principal = phase15.principal_from_claims(claims, now=now)
    if principal is None:
        return {**refused, "reason": "REVIEWER_NOT_AUTHORIZED"}
    principal["authenticated"] = True
    principal["kind"] = "authenticated"
    principal["issuer_bound"] = True
    principal["audience_bound"] = True
    return {
        "accepted": True,
        "reason": "AUTHORIZED_SESSION",
        "principal": principal,
        "accepted_for_population": False,
        "approves_csr": False,
    }


def authenticate(claims, *, now: int) -> dict:
    """Authorize the live configuration. An unconfigured host returns BLOCKED_NOT_CONFIGURED."""
    if not phase15.auth_configuration_status()["operational"]:
        return {
            "accepted": False, "reason": "BLOCKED_NOT_CONFIGURED", "principal": None,
            "accepted_for_population": False, "approves_csr": False,
        }
    posture = assess()
    if not posture["production_ready"]:
        return {
            "accepted": False, "reason": "PRODUCTION_SECURITY_INCOMPLETE", "principal": None,
            "accepted_for_population": False, "approves_csr": False,
        }
    return _bind(claims, _values(phase15._configured_text()), now=now)


def authenticate_with_text(claims, text: str, *, now: int) -> dict:
    """Evaluate one disposable secrets document. Does not read or write the live secrets file."""
    posture = assess_text(text)
    if posture["reason"] == "BLOCKED_NOT_CONFIGURED":
        return {
            "accepted": False, "reason": "BLOCKED_NOT_CONFIGURED", "principal": None,
            "accepted_for_population": False, "approves_csr": False,
        }
    if not posture["production_ready"]:
        return {
            "accepted": False, "reason": "PRODUCTION_SECURITY_INCOMPLETE", "principal": None,
            "accepted_for_population": False, "approves_csr": False,
        }
    return _bind(claims, _values(text), now=now)


def render_security_panel() -> None:
    """Show the production security posture. No secret values are rendered."""
    import streamlit as st

    posture = assess()
    auth = phase15.auth_configuration_status()
    st.markdown("**OIDC and production security**")
    if posture["production_ready"]:
        st.success("Production OIDC checks passed. Section approval still does not populate the CSR.")
        if st.button("Sign in with the configured identity provider"):
            st.login()
    else:
        st.error(f"Production security is {posture['reason']}. Review decisions stay fail-closed.")
        if not auth["operational"]:
            st.caption(auth["blocker"] or "OIDC settings are absent.")
        else:
            st.caption("Sign-in settings exist, and the production HTTPS, issuer, audience, or secret-strength checks have not passed.")
    st.dataframe(
        [{"control": row["control"], "status": row["status"], "detail": row["detail"]} for row in posture["controls"]],
        use_container_width=True,
    )
    st.caption("Secret values are not displayed. A typed reviewer name is not an identity. POPULATED stays closed.")
