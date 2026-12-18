"""OIDC and production security. Does not create secrets.toml or a reviewer session."""
from __future__ import annotations

from pathlib import Path

import csr_evidence_coverage as coverage
import csr_phase15_reviewer_authorization as phase15
import csr_production_security as security
import csr_section_review as review

ROOT = Path(__file__).resolve().parent
LIVE_SECRETS = ROOT / ".streamlit" / "secrets.toml"
NOW = 1_800_000_000
READY = """
[auth]
redirect_uri = "https://csr.internal.company/oauth2callback"
cookie_secret = "0123456789abcdef0123456789abcdef"
client_id = "csr-review-client"
client_secret = "csr-review-secret-value"
server_metadata_url = "https://login.internal.company/.well-known/openid-configuration"
issuer = "https://login.internal.company"
audience = "csr-review-api"
"""


def _claims(**extra):
    body = {
        "is_logged_in": True,
        "sub": "reviewer-subject-1",
        "roles": ["evidence_identity_reviewer"],
        "exp": NOW + 600,
        "iss": "https://login.internal.company",
        "aud": "csr-review-api",
    }
    body.update(extra)
    return body


def test_live_host_stays_blocked_and_creates_no_secrets():
    assert not LIVE_SECRETS.exists()
    posture = security.assess()
    assert posture["production_ready"] is False
    assert posture["reason"] == "BLOCKED_NOT_CONFIGURED"
    assert posture["secret_values_recorded"] is False
    assert posture["accepted_for_population"] is False
    assert phase15.auth_configuration_status()["operational"] is False
    readiness = coverage.oidc_readiness()
    assert readiness["end_to_end_oidc"] == "BLOCKED"
    assert readiness["issuer_validation"] == "NOT_CONFIGURED"
    assert readiness["audience_validation"] == "NOT_CONFIGURED"
    assert not LIVE_SECRETS.exists()
    print("PASS test_live_host_stays_blocked_and_creates_no_secrets")


def test_placeholders_and_http_are_not_production_ready():
    text = (ROOT / ".streamlit" / "secrets.toml.example").read_text(encoding="utf-8")
    posture = security.assess_text(text)
    assert posture["production_ready"] is False
    assert posture["reason"] == "PRODUCTION_SECURITY_INCOMPLETE"
    http_only = READY.replace("https://csr.internal.company", "http://csr.internal.company")
    assert security.assess_text(http_only)["production_ready"] is False
    print("PASS test_placeholders_and_http_are_not_production_ready")


def test_bound_claims_do_not_populate():
    accepted = security.authenticate_with_text(_claims(), READY, now=NOW)
    assert accepted["accepted"] is True
    assert accepted["accepted_for_population"] is False
    assert accepted["approves_csr"] is False
    assert accepted["principal"]["issuer_bound"] is True
    expired = security.authenticate_with_text(_claims(exp=NOW - 10), READY, now=NOW)
    assert expired["accepted"] is False
    wrong_issuer = security.authenticate_with_text(_claims(iss="https://other.example"), READY, now=NOW)
    assert wrong_issuer["reason"] == "ISSUER_MISMATCH"
    wrong_audience = security.authenticate_with_text(_claims(aud="other-api"), READY, now=NOW)
    assert wrong_audience["reason"] == "AUDIENCE_MISMATCH"
    typed = security.authenticate_with_text(_claims(typed_name="Aashish"), READY, now=NOW)
    assert typed["reason"] == "TYPED_NAME_REJECTED"
    print("PASS test_bound_claims_do_not_populate")


def test_authenticated_decision_on_this_host_fails_closed():
    item = {
        "section_id": "12.2.2", "heading_number": "12.2.2", "heading_text": "AE",
        "population_status": "REVIEW_REQUIRED", "candidate_text": "Draft.",
        "candidate_hash": "abc", "evidence_hash": "def", "evidence_ids": [],
        "evidence_study_ids": [], "study_id": "ELCA-1016", "package_id": "pkg",
        "conflicts": [], "validation_findings": [], "missing_evidence": False,
    }
    ledger = review.new_ledger()
    result = review.decide(
        ledger, item, "APPROVE_SECTION_SCOPE",
        reviewer={"kind": "authenticated", "claims": _claims()},
        rationale="production check",
        presented_candidate_hash="abc", presented_evidence_hash="def",
        now="2026-10-20T18:00:00+0000",
    )
    assert result["reason"] == "BLOCKED_NOT_CONFIGURED"
    assert result["persisted"] is False
    assert result["accepted_for_population"] is False
    assert ledger["events"] == []
    assert not LIVE_SECRETS.exists()
    print("PASS test_authenticated_decision_on_this_host_fails_closed")


def _main() -> None:
    tests = [
        test_live_host_stays_blocked_and_creates_no_secrets,
        test_placeholders_and_http_are_not_production_ready,
        test_bound_claims_do_not_populate,
        test_authenticated_decision_on_this_host_fails_closed,
    ]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception as exc:
            failed += 1
            print("FAIL", test.__name__, type(exc).__name__, exc)
    print(f"{len(tests) - failed} passed, {failed} failed, {len(tests)} total")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    _main()
