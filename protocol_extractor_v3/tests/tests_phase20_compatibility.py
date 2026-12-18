"""Phase 20 adapters and isolated regression. The production evidence database is not opened for writes.

A hash change in a protected file stops the suite loop. Baselines are not rewritten.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import csr_phase20_ingestion as ingest
import csr_phase20_shadow as shadow
import csr_phase9_gate as gate
import csr_post_extraction as post
import study_package_gate as package_gate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase20_compatibility"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase20_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
PHASE19 = ROOT / "oncology_phase19_compatibility"
PASSWORD = "p20-explicit-pw"


def _sha(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _protected() -> list[str]:
    prior = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    paths = list(prior["hashes"])
    for directory in (PHASE17, ROOT / "oncology_phase18_compatibility_expansion", PHASE19, ROOT / "oncology_phase6_deterministic"):
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if path.is_file() and "_baseline_backup" not in path.parts and "regression_outputs" not in path.parts and path.suffix.lower() in {".json", ".md", ".docx", ".pdf"}:
                relative = path.relative_to(ROOT).as_posix()
                if relative not in paths:
                    paths.append(relative)
    relative_db = PRODUCTION_DB.relative_to(ROOT).as_posix()
    if relative_db not in paths:
        paths.append(relative_db)
    return paths


def _pdf(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:120])
        y += 16
    payload = document.tobytes()
    document.close()
    return payload


def _encrypted(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:120])
        y += 16
    payload = document.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=PASSWORD, owner_pw=PASSWORD + "-owner")
    document.close()
    return payload


def _docx() -> bytes:
    xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Protocol SYN-CARD-1001</w:t></w:r></w:p>
<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>Endpoints</w:t></w:r></w:p>
<w:p><w:r><w:t>Primary endpoint is MACE.</w:t></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Arm</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Rate</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:p><w:r><w:t>SYN</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>12.0%</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
</w:body></w:document>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'></Types>")
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def _xlsx() -> bytes:
    import openpyxl
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Efficacy"
    sheet["A1"] = "Arm"
    sheet["B1"] = "Rate"
    sheet["A2"] = "SYN"
    sheet["B2"] = "12.0%"
    sheet["C2"] = "=1+1"
    sheet.merge_cells("A3:B3")
    sheet["A3"] = "footnote marker only"
    other = book.create_sheet("Safety")
    other["A1"] = "Events"
    other["A2"] = None
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _contains_password(payload: dict) -> bool:
    return PASSWORD in json.dumps(payload)


def _run_one(script: str) -> dict:
    started = time.perf_counter()
    environment = os.environ.copy()
    environment["CSR_PHASE_OUTPUT_ROOT"] = str(REGRESSION)
    environment["CSR_EVIDENCE_DB"] = str(ISOLATED_DB)
    environment["PYTHONIOENCODING"] = "utf-8"
    before = _sha(PRODUCTION_DB)
    completed = subprocess.run(
        [sys.executable, str(ROOT / script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    after = _sha(PRODUCTION_DB)
    text = completed.stdout + "\n" + completed.stderr
    (REGRESSION / f"{script}.log").write_text(text, encoding="utf-8")
    match = re.search(r"(\d+) passed, (\d+) failed", text)
    passed = int(match.group(1)) if match else None
    failed = int(match.group(2)) if match else None
    if match is None and completed.returncode == 0:
        count = len(re.findall(r"^PASS ", text, re.M))
        if count:
            passed, failed = count, 0
    ran = re.search(r"Ran (\d+) tests?", text)
    if ran and completed.returncode == 0:
        passed, failed = int(ran.group(1)), 0
    status = "PASS" if completed.returncode == 0 and failed == 0 and passed else "FAIL"
    if "No module named 'pytest'" in text:
        status = "BLOCKED"
    if before != after:
        status = "FAIL_PROTECTED_DB"
    return {
        "command": f"python {script}",
        "exit_code": completed.returncode,
        "passed": passed,
        "failed": failed,
        "skipped": 0,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "status": status,
        "production_db_unchanged": before == after,
        "production_db_hash": after,
    }


def test_phase20_compatibility():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    (OUT / "protected_baseline_hashes.json").write_text(json.dumps({"hashes": before, "count": len(before)}, indent=2), encoding="utf-8")
    shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    isolated_before = _sha(ISOLATED_DB)

    text_pdf = ingest.ingest_pdf(_pdf(["Protocol Number: SYN-CARD-1001", "Primary endpoint is MACE."]), "protocol.pdf", source_type="PROTOCOL")
    scanned_path = ROOT / "oncology_phase18_compatibility_expansion" / "fixtures" / "scanned.pdf"
    scanned = ingest.ingest_pdf(scanned_path.read_bytes(), "scanned.pdf") if scanned_path.exists() else {"status": "NOT_TESTED", "evidence": [], "pages": []}
    encrypted = ingest.ingest_pdf(_encrypted(["Protocol Number: SYN-CARD-1001"]), "encrypted.pdf")
    unlocked = ingest.ingest_pdf(_encrypted(["Protocol Number: SYN-CARD-1001"]), "encrypted.pdf", password=PASSWORD)
    wrong = ingest.ingest_pdf(_encrypted(["Protocol Number: SYN-CARD-1001"]), "encrypted.pdf", password="wrong")
    docx = ingest.ingest_docx(_docx(), "protocol.docx", source_type="PROTOCOL")
    xlsx = ingest.ingest_xlsx(_xlsx(), "efficacy.xlsx")
    corrupt = ingest.ingest(b"not-a-pdf", "broken.pdf")
    table = next(item for item in docx["evidence"] if item["content_type"] == "TABLE")
    normalized = post.normalize_evidence([{
        "evidence_id": table["evidence_id"],
        "source_type": "PROTOCOL",
        "content_type": "TABLE",
        "page_number": 1,
        "identity_status": "UNASSESSED",
        "structured_content": table["structured_content"],
        "document_name": "protocol.docx",
        "document_hash": docx["file_hash"],
    }])[0]
    round_trip = json.loads(json.dumps(normalized))
    sheet = xlsx["evidence"][0]["structured_content"]
    matrix = {
        "text_pdf": {"status": "PASS" if "SYN-CARD-1001" in " ".join(item["text"] or "" for item in text_pdf["evidence"]) and text_pdf["model_invoked"] is False else "FAIL", "ingestion": "pymupdf-text", "scope": "synthetic"},
        "scanned_pdf": {"status": "REVIEW_REQUIRED" if scanned.get("status") == "REVIEW_REQUIRED" and any(item.get("text") is None for item in scanned.get("evidence") or []) else "FAIL", "ingestion": "detection-plus-ocr-status", "ocr": ingest.ocr_engine_status(), "scope": "synthetic fixture, OCR engine not required"},
        "docx": {"status": "PASS" if table["structured_content"]["table"]["rows"] == [["SYN", "12.0%"]] and any(item["content_type"] == "HEADING" for item in docx["evidence"]) else "FAIL", "ingestion": "ooxml", "scope": "synthetic"},
        "xlsx": {"status": "PASS" if sheet["rows"][1][1] == "12.0%" and sheet["formulas"][0]["formula"] == "=1+1" and sheet["formulas"][0]["cached_value"] is None else "FAIL", "ingestion": "openpyxl", "scope": "synthetic"},
        "encrypted_pdf": {"status": "PASS" if encrypted["status"] == "PASSWORD_REQUIRED" and wrong["status"] == "PASSWORD_REJECTED" and unlocked["password_accepted"] and "SYN-CARD-1001" in " ".join(item["text"] or "" for item in unlocked["evidence"]) and not _contains_password(unlocked) else "FAIL", "ingestion": "explicit-password-argument", "scope": "synthetic; password is not stored in the result"},
        "corrupt_pdf": {"status": "PASS" if corrupt["status"] == "INCOMPLETE" else "FAIL", "ingestion": "pymupdf", "scope": "synthetic"},
    }
    provenance = {
        "status": "PASS" if normalized.get("original_table", {}).get("rows") == [["SYN", "12.0%"]] and round_trip["original_table"] == normalized["original_table"] and normalized.get("document_hash") == docx["file_hash"] and all(item["identity_status"] == "UNASSESSED" for item in docx["evidence"]) else "FAIL",
        "docx_file_hash": docx["file_hash"],
        "footnote_limitation": "An absent footnotes key still becomes an empty list in csr_post_extraction.normalize_evidence.",
    }
    cardio = package_gate.assess_package([
        {"kind": "protocol", "name": "p.pdf", "result": _ns(_pdf(["Protocol Number: SYN-CARD-1001", "Investigational Product: SYN-CARD stent", "Indication: Coronary artery disease", "Primary endpoint: MACE at Week 52"]))},
        {"kind": "sap", "name": "s.pdf", "result": _ns(_pdf(["Statistical Analysis Plan", "Protocol Number: SYN-CARD-1001", "Primary endpoint: MACE at Week 52"]))},
    ])
    crossed = package_gate.assess_package([
        {"kind": "protocol", "name": "copd.pdf", "result": _ns(_pdf(["Protocol Number: SYN-COPD-4401", "Investigational Product: SYN-COPD inhaler", "Indication: COPD", "Primary endpoint: exacerbation rate at Week 52"]))},
        {"kind": "sap", "name": "dm.pdf", "result": _ns(_pdf(["Statistical Analysis Plan", "Protocol Number: SYN-DM-5502", "Investigational Product: SYN-DM tablet", "Indication: Type 2 diabetes", "Primary endpoint: HbA1c change at Week 24"]))},
    ])
    identity = {
        "status": "PASS" if cardio.package_status == package_gate.VALID and cardio.canonical.get("study_id") == "SYN-CARD-1001" and crossed.package_status == package_gate.INVALID else "FAIL",
        "cardiology": cardio.package_status,
        "cross_study": crossed.package_status,
        "document_match_is_not_table_identity": True,
    }
    missing = gate.evaluate_heading("12.3", "Serious Adverse Events", [], study_id="SYN-CARD-1001")
    headings = {
        "status": "PASS" if missing["decision"]["eligibility_status"] == gate.BLOCKED_MISSING and missing["decision"]["production_eligible"] is False and "zero event" not in (missing.get("draft_text") or "").lower() else "FAIL",
        "missing_sae_status": missing["decision"]["eligibility_status"],
        "production_eligible": missing["decision"]["production_eligible"],
    }
    packet = {"protocol": [], "sap": [], "tables": [{"evidence_id": "EV-TABLE", "text": "Rate 12.0%"}], "status": "READY_FOR_DRAFT"}
    invalid_client = _Client("not-json")
    unknown_client = _Client({"status": "CANDIDATE", "candidate_text": "p=0.01", "claims": [{"text": "p=0.01", "evidence_ids": ["EV-NOPE"]}]})
    checkpoint = REGRESSION / "shadow_checkpoint.json"
    if checkpoint.exists():
        checkpoint.unlink()
    sections = [
        {"heading_number": "8", "packet": packet, "evidence_ids": ["EV-TABLE"]},
        {"heading_number": "12.3", "packet": packet, "evidence_ids": ["EV-TABLE"]},
    ]
    first = shadow.run_batch(sections, _SequenceClient(), checkpoint, batch_size=2)
    second = shadow.run_batch(sections, _Client(TimeoutError("deadline")), checkpoint, batch_size=2)
    llm = {
        "status": "PASS" if first["sections"][0]["status"] == "CANDIDATE" and first["sections"][1]["status"] == "MODEL_TIMEOUT" and second["calls"] == 1 and second["sections"][0]["status"] == "CANDIDATE" and second["sections"][1]["status"] == "MODEL_TIMEOUT" and shadow.shadow_draft(packet, invalid_client)["status"] == "MODEL_INVALID" and "UNKNOWN_EVIDENCE_ID" in shadow.shadow_draft(packet, unknown_client)["validation"]["findings"] and first["production_csr_updated"] is False else "FAIL",
        "timeout_status": first["sections"][1]["status"],
        "resume_calls": second["calls"],
        "production_csr_updated": False,
        "model": "injected-shadow-client",
        "scope": "synthetic shadow client, not Gemma and not a hosted model",
    }
    local_failed = [name for name, report in (("matrix", {"status": "FAIL" if any(item["status"] == "FAIL" for item in matrix.values()) else "PASS"}), ("provenance", provenance), ("identity", identity), ("headings", headings), ("llm", llm)) if report["status"] == "FAIL"]

    suites = []
    stopped = False
    for script in (
        "tests_phase9_gate.py", "tests_phase10_table_integrity.py", "tests_phase11_provenance.py",
        "tests_phase12_provenance.py", "tests_phase13_identity_review.py", "tests_phase14_reviewer_adjudication.py",
        "tests_phase15_reviewer_authorization.py", "tests_phase16_oidc_validation.py", "tests_regression.py",
        "tests_export_bridge.py", "tests_csr_intelligence.py", "tests_master_prompt.py", "tests_csr_section_integrity.py",
    ):
        if stopped:
            suites.append({"command": f"python {script}", "status": "NOT_TESTED", "reason": "stopped after a protected-file change"})
            continue
        result = _run_one(script)
        suites.append(result)
        if not result["production_db_unchanged"] or result["status"] == "FAIL_PROTECTED_DB":
            stopped = True
    after = {path: _sha(ROOT / path) for path in protected}
    differences = [{"path": path, "before": before[path], "after": after[path]} for path in protected if before[path] != after[path]]
    historical = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))["hashes"].get("csr_evidence.sqlite")
    phase_status = "PARTIAL"
    if local_failed or differences or stopped or any(item.get("status") == "FAIL" for item in suites):
        phase_status = "FAIL"
    limitations = {
        "phase_status": phase_status,
        "full_pass": False,
        "oncology_csr": "REVIEW_REQUIRED",
        "ocr": ingest.ocr_engine_status(),
        "production_word_pdf_export": "NOT_TESTED",
        "browser_and_oidc": "BLOCKED",
        "gemma_extract_pdf": "NOT_CALLED",
        "historical_sqlite_hash": historical,
        "current_sqlite_hash": after.get("csr_evidence.sqlite"),
        "historical_sqlite_matches_phase17": after.get("csr_evidence.sqlite") == historical,
        "isolated_db_used": str(ISOLATED_DB),
        "isolated_db_differs_from_production_copy_start": _sha(ISOLATED_DB) != isolated_before,
        "footnotes": "Absent footnote keys still become an empty list during normalization.",
        "password_logging": "The password is not included in the ingestion result.",
    }
    _write("ingestion_compatibility_matrix.json", {"entries": matrix, "scope": "synthetic adapters; not production upload and not Gemma extraction"})
    _write("extraction_provenance_audit.json", provenance)
    _write("package_identity_audit.json", identity)
    _write("heading_evidence_selection_audit.json", headings)
    _write("table_integrity_audit.json", {"docx_rows": table["structured_content"]["table"]["rows"], "xlsx_rate": sheet["rows"][1][1], "formula": sheet["formulas"][0], "normalized_rows": normalized.get("original_table", {}).get("rows"), "status": provenance["status"]})
    _write("llm_shadow_evaluation.json", llm)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    (OUT / "PHASE20_REPORT.md").write_text(_report(phase_status, matrix, suites, differences, limitations), encoding="utf-8")
    assert not local_failed, local_failed
    assert not differences, differences
    assert not stopped


def _ns(payload: bytes):
    import types
    return types.SimpleNamespace(pdf_bytes=payload, pages=[], filename="synthetic.pdf")


class _SequenceClient:
    def __init__(self):
        self.calls = 0

    def draft_packet(self, packet):
        self.calls += 1
        if self.calls == 1:
            return {"status": "CANDIDATE", "candidate_text": "Rate 12.0%", "claims": [{"text": "Rate 12.0%", "evidence_ids": ["EV-TABLE"]}]}
        raise TimeoutError("deadline")


class _Client:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = 0

    def draft_packet(self, packet):
        self.calls += 1
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def _write(name: str, payload: dict) -> None:
    (OUT / name).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _report(phase_status: str, matrix: dict, suites: list, differences: list, limitations: dict) -> str:
    lines = [
        "# Phase 20 ingestion and validation",
        "",
        f"Phase status: {phase_status}.",
        "",
        "This is not a full pass. The oncology CSR remains REVIEW_REQUIRED. Gemma extraction and the production Word exporter were not called.",
        "",
        f"Protected file changes during this run: {len(differences)}.",
        f"Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.",
        "Browser and live OIDC: BLOCKED.",
        "",
        "Adapter results are synthetic. They are not production-upload acceptance.",
    ]
    for name, item in matrix.items():
        lines.append(f"- {name}: {item['status']} through {item['ingestion']}.")
    lines.append("")
    lines.append("Suites:")
    for suite in suites:
        lines.append(f"- `{suite.get('command')}` status {suite.get('status')}, exit {suite.get('exit_code')}, passed {suite.get('passed')}, failed {suite.get('failed')}, production database unchanged {suite.get('production_db_unchanged')}.")
    lines.extend([
        "",
        "OCR remains unavailable unless a local tesseract binary is installed. Unreadable pages are review-required and are not empty results.",
        "Formulas without a cached workbook value stay uncalculated.",
        "Shadow drafts use an injected client. They are not promoted.",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        test_phase20_compatibility()
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
    print("PASS test_phase20_compatibility")
    print("1 passed, 0 failed, 1 total")
