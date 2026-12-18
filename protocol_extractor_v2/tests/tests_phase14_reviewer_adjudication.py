"""Phase 14 reviewer adjudication tests. No model call and no production write."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path

import csr_phase14_reviewer_adjudication as phase14
import evidence_store

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase14_reviewer_adjudication" if _REDIRECT else ROOT / "oncology_phase14_reviewer_adjudication"
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE9 = ROOT / "oncology_phase9_validation"
PHASE10 = ROOT / "oncology_phase10_table_integrity"
PHASE11 = ROOT / "oncology_phase11_provenance_benchmark"
PHASE12 = ROOT / "oncology_phase12_provenance_repair"
PHASE13 = ROOT / "oncology_phase13_identity_review"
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
    PHASE13 / "PHASE13_RUN_REPORT.md",
    PHASE13 / "source_page_identity_observations.json",
    PHASE13 / "identity_review_decisions.json",
    PHASE13 / "validation_test_report.json",
)
REVIEWER = {"reviewer_identity": "reviewer-under-test", "source": "unit-test"}
TIMESTAMP = "2026-10-18T10:16:00Z"


def _sha(path: Path) -> str:
    if not path.exists():
        return "NOT_CHECKED"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _observation(evidence_id, page, unique=True, outcome="INSUFFICIENT_SOURCE_EVIDENCE", title="Supplementary table 1: Example", identity=None, mapped=None):
    return {
        "evidence_id": evidence_id,
        "source_pdf_sha256": "abc",
        "source_page": page,
        "source_page_image": None,
        "unique_table_mapping": unique,
        "review_outcome": outcome,
        "identity_evidence_result": "INSUFFICIENT_SOURCE_EVIDENCE",
        "visible_identity_text": identity or [],
        "mapping_evidence": "fixture",
        "ambiguity_or_missing_evidence": "fixture",
        "observed_text": {"table_titles": [title] if title else [], "mapped_table_title": mapped},
    }


def _row(evidence_id="EV-1"):
    return {
        "evidence_id": evidence_id,
        "document_name": "Oncology study tables..pdf",
        "document_hash": "content-hash",
        "page_number": 2,
        "page_range": "2",
        "original_heading": "Supplementary appendix 1",
        "original_order": 1,
        "source_origin": "SEPARATE_DOCUMENT",
        "identity_status": "UNASSESSED",
        "study_id": "MED1-202201",
        "structured_content": {"table": {"headers": ["Characteristic", "Value"], "rows": [["Experience", "37/37"]]}},
    }


def _queue():
    observations = [
        _observation("EV-000789", 2, mapped="Supplementary table 1: Example"),
        _observation("EV-000924", 9, title="Supplementary table 6a: Exploratory", mapped="Supplementary table 6a: Exploratory"),
        _observation("EV-001147", 16, title=None, identity=["CADLY2 investigators"]),
        _observation("EV-001041", 12, unique=False, outcome="UNRESOLVED_AMBIGUITY", title="Supplementary table 9: Characteristics"),
        _observation("EV-001047", 12, unique=False, outcome="UNRESOLVED_AMBIGUITY"),
        _observation("EV-001052", 12, unique=False, outcome="UNRESOLVED_AMBIGUITY"),
        _observation("EV-001060", 13, unique=False, outcome="UNRESOLVED_AMBIGUITY", title="Supplementary table 10: Procedure"),
        _observation("EV-001074", 13, unique=False, outcome="UNRESOLVED_AMBIGUITY"),
    ]
    rows = {item["evidence_id"]: _row(item["evidence_id"]) for item in observations}
    return phase14.build_queue(observations, rows)


def test_authorization_is_absent_and_blocks_identity_changes():
    assert phase14.authenticated_reviewer() is None
    queue = _queue()
    ledger = phase14.empty_ledger()
    blocked = phase14.apply_decision(queue, ledger, {
        "evidence_id": "EV-000789",
        "mapping_decision": "ACCEPT_MAPPING",
        "identity_decision": "CONFIRM_IDENTITY",
        "rationale": "Checked the page.",
    }, reviewer=None, timestamp=TIMESTAMP)
    assert blocked["applied"] is False
    assert blocked["reason"] == "AUTHORIZED_REVIEWER_REQUIRED"
    assert blocked["identity_status_after"] == "UNASSESSED"
    assert blocked["audit_record_id"]
    assert ledger["audit"][0]["reviewer_identity"] is None
    assert ledger["audit"][0]["timestamp"] is None
    assert ledger["decisions"] == {}


def test_accepting_a_mapping_does_not_confirm_identity():
    queue = _queue()
    ledger = phase14.empty_ledger()
    result = phase14.apply_decision(queue, ledger, {
        "evidence_id": "EV-000789",
        "mapping_decision": "ACCEPT_MAPPING",
        "identity_decision": None,
        "rationale": "The visible title matches this single stored record.",
    }, reviewer=REVIEWER, timestamp=TIMESTAMP)
    assert result["applied"] is True
    assert result["identity_changed"] is False
    assert result["identity_status_before"] == "UNASSESSED"
    assert result["identity_status_after"] == "UNASSESSED"
    assert result["policy_rule"] == "MAPPING_DOES_NOT_CONFIRM_IDENTITY"
    assert ledger["decisions"]["EV-000789"]["identity_status"] == "UNASSESSED"


def test_unresolved_and_deferred_preserve_unassessed():
    queue = _queue()
    ledger = phase14.empty_ledger()
    for decision in ("UNRESOLVED", "DEFERRED"):
        result = phase14.apply_decision(queue, ledger, {
            "evidence_id": "EV-000924",
            "mapping_decision": decision,
            "identity_decision": None,
            "rationale": "Leave the study identity open.",
        }, reviewer=REVIEWER, timestamp=TIMESTAMP)
        assert result["identity_status_after"] == "UNASSESSED"
        break
    second = phase14.apply_decision(queue, ledger, {
        "evidence_id": "EV-001147",
        "mapping_decision": "DEFERRED",
        "identity_decision": None,
        "rationale": "CADLY2 is only a heading.",
    }, reviewer=REVIEWER, timestamp=TIMESTAMP)
    assert second["applied"] is True
    assert second["identity_status_after"] == "UNASSESSED"
    promoted = phase14.apply_decision(queue, ledger, {
        "evidence_id": "EV-001147",
        "mapping_decision": "ACCEPT_MAPPING",
        "identity_decision": "CONFIRM_IDENTITY",
        "rationale": "The heading names the trial.",
    }, reviewer=REVIEWER, timestamp=TIMESTAMP)
    assert promoted["applied"] is False
    assert promoted["reason"] == "MISSING_TABLE_LEVEL_PROMOTION_RULE"
    assert promoted["identity_status_after"] == "UNASSESSED"


def test_ambiguous_candidates_cannot_be_accepted_by_row_order():
    queue = _queue()
    ledger = phase14.empty_ledger()
    for evidence_id in ("EV-001041", "EV-001047", "EV-001052", "EV-001060", "EV-001074"):
        result = phase14.apply_decision(queue, ledger, {
            "evidence_id": evidence_id,
            "mapping_decision": "ACCEPT_MAPPING",
            "identity_decision": None,
            "rationale": "Assign by the order of rows on the page.",
        }, reviewer=REVIEWER, timestamp=TIMESTAMP)
        assert result["applied"] is False
        assert result["reason"] == "AMBIGUITY_REQUIRES_INDEPENDENT_EVIDENCE"
        assert result["identity_status_after"] == "UNASSESSED"


def test_duplicates_invalid_payloads_and_table_content_are_safe():
    row = _row("EV-000789")
    before = copy.deepcopy(row)
    queue = phase14.build_queue([_observation("EV-000789", 2)], {"EV-000789": row})
    queue["candidates"][0]["table_headers"].append("extra")
    assert row["structured_content"]["table"]["headers"] == ["Characteristic", "Value"]
    ledger = phase14.empty_ledger()
    payload = {
        "evidence_id": "EV-000789",
        "mapping_decision": "REJECT_MAPPING",
        "identity_decision": None,
        "rationale": "The label is not specific enough.",
    }
    first = phase14.apply_decision(queue, ledger, payload, reviewer=REVIEWER, timestamp=TIMESTAMP)
    second = phase14.apply_decision(queue, ledger, payload, reviewer=REVIEWER, timestamp=TIMESTAMP)
    assert first["applied"] is True
    assert second["reason"] == "IDEMPOTENT_REPLAY"
    assert second["audit_record_id"] == first["audit_record_id"]
    assert len(ledger["audit"]) == 1
    conflict = phase14.apply_decision(queue, ledger, {
        **payload, "mapping_decision": "UNRESOLVED",
    }, reviewer=REVIEWER, timestamp=TIMESTAMP)
    assert conflict["applied"] is False
    assert conflict["reason"] == "DUPLICATE_CONFLICT"
    assert ledger["decisions"]["EV-000789"]["mapping_decision"] == "REJECT_MAPPING"
    invalid = phase14.apply_decision(queue, ledger, {
        "evidence_id": "EV-000789", "mapping_decision": "APPROVE", "rationale": "no",
    }, reviewer=REVIEWER, timestamp=TIMESTAMP)
    assert invalid["applied"] is False
    assert invalid["reason"] == "INVALID_DECISION"
    incomplete = phase14.apply_decision(queue, ledger, {
        "evidence_id": "EV-000789", "mapping_decision": "DEFERRED", "rationale": " ",
    }, reviewer=REVIEWER, timestamp=None)
    assert incomplete["applied"] is False
    assert incomplete["reason"] == "INCOMPLETE_AUDIT"
    assert incomplete["audit_record_id"]
    assert row == before
    assert phase14.table_content_sha256(row["structured_content"]["table"]) == queue["candidates"][0]["table_content_sha256"]


def test_nineteen_candidates_stay_pending_and_prior_artifacts_remain():
    before = {str(path): _sha(path) for path in GUARDED}
    observations = json.loads((PHASE13 / "source_page_identity_observations.json").read_text(encoding="utf-8"))["observations"]
    ids = [row["evidence_id"] for row in json.loads((PHASE9 / "study_identity_audit.json").read_text(encoding="utf-8"))["tables"]]
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    loaded = {row["evidence_id"]: row for row in store.load_items("MED1-202201")}
    rows = [loaded[item] for item in ids]
    snapshots = {row["evidence_id"]: copy.deepcopy(row.get("structured_content")) for row in rows}
    queue = phase14.build_queue(observations, {row["evidence_id"]: row for row in rows})
    assert queue["candidate_count"] == 19
    assert queue["authorized_reviewer_available"] is False
    assert {item["evidence_id"] for item in queue["candidates"]} == set(ids)
    assert all(item["identity_status"] == "UNASSESSED" for item in queue["candidates"])
    assert all(item["decision_status"] == "PENDING" for item in queue["candidates"])
    assert all(item["stored_study_id_is_proof"] is False for item in queue["candidates"])
    ambiguous = [item for item in queue["candidates"] if item["evidence_id"] in phase14.AMBIGUOUS_EVIDENCE_IDS]
    assert len(ambiguous) == 5
    assert all(item["ambiguous_candidate"] and item["phase13_unique_table_mapping"] is False for item in ambiguous)
    mapped = next(item for item in queue["candidates"] if item["evidence_id"] == "EV-000924")
    assert "6a" in mapped["mapped_table_label"]
    assert mapped["mapping_observation_only"] is True
    cadly = next(item for item in queue["candidates"] if item["evidence_id"] == "EV-001147")
    assert any("CADLY2" in line for line in cadly["visible_identity_text"])
    assert cadly["cadly2_text_is_identity_evidence"] is False
    ledger = phase14.empty_ledger()
    refused = phase14.apply_decision(queue, ledger, {
        "evidence_id": "EV-000924",
        "mapping_decision": "ACCEPT_MAPPING",
        "identity_decision": "CONFIRM_IDENTITY",
        "rationale": "The label says 6a.",
    }, reviewer=None, timestamp=None)
    assert refused["applied"] is False
    assert refused["identity_status_after"] == "UNASSESSED"
    decisions = phase14.pending_decisions(queue)
    validation = phase14.policy_validation(queue)
    assert decisions["decisions_recorded"] == 0
    assert decisions["identity_changes"] == 0
    assert all(entry["reviewer_identity"] is None and entry["timestamp"] is None for entry in decisions["entries"])
    assert validation["identity_changes_applied"] == 0
    assert all(item["identity_change_allowed"] is False for item in validation["candidates"])
    assert {row["evidence_id"]: row.get("structured_content") for row in rows} == snapshots
    assert {str(path): _sha(path) for path in GUARDED} == before
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "reviewer_queue.json").write_text(json.dumps(queue, indent=2), encoding="utf-8")
    (OUT / "reviewer_decisions.json").write_text(json.dumps(decisions, indent=2), encoding="utf-8")
    (OUT / "identity_policy_validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    (OUT / "review_audit_log.json").write_text(json.dumps({
        "version": phase14.PHASE14_VERSION,
        "authorization_available": False,
        "approvals": 0,
        "identity_changes": 0,
        "submissions": [],
        "note": "No decision was submitted. An authenticated reviewer mechanism is not available, so no reviewer identity or decision timestamp was created.",
    }, indent=2), encoding="utf-8")
    (OUT / "PHASE14_RECONNAISSANCE.md").write_text(
        "# Phase 14 reconnaissance\n\n"
        "Phase 13 left 19 candidates `UNASSESSED`, with five ambiguous records on pages 12 and 13 "
        "and `EV-000924` mapped only to the visible label Supplementary table 6a. "
        "The Review screen in `pdf_extractor_ui.py` is the existing Streamlit queue. "
        "`study_package_gate.make_confirmation` records `accepted_by_user` as a boolean for a "
        "document hash. It does not identify an authenticated reviewer and it does not change an "
        "evidence row. No login or reviewer-credential mechanism is present.\n\n"
        "The queue is prepared on that Review screen. `authenticated_reviewer()` returns None. "
        "A mapping decision, even `ACCEPT_MAPPING`, does not change `identity_status`. "
        "A request to confirm identity is refused because the table-level promotion rule is missing "
        "and the cited pages do not contain sufficient table-level identity evidence. "
        "Package study id, filename, supplement DOI, page order, proximity, a supplementary table "
        "label, and the page 16 text \"CADLY2 investigators\" are not sufficient.\n\n"
        "The CSR status remains `REVIEW_REQUIRED`.\n",
        encoding="utf-8",
    )
    lines = [
        "# Phase 14 reviewer adjudication",
        "",
        "Candidates in the review queue: 19.",
        "Decisions recorded: 0.",
        "Identity changes: 0.",
        "Authorized reviewer available: no.",
        "Ambiguous candidates preserved: EV-001041, EV-001047, EV-001052, EV-001060, EV-001074.",
        "EV-000924 remains a mapping observation for Supplementary table 6a.",
        "CADLY2 investigators was not accepted as table-level identity evidence.",
        "CSR status remains REVIEW_REQUIRED.",
        "Tests: PENDING_COUNT.",
        "Integrity hashes were unchanged.",
    ]
    for path, digest in before.items():
        lines.append(f"SHA-256 {path}: {digest}")
    (OUT / "PHASE14_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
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
    (OUT / "validation_test_report.json").write_text(json.dumps({
        "passed": len(names) - failed,
        "failed": failed,
        "total": len(names),
        "tests": results,
        "command": "python tests_phase14_reviewer_adjudication.py",
        "interpreter": r"C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe",
        "llm_invoked": False,
        "network_calls": 0,
        "csr_generated": False,
        "csr_status": "REVIEW_REQUIRED",
        "identity_changes": 0,
        "authorized_reviewer_available": False,
    }, indent=2), encoding="utf-8")
    report = OUT / "PHASE14_RUN_REPORT.md"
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
