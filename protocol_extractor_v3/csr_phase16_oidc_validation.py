"""Phase 16 OIDC preflight. No provider credentials are created or recorded."""
from __future__ import annotations

import importlib.metadata
import sys
from pathlib import Path

import csr_phase15_reviewer_authorization as phase15

PHASE16_VERSION = "CSR_PHASE16_OIDC_VALIDATION_V1"
PHASE_STATUS_BLOCKED = "BLOCKED"


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def configuration_check() -> dict:
    """Presence and status only. Secret values are not copied into this document."""
    status = phase15.auth_configuration_status()
    streamlit_version = _package_version("streamlit")
    authlib_version = _package_version("authlib")
    return {
        "version": PHASE16_VERSION,
        "phase_status": PHASE_STATUS_BLOCKED,
        "provider": None,
        "provider_documented_by_deployment": False,
        "python_version": sys.version.split()[0],
        "streamlit_version": streamlit_version,
        "streamlit_oidc_api": bool(status.get("streamlit_login_api")),
        "authlib_required_by_installed_streamlit": ">=1.3.2",
        "authlib_version": authlib_version,
        "authlib_installed": bool(status.get("authlib_installed")),
        "lockfile_present": any(
            (Path(__file__).resolve().parents[1] / name).exists()
            for name in ("uv.lock", "poetry.lock", "Pipfile.lock", "requirements.lock")
        ),
        "requirements_file": "requirements.txt",
        "secrets_file_present": any(path.exists() for path in phase15._SECRET_CANDIDATES),
        "oidc_settings": status.get("oidc_settings"),
        "redirect_uri": status.get("redirect_uri"),
        "secret_values_recorded": False,
        "submissions_enabled": False,
        "identity_promotion_enabled": False,
        "review_mode": status.get("review_mode"),
        "permitted_role": phase15.REVIEWER_ROLE,
        "role_claim_source": "not_configured",
        "role_claim_note": (
            "Production decisions accept a role only from the Streamlit OIDC user token. "
            "No identity provider is configured to emit evidence_identity_reviewer, "
            "so submissions stay disabled."
        ),
        "enforcement_point": "persist_mapping",
        "preview_route": "nav=review&preview=identity-queue",
        "csr_status": "REVIEW_REQUIRED",
    }
