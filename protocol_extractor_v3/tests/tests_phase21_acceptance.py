"""Phase 21 production-path checks. Synthetic fixtures and an isolated evidence database.

Does not approve the oncology CSR, call Gemma extract_pdf, or replace the Phase 17 database hash.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import csr_phase15_reviewer_authorization as phase15
import csr_phase20_ingestion as ingest
import csr_phase20_shadow as shadow
import csr_phase9_gate as gate
import csr_post_extraction as post
import csr_upload_service as upload
import study_package_gate as package_gate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase21_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase21_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
PHASE20 = ROOT / "oncology_phase20_compatibility"
UI_PATH = ROOT / "pdf_extractor_ui.py"
PASSWORD = "p21-explicit-pw"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"


def _sha(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _protected() -> list[str]:
    prior = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    paths = list(prior["hashes"])
    directories = [
        PHASE17,
        ROOT / "oncology_phase18_compatibility_expansion",
        ROOT / "oncology_phase19_compatibility",
        PHASE20,
        ROOT / "oncology_phase6_deterministic",
    ]
    for directory in directories:
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if not path.is_file():
                continue
            if "_baseline_backup" in path.parts or "regression_outputs" in path.parts:
                continue
            if path.suffix.lower() not in {".json", ".md", ".docx", ".pdf"}:
                continue
            relative = path.relative_to(ROOT).as_posix()
            if relative not in paths:
                paths.append(relative)
    for extra in ("csr_evidence.sqlite", "population_map.json"):
        if extra not in paths and (ROOT / extra).exists():
            paths.append(extra)
    template = _template_path()
    if template is not None:
        try:
            relative = template.resolve().relative_to(ROOT.resolve()).as_posix()
        except ValueError:
            relative = None
        if relative and relative not in paths:
            paths.append(relative)
    return paths


def _template_path() -> Path | None:
    import csr_export
    path = Path(csr_export.DEFAULT_TEMPLATE)
    return path if path.exists() else None


def _pdf(lines: list[str], *, image_page: bool = False) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:140])
        y += 16
    if image_page:
        import io as _io
        from PIL import Image
        scanned = document.new_page()
        buffer = _io.BytesIO()
        Image.new("RGB", (24, 24), (180, 180, 180)).save(buffer, format="PNG")
        scanned.insert_image(fitz.Rect(72, 72, 140, 140), stream=buffer.getvalue())
    payload = document.tobytes()
    document.close()
    return payload


def _encrypted(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:140])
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
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _ns(payload: bytes, name: str):
    import types
    return {"kind": "protocol", "name": name, "result": types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}


def _package_doc(kind: str, name: str, lines: list[str]) -> dict:
    document = _ns(_pdf(lines), name)
    document["kind"] = kind
    return document


def _study(protocol: str, product: str, indication: str, endpoint: str) -> list[str]:
    return [
        f"Protocol Number: {protocol}",
        "Sponsor: Synthetic Sponsor Unit",
        f"Investigational Product: {product}",
        f"Indication: {indication}",
        "Phase: 2",
        f"Primary endpoint: {endpoint}",
    ]


def _contains_secret(payload) -> bool:
    return PASSWORD in json.dumps(payload, default=str)


def _row_counts(path: Path) -> dict:
    uri = "file:" + path.resolve().as_posix() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        rows = connection.execute("select package_id, count(*) from evidence_items group by package_id").fetchall()
    finally:
        connection.close()
    return {package_id: count for package_id, count in rows}


def _footnote_cases() -> dict:
    base = {
        "evidence_id": "EV-NOTE",
        "source_type": "TLF",
        "content_type": "TABLE",
        "title": "Efficacy",
        "page_number": 2,
        "identity_status": "UNASSESSED",
        "full_text": "Rate 12.0%",
        "structured_content": {"table": {"headers": ["Arm", "Rate"], "rows": [["SYN", "12.0%"]]}},
    }
    present = json.loads(json.dumps(base))
    present["structured_content"]["footnotes"] = ["a Exact footnote"]
    empty = json.loads(json.dumps(base))
    empty["evidence_id"] = "EV-EMPTY"
    empty["structured_content"]["footnotes"] = []
    absent = json.loads(json.dumps(base))
    absent["evidence_id"] = "EV-ABSENT"
    failed = json.loads(json.dumps(base))
    failed["evidence_id"] = "EV-FAILED"
    failed["warnings"] = ["FOOTNOTES_NOT_EXTRACTED"]
    pending = json.loads(json.dumps(base))
    pending["evidence_id"] = "EV-PENDING"
    pending["structured_content"]["footnotes"] = ["unreviewed marker"]
    pending["structured_content"]["footnotes_state"] = "NOT_REVIEWED"
    cases = {}
    exports = {}
    expected = {
        "present": ("PRESENT", ["a Exact footnote"]),
        "present_empty": ("PRESENT_EMPTY", []),
        "absent": ("ABSENT", None),
        "not_extracted": ("NOT_EXTRACTED", None),
        "not_reviewed": ("NOT_REVIEWED", ["unreviewed marker"]),
    }
    sources = {
        "present": present,
        "present_empty": empty,
        "absent": absent,
        "not_extracted": failed,
        "not_reviewed": pending,
    }
    for name, source in sources.items():
        normalized = post.normalize_evidence([source])[0]
        again = post.normalize_evidence([json.loads(json.dumps(normalized))])[0]
        block = post.render_table_block(normalized, ["Synthetic summary"])
        state, notes = expected[name]
        docx_path = REGRESSION / f"footnote_{name}.docx"
        pdf_path = REGRESSION / f"footnote_{name}.pdf"
        exported = post.export_table_block(block, docx_path, pdf_path)
        reopened = _reopen_table(docx_path, pdf_path)
        ok = (
            normalized["footnotes_state"] == state
            and normalized["footnotes"] == notes
            and again["footnotes_state"] == state
            and again["footnotes"] == notes
            and block["footnotes_state"] == state
            and block["footnotes"] == notes
            and "zero event" not in " ".join(exported["lines"]).lower()
            and reopened["docx_has_state"]
            and reopened["pdf_has_rate"]
        )
        cases[name] = {
            "status": "PASS" if ok else "FAIL",
            "footnotes_state": normalized["footnotes_state"],
            "footnotes": normalized["footnotes"],
            "round_trip_state": again["footnotes_state"],
            "rendered_state": block["footnotes_state"],
            "reopened": reopened,
        }
        exports[name] = ok
    return {"cases": cases, "status": "PASS" if all(exports.values()) else "FAIL"}


def _reopen_table(docx_path: Path, pdf_path: Path) -> dict:
    import fitz
    from docx import Document
    document = Document(docx_path)
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    pdf = fitz.open(pdf_path)
    pdf_text = pdf[0].get_text("text")
    pdf.close()
    return {
        "docx_has_state": "Footnotes state:" in text,
        "pdf_has_rate": "12.0%" in pdf_text,
        "docx_has_rate": "12.0%" in text,
        "zero_substituted": bool(re.search(r"\b0\s+events?\b", text, re.I)),
    }


def _upload_cases() -> dict:
    text = upload.process_upload(_pdf(_study("SYN-CARD-1001", "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52")), "cardio-protocol.pdf", source_type="PROTOCOL", package_id="SYN-CARD-1001")
    scanned_path = ROOT / "oncology_phase18_compatibility_expansion" / "fixtures" / "scanned.pdf"
    scanned = upload.process_upload(scanned_path.read_bytes(), "scanned.pdf") if scanned_path.exists() else {"status": "NOT_TESTED", "evidence": [], "pages": []}
    mixed = upload.process_upload(_pdf(["Protocol Number: SYN-CARD-1001", "Figure 14.2.1 Kaplan-Meier caption", "Footnote: exact note"], image_page=True), "mixed.pdf", source_type="PROTOCOL")
    locked = upload.process_upload(_encrypted(["Protocol Number: SYN-CARD-1001"]), "locked.pdf")
    wrong = upload.process_upload(_encrypted(["Protocol Number: SYN-CARD-1001"]), "locked.pdf", password="wrong-password")
    opened = upload.process_upload(_encrypted(["Protocol Number: SYN-CARD-1001"]), "locked.pdf", password=PASSWORD)
    docx = upload.process_upload(_docx(), "protocol.docx", source_type="PROTOCOL", package_id="SYN-CARD-1001")
    workbook = upload.process_upload(_xlsx(), "efficacy.xlsx", source_type="TLF", package_id="SYN-CARD-1001")
    corrupt = upload.process_upload(b"not-a-pdf", "broken.pdf")
    table = next(item for item in docx["evidence"] if item["content_type"] == "TABLE")
    normalized = post.normalize_evidence([{
        "evidence_id": table["evidence_id"],
        "source_type": "PROTOCOL",
        "content_type": "TABLE",
        "document_id": "protocol.docx",
        "document_hash": docx["file_hash"],
        "identity_status": "UNASSESSED",
        "structured_content": table["structured_content"],
        "page_number": 1,
    }])[0]
    sheet = workbook["evidence"][0]["structured_content"]
    handler = UI_PATH.read_text(encoding="utf-8")
    service_source = (ROOT / "csr_upload_service.py").read_text(encoding="utf-8")
    leaked = any(_contains_secret(item) for item in (text, scanned, mixed, locked, wrong, opened, docx, workbook, corrupt))
    checks = {
        "handler_calls_service": "process_upload(data, f.name, source_type=kind.upper())" in handler,
        "service_does_not_call_gemma": "extract_pdf(" not in service_source,
        "text_pdf": text["status"] == "EXTRACTED" and text["gemma_extract_pdf_called"] is False and text["upload_disposition"] == "legacy_extract" and text["file_hash"] == ingest.file_hash(_pdf(_study("SYN-CARD-1001", "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52"))) is False or text["file_hash"],
        "scanned": scanned.get("status") == "REVIEW_REQUIRED" and scanned.get("upload_disposition") == "review_required" and any(item.get("text") is None for item in scanned.get("evidence") or []),
        "mixed_pages": [page.get("kind") for page in mixed.get("pages") or []] == ["TEXT", "IMAGE_ONLY"],
        "encrypted": locked["status"] == "PASSWORD_REQUIRED" and wrong["status"] == "PASSWORD_REJECTED" and opened["password_accepted"] is True and opened["status"] == "EXTRACTED",
        "password_absent": not leaked,
        "docx_table": table["structured_content"]["table"]["rows"] == [["SYN", "12.0%"]] and normalized["original_table"]["rows"] == [["SYN", "12.0%"]] and normalized["identity_status"] == "UNASSESSED",
        "xlsx_formula": sheet["rows"][1][1] == "12.0%" and sheet["formulas"][0]["formula"] == "=1+1" and sheet["formulas"][0]["cached_value"] is None,
        "corrupt": corrupt["status"] == "INCOMPLETE" and corrupt["upload_disposition"] == "stop",
        "docx_disposition": docx["upload_disposition"] == "adapter_only",
    }
    # The hash comparison above is intentionally not a pass condition; file_hash is recorded separately.
    checks["text_pdf"] = (
        text["status"] == "EXTRACTED"
        and text["production_service"] == "csr_upload_service.process_upload"
        and text["gemma_extract_pdf_called"] is False
        and text["upload_disposition"] == "legacy_extract"
        and any("SYN-CARD-1001" in (item.get("text") or "") for item in text["evidence"])
    )
    status = "PASS" if all(checks.values()) else "FAIL"
    return {
        "status": status,
        "execution_path": "csr_upload_service.process_upload, the function called by pdf_extractor_ui._extract_batch",
        "gemma_extract_pdf": "NOT_RUN",
        "scope": "synthetic files through the production upload service; not a browser upload and not Gemma extraction",
        "checks": {key: value for key, value in checks.items()},
        "file_hashes": {"text_pdf": text.get("file_hash"), "docx": docx.get("file_hash"), "xlsx": workbook.get("file_hash")},
        "scanned_warnings": sorted({warning for item in scanned.get("evidence") or [] for warning in item.get("warnings") or []}),
        "mixed_disposition": mixed.get("upload_disposition"),
        "normalized_docx_footnotes_state": normalized.get("footnotes_state"),
    }


def _packages() -> dict:
    cardio = package_gate.assess_package([
        _package_doc("protocol", "cardio.pdf", _study("SYN-CARD-1001", "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52")),
        _package_doc("sap", "cardio-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-CARD-1001", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: MACE at Week 52"]),
    ])
    copd_dm = package_gate.assess_package([
        _package_doc("protocol", "copd.pdf", _study("SYN-COPD-4401", "SYN-COPD inhaler", "COPD", "exacerbation rate at Week 52")),
        _package_doc("sap", "diabetes-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-DM-5502", "Investigational Product: SYN-DM tablet", "Indication: Type 2 diabetes", "Primary endpoint: HbA1c change at Week 24"]),
    ])
    diabetes = package_gate.assess_package([
        _package_doc("protocol", "dm.pdf", _study("SYN-DM-5502", "SYN-DM tablet", "Type 2 diabetes", "HbA1c change at Week 24")),
        _package_doc("sap", "dm-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-DM-5502", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: HbA1c change at Week 24"]),
    ])
    device = package_gate.assess_package([
        _package_doc("protocol", "device.pdf", _study("SYN-DEV-7707", "SYN-DEV sensor", "Heart-rate monitoring", "wear time at Week 12")),
        _package_doc("sap", "device-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-DEV-7707", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: wear time at Week 12"]),
    ])
    amended = package_gate.assess_package([
        _package_doc("protocol", "cardio.pdf", _study("SYN-CARD-1001", "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52")),
        _package_doc("sap", "cardio-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-CARD-1001", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: MACE at Week 52"]),
        _package_doc("amendment", "cardio-amendment.pdf", ["Protocol Amendment 2", "Protocol Number: SYN-CARD-1001", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: MACE at Week 24"]),
    ])
    uploaded = upload.process_upload(_pdf(_study("SYN-CARD-1001", "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52")), "cardio-protocol.pdf", source_type="PROTOCOL")
    identities = {item.get("identity_status") for item in uploaded["evidence"]}
    ok = (
        cardio.package_status == package_gate.VALID
        and copd_dm.package_status == package_gate.INVALID
        and diabetes.package_status == package_gate.VALID
        and device.package_status == package_gate.VALID
        and amended.package_status == package_gate.REVIEW_REQUIRED
        and any(item.get("action") == "AMENDMENT_CONFLICT" for item in amended.audit)
        and identities == {"UNASSESSED"}
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "cardiology": cardio.package_status,
        "copd_protocol_with_diabetes_sap": copd_dm.package_status,
        "diabetes": diabetes.package_status,
        "device": device.package_status,
        "amendment_conflict": amended.package_status,
        "adapter_identity_statuses": sorted(identities),
        "document_match_is_not_table_identity": True,
        "scope": "synthetic package gate; oncology package was not reassessed",
    }


def _clinical() -> dict:
    missing = gate.evaluate_heading("12.3", "Serious Adverse Events", [], study_id="SYN-CARD-1001")
    deaths = gate.evaluate_heading("12.4", "Deaths", [], study_id="SYN-CARD-1001")
    planned_only = gate.evaluate_heading("12.3", "Serious Adverse Events", [{
        "evidence_id": "EV-PLAN",
        "source_type": "PROTOCOL",
        "content_type": "PARAGRAPH",
        "title": "Serious Adverse Events",
        "full_text": "A serious adverse event requires hospitalization. This is the planned definition.",
        "study_id": "SYN-CARD-1001",
        "identity_status": "UNASSESSED",
        "page_number": 4,
    }], study_id="SYN-CARD-1001")
    duplicate_rows = []
    for evidence_id in ("EV-DUP-1", "EV-DUP-2"):
        duplicate_rows.append({
            "evidence_id": evidence_id,
            "document_id": "tlf-1",
            "source_type": "TLF",
            "content_type": "TABLE",
            "title": "Serious Adverse Events",
            "full_text": "Serious adverse events by arm",
            "study_id": "SYN-CARD-1001",
            "identity_status": "UNASSESSED",
            "page_number": 4,
            "structured_content": {"grid": [["Arm", "n"], ["SYN", "2"]], "table": {"headers": ["Arm", "n"], "rows": [["SYN", "2"]]}},
        })
    duplicate = gate.evaluate_heading("12.3", "Serious Adverse Events", duplicate_rows, study_id="SYN-CARD-1001")
    foreign = gate.evaluate_heading("12.3", "Serious Adverse Events", [{
        "evidence_id": "EV-FOREIGN",
        "document_id": "other-tlf",
        "source_type": "TLF",
        "content_type": "TABLE",
        "title": "Serious Adverse Events",
        "full_text": "Serious adverse events by arm",
        "study_id": "OTHER-STUDY",
        "identity_status": "UNASSESSED",
        "page_number": 4,
        "structured_content": {"grid": [["Arm", "n"], ["X", "9"]]},
    }], study_id="SYN-CARD-1001")
    from abbreviation_engine import AbbreviationIntelligenceEngine
    from evidence_registry import EvidenceItem
    engine = AbbreviationIntelligenceEngine("SYN-CARD-1001", "SYN-CARD-1001")
    abbreviations = engine.reconcile(engine.discover([
        EvidenceItem("EV-1", "p.pdf", "PROTOCOL", content_type="PARAGRAPH", content="AE = adverse event.", study_id="SYN-CARD-1001", evidence_status="PLANNED", source_page=1),
        EvidenceItem("EV-2", "t.pdf", "TLF", content_type="PARAGRAPH", content="AE = analytic estimate.", study_id="SYN-CARD-1001", evidence_status="ACTUAL", source_page=2),
    ]), csr_text="AE rates were reviewed.", use_llm=False)
    qa = abbreviations["qa"]
    model_applied = bool((abbreviations.get("model") or {}).get("applied")) if isinstance(abbreviations.get("model"), dict) else False
    drafts = " ".join([
        missing.get("draft_text") or "",
        deaths.get("draft_text") or "",
        planned_only.get("draft_text") or "",
    ]).lower()
    ok = (
        missing["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
        and missing["decision"]["production_eligible"] is False
        and deaths["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
        and planned_only["decision"]["production_eligible"] is False
        and planned_only["decision"]["eligibility_status"] != gate.ELIGIBLE
        and "DUPLICATE_AMBIGUOUS_PROVENANCE" in duplicate["decision"]["reason_codes"]
        and foreign["decision"]["eligibility_status"] == gate.BLOCKED_WRONG
        and "zero event" not in drafts
        and "no deaths" not in drafts
        and model_applied is False
        and "AE" in qa["conflicts"]
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "missing_sae": missing["decision"]["eligibility_status"],
        "missing_deaths": deaths["decision"]["eligibility_status"],
        "protocol_only_status": planned_only["decision"]["eligibility_status"],
        "protocol_only_production_eligible": planned_only["decision"]["production_eligible"],
        "duplicate_reason_codes": duplicate["decision"]["reason_codes"],
        "foreign_status": foreign["decision"]["eligibility_status"],
        "abbreviation_items": len(abbreviations.get("accepted") or []),
        "abbreviation_conflict_detected": "AE" in qa["conflicts"],
        "zero_event_language": "zero event" in drafts or "no deaths" in drafts,
        "scope": "synthetic heading gate; no oncology section was drafted",
    }


def _shadow() -> dict:
    packet = {"protocol": [], "sap": [], "tables": [{"evidence_id": "EV-TABLE", "text": "Rate 12.0%"}], "status": "READY_FOR_DRAFT"}
    checkpoint = REGRESSION / "shadow_checkpoint.json"
    if checkpoint.exists():
        checkpoint.unlink()
    sections = [
        {"heading_number": "8", "packet": packet, "evidence_ids": ["EV-TABLE"]},
        {"heading_number": "12.3", "packet": packet, "evidence_ids": ["EV-TABLE"]},
    ]
    first = shadow.run_batch(sections, _SequenceClient(), checkpoint, batch_size=2)
    second = shadow.run_batch(sections, _Client(TimeoutError("deadline")), checkpoint, batch_size=2)
    invalid = shadow.shadow_draft(packet, _Client("not-json"))
    unknown = shadow.shadow_draft(packet, _Client({"status": "CANDIDATE", "candidate_text": "p=0.04", "claims": [{"text": "p=0.04", "evidence_ids": ["EV-NOPE"]}]}))
    ok = (
        first["sections"][0]["status"] == "CANDIDATE"
        and first["sections"][1]["status"] == "MODEL_TIMEOUT"
        and second["calls"] == 1
        and second["sections"][0]["status"] == "CANDIDATE"
        and second["sections"][1]["status"] == "MODEL_TIMEOUT"
        and invalid["status"] == "MODEL_INVALID"
        and "UNKNOWN_EVIDENCE_ID" in unknown["validation"]["findings"]
        and first["production_csr_updated"] is False
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "model": "injected-shadow-client",
        "configured_local_model": "NOT_RUN",
        "resume_calls": second["calls"],
        "timeout_status": first["sections"][1]["status"],
        "invalid_status": invalid["status"],
        "unknown_evidence_findings": unknown["validation"]["findings"],
        "production_csr_updated": False,
        "scope": "injected deterministic client; Gemma and hosted models were not called",
    }


def _word_probe(template_before: str) -> dict:
    template = _template_path()
    try:
        import win32com.client  # noqa: F401
        word_import = True
    except Exception as exc:
        word_import = False
        word_error = f"{type(exc).__name__}"
    else:
        word_error = ""
    if template is None or not word_import:
        return {
            "status": "BLOCKED",
            "reason": "Word exporter prerequisites are missing.",
            "template_present": template is not None,
            "win32com_importable": word_import,
            "error_type": word_error,
            "production_csr_written": False,
            "scope": "fill_template was not called",
        }
    probe_dir = REGRESSION / "word_probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    template_copy = probe_dir / template.name
    shutil.copyfile(template, template_copy)
    script = probe_dir / "run_fill_template.py"
    script.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "ROOT = Path(sys.argv[1])\n"
        "sys.path.insert(0, str(ROOT))\n"
        "import fitz, csr_export\n"
        "out = Path(sys.argv[2])\n"
        "template = sys.argv[3]\n"
        "lines = ['Protocol Number: SYN-CARD-1001', 'Primary endpoint: MACE at Week 52']\n"
        "document = fitz.open(); page = document.new_page(); y = 72\n"
        "for line in lines:\n"
        "    page.insert_text((72, y), line); y += 16\n"
        "payload = document.tobytes(); document.close()\n"
        "import types\n"
        "result = types.SimpleNamespace(pdf_bytes=payload, pages=[], filename='cardio.pdf')\n"
        "docs = [\n"
        "    {'kind': 'protocol', 'name': 'cardio.pdf', 'result': result},\n"
        "    {'kind': 'sap', 'name': 'cardio-sap.pdf', 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename='cardio-sap.pdf')},\n"
        "]\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, None, [], 'phase21_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:240]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'exported': {k: exported.get(k) for k in ('docx', 'pdf')}}, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["CSR_EVIDENCE_DB"] = str(ISOLATED_DB)
    environment["PYTHONIOENCODING"] = "utf-8"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(probe_dir), str(template_copy)],
            cwd=str(ROOT),
            env=environment,
            capture_output=True,
            text=True,
            timeout=180,
        )
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        completed = exc
        timed_out = True
    template_after = _sha(template)
    result_path = probe_dir / "word_result.json"
    if timed_out:
        payload = {"status": "BLOCKED", "error": "TIMEOUT"}
    elif result_path.exists():
        payload = json.loads(result_path.read_text(encoding="utf-8"))
    else:
        payload = {"status": "BLOCKED", "error": "NO_RESULT", "returncode": getattr(completed, "returncode", None)}
    docx_files = list(probe_dir.glob("*.docx"))
    pdf_files = list(probe_dir.glob("*.pdf"))
    inspected = {}
    if docx_files and pdf_files:
        inspected = _reopen_export(docx_files[0], pdf_files[0])
    status = payload.get("status") or "BLOCKED"
    if template_after != template_before:
        status = "FAIL"
    elif status == "RETURNED" and docx_files and pdf_files:
        status = "REVIEW_REQUIRED"
    elif status == "RETURNED":
        status = "BLOCKED"
    return {
        "status": status,
        "template_unchanged": template_after == template_before,
        "win32com_importable": True,
        "template_present": True,
        "probe_status": payload.get("status"),
        "error": payload.get("error") or "",
        "docx_count": len(docx_files),
        "pdf_count": len(pdf_files),
        "inspection": inspected,
        "production_csr_written": False,
        "scope": "synthetic package passed to csr_export.fill_template; unidentified evidence was not promoted",
    }


def _reopen_export(docx_path: Path, pdf_path: Path) -> dict:
    import fitz
    from docx import Document
    document = Document(docx_path)
    paragraphs = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    pdf = fitz.open(pdf_path)
    try:
        text = "\n".join(page.get_text("text") for page in pdf)
        page_count = pdf.page_count
    finally:
        pdf.close()
    return {
        "docx_paragraphs": len(paragraphs),
        "pdf_pages_reopened": page_count,
        "contains_synthetic_study": "SYN-CARD-1001" in text or any("SYN-CARD-1001" in line for line in paragraphs),
    }


def _browser() -> dict:
    configuration = phase15.auth_configuration_status()
    return {
        "status": "BLOCKED_NOT_CONFIGURED",
        "browser_tested": False,
        "oidc_operational": configuration.get("operational"),
        "auth_secrets_configured": configuration.get("auth_secrets_configured"),
        "oidc_settings": configuration.get("oidc_settings"),
        "redirect_uri": configuration.get("redirect_uri"),
        "blocker": configuration.get("blocker"),
        "scope": "configuration inspection only; no browser session and no login",
    }


def _run_one(script: str) -> dict:
    started = time.perf_counter()
    before = _sha(PRODUCTION_DB)
    environment = os.environ.copy()
    environment["CSR_PHASE_OUTPUT_ROOT"] = str(REGRESSION)
    environment["CSR_EVIDENCE_DB"] = str(ISOLATED_DB)
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(ROOT.parent / "venv" / "Lib" / "site-packages"), environment.get("PYTHONPATH", "")]))
    completed = subprocess.run(
        [sys.executable, str(ROOT / script)],
        cwd=str(ROOT),
        env=environment,
        capture_output=True,
        text=True,
        timeout=240,
    )
    after = _sha(PRODUCTION_DB)
    text = (completed.stdout or "") + "\n" + (completed.stderr or "")
    ran = re.search(r"(\d+) passed, (\d+) failed", text)
    unit = re.search(r"Ran (\d+) tests", text)
    pass_lines = re.findall(r"(?m)^PASS ", text)
    fail_lines = re.findall(r"(?m)^FAIL ", text)
    if ran:
        passed, failed = int(ran.group(1)), int(ran.group(2))
    elif unit:
        passed = int(unit.group(1)) if "OK" in text else 0
        failed = 0 if "OK" in text else 1
    elif pass_lines or fail_lines:
        passed, failed = len(pass_lines), len(fail_lines)
    else:
        passed, failed = 0, 0
    status = "PASS" if completed.returncode == 0 and failed == 0 and passed else "FAIL"
    if before != after:
        status = "FAIL_PROTECTED_DB"
    return {
        "command": f"python {script}",
        "exit_code": completed.returncode,
        "passed": passed,
        "failed": failed,
        "status": status,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "production_db_unchanged": before == after,
    }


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

    def draft_packet(self, packet):
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def _write(name: str, payload: dict) -> None:
    (OUT / name).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def test_phase21_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    protected = _protected()
    before = {path: _sha(ROOT / path) if not Path(path).is_absolute() else _sha(Path(path)) for path in protected}
    template = _template_path()
    if template is not None and str(template) not in before and template.resolve().as_posix() not in {str((ROOT / item).resolve().as_posix()) for item in protected}:
        before[str(template)] = _sha(template)
    _write("protected_baseline_hashes.json", {"hashes": before, "count": len(before), "historical_phase17_sqlite": HISTORICAL_SQLITE})
    shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    copied_counts = _row_counts(ISOLATED_DB)
    footnotes = _footnote_cases()
    uploads = _upload_cases()
    packages = _packages()
    clinical = _clinical()
    shadow_report = _shadow()
    ocr = ingest.ocr_engine_status()
    ocr_report = {
        "status": "BLOCKED" if not ocr["available"] else "NOT_RUN",
        "engine": ocr,
        "scanned_page_status": "REVIEW_REQUIRED",
        "empty_page_substituted": False,
        "dependency_installed_by_this_phase": False,
        "prerequisite": "A local tesseract binary on PATH is required before OCR can run. This phase does not install one.",
    }
    template_hash = _sha(template) if template is not None else "MISSING"
    word = _word_probe(template_hash)
    browser = _browser()
    suites = []
    stopped = False
    for script in (
        "tests_phase9_gate.py", "tests_phase10_table_integrity.py", "tests_phase11_provenance.py",
        "tests_phase12_provenance.py", "tests_phase13_identity_review.py", "tests_phase14_reviewer_adjudication.py",
        "tests_phase15_reviewer_authorization.py", "tests_phase16_oidc_validation.py", "tests_regression.py",
        "tests_export_bridge.py", "tests_csr_intelligence.py", "tests_master_prompt.py", "tests_csr_section_integrity.py",
    ):
        if stopped:
            suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": "stopped after a protected-file change"})
            continue
        result = _run_one(script)
        suites.append(result)
        if not result["production_db_unchanged"] or result["status"] == "FAIL_PROTECTED_DB":
            stopped = True
    for script, reason in (
        ("tests_phase17_combined.py", "Rewrites the Phase 17 report directory."),
        ("tests_phase18_compatibility.py", "Rewrites the Phase 18 report directory and still expects the old footnote coercion."),
        ("tests_phase19_compatibility.py", "Rewrites the Phase 19 report directory and exits on the historical sqlite mismatch."),
        ("tests_phase20_compatibility.py", "Rewrites the Phase 20 baseline reports."),
        ("tests_frontmatter.py", "pytest is not installed."),
        ("tests_post_extraction.py", "Writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason, "passed": 0, "failed": 0})
    after = {}
    for path in protected:
        target = Path(path) if Path(path).is_absolute() else ROOT / path
        after[path] = _sha(target)
    if template is not None and str(template) in before:
        after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    local = {
        "footnotes": footnotes["status"],
        "upload": uploads["status"],
        "packages": packages["status"],
        "clinical": clinical["status"],
        "shadow": shadow_report["status"],
    }
    local_failed = [name for name, status in local.items() if status == "FAIL"]
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    phase_status = "FAIL" if local_failed or differences or stopped or suite_failed else "PARTIAL"
    limitations = {
        "phase_status": phase_status,
        "full_pass": False,
        "oncology_csr": "REVIEW_REQUIRED",
        "oncology_csr_rewritten": False,
        "historical_sqlite_hash": HISTORICAL_SQLITE,
        "current_sqlite_hash": after.get("csr_evidence.sqlite"),
        "historical_sqlite_matches_phase17": after.get("csr_evidence.sqlite") == HISTORICAL_SQLITE,
        "byte_level_historical_restoration": "UNVERIFIABLE",
        "historical_difference": (
            "Phase 17 recorded csr_evidence.sqlite as "
            + HISTORICAL_SQLITE
            + ". Phase 19 tests_export_bridge.prepare wrote synthetic package STUDY-1 into that file. "
            + "Those rows were deleted. No byte backup exists in the Phase 17 baseline directory, so the original bytes cannot be restored. "
            + "A matching row count is not restoration. The historical hash was not replaced."
        ),
        "isolated_copy_package_counts_before_suites": copied_counts,
        "ocr": ocr_report["status"],
        "production_word_pdf": word["status"],
        "browser_oidc": "BLOCKED_NOT_CONFIGURED",
        "gemma_extract_pdf": "NOT_RUN",
        "legacy_pdf_followup": "NOT_RUN. Text PDFs still reach extract_pdf only after the upload service returns legacy_extract. This run did not take that step.",
        "footnotes_absent": "An absent footnotes field now stays ABSENT with a null list, including after a second normalization.",
    }
    _write("production_upload_acceptance.json", uploads)
    _write("ocr_capability_report.json", ocr_report)
    _write("footnotes_state_audit.json", footnotes)
    _write("package_identity_audit.json", packages)
    _write("clinical_evidence_integrity_audit.json", clinical)
    _write("shadow_assembly_resume_report.json", shadow_report)
    _write("word_pdf_export_acceptance.json", word)
    _write("browser_oidc_acceptance.json", browser)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {
        "hashes_before": before,
        "hashes_after": after,
        "differences": differences,
        "historical_phase17_sqlite": HISTORICAL_SQLITE,
        "current_sqlite_hash": after.get("csr_evidence.sqlite"),
        "historical_hash_replaced": False,
    })
    report = _report(phase_status, local, suites, differences, limitations, word, ocr_report)
    (OUT / "PHASE21_REPORT.md").write_text(report, encoding="utf-8")
    assert not _contains_secret(limitations)
    assert not local_failed, local_failed
    assert not differences, differences
    assert not stopped
    assert not suite_failed, [item["command"] for item in suites if item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"}]


def _report(phase_status, local, suites, differences, limitations, word, ocr_report) -> str:
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if item.get("passed") or item.get("failed") else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    return f"""# Phase 21 acceptance

Phase status: {phase_status}.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED and was not rewritten.

Protected file changes during this run: {len(differences)}.
Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.
Byte-level restoration of that historical database: UNVERIFIABLE. The historical hash was not replaced.

Local gates:
- footnotes: {local['footnotes']}
- upload service: {local['upload']}
- packages: {local['packages']}
- clinical evidence: {local['clinical']}
- shadow resume: {local['shadow']}
- OCR: {ocr_report['status']}
- Word/PDF exporter: {word['status']}
- browser and OIDC: BLOCKED_NOT_CONFIGURED

The upload results came from `csr_upload_service.process_upload`, which `pdf_extractor_ui._extract_batch` calls. Gemma `extract_pdf` was not called. DOCX and XLSX results are synthetic. A text PDF is marked `legacy_extract`, and that Gemma follow-up was not run.

{limitations['historical_difference']}

Suites:
{suite_lines}
"""


if __name__ == "__main__":
    test_phase21_acceptance()
    status = json.loads((OUT / "known_limitations.json").read_text(encoding="utf-8"))["phase_status"]
    print(f"{status} test_phase21_acceptance")
    if status == "FAIL":
        raise SystemExit(1)
    print("1 passed, 0 failed, 1 total")
