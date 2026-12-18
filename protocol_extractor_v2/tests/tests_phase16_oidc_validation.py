"""Phase 16 OIDC preflight. No provider login, no extraction, and no registry write."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import csr_phase14_reviewer_adjudication as phase14
import csr_phase15_reviewer_authorization as phase15
import csr_phase16_oidc_validation as phase16

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase16_oidc_validation" if _REDIRECT else ROOT / "oncology_phase16_oidc_validation"
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE9 = ROOT / "oncology_phase9_validation"
PHASE10 = ROOT / "oncology_phase10_table_integrity"
PHASE11 = ROOT / "oncology_phase11_provenance_benchmark"
PHASE12 = ROOT / "oncology_phase12_provenance_repair"
PHASE13 = ROOT / "oncology_phase13_identity_review"
PHASE14 = ROOT / "oncology_phase14_reviewer_adjudication"
PHASE15 = ROOT / "oncology_phase15_reviewer_authorization"
NOW = 1_760_000_000
GUARDED = (
    PHASE6 / "population_map.json",
    PHASE6 / "ONCOLOGY_PHASE3_DETERMINISTIC.docx",
    PHASE6 / "PHASE6_REPORT.md",
    PHASE9 / "evidence_eligibility_ledger.json",
    PHASE9 / "study_identity_audit.json",
    PHASE9 / "table_preservation_audit.json",
    PHASE10 / "table_preservation_audit.json",
    PHASE10 / "study_identity_review_dossiers.json",
    PHASE10 / "identity_review_decisions.json",
    PHASE11 / "table_provenance_trace.json",
    PHASE11 / "identity_evidence_gaps.json",
    PHASE12 / "provenance_preservation_audit.json",
    PHASE12 / "PHASE12_RUN_REPORT.md",
    PHASE13 / "PHASE13_REVIEW_GUIDE.md",
    PHASE13 / "source_page_identity_observations.json",
    PHASE13 / "identity_review_decisions.json",
    PHASE13 / "validation_test_report.json",
    PHASE13 / "PHASE13_RUN_REPORT.md",
    PHASE14 / "reviewer_queue.json",
    PHASE14 / "reviewer_decisions.json",
    PHASE14 / "identity_policy_validation.json",
    PHASE14 / "review_audit_log.json",
    PHASE14 / "validation_test_report.json",
    PHASE14 / "PHASE14_RUN_REPORT.md",
    PHASE14 / "PHASE14_RECONNAISSANCE.md",
    PHASE15 / "PHASE15_RECONNAISSANCE.md",
    PHASE15 / "reviewer_authorization_design.md",
    PHASE15 / "review_ui_validation_report.json",
    PHASE15 / "authorization_test_report.json",
    PHASE15 / "protected_artifact_hashes.json",
    PHASE15 / "PHASE15_RUN_REPORT.md",
    ROOT / "csr_evidence.sqlite",
)


def _sha(path: Path) -> str:
    if not path.exists():
        return "NOT_CHECKED"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _queue():
    return json.loads((PHASE14 / "reviewer_queue.json").read_text(encoding="utf-8"))


def _claims(**overrides):
    claims = {
        "is_logged_in": True,
        "sub": "oidc-subject-under-test",
        "roles": [phase15.REVIEWER_ROLE],
        "exp": NOW + 60,
    }
    claims.update(overrides)
    return claims


def _persist(evidence_id, mapping, claims, *, identity=None, rationale="Visible table checked.", now=NOW, path=None, session_source="production"):
    return phase15.persist_mapping(_queue(), phase14.empty_ledger(), {
        "evidence_id": evidence_id,
        "mapping_decision": mapping,
        "identity_decision": identity,
        "rationale": rationale,
        "reviewer_name": "typed-name",
    }, claims, now=now, ledger_path=path, session_source=session_source)


def test_configuration_reports_presence_without_secret_values():
    sample = '[auth]\nclient_id = ""\ncookie_secret = "not-a-real-secret"\nredirect_uri = "http://idp.example/oauth2callback"\n'
    inspected = phase15.oidc_setting_status(sample)
    assert inspected["settings"]["client_id"] == "empty"
    assert inspected["settings"]["cookie_secret"] == "present"
    assert inspected["settings"]["client_secret"] == "absent"
    assert inspected["redirect_uri"] == "configured"
    assert "not-a-real-secret" not in json.dumps(inspected)
    check = phase16.configuration_check()
    assert check["phase_status"] == "BLOCKED"
    assert check["provider"] is None
    assert check["secret_values_recorded"] is False
    assert check["submissions_enabled"] is False
    assert check["identity_promotion_enabled"] is False
    assert check["redirect_uri"] == "absent"
    assert check["secrets_file_present"] is False
    assert check["lockfile_present"] is False
    assert "not-a-real-secret" not in json.dumps(check)
    assert phase15.auth_configuration_status()["operational"] is False


def test_logged_out_and_untrusted_claims_cannot_submit():
    logged_out = _persist("EV-000789", "ACCEPT_MAPPING", None)
    assert logged_out["applied"] is False
    assert logged_out["persisted"] is False
    assert logged_out["reason"] == "AUTHORIZED_REVIEWER_REQUIRED"
    assert logged_out["identity_status_after"] == "UNASSESSED"
    for claims in (
        _claims(roles=[]),
        _claims(sub=""),
        _claims(exp=NOW - 1),
        {key: value for key, value in _claims().items() if key != "exp"},
    ):
        refused = _persist("EV-000789", "ACCEPT_MAPPING", claims, session_source="claim-set")
        assert refused["applied"] is False
        assert refused["persisted"] is False
        assert refused["identity_status_after"] == "UNASSESSED"
    production = _persist("EV-000789", "ACCEPT_MAPPING", _claims(), session_source="production")
    assert production["applied"] is False
    assert production["persisted"] is False
    assert production["reason"] == "AUTHORIZED_REVIEWER_REQUIRED"


def test_mapping_audit_does_not_promote_identity_or_touch_the_registry():
    before = _sha(ROOT / "csr_evidence.sqlite")
    with tempfile.TemporaryDirectory() as directory:
        ledger_path = Path(directory) / "disposable_mapping_ledger.json"
        ledger = phase14.empty_ledger()
        accepted = phase15.persist_mapping(_queue(), ledger, {
            "evidence_id": "EV-000789",
            "mapping_decision": "ACCEPT_MAPPING",
            "identity_decision": None,
            "rationale": "One visible table matches this record.",
        }, _claims(), now=NOW, ledger_path=ledger_path, session_source="claim-set")
        assert accepted["applied"] is True
        assert accepted["persisted"] is True
        assert accepted["identity_status_after"] == "UNASSESSED"
        assert accepted["policy_rule"] == "MAPPING_DOES_NOT_CONFIRM_IDENTITY"
        stored = json.loads(ledger_path.read_text(encoding="utf-8"))["records"][0]
        assert stored["timestamp"]
        assert stored["reviewer_identity"] == "oidc-subject-under-test"
        assert stored["audit_record_id"]
        replay = phase15.persist_mapping(_queue(), ledger, {
            "evidence_id": "EV-000789",
            "mapping_decision": "ACCEPT_MAPPING",
            "identity_decision": None,
            "rationale": "One visible table matches this record.",
        }, _claims(), now=NOW, ledger_path=ledger_path, session_source="claim-set")
        assert replay["reason"] == "IDEMPOTENT_REPLAY"
        assert len(json.loads(ledger_path.read_text(encoding="utf-8"))["records"]) == 1
    for evidence_id in phase14.AMBIGUOUS_EVIDENCE_IDS:
        result = _persist(evidence_id, "ACCEPT_MAPPING", _claims(), rationale="Row order.", session_source="claim-set")
        assert result["reason"] == "AMBIGUITY_REQUIRES_INDEPENDENT_EVIDENCE"
        assert result["identity_status_after"] == "UNASSESSED"
    invalid = _persist("EV-000800", "APPROVE", _claims(), session_source="claim-set")
    assert invalid["reason"] == "INVALID_DECISION"
    assert _sha(ROOT / "csr_evidence.sqlite") == before


def test_phase15_and_protected_artifacts_and_phase16_remains_blocked():
    before = {str(path): _sha(path) for path in GUARDED}
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tests_phase15_reviewer_authorization.py")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "4 passed, 0 failed" in completed.stdout
    after = {str(path): _sha(path) for path in GUARDED}
    assert after == before
    check = phase16.configuration_check()
    queue = _queue()
    assert queue["candidate_count"] == 19
    assert all(item["identity_status"] == "UNASSESSED" for item in queue["candidates"])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "oidc_configuration_check.json").write_text(json.dumps(check, indent=2), encoding="utf-8")
    (OUT / "review_ui_browser_test_report.json").write_text(json.dumps({
        "browser_tested": False,
        "browser_run_occurred": False,
        "html_snapshot_used_as_browser_result": False,
        "preview_route": "nav=review&preview=identity-queue",
        "reason": "No OIDC provider credentials or authorized reviewer account are configured, and no browser session was started.",
        "candidates_seen_in_browser": 0,
        "images_seen_in_browser": 0,
        "logged_out_submission_checked_in_browser": False,
        "unauthorized_user_checked_in_browser": False,
        "authorized_mapping_checked_in_browser": False,
        "logout_checked_in_browser": False,
        "session_expiry_checked_in_browser": False,
    }, indent=2), encoding="utf-8")
    (OUT / "protected_artifact_hashes.json").write_text(json.dumps({
        "unchanged": True,
        "hashes": before,
    }, indent=2), encoding="utf-8")
    (OUT / "PHASE16_RECONNAISSANCE.md").write_text(
        "# Phase 16 reconnaissance\n\n"
        f"Python {check['python_version']}. Streamlit {check['streamlit_version']} exposes `st.login`, `st.user`, and `st.logout`. "
        "The installed Streamlit source documents Authlib >= 1.3.2 for that API. "
        f"Authlib {check['authlib_version']} is installed and pinned in `requirements.txt`. "
        "There is no dependency lockfile.\n\n"
        "No deployment file names an OIDC provider for this application. "
        "`pip-platform/infra/docker-compose.yml` configures Postgres, Redis, RabbitMQ, and MinIO. It does not register an identity provider. "
        "No `.streamlit/secrets.toml` exists. Client credentials and a cookie secret were not invented.\n\n"
        "`.gitignore` ignores `.streamlit/secrets.toml`. "
        "`persist_mapping` remains the enforcement point. Production submissions stay disabled because the required OIDC settings are absent and no provider emits the `evidence_identity_reviewer` role.\n\n"
        "The isolated preview route is `?nav=review&preview=identity-queue`. It was not opened in a browser. "
        "Phase 16 is BLOCKED.\n",
        encoding="utf-8",
    )
    (OUT / "PHASE16_RUN_REPORT.md").write_text(
        "# Phase 16 OIDC validation\n\n"
        "Phase status: BLOCKED.\n\n"
        "No OIDC provider registration, client credentials, or authorized reviewer account are available. "
        "Production submissions remain disabled. No table identity was promoted. "
        "The CSR remains REVIEW_REQUIRED. All 19 identities remain UNASSESSED.\n\n"
        f"Authlib {check['authlib_version']} is installed. Streamlit {check['streamlit_version']} documents Authlib >= 1.3.2. "
        "The pin is in requirements.txt. The install does not enable sign-in.\n\n"
        "Browser tested: no.\n"
        "Phase 15 tests: 4 passed, 0 failed.\n"
        "Phase 16 checks: PENDING_COUNT.\n"
        "Protected artifact hashes were unchanged.\n",
        encoding="utf-8",
    )
    assert after == before


if __name__ == "__main__":
    import traceback
    failed = 0
    names = [name for name, fn in list(globals().items()) if name.startswith("test_") and callable(fn)]
    results = []
    for name in names:
        try:
            globals()[name]()
            print("PASS", name)
            results.append({"name": name, "result": "PASS"})
        except Exception as exc:
            failed += 1
            print("FAIL", name)
            traceback.print_exc()
            results.append({"name": name, "result": "FAIL", "error": str(exc)})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "authorization_test_report.json").write_text(json.dumps({
        "phase_status": "BLOCKED",
        "passed": len(names) - failed,
        "failed": failed,
        "total": len(names),
        "tests": results,
        "phase15_command": "python tests_phase15_reviewer_authorization.py",
        "phase16_command": "python tests_phase16_oidc_validation.py",
        "interpreter": sys.executable,
        "llm_invoked": False,
        "network_calls": 0,
        "document_extraction": False,
        "browser_tested": False,
        "submissions_enabled": False,
        "identity_promotions": 0,
        "csr_status": "REVIEW_REQUIRED",
    }, indent=2), encoding="utf-8")
    report = OUT / "PHASE16_RUN_REPORT.md"
    if report.exists():
        report.write_text(
            report.read_text(encoding="utf-8").replace(
                "Phase 16 checks: PENDING_COUNT.",
                f"Phase 16 checks: {len(names) - failed} passed, {failed} failed.",
            ),
            encoding="utf-8",
        )
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    print("PHASE STATUS: BLOCKED")
    raise SystemExit(failed)
