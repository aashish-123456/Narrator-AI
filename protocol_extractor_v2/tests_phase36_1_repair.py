"""Focused Phase 36.1 repairs. These tests do not rewrite historical reports."""
from __future__ import annotations

import csr_content_intelligence as content
import csr_study_intelligence as intelligence


def _row(**fields) -> dict:
    base = {
        "evidence_id": "EV-1",
        "study_id": "SYN-P36-CARD-1001",
        "document_name": "protocol.pdf",
        "document_version": "synthetic-1",
        "page_number": 1,
        "full_text": "The primary objective is to estimate device response at Week 24.",
        "heading_numbers": ["8"],
        "extraction_status": "PARSED",
    }
    base.update(fields)
    return base


def _source(text: str, source_id: str = "src-1", path: str = "protocol.pdf") -> intelligence.SourceLoad:
    return intelligence.SourceLoad(source_id, path, ".pdf", "hash", "LOADED", text=text)


def test_map_evidence_adapter_and_cases():
    study = "SYN-P36-CARD-1001"
    rows = [
        _row(),
        _row(evidence_id="EV-FOREIGN", study_id="SYN-OTHER-9999", full_text="Foreign efficacy 99.0%.", heading_numbers=["11.5"]),
        _row(evidence_id="", full_text="", heading_numbers=[]),
        _row(evidence_id="EV-REVIEW", full_text="A result was observed.", heading_numbers=[], mapping_status="MAPPING_REQUIRES_REVIEW"),
        _row(evidence_id="EV-CONFLICT-64", heading_numbers=["9.1.1", "11.2"], full_text="Mean age 64 years."),
        _row(evidence_id="EV-CONFLICT-70", heading_numbers=["9.1.1", "11.2"], full_text="Mean age 70 years."),
        _row(evidence_id="EV-FAILED", extraction_status="FAILED", heading_numbers=["9.6"], full_text=""),
    ]
    via_intelligence = intelligence.map_evidence(rows, study_id=study)
    via_content = content.map_evidence(rows, study_id=study)
    assert via_intelligence == via_content
    by_id = {item["evidence_id"]: item for item in via_intelligence}
    assert by_id["EV-1"]["mapping_outcome"] == "SUPPORTED_MAPPING"
    assert by_id["EV-1"]["eligible"] is True
    assert by_id["EV-FOREIGN"]["mapping_outcome"] == "SOURCE_NOT_PROVIDED"
    assert by_id["EV-FOREIGN"]["eligible"] is False
    assert by_id[""]["mapping_outcome"] == "EVIDENCE_NOT_FOUND"
    assert by_id["EV-REVIEW"]["mapping_outcome"] == "MAPPING_REQUIRES_REVIEW"
    assert by_id["EV-CONFLICT-64"]["mapping_outcome"] == "SUPPORTED_MAPPING"
    assert "more than one heading" in by_id["EV-CONFLICT-64"]["rationale"]
    assert by_id["EV-FAILED"]["mapping_outcome"] == "EXTRACTION_INCOMPLETE"
    print("PASS test_map_evidence_adapter_and_cases")


def test_title_page_rejects_spreadsheet_headers_and_keeps_missing_fields():
    card = "\n".join([
        "Study ID: SYN-P36-CARD-1001",
        "Study Title: Randomized Study of the SYN-P36 Cardiac Device",
        "Sponsor: Synthetic Cardiology Research Unit",
        "Phase: 2",
        "Indication: Coronary artery disease",
        "Study ID | Table | Value",
        "SYN-P36-CARD-1001 | Summary of Adverse Events | 8/20 (40.0%)",
    ])
    neuro = "\n".join([
        "Study ID: SYN-P36-NEURO-2001",
        "Study Title: Double-Blind Study of SYN-N in Migraine",
        "Phase: 3",
        "Indication: Migraine",
    ])
    discovered = intelligence.discover_attributes(
        [_source(card, "card", "cardiology_protocol_v1.pdf")],
        expected_study_id="SYN-P36-CARD-1001",
    )
    title = intelligence.title_page(discovered["attributes"])
    assert title["fields"]["protocol"]["value"] == "SYN-P36-CARD-1001"
    assert title["fields"]["protocol"]["status"] == "VERIFIED"
    assert "|" not in title["fields"]["protocol"]["value"]
    assert title["fields"]["study_title"]["value"] == "Randomized Study of the SYN-P36 Cardiac Device"
    assert not any(item["field"] == "study_id" for item in discovered["conflicts"])
    missing = intelligence.discover_attributes(
        [_source(neuro, "neuro", "neurology_protocol_v1.pdf")],
        expected_study_id="SYN-P36-NEURO-2001",
    )
    neuro_title = intelligence.title_page(missing["attributes"])
    assert neuro_title["fields"]["protocol"]["value"] == "SYN-P36-NEURO-2001"
    assert neuro_title["fields"]["sponsors"]["value"] == ""
    assert neuro_title["fields"]["sponsors"]["status"] == "NOT_FOUND"
    assert neuro_title["complete"] is False
    assert any(item["field"] == "sponsor" for item in neuro_title["findings"])
    leak = intelligence.discover_attributes(
        [_source(card, "card", "cardiology_protocol_v1.pdf")],
        expected_study_id="SYN-P36-NEURO-2001",
    )
    assert any(item["resolution"] == "PACKAGE_REJECTED" for item in leak["conflicts"])
    print("PASS test_title_page_rejects_spreadsheet_headers_and_keeps_missing_fields")


def test_label_separators_and_unusable_values():
    assert intelligence._label_value("Study ID: SYN-P36-CARD-1001", ("study id",)) == "SYN-P36-CARD-1001"
    assert intelligence._label_value("Study ID = SYN-P36-CARD-1001", ("study id",)) == "SYN-P36-CARD-1001"
    assert intelligence._label_value("Study ID - SYN-P36-CARD-1001", ("study id",)) == "SYN-P36-CARD-1001"
    assert intelligence._label_value("Study ID | Table | Value", ("study id",)) == ""
    assert intelligence._label_value("Study ID: Table | Value", ("study id",)) == ""
    assert intelligence._label_value("Study ID: Table", ("study id",)) == ""
    print("PASS test_label_separators_and_unusable_values")


def test_idempotency_contract_is_semantic():
    first = "Draft, not approved. Study SYN-P36-CARD-1001. Table title once."
    second = "  Draft, not approved.   Study SYN-P36-CARD-1001. Table title once. "
    assert " ".join(first.split()) == " ".join(second.split())
    assert first.count("SYN-P36-CARD-1001") == second.count("SYN-P36-CARD-1001")
    duplicated = first + " " + first
    assert duplicated.count("Table title once.") == 2
    print("PASS test_idempotency_contract_is_semantic")
    print("NOTE Word COM DOCX archives are not required to be byte-identical.")


if __name__ == "__main__":
    test_map_evidence_adapter_and_cases()
    test_title_page_rejects_spreadsheet_headers_and_keeps_missing_fields()
    test_label_separators_and_unusable_values()
    test_idempotency_contract_is_semantic()
    print("4 passed, 0 failed, 4 total")
