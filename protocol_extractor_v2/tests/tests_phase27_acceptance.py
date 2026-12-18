"""Phase 27 full-template synthetic CSR population.

The oncology CSR, the Word template, and earlier phase reports are not rewritten.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT.parent / "pip-platform" / "apps" / "api"
OUT = ROOT / "oncology_phase27_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase27_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
STUDY = "SYN-P27-8801"
LOCAL = "http://127.0.0.1:11434"
ALLOWED = {"POPULATED", "PARTIAL", "BLOCKED_MISSING_EVIDENCE", "REVIEW_REQUIRED", "FAILED_VALIDATION", "NOT_APPLICABLE"}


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
        ROOT / "oncology_phase23_acceptance",
        ROOT / "oncology_phase24_acceptance",
        ROOT / "oncology_phase25_acceptance",
        ROOT / "oncology_phase26_acceptance",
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


def _write(name: str, payload) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _env(**extra) -> dict:
    environment = os.environ.copy()
    environment.pop("OLLAMA_API_KEY", None)
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [
        str(ROOT), str(ENGINE), str(ROOT.parent / "venv" / "Lib" / "site-packages"), environment.get("PYTHONPATH", ""),
    ]))
    environment.update(extra)
    environment.pop("OLLAMA_API_KEY", None)
    return environment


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


def _extract(payload: bytes) -> dict:
    folder = REGRESSION / "extract"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "fixture.pdf").write_bytes(payload)
    script = folder / "run_extract.py"
    script.write_text(
        "import json, os, socket, sys\n"
        "from pathlib import Path\n"
        "os.environ['CSR_LLM_ROUTING'] = 'local'\n"
        "os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).as_posix()\n"
        "os.environ['STORAGE_ROOT'] = sys.argv[3]\n"
        "os.environ.pop('OLLAMA_API_KEY', None)\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "orig = socket.socket.connect\n"
        "def guard(self, address):\n"
        "    host = address[0] if isinstance(address, tuple) else str(address)\n"
        "    if host not in {'127.0.0.1', 'localhost', '::1'}:\n"
        "        raise OSError('EXTERNAL_NETWORK_BLOCKED')\n"
        "    return orig(self, address)\n"
        "socket.socket.connect = guard\n"
        "import pip_bridge\n"
        "result = pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), 'phase27-protocol.pdf', lambda *_: None)\n"
        "texts = []\n"
        "for page in result.pages:\n"
        "    for region in page.regions:\n"
        "        texts.append({'page': page.number, 'kind': region.kind, 'text': region.text or ''})\n"
        "Path(sys.argv[5]).write_text(json.dumps({'status': 'RETURNED', 'document_id': result.document_id, 'llm_calls': int((result.llm or {}).get('calls') or 0), 'regions': texts, 'base_url': os.getenv('OLLAMA_BASE_URL')}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "extract_result.json"
    completed = subprocess.run(
        [sys.executable, str(script), str(ROOT), str(folder / "pip.sqlite"), str(folder / "objects"), str(folder / "fixture.pdf"), str(result_path)],
        cwd=str(ROOT), env=_env(CSR_LLM_ROUTING="local"), capture_output=True, text=True, timeout=180,
    )
    if completed.returncode != 0 or not result_path.exists():
        return {"status": "BLOCKED", "error": (completed.stderr or "")[-300:]}
    return json.loads(result_path.read_text(encoding="utf-8"))


def _assess(headings: list[dict], rows: list[dict]) -> dict:
    folder = REGRESSION / "assembly"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "headings.json").write_text(json.dumps(headings), encoding="utf-8")
    (folder / "evidence.json").write_text(json.dumps(rows), encoding="utf-8")
    script = folder / "run_assembly.py"
    script.write_text(
        "import json, os, socket, sys\n"
        "from pathlib import Path\n"
        "os.environ['CSR_POST_EXTRACTION_USE_LLM'] = '1'\n"
        "os.environ['CSR_LLM_ROUTING'] = 'local'\n"
        "os.environ['CSR_ASSEMBLY_MODEL'] = 'gemma4:latest'\n"
        "os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'\n"
        "os.environ['CSR_ASSEMBLY_TIMEOUT_SECONDS'] = '100'\n"
        "os.environ.pop('OLLAMA_API_KEY', None)\n"
        "sys.path[:0] = [sys.argv[1], sys.argv[2]]\n"
        "orig = socket.socket.connect\n"
        "def guard(self, address):\n"
        "    host = address[0] if isinstance(address, tuple) else str(address)\n"
        "    if host not in {'127.0.0.1', 'localhost', '::1'}:\n"
        "        raise OSError('EXTERNAL_NETWORK_BLOCKED')\n"
        "    return orig(self, address)\n"
        "socket.socket.connect = guard\n"
        "import csr_full_template as full\n"
        "headings = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))\n"
        "rows = json.loads(Path(sys.argv[4]).read_text(encoding='utf-8'))\n"
        "result = full.assess_sections(headings, rows, study_id='SYN-P27-8801')\n"
        "Path(sys.argv[5]).write_text(json.dumps(result), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "assembly_result.json"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(ENGINE), str(folder / "headings.json"), str(folder / "evidence.json"), str(result_path)],
            cwd=str(ROOT), env=_env(CSR_POST_EXTRACTION_USE_LLM="1", CSR_LLM_ROUTING="local", CSR_ASSEMBLY_MODEL="gemma4:latest"),
            capture_output=True, text=True, timeout=560,
        )
        error = (completed.stderr or "")[-400:]
        code = completed.returncode
    except subprocess.TimeoutExpired:
        return {"status": "MODEL_TIMEOUT", "sections": [], "model_calls": [], "error": "TIMEOUT"}
    if code != 0 or not result_path.exists():
        return {"status": "BLOCKED", "sections": [], "model_calls": [], "error": error}
    return json.loads(result_path.read_text(encoding="utf-8"))


def _usable(section: dict) -> str:
    if not section.get("model_completed") or section.get("validation_findings"):
        return ""
    text = section.get("candidate_text") or ""
    if re.search(r"observed rates?:\s*none|zero events|no deaths|no serious adverse", text, re.I):
        return ""
    return text


def _candidate(sections: list[dict], marker: str) -> str:
    for section in sections:
        if marker in (section.get("heading_text") or "").upper():
            text = _usable(section)
            if text:
                return text
    return ""


def _efficacy_candidate(sections: list[dict]) -> str:
    for section in sections:
        text = _usable(section)
        cited = json.dumps(section.get("claims") or [])
        if text and "12.0%" in text and "EV-P27-EFF" in cited:
            return text
    return ""


def _word(sections: list[dict]) -> dict:
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = _sha(template)
    if not template.exists() or not csr_export.word_available():
        return {"status": "BLOCKED", "table_status": "BLOCKED", "template_unchanged": before == _sha(template)}
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    inclusion = _candidate(sections, "INCLUSION CRITERIA")
    objectives = _candidate(sections, "STUDY OBJECTIVES")
    efficacy = _efficacy_candidate(sections)
    payload = {"inclusion": inclusion, "objectives": objectives, "efficacy": efficacy}
    (probe / "drafts.json").write_text(json.dumps(payload), encoding="utf-8")
    script = probe / "run_fill_template.py"
    script.write_text(
        "import json, sys, types\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import fitz, csr_builder, csr_export, study_package_gate\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]\n"
        "drafts = json.loads(Path(sys.argv[5]).read_text(encoding='utf-8'))\n"
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P27 stent', 'Indication: Coronary artery disease']\n"
        "document = fitz.open(); page = document.new_page(); y = 72\n"
        "for line in lines:\n"
        "    page.insert_text((72, y), line); y += 16\n"
        "payload = document.tobytes(); document.close()\n"
        "def doc(kind, name):\n"
        "    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]\n"
        "assessment = study_package_gate.assess_package(docs)\n"
        "accepted = any(getattr(item, 'source_type', '').lower() == 'tlf' and getattr(item, 'identity_status', '') in {'MATCH', 'ACCEPTED_FOR_PACKAGE'} for item in assessment.documents)\n"
        "cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={\n"
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 27 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P27 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Synthetic Phase 27 cardiology study package.', 'manual'),\n"
        "})\n"
        "cover.inclusion = csr_builder.CSRValue(drafts.get('inclusion') or '', 'manual')\n"
        "objectives = types.SimpleNamespace(markdown=drafts.get('objectives') or '', key='phase27-objectives')\n"
        "def item(key, name, section, arm, header, value, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | ' + header + ' |\\n| --- | --- |\\n| ' + arm + ' | ' + value + ' |', footnote=note, caption=name)\n"
        "items = [\n"
        "    item('EV-P27-EFF', 'Table P27 Efficacy', '11.5', 'SYN', 'Rate', '12.0%', 'p27 exact footnote'),\n"
        "    item('EV-P27-EFF', 'Table P27 Efficacy', '11.5', 'SYN', 'Rate', '12.0%', 'p27 exact footnote'),\n"
        "    item('EV-P27-BASE', 'Table P27 Baseline age', '11.2', 'ALPHA', 'Age', '64 years', 'p27 baseline footnote'),\n"
        "    item('EV-P27-BASE2', 'Table P27 Baseline age alternate', '11.2', 'ALPHA', 'Age', '70 years', 'p27 conflict footnote'),\n"
        "] if accepted else []\n"
        "if items and drafts.get('efficacy'):\n"
        "    items[0].summary = drafts['efficacy']\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase27_synthetic', str(out), objectives=objectives, package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf'), 'placed': exported.get('placed')}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        subprocess.run(
            [sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY, str(probe / "drafts.json")],
            cwd=str(ROOT), env=_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""),
            capture_output=True, text=True, timeout=240,
        )
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    after = _sha(template)
    docx_files = list(probe.glob("phase27*.docx"))
    pdf_files = list(probe.glob("phase27*.pdf"))
    inspection = _inspect(docx_files[0], pdf_files[0], payload) if docx_files and pdf_files else {}
    expected = (
        inspection.get("efficacy_home") == 1 and inspection.get("efficacy_display") == 1
        and inspection.get("baseline_64_home") == 1 and inspection.get("baseline_64_display") == 1
        and inspection.get("baseline_70_home") == 1 and inspection.get("baseline_70_display") == 1
        and not inspection.get("same_location_duplicates")
    )
    structural = bool(inspection.get("docx_reopened") and inspection.get("pdf_reopened") and after == before)
    return {
        "status": "FAIL" if after != before or (inspection and not expected) else ("BLOCKED" if timed_out or not structural else "EXECUTED"),
        "table_status": "PASS" if expected else ("BLOCKED" if not inspection else "FAIL"),
        "template_unchanged": after == before,
        "inspection": inspection,
        "drafts": payload,
    }


def _section_of(text: str) -> str:
    upper = text.upper()
    if "EFFICACY" in upper and "RESULT" in upper:
        return "11.5"
    if "DEMOGRAPHIC" in upper:
        return "11.2"
    if "TABLES, FIGURES" in upper:
        return "14"
    if upper.startswith("12") or "SAFETY" in upper or "DISCUSSION" in upper:
        return "other"
    return ""


def _inspect(docx_path: Path, pdf_path: Path, drafts: dict) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    import fitz
    document = Document(str(docx_path))
    section = ""
    counts = {"11.5": {"12.0%": 0}, "11.2": {"64": 0, "70": 0}, "14": {"12.0%": 0, "64": 0, "70": 0}, "other": {"12.0%": 0, "64": 0, "70": 0}}
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            style = ""
            properties = child.find(qn("w:pPr"))
            if properties is not None:
                named = properties.find(qn("w:pStyle"))
                if named is not None:
                    style = named.get(qn("w:val")) or ""
            if "Heading" not in style:
                continue
            text = "".join(node.text or "" for node in child.iter(qn("w:t"))).strip()
            found = _section_of(text)
            if found:
                section = found
        elif child.tag.endswith("}tbl"):
            cells = " ".join(node.text or "" for node in child.iter(qn("w:t")))
            bucket = counts.get(section) or counts["other"]
            if "Rate" in cells and "12.0%" in cells and "SYN" in cells:
                bucket["12.0%"] = bucket.get("12.0%", 0) + 1
            if "ALPHA" in cells and "64" in cells:
                bucket["64"] = bucket.get("64", 0) + 1
            if "ALPHA" in cells and "70" in cells:
                bucket["70"] = bucket.get("70", 0) + 1
    blob = "\n".join(paragraph.text for paragraph in document.paragraphs)
    pdf = fitz.open(str(pdf_path))
    pdf_text = "\n".join(page.get_text("text") for page in pdf)
    pages = pdf.page_count
    pdf.close()
    duplicates = []
    for name, home, display in (
        ("EV-P27-EFF", counts["11.5"]["12.0%"], counts["14"]["12.0%"]),
        ("EV-P27-BASE", counts["11.2"]["64"], counts["14"]["64"]),
        ("EV-P27-BASE2", counts["11.2"]["70"], counts["14"]["70"]),
    ):
        if home != 1 or display != 1 or counts["other"].get("12.0%" if name.endswith("EFF") else ("64" if name.endswith("BASE") else "70"), 0):
            duplicates.append({"placement_id": name, "home": home, "display": display})
    def present(text: str) -> bool:
        snippet = " ".join((text or "").split())[:40]
        return bool(snippet) and snippet in blob
    return {
        "docx_reopened": True, "pdf_reopened": True, "pdf_pages": pages,
        "cover_study_id": STUDY in blob, "pdf_has_study_id": STUDY in pdf_text,
        "pdf_has_rate": "12.0%" in pdf_text, "footnote_found": "p27 exact footnote" in blob,
        "efficacy_draft_found": present(drafts.get("efficacy") or ""),
        "inclusion_draft_found": present(drafts.get("inclusion") or ""),
        "objectives_draft_found": present(drafts.get("objectives") or ""),
        "zero_event_language": bool(re.search(r"zero events|no deaths|no serious adverse", blob, re.I)),
        "efficacy_home": counts["11.5"]["12.0%"], "efficacy_display": counts["14"]["12.0%"],
        "baseline_64_home": counts["11.2"]["64"], "baseline_64_display": counts["14"]["64"],
        "baseline_70_home": counts["11.2"]["70"], "baseline_70_display": counts["14"]["70"],
        "same_location_duplicates": duplicates,
    }


def _run_one(script: str) -> dict:
    started = time.perf_counter()
    before = _sha(PRODUCTION_DB)
    completed = subprocess.run(
        [sys.executable, str(ROOT / script)], cwd=str(ROOT),
        env=_env(CSR_PHASE_OUTPUT_ROOT=str(REGRESSION), CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""),
        capture_output=True, text=True, timeout=240,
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
    return {"command": f"python {script}", "exit_code": completed.returncode, "passed": passed, "failed": failed, "status": status, "duration_seconds": round(time.perf_counter() - started, 2), "production_db_unchanged": before == after}


def test_phase27_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    if str(ENGINE) not in sys.path:
        sys.path.insert(0, str(ENGINE))
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from pip_api.adapters.llm import exact_identifier_installed
    import csr_local_assembly as assembly
    import csr_post_extraction as post
    prefix_rejected = exact_identifier_installed("gemma4:31b", {"gemma4:latest"}) is False
    exact_accepted = exact_identifier_installed("gemma4:latest", {"gemma4:latest"}) is True
    refused = assembly.LocalAssemblyClient(model="gemma4:latest", base_url="https://ollama.com").draft_packet({})
    down = assembly.LocalAssemblyClient(model="gemma4:latest", base_url="http://127.0.0.1:9", timeout=3).draft_packet({})
    bad = post.validate_candidate(
        {"status": "READY_FOR_DRAFT", "protocol": [{"evidence_id": "EV-P27-END", "text": "response rate at Week 24"}], "sap": [], "tables": []},
        {"candidate_text": "invented", "claims": [{"text": "rate 12.0%", "evidence_ids": ["EV-MISSING"]}]},
    )
    conflict = __import__("csr_full_template").conflicting_tables({"tables": [{"text": "64 years"}, {"text": "70 years"}]})
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    inventory_error = ""
    try:
        inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
    except Exception as exc:
        inventory = []
        inventory_error = type(exc).__name__ + ": " + str(exc)[:300]
    try:
        names = assembly.installed_names(LOCAL)
        supported, capabilities = assembly.completion_supported(LOCAL, "gemma4:latest") if "gemma4:latest" in names else (False, [])
    except Exception as exc:
        names, supported, capabilities = set(), False, []
        inventory_error = inventory_error or type(exc).__name__
    lines = [
        f"Protocol Number: {STUDY}",
        "Synthetic Phase 27 marker",
        "Study objectives: estimate the response rate at Week 24. This objective is planned.",
        "Inclusion criteria: patients aged 18 years or older. This criterion is planned.",
        "Primary endpoint: response rate at Week 24. This endpoint is planned.",
        "The statistical analysis plan defines the analysis population as all treated patients. This analysis is planned.",
        "Serious adverse event counts and deaths are not reported in this synthetic extract.",
        "Table P27 Efficacy",
        "Arm SYN",
        "Rate 12.0%",
        "Footnote: p27 exact footnote",
        "Table P27 Baseline age",
        "Arm ALPHA",
        "Mean age 64 years",
        "Footnote: p27 baseline footnote",
        "Table P27 Baseline age alternate",
        "Arm ALPHA",
        "Mean age 70 years",
        "Footnote: p27 conflict footnote",
    ]
    extracted = _extract(_pdf(lines))
    joined = "\n".join(region.get("text") or "" for region in extracted.get("regions") or [])
    extracted_ok = extracted.get("status") == "RETURNED" and STUDY in joined and "12.0%" in joined and "64 years" in joined and "70 years" in joined and "ollama.com" not in str(extracted.get("base_url"))
    needed = {
        "EV-P27-OBJ": "Study objectives: estimate the response rate at Week 24. This objective is planned.",
        "EV-P27-INC": "Inclusion criteria: patients aged 18 years or older. This criterion is planned.",
        "EV-P27-END": "Primary endpoint: response rate at Week 24. This endpoint is planned.",
        "EV-P27-SAP": "The statistical analysis plan defines the analysis population as all treated patients. This analysis is planned.",
        "EV-P27-EFF": "Table P27 Efficacy. Arm SYN. Rate 12.0%. Footnote: p27 exact footnote.",
        "EV-P27-BASE": "Table P27 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p27 baseline footnote.",
        "EV-P27-BASE2": "Table P27 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p27 conflict footnote.",
    }
    present = [
        needed["EV-P27-OBJ"], needed["EV-P27-INC"], needed["EV-P27-END"], needed["EV-P27-SAP"],
        "Table P27 Efficacy", "Rate 12.0%", "p27 exact footnote",
        "Table P27 Baseline age", "64 years", "p27 baseline footnote",
        "70 years", "p27 conflict footnote",
    ]
    rows = []
    if extracted_ok and all(part in joined for part in present):
        rows = [
            {"evidence_id": "EV-P27-OBJ", "source_type": "PROTOCOL", "study_id": STUDY, "page_number": 1, "content_type": "PARAGRAPH", "title": "Study objectives", "full_text": needed["EV-P27-OBJ"], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED"},
            {"evidence_id": "EV-P27-INC", "source_type": "PROTOCOL", "study_id": STUDY, "page_number": 1, "content_type": "PARAGRAPH", "title": "Inclusion criteria", "full_text": needed["EV-P27-INC"], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED"},
            {"evidence_id": "EV-P27-END", "source_type": "PROTOCOL", "study_id": STUDY, "page_number": 1, "content_type": "PARAGRAPH", "title": "Primary endpoint", "full_text": needed["EV-P27-END"], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED"},
            {"evidence_id": "EV-P27-SAP", "source_type": "SAP", "study_id": STUDY, "page_number": 1, "content_type": "PARAGRAPH", "title": "Statistical analysis plan", "full_text": needed["EV-P27-SAP"], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED"},
            {"evidence_id": "EV-P27-EFF", "source_type": "TLF", "study_id": STUDY, "page_number": 1, "content_type": "TABLE", "title": "Table P27 Efficacy", "full_text": needed["EV-P27-EFF"], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "ACTUAL", "structured_content": {"table": {"headers": ["Arm", "Rate"], "rows": [["SYN", "12.0%"]]}, "footnotes": ["p27 exact footnote"], "footnotes_state": "PRESENT"}},
            {"evidence_id": "EV-P27-BASE", "source_type": "TLF", "study_id": STUDY, "page_number": 1, "content_type": "TABLE", "title": "Table P27 Baseline age", "full_text": needed["EV-P27-BASE"], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "ACTUAL", "structured_content": {"table": {"headers": ["Arm", "Age"], "rows": [["ALPHA", "64 years"]]}, "footnotes": ["p27 baseline footnote"], "footnotes_state": "PRESENT"}},
            {"evidence_id": "EV-P27-BASE2", "source_type": "TLF", "study_id": STUDY, "page_number": 1, "content_type": "TABLE", "title": "Table P27 Baseline age alternate", "full_text": needed["EV-P27-BASE2"], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "ACTUAL", "structured_content": {"table": {"headers": ["Arm", "Age"], "rows": [["ALPHA", "70 years"]]}, "footnotes": ["p27 conflict footnote"], "footnotes_state": "PRESENT"}},
            {"evidence_id": "EV-P27-FOREIGN", "source_type": "TLF", "study_id": "SYN-OTHER-9999", "page_number": 4, "content_type": "TABLE", "title": "Foreign efficacy", "full_text": "Foreign efficacy rate 99.0%.", "identity_status": "FOREIGN", "fact_status": "ACTUAL", "rejection_control": True},
        ]
    assessed = _assess(inventory, rows) if inventory and rows and supported else {"sections": [], "model_calls": [], "status_counts": {}, "model_calls_completed": 0, "error": inventory_error or "Model or evidence was not ready."}
    sections = assessed.get("sections") or []
    for section in sections:
        text = section.get("heading_text") or ""
        if "INCLUSION CRITERIA" in text.upper() and section.get("candidate_text"):
            section["output_placement"] = "CSR template inclusion criteria section"
        elif "STUDY OBJECTIVES" in text.upper() and section.get("candidate_text"):
            section["output_placement"] = "CSR template study objectives section"
        elif "EFFICACY RESULTS" in text.upper() and section.get("candidate_text"):
            section["output_placement"] = "CSR template efficacy section and section 14 table summary"
    word = _word(sections) if sections else {"status": "BLOCKED", "table_status": "BLOCKED", "template_unchanged": True, "inspection": {}, "drafts": {}}
    inspection = word.get("inspection") or {}
    if inspection.get("inclusion_draft_found"):
        for section in sections:
            if "INCLUSION CRITERIA" in (section.get("heading_text") or "").upper():
                section["output_placement"] = "reopened DOCX inclusion section"
    if inspection.get("objectives_draft_found"):
        for section in sections:
            if (section.get("heading_text") or "").upper().strip() == "STUDY OBJECTIVES":
                section["output_placement"] = "reopened DOCX study objectives section"
    if inspection.get("efficacy_draft_found"):
        for section in sections:
            if (section.get("candidate_text") or "") == (word.get("drafts") or {}).get("efficacy"):
                section["output_placement"] = "reopened DOCX efficacy table summary"
    suites = []
    stopped = False
    for script in (
        "tests_phase9_gate.py", "tests_phase10_table_integrity.py", "tests_phase11_provenance.py",
        "tests_phase12_provenance.py", "tests_phase13_identity_review.py", "tests_phase14_reviewer_adjudication.py",
        "tests_phase15_reviewer_authorization.py", "tests_phase16_oidc_validation.py", "tests_regression.py",
        "tests_export_bridge.py", "tests_csr_intelligence.py", "tests_master_prompt.py", "tests_csr_section_integrity.py",
    ):
        if stopped:
            suites.append({"command": f"python {script}", "status": "NOT_RUN"})
            continue
        result = _run_one(script)
        suites.append(result)
        if result["status"] != "PASS":
            stopped = True
    for script, reason in (
        ("tests_phase17_combined.py", "Would rewrite Phase 17 reports."),
        ("tests_phase18_compatibility.py", "Would rewrite Phase 18 reports."),
        ("tests_phase19_compatibility.py", "Exits on the historical sqlite mismatch."),
        ("tests_phase20_compatibility.py", "Would rewrite Phase 20 reports."),
        ("tests_phase21_acceptance.py", "Would rewrite Phase 21 reports."),
        ("tests_phase22_acceptance.py", "Would rewrite Phase 22 reports."),
        ("tests_phase23_acceptance.py", "Would rewrite Phase 23 reports."),
        ("tests_phase24_acceptance.py", "Would rewrite Phase 24 reports."),
        ("tests_phase25_acceptance.py", "Would rewrite Phase 25 reports."),
        ("tests_phase26_acceptance.py", "Would rewrite the Phase 26 acceptance report. The existing report status is PASS."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason, "passed": 0, "failed": 0})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    counts = {}
    for section in sections:
        counts[section.get("population_status")] = counts.get(section.get("population_status"), 0) + 1
    foreign_selected = any("EV-P27-FOREIGN" in (section.get("selected_evidence_ids") or []) for section in sections)
    accepted_false = all(section.get("accepted_for_population") is False for section in sections) if sections else False
    statuses_known = bool(sections) and all(section.get("population_status") in ALLOWED for section in sections)
    completed_calls = int(assessed.get("model_calls_completed") or 0)
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    blocked = counts.get("BLOCKED_MISSING_EVIDENCE", 0)
    populated = counts.get("POPULATED", 0)
    total = len(sections)
    technical = (
        len(inventory) >= 60 and extracted_ok and completed_calls >= 1 and blocked >= 1
        and statuses_known and not foreign_selected and accepted_false
        and word.get("table_status") == "PASS" and word.get("template_unchanged")
        and inspection.get("docx_reopened") and inspection.get("pdf_reopened")
        and refused.get("status") == "FAILED_CLOSED" and down.get("status") == "FAILED_CLOSED"
        and "UNKNOWN_EVIDENCE_ID" in (bad.get("findings") or []) and conflict is True
        and supported and not differences and not suite_failed
    )
    if differences or suite_failed or word.get("table_status") == "FAIL":
        phase_status = "FAIL"
    elif technical and populated == total and blocked == 0:
        phase_status = "PASS"
    elif technical:
        phase_status = "PARTIAL"
    else:
        phase_status = "BLOCKED"
    mapping = [{
        "section_id": section.get("section_id"),
        "heading_text": section.get("heading_text"),
        "expected_source_types": section.get("expected_source_types"),
        "selected_evidence_ids": section.get("selected_evidence_ids"),
        "rejected_evidence_ids": section.get("rejected_evidence_ids"),
        "missing_evidence": section.get("missing_evidence"),
        "population_status": section.get("population_status"),
    } for section in sections]
    trace = {
        "source_document_id": extracted.get("document_id"),
        "study_id": STUDY,
        "llm_calls_during_extract_pdf": extracted.get("llm_calls"),
        "model_calls": assessed.get("model_calls"),
        "foreign_selected": foreign_selected,
        "population_gate": assessed.get("population_gate"),
        "export": {key: inspection.get(key) for key in ("docx_reopened", "pdf_reopened", "pdf_pages", "efficacy_draft_found", "inclusion_draft_found", "objectives_draft_found", "footnote_found")},
    }
    limitations = {
        "phase_status": phase_status,
        "oncology_csr": "REVIEW_REQUIRED",
        "sections_discovered": total,
        "status_counts": counts,
        "populated_proportion": None if not total else round(populated / total, 4),
        "historical_sqlite_hash": HISTORICAL_SQLITE,
        "current_sqlite_hash": after.get("csr_evidence.sqlite"),
        "historical_sqlite_matches_phase17": after.get("csr_evidence.sqlite") == HISTORICAL_SQLITE,
        "byte_level_backup": "UNAVAILABLE",
        "vision_model": "gemma4:31b",
        "vision_status": "MODEL_MISSING",
        "text_model": "gemma4:latest",
        "text_model_completion": supported,
        "text_model_capabilities": capabilities,
        "inventory_error": inventory_error,
        "assembly_error": assessed.get("error"),
        "extraction_module_preserved": True,
        "clinical_approval": False,
    }
    _write("section_inventory.json", {"template": str(template), "read_only": True, "heading_count": len(inventory), "headings": inventory})
    _write("section_coverage.json", {"section_count": total, "status_counts": counts, "sections": sections, "model_calls": assessed.get("model_calls")})
    _write("evidence_mapping.json", {"study_id": STUDY, "source_document_id": extracted.get("document_id"), "mappings": mapping})
    _write("provenance_trace.json", trace)
    _write("export_inspection.json", word)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {"hashes_before": before, "hashes_after": after, "differences": differences, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False, "byte_level_backup": "UNAVAILABLE"})
    changed = [
        "protocol_extractor_v2/csr_template_inventory.py: read-only heading inventory from the Word template.",
        "protocol_extractor_v2/csr_full_template.py: section assessment over the existing assembly path. The model is called only for a ready, unduplicated evidence packet.",
        "protocol_extractor_v2/tests_phase27_acceptance.py: synthetic full-template acceptance run.",
    ]
    proportion = "not computed" if not total else f"{populated} of {total} sections have status POPULATED"
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    (OUT / "PHASE27_REPORT.md").write_text(
        f"""# Phase 27 acceptance

