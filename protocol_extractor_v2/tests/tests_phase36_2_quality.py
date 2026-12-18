"""Focused Phase 36.2 content-quality tests. Do not rewrite historical reports."""
from __future__ import annotations

import csr_assembly
import csr_content_quality as quality
import csr_section_integrity as integrity
import csr_study_intelligence as intelligence


def _source(text: str, source_id: str = "src-1", path: str = "protocol.pdf") -> intelligence.SourceLoad:
    return intelligence.SourceLoad(source_id, path, ".pdf", "hash", "LOADED", text=text)


def test_title_page_report_date_is_unresolved_not_complete():
    discovered = intelligence.discover_attributes(
        [_source("\n".join([
            "Study ID: SYN-P36-CARD-1001",
            "Study Title: Randomized Study of the SYN-P36 Cardiac Device",
            "Sponsor: Synthetic Cardiology Research Unit",
            "Phase: 2",
            "Indication: Coronary artery disease",
        ]))],
        expected_study_id="SYN-P36-CARD-1001",
    )
    title = intelligence.title_page(discovered["attributes"])
    assert title["fields"]["report_date"]["value"] == ""
    assert title["fields"]["report_date"]["status"] == "NOT_FOUND"
    assert title["complete"] is False
    assert any(item["field"] == "report_date" for item in title["findings"])
    print("PASS test_title_page_report_date_is_unresolved_not_complete")


def test_synopsis_empty_result_is_not_verified():
    discovered = intelligence.discover_attributes(
        [_source("\n".join([
            "Study ID: SYN-P36-CARD-1001",
            "Study Title: Randomized Study of the SYN-P36 Cardiac Device",
            "Primary Objective: To estimate device response at Week 24",
            "Study Design: Randomized open-label parallel-group device study",
            "Planned Sample Size: 20",
        ]))],
        expected_study_id="SYN-P36-CARD-1001",
    )
    syn = intelligence.synopsis(discovered["attributes"], {
        "summary_efficacy": {"value": "", "validated": True, "evidence_ids": ["EV-X"]},
        "summary_safety": {"value": "8/20 (40.0%)", "validated": True, "evidence_ids": ["EV-AE"]},
        "conclusion": {"value": "", "validated": False, "evidence_ids": []},
    })
    assert "summary_efficacy" not in syn["fields"]
    extra = syn["non_template_result_fields"]
    assert extra["summary_efficacy"]["status"] == "NOT_FOUND"
    assert extra["summary_efficacy"]["value"] == ""
    assert extra["summary_safety"]["status"] == "VERIFIED"
    assert extra["summary_safety"]["template_field"] is False
    assert syn["fields"]["title"]["corresponding_csr_section"] == "1"
    print("PASS test_synopsis_empty_result_is_not_verified")


def test_neurology_sponsor_not_invented():
    discovered = intelligence.discover_attributes(
        [_source("\n".join([
            "Study ID: SYN-P36-NEURO-2001",
            "Study Title: Double-Blind Study of SYN-N in Migraine",
            "Phase: 3",
            "Indication: Migraine",
        ]))],
        expected_study_id="SYN-P36-NEURO-2001",
    )
    title = intelligence.title_page(discovered["attributes"])
    syn = intelligence.synopsis(discovered["attributes"], {})
    assert title["fields"]["sponsors"]["value"] == ""
    assert syn["fields"]["sponsor"]["value"] == ""
    print("PASS test_neurology_sponsor_not_invented")


def test_consistency_keeps_planned_n_conflict_and_foreign_out():
    attributes = {
        "study_id": {"value": "SYN-P36-ONC-3001", "status": "VERIFIED"},
        "study_title": {"value": "Open-Label Study of SYN-O in Solid Tumours", "status": "VERIFIED"},
        "planned_n": {"status": "CONFLICT", "value": "", "provenance": [{"value": "30"}, {"value": "36"}]},
    }
    syn = {"title": {"value": "Open-Label Study of SYN-O in Solid Tumours", "status": "VERIFIED"}}
    report = intelligence.consistency_checks(
        attributes,
        syn,
        [{"claim_id": "C-F", "study_id": "SYN-OTHER-9999", "text": "Foreign efficacy 99.0%."}],
        [{"table_id": "T-SAE", "table_heading": "Serious Adverse Events", "target_section_id": "12.2.2",
          "markdown": "| Group | Result |\n| --- | --- |\n| Study group | 2/20 (10.0%) |"}],
    )
    rules = {item["rule"] for item in report["findings"]}
    assert "PLANNED_N_CONFLICT" in rules
    assert "FOREIGN_STUDY_CLAIM" in rules
    assert "TABLE_SECTION_MISMATCH" in rules
    assert report["critical_open"] >= 1
    print("PASS test_consistency_keeps_planned_n_conflict_and_foreign_out")


