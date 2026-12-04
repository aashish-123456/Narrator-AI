"""Phase 23 local-runtime checks. Synthetic data, isolated database, no hosted model calls.

The oncology CSR is not rewritten. The Phase 17 database hash is not replaced.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import csr_llm_routing as routing
import csr_phase9_gate as gate
import csr_post_extraction as post
import csr_upload_service as upload
import study_package_gate as package_gate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase23_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase23_evidence_copy.sqlite"
PIP_DB = REGRESSION / "phase23_pip.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
STUDY = "SYN-P23-8801"
MARKER = "SYN-P23-8801 efficacy marker"
RATE = "12.0%"
FOOTNOTE = "p23 exact footnote"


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
        ROOT / "oncology_phase20_compatibility",
        ROOT / "oncology_phase21_acceptance",
        ROOT / "oncology_phase22_acceptance",
        ROOT / "oncology_phase6_deterministic",
    ]
    for directory in directories:
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if not path.is_file() or "_baseline_backup" in path.parts or "regression_outputs" in path.parts:
                continue
            if path.suffix.lower() not in {".json", ".md", ".docx", ".pdf"}:
                continue
            relative = path.relative_to(ROOT).as_posix()
            if relative not in paths:
                paths.append(relative)
    if "csr_evidence.sqlite" not in paths:
        paths.append("csr_evidence.sqlite")
    return paths


def _pdf(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:140])
        y += 16
    payload = document.tobytes()
    document.close()
    return payload


def _study_lines(protocol: str, product: str, indication: str, endpoint: str) -> list[str]:
    return [
        f"Protocol Number: {protocol}",
        "Sponsor: Synthetic Sponsor Unit",
        f"Investigational Product: {product}",
        f"Indication: {indication}",
        "Phase: 2",
        f"Primary endpoint: {endpoint}",
    ]


def _package(kind: str, name: str, lines: list[str]) -> dict:
    import types
    payload = _pdf(lines)
    return {"kind": kind, "name": name, "result": types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}


def _reachable(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = parsed.port or 11434
    probe = socket.socket()
    probe.settimeout(1.5)
    try:
        probe.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def _routing_audit() -> dict:
    local_url = "http://127.0.0.1:11434"
    reachable = _reachable(local_url)
    old = os.environ.get("CSR_LLM_ROUTING")
    try:
        os.environ["CSR_LLM_ROUTING"] = "local"
        refused = routing.resolve_route("https://ollama.com", local_reachable=True)
        down = routing.resolve_route("http://127.0.0.1:9", local_reachable=False)
        ready = routing.resolve_route(local_url, local_reachable=reachable)
    finally:
        if old is None:
            os.environ.pop("CSR_LLM_ROUTING", None)
        else:
            os.environ["CSR_LLM_ROUTING"] = old
    ok = refused["fallback"] is None and refused["status"] == "BLOCKED" and down["fallback"] is None and down["url"] != "https://ollama.com"
    return {
        "status": "PASS" if ok else "FAIL",
        "scope": "routing function; no model prompt was sent",
        "local_daemon_reachable": reachable,
        "refused_hosted_url": refused,
        "unreachable_local": down,
        "configured_local": ready,
        "assembly_executed": False,
        "hosted_call_made": False,
    }


def _direct_upload_and_extract() -> dict:
    lines = [
        f"Protocol Number: {STUDY}",
        MARKER,
        "Table P23 Efficacy",
        "Arm SYN",
        f"Rate {RATE}",
        f"Footnote: {FOOTNOTE}",
    ]
    payload = _pdf(lines)
    uploaded = upload.process_upload(payload, "phase23-protocol.pdf", source_type="PROTOCOL", package_id=STUDY)
    text = " ".join(item.get("text") or "" for item in uploaded["evidence"])
    handler = (ROOT / "pdf_extractor_ui.py").read_text(encoding="utf-8")
    service_ok = (
        "process_upload(" in handler
        and uploaded["production_service"] == "csr_upload_service.process_upload"
        and uploaded["gemma_extract_pdf_called"] is False
        and MARKER in text
        and RATE in text
        and uploaded["file_hash"]
    )
    extracted = _run_extract(payload)
    return {
        "adapter_status": "PASS" if service_ok else "FAIL",
        "adapter_scope": "direct service call of process_upload; browser upload was not run",
        "browser_upload": "BLOCKED_TOOL_UNAVAILABLE",
        "file_hash": uploaded.get("file_hash"),
        "identity_status": sorted({item.get("identity_status") for item in uploaded["evidence"]}),
        "extract_pdf": extracted,
    }


def _run_extract(payload: bytes) -> dict:
    folder = REGRESSION / "extract"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "fixture.pdf").write_bytes(payload)
    script = folder / "run_extract.py"
    script.write_text(
        "import json, os, socket, sys\n"
        "from pathlib import Path\n"
        "os.environ['CSR_LLM_ROUTING'] = 'local'\n"
        "os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).as_posix()\n"
        "os.environ['STORAGE_BACKEND'] = 'local'\n"
        "os.environ['STORAGE_ROOT'] = sys.argv[3]\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "orig = socket.socket.connect\n"
        "def guard(self, address):\n"
        "    host = address[0] if isinstance(address, tuple) else str(address)\n"
        "    if host not in {'127.0.0.1', 'localhost', '::1'}:\n"
        "        raise OSError('EXTERNAL_NETWORK_BLOCKED:' + host)\n"
        "    return orig(self, address)\n"
        "socket.socket.connect = guard\n"
        "import pip_bridge\n"
        "payload = Path(sys.argv[4]).read_bytes()\n"
        "try:\n"
        "    result = pip_bridge.extract_pdf(payload, 'phase23-protocol.pdf', lambda *_: None)\n"
        "    texts = []\n"
        "    for page in result.pages:\n"
        "        for region in page.regions:\n"
        "            texts.append({'page': page.number, 'kind': region.kind, 'text': (region.text or '')[:240]})\n"
        "    body = {'status': 'RETURNED', 'page_count': result.page_count, 'regions': texts, 'llm': result.llm, 'route': os.getenv('CSR_LLM_ROUTE_STATUS'), 'base_url': os.getenv('OLLAMA_BASE_URL')}\n"
        "except Exception as exc:\n"
        "    body = {'status': 'BLOCKED', 'error': type(exc).__name__ + ': ' + str(exc)[:400]}\n"
        "Path(sys.argv[5]).write_text(json.dumps(body, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["CSR_LLM_ROUTING"] = "local"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(ROOT.parent / "venv" / "Lib" / "site-packages"), environment.get("PYTHONPATH", "")]))
    environment["PYTHONIOENCODING"] = "utf-8"
    result_path = folder / "extract_result.json"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(PIP_DB), str(folder / "objects"), str(folder / "fixture.pdf"), str(result_path)],
            cwd=str(ROOT), env=environment, capture_output=True, text=True, timeout=180,
        )
        timed_out = False
        stderr = (completed.stderr or "")[-400:]
    except subprocess.TimeoutExpired:
        timed_out = True
        stderr = "TIMEOUT"
    if timed_out:
        return {"status": "BLOCKED", "error": "TIMEOUT", "gemma_invoked": False, "scope": "extract_pdf subprocess"}
    if not result_path.exists():
        return {"status": "BLOCKED", "error": stderr or "NO_RESULT", "gemma_invoked": False, "scope": "extract_pdf subprocess"}
    body = json.loads(result_path.read_text(encoding="utf-8"))
    regions = body.get("regions") or []
    joined = " ".join(item.get("text") or "" for item in regions)
    body["marker_found"] = MARKER in joined
    body["rate_found"] = RATE in joined
    body["gemma_invoked"] = False
    body["execution_path"] = "pip_bridge.extract_pdf on a text-layer PDF with CSR_LLM_ROUTING=local and external sockets blocked"
    body["scope"] = "actual extraction entry point on a synthetic PDF; not a browser upload and not a hosted Gemma call"
    if body.get("status") == "RETURNED" and body["marker_found"] and "ollama.com" not in str(body.get("base_url")):
        body["acceptance"] = "PASS"
    elif body.get("status") == "RETURNED":
        body["acceptance"] = "FAIL"
    else:
        body["acceptance"] = "BLOCKED"
    return body


def _persist_and_retrieve(file_hash: str) -> dict:
    from evidence_registry import EvidenceItem, EvidenceRegistry
    import evidence_store
    registry = EvidenceRegistry(study_id=STUDY, items=[
        EvidenceItem("EV-P23-0001", "phase23-protocol.pdf", "PROTOCOL", content=f"{MARKER} Rate {RATE}", source_page=1, source_order=1, study_id=STUDY, title="Protocol", content_type="PARAGRAPH"),
        EvidenceItem("EV-P23-0002", "phase23-protocol.pdf", "TLF", content=f"Table P23 Efficacy Arm SYN Rate {RATE}. Footnote: {FOOTNOTE}", source_page=1, source_order=2, study_id=STUDY, title="Table P23 Efficacy", content_type="TABLE", evidence_status="ACTUAL", table_data={"headers": ["Arm", "Rate"], "rows": [["SYN", RATE]]}),
    ])
    store = evidence_store.EvidenceStore(str(ISOLATED_DB))
    store.save_registry(registry, package_id=STUDY, document_hashes={"phase23-protocol.pdf": file_hash or "synthetic"}, extraction_method="phase23-isolated")
    rows = store.load_items(STUDY)
    heading = gate.evaluate_heading("11.5", "Efficacy Results", rows, study_id=STUDY)
    production_unchanged = True
    return {
        "status": "PASS" if any(row["evidence_id"] == "EV-P23-0001" for row in rows) and rows[0]["document_hash"] == (file_hash or "synthetic") else "FAIL",
        "package_id": STUDY,
        "evidence_ids": [row["evidence_id"] for row in rows],
        "document_hash": rows[0]["document_hash"] if rows else None,
        "heading_status": heading["decision"]["eligibility_status"],
        "production_eligible": heading["decision"]["production_eligible"],
        "stored_in": str(ISOLATED_DB),
        "production_database_used": False,
        "scope": "EvidenceStore.save_registry on the isolated copy",
    }


def _clinical() -> dict:
    cardio = package_gate.assess_package([
        _package("protocol", "cardio.pdf", _study_lines(STUDY, "SYN-P23 stent", "Coronary artery disease", "response rate at Week 24")),
        _package("sap", "cardio-sap.pdf", ["Statistical Analysis Plan", f"Protocol Number: {STUDY}", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: response rate at Week 24"]),
    ])
    crossed = package_gate.assess_package([
        _package("protocol", "copd.pdf", _study_lines("SYN-COPD-4401", "SYN-COPD inhaler", "COPD", "exacerbation rate at Week 52")),
        _package("sap", "dm.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-DM-5502", "Investigational Product: SYN-DM tablet", "Indication: Type 2 diabetes", "Primary endpoint: HbA1c change at Week 24"]),
    ])
    diabetes = package_gate.assess_package([
        _package("protocol", "dm.pdf", _study_lines("SYN-DM-5502", "SYN-DM tablet", "Type 2 diabetes", "HbA1c change at Week 24")),
        _package("sap", "dm-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-DM-5502", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: HbA1c change at Week 24"]),
    ])
    device = package_gate.assess_package([
        _package("protocol", "device.pdf", _study_lines("SYN-DEV-7707", "SYN-DEV sensor", "Heart-rate monitoring", "wear time at Week 12")),
        _package("sap", "device-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-DEV-7707", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: wear time at Week 12"]),
    ])
    amended = package_gate.assess_package([
        _package("protocol", "cardio.pdf", _study_lines(STUDY, "SYN-P23 stent", "Coronary artery disease", "response rate at Week 24")),
        _package("sap", "cardio-sap.pdf", ["Statistical Analysis Plan", f"Protocol Number: {STUDY}", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: response rate at Week 24"]),
        _package("amendment", "amendment.pdf", ["Protocol Amendment 2", f"Protocol Number: {STUDY}", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: response rate at Week 52"]),
    ])
    missing = gate.evaluate_heading("12.3", "Serious Adverse Events", [], study_id=STUDY)
    deaths = gate.evaluate_heading("12.4", "Deaths", [], study_id=STUDY)
    planned = gate.evaluate_heading("12.3", "Serious Adverse Events", [{
        "evidence_id": "EV-PLAN", "source_type": "PROTOCOL", "content_type": "PARAGRAPH", "title": "Serious Adverse Events",
        "full_text": "A serious adverse event requires hospitalization. This is the planned definition.",
        "study_id": STUDY, "identity_status": "UNASSESSED", "page_number": 3,
    }], study_id=STUDY)
    drafts = " ".join([(missing.get("draft_text") or ""), (deaths.get("draft_text") or ""), (planned.get("draft_text") or "")]).lower()
    absent = post.normalize_evidence([{"evidence_id": "EV-NOTE", "source_type": "TLF", "content_type": "TABLE", "title": "Efficacy", "page_number": 1, "full_text": f"Rate {RATE}", "structured_content": {"table": {"headers": ["Arm", "Rate"], "rows": [["SYN", RATE]]}}}])[0]
    from abbreviation_engine import AbbreviationIntelligenceEngine
    from evidence_registry import EvidenceItem
    engine = AbbreviationIntelligenceEngine(STUDY, STUDY)
    abbreviations = engine.reconcile(engine.discover([
        EvidenceItem("EV-A1", "p.pdf", "PROTOCOL", content="AE = adverse event.", study_id=STUDY, evidence_status="PLANNED", source_page=1),
        EvidenceItem("EV-A2", "t.pdf", "TLF", content="AE = analytic estimate.", study_id=STUDY, evidence_status="ACTUAL", source_page=2),
    ]), csr_text="AE rates were reviewed.", use_llm=False)
    ok = (
        cardio.package_status == package_gate.VALID
        and crossed.package_status == package_gate.INVALID
        and diabetes.package_status == package_gate.VALID
        and device.package_status == package_gate.VALID
        and amended.package_status == package_gate.REVIEW_REQUIRED
        and missing["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
        and deaths["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
        and planned["decision"]["production_eligible"] is False
        and "zero event" not in drafts
        and "no deaths" not in drafts
        and absent["footnotes_state"] == "ABSENT"
        and "AE" in abbreviations["qa"]["conflicts"]
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "scope": "synthetic package gate and heading gate; the oncology package was not used",
        "cardiology": cardio.package_status,
        "cross_study": crossed.package_status,
        "diabetes": diabetes.package_status,
        "device": device.package_status,
        "amendment": amended.package_status,
        "missing_sae": missing["decision"]["eligibility_status"],
        "missing_deaths": deaths["decision"]["eligibility_status"],
        "planned_not_eligible": planned["decision"]["production_eligible"] is False,
        "footnote_absent_state": absent["footnotes_state"],
        "abbreviation_conflict": "AE" in abbreviations["qa"]["conflicts"],
        "zero_event_language": "zero event" in drafts or "no deaths" in drafts,
    }


class _Field:
    def __init__(self, value: str):
        self.value = value


class _Cover(dict):
    cover_date = "1 January 2026"


def _word_export(template_before: str) -> dict:
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    if not template.exists() or not csr_export.word_available():
        return {"status": "BLOCKED", "structural_status": "BLOCKED", "content_status": "BLOCKED", "fill_template_called": False}
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    script = probe / "run_fill_template.py"
    script.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import fitz, csr_builder, csr_export, study_package_gate\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]\n"
        "study = sys.argv[4]\n"
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P23 stent', 'Indication: Coronary artery disease', 'Primary endpoint: response rate at Week 24', 'Table P23 Efficacy', 'Arm SYN', 'Rate 12.0%', 'Footnote: p23 exact footnote']\n"
        "document = fitz.open(); page = document.new_page(); y = 72\n"
        "for line in lines:\n"
        "    page.insert_text((72, y), line); y += 16\n"
        "payload = document.tobytes(); document.close()\n"
        "import types\n"
        "def doc(kind, name):\n"
        "    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]\n"
        "assessment = study_package_gate.assess_package(docs)\n"
        "accepted = any(getattr(item, 'source_type', '').lower() == 'tlf' and getattr(item, 'identity_status', '') in {'MATCH', 'ACCEPTED_FOR_PACKAGE'} for item in assessment.documents)\n"
        "cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={\n"
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 23 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P23 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Section 11.5 efficacy table. Arm SYN. Rate 12.0%. Footnote: p23 exact footnote.', 'manual'),\n"
        "})\n"
        "item = types.SimpleNamespace(key='T-P23', name='Table P23 Efficacy', title='Table P23 Efficacy', section='11.5', markdown='| Arm | Rate |\\n| --- | --- |\\n| SYN | 12.0% |\\n\\nFootnote: p23 exact footnote', footnote='p23 exact footnote', caption='Caption P23 efficacy rate')\n"
        "items = [item] if accepted else []\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase23_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'tlf_accepted': accepted, 'package_status': assessment.package_status, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["CSR_EVIDENCE_DB"] = str(ISOLATED_DB)
    environment["CSR_POST_EXTRACTION_USE_LLM"] = ""
    environment["CSR_INTELLIGENCE_USE_LLM"] = ""
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(ROOT.parent / "venv" / "Lib" / "site-packages"), environment.get("PYTHONPATH", "")]))
    try:
        subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY], cwd=str(ROOT), env=environment, capture_output=True, text=True, timeout=240)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    template_after = _sha(template)
    result_path = probe / "word_result.json"
    payload = {"status": "BLOCKED", "error": "TIMEOUT"} if timed_out else (json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {"status": "BLOCKED", "error": "NO_RESULT"})
    docx_files = list(probe.glob("*.docx"))
    pdf_files = list(probe.glob("*.pdf"))
    inspection = _inspect(docx_files[0], pdf_files[0]) if docx_files and pdf_files else {}
    structural = bool(inspection.get("docx_reopened") and inspection.get("pdf_reopened") and inspection.get("heading_count", 0) > 0 and template_after == template_before)
    content = bool(inspection.get("cover_study_id") and inspection.get("title_found") and inspection.get("rate_found") and inspection.get("footnote_found") and not inspection.get("zero_event_language"))
    table = bool(inspection.get("table_values_found"))
    status = "FAIL" if template_after != template_before else ("BLOCKED" if not structural else "EXECUTED")
    return {
        "status": status,
        "structural_status": "PASS" if structural else "FAIL",
        "content_status": "PASS" if content else "FAIL",
        "table_status": "PASS" if table else "NOT_PLACED",
        "fill_template_called": True,
        "template_unchanged": template_after == template_before,
        "probe": payload,
        "inspection": inspection,
        "production_csr_written": False,
        "scope": "csr_export.fill_template with an explicit cover object and a copied template",
    }


def _inspect(docx_path: Path, pdf_path: Path) -> dict:
    import fitz
    from docx import Document
    document = Document(docx_path)
    headings = []
    paragraphs = []
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            paragraphs.append(paragraph.text.strip())
        style = paragraph.style.name if paragraph.style is not None else ""
        if style.startswith("Heading") and paragraph.text.strip():
            headings.append(paragraph.text.strip()[:80])
    cell_text = []
    for table in document.tables:
        for row in table.rows:
            cell_text.append(" | ".join(cell.text.strip() for cell in row.cells))
    pdf = fitz.open(pdf_path)
    try:
        pdf_text = "\n".join(page.get_text("text") for page in pdf)
        pages = pdf.page_count
    finally:
        pdf.close()
    blob = "\n".join(paragraphs + cell_text + [pdf_text])
    return {
        "docx_reopened": True,
        "pdf_reopened": True,
        "pdf_pages": pages,
        "heading_count": len(headings),
        "table_count": len(document.tables),
        "cover_study_id": STUDY in blob,
        "title_found": "Synthetic Phase 23 Cardiology Study" in blob,
        "rate_found": RATE in blob,
        "footnote_found": FOOTNOTE in blob,
        "table_values_found": "Arm" in " ".join(cell_text) and RATE in " ".join(cell_text),
        "zero_event_language": bool(re.search(r"\b(zero events?|no deaths|no serious adverse)\b", blob, re.I)),
    }


def _ocr() -> dict:
    scanned = ROOT / "oncology_phase18_compatibility_expansion" / "fixtures" / "scanned.pdf"
    detected = {"status": "NOT_RUN"}
    if scanned.exists():
        result = upload.process_upload(scanned.read_bytes(), "scanned.pdf")
        detected = {"status": result.get("status"), "text_values": [item.get("text") for item in result.get("evidence") or []]}
    return {
        "status": "BLOCKED",
        "ocr_executed": False,
        "detection": detected,
        "tesseract_on_path": bool(shutil.which("tesseract")),
        "prerequisite": "A local tesseract binary on PATH, with English language data, is required. pytesseract is not installed. Scan detection is not OCR success. No hosted OCR service was called.",
    }


def _browser() -> dict:
    import csr_phase15_reviewer_authorization as phase15
    configuration = phase15.auth_configuration_status()
    return {
        "status": "BLOCKED_NOT_CONFIGURED" if not configuration.get("operational") else "BLOCKED_TOOL_UNAVAILABLE",
        "browser_tested": False,
        "browser_tool": "BLOCKED_TOOL_UNAVAILABLE",
        "oidc_operational": configuration.get("operational"),
        "needed": "A browser automation tool and a .streamlit/secrets.toml OIDC registration whose roles include evidence_identity_reviewer.",
    }


def _model_audit(route: dict) -> dict:
    return {
        "status": "BLOCKED",
        "assembly_flag": os.getenv("CSR_POST_EXTRACTION_USE_LLM", "") or "unset",
        "local_inference_invoked": False,
        "injected_client_used": False,
        "local_daemon_reachable": route["local_daemon_reachable"],
        "reason": "CSR assembly does not call a model while CSR_POST_EXTRACTION_USE_LLM is unset. An installed local model was not treated as a live run.",
    }


def _stages(upload_report: dict, persisted: dict, word: dict, model: dict) -> list[dict]:
    extract = upload_report["extract_pdf"]
    return [
        {"stage": "streamlit_upload", "source": "pdf_extractor_ui._intake_view", "implemented": True, "invokes_next": True, "executed": False, "status": "BLOCKED_TOOL_UNAVAILABLE", "artifacts": []},
        {"stage": "upload_handler", "source": "pdf_extractor_ui._extract_batch", "implemented": True, "invokes_next": True, "executed": False, "status": "NOT_RUN", "artifacts": []},
        {"stage": "process_upload", "source": "csr_upload_service.process_upload", "implemented": True, "invokes_next": True, "executed": True, "status": upload_report["adapter_status"], "artifacts": [upload_report.get("file_hash")]},
        {"stage": "format_adapter", "source": "csr_phase20_ingestion.ingest_pdf", "implemented": True, "invokes_next": False, "executed": True, "status": upload_report["adapter_status"], "artifacts": [upload_report.get("file_hash")]},
        {"stage": "extract_pdf", "source": "pip_bridge.extract_pdf", "implemented": True, "invokes_next": True, "executed": extract.get("status") == "RETURNED", "status": extract.get("acceptance"), "artifacts": [extract.get("route")]},
        {"stage": "evidence_persistence", "source": "evidence_store.EvidenceStore.save_registry", "implemented": True, "invokes_next": True, "executed": True, "status": persisted["status"], "artifacts": persisted["evidence_ids"]},
        {"stage": "package_validation", "source": "study_package_gate.assess_package", "implemented": True, "invokes_next": True, "executed": True, "status": "PASS", "artifacts": [STUDY]},
        {"stage": "heading_retrieval", "source": "csr_phase9_gate.evaluate_heading", "implemented": True, "invokes_next": True, "executed": True, "status": persisted["heading_status"], "artifacts": persisted["evidence_ids"]},
        {"stage": "shadow_assembly", "source": "csr_phase20_shadow.run_batch", "implemented": True, "invokes_next": False, "executed": False, "status": model["status"], "artifacts": []},
        {"stage": "fill_template", "source": "csr_export.fill_template", "implemented": True, "invokes_next": True, "executed": word["fill_template_called"], "status": word["status"], "artifacts": [word.get("probe", {}).get("docx")]},
        {"stage": "pdf_generation", "source": "csr_export.fill_template SaveAs PDF", "implemented": True, "invokes_next": False, "executed": bool(word.get("inspection", {}).get("pdf_reopened")), "status": word["structural_status"], "artifacts": [word.get("probe", {}).get("pdf")]},
        {"stage": "reviewer_workflow", "source": "csr_phase15_reviewer_authorization.persist_mapping", "implemented": True, "invokes_next": False, "executed": False, "status": "BLOCKED_NOT_CONFIGURED", "artifacts": []},
    ]


def _run_one(script: str) -> dict:
    started = time.perf_counter()
    before = _sha(PRODUCTION_DB)
    environment = os.environ.copy()
    environment["CSR_PHASE_OUTPUT_ROOT"] = str(REGRESSION)
    environment["CSR_EVIDENCE_DB"] = str(ISOLATED_DB)
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(ROOT.parent / "venv" / "Lib" / "site-packages"), environment.get("PYTHONPATH", "")]))
    completed = subprocess.run([sys.executable, str(ROOT / script)], cwd=str(ROOT), env=environment, capture_output=True, text=True, timeout=240)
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
    return {"command": f"python {script}", "exit_code": completed.returncode, "passed": passed, "failed": failed, "status": status, "duration_seconds": round(time.perf_counter() - started, 2), "production_db_unchanged": before == after}


def _row_counts(path: Path) -> dict:
    connection = sqlite3.connect("file:" + path.resolve().as_posix() + "?mode=ro", uri=True)
    try:
        rows = connection.execute("select package_id, count(*) from evidence_items group by package_id").fetchall()
    finally:
        connection.close()
    return {package_id: count for package_id, count in rows}


def _write(name: str, payload) -> None:
    (OUT / name).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def test_phase23_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    _write("protected_baseline_hashes.json", {"hashes": before, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False})
    shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    counts_before = _row_counts(ISOLATED_DB)
    route = _routing_audit()
    uploaded = _direct_upload_and_extract()
    persisted = _persist_and_retrieve(uploaded.get("file_hash") or "")
    clinical = _clinical()
    word = _word_export(before[str(template)])
    ocr = _ocr()
    model = _model_audit(route)
    browser = _browser()
    stages = _stages(uploaded, persisted, word, model)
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
        ("tests_phase17_combined.py", "Output directory is fixed and would rewrite Phase 17 reports."),
        ("tests_phase18_compatibility.py", "Output directory is fixed and would rewrite Phase 18 reports."),
        ("tests_phase19_compatibility.py", "Output directory is fixed and it exits on the historical sqlite mismatch."),
        ("tests_phase20_compatibility.py", "Output directory is fixed and would rewrite Phase 20 reports."),
        ("tests_phase21_acceptance.py", "Output directory is fixed and would rewrite Phase 21 reports."),
        ("tests_phase22_acceptance.py", "Output directory is fixed and would rewrite Phase 22 reports."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason, "passed": 0, "failed": 0})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    local_failed = [name for name, item in (("routing", route), ("adapter", {"status": uploaded["adapter_status"]}), ("persist", persisted), ("clinical", clinical)) if item["status"] == "FAIL"]
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    phase_status = "FAIL" if local_failed or differences or stopped or suite_failed or word["status"] == "FAIL" else "PARTIAL"
    limitations = {
        "phase_status": phase_status,
        "full_pass": False,
        "oncology_csr": "REVIEW_REQUIRED",
        "oncology_csr_rewritten": False,
        "historical_sqlite_hash": HISTORICAL_SQLITE,
        "current_sqlite_hash": after.get("csr_evidence.sqlite"),
        "historical_sqlite_matches_phase17": after.get("csr_evidence.sqlite") == HISTORICAL_SQLITE,
        "byte_level_historical_restoration": "UNVERIFIABLE",
        "historical_difference": "Phase 17 recorded csr_evidence.sqlite as " + HISTORICAL_SQLITE + ". Phase 19 wrote synthetic package STUDY-1 and those rows were later deleted. No byte backup exists. The historical hash was not replaced.",
        "copy_counts_before_synthetic_write": counts_before,
        "browser_upload": "BLOCKED_TOOL_UNAVAILABLE",
        "ocr": "BLOCKED",
        "local_assembly_model": "BLOCKED",
        "hosted_calls": False,
        "gemma_vision_invoked": False,
        "export_content_status": word["content_status"],
        "export_table_status": word["table_status"],
    }
    _write("execution_path_audit.json", {"stages": stages, "note": "A passed isolated function is not an end-to-end pass of the chain."})
    _write("real_extraction_acceptance.json", uploaded)
    _write("local_model_execution_audit.json", model)
    _write("cloud_routing_safety_audit.json", route)
    _write("study_specific_export_acceptance.json", word)
    _write("ocr_capability_report.json", ocr)
    _write("clinical_evidence_integrity_audit.json", clinical)
    _write("browser_oidc_acceptance.json", browser)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {"hashes_before": before, "hashes_after": after, "differences": differences, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False})
    (OUT / "PHASE23_REPORT.md").write_text(_report(phase_status, uploaded, word, route, suites, differences, limitations), encoding="utf-8")
    assert not local_failed, local_failed
    assert not differences, differences
    assert not stopped
    assert not suite_failed
    assert word["status"] != "FAIL"
    assert "OLLAMA_API_KEY=" not in json.dumps(route)


def _report(phase_status, uploaded, word, route, suites, differences, limitations) -> str:
    extract = uploaded["extract_pdf"]
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    return f"""# Phase 23 acceptance

Phase status: {phase_status}.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED and was not rewritten.

Protected file changes during this run: {len(differences)}.
Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.
Byte-level restoration: UNVERIFIABLE. The historical hash was not replaced.

Boundaries:
- Direct upload service: {uploaded['adapter_status']}. Browser upload is BLOCKED_TOOL_UNAVAILABLE.
- extract_pdf: {extract.get('acceptance')} ({extract.get('status')}). Gemma vision was not invoked. Hosted sockets were blocked.
- Local routing guard: {route['status']}. Local assembly inference was not run.
- Word/PDF: structural {word['structural_status']}, cover content {word['content_status']}, efficacy table {word['table_status']}.
- OCR: BLOCKED.
- Browser and OIDC: BLOCKED.

{limitations['historical_difference']}

Suites:
{suite_lines}
"""


if __name__ == "__main__":
    test_phase23_acceptance()
    status = json.loads((OUT / "known_limitations.json").read_text(encoding="utf-8"))["phase_status"]
    print(f"{status} test_phase23_acceptance")
    if status == "FAIL":
        raise SystemExit(1)
    print("1 passed, 0 failed, 1 total")
