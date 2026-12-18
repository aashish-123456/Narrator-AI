"""SAE post-extraction test against stored Gemma output. No model call and no production write."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import csr_post_extraction as post
import evidence_store

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_post_extraction_pilot"
GUARDED = (
    ROOT / "oncology_phase6_deterministic" / "PHASE6_REPORT.md",
    ROOT / "oncology_phase6_deterministic" / "population_map.json",
    ROOT / "oncology_phase7_shadow" / "PHASE7_REPORT.md",
    ROOT / "oncology_phase7a_validation" / "PHASE7A_REPORT.md",
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_sae_heading_uses_extracted_protocol_and_flags_missing_table():
    before = {str(path): _sha(path) for path in GUARDED}
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    rows = store.load_items("MED1-202201")
    result = post.run_heading(
        "12.3", "Serious Adverse Events", rows, parent="12", study_id="MED1-202201",
        siblings=["Extent of Exposure", "Adverse Events", "Deaths"],
    )
    packet = result["packet"]
    selected = {row["evidence_id"] for row in packet["selection_reasons"]}
    assert "serious adverse" in result["intent"]["retrieval_concepts"]
    assert packet["protocol"]
    assert packet["sap"]
    assert selected & {"EV-000372", "EV-000384"}
    assert selected & {"EV-000670", "EV-000754"}
    assert packet["tables"] == []
    assert packet["status"] == "BLOCKED_MISSING_EVIDENCE"
    text = result["draft"]["candidate_text"].casefold()
    assert "zero event" not in text
    assert "no deaths" not in text
    assert "no serious" not in text
    assert result["draft"]["model_invoked"] is False
    assert result["validation"]["csr_status"] == "REVIEW_REQUIRED"
    assert result["validation"]["eligible_for_population"] is False
    assert result["candidate_map"]["production_population_map_updated"] is False
    assert result["candidate_map"]["docx_written"] is False
    assert {str(path): _sha(path) for path in GUARDED} == before
    _write_report(result, len(rows))


def test_present_sae_grid_is_preserved_without_reconstruction():
    grid = [["Treatment", "Subjects", "SAEs"], ["Arm A", "10", "2"]]
    rows = [{
        "evidence_id": "EV-FIXTURE-SAE",
        "document_id": "fixture-tlf",
        "source_type": "TLF",
        "study_id": "MED1-202201",
        "page_number": 4,
        "content_type": "TABLE",
        "title": "Table 14.3.1 Serious Adverse Events",
        "caption": "Exact source caption",
        "full_text": "Serious adverse events by treatment group",
        "identity_status": "SAME_STUDY",
        "structured_content": {"grid": grid, "footnotes": ["a Exact footnote"]},
    }]
    result = post.run_heading("12.3", "Serious Adverse Events", rows, study_id="MED1-202201")
    block = result["draft"]["table_blocks"][0]
    assert block["grid"] == grid
    assert block["grid_reconstructed"] is False
    assert block["caption"] == "Exact source caption"
    assert block["footnotes"] == ["a Exact footnote"]
    assert result["packet"]["status"] == "READY_FOR_DRAFT"
    assert result["validation"]["deterministic_checks_passed"] is True
    assert result["validation"]["eligible_for_population"] is False
    assert result["candidate_map"]["csr_status"] == "REVIEW_REQUIRED"


def test_same_workflow_covers_the_template_without_population():
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    rows = store.load_items("MED1-202201")
    assembled = post.run_template(rows, study_id="MED1-202201")
    sae = next(item for item in assembled["sections"] if item["heading_number"] == "12.3")
    assert sae["status"] == "BLOCKED_MISSING_EVIDENCE"
    assert assembled["csr_status"] == "REVIEW_REQUIRED"
    assert assembled["docx_written"] is False
    assert all(item["eligible_for_population"] is False for item in assembled["sections"])
    assert all(item["model_invoked"] is False for item in assembled["sections"])
    OUT.mkdir(exist_ok=True)
    (OUT / "template_section_status.json").write_text(json.dumps(assembled, indent=2), encoding="utf-8")


def test_invented_zero_and_unknown_evidence_fail_validation():
    packet = {
        "status": "BLOCKED_MISSING_EVIDENCE",
        "protocol": [{"evidence_id": "EV-1", "text": "planned definition", "source_role": "PROTOCOL"}],
        "sap": [],
        "tables": [],
    }
    draft = {
        "candidate_text": "There were zero events.",
        "claims": [{"text": "rate 12%", "evidence_ids": ["EV-MISSING"]}],
        "table_blocks": [],
    }
    findings = post.validate_candidate(packet, draft)["findings"]
    assert "MISSING_EVIDENCE_TREATED_AS_ZERO" in findings
    assert "UNKNOWN_EVIDENCE_ID" in findings
    assert "NUMBER_NOT_IN_SELECTED_EVIDENCE" in findings


def test_quarantined_and_other_study_rows_are_not_selected():
    rows = [
        {"evidence_id": "Q-S3", "source_type": "TLF", "content_type": "TABLE", "study_id": "MED1-202201",
         "page_number": 1, "title": "Serious Adverse Events", "full_text": "serious adverse", "quarantined": True},
        {"evidence_id": "EV-OTHER", "source_type": "PROTOCOL", "content_type": "PARAGRAPH", "study_id": "OTHER",
         "page_number": 1, "full_text": "serious adverse event"},
    ]
    result = post.run_heading("12.3", "Serious Adverse Events", rows, study_id="MED1-202201")
    assert result["packet"]["tables"] == []
    assert result["packet"]["protocol"] == []
    rejected = {item["reason"] for item in post.retrieve(result["intent"], post.normalize_evidence(rows), study_id="MED1-202201")["rejected"]}
    assert "QUARANTINED" in rejected
    assert "FOREIGN_OR_OTHER_STUDY" in rejected


def _write_report(result: dict, row_count: int) -> None:
    OUT.mkdir(exist_ok=True)
    section = result["candidate_map"]["sections"][0]
    payload = {
        "pipeline_version": post.PIPELINE_VERSION,
        "jev_sdk": "NOT_INSTALLED",
        "model_invoked": section["model_invoked"],
        "extracted_rows_read": row_count,
        "heading_number": section["heading_number"],
        "section_status": section["validation"]["section_status"],
        "csr_status": section["validation"]["csr_status"],
        "selected_evidence_ids": section["selected_evidence_ids"],
        "missing_evidence": section["missing_evidence"],
        "production_population_map_updated": False,
        "docx_written": False,
        "data_flow": [
            "evidence_store.load_items",
            "normalize_evidence",
            "csr_template_intelligence.contract_for_heading",
            "heading_intent",
            "retrieve narrative and TLF separately",
            "evidence_packet",
            "deterministic draft unless CSR_POST_EXTRACTION_USE_LLM",
            "validate_candidate",
            "candidate map in oncology_post_extraction_pilot",
        ],
    }
    (OUT / "sae_run.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    lines = [
        "# Post-extraction SAE run",
        "",
        f"Status: {payload['section_status']}. CSR remains {payload['csr_status']}.",
        f"Rows read from the existing registry: {row_count}.",
        f"Model invoked: {payload['model_invoked']}. Jev SDK: {payload['jev_sdk']}.",
        f"Selected evidence: {', '.join(payload['selected_evidence_ids'])}.",
        "Missing evidence: OBSERVED_TLF_RESULT. No SAE result table is present in the extracted TLF rows.",
        "The production population map and DOCX were not written.",
        "",
        "Data flow: stored evidence rows -> heading contract -> intent -> separate narrative and table retrieval -> sufficiency gate -> deterministic candidate -> validation -> isolated candidate map.",
    ]
    (OUT / "SAE_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import traceback
    failed = 0
    names = [name for name, fn in list(globals().items()) if name.startswith("test_") and callable(fn)]
    for name in names:
        try:
            globals()[name]()
            print("PASS", name)
        except Exception:
            failed += 1
            print("FAIL", name)
            traceback.print_exc()
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    raise SystemExit(failed)
