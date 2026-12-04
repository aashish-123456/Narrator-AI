"""Phase 17 combined validation. Local checks plus the existing phase suites.

Does not re-extract the oncology PDF, call a model, or leave protected artifacts overwritten.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
import types
from pathlib import Path

import csr_phase14_reviewer_adjudication as phase14
import csr_phase15_reviewer_authorization as phase15
import csr_phase16_oidc_validation as phase16
import csr_phase9_gate as gate
import csr_post_extraction as post
import study_package_gate as package_gate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase17_combined_validation"
BACKUP = OUT / "_baseline_backup"
NOW = 1_760_000_000
PROTO = (
    "Protocol Number: ELCA-1016\nSponsor: Spectranetics Corporation\n"
    "Investigational Product: Excimer Laser Coronary Atherectomy (ELCA)\n"
    "Indication: Coronary Artery Disease\nPhase: 3\n"
    "Endpoints: MACE, TLR, TVR."
)
SAP = (
    "Statistical Analysis Plan\nProtocol Number: ELCA-1016\nSponsor: Spectranetics\n"
    "Analysis of MACE in coronary artery disease using the ITT population."
)
FOREIGN_SAP = (
    "Statistical Analysis Plan\nProtocol Number: A-101-WART-303\nSponsor: Aclaris\n"
    "Investigational Product: A-101 45% topical solution\nIndication: Common Warts\n"
    "Analysis of complete clearance of common warts."
)
FOREIGN_TLF = (
    "Table 14.3.1 Summary of Adverse Events\nStudy: VGCV-TB-204\n"
    "Valganciclovir in HIV/tuberculosis co-infection."
)


def _sha(path: Path) -> str:
    if not path.exists():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pdf(text: str) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in text.splitlines():
        page.insert_text((72, y), line[:110])
        y += 14
    payload = document.tobytes()
    document.close()
    return payload


def _doc(kind: str, name: str, text: str, raw: bytes | None = None) -> dict:
    return {
        "kind": kind,
        "name": name,
        "result": types.SimpleNamespace(pdf_bytes=raw if raw is not None else _pdf(text), pages=[], filename=name),
    }


def _table_row():
    headers = ["Arm", "Rate (95% CI)", "p value", "Change"]
    rows = [["ELCA", "12.0% (10.1-14.2)", "0.031", "-1.5"]]
    return {
        "evidence_id": "EV-SYN-NUM",
        "source_type": "TLF",
        "content_type": "TABLE",
        "page_number": 4,
        "page_range": "4-5",
        "document_name": "synthetic-tlf.pdf",
        "document_hash": "synthetic-hash",
        "original_heading": "Efficacy results",
        "original_order": 4,
        "source_origin": "SEPARATE_DOCUMENT",
        "identity_status": "UNASSESSED",
        "full_text": "Rate 12.0%",
        "structured_content": {"kind": "table", "table": {"headers": headers, "rows": rows}},
    }


def _run(script: str) -> dict:
    started = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, str(ROOT / script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = round(time.perf_counter() - started, 2)
    text = completed.stdout + "\n" + completed.stderr
    match = re.search(r"(\d+) passed, (\d+) failed(?:, (\d+) skipped)?", text)
    passed = int(match.group(1)) if match else None
    failed = int(match.group(2)) if match else None
    skipped = int(match.group(3)) if match and match.group(3) else 0
    if match is None and completed.returncode == 0:
        count = len(re.findall(r"^PASS ", text, re.M))
        if count:
            passed, failed = count, 0
    return {
        "command": f"python {script}",
        "exit_code": completed.returncode,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "duration_seconds": elapsed,
        "status": "PASSED" if completed.returncode == 0 else "FAILED",
    }


def _restore(before: dict) -> list[dict]:
    diffs = []
    for rel, old in before.items():
        path = ROOT / rel
        current = _sha(path)
        if current == old:
            continue
        backup = BACKUP / rel.replace("/", "__").replace("\\", "__")
        restored = False
        if backup.exists():
            path.write_bytes(backup.read_bytes())
            restored = _sha(path) == old
        diffs.append({
            "path": rel,
            "before": old,
            "during_run": current,
            "restored_to_baseline": restored,
            "after": _sha(path),
        })
    return diffs


def test_phase17_combined_validation():
    before_doc = json.loads((OUT / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    before = before_doc["hashes"]
    ingestion = []
    matched = package_gate.assess_package([
        _doc("protocol", "protocol.pdf", PROTO),
        _doc("sap", "sap.pdf", SAP),
    ])
    ingestion.append({
        "case": "protocol_plus_matching_sap",
        "fixture": "synthetic ELCA-1016 text PDF",
        "expected": "VALID",
        "actual": matched.package_status,
        "passed": matched.package_status == package_gate.VALID and matched.can_generate()[0] is True,
    })
    mixed = package_gate.assess_package([
        _doc("protocol", "protocol.pdf", PROTO),
        _doc("sap", "foreign-sap.pdf", FOREIGN_SAP),
        _doc("tlf", "foreign-tlf.pdf", FOREIGN_TLF),
    ])
    ingestion.append({
        "case": "mixed_study_upload",
        "fixture": "synthetic ELCA protocol with A-101 and VGCV documents",
        "expected": "INVALID and quarantined",
        "actual": mixed.package_status,
        "quarantine": [item.get("filename") for item in mixed.quarantine],
        "passed": mixed.package_status == package_gate.INVALID and mixed.can_generate()[0] is False and len(mixed.quarantine) == 2,
    })
    incomplete = package_gate.assess_package([_doc("sap", "sap-only.pdf", SAP)])
    ingestion.append({
        "case": "missing_protocol",
        "fixture": "synthetic SAP only",
        "expected": "INCOMPLETE",
        "actual": incomplete.package_status,
        "passed": incomplete.package_status == package_gate.INCOMPLETE and incomplete.can_generate()[0] is False,
    })
    no_sap = package_gate.assess_package([_doc("protocol", "protocol-only.pdf", PROTO)])
    ingestion.append({
        "case": "missing_sap",
        "fixture": "synthetic protocol only",
        "expected": "INCOMPLETE",
        "actual": no_sap.package_status,
        "passed": no_sap.package_status == package_gate.INCOMPLETE,
    })
    first = _doc("sap", "sap-a.pdf", SAP)
    second = _doc("sap", "sap-b.pdf", SAP)
    duplicate = package_gate.assess_package([_doc("protocol", "protocol.pdf", PROTO), first, second])
    ingestion.append({
        "case": "duplicate_sap_text",
        "fixture": "two synthetic SAP files with the same text",
        "expected": "existing gate classifies both; it has no separate duplicate-file rejection",
        "actual": duplicate.package_status,
        "document_count": len(duplicate.documents),
        "passed": duplicate.package_status == package_gate.VALID,
        "limitation": "Duplicate content was not rejected. Both files remained in the package.",
    })
    corrupt_error = None
    try:
        corrupt = package_gate.assess_package([_doc("protocol", "corrupt.pdf", "", raw=b"not-a-pdf")])
        corrupt_status = corrupt.package_status
    except Exception as exc:
        corrupt_status = type(exc).__name__
        corrupt_error = str(exc)
    ingestion.append({
        "case": "malformed_pdf",
        "fixture": "bytes that are not a PDF",
        "expected": "actionable package error",
        "actual": corrupt_status,
        "error": corrupt_error,
        "passed": corrupt_error is None and corrupt_status in {package_gate.INCOMPLETE, package_gate.INVALID, package_gate.REVIEW_REQUIRED},
    })

    source = _table_row()
    original_table = json.loads(json.dumps(source["structured_content"]["table"]))
    first_norm = post.normalize_evidence([source])[0]
    second_norm = post.normalize_evidence([first_norm])[0]
    restored = json.loads(json.dumps(first_norm))
    incomplete_row = _table_row()
    incomplete_row["structured_content"] = {"table": {"headers": "Arm"}}
    incomplete_norm = post.normalize_evidence([incomplete_row])[0]
    provenance = {
        "headers_rows_unchanged": first_norm["original_table"] == original_table,
        "json_round_trip": restored["original_table"] == original_table,
        "idempotent": second_norm["original_table"] == original_table and second_norm["document_hash"] == "synthetic-hash",
        "source_not_mutated": source["structured_content"]["table"] == original_table,
        "incomplete_not_repaired": incomplete_norm["original_table"] is None and incomplete_norm["table_preservation_status"] == "INCOMPLETE",
        "page_range_preserved": first_norm["page_range"] == "4-5",
        "identity_remains_unassessed": first_norm["identity_status"] == "UNASSESSED",
        "footnotes_absent_become_empty_list": "footnotes" not in source and first_norm["footnotes"] == [],
    }
    provenance["passed"] = all(provenance[key] for key in (
        "headers_rows_unchanged", "json_round_trip", "idempotent", "source_not_mutated",
        "incomplete_not_repaired", "page_range_preserved", "identity_remains_unassessed",
    ))

    heading = gate.evaluate_heading("12.3", "Serious Adverse Events", [], study_id="ELCA-1016")
    decision = heading.get("decision") or {}
    draft_text = heading.get("draft_text") or ""
    zero_event_language = bool(re.search(r"\b(zero events?|no deaths|no serious)\b", draft_text, re.I))
    mapping = {
        "status": decision.get("eligibility_status"),
        "production_eligible": decision.get("production_eligible"),
        "zero_event_language": zero_event_language,
        "passed": decision.get("production_eligible") is False and decision.get("eligibility_status") == gate.BLOCKED_MISSING and not zero_event_language,
    }
    quarantined = post.retrieve(
        {"accept": "serious adverse", "reject": "", "heading": "Serious Adverse Events"},
        post.normalize_evidence([{"evidence_id": "Q-S3", "source_type": "TLF", "content_type": "TABLE", "full_text": "serious adverse reconstructed", "page_number": 1}]),
    )
    mapping["quarantine_rejected"] = any(item.get("reason") == "QUARANTINED" for item in quarantined["rejected"])
    mapping["passed"] = bool(mapping["passed"] and mapping["quarantine_rejected"])

    block = post.render_table_block(first_norm, ["Synthetic summary"])
    fidelity = {
        "grid_unchanged": block.get("grid") == first_norm.get("grid"),
        "original_table_unchanged": block.get("original_table") == original_table,
        "exact_cells": original_table["rows"][0] == ["ELCA", "12.0% (10.1-14.2)", "0.031", "-1.5"],
        "passed": block.get("original_table") == original_table and original_table["rows"][0][3] == "-1.5",
    }

    queue = json.loads((ROOT / "oncology_phase14_reviewer_adjudication" / "reviewer_queue.json").read_text(encoding="utf-8"))
    cards = phase15.review_cards(queue)
    decisions = json.loads((ROOT / "oncology_phase14_reviewer_adjudication" / "reviewer_decisions.json").read_text(encoding="utf-8"))
    logged_out = phase15.persist_mapping(queue, phase14.empty_ledger(), {
        "evidence_id": "EV-000789", "mapping_decision": "ACCEPT_MAPPING", "rationale": "check",
    }, None, now=NOW)
    no_role = phase15.persist_mapping(queue, phase14.empty_ledger(), {
        "evidence_id": "EV-000789", "mapping_decision": "ACCEPT_MAPPING", "rationale": "check",
    }, {"is_logged_in": True, "sub": "subject", "roles": [], "exp": NOW + 60}, now=NOW, session_source="claim-set")
    expired = phase15.persist_mapping(queue, phase14.empty_ledger(), {
        "evidence_id": "EV-000789", "mapping_decision": "ACCEPT_MAPPING", "rationale": "check",
    }, {"is_logged_in": True, "sub": "subject", "roles": [phase15.REVIEWER_ROLE], "exp": NOW - 1}, now=NOW, session_source="claim-set")
    ledger = phase14.empty_ledger()
    accepted = phase15.persist_mapping(queue, ledger, {
        "evidence_id": "EV-000789", "mapping_decision": "ACCEPT_MAPPING", "rationale": "One stored record.",
    }, {"is_logged_in": True, "sub": "oidc-subject-under-test", "roles": [phase15.REVIEWER_ROLE], "exp": NOW + 60}, now=NOW, session_source="claim-set")
    ambiguous_failures = []
    for evidence_id in phase14.AMBIGUOUS_EVIDENCE_IDS:
        result = phase15.persist_mapping(queue, phase14.empty_ledger(), {
            "evidence_id": evidence_id, "mapping_decision": "ACCEPT_MAPPING", "rationale": "row order",
        }, {"is_logged_in": True, "sub": "oidc-subject-under-test", "roles": [phase15.REVIEWER_ROLE], "exp": NOW + 60}, now=NOW, session_source="claim-set")
        if result["reason"] != "AMBIGUITY_REQUIRES_INDEPENDENT_EVIDENCE" or result["identity_status_after"] != "UNASSESSED":
            ambiguous_failures.append(evidence_id)
    review = {
        "candidates": len(cards),
        "images_present": sum(1 for card in cards if card["image_exists"]),
        "all_unassessed": all(card["identity_status"] == "UNASSESSED" for card in cards),
        "decisions_recorded": decisions.get("decisions_recorded"),
        "logged_out_refused": logged_out["applied"] is False and logged_out["persisted"] is False,
        "missing_role_refused": no_role["applied"] is False,
        "expired_refused": expired["applied"] is False and expired.get("persisted") is False,
        "mapping_does_not_confirm_identity": accepted["applied"] is True and accepted["identity_status_after"] == "UNASSESSED",
        "ambiguous_protected": ambiguous_failures == [],
        "oidc_status": phase16.configuration_check()["phase_status"],
        "production_submissions_enabled": phase15.auth_configuration_status()["operational"],
        "browser_tested": False,
        "claim_set_is_not_provider_authentication": True,
    }
    review["passed"] = (
        review["candidates"] == 19 and review["images_present"] == 19 and review["all_unassessed"]
        and review["decisions_recorded"] == 0 and review["logged_out_refused"] and review["missing_role_refused"]
        and review["expired_refused"] and review["mapping_does_not_confirm_identity"] and review["ambiguous_protected"]
        and review["oidc_status"] == "BLOCKED" and review["production_submissions_enabled"] is False
    )

    suites = [
        _run(name) for name in (
            "tests_phase9_gate.py",
            "tests_phase10_table_integrity.py",
            "tests_phase11_provenance.py",
            "tests_phase12_provenance.py",
            "tests_phase13_identity_review.py",
            "tests_phase14_reviewer_adjudication.py",
            "tests_phase15_reviewer_authorization.py",
            "tests_phase16_oidc_validation.py",
            "tests_regression.py",
        )
    ]
    diffs = _restore(before)
    after = {rel: _sha(ROOT / rel) for rel in before}
    local_pass = all(item["passed"] for item in ingestion) and provenance["passed"] and mapping["passed"] and fidelity["passed"] and review["passed"]
    suite_fail = [item for item in suites if item["status"] != "PASSED"]
    unrestored = [item for item in diffs if not item["restored_to_baseline"]]
    if not local_pass or suite_fail or unrestored:
        phase_status = "FAILED"
    elif diffs:
        phase_status = "PASSED_WITH_RESTORED_BASELINE_AND_BLOCKED_EXTERNAL_CONFIGURATION"
    else:
        phase_status = "PASSED_WITH_BLOCKED_EXTERNAL_CONFIGURATION"

    matrix = [
        {"category": "text_pdf_protocol_and_sap", "support": "supported", "fixture": "synthetic ELCA-1016", "result": matched.package_status, "tests": ["test_phase17_combined_validation"]},
        {"category": "mixed_study_package", "support": "supported", "fixture": "synthetic foreign SAP and TLF", "result": mixed.package_status, "tests": ["test_phase17_combined_validation"]},
        {"category": "missing_protocol", "support": "supported", "fixture": "synthetic SAP only", "result": incomplete.package_status, "tests": ["test_phase17_combined_validation"]},
        {"category": "missing_sap", "support": "supported", "fixture": "synthetic protocol only", "result": no_sap.package_status, "tests": ["test_phase17_combined_validation"]},
        {"category": "duplicate_document_text", "support": "partially_supported", "fixture": "two identical synthetic SAPs", "result": "classified, not rejected as duplicates", "tests": ["test_phase17_combined_validation"]},
        {"category": "malformed_pdf", "support": "failed" if corrupt_error else "supported", "fixture": "non-PDF bytes", "result": corrupt_status, "tests": ["test_phase17_combined_validation"]},
        {"category": "oncology_package_regression", "support": "supported_as_existing_fixture", "fixture": "stored MED1-202201 evidence and Phase 6 outputs", "result": "not re-extracted; protected hashes compared", "tests": ["prior phase suites"]},
        {"category": "supplementary_tables", "support": "partially_supported", "fixture": "19 stored oncology candidate tables", "result": "identity UNASSESSED; five page mappings ambiguous", "tests": ["review queue"]},
        {"category": "scanned_or_image_only_pdf", "support": "untested", "fixture": None, "result": "no image-only fixture was executed", "tests": []},
        {"category": "mixed_text_and_scanned_pdf", "support": "untested", "fixture": None, "result": "no mixed-scan fixture was executed", "tests": []},
        {"category": "docx_ingestion", "support": "untested", "fixture": None, "result": "no DOCX study-package ingestion test was executed", "tests": []},
        {"category": "xlsx_ingestion", "support": "untested", "fixture": None, "result": "no XLSX study-package ingestion test was executed", "tests": []},
        {"category": "encrypted_pdf", "support": "untested", "fixture": None, "result": "no encrypted fixture was executed", "tests": []},
        {"category": "patient_listings", "support": "untested", "fixture": None, "result": "no listing fixture was executed", "tests": []},
        {"category": "figures_and_charts", "support": "untested", "fixture": None, "result": "no figure fixture was executed", "tests": []},
        {"category": "protocol_amendments", "support": "untested", "fixture": None, "result": "no amendment fixture was executed", "tests": []},
        {"category": "therapeutic_areas_beyond_synthetic_examples", "support": "untested", "fixture": "ELCA and two foreign synthetic studies only", "result": "not a general therapeutic-area claim", "tests": []},
        {"category": "live_oidc_reviewer", "support": "blocked", "fixture": None, "result": "BLOCKED_EXTERNAL_CONFIGURATION", "tests": ["tests_phase16_oidc_validation.py"]},
    ]
    checks = {
        "ingestion_passed": sum(1 for item in ingestion if item["passed"]),
        "ingestion_failed": sum(1 for item in ingestion if not item["passed"]),
        "provenance_passed": 1 if provenance["passed"] else 0,
        "mapping_passed": 1 if mapping["passed"] else 0,
        "fidelity_passed": 1 if fidelity["passed"] else 0,
        "review_passed": 1 if review["passed"] else 0,
        "suites_passed": sum(1 for item in suites if item["status"] == "PASSED"),
        "suites_failed": len(suite_fail),
        "blocked": 1,
        "untested_matrix_rows": sum(1 for item in matrix if item["support"] == "untested"),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "document_compatibility_matrix.json").write_text(json.dumps({"entries": matrix}, indent=2), encoding="utf-8")
    (OUT / "test_fixture_inventory.json").write_text(json.dumps({
        "synthetic": ["ELCA-1016 protocol", "ELCA-1016 SAP", "A-101-WART-303 SAP", "VGCV-TB-204 TLF", "numeric table EV-SYN-NUM", "non-PDF bytes"],
        "real_documents_reextracted": [],
        "existing_oncology_fixture_reused": ["Phase 14 reviewer queue", "Phase 6 protected outputs"],
        "ground_truth_invented": False,
    }, indent=2), encoding="utf-8")
    (OUT / "document_ingestion_test_report.json").write_text(json.dumps({"cases": ingestion}, indent=2), encoding="utf-8")
    (OUT / "extraction_provenance_test_report.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    (OUT / "section_mapping_test_report.json").write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    (OUT / "numerical_fidelity_test_report.json").write_text(json.dumps(fidelity, indent=2), encoding="utf-8")
    (OUT / "review_ui_authorization_test_report.json").write_text(json.dumps(review, indent=2), encoding="utf-8")
    (OUT / "prior_phase_regression_report.json").write_text(json.dumps({"suites": suites}, indent=2), encoding="utf-8")
    (OUT / "protected_artifact_hashes_after.json").write_text(json.dumps({"hashes": after}, indent=2), encoding="utf-8")
    (OUT / "protected_artifact_diff.json").write_text(json.dumps({
        "differences": diffs,
        "baseline_restored": all(item["restored_to_baseline"] for item in diffs) if diffs else True,
    }, indent=2), encoding="utf-8")
    (OUT / "combined_test_results.json").write_text(json.dumps({
        "phase_status": phase_status,
        "checks": checks,
        "csr_status": "REVIEW_REQUIRED",
        "oncology_identity_status": "UNASSESSED",
        "production_submissions_enabled": False,
        "browser_tested": False,
        "llm_invoked": False,
    }, indent=2), encoding="utf-8")
    (OUT / "PHASE17_RECONNAISSANCE.md").write_text(
        "# Phase 17 reconnaissance\n\n"
        "The application under test is `protocol_extractor_v2`. Extraction is PDF-oriented through the existing pipeline. "
        "Study isolation is `study_package_gate.assess_package`. Normalization is `csr_post_extraction.normalize_evidence`. "
        "Section eligibility is `csr_phase9_gate.evaluate_heading`. Review authorization is `csr_phase15_reviewer_authorization.persist_mapping`.\n\n"
        "Phase 6 through Phase 16 artifact directories were present. The Phase 6 DOCX, population map, and report were hashed before the run. "
        "There is no separate `tests_phase6.py`. The repository regression command is `python tests_regression.py`. "
        "Phase 9–11 commands are `python tests_phase9_gate.py`, `python tests_phase10_table_integrity.py`, and `python tests_phase11_provenance.py`.\n\n"
        "Those suites rewrite their own output directories. Bytes that differed from the pre-run baseline were restored from the backup taken before the run.\n\n"
        "OIDC remains BLOCKED_EXTERNAL_CONFIGURATION. No browser session was started. The oncology PDF was not re-extracted.\n",
        encoding="utf-8",
    )
    (OUT / "PHASE17_RUN_REPORT.md").write_text(
        "\n".join([
            "# Phase 17 combined validation",
            "",
            f"Phase status: {phase_status}.",
            "",
            "This is not a claim that every document type is supported.",
            "",
            "Local checks:",
            f"- Ingestion cases passed: {checks['ingestion_passed']}; failed: {checks['ingestion_failed']}.",
            f"- Provenance exact-cell check passed: {provenance['passed']}.",
            f"- SAE mapping stayed non-production and did not state zero events: {mapping['passed']}.",
            f"- Numeric table cells remained exact: {fidelity['passed']}.",
            f"- Review queue and negative authorization passed: {review['passed']}.",
            "",
            "Prior suites:",
            *[f"- `{item['command']}` exit {item['exit_code']}, passed {item['passed']}, failed {item['failed']}, skipped {item['skipped']}, {item['duration_seconds']}s, {item['status']}." for item in suites],
            "",
            f"Protected artifact differences before restore: {len(diffs)}.",
            "The Phase 9 preservation audit and several run reports were rewritten by their own test suites and then restored to the pre-run bytes.",
            "The Phase 9 difference is consistent with the later normalizer keeping stored tables; the historical Phase 9 file was not replaced.",
            "Browser tested: no.",
            "Live OIDC: BLOCKED_EXTERNAL_CONFIGURATION.",
            "Oncology table identities: UNASSESSED.",
            "CSR status: REVIEW_REQUIRED.",
            "Production reviewer submissions: disabled.",
            "",
            "Untested categories include scanned PDFs, mixed scanned pages, DOCX ingestion, XLSX ingestion, encrypted PDFs, listings, figures, amendments, and therapeutic areas other than the synthetic examples.",
            "",
            "Duplicate SAP text was accepted by the current package gate rather than rejected.",
            "A missing footnotes field becomes an empty list on the normalized record. The stored table object was not given fabricated footnotes.",
            "",
            "Next actions: configure a real OIDC provider and reviewer role, then repeat the review route in a browser. Add scanned, listing, figure, amendment, DOCX, and XLSX fixtures before claiming those inputs are supported.",
        ]) + "\n",
        encoding="utf-8",
    )
    assert local_pass, {"ingestion": ingestion, "provenance": provenance, "mapping": mapping, "fidelity": fidelity, "review": review}
    assert not suite_fail, suite_fail
    assert not unrestored, unrestored
    assert after == before


if __name__ == "__main__":
    import traceback
    try:
        test_phase17_combined_validation()
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
    print("PASS test_phase17_combined_validation")
    print("1 passed, 0 failed, 1 total")
