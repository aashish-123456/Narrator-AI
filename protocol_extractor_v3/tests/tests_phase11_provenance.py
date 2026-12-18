"""Phase 11A provenance tests. No model call and no production write."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import csr_phase11_benchmark as bench
import csr_phase11_provenance as prov
import evidence_store

ROOT = Path(__file__).resolve().parent
_REDIRECT = os.environ.get("CSR_PHASE_OUTPUT_ROOT", "").strip()
OUT = Path(_REDIRECT) / "oncology_phase11_provenance_benchmark" if _REDIRECT else ROOT / "oncology_phase11_provenance_benchmark"
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE9 = ROOT / "oncology_phase9_validation"
PHASE10 = ROOT / "oncology_phase10_table_integrity"
GUARDED = (
    PHASE6 / "population_map.json",
    PHASE6 / "ONCOLOGY_PHASE3_DETERMINISTIC.docx",
    PHASE6 / "PHASE6_REPORT.md",
    PHASE9 / "evidence_eligibility_ledger.json",
    PHASE9 / "study_identity_audit.json",
    PHASE9 / "table_preservation_audit.json",
    PHASE10 / "table_preservation_audit.json",
    PHASE10 / "study_identity_review_dossiers.json",
)


def _sha(path: Path) -> str:
    if not path.exists():
        return "NOT_CHECKED"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows():
    ids = [row["evidence_id"] for row in json.loads((PHASE9 / "study_identity_audit.json").read_text(encoding="utf-8"))["tables"]]
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    loaded = {row["evidence_id"]: row for row in store.load_items("MED1-202201")}
    return ids, [loaded[item] for item in ids]


def test_nineteen_traces_stay_unassessed_and_do_not_treat_package_id_as_proof():
    before = {str(path): _sha(path) for path in GUARDED}
    ids, rows = _rows()
    assert len(rows) == 19
    _document, inventory = prov.load_inventory(PHASE6 / "artifact_identity_register.json")
    store = evidence_store.EvidenceStore(evidence_store.store_path(ROOT / "csr_evidence.sqlite"))
    package = dict(store._db.execute("select * from packages where package_id=?", ("MED1-202201",)).fetchone())
    traced = prov.trace_tables(rows, inventory, package)
    assert traced["table_count"] == 19
    assert traced["tables_meeting_identity_policy"] == []
    assert [row["evidence_id"] for row in traced["traces"]] == ids
    for trace in traced["traces"]:
        assert trace["identity"]["assessment_state"] == "UNASSESSED"
        assert trace["identity"]["meets_table_identity_policy"] is False
        assert trace["normalizer_grid_is_none"] is True
        states = {gap["field"]: gap["state"] for gap in trace["gaps"]}
        assert states["structured_content.table"] == prov.DROPPED
        assert states["study_id"] == prov.AMBIGUOUS
        assert states["footnotes"] == prov.NOT_IN_EXTRACTION
        assert states["pdf_file_sha256"] == prov.NOT_INSPECTABLE
        assert states["document_identity_doi"] == prov.AMBIGUOUS
    page12 = [trace for trace in traced["traces"] if trace["source_reference"]["page_number"] == 12]
    assert len(page12) > 1
    assert all(trace["page_inventory_link"]["state"] == prov.AMBIGUOUS for trace in page12)
    unique = next(trace for trace in traced["traces"] if trace["evidence_id"] == "EV-000789")
    assert unique["page_inventory_link"]["artifact_id"] == "SUPPL-TABLE-1"
    assert unique["page_inventory_link"]["study_id_embedded"] is False
    assert {str(path): _sha(path) for path in GUARDED} == before
    _write(traced, before)


def test_benchmark_guard_rejects_remote_endpoints_and_oncology_ids():
    assert bench.endpoint_is_local("http://127.0.0.1:11434/api/chat") is True
    assert bench.endpoint_is_local("https://example.com/api/chat") is False
    try:
        bench.reject_oncology_payload({"evidence_id": "EV-000789"})
    except RuntimeError as exc:
        assert str(exc) == "ONCOLOGY_EVIDENCE_BLOCKED"
    else:
        raise AssertionError("oncology payload was accepted")
    assert bench.score_output("select", {"selected_evidence_ids": ["EV-SYN-OBJECTIVE"]})["correct"] is True
    assert bench.score_output("select", {"selected_evidence_ids": ["EV-SYN-UNRELATED"]})["correct"] is False
    assert bench.score_output("abstain", {"selected_evidence_ids": [], "abstained": True})["abstention_correct"] is True
    assert bench.score_output("draft", {"evidence_ids": ["EV-SYN-OBJECTIVE"], "candidate_text": "The objective is planned.", "abstained": False})["unsupported_claim"] is False


def _write(traced: dict, hashes: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    gaps = prov.gap_summary(traced["traces"])
    (OUT / "table_provenance_trace.json").write_text(json.dumps(traced, indent=2, default=str), encoding="utf-8")
    (OUT / "identity_evidence_gaps.json").write_text(json.dumps(gaps, indent=2), encoding="utf-8")
    lines = [
        "# Phase 11A provenance",
        "",
        f"Tables traced: {traced['table_count']}.",
        f"Tables meeting the table-identity policy: {len(traced['tables_meeting_identity_policy'])}.",
        "Every table remains UNASSESSED. The package study id and the supplement DOI are recorded as ambiguous and are not table identity.",
        "The normalizer drops structured_content.table. Footnotes and an evidence-row table number are not in the extraction record.",
        "The PDF file was not opened. Its file hash is not inspectable from the evidence row.",
        "CSR status: REVIEW_REQUIRED.",
        "Integrity hashes were unchanged.",
    ]
    for path, digest in hashes.items():
        lines.append(f"SHA-256 {path}: {digest}")
    (OUT / "PHASE11A_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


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
