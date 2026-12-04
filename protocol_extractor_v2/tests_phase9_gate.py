"""Phase 9 eligibility fixtures. No model, network, extraction, or production write."""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import csr_phase9_gate as gate
import evidence_store

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase9_validation" if _REDIRECT else ROOT / "oncology_phase9_validation"
PHASE6 = ROOT / "oncology_phase6_deterministic"
PILOT = ROOT / "oncology_post_extraction_pilot" / "template_section_status.json"
GUARDED = (
    PHASE6 / "population_map.json",
    PHASE6 / "ONCOLOGY_PHASE3_DETERMINISTIC.docx",
    PHASE6 / "PHASE6_REPORT.md",
    PILOT,
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _row(**overrides) -> dict:
    row = {
        "evidence_id": "EV-1",
        "document_id": "protocol-doc",
        "source_type": "PROTOCOL",
        "study_id": "MED1-202201",
        "page_number": 32,
        "content_type": "PARAGRAPH",
        "title": "",
        "caption": "",
        "full_text": "The planned serious adverse event procedure is defined in the protocol.",
        "identity_status": "UNASSESSED",
    }
    row.update(overrides)
    return row


def _sae_table(**overrides) -> dict:
    row = _row(
        evidence_id="EV-SAE-TABLE",
        document_id="tlf-doc",
        source_type="TLF",
        content_type="TABLE",
        page_number=4,
        title="Table 14.3.1 Serious Adverse Events",
        caption="Exact source caption",
        full_text="Serious adverse events by treatment group",
        identity_status="SAME_STUDY",
        structured_content={"grid": [["Treatment", "SAEs"], ["Arm A", "2"]], "footnotes": ["a Exact footnote"]},
    )
    row.update(overrides)
    return row


def _sae_figure(**overrides) -> dict:
    row = _row(
        evidence_id="EV-SAE-FIGURE",
        document_id="tlf-doc",
        source_type="TLF",
        content_type="FIGURE",
        page_number=5,
        title="Figure 14.3.1 Serious Adverse Events",
        caption="Exact figure caption",
        full_text="Serious adverse events plot",
        identity_status="SAME_STUDY",
    )
    row.update(overrides)
    return row


def _planned() -> list[dict]:
    return [
        _row(evidence_id="EV-PROTOCOL", full_text="Serious adverse event handling is planned in the protocol."),
        _row(evidence_id="EV-SAP", source_type="SAP", document_id="sap-doc", content_type="PARAGRAPH",
             full_text="The SAP defines the serious adverse event analysis set."),
    ]


def test_protocol_and_sap_without_sae_table_are_blocked():
    outcome = gate.evaluate_heading("12.3", "Serious Adverse Events", _planned(), parent="12", study_id="MED1-202201")
    decision = outcome["decision"]
    assert decision["eligibility_status"] == gate.BLOCKED_MISSING
    assert "OBSERVED_TLF_RESULT_MISSING" in decision["reason_codes"]
    assert "zero event" not in outcome["draft_text"].casefold()
    assert "no serious" not in outcome["draft_text"].casefold()
    assert decision["production_eligible"] is False
    assert decision["promotion"]["promoted"] is False


def test_confirmed_sae_table_can_be_pilot_eligible_without_production_promotion():
    outcome = gate.evaluate_heading(
        "12.3", "Serious Adverse Events", [*_planned(), _sae_table(), _sae_figure()],
        parent="12", study_id="MED1-202201",
    )
    decision = outcome["decision"]
    assert decision["eligibility_status"] == gate.ELIGIBLE
    assert decision["reason_codes"] == []
    assert decision["pilot_population_permitted"] is True
    assert decision["production_eligible"] is False
    assert decision["promotion"]["docx_written"] is False
    identity = next(row for row in outcome["identity"] if row["evidence_id"] == "EV-SAE-TABLE")
    assert identity["result"] == gate.CONFIRMED_MATCH
    assert identity["title_used_as_proof"] is False


def test_unassessed_sae_table_remains_review():
    rows = [*_planned(), _sae_table(identity_status="UNASSESSED"), _sae_figure(identity_status="UNASSESSED")]
    outcome = gate.evaluate_heading("12.3", "Serious Adverse Events", rows, parent="12", study_id="MED1-202201")
    decision = outcome["decision"]
    assert decision["eligibility_status"] == gate.REVIEW
    assert "TABLE_STUDY_ID_UNASSESSED" in decision["reason_codes"]
    assert decision["pilot_population_permitted"] is False
    assert next(row["result"] for row in outcome["identity"] if row["evidence_id"] == "EV-SAE-TABLE") == gate.UNASSESSED


def test_wrong_study_sae_table_is_blocked():
    rows = [*_planned(), _sae_table(study_id="OTHER-STUDY", identity_status="UNASSESSED"), _sae_figure(study_id="OTHER-STUDY")]
    outcome = gate.evaluate_heading("12.3", "Serious Adverse Events", rows, parent="12", study_id="MED1-202201")
    assert outcome["decision"]["eligibility_status"] == gate.BLOCKED_WRONG
    assert "TABLE_STUDY_ID_MISMATCH" in outcome["decision"]["reason_codes"]
    assert outcome["decision"]["promotion"]["promoted"] is False


def test_planned_evidence_does_not_replace_a_missing_observed_result():
    outcome = gate.evaluate_heading("12.4", "Deaths", _planned(), parent="12", study_id="MED1-202201")
    assert outcome["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
    assert "OBSERVED_TLF_RESULT_MISSING" in outcome["decision"]["reason_codes"]


def test_missing_required_narrative_is_blocked():
    outcome = gate.evaluate_heading("8", "Study Objectives", [], parent="", study_id="MED1-202201")
    assert outcome["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
    assert "NARRATIVE_PASSAGE_MISSING" in outcome["decision"]["reason_codes"] or "PLANNED_PROTOCOL_MISSING" in outcome["decision"]["reason_codes"]


def test_conflicting_protocol_and_sap_definitions_require_review():
    contract = gate.reviewed_contract("8", "Study Objectives")
    packet = {
        "protocol": [_row(full_text="Severe adverse event (SAE) means grade 3 or higher.")],
        "sap": [_row(evidence_id="EV-SAP", source_type="SAP", full_text="A serious adverse event (SAE) requires hospitalization.")],
        "tables": [],
    }
    decision = gate.eligibility_decision(contract, packet, conflicts=[{
        "code": "SAE_SEVERE_VERSUS_SERIOUS",
        "detail": "Protocol uses severe adverse event (SAE) and SAP uses serious adverse event (SAE).",
    }])
    assert decision["eligibility_status"] == gate.REVIEW
    assert "DEFINITION_CONFLICT" in decision["reason_codes"]


def test_original_grid_caption_and_footnote_match_the_candidate():
    table = _sae_table()
    outcome = gate.evaluate_heading(
        "12.3", "Serious Adverse Events", [*_planned(), table, _sae_figure()],
        parent="12", study_id="MED1-202201",
    )
    check = next(item for item in outcome["preservation"] if item["evidence_id"] == "EV-SAE-TABLE")
    assert check["result"] == gate.PRESERVATION_PASSED
    assert check["candidate_grid"] == table["structured_content"]["grid"]
    assert check["candidate_caption"] == "Exact source caption"
    assert check["candidate_footnotes"] == ["a Exact footnote"]
    assert check["eligible_implied"] is False


def test_missing_required_footnote_requires_review():
    contract = gate.reviewed_contract("12.3", "Serious Adverse Events", "12")
    contract["required_metadata"] = list(contract["required_metadata"]) + ["footnote"]
    table = _sae_table(structured_content={"grid": [["Arm", "n"]], "footnotes": []})
    outcome = gate.evaluate_heading(
        "12.3", "Serious Adverse Events", [*_planned(), table, _sae_figure()],
        parent="12", study_id="MED1-202201", contract=contract,
    )
    assert outcome["decision"]["eligibility_status"] == gate.REVIEW
    assert "FOOTNOTE_MISSING" in outcome["decision"]["reason_codes"]


def test_duplicate_tables_with_the_same_provenance_require_review():
    first = _sae_table()
    second = _sae_table(evidence_id="EV-SAE-TABLE-2")
    outcome = gate.evaluate_heading(
        "12.3", "Serious Adverse Events", [*_planned(), first, second, _sae_figure()],
        parent="12", study_id="MED1-202201",
    )
    assert outcome["decision"]["eligibility_status"] == gate.REVIEW
    assert "DUPLICATE_AMBIGUOUS_PROVENANCE" in outcome["decision"]["reason_codes"]


def test_unrelated_study_content_in_the_packet_is_blocked():
    contract = gate.reviewed_contract("12.3", "Serious Adverse Events", "12")
    foreign = _sae_table(study_id="OTHER-STUDY", identity_status="CONFIRMED")
    packet = {"protocol": _planned()[:1], "sap": _planned()[1:], "tables": [foreign, _sae_figure()]}
    finding = gate.verify_identity(foreign, "MED1-202201")
    decision = gate.eligibility_decision(
        contract, packet, identity_by_id={foreign["evidence_id"]: finding}, wrong_study_ids=[foreign["evidence_id"]],
    )
    assert finding["result"] == gate.CONFIRMED_MISMATCH
    assert decision["eligibility_status"] == gate.BLOCKED_WRONG
    assert decision["pilot_population_permitted"] is False


def test_optional_table_heading_without_a_table_can_be_pilot_eligible():
    rows = [_row(evidence_id="EV-OBJECTIVE", full_text="The primary objectives are stated in the protocol.")]
    outcome = gate.evaluate_heading("8", "Study Objectives", rows, study_id="MED1-202201")
    decision = outcome["decision"]
    assert decision["eligibility_status"] == gate.ELIGIBLE
    assert decision["production_eligible"] is False
    assert "TLF_TABLE" not in outcome["contract"]["observed_evidence_requirements"]


def test_unresolved_contract_requires_contract_review():
    contract = gate.reviewed_contract("8", "Study Objectives")
    contract["contract_state"] = gate.CONTRACT_REVIEW
    contract["section_purpose"] = ""
    decision = gate.eligibility_decision(contract, {"protocol": [], "sap": [], "tables": []})
    assert decision["eligibility_status"] == gate.CONTRACT_REVIEW
    assert "CONTRACT_REQUIREMENT_UNRESOLVED" in decision["reason_codes"]
    assert decision["pilot_population_permitted"] is False


def test_empty_and_malformed_records_are_not_eligible():
    empty = gate.evaluate_heading("8", "Study Objectives", [{}], study_id="MED1-202201")
    assert empty["decision"]["eligibility_status"] == gate.REVIEW
    assert "MALFORMED_EVIDENCE" in empty["decision"]["reason_codes"]
    malformed = gate.evaluate_heading("8", "Study Objectives", ["not-a-record"], study_id="MED1-202201")
    assert malformed["decision"]["eligibility_status"] == gate.REVIEW
    assert "MALFORMED_EVIDENCE" in malformed["decision"]["reason_codes"]


def test_non_eligible_candidate_cannot_be_promoted_and_production_files_stay_put():
    before = {str(path): _sha(path) for path in GUARDED}
    decision = {"eligibility_status": gate.BLOCKED_MISSING, "reason_codes": ["OBSERVED_TLF_RESULT_MISSING"]}
    promotion = gate.attempt_production_promotion(decision)
    assert promotion["promoted"] is False
    assert promotion["reason_codes"] == ["PRODUCTION_PROMOTION_REFUSED"]
    assert promotion["files_written"] == []
    assert {str(path): _sha(path) for path in GUARDED} == before


def test_oncology_package_ledger_covers_every_heading_without_production_writes():
    before = {str(path): _sha(path) for path in GUARDED}
    baseline = json.loads(PILOT.read_text(encoding="utf-8"))
    baseline_counts = Counter(row["status"] for row in baseline["sections"])
    assert len(baseline["sections"]) == 33
    assert baseline_counts["BLOCKED_MISSING_EVIDENCE"] == 6
    assert baseline_counts["REVIEW_REQUIRED"] == 7
    assert baseline_counts["READY_FOR_DRAFT"] == 20
    assert next(row for row in baseline["sections"] if row["heading_number"] == "12.3")["status"] == "BLOCKED_MISSING_EVIDENCE"
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    rows = store.load_items("MED1-202201")
    result = gate.evaluate_package(rows, study_id="MED1-202201")
    numbers = [row["heading_number"] for row in result["sections"]]
    assert len(result["sections"]) == 33
    assert len(set(numbers)) == 33
    assert len({row["heading_id"] for row in result["sections"]}) == 33
    sae = next(row for row in result["sections"] if row["heading_number"] == "12.3")
    assert sae["eligibility_status"] == gate.BLOCKED_MISSING
    assert "OBSERVED_TLF_RESULT_MISSING" in sae["reason_codes"]
    assert all(row["production_eligible"] is False for row in result["sections"])
    assert all(row["model_invoked"] is False for row in result["sections"])
    assert all(row["contract_state"] == "ESTABLISHED" for row in result["sections"])
    assert all(row["result"] != gate.CONFIRMED_MATCH for row in result["identity"])
    assert {str(path): _sha(path) for path in GUARDED} == before
    gate.write_phase9_artifacts(
        OUT, result,
        test_report={"passed": None, "failed": None, "total": None, "status": "PACKAGE_EVALUATED"},
        integrity={"result": "UNCHANGED", "paths": [str(path) for path in GUARDED]},
        baseline=dict(baseline_counts),
    )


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
    report_path = OUT / "validation_test_report.json"
    if report_path.exists():
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    else:
        payload = {}
    payload.update({
        "passed": len(names) - failed,
        "failed": failed,
        "total": len(names),
        "tests": results,
        "llm_invoked": False,
        "jev_sdk": "NOT_INSTALLED",
        "network_calls": 0,
    })
    OUT.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    run_report = OUT / "PHASE9_RUN_REPORT.md"
    if run_report.exists():
        text = run_report.read_text(encoding="utf-8")
        text = text.replace(
            "Tests: None passed, None failed, None total.",
            f"Tests: {payload['passed']} passed, {payload['failed']} failed, {payload['total']} total.",
        )
        run_report.write_text(text, encoding="utf-8")
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    raise SystemExit(failed)
