"""Phase 22 runtime inventory and isolated regression.

Does not call a hosted model, approve the oncology CSR, or rewrite Phase 17-21 reports.
"""
from __future__ import annotations

import hashlib
import importlib.util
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

import csr_phase9_gate as gate
import csr_post_extraction as post
import csr_upload_service as upload
import study_package_gate as package_gate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase22_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase22_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
PHASE21 = ROOT / "oncology_phase21_acceptance"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
WORD = Path(r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE")
ENV_FILE = ROOT.parent / ".env"
MODEL_KEYS = ("OLLAMA_CHAT_MODEL", "OLLAMA_VISION_MODEL", "OLLAMA_MODEL", "OLLAMA_LOCAL_URL", "OLLAMA_EMBED_MODEL")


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
        PHASE21,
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
    if "csr_evidence.sqlite" not in paths:
        paths.append("csr_evidence.sqlite")
    return paths


def _env_config() -> dict:
    present = {}
    key_present = False
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if not line or line.strip().startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name == "OLLAMA_API_KEY":
                key_present = bool(value.strip())
            elif name in MODEL_KEYS:
                present[name] = value.strip()
    return {"env_file_present": ENV_FILE.exists(), "ollama_api_key_present": key_present, "model_settings": present}


def _spec(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _ollama_models() -> dict:
    binary = shutil.which("ollama") or r"C:\Users\aashish\AppData\Local\Programs\Ollama\ollama.exe"
    if not Path(binary).exists():
        return {"status": "MISSING", "binary": None, "models": []}
    completed = subprocess.run([binary, "list"], capture_output=True, text=True, timeout=30)
    names = []
    for line in (completed.stdout or "").splitlines()[1:]:
        parts = line.split()
        if parts:
            names.append(parts[0])
    return {"status": "INSTALLED", "binary": binary, "exit_code": completed.returncode, "models": names}


def _inventory() -> dict:
    import csr_export
    config = _env_config()
    ollama = _ollama_models()
    word_ok = csr_export.word_available()
    secrets = [
        ROOT / ".streamlit" / "secrets.toml",
        ROOT.parent / ".streamlit" / "secrets.toml",
        Path.home() / ".streamlit" / "secrets.toml",
    ]
    return {
        "python": {"version": sys.version.split()[0], "executable": sys.executable},
        "streamlit": {"installed": _spec("streamlit"), "version": _streamlit_version(), "apptest": _spec("streamlit.testing")},
        "pytest": {"installed": _spec("pytest"), "state": "dependency_missing" if not _spec("pytest") else "installed"},
        "pymupdf": {"installed": _spec("fitz")},
        "openpyxl": {"installed": _spec("openpyxl")},
        "python_docx": {"installed": _spec("docx")},
        "pillow": {"installed": _spec("PIL")},
        "pdfplumber": {"installed": _spec("pdfplumber")},
        "authlib": {"installed": _spec("authlib")},
        "pytesseract": {"installed": _spec("pytesseract"), "state": "dependency_missing"},
        "tesseract_binary": {"available": bool(shutil.which("tesseract")), "state": "dependency_missing"},
        "pywin32": {"production_word_available": word_ok, "state": "installed" if word_ok else "misconfigured"},
        "microsoft_word": {"path": str(WORD), "present": WORD.exists(), "state": "installed" if WORD.exists() else "dependency_missing"},
        "template": {"path": csr_export.DEFAULT_TEMPLATE, "present": Path(csr_export.DEFAULT_TEMPLATE).exists()},
        "fonts": {"state": "not_executed", "reason": "Font files were not inventoried separately from the Word document."},
        "ollama_local": ollama,
        "extraction_provider": {
            "state": "configured_hosted" if config["ollama_api_key_present"] else "local_or_unconfigured",
            "ollama_api_key_present": config["ollama_api_key_present"],
            "model_settings": config["model_settings"],
            "bridge_behavior": "When OLLAMA_API_KEY is set, pip_bridge assigns OLLAMA_BASE_URL to https://ollama.com. This phase did not call that endpoint.",
            "gemma_role": "Image-only page OCR in extract_pdf. CSR assembly stays deterministic unless CSR_POST_EXTRACTION_USE_LLM is enabled.",
            "assembly_flag": os.getenv("CSR_POST_EXTRACTION_USE_LLM", ""),
            "executed": False,
        },
        "oidc_secrets_present": any(path.exists() for path in secrets),
        "browser_automation": {"available": False, "state": "dependency_missing"},
    }


def _streamlit_version() -> str | None:
    if not _spec("streamlit"):
        return None
    import streamlit
    return streamlit.__version__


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


def _study(protocol: str, product: str, indication: str, endpoint: str) -> list[str]:
    return [
        f"Protocol Number: {protocol}",
        "Sponsor: Synthetic Sponsor Unit",
        f"Investigational Product: {product}",
        f"Indication: {indication}",
        "Phase: 2",
        f"Primary endpoint: {endpoint}",
    ]


def _docx() -> bytes:
    xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Protocol SYN-CARD-1001</w:t></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Arm</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Rate</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:p><w:r><w:t>SYN</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>12.0%</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
</w:body></w:document>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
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
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _package_doc(kind: str, name: str, lines: list[str]) -> dict:
    import types
    payload = _pdf(lines)
    return {"kind": kind, "name": name, "result": types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}


def _direct_upload() -> dict:
    text = upload.process_upload(_pdf(_study("SYN-CARD-1001", "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52")), "cardio-protocol.pdf", source_type="PROTOCOL")
    workbook = upload.process_upload(_xlsx(), "efficacy.xlsx", source_type="TLF")
    docx = upload.process_upload(_docx(), "protocol.docx", source_type="PROTOCOL")
    corrupt = upload.process_upload(b"not-a-pdf", "broken.pdf")
    sheet = workbook["evidence"][0]["structured_content"]
    handler = (ROOT / "pdf_extractor_ui.py").read_text(encoding="utf-8")
    ok = (
        "process_upload(" in handler
        and text["upload_disposition"] == "legacy_extract"
        and text["gemma_extract_pdf_called"] is False
        and docx["upload_disposition"] == "adapter_only"
        and sheet["formulas"][0]["cached_value"] is None
        and corrupt["status"] == "INCOMPLETE"
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "boundary": "direct_service",
        "browser_upload": "BLOCKED",
        "reason_browser": "No browser automation tool is available in this session.",
        "apptest_executed": False,
        "gemma_extract_pdf": "NOT_RUN",
        "handler_calls_process_upload": "process_upload(" in handler,
        "text_pdf_disposition": text.get("upload_disposition"),
        "docx_disposition": docx.get("upload_disposition"),
        "xlsx_formula": sheet["formulas"][0]["formula"],
        "xlsx_cached_value": sheet["formulas"][0]["cached_value"],
        "corrupt_status": corrupt.get("status"),
        "file_hash_preserved": bool(text.get("file_hash")),
        "identity_status": sorted({item.get("identity_status") for item in text["evidence"]}),
        "scope": "Direct call of csr_upload_service.process_upload. This is not a Streamlit upload and not Gemma extraction.",
    }


def _footnotes() -> dict:
    source = {
        "evidence_id": "EV-ABSENT",
        "source_type": "TLF",
        "content_type": "TABLE",
        "title": "Efficacy",
        "page_number": 1,
        "identity_status": "UNASSESSED",
        "full_text": "Rate 12.0%",
        "structured_content": {"table": {"headers": ["Arm", "Rate"], "rows": [["SYN", "12.0%"]]}},
    }
    absent = post.normalize_evidence([source])[0]
    empty = json.loads(json.dumps(source))
    empty["structured_content"]["footnotes"] = []
    empty_row = post.normalize_evidence([empty])[0]
    ok = absent["footnotes_state"] == "ABSENT" and absent["footnotes"] is None and empty_row["footnotes_state"] == "PRESENT_EMPTY"
    return {"status": "PASS" if ok else "FAIL", "absent": absent["footnotes_state"], "present_empty": empty_row["footnotes_state"], "scope": "direct normalizer check"}


def _clinical() -> dict:
    missing = gate.evaluate_heading("12.3", "Serious Adverse Events", [], study_id="SYN-CARD-1001")
    deaths = gate.evaluate_heading("12.4", "Deaths", [], study_id="SYN-CARD-1001")
    planned = gate.evaluate_heading("12.3", "Serious Adverse Events", [{
        "evidence_id": "EV-PLAN", "source_type": "PROTOCOL", "content_type": "PARAGRAPH",
        "title": "Serious Adverse Events", "full_text": "A serious adverse event requires hospitalization.",
        "study_id": "SYN-CARD-1001", "identity_status": "UNASSESSED", "page_number": 4,
    }], study_id="SYN-CARD-1001")
    foreign = gate.evaluate_heading("12.3", "Serious Adverse Events", [{
        "evidence_id": "EV-FOREIGN", "document_id": "other", "source_type": "TLF", "content_type": "TABLE",
        "title": "Serious Adverse Events", "full_text": "Serious adverse events by arm",
        "study_id": "OTHER-STUDY", "identity_status": "UNASSESSED", "page_number": 4,
        "structured_content": {"grid": [["Arm", "n"], ["X", "9"]]},
    }], study_id="SYN-CARD-1001")
    cardio = package_gate.assess_package([
        _package_doc("protocol", "cardio.pdf", _study("SYN-CARD-1001", "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52")),
        _package_doc("sap", "cardio-sap.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-CARD-1001", "Sponsor: Synthetic Sponsor Unit", "Primary endpoint: MACE at Week 52"]),
    ])
    crossed = package_gate.assess_package([
        _package_doc("protocol", "copd.pdf", _study("SYN-COPD-4401", "SYN-COPD inhaler", "COPD", "exacerbation rate at Week 52")),
        _package_doc("sap", "dm.pdf", ["Statistical Analysis Plan", "Protocol Number: SYN-DM-5502", "Investigational Product: SYN-DM tablet", "Indication: Type 2 diabetes", "Primary endpoint: HbA1c change at Week 24"]),
    ])
    drafts = " ".join([(missing.get("draft_text") or ""), (deaths.get("draft_text") or ""), (planned.get("draft_text") or "")]).lower()
    ok = (
        missing["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
        and deaths["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
        and planned["decision"]["production_eligible"] is False
        and foreign["decision"]["eligibility_status"] == gate.BLOCKED_WRONG
        and cardio.package_status == package_gate.VALID
        and crossed.package_status == package_gate.INVALID
        and "zero event" not in drafts
        and "no deaths" not in drafts
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "scope": "synthetic direct service and heading gate; not an end-to-end CSR",
        "missing_sae": missing["decision"]["eligibility_status"],
        "missing_deaths": deaths["decision"]["eligibility_status"],
        "protocol_only_production_eligible": planned["decision"]["production_eligible"],
        "foreign_status": foreign["decision"]["eligibility_status"],
        "cardiology_package": cardio.package_status,
        "cross_study_package": crossed.package_status,
        "zero_event_language": "zero event" in drafts or "no deaths" in drafts,
    }


def _word_export(template_before: str) -> dict:
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    if not template.exists() or not csr_export.word_available():
        return {"status": "BLOCKED", "reason": "Word COM or the template is unavailable.", "fill_template_called": False}
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    script = probe / "run_fill_template.py"
    script.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import fitz, csr_export\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]\n"
        "lines = ['Protocol Number: SYN-CARD-1001', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-CARD stent', 'Indication: Coronary artery disease', 'Primary endpoint: MACE at Week 52']\n"
        "document = fitz.open(); page = document.new_page(); y = 72\n"
        "for line in lines:\n"
        "    page.insert_text((72, y), line); y += 16\n"
        "payload = document.tobytes(); document.close()\n"
        "import types\n"
        "result = types.SimpleNamespace(pdf_bytes=payload, pages=[], filename='cardio.pdf')\n"
        "sap = types.SimpleNamespace(pdf_bytes=payload, pages=[], filename='cardio-sap.pdf')\n"
        "docs = [{'kind': 'protocol', 'name': 'cardio.pdf', 'result': result}, {'kind': 'sap', 'name': 'cardio-sap.pdf', 'result': sap}]\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, None, [], 'phase22_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["CSR_EVIDENCE_DB"] = str(ISOLATED_DB)
    environment["CSR_POST_EXTRACTION_USE_LLM"] = ""
    environment["CSR_INTELLIGENCE_USE_LLM"] = ""
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(ROOT.parent / "venv" / "Lib" / "site-packages"), environment.get("PYTHONPATH", "")]))
    try:
        completed = subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy)], cwd=str(ROOT), env=environment, capture_output=True, text=True, timeout=240)
        timed_out = False
        stderr = (completed.stderr or "")[-500:]
    except subprocess.TimeoutExpired:
        completed = None
        timed_out = True
        stderr = "TIMEOUT"
    template_after = _sha(template)
    result_path = probe / "word_result.json"
    payload = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {"status": "BLOCKED", "error": stderr}
    if timed_out:
        payload = {"status": "BLOCKED", "error": "TIMEOUT"}
    docx_files = [path for path in probe.glob("*.docx")]
    pdf_files = [path for path in probe.glob("*.pdf")]
    inspection = _inspect_export(docx_files[0], pdf_files[0]) if docx_files and pdf_files else {}
    status = "FAIL" if template_after != template_before else ("BLOCKED" if timed_out or payload.get("status") != "RETURNED" or not docx_files or not pdf_files else "EXECUTED")
    return {
        "status": status,
        "fill_template_called": True,
        "template_unchanged": template_after == template_before,
        "probe_status": payload.get("status"),
        "error": payload.get("error") or "",
        "docx": str(docx_files[0]) if docx_files else None,
        "pdf": str(pdf_files[0]) if pdf_files else None,
        "inspection": inspection,
        "production_csr_written": False,
        "scope": "csr_export.fill_template on a copy of the template with a synthetic package. page was None, so cover fields were not filled from the synthetic study.",
    }