def test_section_quality_conflict_and_zero_event():
    rows = [
        {"evidence_id": "EV-P34-BASE", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["11.2"], "full_text": "Mean age 64 years.", "extraction_status": "PARSED"},
        {"evidence_id": "EV-P34-BASE2", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["11.2"], "full_text": "Mean age 70 years.", "extraction_status": "PARSED"},
        {"evidence_id": "EV-P35-DQ", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["9.6"], "full_text": "", "extraction_status": "FAILED"},
        {"evidence_id": "EV-P35-FOREIGN", "study_id": "SYN-OTHER-9999", "heading_numbers": ["11.5"], "full_text": "Foreign efficacy 99.0%."},
        {"evidence_id": "EV-P35-NA", "study_id": "SYN-P36-CARD-1001", "heading_numbers": ["11.5.4"], "full_text": "No analysis of this type was planned.", "applicability": "NOT_APPLICABLE", "extraction_status": "PARSED"},
    ]
    conflict = quality.assess_section(heading_number="11.2", heading_text="DEMOGRAPHIC", study_id="SYN-P36-CARD-1001", evidence_rows=rows, draft_text="The mean age was 64 years.")
    assert conflict["quality_status"] == "FAILED_VALIDATION"
    unresolved = quality.assess_section(heading_number="11.2", heading_text="DEMOGRAPHIC", study_id="SYN-P36-CARD-1001", evidence_rows=rows, draft_text="Draft, not approved. Unresolved source conflict. Neither value is selected.")
    assert unresolved["quality_status"] == "REVIEW_REQUIRED"
    empty = quality.assess_section(heading_number="9.6", heading_text="DATA QUALITY", study_id="SYN-P36-CARD-1001", evidence_rows=rows, draft_text="")
    assert empty["quality_status"] == "REVIEW_REQUIRED"
    assert "UNSUPPORTED_ZERO_EVENT" not in empty["findings"]
    na = quality.assess_section(heading_number="11.5.4", heading_text="DRUGDOSE", study_id="SYN-P36-CARD-1001", evidence_rows=rows, draft_text="")
    assert na["quality_status"] == "NOT_APPLICABLE"
    foreign = quality.assess_section(heading_number="11.5", heading_text="EFFICACY", study_id="SYN-P36-CARD-1001", evidence_rows=rows, draft_text="Foreign efficacy 99.0%.")
    assert foreign["quality_status"] == "FAILED_VALIDATION"
    print("PASS test_section_quality_conflict_and_zero_event")


def test_percentage_and_sae_table_placement():
    ok = quality.validate_table_block({
        "table_id": "T-AE", "study_id": "SYN-P36-CARD-1001", "table_heading": "Summary of Adverse Events",
        "table_summary": "8/20 (40.0%)", "table_caption": "Table 12.2.2-1",
        "source_provenance": {"source_document": "results.xlsx"}, "target_section_id": "12.2.2",
        "validation_status": "VALIDATED_FOR_DISPLAY",
        "markdown": "| Group | Result |\n| --- | --- |\n| Study group | 8/20 (40.0%) |",
    }, study_id="SYN-P36-CARD-1001")
    assert ok["findings"] == []
    bad = quality.validate_table_block({
        "table_id": "T-SAE", "study_id": "SYN-P36-ONC-3001", "table_heading": "Serious Adverse Events",
        "table_summary": "2/20 (10.0%)", "table_caption": "Table 12.3-1",
        "source_provenance": {"source_document": "results.xlsx"}, "target_section_id": "12.2.2",
        "validation_status": "VALIDATED_FOR_DISPLAY",
        "markdown": "| Group | Result |\n| --- | --- |\n| Study group | 2/20 (10.0%) |",
    }, study_id="SYN-P36-ONC-3001")
    assert "SAE_TABLE_UNDER_AE_HEADING" in bad["findings"]
    mismatch = quality.percentage_recalculations("8/20 (50.0%)")
    assert mismatch
    print("PASS test_percentage_and_sae_table_placement")


def test_sae_not_routed_to_ae_incidence():
    item = type("T", (), {"name": "Serious Adverse Events", "markdown": "| Group | Result |\n| --- | --- |\n| Study group | 2/20 (10.0%) |", "footnote": "", "key": "sae"})()
    ae = type("T", (), {"name": "Summary of Adverse Events", "markdown": "| Group | Result |\n| --- | --- |\n| Study group | 8/20 (40.0%) |", "footnote": "", "key": "ae"})()
    routing = csr_assembly.ae_tlf_routing([item, ae])
    names = [getattr(row, "name", "") for row in routing.get("summary", []) + routing.get("incidence", [])]
    assert "Serious Adverse Events" not in names
    assert "Summary of Adverse Events" in names
    sae = csr_assembly.sae_tlf_routing([item, ae])
    assert any(getattr(row, "name", "") == "Serious Adverse Events" for row in sae["tables"])
    print("PASS test_sae_not_routed_to_ae_incidence")


def test_safety_conclusions_do_not_invent_measures():
    text = integrity.repair_safety_conclusions(None, None)
    assert "52 weeks" not in text
    assert "ECG" not in text
    assert "[not available — pending matched TLF outputs]" in text
    print("PASS test_safety_conclusions_do_not_invent_measures")


def test_regression_fixtures_remain_explicit():
    assert quality.percentage_recalculations("8/20 (40.0%)") == []
    assert quality.percentage_recalculations("2/20 (10.0%)") == []
    print("PASS test_regression_fixtures_remain_explicit")


if __name__ == "__main__":
    tests = [
        test_title_page_report_date_is_unresolved_not_complete,
        test_synopsis_empty_result_is_not_verified,
        test_neurology_sponsor_not_invented,
        test_consistency_keeps_planned_n_conflict_and_foreign_out,
        test_section_quality_conflict_and_zero_event,
        test_percentage_and_sae_table_placement,
        test_sae_not_routed_to_ae_incidence,
        test_safety_conclusions_do_not_invent_measures,
        test_regression_fixtures_remain_explicit,
    ]
    failed = 0
    for item in tests:
        item()
    print(f"{len(tests) - failed} passed, {failed} failed, {len(tests)} total")
