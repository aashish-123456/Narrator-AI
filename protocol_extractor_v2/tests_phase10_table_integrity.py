"""Phase 10 table integrity tests. No model, network, extraction, or production write."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path

import csr_phase10_table_integrity as phase10
import evidence_store

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase10_table_integrity" if _REDIRECT else ROOT / "oncology_phase10_table_integrity"
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE9 = ROOT / "oncology_phase9_validation"
GUARDED = (
    PHASE6 / "population_map.json",
    PHASE6 / "ONCOLOGY_PHASE3_DETERMINISTIC.docx",
    PHASE6 / "PHASE6_REPORT.md",
    PHASE9 / "PHASE9_RUN_REPORT.md",
    PHASE9 / "evidence_eligibility_ledger.json",
    PHASE9 / "study_identity_audit.json",
    PHASE9 / "table_preservation_audit.json",
    PHASE9 / "heading_contract_registry.json",
    PHASE9 / "validation_test_report.json",
    PHASE9 / "PHASE9_RECONNAISSANCE.md",
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _table_row(**overrides) -> dict:
    row = {
        "evidence_id": "EV-FIXTURE",
        "document_id": "tlf-doc",
        "document_name": "tlf-doc",
        "document_hash": "abc",
        "page_number": 4,
        "page_range": "4",
        "original_heading": "Supplementary appendix 1",
        "original_subheading": "",
        "original_subsubheading": "",
        "parent_heading_id": "",
        "source_origin": "SEPARATE_DOCUMENT",
        "source_type": "TLF",
        "original_order": 10,
        "source_version": "",
        "content_type": "TABLE",
        "title": "Table 14.3.1 Serious Adverse Events",
        "caption": "Exact source caption",
        "study_id": "MED1-202201",
        "identity_status": "UNASSESSED",
        "full_text": "Serious adverse events",
        "structured_content": {
            "kind": "TABLE",
            "title": "Table 14.3.1 Serious Adverse Events",
            "caption": "Exact source caption",
            "table": {
                "headers": ["Treatment", "Subjects", "SAEs"],
                "rows": [["Arm A", "10", "2"], ["Arm B", "9", "0"]],
            },
            "footnotes": ["a Exact footnote"],
            "abbreviations": ["SAE serious adverse event"],
        },
    }
    row.update(overrides)
    return row


def test_available_table_fields_survive_unchanged():
    row = _table_row()
    candidate = phase10.build_candidate(row)
    assert candidate["original_table"] == row["structured_content"]["table"]
    assert candidate["structured_content"] == row["structured_content"]
    assert candidate["title"] == row["title"]
    assert candidate["caption"] == row["caption"]
    assert candidate["footnotes"] == ["a Exact footnote"]
    assert candidate["abbreviations"] == ["SAE serious adverse event"]
    assert candidate["provenance"]["document_hash"] == "abc"
    assert candidate["provenance"]["page_number"] == 4
    assert candidate["grid_reconstructed"] is False
    assert candidate["section_eligible"] is False


def test_cell_order_and_numeric_values_stay_exact():
    row = _table_row()
    candidate = phase10.build_candidate(row)
    assert candidate["original_table"]["headers"] == ["Treatment", "Subjects", "SAEs"]
    assert candidate["original_table"]["rows"][0] == ["Arm A", "10", "2"]
    assert candidate["original_table"]["rows"][1][2] == "0"
    check = phase10.preservation_check(row, candidate)
    assert check["result"] == phase10.PASS


def test_title_caption_footnotes_and_abbreviations_are_preserved():
    row = _table_row()
    candidate = phase10.build_candidate(row)
    check = phase10.preservation_check(row, candidate)
    assert check["fields"]["title"]["comparison"] == "EQUAL"
    assert check["fields"]["caption"]["comparison"] == "EQUAL"
    assert check["fields"]["footnotes"]["comparison"] == "EQUAL"
    assert check["fields"]["abbreviations"]["comparison"] == "EQUAL"
    assert check["result"] == phase10.PASS


def test_missing_optional_metadata_is_not_invented():
    row = _table_row()
    del row["structured_content"]["footnotes"]
    del row["structured_content"]["abbreviations"]
    candidate = phase10.build_candidate(row)
    assert candidate["footnotes"] is None
    assert candidate["abbreviations"] is None
    assert candidate["table_number"] is None
    check = phase10.preservation_check(row, candidate)
    assert check["fields"]["footnotes"]["invented"] is False
    assert check["fields"]["abbreviations"]["invented"] is False
    assert check["fields"]["table_number"]["invented"] is False
    assert check["result"] == phase10.PASS


def test_incomplete_source_table_is_unverified_and_a_changed_table_fails():
    incomplete = _table_row(structured_content={"kind": "TABLE", "title": "", "caption": ""})
    candidate = phase10.build_candidate(incomplete)
    assert phase10.preservation_check(incomplete, candidate)["result"] == phase10.UNVERIFIED
    row = _table_row()
    changed = phase10.build_candidate(row)
    changed["original_table"]["rows"][0][2] = "9"
    assert phase10.preservation_check(row, changed)["result"] == phase10.FAIL


def test_serialization_keeps_the_original_table_object():
    row = _table_row()
    candidate = phase10.build_candidate(row)
    restored = phase10.round_trip(candidate)
    assert restored["original_table"] == row["structured_content"]["table"]
    assert restored["structured_content"]["table"]["rows"][0] == ["Arm A", "10", "2"]
    assert restored["grid_reconstructed"] is False


def test_preserved_unassessed_table_is_not_verified_for_study_use():
    row = _table_row()
    candidate = phase10.build_candidate(row)
    identity = phase10.assess_identity(row, expected_study="MED1-202201")
    assert phase10.preservation_check(row, candidate)["result"] == phase10.PASS
    assert identity["assessment_state"] == phase10.UNASSESSED
    assert identity["assessment_outcome"] == phase10.NOT_DETERMINED
    assert identity["identity_verified"] is False
    assert identity["section_eligible"] is False
    assert candidate["section_eligible"] is False


def test_confirmed_mismatch_cannot_become_eligible():
    row = _table_row(identity_status="FOREIGN")
    identity = phase10.assess_identity(row, expected_study="MED1-202201")
    assert identity["assessment_state"] == phase10.ASSESSED
    assert identity["assessment_outcome"] == phase10.MISMATCH
    assert identity["section_eligible"] is False
    assert identity["explicit_abstention"] is False


def test_title_match_alone_does_not_produce_match():
    row = _table_row(title="MED1-202201 Serious Adverse Events", identity_status="UNASSESSED")
    identity = phase10.assess_identity(row, expected_study="MED1-202201")
    assert identity["title_is_proof"] is False
    assert identity["assessment_outcome"] == phase10.NOT_DETERMINED
    assert identity["assessment_state"] == phase10.UNASSESSED


def test_package_study_id_alone_does_not_produce_match():
    row = _table_row(title="", study_id="MED1-202201", identity_status="UNASSESSED")
    identity = phase10.assess_identity(row, expected_study="MED1-202201")
    assert identity["package_study_id_is_proof"] is False
    assert identity["package_study_id"] == "MED1-202201"
    assert identity["assessment_outcome"] == phase10.NOT_DETERMINED
    assert identity["review_action"] == phase10.SOURCE_MATERIAL_REQUIRED


def test_identity_metrics_count_unassessed_mismatch_and_abstention_separately():
    unassessed = phase10.assess_identity(_table_row(), expected_study="MED1-202201")
    mismatch = phase10.assess_identity(_table_row(identity_status="MISMATCH"), expected_study="MED1-202201")
    abstention = {
        "assessment_state": phase10.ASSESSED,
        "assessment_outcome": phase10.NOT_DETERMINED,
        "review_action": phase10.HUMAN_REVIEW_REQUIRED,
        "explicit_abstention": True,
    }
    metrics = phase10.identity_metrics([unassessed, mismatch, abstention])
    assert metrics["confirmed_matches"] == 0
    assert metrics["confirmed_mismatches"] == 1
    assert metrics["unassessed"] == 1
    assert metrics["explicit_abstentions"] == 1
    assert metrics["human_reviews_required"] == 1
    assert metrics["source_material_required"] == 1


def test_phase9_and_production_files_stay_unchanged_while_nineteen_tables_are_audited():
    before = {str(path): _sha(path) for path in GUARDED}
    ids = phase10.phase9_candidate_ids(PHASE9 / "study_identity_audit.json")
    assert len(ids) == 19
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    rows = phase10.load_candidate_tables(store, "MED1-202201", ids)
    audit = phase10.audit_package(rows, expected_study="MED1-202201")
    assert len(audit["preservation"]) == 19
    assert len(audit["dossiers"]) == 19
    assert all(row["result"] == phase10.PASS for row in audit["preservation"])
    assert all(row["round_trip_table_equal"] is True for row in audit["preservation"])
    assert all(row["section_eligible"] is False for row in audit["dossiers"])
    assert audit["metrics"]["confirmed_matches"] == 0
    assert audit["metrics"]["confirmed_mismatches"] == 0
    assert audit["metrics"]["unassessed"] == 19
    assert audit["metrics"]["explicit_abstentions"] == 0
    assert audit["metrics"]["source_material_required"] == 19
    assert audit["decisions"]["decisions_recorded"] == 0
    assert all(row["status"] == "PENDING" for row in audit["decisions"]["entries"])
    assert {str(path): _sha(path) for path in GUARDED} == before
    phase10.write_artifacts(
        OUT, audit,
        test_report={"passed": None, "failed": None, "total": None},
        integrity={"result": "UNCHANGED", "hashes": before},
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
    payload = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    payload.update({
        "passed": len(names) - failed,
        "failed": failed,
        "total": len(names),
        "tests": results,
        "llm_invoked": False,
        "network_calls": 0,
        "pdf_extraction": False,
    })
    OUT.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    run_report = OUT / "PHASE10_RUN_REPORT.md"
    if run_report.exists():
        text = run_report.read_text(encoding="utf-8")
        text = text.replace(
            "Tests: None passed, None failed, None total.",
            f"Tests: {payload['passed']} passed, {payload['failed']} failed, {payload['total']} total.",
        )
        run_report.write_text(text, encoding="utf-8")
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    raise SystemExit(failed)
