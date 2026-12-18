"""Phase 36.5 review-route and gate tests. Historical outputs are not rewritten."""
from __future__ import annotations

from types import SimpleNamespace

import csr_document_review as document_review
import csr_section_review as review


def _region(text: str) -> SimpleNamespace:
    return SimpleNamespace(text=text, description="")


def _page(number: int, text: str) -> SimpleNamespace:
    return SimpleNamespace(number=number, regions=[_region(text)])


def _result(pages: list) -> SimpleNamespace:
    return SimpleNamespace(document_id="doc-p365", filename="synthetic_protocol.pdf", metadata={}, pages=pages)


def _package() -> dict:
    return document_review.build_review_package(_result([
        _page(1, "Study ID: SYN-P365-CARD-1001\nSection: 11.2\nMean age 64 years."),
        _page(2, "Section: 11.2\nMean age 70 years."),
        _page(3, "Section: 12.2.2\nAdverse events 8/20 (40.0%)."),
        _page(4, "Section: 12.3\nSerious adverse events 2/20 (10.0%)."),
        _page(5, "Section: 9.6"),
        _page(6, "Section: 11.5.4\nThis analysis is not applicable."),
    ]))


def _item(package: dict, number: str) -> dict:
    return next(item for item in package["items"] if item["heading_number"] == number)


def test_loaded_document_keeps_source_locations():
    package = _package()
    assert package["loaded"]["study_id"] == "SYN-P365-CARD-1001"
    ages = _item(package, "11.2")
    assert ages["conflicts"]
    assert "64" in ages["candidate_text"] and "70" in ages["candidate_text"]
    assert "neither value is selected" in ages["candidate_text"].casefold()
    packet = next(item for item in package["packets"] if item["heading_number"] == "11.2")
    assert any(excerpt["location"].endswith("page 1") for excerpt in packet["source_excerpts"])
    assert any(excerpt["location"].endswith("page 2") for excerpt in packet["source_excerpts"])
    assert packet["generated_origin"] != "source"
    failed = _item(package, "9.6")
    assert "EXTRACTION_FAILED" in failed["validation_findings"]
    assert "zero" not in (failed["candidate_text"] or "").casefold()
    print("PASS test_loaded_document_keeps_source_locations")


def test_safety_statements_stay_on_their_sections():
    package = _package()
    ae = _item(package, "12.2.2")
    sae = _item(package, "12.3")
    assert "40.0%" in ae["candidate_text"]
    assert "10.0%" not in ae["candidate_text"]
    assert "10.0%" in sae["candidate_text"]
    assert "40.0%" not in sae["candidate_text"]
    print("PASS test_safety_statements_stay_on_their_sections")


def test_gate_paths_do_not_populate():
    package = _package()
    now = "2026-10-20T08:10:00+0000"
    blocked = document_review.record_decision(package, _item(package, "12.2.2"), "APPROVE_SECTION_SCOPE", "approve", now=now, presented_candidate_hash=_item(package, "12.2.2")["candidate_hash"], presented_evidence_hash=_item(package, "12.2.2")["evidence_hash"])
    assert blocked["reason"] == "BLOCKED_NOT_CONFIGURED"
    assert blocked["persisted"] is False
    conflict = document_review.record_decision(
        package, _item(package, "11.2"), "APPROVE_SECTION_SCOPE", "approve", now=now,
        presented_candidate_hash=_item(package, "11.2")["candidate_hash"],
        presented_evidence_hash=_item(package, "11.2")["evidence_hash"],
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
    )
    assert conflict["reason"] == "UNRESOLVED_VALIDATION"
    na = _item(package, "11.5.4")
    approve_na = document_review.record_decision(
        package, na, "APPROVE_SECTION_SCOPE", "approve", now=now,
        presented_candidate_hash=na["candidate_hash"], presented_evidence_hash=na["evidence_hash"],
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
    )
    assert approve_na["reason"] == "NOT_APPLICABLE_IS_NOT_APPROVAL"
    marked = document_review.record_decision(
        package, na, "MARK_NOT_APPLICABLE", "source says not applicable", now=now,
        presented_candidate_hash=na["candidate_hash"], presented_evidence_hash=na["evidence_hash"],
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
    )
    assert marked["persisted"] is True
    assert marked["event"]["reviewer_authenticated"] is False
    assert marked["accepted_for_population"] is False
    clean = _item(package, "12.3")
    accepted = document_review.record_decision(
        package, clean, "APPROVE_SECTION_SCOPE", "fixture only", now=now,
        presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"],
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
    )
    assert accepted["persisted"] is False
    assert accepted["reason"] == "UNRESOLVED_VALIDATION"
    revision = document_review.record_decision(
        package, clean, "REQUEST_REVISION", "page citation is not a clinical result", now=now,
        presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"],
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
    )
    assert revision["persisted"] is True
    assert revision["event"]["reviewer_authenticated"] is False
    assert revision["accepted_for_population"] is False
    replay = document_review.record_decision(
        package, clean, "REQUEST_REVISION", "page citation is not a clinical result", now="2026-10-20T08:11:00+0000",
        presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"],
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
    )
    assert replay["reason"] == "IDEMPOTENT_REPLAY"
    stale = document_review.record_decision(
        package, clean, "APPROVE_SECTION_SCOPE", "changed", now=now,
        presented_candidate_hash="different-content", presented_evidence_hash=clean["evidence_hash"],
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
    )
    assert stale["reason"] == "STALE_DECISION"
    assert review.verify_ledger(package["ledger"])["intact"] is True
    print("PASS test_gate_paths_do_not_populate")


def test_other_study_evidence_is_not_applied():
    item = review.build_queue_item(
        {"section_id": "12.3", "heading_number": "12.3", "heading_text": "SAE", "population_status": "REVIEW_REQUIRED", "candidate_text": "Draft.", "selected_evidence_ids": ["EV-X"], "evidence_study_ids": ["SYN-OTHER-9999"]},
        study_id="SYN-P365-CARD-1001", package_id="doc-p365", evidence_text={"EV-X": "Foreign efficacy 99.0%."},
    )
    ledger = review.new_ledger()
    result = review.decide(
        ledger, item, "APPROVE_SECTION_SCOPE",
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-5"},
        rationale="wrong study", presented_candidate_hash=item["candidate_hash"],
        presented_evidence_hash=item["evidence_hash"], now="2026-10-20T08:12:00+0000",
    )
    assert result["reason"] == "STUDY_MISMATCH"
    assert result["persisted"] is False
    print("PASS test_other_study_evidence_is_not_applied")


if __name__ == "__main__":
    tests = [
        test_loaded_document_keeps_source_locations,
        test_safety_statements_stay_on_their_sections,
        test_gate_paths_do_not_populate,
        test_other_study_evidence_is_not_applied,
    ]
    for item in tests:
        item()
    print(f"{len(tests)} passed, 0 failed, {len(tests)} total")