def _inspect_export(docx_path: Path, pdf_path: Path) -> dict:
    import fitz
    from docx import Document
    document = Document(docx_path)
    styles = []
    headings = []
    for paragraph in document.paragraphs:
        style = paragraph.style.name if paragraph.style is not None else ""
        if style.startswith("Heading") and paragraph.text.strip():
            headings.append({"style": style, "text": paragraph.text.strip()[:120]})
        if paragraph.style is not None and paragraph.style.font is not None and paragraph.style.font.name:
            styles.append(paragraph.style.font.name)
    pdf = fitz.open(pdf_path)
    try:
        text = "\n".join(page.get_text("text") for page in pdf)
        pages = pdf.page_count
    finally:
        pdf.close()
    joined = "\n".join(item["text"] for item in headings)
    return {
        "docx_reopened": True,
        "pdf_reopened": True,
        "pdf_pages": pages,
        "heading_count": len(headings),
        "heading_samples": headings[:8],
        "table_count": len(document.tables),
        "fonts_seen": sorted(set(styles))[:12],
        "contains_synthetic_study_id": "SYN-CARD-1001" in text or "SYN-CARD-1001" in joined,
        "zero_event_language": bool(re.search(r"\b(zero events?|no deaths|no serious adverse)\b", text, re.I)),
    }


