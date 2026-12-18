"""Focused Phase 36.4 coverage and review tests. Historical reports are not rewritten."""
from __future__ import annotations

import csr_evidence_coverage as coverage
import csr_section_review as review


def _section(number: str, title: str = "HEADING") -> dict:
    return {"section_id": number, "heading_number": number, "heading_text": title, "expected_source_types": ["PROTOCOL"]}


def _row(**fields) -> dict:
    base = {
        "evidence_id": "EV-1",
        "study_id": "SYN-P36-CARD-1001",
        "document_name": "protocol.pdf",
        "document_version": "synthetic-1",
        "page_number": 1,
        "full_text": "Primary objective: estimate device response.",
        "heading_numbers": ["8"],
        "extraction_status": "PARSED",
    }
    base.update(fields)
    return base


def test_coverage_stages_are_distinct():
    study = "SYN-P36-CARD-1001"
    sources = [{"study_id": study, "document_name": "protocol.pdf"}]
    missing = coverage.classify_section(study_id=study, section=_section("7"), evidence_rows=[], sources=[])
    assert missing["coverage_stage"] == "NO_DOCUMENT_SUPPLIED"
    failed = coverage.classify_section(
        study_id=study, section=_section("9.6"),
        evidence_rows=[_row(evidence_id="EV-P35-DQ", heading_numbers=["9.6"], full_text="", extraction_status="FAILED")],
        sources=sources,
    )
    assert failed["coverage_stage"] == "EXTRACTION_FAILED"
    assert "zero events" in failed["next_action"]
    not_found = coverage.classify_section(study_id=study, section=_section("12.4"), evidence_rows=[_row()], sources=sources)
    assert not_found["coverage_stage"] == "EVIDENCE_NOT_FOUND"
    unmapped = coverage.classify_section(
        study_id=study, section=_section("12.5"),
        evidence_rows=[_row(heading_numbers=[], full_text="A laboratory result was recorded.")],
        sources=sources,
    )
    assert unmapped["coverage_stage"] == "NOT_MAPPED"
    conflict = coverage.classify_section(
        study_id=study, section=_section("11.2"),
        evidence_rows=[
            _row(evidence_id="EV-64", heading_numbers=["11.2"], full_text="Mean age 64 years."),
            _row(evidence_id="EV-70", heading_numbers=["11.2"], full_text="Mean age 70 years."),
        ],
        sources=sources, draft_text="The mean age was 64 years.",
    )
    assert conflict["coverage_stage"] == "INSUFFICIENT_OR_CONTRADICTORY"
    na = coverage.classify_section(
        study_id=study, section=_section("11.5.4"),
        evidence_rows=[_row(evidence_id="EV-NA", heading_numbers=["11.5.4"], applicability="NOT_APPLICABLE", full_text="No analysis of this type was planned.")],
        sources=sources,
    )
    assert na["coverage_stage"] == "EXPLICITLY_NOT_APPLICABLE"
    waiting = coverage.classify_section(
        study_id=study, section=_section("8"), evidence_rows=[_row()], sources=sources,
        draft_text="Draft, not approved. The primary objective is to estimate device response.",
    )
    assert waiting["coverage_stage"] == "AWAITING_REVIEWER"
    assert waiting["accepted_for_population"] is False
    print("PASS test_coverage_stages_are_distinct")


def test_foreign_study_is_not_assigned():
    row = coverage.classify_section(
        study_id="SYN-P36-CARD-1001",
        section=_section("11.5"),
        evidence_rows=[_row(evidence_id="EV-P35-FOREIGN", study_id="SYN-OTHER-9999", heading_numbers=["11.5"], full_text="Foreign efficacy 99.0%.")],
        sources=[{"study_id": "SYN-P36-CARD-1001", "document_name": "protocol.pdf"}],
    )
    assert "EV-P35-FOREIGN" not in row["evidence_ids"]
    assert row["foreign_evidence_excluded"] == ["EV-P35-FOREIGN"]
    assert row["coverage_stage"] != "AWAITING_REVIEWER"
    print("PASS test_foreign_study_is_not_assigned")


def test_source_association_isolates_studies_and_versions():
    existing = [{"study_id": "SYN-P36-CARD-1001", "document_name": "protocol.pdf", "document_version": "1", "sha256": "aaa"}]
    foreign = coverage.associate_source(existing, {"study_id": "SYN-P36-NEURO-2001", "document_name": "protocol.pdf", "document_version": "1", "sha256": "bbb"}, study_id="SYN-P36-CARD-1001")
    assert foreign["accepted"] is False and foreign["reason"] == "STUDY_MISMATCH"
    conflict = coverage.associate_source(existing, {"study_id": "SYN-P36-CARD-1001", "document_name": "protocol.pdf", "document_version": "2", "sha256": "ccc"}, study_id="SYN-P36-CARD-1001")
    assert conflict["reason"] == "VERSION_CONFLICT_PRESERVED"
    assert len(conflict["records"]) == 2
    print("PASS test_source_association_isolates_studies_and_versions")


