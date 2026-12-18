"""Phase 13 identity review tests. No model call and no production write."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import csr_phase12_provenance as phase12
import csr_phase13_identity_review as phase13
import evidence_store

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase13_identity_review" if _REDIRECT else ROOT / "oncology_phase13_identity_review"
PDF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE9 = ROOT / "oncology_phase9_validation"
PHASE10 = ROOT / "oncology_phase10_table_integrity"
PHASE11 = ROOT / "oncology_phase11_provenance_benchmark"
PHASE12 = ROOT / "oncology_phase12_provenance_repair"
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
    PHASE12 / "PHASE12_RUN_REPORT.md",
    PHASE12 / "PHASE12_RECONNAISSANCE.md",
    PHASE12 / "provenance_preservation_audit.json",
    PHASE12 / "source_page_review_manifest.json",
    PHASE12 / "identity_review_decisions.json",
    PHASE12 / "validation_test_report.json",
)


def _sha(path: Path) -> str:
    if not path.exists():
        return "NOT_CHECKED"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _row(evidence_id="EV-1", page=2, rows=None, study_id="MED1-202201"):
    return {
        "evidence_id": evidence_id,
        "page_number": page,
        "study_id": study_id,
        "identity_status": "UNASSESSED",
        "structured_content": {"table": {"headers": ["A"], "rows": rows or [["Routinely performing LS surveillance", "37/37 (100·0%)"]]}},
    }


def test_hash_mismatch_and_missing_pdf_stop_before_review():
    missing = phase13.verify_pdf(Path(r"C:\missing\not-the-source.pdf"))
    assert missing["ok"] is False
    assert missing["reason"] == "SOURCE_PDF_NOT_FOUND"
    assert missing["sha256"] is None
    wrong = ROOT / "oncology_phase13_identity_review" / "_not_the_pdf.txt"
    wrong.parent.mkdir(parents=True, exist_ok=True)
    wrong.write_text("substitute", encoding="utf-8")
    refused = phase13.verify_pdf(wrong)
    wrong.unlink()
    assert refused["ok"] is False
    assert refused["reason"] == "PDF_HASH_DOES_NOT_MATCH_REGISTER"
    assert phase13.review_rows([], {}, pdf_sha256=None) == []


def test_multiple_candidates_stay_unresolved_without_using_order():
    text = "Supplementary table 9: Characteristics of patients with colorectal cancer\nAge, median (IQR)\n55 (39–77)\nMLH1\n2 (28·6)\n"
    rows = [
        _row("EV-A", 12, [["Age, median (IQR)", "55 (39–77)"]]),
        _row("EV-B", 12, [["MLH1", "2 (28·6)"]]),
    ]
    reviewed = phase13.review_rows(rows, {12: text}, pdf_sha256="abc")
    assert [item["evidence_id"] for item in reviewed] == ["EV-A", "EV-B"]
    assert all(item["unique_table_mapping"] is False for item in reviewed)
    assert all(item["review_outcome"] == "UNRESOLVED_AMBIGUITY" for item in reviewed)
    assert all(item["identity_status"] == "UNASSESSED" for item in reviewed)
    assert all(item["package_study_id_used"] is False for item in reviewed)


def test_one_distinctive_cell_maps_to_one_visible_title_without_promoting_identity():
    text = (
        "Supplementary table 6a: Exploratory sensitivity analysis\n"
        "ADR, n/N (%)\n102/314 (32·5)\n"
        "Supplementary table 6b: Exploratory sensitivity analysis\n"
        "ADR, n/N (%)\n12/55 (21·8)\n"
    )
    row = _row("EV-6A", 9, [["ADR, n/N (%)", "102/314 (32·5)"]])
    reviewed = phase13.review_rows([row], {9: text}, pdf_sha256="abc")[0]
    assert reviewed["unique_table_mapping"] is True
    assert "6a" in reviewed["observed_text"]["mapped_table_title"]
    assert reviewed["visible_identity_text"] == []
    assert reviewed["identity_evidence_result"] == "INSUFFICIENT_SOURCE_EVIDENCE"
    assert reviewed["reviewer_decision"] == "PENDING"
    assert "MED1-202201" not in json.dumps(reviewed["visible_identity_text"])


def test_visible_trial_name_is_quoted_and_still_not_a_match():
    text = "CADLY2 investigators\nFirst names\nSurnames\nAnne-Sophie Layritz\n"
    reviewed = phase13.review_rows([_row("EV-INV", 16, [["Anne-Sophie", "Layritz"]])], {16: text}, pdf_sha256="abc")[0]
    assert any("CADLY2" in line for line in reviewed["visible_identity_text"])
    assert reviewed["identity_status"] == "UNASSESSED"
    assert reviewed["reviewer"] is None
    assert reviewed["review_timestamp"] is None
    decisions = phase13.pending_decisions([reviewed])
    assert decisions["decisions_recorded"] == 0
    assert decisions["promotions"] == 0
    assert decisions["entries"][0]["assessment_outcome"] is None


def test_nineteen_tables_keep_prior_artifacts_and_leave_decisions_pending():
    before = {str(path): _sha(path) for path in GUARDED}
    checked = phase13.verify_pdf(PDF)
    assert checked["ok"] is True
    assert checked["sha256"] == phase12.REGISTERED_PDF_SHA256
    manifest = json.loads((PHASE12 / "source_page_review_manifest.json").read_text(encoding="utf-8"))
    images = {
        image["page_number"]: image["image"]
        for image in manifest["images"]["images"]
        if image.get("available")
    }
    assert len(images) == 16
    assert all(Path(path).exists() for path in images.values())
    ids = [row["evidence_id"] for row in json.loads((PHASE9 / "study_identity_audit.json").read_text(encoding="utf-8"))["tables"]]
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    loaded = {row["evidence_id"]: row for row in store.load_items("MED1-202201")}
    rows = [loaded[item] for item in ids]
    page_text = phase13.read_page_text(PDF, sorted({row["page_number"] for row in rows}))
    observations = phase13.review_rows(rows, page_text, pdf_sha256=checked["sha256"], image_for_page=images)
    decisions = phase13.pending_decisions(observations)
    assert len(observations) == 19
    assert {item["evidence_id"] for item in observations} == set(ids)
    assert all(item["identity_status"] == "UNASSESSED" for item in observations)
    assert all(item["reviewer_decision"] == "PENDING" for item in observations)
    assert all(item["reviewer"] is None and item["review_timestamp"] is None for item in observations)
    assert all(item["source_pdf_sha256"] == phase12.REGISTERED_PDF_SHA256 for item in observations)
    assert decisions["decisions_recorded"] == 0
    assert decisions["promotions"] == 0
    ambiguous = [item for item in observations if item["source_page"] in {12, 13}]
    assert len(ambiguous) == 5
    assert all(item["unique_table_mapping"] is False for item in ambiguous)
    assert all(item["review_outcome"] == "UNRESOLVED_AMBIGUITY" for item in ambiguous)
    page9 = next(item for item in observations if item["evidence_id"] == "EV-000924")
    assert page9["unique_table_mapping"] is True
    assert "6a" in page9["observed_text"]["mapped_table_title"]
    assert "6b" in " ".join(page9["observed_text"]["table_titles"])
    investigators = next(item for item in observations if item["evidence_id"] == "EV-001147")
    assert any("CADLY2" in line for line in investigators["visible_identity_text"])
    assert investigators["identity_status"] == "UNASSESSED"
    serialized = json.dumps(observations)
    assert "MED1-202201" not in serialized
    assert all(item["source_page_image_reused"] is True for item in observations)
    assert {str(path): _sha(path) for path in GUARDED} == before
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "source_page_identity_observations.json").write_text(json.dumps({
        "version": phase13.PHASE13_VERSION,
        "pdf_sha256": checked["sha256"],
        "pdf_check": checked["reason"],
        "text_source": "pdf_text_layer",
        "llm_invoked": False,
        "table_count": len(observations),
        "observations": observations,
    }, indent=2), encoding="utf-8")
    (OUT / "identity_review_decisions.json").write_text(json.dumps(decisions, indent=2), encoding="utf-8")
    (OUT / "PHASE13_REVIEW_GUIDE.md").write_text(
        phase13.review_guide(observations, pdf_path=str(PDF), pdf_sha256=checked["sha256"]),
        encoding="utf-8",
    )
    lines = [
        "# Phase 13 identity review",
        "",
        f"Candidates reviewed: {len(observations)}.",
        f"Unique table mappings: {sum(1 for item in observations if item['unique_table_mapping'])}.",
        f"Unresolved ambiguity: {sum(1 for item in observations if item['review_outcome'] == 'UNRESOLVED_AMBIGUITY')}.",
        f"Insufficient source evidence: {sum(1 for item in observations if item['identity_evidence_result'] == 'INSUFFICIENT_SOURCE_EVIDENCE')}.",
        "Identity promotions: 0. Reviewer decisions recorded: 0. Identity status remains UNASSESSED.",
        "CSR status remains REVIEW_REQUIRED.",
        f"Registered PDF SHA-256 verified: {checked['sha256']}.",
        "Source-page images were reused. Page text was quoted from the local text layer and was not sent to a model.",
        "The package study id, filename, and supplement DOI were not used as table identity.",
        "Integrity hashes were unchanged.",
    ]
    for path, digest in before.items():
        lines.append(f"SHA-256 {path}: {digest}")
    (OUT / "PHASE13_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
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
        "command": "python tests_phase13_identity_review.py",
        "interpreter": r"C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe",
        "llm_invoked": False,
        "network_calls": 0,
        "csr_generated": False,
        "csr_status": "REVIEW_REQUIRED",
        "identity_promotions": 0,
    }, indent=2), encoding="utf-8")
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    raise SystemExit(failed)
