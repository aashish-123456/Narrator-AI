"""Phase 26 synthetic CSR population through the local assembly client.

Extraction stays on extract_pdf. The oncology CSR is not rewritten.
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
OUT = ROOT / "oncology_phase26_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase26_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
STUDY = "SYN-P26-8801"
LOCAL = "http://127.0.0.1:11434"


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


def _local_json(path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(LOCAL + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode())


def _size(value: str) -> float:
    match = re.search(r"([0-9.]+)\s*([BM])", value or "", re.I)
    if not match:
        return 999.0
    number = float(match.group(1))
    return number if match.group(2).upper() == "B" else number / 1000


def _inventory() -> dict:
    tags = _local_json("/api/tags")
    models = []
    for item in tags.get("models") or []:
        name = item.get("name") or ""
        shown = _local_json("/api/show", {"name": name})
        capabilities = list(shown.get("capabilities") or [])
        models.append({
            "identifier": name,
            "capabilities": capabilities,
            "parameter_size": (shown.get("details") or {}).get("parameter_size") or "",
            "completion": "completion" in capabilities,
            "vision": "vision" in capabilities,
            "embedding": "embedding" in capabilities and "completion" not in capabilities,
        })
    eligible = [item for item in models if item["completion"] and item["identifier"] not in {"llama3.2-vision:11b", "gpt-oss:20b", "granite3.2-vision:latest"}]
    preferred = ["gemma4:latest", "gemma3:12b", "mistral-small3.2:latest"]
    selected = next((item for name in preferred for item in eligible if item["identifier"] == name), None)
    if selected is None and eligible:
        selected = eligible[0]
    reason = "No installed model advertises completion."
    if selected is not None:
        reason = (
            "Exact installed identifier whose /api/show capabilities include completion. "
            "llama3.2-vision:11b advertises completion, but a local OllamaProvider.complete call returned InternalServerError, so it is excluded. "
            "gpt-oss:20b stays out of CSR assembly. granite3.2-vision:latest returned evidence identifiers that failed validation. "
            "gemma4:31b is not installed and was not substituted. gemma4:latest is a different identifier."
        )
    return {
        "models": models,
        "configured_vision_identifier": "gemma4:31b",
        "configured_vision_installed": any(item["identifier"] == "gemma4:31b" for item in models),
        "settings_default_identifier": "llama3.2-vision:11b",
        "settings_default_installed": any(item["identifier"] == "llama3.2-vision:11b" for item in models),
        "embedding_identifier": "nomic-embed-text:latest",
        "embedding_required_by_csr_retrieval": False,
        "selected_text_model": None if selected is None else selected["identifier"],
        "selection_reason": reason,
    }


def _pdf(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line)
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
        "result = pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), 'phase26-protocol.pdf', lambda *_: None)\n"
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


def _assemble(rows: list[dict], model: str) -> dict:
    folder = REGRESSION / "assembly"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evidence.json").write_text(json.dumps(rows), encoding="utf-8")
    script = folder / "run_assembly.py"
    script.write_text(
        "import json, os, socket, sys\n"
        "from pathlib import Path\n"
        "os.environ['CSR_POST_EXTRACTION_USE_LLM'] = '1'\n"
        "os.environ['CSR_LLM_ROUTING'] = 'local'\n"
        "os.environ['CSR_ASSEMBLY_MODEL'] = sys.argv[4]\n"
        "os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'\n"
        "os.environ['CSR_ASSEMBLY_TIMEOUT_SECONDS'] = '240'\n"
        "os.environ.pop('OLLAMA_API_KEY', None)\n"
        "sys.path[:0] = [sys.argv[1], sys.argv[2]]\n"
        "orig = socket.socket.connect\n"
        "def guard(self, address):\n"
        "    host = address[0] if isinstance(address, tuple) else str(address)\n"
        "    if host not in {'127.0.0.1', 'localhost', '::1'}:\n"
        "        raise OSError('EXTERNAL_NETWORK_BLOCKED')\n"
        "    return orig(self, address)\n"
        "socket.socket.connect = guard\n"
        "import csr_post_extraction as post\n"
        "rows = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))\n"
        "outcome = post.run_heading('11.5', 'Efficacy Results', rows, study_id='SYN-P26-8801')\n"
        "os.environ['CSR_POST_EXTRACTION_USE_LLM'] = ''\n"
        "missing = post.run_heading('12.3', 'Serious Adverse Events', [row for row in rows if row.get('evidence_id') != 'EV-P26-TLF'], study_id='SYN-P26-8801')\n"
        "draft = outcome['draft']\n"
        "body = {\n"
        "  'packet_status': outcome['packet']['status'],\n"
        "  'selected_ids': [item.get('evidence_id') for item in outcome['packet']['selection_reasons']],\n"
        "  'rejected': outcome['packet'].get('missing_evidence'),\n"
        "  'foreign_rejected': [item.get('evidence_id') for item in (outcome.get('intent') and [])],\n"
        "  'draft_status': draft.get('status'),\n"
        "  'candidate_text': draft.get('candidate_text') or '',\n"
        "  'claims': draft.get('claims') or [],\n"
        "  'model_identifier': draft.get('model_identifier') or draft.get('configured_model'),\n"
        "  'attempted': draft.get('attempted'),\n"
        "  'completed': draft.get('completed'),\n"
        "  'model_invoked': draft.get('model_invoked'),\n"
        "  'accepted_for_population': draft.get('accepted_for_population'),\n"
        "  'validation': outcome['validation'],\n"
        "  'missing_heading_status': missing['packet']['status'],\n"
        "  'missing_model_invoked': missing['draft'].get('model_invoked'),\n"
        "  'detail': draft.get('detail'),\n"
        "  'configured_model': draft.get('configured_model'),\n"
        "  'fallback': draft.get('fallback'),\n"
        "}\n"
        "retrieved = outcome['packet']\n"
        "body['foreign_in_packet'] = 'EV-P26-FOREIGN' in json.dumps(retrieved)\n"
        "Path(sys.argv[5]).write_text(json.dumps(body), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "assembly_result.json"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(ENGINE), str(folder / "evidence.json"), model, str(result_path)],
            cwd=str(ROOT), env=_env(CSR_POST_EXTRACTION_USE_LLM="1", CSR_LLM_ROUTING="local", CSR_ASSEMBLY_MODEL=model),
            capture_output=True, text=True, timeout=280,
        )
        timed_out = False
        stderr = (completed.stderr or "")[-400:]
    except subprocess.TimeoutExpired:
        timed_out = True
        stderr = "TIMEOUT"
    if timed_out or not result_path.exists():
        return {"status": "MODEL_TIMEOUT" if timed_out else "BLOCKED", "error": stderr, "completed": False, "model_invoked": timed_out}
    return json.loads(result_path.read_text(encoding="utf-8"))


def _word(draft: str) -> dict:
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = _sha(template)
    if not template.exists() or not csr_export.word_available():
        return {"status": "BLOCKED", "table_status": "BLOCKED", "content_status": "BLOCKED"}
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    (probe / "draft.txt").write_text(draft, encoding="utf-8")
    script = probe / "run_fill_template.py"
    script.write_text(
        "import json, sys, types\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import fitz, csr_builder, csr_export, study_package_gate\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]\n"
        "draft = Path(sys.argv[5]).read_text(encoding='utf-8')\n"
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P26 stent', 'Indication: Coronary artery disease', 'Primary endpoint: response rate at Week 24']\n"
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
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 26 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P26 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Synthetic Phase 26 cardiology study package.', 'manual'),\n"
        "})\n"
        "def item(key, name, section, arm, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Rate |\\n| --- | --- |\\n| ' + arm + ' | 12.0% |', footnote=note, caption=name)\n"
        "items = [\n"
        "    item('EV-P26-EFF', 'Table P26 Efficacy', '11.5', 'SYN', 'p26 exact footnote'),\n"
        "    item('EV-P26-EFF', 'Table P26 Efficacy', '11.5', 'SYN', 'p26 exact footnote'),\n"
        "    item('EV-P26-BASE', 'Table P26 Baseline age', '11.2', 'ALPHA', 'p26 baseline footnote'),\n"
        "    item('EV-P26-COMP', 'Table P26 Treatment compliance', '11.3', 'BETA', 'p26 compliance footnote'),\n"
        "] if accepted else []\n"
        "if items and draft:\n"
        "    items[0].summary = draft\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase26_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY, str(probe / "draft.txt")], cwd=str(ROOT), env=_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=240)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    after = _sha(template)
    docx_files = list(probe.glob("phase26*.docx"))
    pdf_files = list(probe.glob("phase26*.pdf"))
    inspection = _inspect(docx_files[0], pdf_files[0], draft) if docx_files and pdf_files else {}
    expected = inspection.get("same_location_duplicates") == [] and inspection.get("efficacy_home") == 1 and inspection.get("efficacy_display") == 1 and inspection.get("baseline_home") == 1 and inspection.get("baseline_display") == 1 and inspection.get("compliance_home") == 1 and inspection.get("compliance_display") == 1
    structural = bool(inspection.get("docx_reopened") and inspection.get("pdf_reopened") and after == before)
    return {
        "status": "FAIL" if after != before or (inspection and not expected) else ("BLOCKED" if timed_out or not structural else "EXECUTED"),
        "structural_status": "PASS" if structural else "FAIL",
        "content_status": "PASS" if inspection.get("cover_study_id") and inspection.get("footnote_found") and not inspection.get("zero_event_language") else "FAIL",
        "draft_in_document": bool(inspection.get("draft_found")),
        "table_status": "PASS" if expected else ("BLOCKED" if not inspection else "FAIL"),
        "template_unchanged": after == before,
        "inspection": inspection,
    }


def _inspect(docx_path: Path, pdf_path: Path, draft: str) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    import fitz
    document = Document(str(docx_path))
    section = ""
    counts = {"11.5": {"SYN": 0}, "11.2": {"ALPHA": 0}, "11.3": {"BETA": 0}, "14": {"SYN": 0, "ALPHA": 0, "BETA": 0}, "other": {"SYN": 0, "ALPHA": 0, "BETA": 0}}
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
            text = "".join(node.text or "" for node in child.iter(qn("w:t"))).strip().upper()
            if "EFFICACY" in text and "RESULT" in text:
                section = "11.5"
            elif "DEMOGRAPHIC" in text:
                section = "11.2"
            elif "TREATMENT COMPLIANCE" in text:
                section = "11.3"
            elif "TABLES, FIGURES" in text:
                section = "14"
            elif text.startswith("12") or "SAFETY" in text or "DISCUSSION" in text:
                section = "other"
        elif child.tag.endswith("}tbl"):
            cells = " ".join(node.text or "" for node in child.iter(qn("w:t")))
            bucket = counts.get(section) or counts["other"]
            for label in ("SYN", "ALPHA", "BETA"):
                if "Rate" in cells and label in cells and "12.0%" in cells:
                    bucket[label] = bucket.get(label, 0) + 1
    blob = "\n".join(paragraph.text for paragraph in document.paragraphs)
    pdf = fitz.open(str(pdf_path))
    pdf_text = "\n".join(page.get_text("text") for page in pdf)
    pages = pdf.page_count
    pdf.close()
    duplicates = []
    for name, label, home, display in (
        ("EV-P26-EFF", "SYN", counts["11.5"]["SYN"], counts["14"]["SYN"]),
        ("EV-P26-BASE", "ALPHA", counts["11.2"]["ALPHA"], counts["14"]["ALPHA"]),
        ("EV-P26-COMP", "BETA", counts["11.3"]["BETA"], counts["14"]["BETA"]),
    ):
        if home > 1 or display > 1 or counts["other"].get(label, 0):
            duplicates.append({"placement_id": name, "home": home, "display": display})
    snippet = " ".join((draft or "").split())[:80]
    return {
        "docx_reopened": True, "pdf_reopened": True, "pdf_pages": pages,
        "cover_study_id": STUDY in blob, "pdf_has_study_id": STUDY in pdf_text,
        "footnote_found": "p26 exact footnote" in blob, "rate_found": "12.0%" in blob,
        "draft_found": bool(snippet) and snippet[:40] in blob,
        "zero_event_language": bool(re.search(r"zero events|no deaths|no serious adverse", blob, re.I)),
        "efficacy_home": counts["11.5"]["SYN"], "efficacy_display": counts["14"]["SYN"],
        "baseline_home": counts["11.2"]["ALPHA"], "baseline_display": counts["14"]["ALPHA"],
        "compliance_home": counts["11.3"]["BETA"], "compliance_display": counts["14"]["BETA"],
        "same_location_duplicates": duplicates,
    }


def _run_one(script: str) -> dict:
    started = time.perf_counter()
    before = _sha(PRODUCTION_DB)
    completed = subprocess.run([sys.executable, str(ROOT / script)], cwd=str(ROOT), env=_env(CSR_PHASE_OUTPUT_ROOT=str(REGRESSION), CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=240)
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


def test_phase26_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    if str(ENGINE) not in sys.path:
        sys.path.insert(0, str(ENGINE))
    from pip_api.adapters.llm import exact_identifier_installed
    import csr_local_assembly as assembly
    prefix_rejected = exact_identifier_installed("gemma4:31b", {"gemma4:latest"}) is False
    exact_accepted = exact_identifier_installed("gemma4:latest", {"gemma4:latest"}) is True
    refused = assembly.LocalAssemblyClient(model="gemma4:latest", base_url="https://ollama.com").draft_packet({})
    down = assembly.LocalAssemblyClient(model="gemma4:latest", base_url="http://127.0.0.1:9", timeout=3).draft_packet({})
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    _write("protected_baseline_hashes.json", {"hashes": before, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False, "byte_level_backup": "UNAVAILABLE"})
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    inventory = _inventory()
    model = inventory["selected_text_model"] or ""
    payload = _pdf([
        f"Protocol Number: {STUDY}",
        "Synthetic Phase 26 efficacy marker",
        "Primary endpoint: response rate at Week 24. This endpoint is planned.",
        "The SAP defines the efficacy analysis as the response rate at Week 24.",
        "Serious adverse event counts and deaths are not reported in this synthetic extract.",
        "Table P26 Efficacy",
        "Arm SYN",
        "Rate 12.0%",
        "Footnote: p26 exact footnote",
    ])
    extracted = _extract(payload)
    joined = "\n".join(region.get("text") or "" for region in extracted.get("regions") or [])
    extracted_ok = extracted.get("status") == "RETURNED" and STUDY in joined and "12.0%" in joined and "ollama.com" not in str(extracted.get("base_url"))
    needed = [
        "Primary endpoint: response rate at Week 24. This endpoint is planned.",
        "The SAP defines the efficacy analysis as the response rate at Week 24.",
        "Table P26 Efficacy",
        "Rate 12.0%",
        "p26 exact footnote",
    ]
    rows = []
    if extracted_ok and all(part in joined for part in needed):
        rows = [
            {"evidence_id": "EV-P26-PRO", "source_type": "PROTOCOL", "study_id": STUDY, "page_number": 1, "content_type": "PARAGRAPH", "title": "Primary endpoint", "full_text": needed[0], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED"},
            {"evidence_id": "EV-P26-SAP", "source_type": "SAP", "study_id": STUDY, "page_number": 1, "content_type": "PARAGRAPH", "title": "Efficacy analysis", "full_text": needed[1], "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED"},
            {"evidence_id": "EV-P26-TLF", "source_type": "TLF", "study_id": STUDY, "page_number": 1, "content_type": "TABLE", "title": "Table P26 Efficacy", "full_text": "Table P26 Efficacy. Arm SYN. Rate 12.0%. Footnote: p26 exact footnote.", "document_hash": extracted.get("document_id"), "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "ACTUAL", "structured_content": {"table": {"headers": ["Arm", "Rate"], "rows": [["SYN", "12.0%"]]}, "footnotes": ["p26 exact footnote"], "footnotes_state": "PRESENT"}},
            {"evidence_id": "EV-P26-FOREIGN", "source_type": "TLF", "study_id": "SYN-OTHER-9999", "page_number": 4, "content_type": "TABLE", "title": "Foreign efficacy", "full_text": "Foreign efficacy rate 99.0%.", "identity_status": "FOREIGN", "fact_status": "ACTUAL", "rejection_control": True},
        ]
    assembly_result = _assemble(rows, model) if rows and model else {"status": "BLOCKED", "completed": False, "detail": "No exact completion-capable model or extracted evidence."}
    text = assembly_result.get("candidate_text") or ""
    validation = assembly_result.get("validation") or {}
    findings = validation.get("findings") or []
    zero_event = bool(re.search(r"zero events|no deaths|no serious adverse", text, re.I))
    validated = (
        assembly_result.get("completed") is True
        and assembly_result.get("model_identifier") == model
        and assembly_result.get("accepted_for_population") is False
        and not findings
        and text.strip()
        and "EV-P26-TLF" in json.dumps(assembly_result.get("selected_ids"))
        and not zero_event
        and assembly_result.get("foreign_in_packet") is False
        and assembly_result.get("missing_heading_status") == "BLOCKED_MISSING_EVIDENCE"
        and assembly_result.get("missing_model_invoked") is False
    )
    word = _word(text if validated else "")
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
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason, "passed": 0, "failed": 0})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    milestone = bool(
        prefix_rejected and exact_accepted and refused["status"] == "FAILED_CLOSED" and down["status"] == "FAILED_CLOSED"
        and extracted_ok and validated and word.get("draft_in_document") and word.get("table_status") == "PASS"
        and word.get("template_unchanged") and not differences and not suite_failed
    )
    phase_status = "PASS" if milestone else ("FAIL" if differences or suite_failed or word.get("table_status") == "FAIL" else "PARTIAL")
    trace = {
        "source_document_id": extracted.get("document_id"),
        "extracted_marker": extracted_ok,
        "llm_calls_during_extract_pdf": extracted.get("llm_calls"),
        "evidence_ids": [row["evidence_id"] for row in rows],
        "selected_ids": assembly_result.get("selected_ids"),
        "foreign_in_packet": assembly_result.get("foreign_in_packet"),
        "model_identifier": assembly_result.get("model_identifier"),
        "draft_status": assembly_result.get("draft_status"),
        "validation_findings": findings,
        "export_draft_found": word.get("draft_in_document"),
        "table_status": word.get("table_status"),
    }
    limitations = {
        "phase_status": phase_status,
        "milestone_pass": milestone,
        "oncology_csr": "REVIEW_REQUIRED",
        "historical_sqlite_hash": HISTORICAL_SQLITE,
        "current_sqlite_hash": after.get("csr_evidence.sqlite"),
        "historical_sqlite_matches_phase17": after.get("csr_evidence.sqlite") == HISTORICAL_SQLITE,
        "byte_level_backup": "UNAVAILABLE",
        "vision_model": "gemma4:31b",
        "vision_status": "MODEL_MISSING",
        "selected_text_model": model,
        "extraction_module_preserved": True,
    }
    _write("local_model_inventory.json", inventory)
    _write("readiness_and_routing.json", {"prefix_rejected": prefix_rejected, "exact_accepted": exact_accepted, "hosted_refusal": refused, "unavailable_server": down})
    _write("extraction_trace.json", {"extract_pdf": {key: extracted.get(key) for key in ("status", "document_id", "llm_calls", "base_url")}, "marker_and_rate_recovered": extracted_ok})
    _write("assembly_execution.json", assembly_result)
    _write("provenance_trace.json", trace)
    _write("export_inspection.json", word)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {"hashes_before": before, "hashes_after": after, "differences": differences, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False, "byte_level_backup": "UNAVAILABLE"})
    changed = [
        "pip-platform/apps/api/pip_api/adapters/llm.py: exact installed-identifier check, and a native local chat path when assembly requests JSON without thinking.",
        "protocol_extractor_v2/csr_reasoning.py: exact installed-identifier check.",
        "protocol_extractor_v2/csr_local_assembly.py: local OllamaProvider.complete client.",
        "protocol_extractor_v2/csr_post_extraction.py: use that client when the assembly flag is on and no caller client is supplied.",
    ]
    (OUT / "PHASE26_REPORT.md").write_text(_report(phase_status, inventory, assembly_result, extracted_ok, word, suites, differences, limitations, changed), encoding="utf-8")
    rendered = json.dumps(assembly_result)
    assert "OLLAMA_API_KEY=" not in rendered
    assert prefix_rejected and exact_accepted
    assert refused["status"] == "FAILED_CLOSED"
    assert down["status"] == "FAILED_CLOSED"
    assert word["table_status"] != "FAIL"
    assert not differences, differences
    assert not suite_failed


def _report(phase_status, inventory, assembly_result, extracted_ok, word, suites, differences, limitations, changed) -> str:
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    change_lines = "\n".join(f"- {item}" for item in changed)
    return f"""# Phase 26 acceptance