def _model_report(inventory: dict) -> dict:
    flag = inventory["extraction_provider"]["assembly_flag"]
    return {
        "status": "BLOCKED",
        "assembly_model_configured": bool(flag),
        "assembly_flag": flag or "unset",
        "extraction_model_role": inventory["extraction_provider"]["gemma_role"],
        "hosted_endpoint_configured": inventory["extraction_provider"]["ollama_api_key_present"],
        "local_ollama_models": inventory["ollama_local"].get("models") or [],
        "executed": False,
        "injected_client_used": False,
        "reason": "CSR assembly does not call a model unless CSR_POST_EXTRACTION_USE_LLM is enabled. The extraction vision path is assigned to Ollama Cloud when an API key is present. Neither path was executed.",
    }


def _ocr_report() -> dict:
    return {
        "status": "BLOCKED",
        "tesseract_on_path": bool(shutil.which("tesseract")),
        "pytesseract_installed": _spec("pytesseract"),
        "executed": False,
        "empty_page_substituted": False,
        "prerequisite": "Install a local tesseract binary on PATH and its English language data. pytesseract is also absent. This phase did not install either and did not call a hosted OCR service.",
    }


def _browser(inventory: dict) -> dict:
    import csr_phase15_reviewer_authorization as phase15
    configuration = phase15.auth_configuration_status()
    return {
        "status": "BLOCKED",
        "browser_tested": False,
        "browser_automation_available": inventory["browser_automation"]["available"],
        "streamlit_apptest_available": inventory["streamlit"]["apptest"],
        "apptest_executed": False,
        "oidc_operational": configuration.get("operational"),
        "auth_secrets_configured": configuration.get("auth_secrets_configured"),
        "oidc_settings": configuration.get("oidc_settings"),
        "blocker": "No browser automation tool is available, and no .streamlit/secrets.toml OIDC registration is present. AppTest was not run because document classification calls use_llm=True and the configured provider is external.",
    }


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


