"""Phase 18 document-compatibility fixtures. Synthetic data only.

Prior-phase suites are redirected with CSR_PHASE_OUTPUT_ROOT. Protected Phase 6-17
files are hashed before and after and are not rewritten by this file.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import types
import zipfile
from pathlib import Path

import csr_figures
import csr_phase14_reviewer_adjudication as phase14
import csr_phase15_reviewer_authorization as phase15
import csr_phase16_oidc_validation as phase16
import csr_phase9_gate as gate
import csr_post_extraction as post
import study_package_gate as package_gate
from pip_bridge import ensure_pdf

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase18_compatibility_expansion"
FIXTURES = OUT / "fixtures"
REGRESSION = OUT / "regression_outputs"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
USER_PASSWORD = "phase18-user"
OWNER_PASSWORD = "phase18-owner"

DERM_PROTOCOL = (
    "Protocol Number: SYN-DERM-2204\n"
    "Sponsor: Synthetic Dermatology Unit\n"
    "Investigational Product: SYN-DERM cream\n"
    "Indication: Atopic dermatitis\n"
    "Phase: 2\n"
    "Primary endpoint: IGA success at Week 16\n"
    "Visits: Week 0, Week 4, Week 16"
)
DERM_SAP = (
    "Statistical Analysis Plan\n"
    "Protocol Number: SYN-DERM-2204\n"
    "Sponsor: Synthetic Dermatology Unit\n"
    "Analysis population: ITT\n"
    "Primary endpoint: IGA success at Week 16"
)
DERM_AMENDMENT = (
    "Protocol Amendment 2\n"
    "Protocol Number: SYN-DERM-2204\n"
    "Sponsor: Synthetic Dermatology Unit\n"
    "Primary endpoint: IGA success at Week 24"
)
DERM_AMENDMENT_SAME = (
    "Protocol Amendment 1\n"
    "Protocol Number: SYN-DERM-2204\n"
    "Primary endpoint: IGA success at Week 16"
)
RESP_PROTOCOL = (
    "Protocol Number: SYN-RESP-3308\n"
    "Sponsor: Synthetic Respiratory Unit\n"
    "Investigational Product: SYN-RESP inhaler\n"
    "Indication: Asthma\n"
    "Phase: 3\n"
    "Primary endpoint: FEV1 change at Week 24\n"
    "Visits: Week 0, Week 12, Week 24"
)
RESP_SAP = (
    "Statistical Analysis Plan\n"
    "Protocol Number: SYN-RESP-3308\n"
    "Sponsor: Synthetic Respiratory Unit\n"
    "Analysis population: ITT\n"
    "Primary endpoint: FEV1 change at Week 24"
)
LISTING_HEADERS = ["Subject", "Visit", "Value", "Unit"]
LISTING_PAGE1 = ["SYN-001", "Week 4", "3.2", "percent"]
LISTING_PAGE2 = ["SYN-002", "Week 16", "1.1", "percent"]
LISTING_NOTE = "a Values are observed."


def _sha(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pdf(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:110])
        y += 16
    payload = document.tobytes()
    document.close()
    return payload


def _multipage(page_lines: list[list[str]]) -> bytes:
    import fitz
    document = fitz.open()
    for lines in page_lines:
        page = document.new_page()
        y = 72
        for line in lines:
            page.insert_text((72, y), line[:110])
            y += 16
    payload = document.tobytes()
    document.close()
    return payload


def _png(label: str) -> bytes:
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (240, 160), "white")
    ImageDraw.Draw(image).text((16, 70), label, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _image_pdf(label: str) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=_png(label))
    payload = document.tobytes()
    document.close()
    return payload


def _mixed_pdf(lines: list[str], label: str) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:110])
        y += 16
    scanned = document.new_page()
    scanned.insert_image(scanned.rect, stream=_png(label))
    payload = document.tobytes()
    document.close()
    return payload


def _encrypted_pdf(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:110])
        y += 16
    payload = document.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        user_pw=USER_PASSWORD,
        owner_pw=OWNER_PASSWORD,
    )
    document.close()
    return payload


def _figure_pdf() -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Figure 14.2.1 Kaplan-Meier of SYN-RESP FEV1")
    page.insert_image(fitz.Rect(72, 120, 360, 320), stream=_png("chart-without-values"))
    payload = document.tobytes()
    document.close()
    return payload


def _docx(paragraph: str) -> bytes:
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def _xlsx() -> bytes:
    import openpyxl
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Listing"
    for column, header in enumerate(LISTING_HEADERS, start=1):
        sheet.cell(1, column, header)
    for column, value in enumerate(LISTING_PAGE1, start=1):
        sheet.cell(2, column, value)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _doc(kind: str, name: str, payload: bytes) -> dict:
    return {
        "kind": kind,
        "name": name,
        "result": types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name),
    }


def _actions(assessment) -> list[str]:
    return [item.get("action") for item in assessment.audit if item.get("action")]


def _listing_row(note: str | None):
    table = {"headers": LISTING_HEADERS, "rows": [LISTING_PAGE1, LISTING_PAGE2]}
    structured = {"kind": "table", "table": table}
    if note is not None:
        structured["footnotes"] = [note]
    return {
        "evidence_id": "EV-SYN-LIST",
        "source_type": "TLF",
        "content_type": "TABLE",
        "title": "Listing 16.2.7 Subject data",
        "page_number": 1,
        "page_range": "1-2",
        "document_name": "syn-derm-listing.pdf",
        "document_hash": "synthetic-listing",
        "original_heading": "Listing 16.2.7",
        "identity_status": "UNASSESSED",
        "full_text": "Listing 16.2.7 SYN-DERM-2204",
        "structured_content": structured,
    }


def _protected_paths() -> list[str]:
    prior = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    paths = list(prior["hashes"])
    for path in PHASE17.iterdir():
        if path.is_file() and path.suffix in {".json", ".md"}:
            relative = path.relative_to(ROOT).as_posix()
            if relative not in paths:
                paths.append(relative)
    return paths


def _hash_map(paths: list[str]) -> dict:
    return {relative: _sha(ROOT / relative) for relative in paths}


def _run(script: str) -> dict:
    started = time.perf_counter()
    environment = os.environ.copy()
    environment["CSR_PHASE_OUTPUT_ROOT"] = str(REGRESSION)
    environment["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, str(ROOT / script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    text = completed.stdout + "\n" + completed.stderr
    match = re.search(r"(\d+) passed, (\d+) failed(?:, (\d+) skipped)?", text)
    passed = int(match.group(1)) if match else None
    failed = int(match.group(2)) if match else None
    skipped = int(match.group(3)) if match and match.group(3) else 0
    if match is None and completed.returncode == 0:
        count = len(re.findall(r"^PASS ", text, re.M))
        if count:
            passed, failed = count, 0
    (REGRESSION / f"{script}.log").write_text(text, encoding="utf-8")
    return {
        "command": f"python {script}",
        "output_root": str(REGRESSION),
        "exit_code": completed.returncode,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "status": "PASSED" if completed.returncode == 0 else "FAILED",
        "log": str(REGRESSION / f"{script}.log"),
    }


def test_phase18_compatibility_expansion():
    OUT.mkdir(parents=True, exist_ok=True)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    protected = _protected_paths()
    before = _hash_map(protected)

    scanned = _image_pdf("SYN-SCAN-1001")
    mixed = _mixed_pdf(DERM_PROTOCOL.splitlines(), "SYN-SCAN-PAGE2")
    listing_pdf = _multipage([
        ["Listing 16.2.7 SYN-DERM-2204", "Subject Visit Value Unit", "SYN-001 Week 4 3.2 percent", LISTING_NOTE],
        ["Listing 16.2.7 SYN-DERM-2204 continued", "Subject Visit Value Unit", "SYN-002 Week 16 1.1 percent"],
    ])
    figure = _figure_pdf()
    encrypted = _encrypted_pdf(DERM_PROTOCOL.splitlines())
    docx_payload = _docx("Protocol Number: SYN-DERM-2204")
    xlsx_payload = _xlsx()
    files = {
        "scanned.pdf": scanned,
        "mixed.pdf": mixed,
        "listing.pdf": listing_pdf,
        "figure.pdf": figure,
        "encrypted.pdf": encrypted,
        "protocol.docx": docx_payload,
        "listing.xlsx": xlsx_payload,
        "malformed.pdf": b"not-a-pdf",
    }
    for name, payload in files.items():
        (FIXTURES / name).write_bytes(payload)

    scanned_surface = package_gate.page_surface(_doc("protocol", "scanned.pdf", scanned)["result"])
    scanned_package = package_gate.assess_package([
        _doc("protocol", "scanned.pdf", scanned),
        _doc("sap", "derm-sap.pdf", _pdf(DERM_SAP.splitlines())),
    ])
    scanned_report = {
        "status": "PASSED",
        "support": "partially_supported",
        "fixture": "fixtures/scanned.pdf",
        "expected": "image-only page reported and SYN-SCAN-1001 not read from the image",
        "page_kinds": [page["kind"] for page in scanned_surface["pages"]],
        "text_characters": sum(page["text_characters"] for page in scanned_surface["pages"]),
        "actions": _actions(scanned_package),
        "package_status": scanned_package.package_status,
        "ocr_invoked": False,
        "limitation": "The image text was not extracted. OCR was not run.",
    }
    scanned_report["passed"] = (
        scanned_report["page_kinds"] == ["IMAGE_ONLY"]
        and scanned_report["text_characters"] == 0
        and "IMAGE_ONLY_TEXT_LAYER_ABSENT" in scanned_report["actions"]
        and scanned_package.canonical.get("study_id") != "SYN-SCAN-1001"
        and scanned_package.can_generate()[0] is False
    )
    if not scanned_report["passed"]:
        scanned_report["status"] = "FAILED"

    mixed_package = package_gate.assess_package([
        _doc("protocol", "mixed.pdf", mixed),
        _doc("sap", "derm-sap.pdf", _pdf(DERM_SAP.splitlines())),
    ])
    mixed_text = package_gate._result_text(_doc("protocol", "mixed.pdf", mixed)["result"])
    mixed_report = {
        "status": "PASSED",
        "support": "partially_supported",
        "fixture": "fixtures/mixed.pdf",
        "expected": "page 1 text retained, page 2 reported as image-only",
        "study_id": mixed_package.canonical.get("study_id"),
        "actions": _actions(mixed_package),
        "package_status": mixed_package.package_status,
        "page1_text_contains_study_id": "SYN-DERM-2204" in mixed_text,
        "ocr_invoked": False,
    }
    mixed_report["passed"] = (
        mixed_report["study_id"] == "SYN-DERM-2204"
        and mixed_report["page1_text_contains_study_id"]
        and "MIXED_TEXT_AND_SCANNED_PAGES" in mixed_report["actions"]
        and mixed_package.package_status == package_gate.VALID
    )
    if not mixed_report["passed"]:
        mixed_report["status"] = "FAILED"

    docx_error = ""
    try:
        ensure_pdf(docx_payload, "protocol.docx")
        docx_accepted = True
    except ValueError as exc:
        docx_accepted = False
        docx_error = str(exc)
    xlsx_error = ""
    try:
        ensure_pdf(xlsx_payload, "listing.xlsx")
        xlsx_accepted = True
    except ValueError as exc:
        xlsx_accepted = False
        xlsx_error = str(exc)
    office_report = {
        "status": "PASSED",
        "support": "unsupported",
        "fixtures": ["fixtures/protocol.docx", "fixtures/listing.xlsx"],
        "expected": "DOCX and XLSX are refused by ensure_pdf",
        "docx_refused": not docx_accepted,
        "xlsx_refused": not xlsx_accepted,
        "docx_error": docx_error,
        "xlsx_error": xlsx_error,
        "xlsx_cell_a2": "SYN-001",
        "limitation": "Refusal was tested. Neither format is ingested into a study package.",
    }
    office_report["passed"] = office_report["docx_refused"] and office_report["xlsx_refused"]
    if not office_report["passed"]:
        office_report["status"] = "FAILED"

    locked = package_gate.assess_package([_doc("protocol", "encrypted.pdf", encrypted)])
    opened = package_gate.page_surface(_doc("protocol", "encrypted.pdf", encrypted)["result"], password=USER_PASSWORD)
    rejected = package_gate.page_surface(_doc("protocol", "encrypted.pdf", encrypted)["result"], password="wrong-password")
    opened_text = ""
    if opened["authenticated"]:
        import fitz
        document = fitz.open(stream=encrypted, filetype="pdf")
        document.authenticate(USER_PASSWORD)
        opened_text = document[0].get_text("text")
        document.close()
    encrypted_report = {
        "status": "PASSED",
        "support": "partially_supported",
        "fixture": "fixtures/encrypted.pdf",
        "expected": "missing and wrong passwords are refused; the test password reveals the synthetic study id",
        "missing_password": "PASSWORD_REQUIRED" in _actions(locked),
        "wrong_password": rejected["open_error"],
        "valid_password_authenticated": opened["authenticated"],
        "valid_password_text_contains_study_id": "SYN-DERM-2204" in opened_text,
        "production_package_status_without_password": locked.package_status,
        "limitation": "assess_package has no password argument, so a valid password is not a production ingestion path.",
    }
    encrypted_report["passed"] = (
        encrypted_report["missing_password"]
        and rejected["open_error"] == "PASSWORD_REJECTED"
        and opened["authenticated"] is True
        and encrypted_report["valid_password_text_contains_study_id"]
        and locked.can_generate()[0] is False
    )
    if not encrypted_report["passed"]:
        encrypted_report["status"] = "FAILED"

    listing_text_doc = fitz_text(listing_pdf)
    source = _listing_row(LISTING_NOTE)
    normalized = post.normalize_evidence([source])[0]
    round_trip = json.loads(json.dumps(normalized))
    second = post.normalize_evidence([round_trip])[0]
    absent_note = post.normalize_evidence([_listing_row(None)])[0]
    listing_report = {
        "status": "PASSED",
        "support": "supported",
        "fixture": "fixtures/listing.pdf",
        "expected_rows": [LISTING_PAGE1, LISTING_PAGE2],
        "headers": normalized.get("original_table", {}).get("headers") if isinstance(normalized.get("original_table"), dict) else None,
        "rows": normalized.get("original_table", {}).get("rows") if isinstance(normalized.get("original_table"), dict) else None,
        "footnote": normalized.get("footnotes"),
        "page_range": normalized.get("page_range"),
        "text_contains_both_subjects": "SYN-001" in listing_text_doc and "SYN-002" in listing_text_doc,
        "idempotent": second.get("original_table") == normalized.get("original_table"),
        "missing_footnote_field": absent_note.get("footnotes"),
        "missing_footnote_limitation": "An absent footnotes key becomes an empty list on the normalized row.",
    }
    table = normalized.get("original_table") or {}
    listing_report["passed"] = (
        table.get("headers") == LISTING_HEADERS
        and table.get("rows") == [LISTING_PAGE1, LISTING_PAGE2]
        and normalized.get("footnotes") == [LISTING_NOTE]
        and normalized.get("page_range") == "1-2"
        and listing_report["text_contains_both_subjects"]
        and listing_report["idempotent"]
        and source["structured_content"]["table"]["rows"] == [LISTING_PAGE1, LISTING_PAGE2]
        and absent_note.get("footnotes") == []
    )
    if not listing_report["passed"]:
        listing_report["status"] = "FAILED"

    figures = csr_figures.collect_figures(tlf_results=[_doc("tlf", "figure.pdf", figure)["result"]])
    figure_item = figures[0] if figures else None
    figure_report = {
        "status": "PASSED",
        "support": "partially_supported",
        "fixture": "fixtures/figure.pdf",
        "expected_caption": "Figure 14.2.1 Kaplan-Meier of SYN-RESP FEV1",
        "count": len(figures),
        "number": getattr(figure_item, "number", ""),
        "title": getattr(figure_item, "title", ""),
        "figure_type": getattr(figure_item, "figure_type", ""),
        "page": getattr(figure_item, "page", None),
        "source_document": getattr(figure_item, "source_document", ""),
        "explanation_generated": bool(getattr(figure_item, "para1", "")),
        "vision_read": getattr(figure_item, "vision_read", None),
        "limitation": "The caption and figure type were read. Chart values were not inferred.",
    }
    figure_report["passed"] = (
        figure_report["count"] == 1
        and figure_report["number"] == "14.2.1"
        and figure_report["title"] == "Kaplan-Meier of SYN-RESP FEV1"
        and figure_report["figure_type"] == "KAPLAN_MEIER"
        and figure_report["page"] == 1
        and figure_report["explanation_generated"] is False
        and figure_report["vision_read"] is False
    )
    if not figure_report["passed"]:
        figure_report["status"] = "FAILED"

    conflict = package_gate.assess_package([
        _doc("protocol", "derm-protocol.pdf", _pdf(DERM_PROTOCOL.splitlines())),
        _doc("sap", "derm-sap.pdf", _pdf(DERM_SAP.splitlines())),
        _doc("amendment", "derm-amendment.pdf", _pdf(DERM_AMENDMENT.splitlines())),
    ])
    same = package_gate.assess_package([
        _doc("protocol", "derm-protocol.pdf", _pdf(DERM_PROTOCOL.splitlines())),
        _doc("sap", "derm-sap.pdf", _pdf(DERM_SAP.splitlines())),
        _doc("amendment", "derm-amendment-same.pdf", _pdf(DERM_AMENDMENT_SAME.splitlines())),
    ])
    conflict_record = next(item for item in conflict.audit if item.get("action") == "AMENDMENT_CONFLICT")
    amendment_report = {
        "status": "PASSED",
        "support": "supported",
        "fixture": "synthetic SYN-DERM-2204 amendment",
        "expected": "a changed primary endpoint stays visible and blocks generation",
        "conflict_status": conflict.package_status,
        "protocol_endpoint": conflict_record.get("protocol_endpoint"),
        "amendment_endpoint": conflict_record.get("amendment_endpoint"),
        "amendment_role_retained": any(source.logical_role == "AMENDMENT" for source in conflict.logical_sources),
        "matching_amendment_status": same.package_status,
    }
    amendment_report["passed"] = (
        conflict.package_status == package_gate.REVIEW_REQUIRED
        and conflict.can_generate()[0] is False
        and conflict_record.get("protocol_endpoint") == "IGA success at Week 16"
        and conflict_record.get("amendment_endpoint") == "IGA success at Week 24"
        and amendment_report["amendment_role_retained"]
        and same.package_status == package_gate.VALID
    )
    if not amendment_report["passed"]:
        amendment_report["status"] = "FAILED"

    derm = package_gate.assess_package([
        _doc("protocol", "derm-protocol.pdf", _pdf(DERM_PROTOCOL.splitlines())),
        _doc("sap", "derm-sap.pdf", _pdf(DERM_SAP.splitlines())),
    ])
    resp = package_gate.assess_package([
        _doc("protocol", "resp-protocol.pdf", _pdf(RESP_PROTOCOL.splitlines())),
        _doc("sap", "resp-sap.pdf", _pdf(RESP_SAP.splitlines())),
    ])
    crossed = package_gate.assess_package([
        _doc("protocol", "derm-protocol.pdf", _pdf(DERM_PROTOCOL.splitlines())),
        _doc("sap", "resp-sap.pdf", _pdf(RESP_SAP.splitlines())),
    ])
    safety = gate.evaluate_heading("12.3", "Serious Adverse Events", [], study_id="SYN-DERM-2204")
    safety_text = safety.get("draft_text") or ""
    area_report = {
        "status": "PASSED",
        "support": "supported_for_two_synthetic_areas",
        "fixtures": ["synthetic atopic dermatitis SYN-DERM-2204", "synthetic asthma SYN-RESP-3308"],
        "derm_study_id": derm.canonical.get("study_id"),
        "resp_study_id": resp.canonical.get("study_id"),
        "derm_status": derm.package_status,
        "resp_status": resp.package_status,
        "mixed_status": crossed.package_status,
        "mixed_quarantine": [item.get("filename") for item in crossed.quarantine],
        "safety_status": (safety.get("decision") or {}).get("eligibility_status"),
        "safety_production_eligible": (safety.get("decision") or {}).get("production_eligible"),
        "zero_event_language": bool(re.search(r"\b(zero events?|no deaths|no serious)\b", safety_text, re.I)),
        "oncology_terms_in_safety_draft": bool(re.search(r"\b(MED1|SSL|endoscopist)\b", safety_text, re.I)),
    }
    area_report["passed"] = (
        derm.canonical.get("study_id") == "SYN-DERM-2204"
        and resp.canonical.get("study_id") == "SYN-RESP-3308"
        and derm.package_status == package_gate.VALID
        and resp.package_status == package_gate.VALID
        and crossed.package_status == package_gate.INVALID
        and area_report["safety_status"] == gate.BLOCKED_MISSING
        and area_report["safety_production_eligible"] is False
        and area_report["zero_event_language"] is False
        and area_report["oncology_terms_in_safety_draft"] is False
    )
    if not area_report["passed"]:
        area_report["status"] = "FAILED"

    first = _doc("sap", "derm-sap-copy-a.pdf", _pdf(DERM_SAP.splitlines()))
    second = _doc("sap", "derm-sap-copy-b.pdf", _pdf(DERM_SAP.splitlines()))
    duplicate = package_gate.assess_package([
        _doc("protocol", "derm-protocol.pdf", _pdf(DERM_PROTOCOL.splitlines())),
        first,
        second,
    ])
    contract = gate.reviewed_contract("12.3", "Serious Adverse Events", "12")
    same_rows = post.normalize_evidence([
        _evidence("EV-A", "Listing 16.2.7", "doc-1"),
        _evidence("EV-B", "Listing 16.2.7", "doc-1"),
    ])
    separate_rows = post.normalize_evidence([
        _evidence("EV-A", "Listing 16.2.7", "doc-1"),
        _evidence("EV-B", "Listing 16.2.7", "doc-2"),
    ])
    same_provenance = gate.eligibility_decision(contract, {"tables": same_rows, "protocol": [], "sap": []})
    separate_sources = gate.eligibility_decision(contract, {"tables": separate_rows, "protocol": [], "sap": []})
    duplicate_report = {
        "status": "PASSED",
        "support": "partially_supported",
        "expected": "identical SAP files stay separate; same title and provenance require review",
        "package_status": duplicate.package_status,
        "filenames": [item.filename for item in duplicate.documents],
        "texts_equal": fitz_text(first["result"].pdf_bytes) == fitz_text(second["result"].pdf_bytes),
        "file_hashes_equal": first["result"].pdf_bytes == second["result"].pdf_bytes,
        "same_provenance_reason": "DUPLICATE_AMBIGUOUS_PROVENANCE" in same_provenance["reason_codes"],
        "different_document_collapsed": "DUPLICATE_AMBIGUOUS_PROVENANCE" in separate_sources["reason_codes"],
        "production_eligible": same_provenance["production_eligible"],
        "rule": "Same title, page, and document id require review. Matching text in another generated file is retained. File bytes are not required to match.",
    }
    duplicate_report["passed"] = (
        duplicate.package_status == package_gate.VALID
        and duplicate_report["filenames"] == ["derm-sap-copy-a.pdf", "derm-sap-copy-b.pdf"]
        and duplicate_report["texts_equal"]
        and duplicate_report["file_hashes_equal"] is False
        and duplicate_report["same_provenance_reason"]
        and duplicate_report["different_document_collapsed"] is False
        and duplicate_report["production_eligible"] is False
    )
    if not duplicate_report["passed"]:
        duplicate_report["status"] = "FAILED"

    malformed = package_gate.assess_package([_doc("protocol", "malformed.pdf", b"not-a-pdf")])
    malformed_report = {
        "status": "PASSED" if malformed.package_status == package_gate.INCOMPLETE and "DOCUMENT_OPEN_FAILED" in _actions(malformed) else "FAILED",
        "support": "supported",
        "fixture": "fixtures/malformed.pdf",
        "package_status": malformed.package_status,
        "actions": _actions(malformed),
    }

    queue = json.loads((ROOT / "oncology_phase14_reviewer_adjudication" / "reviewer_queue.json").read_text(encoding="utf-8"))
    logged_out = phase15.persist_mapping(
        queue, phase14.empty_ledger(),
        {"evidence_id": queue["candidates"][0]["evidence_id"], "mapping_decision": "ACCEPT_MAPPING", "rationale": "negative authorization check"},
        None, now=1_760_000_000, session_source="production",
    )
    review_report = {
        "status": "BLOCKED",
        "candidates": len(queue["candidates"]),
        "logged_out_refused": logged_out.get("persisted") is False,
        "oidc_operational": phase16.configuration_check().get("phase_status") if hasattr(phase16, "configuration_check") else phase15.auth_configuration_status().get("operational"),
        "production_submissions_enabled": phase15.auth_configuration_status().get("operational"),
        "browser_tested": False,
        "identities": sorted({item.get("identity_status") for item in queue["candidates"]}),
    }
    auth = phase15.auth_configuration_status()
    review_report["oidc_operational"] = auth.get("operational")
    review_report["passed"] = (
        review_report["candidates"] == 19
        and review_report["logged_out_refused"]
        and auth.get("operational") is False
        and review_report["identities"] == ["UNASSESSED"]
    )

    reports = {
        "scanned_pdf_test_report.json": {"scanned": scanned_report, "mixed": mixed_report},
        "docx_xlsx_test_report.json": office_report,
        "encrypted_pdf_test_report.json": encrypted_report,
        "listing_figure_test_report.json": {"listing": listing_report, "figure": figure_report, "malformed": malformed_report},
        "amendment_test_report.json": amendment_report,
        "therapeutic_area_generalization_report.json": area_report,
        "duplicate_content_policy_tests.json": duplicate_report,
    }
    local_failed = [
        name for name, report in (
            ("scanned", scanned_report), ("mixed", mixed_report), ("office", office_report),
            ("encrypted", encrypted_report), ("listing", listing_report), ("figure", figure_report),
            ("amendment", amendment_report), ("area", area_report), ("duplicate", duplicate_report),
            ("malformed", malformed_report),
        ) if report.get("status") == "FAILED" or report.get("passed") is False
    ]

    suites = [
        _run(script) for script in (
            "tests_phase9_gate.py",
            "tests_phase10_table_integrity.py",
            "tests_phase11_provenance.py",
            "tests_phase12_provenance.py",
            "tests_phase13_identity_review.py",
            "tests_phase14_reviewer_adjudication.py",
            "tests_phase15_reviewer_authorization.py",
            "tests_phase16_oidc_validation.py",
            "tests_regression.py",
        )
    ]
    after = _hash_map(protected)
    differences = [
        {"path": relative, "before": before[relative], "after": after[relative]}
        for relative in protected if before[relative] != after[relative]
    ]
    suite_failed = [item for item in suites if item["status"] != "PASSED"]
    phase_status = "PASSED_WITH_BLOCKED_EXTERNAL_CONFIGURATION"
    if local_failed or suite_failed or differences or not review_report["passed"]:
        phase_status = "FAILED"

    inventory = {
        "synthetic_fixtures": [
            {"path": f"fixtures/{name}", "sha256": hashlib.sha256(payload).hexdigest(), "origin": "synthetic"}
            for name, payload in files.items()
        ],
        "real_documents_used": [],
        "oncology_pdf_reextracted": False,
    }
    matrix = [
        _entry("scanned_pdf", scanned_report),
        _entry("mixed_text_and_scanned_pdf", mixed_report),
        _entry("docx_ingestion", office_report),
        _entry("xlsx_ingestion", office_report),
        _entry("encrypted_pdf", encrypted_report),
        _entry("patient_listing", listing_report),
        _entry("figure", figure_report),
        _entry("protocol_amendment", amendment_report),
        _entry("therapeutic_area_dermatology_and_respiratory", area_report),
        _entry("duplicate_sap_content", duplicate_report),
        _entry("missing_footnote_field", listing_report),
        _entry("multipage_listing", listing_report),
        _entry("malformed_pdf", malformed_report),
        {"category": "live_oidc_and_browser_review", "status": "BLOCKED", "support": "blocked",
         "fixture": None, "result": "BLOCKED_EXTERNAL_CONFIGURATION", "tests": ["review_ui_authorization"]},
    ]
    _write("fixture_inventory.json", inventory)
    _write("document_compatibility_matrix.json", {"entries": matrix})
    for name, report in reports.items():
        _write(name, report)
    _write("review_ui_authorization_test_report.json", review_report)
    _write("regression_test_report.json", {"suites": suites})
    _write("protected_artifact_diff.json", {"differences": differences, "compared": len(protected)})
    _write("PHASE18_RECONNAISSANCE.md", _recon(before))
    _write_report(phase_status, local_failed, suites, differences, review_report)
    assert not local_failed, local_failed
    assert not suite_failed, suite_failed
    assert not differences, differences
    assert review_report["passed"]


def _evidence(evidence_id: str, title: str, document_id: str) -> dict:
    return {
        "evidence_id": evidence_id,
        "content_type": "TABLE",
        "title": title,
        "page_number": 1,
        "document_id": document_id,
        "source_type": "TLF",
        "identity_status": "UNASSESSED",
        "full_text": "Subject SYN-001 Week 4 3.2 percent",
        "structured_content": {"grid": [LISTING_HEADERS, LISTING_PAGE1], "footnotes": [LISTING_NOTE]},
    }


def _entry(category: str, report: dict) -> dict:
    return {
        "category": category,
        "status": report.get("status"),
        "support": report.get("support"),
        "fixture": report.get("fixture") or report.get("fixtures"),
        "result": report.get("expected") or report.get("package_status"),
        "passed": report.get("passed"),
        "tests": ["test_phase18_compatibility_expansion"],
    }


def fitz_text(payload: bytes) -> str:
    import fitz
    document = fitz.open(stream=payload, filetype="pdf")
    text = "\n".join(page.get_text("text") for page in document)
    document.close()
    return text


def _write(name: str, payload) -> None:
    path = OUT / name
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _recon(before: dict) -> str:
    return "\n".join([
        "# Phase 18 reconnaissance",
        "",
        "Phase 17 status was PASSED_WITH_RESTORED_BASELINE_AND_BLOCKED_EXTERNAL_CONFIGURATION.",
        "Its compatibility matrix left scanned PDFs, mixed pages, DOCX, XLSX, encrypted PDFs, listings, figures, amendments, and additional therapeutic areas untested.",
        "",
        "Ingestion acceptance is `pip_bridge.ensure_pdf` for PDF and image bytes. The upload control lists pdf, png, jpg, jpeg, tif, tiff, bmp, and webp.",
        "Study isolation is `study_package_gate.assess_package`. Page classification is `study_package_gate.page_surface`.",
        "Table normalization is `csr_post_extraction.normalize_evidence`. Figure captions are `csr_figures.collect_figures` without an explanation call.",
        "Protected hashes were recorded from the Phase 17 path list plus the Phase 17 report files.",
        f"Protected files hashed before execution: {len(before)}.",
        "Prior suites write under `oncology_phase18_compatibility_expansion/regression_outputs` when `CSR_PHASE_OUTPUT_ROOT` is set.",
        "The oncology source PDF was not sent through extraction. No model was called.",
        "",
    ])


def _write_report(phase_status: str, local_failed: list, suites: list, differences: list, review: dict) -> None:
    lines = [
        "# Phase 18 compatibility expansion",
        "",
        f"Phase status: {phase_status}.",
        "",
        "This is not a claim that every document type is supported.",
        "",
        f"Local failures: {len(local_failed)}.",
        f"Protected artifact differences: {len(differences)}.",
        f"Browser tested: {review['browser_tested']}.",
        "Live OIDC: BLOCKED_EXTERNAL_CONFIGURATION.",
        "Oncology table identities: UNASSESSED.",
        "CSR status: REVIEW_REQUIRED.",
        "",
        "Prior suites, redirected away from the Phase 6-17 directories:",
    ]
    for suite in suites:
        lines.append(
            f"- `{suite['command']}` exit {suite['exit_code']}, passed {suite['passed']}, "
            f"failed {suite['failed']}, skipped {suite['skipped']}, {suite['duration_seconds']}s, {suite['status']}."
        )
    lines.extend([
        "",
        "DOCX and XLSX uploads are refused. Scanned text was not OCR-read. Encrypted files stay closed unless a test password is supplied to `page_surface`.",
        "Identical SAP files are both retained. A repeated table with the same title, page, and document id requires review.",
        "An absent footnotes field still becomes an empty list on the normalized row.",
        "",
        "Code change: `page_surface` records image-only pages, mixed text and scanned pages, and encrypted files. An encrypted or unreadable protocol returns INCOMPLETE instead of raising. A matching amendment whose labeled primary endpoint differs from the protocol sets the package to REVIEW_REQUIRED. The indication label no longer treats `Analysis population:` as the study indication.",
        "The production renderer, Phase 6 CSR, and population map were not edited.",
        "",
        "Next actions: configure a real OIDC provider and repeat the review route in a browser. Add an authorized ingestion path before claiming DOCX, XLSX, or OCR support.",
        "",
    ])
    (OUT / "PHASE18_RUN_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    try:
        test_phase18_compatibility_expansion()
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
    print("PASS test_phase18_compatibility_expansion")
    print("1 passed, 0 failed, 1 total")
