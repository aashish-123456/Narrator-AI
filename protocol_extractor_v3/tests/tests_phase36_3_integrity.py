"""Focused Phase 36.3 integrity tests. These do not rewrite historical reports."""
from __future__ import annotations

import csr_content_quality as quality
import csr_full_template as full
import csr_study_intelligence as intelligence


def test_placeholder_zeros_are_not_verified_results():
    text = (
        "10.1 DISPOSITION OF PATIENTS\n"
        "Table IV Disposition of patients\n"
        "LOST TO FOLLOW UP (0)\nADVERSE EVENT (0)\nDEATH (0 )\n"
        "10.2 PROTOCOL DEVIATIONS\nTable V Protocol deviations\nEntry criteria\n0\n0\n"
    )
    rows = quality.placeholder_table_audit(text)
    assert all(row["validation_status"] == "TEMPLATE_PLACEHOLDER_REVIEW_REQUIRED" for row in rows)
    assert all(row["looks_like_verified_result"] is False for row in rows)
    assert all(row["deterministic_calculation"] is False for row in rows)
    assert "zero events" in rows[0]["required_action"]
    notice = quality.PLACEHOLDER_NOTICE.format(table="IV")
    assert "not verified study results" in notice
    assert "not zero-event" in notice
    print("PASS test_placeholder_zeros_are_not_verified_results")


def test_diagnostic_leak_detected_and_classified():
    leaked = "CSR-DRAFT:12.3 Draft, not approved. Serious adverse events occurred in 2 of 20.\nNo directly matching source evidence was identified for this section."
    clean = "CSR-DRAFT:12.3 Draft, not approved. Serious adverse events occurred in 2 of 20."
    found = quality.find_diagnostic_leaks(leaked, section_id="12.3")
    assert found and found[0]["leak_status"] == "PRESENT"
    assert not quality.find_diagnostic_leaks(clean, section_id="12.3")
    assert quality.is_diagnostic_sentence("No directly matching source evidence was identified for this section.")
    assert not quality.is_diagnostic_sentence("Serious adverse events occurred in 2 out of 20 participants, representing 10.0%.")
    other = quality.find_diagnostic_leaks(
        "No directly matching treatment-related adverse event evidence was identified for this section.",
        section_id="12.2.3",
    )
    assert other
    print("PASS test_diagnostic_leak_detected_and_classified")


def test_populated_stays_zero_without_authenticated_review():
    rows = [
        {"evidence_id": "EV-OBJ", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["8"], "full_text": "Primary objective.", "extraction_status": "PARSED"},
        {"evidence_id": "EV-P34-BASE", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["11.2"], "full_text": "Mean age 64 years.", "extraction_status": "PARSED"},
        {"evidence_id": "EV-P34-BASE2", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["11.2"], "full_text": "Mean age 70 years.", "extraction_status": "PARSED"},
        {"evidence_id": "EV-P35-DQ", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["9.6"], "full_text": "", "extraction_status": "FAILED"},
        {"evidence_id": "EV-P35-NA", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["11.5.4"], "full_text": "No analysis of this type was planned.", "applicability": "NOT_APPLICABLE", "extraction_status": "PARSED"},
    ]
    drafted = quality.population_gate_decision(heading_number="8", evidence_rows=rows, study_id="SYN-P36-CARD-1001", draft_text="Draft, not approved. Primary objective.", accepted_for_population=False)
    assert drafted["population_status"] != "POPULATED"
    assert drafted["primary_reason"] == "HUMAN_REVIEW_REQUIRED"
    conflict = quality.population_gate_decision(heading_number="11.2", evidence_rows=rows, study_id="SYN-P36-CARD-1001", draft_text="Neither value is selected.")
    assert conflict["primary_reason"] == "UNRESOLVED_CONFLICT"
    empty = quality.population_gate_decision(heading_number="7", evidence_rows=rows, study_id="SYN-P36-CARD-1001")
    assert empty["primary_reason"] == "SOURCE_NOT_PROVIDED"
    failed = quality.population_gate_decision(heading_number="9.6", evidence_rows=rows, study_id="SYN-P36-CARD-1001")
    assert failed["primary_reason"] == "EXTRACTION_INCOMPLETE"
    na = quality.population_gate_decision(heading_number="11.5.4", evidence_rows=rows, study_id="SYN-P36-CARD-1001")
    assert na["primary_reason"] == "EXPLICITLY_NOT_APPLICABLE"
    summary = quality.summarize_gate_reasons([drafted, conflict, empty, failed, na])
    assert summary["mutually_exclusive"] is True
    assert summary["total"] == 5
    assert sum(summary["counts"].values()) == 5
    headings = [
        {"section_id": "8", "heading_number": "8", "heading_text": "STUDY OBJECTIVES", "parent_number": "", "level": 1, "order": 1},
    ]
    assessed = full.assess_sections(headings, rows, study_id="SYN-P36-CARD-1001")
    assert assessed["status_counts"].get("POPULATED", 0) == 0
    assert all(section["accepted_for_population"] is False for section in assessed["sections"])
    print("PASS test_populated_stays_zero_without_authenticated_review")


def test_ethics_boilerplate_is_not_a_verified_study_fact():
    text = (
        "The study was performed in accordance with the current version of the declaration of Helsinki. "
        "The trial was conducted in agreement with the International Conference on Harmonisation (ICH) "
        "guidelines on Good Clinical Practise (GCP). All patients provided written informed consent."
    )
    rows = quality.ethics_text_audit(text)
    assert any(row["classification"] == "REQUIRED_GENERIC_TEMPLATE" for row in rows)
    assert all(row["verified_study_fact"] is False for row in rows)
    assert all(row["supported_by_source"] is False for row in rows)
    print("PASS test_ethics_boilerplate_is_not_a_verified_study_fact")


def test_regression_fixtures_remain_gated():
    title = intelligence.title_page({"study_title": {"value": "T", "status": "VERIFIED"}, "study_id": {"value": "SYN-P36-NEURO-2001", "status": "VERIFIED"}, "phase": {"value": "3", "status": "VERIFIED"}, "indication": {"value": "Migraine", "status": "VERIFIED"}})
    assert title["fields"]["sponsors"]["value"] == ""
    assert title["complete"] is False
    assert quality.percentage_recalculations("8/20 (40.0%)") == []
    assert quality.percentage_recalculations("2/20 (10.0%)") == []
    print("PASS test_regression_fixtures_remain_gated")


if __name__ == "__main__":
    tests = [
        test_placeholder_zeros_are_not_verified_results,
        test_diagnostic_leak_detected_and_classified,
        test_populated_stays_zero_without_authenticated_review,
        test_ethics_boilerplate_is_not_a_verified_study_fact,
        test_regression_fixtures_remain_gated,
    ]
    failed = 0
    for item in tests:
        item()
    print(f"{len(tests) - failed} passed, {failed} failed, {len(tests)} total")
