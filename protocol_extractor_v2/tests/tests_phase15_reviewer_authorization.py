"""Phase 15 authorization tests. No model call, no PDF extraction, no registry write."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

import csr_phase14_reviewer_adjudication as phase14
import csr_phase15_reviewer_authorization as phase15

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase15_reviewer_authorization" if _REDIRECT else ROOT / "oncology_phase15_reviewer_authorization"
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE9 = ROOT / "oncology_phase9_validation"
PHASE10 = ROOT / "oncology_phase10_table_integrity"
PHASE11 = ROOT / "oncology_phase11_provenance_benchmark"
PHASE12 = ROOT / "oncology_phase12_provenance_repair"
PHASE13 = ROOT / "oncology_phase13_identity_review"
PHASE14 = ROOT / "oncology_phase14_reviewer_adjudication"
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
    PHASE14 / "PHASE14_RECONNAISSANCE.md",
    PHASE14 / "reviewer_queue.json",
    PHASE14 / "reviewer_decisions.json",
    PHASE14 / "identity_policy_validation.json",
    PHASE14 / "review_audit_log.json",
    PHASE14 / "validation_test_report.json",
    PHASE14 / "PHASE14_RUN_REPORT.md",
    ROOT / "csr_evidence.sqlite",
)


def _sha(path: Path) -> str:
    if not path.exists():
        return "NOT_CHECKED"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _claims(**overrides):
    claims = {
        "is_logged_in": True,
        "sub": "oidc-subject-under-test",
        "roles": [phase15.REVIEWER_ROLE],
        "exp": NOW + 3600,
        "iss": "https://idp.example",
    }
    claims.update(overrides)
    return claims


def _queue():
    return json.loads((PHASE14 / "reviewer_queue.json").read_text(encoding="utf-8"))


def _submit(queue, ledger, evidence_id, mapping, claims, *, identity=None, rationale="Checked the visible table.", now=NOW, path=None, session_source="claim-set"):
    return phase15.persist_mapping(queue, ledger, {
        "evidence_id": evidence_id,
        "mapping_decision": mapping,
        "identity_decision": identity,
        "rationale": rationale,
        "reviewer_name": "typed-name-is-not-identity",
    }, claims, now=now, ledger_path=path, session_source=session_source)


def test_unauthenticated_and_typed_names_are_refused():
    status = phase15.auth_configuration_status()
    assert status["operational"] is False
    assert status["review_mode"] == "READ_ONLY"
    assert status["identity_promotion_enabled"] is False
    assert phase15.authenticated_reviewer(now=NOW) is None
    assert phase15.principal_from_claims("typed reviewer", now=NOW) is None
    assert phase15.principal_from_claims({"name": "typed reviewer", "is_logged_in": True}, now=NOW) is None
    queue = _queue()
    ledger = phase14.empty_ledger()
    refused = _submit(queue, ledger, "EV-000789", "ACCEPT_MAPPING", _claims(), session_source="production")
    assert refused["applied"] is False
    assert refused["persisted"] is False
    assert refused["reason"] == "AUTHORIZED_REVIEWER_REQUIRED"
    assert refused["identity_status_after"] == "UNASSESSED"
    assert ledger["audit"][0]["timestamp"] is None
    assert ledger["audit"][0]["reviewer_identity"] is None


def test_role_expiry_and_mapping_do_not_promote_identity():
    queue = _queue()
    ledger = phase14.empty_ledger()
    missing_role = _submit(queue, ledger, "EV-000789", "ACCEPT_MAPPING", _claims(roles=[]))
    assert missing_role["applied"] is False
    assert missing_role["persisted"] is False
    expired = _submit(queue, ledger, "EV-000789", "ACCEPT_MAPPING", _claims(exp=NOW - 1))
    assert expired["applied"] is False
    assert expired["persisted"] is False
    assert phase14.empty_ledger()["decisions"] == {}
    with tempfile.TemporaryDirectory() as directory:
        ledger_path = Path(directory) / "mapping_ledger.json"
        accepted = _submit(queue, ledger, "EV-000789", "ACCEPT_MAPPING", _claims(), path=ledger_path)
        assert accepted["applied"] is True
        assert accepted["persisted"] is True
        assert accepted["identity_changed"] is False
        assert accepted["identity_status_after"] == "UNASSESSED"
        assert accepted["policy_rule"] == "MAPPING_DOES_NOT_CONFIRM_IDENTITY"
        stored = json.loads(ledger_path.read_text(encoding="utf-8"))["records"]
        assert len(stored) == 1
        assert stored[0]["reviewer_identity"] == "oidc-subject-under-test"
        assert stored[0]["timestamp"]
        assert stored[0]["identity_status"] == "UNASSESSED"
        assert stored[0]["source_pdf_sha256"]
        replay = _submit(queue, ledger, "EV-000789", "ACCEPT_MAPPING", _claims(), path=ledger_path)
        assert replay["reason"] == "IDEMPOTENT_REPLAY"
        assert len(json.loads(ledger_path.read_text(encoding="utf-8"))["records"]) == 1
        conflict = _submit(queue, ledger, "EV-000789", "REJECT_MAPPING", _claims(), path=ledger_path)
        assert conflict["applied"] is False
        assert conflict["reason"] == "DUPLICATE_CONFLICT"
        assert conflict["persisted"] is False
    promoted = _submit(queue, phase14.empty_ledger(), "EV-000924", "ACCEPT_MAPPING", _claims(), identity="CONFIRM_IDENTITY")
    assert promoted["applied"] is False
    assert promoted["reason"] == "MISSING_TABLE_LEVEL_PROMOTION_RULE"
    assert promoted["identity_status_after"] == "UNASSESSED"
    assert promoted["persisted"] is False


def test_ambiguous_candidates_and_invalid_input_stay_unresolved():
    queue = _queue()
    ledger = phase14.empty_ledger()
    for evidence_id in phase14.AMBIGUOUS_EVIDENCE_IDS:
        result = _submit(queue, ledger, evidence_id, "ACCEPT_MAPPING", _claims(), rationale="Use row order.")
        assert result["applied"] is False
        assert result["persisted"] is False
        assert result["reason"] == "AMBIGUITY_REQUIRES_INDEPENDENT_EVIDENCE"
        assert result["identity_status_after"] == "UNASSESSED"
    invalid = _submit(queue, ledger, "EV-000800", "APPROVE", _claims())
    assert invalid["reason"] == "INVALID_DECISION"
    assert invalid["persisted"] is False
    incomplete = _submit(queue, ledger, "EV-000800", "DEFERRED", _claims(), rationale=" ")
    assert incomplete["reason"] == "INCOMPLETE_AUDIT"
    assert incomplete["persisted"] is False


def test_isolated_review_renders_the_queue_without_extraction_or_registry_writes():
    before = {str(path): _sha(path) for path in GUARDED}
    source = Path(phase15.__file__).read_text(encoding="utf-8")
    assert "extract_pdf" not in source
    assert "save_registry" not in source
    assert "fitz" not in source
    assert "urlopen" not in source
    queue = _queue()
    cards = phase15.review_cards(queue)
    html = phase15.isolated_review_html(queue)
    assert len(cards) == 19
    assert all(card["identity_status"] == "UNASSESSED" for card in cards)
    assert all(card["decision_status"] == "PENDING" for card in cards)
    assert all(card["image_exists"] for card in cards)
    assert all(card["provenance"].get("identity_status") == "UNASSESSED" for card in cards)
    assert all(card["document_name"] and card["source_pdf_sha256"] and card["source_page"] for card in cards)
    ambiguous = [card for card in cards if card["evidence_id"] in phase14.AMBIGUOUS_EVIDENCE_IDS]
    assert len(ambiguous) == 5
    assert all(card["ambiguous_candidate"] and "Ambiguous" in html for card in ambiguous)
    mapped = next(card for card in cards if card["evidence_id"] == "EV-000924")
    assert "6a" in mapped["mapped_table_label"]
    assert html.count("data-evidence-id=") == 19
    for card in cards:
        assert f'data-evidence-id="{card["evidence_id"]}"' in html
        assert str(card["source_page"]) in html
    assert "CADLY2" in html
    assert {str(path): _sha(path) for path in GUARDED} == before
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "protected_artifact_hashes.json").write_text(json.dumps({
        "unchanged": True,
        "hashes": before,
    }, indent=2), encoding="utf-8")
    (OUT / "review_ui_validation_report.json").write_text(json.dumps({
        "browser_tested": False,
        "render_method": "isolated_html_snapshot",
        "preview_route": "nav=review&preview=identity-queue",
        "extraction_invoked": False,
        "evidence_registry_modified": False,
        "candidates_rendered": len(cards),
        "images_rendered": sum(1 for card in cards if card["image_exists"]),
        "ambiguous_candidates": [card["evidence_id"] for card in ambiguous],
        "identity_status": "UNASSESSED",
        "review_mode": "READ_ONLY",
        "csr_status": "REVIEW_REQUIRED",
    }, indent=2), encoding="utf-8")
    (OUT / "PHASE15_RECONNAISSANCE.md").write_text(
        "# Phase 15 reconnaissance\n\n"
        "The Review screen is `pdf_extractor_ui._review_view`. Until this phase, `nav=review` with no loaded extraction fell through to `_need_document` before the identity queue could render. Opening a study there calls `extract_pdf` through Intake or the Study Library.\n\n"
        "The evidence registry is `EvidenceStore.save_registry`, which deletes and replaces package rows. Phase 15 does not call it.\n\n"
        "`study_package_gate.make_confirmation` stores `accepted_by_user` as a boolean bound to a document hash. It does not carry an OIDC subject and it does not change an evidence row.\n\n"
        "Streamlit 1.56 exposes `st.login`, `st.user`, and `st.logout` for OpenID Connect. There is no `.streamlit/secrets.toml` `[auth]` section, and Authlib is not installed. Streamlit also does not check token `exp` by itself.\n\n"
        "Phase 14 already separates mapping from identity and refuses promotion because no table-level rule exists. The smallest safe path is to enforce `evidence_identity_reviewer` on a verified OIDC claim set at `persist_mapping`, to render the saved queue through `?nav=review&preview=identity-queue` without extraction, and to leave both mapping persistence and identity promotion disabled until that OIDC configuration exists.\n",
        encoding="utf-8",
    )
    (OUT / "reviewer_authorization_design.md").write_text(
        "# Reviewer authorization\n\n"
        "Permitted role: `evidence_identity_reviewer`.\n\n"
        "This role may record a mapping decision for one evidence row. It may not promote `UNASSESSED` to a confirmed study identity. That action has no supporting policy.\n\n"
        "Enforcement point: `csr_phase15_reviewer_authorization.persist_mapping`.\n\n"
        "A principal requires `is_logged_in`, a non-empty `sub`, the permitted role, and an integer `exp` later than the decision clock. A string, a display name, or a `reviewer_name` field is rejected. An expired `exp` is rejected and no timestamp is written.\n\n"
        "The production Review screen calls this function with `session_source=\"production\"`. That path stays read-only while `auth_configuration_status().operational` is false. Tests pass `session_source=\"claim-set\"` so the same checks can run without creating credentials or an identity provider.\n\n"
        "Authorized mapping records, when a real session exists, are written to an isolated ledger. They include the evidence ID, mapping outcome, rationale, OIDC subject, actual timestamp, source PDF hash, and audit ID. They are not written to `csr_evidence.sqlite`.\n\n"
        "The isolated preview route is `?nav=review&preview=identity-queue`. It reads the Phase 14 queue and the existing page images. It does not load the registered PDF through extraction.\n",
        encoding="utf-8",
    )
    lines = [
        "# Phase 15 reviewer authorization",
        "",
        "OIDC authorization operational: no.",
        "Review mode: READ_ONLY.",
        "Identity promotions: 0.",
        "Candidates accounted for: 19.",
        "Browser tested: no. The queue was rendered to an HTML snapshot and checked there.",
        "CSR status remains REVIEW_REQUIRED.",
        "Tests: PENDING_COUNT.",
        "Protected artifact hashes were unchanged.",
    ]
    (OUT / "PHASE15_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert {str(path): _sha(path) for path in GUARDED} == before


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
        "passed": len(names) - failed,
        "failed": failed,
        "total": len(names),
        "tests": results,
        "command": "python tests_phase15_reviewer_authorization.py",
        "interpreter": r"C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe",
        "llm_invoked": False,
        "network_calls": 0,
        "browser_tested": False,
        "oidc_operational": False,
        "identity_promotions": 0,
        "csr_status": "REVIEW_REQUIRED",
    }, indent=2), encoding="utf-8")
    report = OUT / "PHASE15_RUN_REPORT.md"
    if report.exists():
        report.write_text(
            report.read_text(encoding="utf-8").replace(
                "Tests: PENDING_COUNT.",
                f"Tests: {len(names) - failed} passed, {failed} failed.",
            ),
            encoding="utf-8",
        )
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    raise SystemExit(failed)