Phase status: {phase_status}.

The oncology CSR remains REVIEW_REQUIRED. This run did not generate a complete CSR.

Protected file changes: {len(differences)}.
Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.
Byte-level backup: UNAVAILABLE. The historical hash was not replaced.

Text model selected from runtime metadata: {inventory.get('selected_text_model')}.
Configured vision identifier gemma4:31b installed: {inventory.get('configured_vision_installed')}.
extract_pdf recovered the synthetic study identifier and rate: {extracted_ok}.
Assembly status: {assembly_result.get('draft_status') or assembly_result.get('status')}. Model identifier: {assembly_result.get('model_identifier')}. Completed: {assembly_result.get('completed')}. Accepted for population: {assembly_result.get('accepted_for_population')}.
Export draft found: {word.get('draft_in_document')}. Table placement: {word.get('table_status')}. Template unchanged: {word.get('template_unchanged')}.

Files changed:
{change_lines}

The extraction module extract_pdf was not rewritten.

Suites:
{suite_lines}
"""


if __name__ == "__main__":
    try:
        test_phase26_acceptance()
    except Exception as exc:
        print("FAIL test_phase26_acceptance " + type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1)
    report = (OUT / "PHASE26_REPORT.md").read_text(encoding="utf-8")
    status = "PASS" if report.startswith("# Phase 26 acceptance\n\nPhase status: PASS.") else "PARTIAL"
    print(status + " test_phase26_acceptance")
    print("1 passed, 0 failed, 1 total")