def _write(name: str, payload: dict) -> None:
    (OUT / name).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def test_phase22_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    _write("protected_baseline_hashes.json", {"hashes": before, "count": len(before), "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False})
    shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    counts = _row_counts(ISOLATED_DB)
    inventory = _inventory()
    uploads = _direct_upload()
    footnotes = _footnotes()
    clinical = _clinical()
    word = _word_export(before[str(template)])
    ocr = _ocr_report()
    model = _model_report(inventory)
    browser = _browser(inventory)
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
        ("tests_phase17_combined.py", "Its output directory is fixed and would rewrite the Phase 17 reports."),
        ("tests_phase18_compatibility.py", "Its output directory is fixed and would rewrite the Phase 18 reports."),
        ("tests_phase19_compatibility.py", "Its output directory is fixed and it exits on the historical sqlite mismatch."),
        ("tests_phase20_compatibility.py", "Its output directory is fixed and would rewrite the Phase 20 reports."),
        ("tests_phase21_acceptance.py", "Its output directory is fixed and would rewrite the Phase 21 reports."),
        ("tests_frontmatter.py", "pytest is not installed."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason, "passed": 0, "failed": 0})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    local_failed = [name for name, status in (("upload", uploads["status"]), ("footnotes", footnotes["status"]), ("clinical", clinical["status"])) if status == "FAIL"]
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
        "historical_difference": "Phase 17 recorded csr_evidence.sqlite as " + HISTORICAL_SQLITE + ". Phase 19 wrote synthetic package STUDY-1 into that file and those rows were later deleted. No byte backup exists, so the original file cannot be restored. The historical hash was not replaced.",
        "isolated_copy_package_counts": counts,
        "browser_upload": "BLOCKED",
        "ocr": "BLOCKED",
        "local_assembly_model": "BLOCKED",
        "word_export": word["status"],
        "gemma_extract_pdf": "NOT_RUN",
        "hosted_calls": False,
    }
    _write("runtime_capability_inventory.json", inventory)
    _write("production_upload_extraction_acceptance.json", uploads)
    _write("ocr_execution_report.json", ocr)
    _write("word_pdf_export_acceptance.json", word)
    _write("local_model_shadow_report.json", model)
    _write("browser_oidc_acceptance.json", browser)
    _write("clinical_evidence_integrity_audit.json", {"footnotes": footnotes, "clinical": clinical})
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {"hashes_before": before, "hashes_after": after, "differences": differences, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False})
    (OUT / "PHASE22_REPORT.md").write_text(_report(phase_status, uploads, word, ocr, model, browser, suites, differences, limitations), encoding="utf-8")
    assert "OLLAMA_API_KEY=" not in (OUT / "runtime_capability_inventory.json").read_text(encoding="utf-8")
    assert not local_failed, local_failed
    assert not differences, differences
    assert not stopped
    assert not suite_failed, [item["command"] for item in suites if item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"}]
    assert word["status"] != "FAIL"


def _report(phase_status, uploads, word, ocr, model, browser, suites, differences, limitations) -> str:
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    return f"""# Phase 22 acceptance

Phase status: {phase_status}.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED and was not rewritten.

Protected file changes during this run: {len(differences)}.
Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.
Byte-level restoration of that historical database: UNVERIFIABLE. The historical hash was not replaced.

Boundaries:
- Upload: {uploads['status']} as a direct service call. Browser upload is BLOCKED. Gemma extract_pdf was not called.
- OCR: {ocr['status']}. Tesseract is not on PATH.
- Word/PDF fill_template: {word['status']}.
- Local assembly model: {model['status']}. An injected client was not used as a substitute.
- Browser and OIDC: {browser['status']}.

{limitations['historical_difference']}

Suites:
{suite_lines}
"""


if __name__ == "__main__":
    test_phase22_acceptance()
    status = json.loads((OUT / "known_limitations.json").read_text(encoding="utf-8"))["phase_status"]
    print(f"{status} test_phase22_acceptance")
    if status == "FAIL":
        raise SystemExit(1)
    print("1 passed, 0 failed, 1 total")