def test_review_fails_closed_and_does_not_populate():
    item = review.build_queue_item(
        {"section_id": "8", "heading_number": "8", "heading_text": "OBJECTIVES", "population_status": "REVIEW_REQUIRED", "candidate_text": "Draft objective.", "selected_evidence_ids": ["EV-1"], "evidence_study_ids": ["SYN-P36-CARD-1001"]},
        study_id="SYN-P36-CARD-1001", package_id="SYN-P36-CARD-1001", evidence_text={"EV-1": "Primary objective."},
    )
    ledger = review.new_ledger()
    blocked = coverage.apply_review(
        ledger, item, "APPROVE_SECTION_SCOPE",
        reviewer={"kind": "authenticated", "claims": {}},
        rationale="approve", presented_candidate_hash=item["candidate_hash"],
        presented_evidence_hash=item["evidence_hash"], now="2026-10-20T06:30:00+0000",
    )
    assert blocked["persisted"] is False
    assert blocked["reason"] == "BLOCKED_NOT_CONFIGURED"
    assert blocked["accepted_for_population"] is False
    fixture = coverage.apply_review(
        ledger, item, "APPROVE_SECTION_SCOPE",
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-4"},
        rationale="fixture only", presented_candidate_hash=item["candidate_hash"],
        presented_evidence_hash=item["evidence_hash"], now="2026-10-20T06:30:00+0000",
    )
    assert fixture["persisted"] is True
    assert fixture["event"]["reviewer_authenticated"] is False
    assert fixture["event"]["accepted_for_population"] is False
    replay = coverage.apply_review(
        ledger, item, "APPROVE_SECTION_SCOPE",
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-4"},
        rationale="fixture only", presented_candidate_hash=item["candidate_hash"],
        presented_evidence_hash=item["evidence_hash"], now="2026-10-20T06:31:00+0000",
    )
    assert replay["reason"] == "IDEMPOTENT_REPLAY"
    assert len(ledger["events"]) == 1
    stale = coverage.reprocess_effect(fixture["event"], new_candidate_hash="changed", new_evidence_hash=item["evidence_hash"])
    assert stale["stale"] is True
    assert stale["accepted_for_population"] is False
    print("PASS test_review_fails_closed_and_does_not_populate")


def test_eligibility_does_not_authorize_population():
    row = coverage.classify_section(
        study_id="SYN-P36-CARD-1001", section=_section("8"), evidence_rows=[_row()],
        sources=[{"document_name": "protocol.pdf"}],
        draft_text="Draft, not approved. The primary objective is to estimate device response.",
    )
    decision = coverage.eligibility(row, authenticated=False)
    assert decision["eligible_for_population"] is False
    assert decision["authorizes_population"] is False
    assert decision["populated"] is False
    packet = coverage.review_packet(row, [_row()], {"text": row and "Draft, not approved. The primary objective is to estimate device response.", "candidate_kind": "model_generated"})
    assert packet["generated_origin"] == "model_generated"
    assert packet["source_excerpts"][0]["origin"] == "source"
    assert packet["source_excerpts"][0]["location"].startswith("EV-1:")
    assert packet["eligible_for_acceptance"] is False
    print("PASS test_eligibility_does_not_authorize_population")


def test_location_unavailable_is_explicit():
    row = _row(page_number=None)
    classified = coverage.classify_section(
        study_id="SYN-P36-CARD-1001", section=_section("8"), evidence_rows=[row], sources=[{"document_name": "protocol.pdf"}],
    )
    assert classified["source_locations"] == ["EV-1: location unavailable"]
    print("PASS test_location_unavailable_is_explicit")


def test_explicit_conflict_and_contract_gaps():
    study = "SYN-P36-ONC-3001"
    sources = [{"study_id": study, "document_name": "protocol.pdf"}]
    conflict = coverage.classify_section(
        study_id=study, section=_section("9.7", "DETERMINATION OF SAMPLE SIZE"),
        evidence_rows=[], sources=sources,
        unresolved_conflicts=[{"heading_numbers": ["9.7"], "rule": "PLANNED_N_CONFLICT"}],
    )
    assert conflict["coverage_stage"] == "INSUFFICIENT_OR_CONTRADICTORY"
    optional = coverage.classify_section(
        study_id=study, section={"section_id": "1", "heading_number": "1", "heading_text": "TITLE", "expected_source_types": []},
        evidence_rows=[], sources=sources,
    )
    assert coverage.source_gaps([optional]) == []
    print("PASS test_explicit_conflict_and_contract_gaps")


def test_summary_does_not_count_populated():
    rows = coverage.coverage_for_study(
        study_id="SYN-P36-NEURO-2001",
        sections=[_section("1"), _section("8")],
        evidence_rows=[_row(study_id="SYN-P36-NEURO-2001", full_text="Objective.")],
        drafts=[{"heading_number": "8", "text": "Draft objective."}],
        sources=[],
    )
    summary = coverage.summarize_coverage(rows)
    assert summary["populated"] == 0
    assert summary["total"] == 2
    assert summary["mutually_exclusive"] is True
    gaps = coverage.source_gaps(rows)
    assert any(item["section"] == "1" for item in gaps)
    print("PASS test_summary_does_not_count_populated")


if __name__ == "__main__":
    tests = [
        test_coverage_stages_are_distinct,
        test_foreign_study_is_not_assigned,
        test_source_association_isolates_studies_and_versions,
        test_review_fails_closed_and_does_not_populate,
        test_eligibility_does_not_authorize_population,
        test_location_unavailable_is_explicit,
        test_explicit_conflict_and_contract_gaps,
        test_summary_does_not_count_populated,
    ]
    for item in tests:
        item()
    print(f"{len(tests)} passed, 0 failed, {len(tests)} total")