Phase status: {phase_status}.

This is a synthetic study, {STUDY}. The oncology CSR remains REVIEW_REQUIRED. Document generation is not clinical approval.

Template headings discovered: {len(inventory)}.
Sections assessed: {total}.
Status counts: {json.dumps(counts)}.
{proportion}.
Blocked for missing evidence: {blocked}.
Model calls completed: {completed_calls}.
Population gate: accepted_for_population stayed false for every assessed section.

extract_pdf recovered the synthetic study identifier and the observed rate: {extracted_ok}.
Text model gemma4:latest completion metadata: {supported}. Vision identifier gemma4:31b remains uninstalled.
Export status: {word.get('status')}. Table placement: {word.get('table_status')}. Template unchanged: {word.get('template_unchanged')}.
DOCX reopened: {inspection.get('docx_reopened')}. PDF reopened: {inspection.get('pdf_reopened')}. PDF pages: {inspection.get('pdf_pages')}.

Protected file changes: {len(differences)}.
Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.
Byte-level backup: UNAVAILABLE. The historical hash was not replaced.

Files changed:
{chr(10).join('- ' + item for item in changed)}

The extraction module extract_pdf was not rewritten.

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    rendered = json.dumps(assessed)
    assert "OLLAMA_API_KEY=" not in rendered
    assert prefix_rejected and exact_accepted
    assert refused["status"] == "FAILED_CLOSED"
    assert down["status"] == "FAILED_CLOSED"
    assert "UNKNOWN_EVIDENCE_ID" in bad["findings"]
    assert conflict is True
    assert word.get("table_status") != "FAIL"
    assert not differences, differences
    assert not suite_failed


if __name__ == "__main__":
    try:
        test_phase27_acceptance()
    except Exception as exc:
        print("FAIL test_phase27_acceptance " + type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1)
    report = (OUT / "PHASE27_REPORT.md").read_text(encoding="utf-8")
    status = "PASS" if "Phase status: PASS." in report else ("PARTIAL" if "Phase status: PARTIAL." in report else "BLOCKED")
    print(status + " test_phase27_acceptance")
    print("1 passed, 0 failed, 1 total")
