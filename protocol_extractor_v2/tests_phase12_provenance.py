"""Phase 12 provenance repair tests. No model call and no production write."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import csr_phase12_provenance as phase12
import csr_post_extraction as post
import evidence_store

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase12_provenance_repair" if _REDIRECT else ROOT / "oncology_phase12_provenance_repair"
PDF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE9 = ROOT / "oncology_phase9_validation"
PHASE10 = ROOT / "oncology_phase10_table_integrity"
PHASE11 = ROOT / "oncology_phase11_provenance_benchmark"
GUARDED = (
    PHASE6 / "population_map.json",
    PHASE6 / "ONCOLOGY_PHASE3_DETERMINISTIC.docx",
    PHASE6 / "PHASE6_REPORT.md",
    PHASE9 / "evidence_eligibility_ledger.json",
    PHASE9 / "study_identity_audit.json",
    PHASE9 / "table_preservation_audit.json",
    PHASE10 / "table_preservation_audit.json",
    PHASE10 / "study_identity_review_dossiers.json",
    PHASE11 / "table_provenance_trace.json",
    PHASE11 / "identity_evidence_gaps.json",
)


def _sha(path: Path) -> str:
    if not path.exists():
        return "NOT_CHECKED"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _row(**overrides) -> dict:
    row = {
        "evidence_id": "EV-FIXTURE",
        "document_id": "Oncology study tables..pdf",
        "document_name": "Oncology study tables..pdf",
        "document_hash": "abc",
        "page_number": 4,
        "page_range": "4",
        "original_heading": "Supplementary appendix 1",
        "original_order": 80,
        "source_origin": "SEPARATE_DOCUMENT",
        "source_type": "TLF",
        "content_type": "TABLE",
        "identity_status": "UNASSESSED",
        "study_id": "MED1-202201",
        "title": "",
        "caption": "",
        "full_text": "Arm | n",
        "structured_content": {"kind": "TABLE", "title": "", "caption": "", "table": {"headers": ["Arm", "n"], "rows": [["A", "10"], ["B", "2"]]}},
    }
    row.update(overrides)
    return row


def test_original_table_object_is_preserved_without_mutating_the_source():
    row = _row()
    normalized = post.normalize_evidence([row])[0]
    assert normalized["original_table"] == row["structured_content"]["table"]
    assert normalized["grid"] is None
    normalized["original_table"]["rows"][0][1] = "99"
    assert row["structured_content"]["table"]["rows"][0][1] == "10"


def test_provenance_fields_survive_normalization():
    row = _row()
    check = phase12.compare_row(row)
    assert all(field["state"] == "PRESERVED" for field in check["fields"])
    assert check["table_object_state"] == "PRESERVED"
    assert check["identity_status_changed"] is False


def test_absent_metadata_is_not_fabricated():
    row = _row()
    normalized = post.normalize_evidence([row])[0]
    assert normalized["document_name"] == "Oncology study tables..pdf"
    bare = {"evidence_id": "EV-BARE", "source_type": "TLF", "content_type": "TABLE", "full_text": "x", "page_number": 1}
    normalized_bare = post.normalize_evidence([bare])[0]
    assert normalized_bare["document_hash"] is None
    assert normalized_bare["original_heading"] is None
    assert normalized_bare["original_order"] is None
    assert normalized_bare["source_origin"] is None
    assert normalized_bare["original_table"] is None
    assert "table_number" not in normalized_bare


def test_repeated_normalization_does_not_drop_or_mutate_the_source():
    row = _row()
    first = post.normalize_evidence([row])[0]
    second = post.normalize_evidence([first])[0]
    assert second["original_table"] == row["structured_content"]["table"]
    assert second["document_hash"] == "abc"
    assert second["original_heading"] == "Supplementary appendix 1"
    assert second["table_preservation_status"] == "PRESERVED"
    assert row["structured_content"]["table"]["rows"][0] == ["A", "10"]


def test_existing_grid_shapes_still_normalize_and_incomplete_tables_are_not_repaired():
    grid_row = {"evidence_id": "EV-GRID", "source_type": "TLF", "content_type": "TABLE", "page_number": 1,
                "full_text": "grid", "structured_content": {"grid": [["H"], ["1"]]}}
    assert post.normalize_evidence([grid_row])[0]["grid"] == [["H"], ["1"]]
    rows_row = {"evidence_id": "EV-ROWS", "source_type": "TLF", "content_type": "TABLE", "page_number": 1,
                "full_text": "rows", "structured_content": {"table_grid": [["H"], ["2"]]}}
    assert post.normalize_evidence([rows_row])[0]["grid"] == [["H"], ["2"]]
    broken = _row(structured_content={"table": {"headers": "not-a-list"}})
    normalized = post.normalize_evidence([broken])[0]
    assert normalized["original_table"] is None
    assert normalized["table_preservation_status"] == "INCOMPLETE"
    assert normalized["grid"] is None


def test_json_round_trip_keeps_the_table_and_provenance():
    check = phase12.compare_row(_row())
    assert check["round_trip_equal"] is True
    assert check["table_object_equal"] is True


def test_identity_status_stays_unassessed():
    row = _row(identity_status="UNASSESSED")
    normalized = post.normalize_evidence([row])[0]
    assert normalized["identity_status"] == "UNASSESSED"
    assert phase12.compare_row(row)["identity_status_changed"] is False


def test_multiple_tables_on_one_page_stay_ambiguous():
    rows = [_row(evidence_id="EV-A", page_number=12), _row(evidence_id="EV-B", page_number=12, original_order=81)]
    pages = phase12.page_groups(rows)
    assert pages[0]["multiple_tables"] is True
    assert pages[0]["table_boundary"] == "AMBIGUOUS"
    assert pages[0]["identity_shared_by_page"] is False
    assert pages[0]["evidence_ids"] == ["EV-A", "EV-B"]


def test_missing_pdf_is_reported_and_a_single_table_page_is_not_called_shared():
    missing = phase12.render_source_pages(Path(r"C:\missing\not-the-source.pdf"), [{"page_number": 2, "evidence_ids": ["EV-1"]}], OUT / "unused")
    assert missing["available"] is False
    assert missing["reason"] == "SOURCE_PDF_NOT_FOUND"
    pages = phase12.page_groups([_row(page_number=2)])
    assert pages[0]["table_boundary"] == "ONE_STORED_TABLE"
    assert pages[0]["visual_boundary_in_metadata"] is False


def test_pending_review_does_not_promote_identity():
    decisions = phase12.pending_decisions([_row()])
    assert decisions["decisions_recorded"] == 0
    assert decisions["entries"][0]["status"] == "PENDING"
    assert decisions["entries"][0]["assessment_outcome"] is None
    assert decisions["entries"][0]["identity_status"] == "UNASSESSED"


def test_nineteen_tables_and_registered_pdf_pages_leave_prior_artifacts_unchanged():
    before = {str(path): _sha(path) for path in GUARDED}
    ids = [row["evidence_id"] for row in json.loads((PHASE9 / "study_identity_audit.json").read_text(encoding="utf-8"))["tables"]]
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    loaded = {row["evidence_id"]: row for row in store.load_items("MED1-202201")}
    rows = [loaded[item] for item in ids]
    audits = [phase12.compare_row(row) for row in rows]
    assert len(audits) == 19
    assert all(item["table_object_state"] == "PRESERVED" for item in audits)
    assert all(item["round_trip_equal"] for item in audits)
    assert all(item["identity_status_changed"] is False for item in audits)
    assert all(item["identity_status_after"] == "UNASSESSED" for item in audits)
    pages = phase12.page_groups(rows)
    shared = [page for page in pages if page["multiple_tables"]]
    assert {page["page_number"] for page in shared} >= {12, 13}
    rendered = phase12.render_source_pages(PDF, pages, OUT / "source_pages")
    assert rendered["available"] is True
    assert rendered["sha256"] == phase12.REGISTERED_PDF_SHA256
    assert all(image["labeled_with_study_identity"] is False for image in rendered["images"] if image.get("available"))
    assert all(image["labeled_with_table_number"] is False for image in rendered["images"] if image.get("available"))
    decisions = phase12.pending_decisions(rows)
    assert decisions["decisions_recorded"] == 0
    assert {str(path): _sha(path) for path in GUARDED} == before
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "provenance_preservation_audit.json").write_text(json.dumps({
        "version": phase12.PHASE12_VERSION, "table_count": len(audits), "tables": audits,
    }, indent=2, default=str), encoding="utf-8")
    candidates = phase12.review_candidates(rows, pages, pdf_path=str(PDF), pdf_sha256=rendered.get("sha256"))
    assert len(candidates) == 19
    assert all(item["reviewer_decision"] == "PENDING" for item in candidates)
    assert all(item["identity_evidence_visibly_available"] is None for item in candidates)
    assert all(item["mapping"] == "AMBIGUOUS" for item in candidates if item["page_number"] in {12, 13})
    (OUT / "source_page_review_manifest.json").write_text(json.dumps({
        "version": phase12.PHASE12_VERSION, "pdf_sha256": rendered.get("sha256"),
        "pages": pages, "candidates": candidates, "images": rendered,
    }, indent=2), encoding="utf-8")
    (OUT / "identity_review_decisions.json").write_text(json.dumps(decisions, indent=2), encoding="utf-8")
    lines = [
        "# Phase 12 provenance repair",
        "",
        f"Tables audited: {len(audits)}.",
        f"Table objects preserved: {sum(1 for item in audits if item['table_object_state'] == 'PRESERVED')}.",
        f"Identity status changes: {sum(1 for item in audits if item['identity_status_changed'])}.",
        f"Source pages rasterized: {sum(1 for image in rendered['images'] if image.get('available'))}.",
        f"Pages with more than one stored table: {', '.join(str(page['page_number']) for page in shared)}.",
        "Reviewer decisions recorded: 0. CSR status remains REVIEW_REQUIRED.",
        "The registered PDF was rasterized for review. Page text was not extracted into an identity decision.",
        "Integrity hashes were unchanged.",
    ]
    for path, digest in before.items():
        lines.append(f"SHA-256 {path}: {digest}")
    (OUT / "PHASE12_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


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
        "passed": len(names) - failed, "failed": failed, "total": len(names), "tests": results,
        "command": "python tests_phase12_provenance.py",
        "interpreter": r"C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe",
        "llm_invoked": False, "network_calls": 0, "pdf_text_extraction": False,
        "csr_status": "REVIEW_REQUIRED",
    }, indent=2), encoding="utf-8")
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    raise SystemExit(failed)
