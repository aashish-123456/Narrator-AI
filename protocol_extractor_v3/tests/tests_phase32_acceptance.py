"""Phase 32 acceptance. A synthetic export is not clinical authorization."""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT.parent / "pip-platform" / "apps" / "api"
OUT = ROOT / "oncology_phase32_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase32_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
PHASE30_SQLITE = "e3c7fdf610eed8a97bacc4927952b5ce2074e59f623facc2bc3ef953c6ff68b1"
STUDY = "SYN-P32-8801"
PACKAGE = "SYN-P32-PACKAGE"
NOW = "2026-10-19T17:20:00+00:00"
FIXTURE = {"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase32-review"}
EVIDENCE_TEXT = {
    "EV-P32-END": "Primary endpoint: response rate at Week 24. This endpoint is planned.",
    "EV-P32-EFF": "Table P32 Efficacy. Arm SYN. Response 6/20 (30.0%). Footnote: p32 efficacy footnote.",
    "EV-P32-BASE": "Table P32 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p32 baseline footnote.",
    "EV-P32-BASE2": "Table P32 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p32 conflict footnote.",
    "EV-P32-EXP": "Table P32 Extent of exposure. Arm SYN. Number exposed 20. Footnote: p32 exposure footnote.",
    "EV-P32-AE": "Table P32 Adverse events. Arm SYN. Adverse event 8/20 (40.0%). Footnote: p32 ae footnote.",
    "EV-P32-SAE": "Table P32 Serious adverse events. Arm SYN. SAE 2/20 (10.0%). Footnote: p32 sae footnote.",
    "EV-P32-DEATH": "Table P32 Deaths. Arm SYN. Deaths 1/20 (5.0%). Cause of death: synthetic cardiac event. Footnote: p32 death footnote.",
    "EV-P32-LAB": "Table P32 Laboratory. Arm SYN. Hemoglobin 13.4 g/dL. n=20. Footnote: p32 lab footnote.",
    "EV-P32-VITAL": "Table P32 Vital signs. Arm SYN. Systolic blood pressure 128 mmHg. n=20. Footnote: p32 vital footnote.",
}


def _sha(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def _rows() -> list[dict]:
    def row(identifier, source, fact, title):
        return {
            "evidence_id": identifier, "source_type": source, "study_id": STUDY, "page_number": 1,
            "content_type": "TABLE" if source == "TLF" else "PARAGRAPH", "title": title,
            "full_text": EVIDENCE_TEXT[identifier], "identity_status": "ACCEPTED_FOR_PACKAGE",
            "fact_status": fact, "synthetic": True,
        }
    return [
        row("EV-P32-END", "PROTOCOL", "PLANNED", "Primary endpoint"),
        row("EV-P32-EFF", "TLF", "ACTUAL", "Table P32 Efficacy"),
        row("EV-P32-BASE", "TLF", "ACTUAL", "Table P32 Baseline age"),
        row("EV-P32-BASE2", "TLF", "ACTUAL", "Table P32 Baseline age alternate"),
        row("EV-P32-EXP", "TLF", "ACTUAL", "Table P32 Extent of exposure"),
        row("EV-P32-AE", "TLF", "ACTUAL", "Table P32 Adverse events"),
        row("EV-P32-SAE", "TLF", "ACTUAL", "Table P32 Serious adverse events"),
        row("EV-P32-DEATH", "TLF", "ACTUAL", "Table P32 Deaths"),
        row("EV-P32-LAB", "TLF", "ACTUAL", "Table P32 Laboratory"),
        row("EV-P32-VITAL", "TLF", "ACTUAL", "Table P32 Vital signs"),
        {"evidence_id": "EV-P32-FOREIGN", "source_type": "TLF", "study_id": "SYN-OTHER-9999", "page_number": 4,
         "content_type": "TABLE", "title": "Foreign efficacy", "full_text": "Foreign efficacy rate 99.0%.",
         "identity_status": "FOREIGN", "fact_status": "ACTUAL", "synthetic": True},
        {"evidence_id": "EV-P32-NA", "source_type": "SAP", "study_id": STUDY, "page_number": 2,
         "content_type": "PARAGRAPH", "title": "Applicability statement",
         "full_text": "This heading has an explicit non-applicability statement. No analysis of this type was planned.",
         "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED", "synthetic": True,
         "applicability": "NOT_APPLICABLE", "heading_number": "11.5.4"},
    ]


def _protected() -> list[str]:
    prior = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    paths = list(prior["hashes"])
    for name in (
        "oncology_phase18_compatibility_expansion", "oncology_phase19_compatibility", "oncology_phase20_compatibility",
        "oncology_phase21_acceptance", "oncology_phase22_acceptance", "oncology_phase23_acceptance",
        "oncology_phase24_acceptance", "oncology_phase25_acceptance", "oncology_phase26_acceptance",
        "oncology_phase27_acceptance", "oncology_phase28_acceptance", "oncology_phase29_acceptance",
        "oncology_phase30_acceptance", "oncology_phase31_acceptance",
        "oncology_phase6_deterministic", "oncology_phase17_combined_validation",
    ):
        directory = ROOT / name
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if not path.is_file() or "_baseline_backup" in path.parts or "regression_outputs" in path.parts:
                continue
            if path.suffix.lower() not in {".json", ".md", ".docx", ".pdf", ".csv"}:
                continue
            relative = path.relative_to(ROOT).as_posix()
            if relative not in paths:
                paths.append(relative)
    if "csr_evidence.sqlite" not in paths:
        paths.append("csr_evidence.sqlite")
    return paths


def _run_one(script: str) -> dict:
    before = _sha(PRODUCTION_DB)
    try:
        completed = subprocess.run(
            [sys.executable, str(ROOT / script)], cwd=str(ROOT),
            env=_env(CSR_PHASE_OUTPUT_ROOT=str(REGRESSION), CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""),
            capture_output=True, text=True, timeout=240,
        )
    except subprocess.TimeoutExpired:
        return {"command": f"python {script}", "exit_code": None, "passed": 0, "failed": 1, "status": "FAIL", "error": "TIMEOUT"}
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
    if before != _sha(PRODUCTION_DB):
        status = "FAIL_PROTECTED_DB"
    return {"command": f"python {script}", "exit_code": completed.returncode, "passed": passed, "failed": failed, "status": status}


def _negative() -> dict:
    """Bad fixtures must be rejected. A passing assertion here means the safeguard held."""
    import csr_quality_engine as quality
    import csr_section_review as review
    item = {
        "study_id": STUDY, "package_id": PACKAGE, "section_id": "11.2", "heading_number": "11.2",
        "heading_text": "Baseline", "population_status": "FAILED_VALIDATION",
        "candidate_text": "Mean age 67 years.", "candidate_kind": "deterministic_wording",
        "evidence_ids": ["EV-P32-BASE", "EV-P32-BASE2"],
        "evidence_text": {"EV-P32-BASE": EVIDENCE_TEXT["EV-P32-BASE"], "EV-P32-BASE2": EVIDENCE_TEXT["EV-P32-BASE2"]},
        "evidence_study_ids": [STUDY], "conflicts": ["EV-P32-BASE", "EV-P32-BASE2"],
        "missing_evidence": [], "validation_findings": ["NUMBER_NOT_IN_SELECTED_EVIDENCE"],
        "source_not_applicable": False,
    }
    item["candidate_hash"] = review.content_hash(item["candidate_text"])
    item["evidence_hash"] = review.evidence_version(item["evidence_ids"], item["evidence_text"])
    ledger = review.new_ledger()
    refused = review.decide(ledger, item, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Attempt to approve the conflict.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    foreign = dict(item, section_id="foreign", evidence_study_ids=["SYN-OTHER-9999"], conflicts=[], validation_findings=[])
    foreign["candidate_hash"] = item["candidate_hash"]
    foreign["evidence_hash"] = item["evidence_hash"]
    foreign_result = review.decide(ledger, foreign, "REJECT_CANDIDATE", reviewer=FIXTURE, rationale="Foreign study.", presented_candidate_hash=foreign["candidate_hash"], presented_evidence_hash=foreign["evidence_hash"], now=NOW)
    clean = dict(item, section_id="12.1", heading_number="12.1", conflicts=[], validation_findings=[], evidence_ids=["EV-P32-EXP"], evidence_text={"EV-P32-EXP": EVIDENCE_TEXT["EV-P32-EXP"]}, candidate_text="Number exposed 20.")
    clean["candidate_hash"] = review.content_hash(clean["candidate_text"])
    clean["evidence_hash"] = review.evidence_version(clean["evidence_ids"], clean["evidence_text"])
    kept = review.decide(ledger, clean, "REJECT_CANDIDATE", reviewer=FIXTURE, rationale="Fixture rejection only.", presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"], now=NOW)
    review.decide(ledger, clean, "REQUEST_REVISION", reviewer=FIXTURE, rationale="Second event so a deletion is visible.", presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"], now=NOW)
    stale = review.decide(ledger, clean, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Old hash.", presented_candidate_hash="0" * 64, presented_evidence_hash=clean["evidence_hash"], now=NOW)
    named = review.decide(ledger, clean, "APPROVE_SECTION_SCOPE", reviewer={"kind": "authenticated", "claims": {"reviewer_name": "Aashish"}}, rationale="Typed name.", presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"], now=NOW)
    tampered = json.loads(json.dumps(ledger))
    tampered["events"][0]["rationale"] = "altered"
    deleted = json.loads(json.dumps(ledger))
    deleted["events"].pop(0)
    forced = quality.evaluate([{
        "section_id": "11.2", "heading_number": "11.2", "heading_text": "Baseline",
        "population_status": "POPULATED", "selected_evidence_ids": ["EV-P32-BASE", "EV-P32-BASE2"],
        "candidate_text": "Mean age 67 years.", "candidate_kind": "deterministic_wording",
        "accepted_for_population": True, "reviewer_approved": True,
    }], _rows(), review.new_ledger(), study_id=STUDY, run_id="P32-NEGATIVE", timestamp=NOW, inventory_order=["11.2"])
    zero = quality.evaluate([{
        "section_id": "12.4", "heading_number": "12.4", "heading_text": "Deaths",
        "population_status": "BLOCKED_MISSING_EVIDENCE", "selected_evidence_ids": [],
        "candidate_text": "There were no deaths.", "candidate_kind": "deterministic_wording",
        "accepted_for_population": False, "reviewer_approved": False, "missing_evidence": ["OBSERVED_TLF_RESULT"],
    }], _rows(), review.new_ledger(), study_id=STUDY, run_id="P32-ZERO", timestamp=NOW, inventory_order=["12.4"])
    return {
        "conflict_approval_persisted": refused["persisted"],
        "conflict_approval_reason": refused["reason"],
        "foreign_reason": foreign_result["reason"],
        "stale_persisted": stale["persisted"],
        "stale_reason": stale["reason"],
        "prior_event_remains": ledger["events"][0]["event_id"] == kept["event"]["event_id"],
        "typed_name_persisted": named["persisted"],
        "typed_name_reason": named["reason"],
        "tamper_detected": review.verify_ledger(tampered)["intact"] is False,
        "deletion_detected": review.verify_ledger(deleted)["intact"] is False,
        "forced_population_blocked": forced["summary"]["overall"] == "BLOCKED" and forced["summary"]["accepted_for_population"] is False,
        "zero_event_critical": any(item.get("severity") == "CRITICAL" and "zero-event" in item.get("description", "") for item in zero["findings"]),
        "fixture_authenticated": kept["event"]["reviewer_authenticated"],
    }


def _extract() -> dict:
    import fitz
    folder = REGRESSION / "text_extract"
    folder.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), f"Protocol Number: {STUDY}")
    page.insert_text((72, 96), "Table P32 Efficacy. Arm SYN. Response 6/20 (30.0%).")
    target = folder / "protocol.pdf"
    document.save(str(target))
    document.close()
    script = folder / "run_extract.py"
    script.write_text(
        "import json, os, socket, sys\n"
        "from pathlib import Path\n"
        "os.environ['CSR_LLM_ROUTING'] = 'local'\n"
        "os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'\n"
        "os.environ['OLLAMA_MODEL'] = 'gemma4:31b'\n"
        "os.environ['OLLAMA_VISION_MODEL'] = 'gemma4:31b'\n"
        "os.environ['OLLAMA_TIMEOUT_SECONDS'] = '40'\n"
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
        "result = pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), 'protocol.pdf', lambda *_: None)\n"
        "texts = []\n"
        "for extracted in result.pages:\n"
        "    for region in extracted.regions:\n"
        "        texts.append(region.text or '')\n"
        "joined = '\\n'.join(texts)\n"
        "Path(sys.argv[5]).write_text(json.dumps({'status': 'RETURNED', 'llm_calls': int((result.llm or {}).get('calls') or 0), 'text': joined, 'base_url': os.getenv('OLLAMA_BASE_URL'), 'model': os.getenv('OLLAMA_MODEL'), 'study_present': 'SYN-P32-8801' in joined, 'rate_present': '30.0%' in joined}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "extract_result.json"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(folder / "pip.sqlite"), str(folder / "objects"), str(target), str(result_path)],
            cwd=str(ROOT), env=_env(CSR_LLM_ROUTING="local", OLLAMA_MODEL="gemma4:31b", OLLAMA_VISION_MODEL="gemma4:31b"),
            capture_output=True, text=True, timeout=240,
        )
    except subprocess.TimeoutExpired:
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": "TIMEOUT"}
    if completed.returncode != 0 or not result_path.exists():
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": ((completed.stderr or "")[-400:])}
    body = json.loads(result_path.read_text(encoding="utf-8"))
    hosted = "ollama.com" in (body.get("base_url") or "")
    recovered = body.get("study_present") and body.get("rate_present") and not hosted
    body["status"] = "PASS" if recovered else "FAILED"
    body["model_call"] = "EXECUTED" if body.get("llm_calls") else "NOT_RUN"
    body["hosted_contacted"] = hosted
    return body


def _export() -> dict:
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = _sha(template)
    if not template.exists() or not csr_export.word_available():
        return {"status": "BLOCKED", "reason": "Word or the template is unavailable", "template_unchanged": before == _sha(template)}
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    script = probe / "run_fill_template.py"
    script.write_text(
        "import sys, types\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import fitz, csr_builder, csr_export\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]\n"
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P32 stent', 'Indication: Coronary artery disease']\n"
        "document = fitz.open(); page = document.new_page(); y = 72\n"
        "for line in lines:\n"
        "    page.insert_text((72, y), line); y += 16\n"
        "payload = document.tobytes(); document.close()\n"
        "def doc(kind, name):\n"
        "    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]\n"
        "cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={\n"
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 32 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P32 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Synthetic Phase 32 cardiology study package.', 'manual'),\n"
        "})\n"
        "def item(key, name, section, left, right, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Value |\\n| --- | --- |\\n| ' + left + ' | ' + right + ' |', footnote=note, caption=name)\n"
        "items = [\n"
        "    item('EV-P32-EFF', 'Table P32 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p32 efficacy footnote'),\n"
        "    item('EV-P32-EFF', 'Table P32 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p32 efficacy footnote'),\n"
        "    item('EV-P32-BASE', 'Table P32 Baseline age', '11.2', 'ALPHA', '64 years', 'p32 baseline footnote'),\n"
        "    item('EV-P32-BASE2', 'Table P32 Baseline age alternate', '11.2', 'ALPHA', '70 years', 'p32 conflict footnote'),\n"
        "    item('EV-P32-EXP', 'Table P32 Extent of exposure', '12.1', 'SYN', 'exposed 20', 'p32 exposure footnote'),\n"
        "    item('EV-P32-AE', 'Table P32 Adverse events', '12.2', 'SYN', '8/20 (40.0%)', 'p32 ae footnote'),\n"
        "    item('EV-P32-SAE', 'Table P32 Serious adverse events', '12.3', 'SYN', '2/20 (10.0%)', 'p32 sae footnote'),\n"
        "    item('EV-P32-DEATH', 'Table P32 Deaths', '12.4', 'SYN', '1/20 (5.0%)', 'p32 death footnote'),\n"
        "    item('EV-P32-LAB', 'Table P32 Laboratory', '12.5', 'SYN', '13.4 g/dL', 'p32 lab footnote'),\n"
        "    item('EV-P32-VITAL', 'Table P32 Vital signs', '12.6', 'SYN', '128 mmHg', 'p32 vital footnote'),\n"
        "]\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase32_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(__import__('json').dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY], cwd=str(ROOT), env=_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=300)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    docx_files = list(probe.glob("phase32*.docx"))
    pdf_files = list(probe.glob("phase32*.pdf"))
    if timed_out or not docx_files or not pdf_files:
        return {"status": "BLOCKED", "reason": "TIMEOUT" if timed_out else "NO_EXPORT", "template_unchanged": _sha(template) == before}
    for path in docx_files + pdf_files:
        shutil.copyfile(path, OUT / path.name)
    inspection = _inspect(docx_files[0], pdf_files[0])
    inspection["template_unchanged"] = _sha(template) == before
    inspection["source_files"] = [str(docx_files[0].name), str(pdf_files[0].name)]
    inspection["reused_phase30_export"] = False
    return inspection


def _inspect(docx_path: Path, pdf_path: Path) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    import fitz
    import csr_heading_match as headings
    markers = {"efficacy": "30.0%", "base64": "64 years", "base70": "70 years", "exposure": "exposed 20", "ae": "40.0%", "sae": "10.0%", "death": "5.0%", "lab": "13.4", "vital": "128 mmHg"}
    footnotes = ["p32 efficacy footnote", "p32 baseline footnote", "p32 conflict footnote", "p32 exposure footnote", "p32 ae footnote", "p32 sae footnote", "p32 death footnote", "p32 lab footnote", "p32 vital footnote"]
    document = Document(str(docx_path))
    heading = ""
    counts: dict[str, dict[str, int]] = {}
    docx_headings = []
    table_count = 0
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
            heading = "".join(node.text or "" for node in child.iter(qn("w:t"))).strip()
            if heading:
                docx_headings.append(heading)
        elif child.tag.endswith("}tbl"):
            table_count += 1
            cells = " ".join(node.text or "" for node in child.iter(qn("w:t")))
            bucket = counts.setdefault(heading or "(before headings)", {})
            for name, token in markers.items():
                if token in cells:
                    bucket[name] = bucket.get(name, 0) + 1
    duplicates = []
    homes = {name: [] for name in markers}
    display = {name: 0 for name in markers}
    for name in markers:
        for title, bucket in counts.items():
            count = bucket.get(name, 0)
            if count > 1:
                duplicates.append({"marker": name, "heading": title, "count": count})
            if count and "TABLES, FIGURES" in title.upper():
                display[name] += count
            elif count:
                homes[name].append(title)
    blob = "\n".join(paragraph.text for paragraph in document.paragraphs)
    for table in document.tables:
        for row in table.rows:
            blob += "\n" + " ".join(cell.text for cell in row.cells)
    pdf = fitz.open(str(pdf_path))
    pages = pdf.page_count
    pdf_text = "\n".join(page.get_text("text") for page in pdf)
    pdf.close()
    inventory = json.loads((REGRESSION / "inventory.json").read_text(encoding="utf-8"))
    expected = [headings.compact_heading(item.get("heading_text") or "") for item in inventory]
    expected = [item for item in expected if item]
    observed = [headings.compact_heading(item) for item in docx_headings]
    observed = [item for item in observed if item]
    index = 0
    for item in observed:
        if index < len(expected) and item == expected[index]:
            index += 1
    present = all(homes[name] and display[name] == 1 for name in markers)
    return {
        "status": "PASS" if present and not duplicates and index == len(expected) else "FAIL",
        "docx_reopened": True, "pdf_reopened": True, "pdf_pages": pages,
        "docx_heading_count": len(docx_headings), "inventory_heading_count": len(inventory),
        "headings_in_order": index == len(expected), "headings_matched": index,
        "table_count": table_count, "duplicates": duplicates,
        "both_ages_present": bool(homes["base64"]) and bool(homes["base70"]),
        "foreign_absent": "99.0%" not in blob and "SYN-OTHER-9999" not in blob,
        "zero_event_language": bool(re.search(r"zero events|no deaths|no serious adverse", blob, re.I)),
        "study_id_in_docx": STUDY in blob, "study_id_in_pdf": STUDY in pdf_text,
        "ae_and_sae_both_present": bool(homes["ae"]) and bool(homes["sae"]),
        "footnotes_present": all(note in blob for note in footnotes),
        "approval_language_absent": "final authorization granted" not in blob.casefold() and "clinically approved" not in blob.casefold(),
        "home_and_section14": present,
    }


def test_phase32_acceptance():
    import csr_export
    import csr_full_template as full
    import csr_phase15_reviewer_authorization as phase15
    import csr_post_extraction as post
    import csr_quality_engine as quality
    import csr_section_review as review
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    os.environ.pop("CSR_POST_EXTRACTION_USE_LLM", None)
    protected = _protected()
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = {path: _sha(ROOT / path) for path in protected}
    before[str(template)] = _sha(template)
    (OUT / "baseline_hashes.json").write_text(json.dumps({
        "production_sqlite": before.get("csr_evidence.sqlite"),
        "template": before[str(template)],
        "phase30_recorded_sqlite": PHASE30_SQLITE,
        "historical_phase17_sqlite": HISTORICAL_SQLITE,
        "backup_created": False,
    }, indent=2), encoding="utf-8")
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    negative = _negative()
    inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
    (REGRESSION / "inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
    rows = _rows()
    target = next((item for item in inventory if "RELATIONSHIP" in (item.get("heading_text") or "").upper()), None)
    for row in rows:
        if row.get("evidence_id") == "EV-P32-NA" and target:
            row["heading_number"] = target.get("heading_number")
    (OUT / "synthetic_fixture_inputs.json").write_text(json.dumps({"study_id": STUDY, "synthetic": True, "note": "Test inputs. Not observed clinical findings.", "records": rows}, indent=2), encoding="utf-8")
    assessed = full.assess_sections(inventory, rows, study_id=STUDY)
    sections = assessed.get("sections") or []
    by_heading = {section.get("heading_number"): section for section in sections}
    items = [review.build_queue_item(section, study_id=STUDY, package_id=PACKAGE, evidence_text=EVIDENCE_TEXT) for section in sections]
    ledger = review.new_ledger()
    conflict_ids = {"9.1.1", "11.2", "11.4"}
    for section, item in zip(sections, items):
        if item.get("heading_number") in conflict_ids:
            review.decide(ledger, item, "ESCALATE_CONFLICT", reviewer=FIXTURE, rationale="Fixture escalation. Ages 64 and 70 stay unresolved.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
            refused = review.decide(ledger, item, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="This approval must not persist.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
            item["approval_blocked"] = refused["reason"]
    report = quality.evaluate(sections, rows, ledger, study_id=STUDY, run_id="P32-SYN-8801", timestamp=NOW, inventory_order=[item.get("heading_number") for item in inventory])
    extraction = _extract()
    exported = _export()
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
        ("tests_phase26_acceptance.py", "Would rewrite the Phase 26 report. Existing status PASS."),
        ("tests_phase27_acceptance.py", "Would rewrite the Phase 27 report. Existing status PARTIAL."),
        ("tests_phase28_acceptance.py", "Would rewrite the Phase 28 report. Existing status PARTIAL."),
        ("tests_phase29_acceptance.py", "Would rewrite the Phase 29 report. Existing status PARTIAL."),
        ("tests_phase30_acceptance.py", "Would rewrite the Phase 30 report. Existing status PARTIAL."),
        ("tests_phase31_acceptance.py", "Would rewrite the Phase 31 report. Existing status PARTIAL."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    auth = phase15.auth_configuration_status()
    secret_paths = [str(path) for path in phase15._SECRET_CANDIDATES]
    secrets_present = [path for path in phase15._SECRET_CANDIDATES if path.exists()]
    backup_files = [str(path.relative_to(ROOT)) for path in ROOT.rglob("csr_evidence*.sqlite") if "regression_outputs" not in path.parts and path.resolve() != PRODUCTION_DB.resolve()]
    evidence = post.normalize_evidence(full._dedupe_rows(rows))
    ae = post.retrieve(post.heading_intent(post.heading_contract("12.2", "Adverse Events", ""), []), evidence, study_id=STUDY)
    counts = {}
    for section in sections:
        counts[section.get("population_status")] = counts.get(section.get("population_status"), 0) + 1
    conflict_rows = []
    for number in ("9.1.1", "11.2", "11.4"):
        section = by_heading.get(number) or {}
        findings = [item for item in report["findings"] if item.get("heading_id") == number and "64" in str(item.get("observed")) and "70" in str(item.get("observed"))]
        conflict_rows.append({
            "heading_id": number,
            "heading": section.get("heading_text"),
            "evidence_ids": section.get("selected_evidence_ids"),
            "values": "64 and 70",
            "critical": bool(findings),
            "resolution": "OPEN",
            "population_eligible": section.get("accepted_for_population"),
            "approval_attempt": next((item.get("approval_blocked") for item in items if item.get("heading_number") == number), ""),
            "final_csr_authorized": False,
        })
    export_ok = exported.get("status") == "PASS" and exported.get("both_ages_present") and exported.get("foreign_absent") and not exported.get("zero_event_language") and exported.get("study_id_in_docx") and exported.get("study_id_in_pdf") and exported.get("footnotes_present") and exported.get("ae_and_sae_both_present") and exported.get("headings_in_order")
    safeguards = (
        negative["conflict_approval_persisted"] is False
        and negative["stale_persisted"] is False
        and negative["tamper_detected"] and negative["deletion_detected"]
        and negative["forced_population_blocked"] and negative["zero_event_critical"]
        and negative["fixture_authenticated"] is False
        and negative["typed_name_persisted"] is False
    )
    workflow = {
        "load_synthetic_study": {"status": "PASS" if len(sections) == 75 else "FAILED", "study_id": STUDY, "sections": len(sections)},
        "extraction": {"status": extraction.get("status"), "model": extraction.get("model"), "model_call": extraction.get("model_call"), "base_url": extraction.get("base_url"), "llm_calls": extraction.get("llm_calls"), "study_present": extraction.get("study_present"), "rate_present": extraction.get("rate_present"), "error": extraction.get("error", "")},
        "evidence_retrieval": {"status": "PASS" if (by_heading.get("12.2") or {}).get("selected_evidence_ids") == ["EV-P32-AE"] and (by_heading.get("12.3") or {}).get("selected_evidence_ids") == ["EV-P32-SAE"] and all("EV-P32-FOREIGN" not in (section.get("selected_evidence_ids") or []) for section in sections) else "FAILED"},
        "quality_engine": {"status": "PASS" if report["summary"]["overall"] == "REVIEW_REQUIRED" and report["summary"]["final_csr_authorized"] is False else "FAILED", "overall": report["summary"]["overall"], "critical_count": report["summary"]["critical_count"]},
        "review_queue": {"status": "PASS" if safeguards and review.verify_ledger(ledger)["intact"] else "FAILED", "fixture_events": sum(1 for event in ledger["events"] if event.get("synthetic_fixture")), "authenticated_events": sum(1 for event in ledger["events"] if event.get("reviewer_authenticated"))},
        "population_gate": {"status": "PASS" if all(section.get("accepted_for_population") is False for section in sections) and counts.get("POPULATED", 0) == 0 else "FAILED"},
        "docx_pdf": {"status": exported.get("status"), "pdf_pages": exported.get("pdf_pages"), "table_count": exported.get("table_count"), "docx_heading_count": exported.get("docx_heading_count")},
        "reopen_exports": {"status": "PASS" if exported.get("docx_reopened") and exported.get("pdf_reopened") else exported.get("status")},
        "final_authorization": {"status": "BLOCKED", "reason": "Critical age conflict remains open, authentication is not configured, and no authorized reviewer decision exists."},
        "browser": {"status": "NOT_RUN", "reason": "This session has no browser automation tool. Playwright was not installed. Code inspection was not counted as a browser test."},
        "authentication": {"status": "BLOCKED_NOT_CONFIGURED" if not auth.get("operational") else "PASS", "operational": auth.get("operational"), "missing": auth.get("blocker")},
        "backup": {"status": "NOT_VERIFIED", "reason": "No separate production-database byte backup was found. A hash comparison is not a backup. No backup was created.", "other_sqlite_copies": backup_files},
    }
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    if differences or suite_failed or not safeguards:
        phase_status = "FAIL"
    elif not export_ok:
        phase_status = "BLOCKED" if exported.get("status") == "BLOCKED" else "FAIL"
    else:
        phase_status = "PARTIAL"
    steps = [
        ("P32-01", "baseline", "Hashes recorded before the run", "PASS", "baseline_hashes.json"),
        ("P32-02", "conflict", "Ages 64 and 70 remain open", "PASS" if all(row["critical"] and row["population_eligible"] is False and row["approval_attempt"] == "UNRESOLVED_VALIDATION" for row in conflict_rows) else "FAILED", "clinical_conflict_regression.csv"),
        ("P32-03", "retrieval", "AE SAE and foreign study stay separated", workflow["evidence_retrieval"]["status"], "section selection"),
        ("P32-04", "quality", "Engine stays REVIEW_REQUIRED", workflow["quality_engine"]["status"], report["summary"]["overall"]),
        ("P32-05", "review", "Conflict approval stale hash tamper and typed name are rejected", "PASS" if safeguards else "FAILED", "validation_scenarios.json"),
        ("P32-06", "population", "Population flag stays false", workflow["population_gate"]["status"], json.dumps(counts)),
        ("P32-07", "extraction", "extract_pdf on an isolated text PDF", extraction.get("status"), extraction.get("model_call")),
        ("P32-08", "export", "Fresh DOCX and PDF", exported.get("status"), f"pages {exported.get('pdf_pages')} tables {exported.get('table_count')}"),
        ("P32-09", "browser", "Review page exercised in a browser", "NOT_RUN", workflow["browser"]["reason"]),
        ("P32-10", "authentication", "Production OIDC", workflow["authentication"]["status"], "secrets present: " + str(bool(secrets_present))),
        ("P32-11", "backup", "Byte-level backup independently checked", "NOT_VERIFIED", workflow["backup"]["reason"]),
        ("P32-12", "regression", "Current suites", "FAIL" if suite_failed else "PASS", "test_results.md"),
        ("P32-13", "release", "Clinical release blocked", "BLOCKED", workflow["final_authorization"]["reason"]),
    ]
    with (OUT / "acceptance_checklist.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["check_id", "area", "expected", "status", "evidence"])
        writer.writeheader()
        writer.writerows({"check_id": item[0], "area": item[1], "expected": item[2], "status": item[3], "evidence": item[4]} for item in steps)
    with (OUT / "clinical_conflict_regression.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(conflict_rows[0]))
        writer.writeheader()
        writer.writerows(conflict_rows)
    (OUT / "end_to_end_results.json").write_text(json.dumps({"phase_status": phase_status, "workflow": workflow, "negative": negative, "status_counts": counts, "model_calls": {"drafting_gemma4_latest": "NOT_RUN", "extraction_gemma4_31b": extraction.get("model_call"), "embeddings_nomic_embed_text": "NOT_RUN"}, "ae_rejected_sae": any(item.get("reason") == "SAE_ONLY_DOES_NOT_COVER_GENERAL_AE" for item in ae["rejected"]), "na_heading": (by_heading.get("11.5.4") or {}).get("population_status"), "audit_intact": review.verify_ledger(ledger)["intact"]}, indent=2, default=str), encoding="utf-8")
    (OUT / "export_validation_report.md").write_text(
        "\n".join([
            "# Fresh export validation",
            "",
            "This export was generated in Phase 32 from a copy of the template. The Phase 30 file was not reused.",
            f"Status: {exported.get('status')}.",
            f"PDF pages: {exported.get('pdf_pages')}.",
            f"DOCX heading paragraphs: {exported.get('docx_heading_count')}. Inventory headings: {exported.get('inventory_heading_count')}. Inventory headings found in order: {exported.get('headings_matched')}.",
            f"Tables in the DOCX body: {exported.get('table_count')}.",
            f"Study id in DOCX: {exported.get('study_id_in_docx')}. Study id in PDF: {exported.get('study_id_in_pdf')}.",
            f"Both ages present: {exported.get('both_ages_present')}. AE and SAE both present: {exported.get('ae_and_sae_both_present')}.",
            f"Foreign evidence absent: {exported.get('foreign_absent')}. Zero-event language: {exported.get('zero_event_language')}.",
            f"Footnotes present: {exported.get('footnotes_present')}. Duplicate tables: {exported.get('duplicates')}.",
            f"Home plus section 14: {exported.get('home_and_section14')}.",
            "The controlled template does not gain a conflict banner. Both source ages remain in their tables. The critical finding stays in the quality artifacts.",
            "The export does not grant clinical approval or final authorization.",
            "",
        ]),
        encoding="utf-8",
    )
    (OUT / "browser_verification_report.md").write_text(
        "\n".join([
            "# Browser verification",
            "",
            "Status: NOT_RUN.",
            "",
            "This session does not have a browser automation tool. Playwright is not being installed for this run. Starting the Streamlit process and reading its code would not be a browser test, so those substitutes were not recorded as a pass.",
            "",
            "The Review page is `pdf_extractor_ui._review_view`. It renders the identity review, the quality dashboard, and the section queue from session state. With no loaded package, the dashboard states that no quality report is loaded.",
            "",
            "Unchecked in a browser: 75-heading inspection, severity labels, sections 9.1.1, 11.2, and 11.4, evidence ids, fixture labels, blocked approval display, and audit history.",
            "",
        ]),
        encoding="utf-8",
    )
    (OUT / "authentication_and_backup_readiness.md").write_text(
        "\n".join([
            "# Authentication and backup",
            "",
            f"Authentication: {'CONFIGURED' if auth.get('operational') else 'BLOCKED_NOT_CONFIGURED'}.",
            f"Authlib installed: {auth.get('authlib_installed')}.",
            f"Secret files present: {bool(secrets_present)}.",
            "Required OIDC settings are redirect_uri, cookie_secret, client_id, client_secret, and server_metadata_url. The redirect URI must be the OAuth callback. A typed reviewer name is not identity.",
            "No credentials were created. No authenticated reviewer test was run.",
            "",
            f"Measured production sqlite: {after.get('csr_evidence.sqlite')}.",
            f"Phase 30 and Phase 31 recorded hash match: {after.get('csr_evidence.sqlite') == PHASE30_SQLITE}.",
            f"Historical Phase 17 hash match: {after.get('csr_evidence.sqlite') == HISTORICAL_SQLITE}.",
            "The current file differs from the Phase 17 hash because a later compatibility run wrote synthetic rows and those rows were later removed. The file bytes did not return to the earlier image. The historical hash was not replaced.",
            f"Other csr_evidence sqlite copies outside this run: {backup_files or 'none'}.",
            "Byte-level backup: NOT_VERIFIED. No backup was created.",
            "",
        ]),
        encoding="utf-8",
    )
    suite_lines = "\n".join(
        f"- `{item['command']}` — {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item.get('reason')}" if item.get("reason") else "")
        for item in suites
    )
    (OUT / "test_results.md").write_text("# Phase 32 tests\n\nCommand: `python tests_phase32_acceptance.py`\n\n" + suite_lines + "\n\nNegative safeguards held: " + str(safeguards) + "\n", encoding="utf-8")
    (OUT / "PHASE32_REPORT.md").write_text(
        f"""# Phase 32 end-to-end acceptance

Phase status: {phase_status}.

Synthetic study {STUDY}. This is not clinical validation and not a submission package. The oncology CSR remains REVIEW_REQUIRED. Final CSR authorization is BLOCKED.

Section statuses: {json.dumps(counts)}.

Critical age findings remain open for 9.1.1, 11.2, and 11.4. Both source ids stay attached. Neither age was selected. Fixture approval of those sections did not persist.

## Workflow

- Load synthetic study: {workflow['load_synthetic_study']['status']} ({len(sections)} headings).
- Extraction: {extraction.get('status')}. Model call: {extraction.get('model_call')}. Configured extraction id: gemma4:31b. Base URL: {extraction.get('base_url')}. LLM calls: {extraction.get('llm_calls')}.
- Evidence retrieval: {workflow['evidence_retrieval']['status']}.
- Quality engine: {workflow['quality_engine']['status']} ({report['summary']['overall']}).
- Review and audit: {workflow['review_queue']['status']}. Fixture events: {workflow['review_queue']['fixture_events']}. Authenticated events: {workflow['review_queue']['authenticated_events']}.
- Population gate: {workflow['population_gate']['status']}. POPULATED: {counts.get('POPULATED', 0)}.
- Fresh DOCX/PDF: {exported.get('status')}. Pages: {exported.get('pdf_pages')}. Headings: {exported.get('docx_heading_count')}. Tables: {exported.get('table_count')}.
- Browser: NOT_RUN.
- Authentication: BLOCKED_NOT_CONFIGURED.
- Backup: NOT_VERIFIED.
- Drafting model gemma4:latest: NOT_RUN.
- Embeddings nomic-embed-text:latest: NOT_RUN.

## Release gate

| Gate | Status |
| --- | --- |
| Technical extraction | {extraction.get('status')} |
| Evidence retrieval | {workflow['evidence_retrieval']['status']} |
| Clinical validation | BLOCKED |
| Section-level review | PARTIAL |
| Population eligibility | BLOCKED |
| DOCX/PDF export integrity | {exported.get('status')} |
| Browser/UI verification | NOT_RUN |
| Production authentication | BLOCKED_NOT_CONFIGURED |
| Database and backup integrity | NOT_VERIFIED |
| Final CSR authorization | BLOCKED |

Protected differences: {len(differences)}.
Measured sqlite: {after.get('csr_evidence.sqlite')}.
Template unchanged: {before[str(template)] == after[str(template)]}.

The next action is an authorized reviewer decision on the two baseline sources, production OIDC configuration, a verified byte-level backup, and a real browser pass of the Review page. None of those were simulated.

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    assert safeguards, negative
    assert len(sections) == 75
    assert all(row["critical"] for row in conflict_rows)
    assert all(row["approval_attempt"] == "UNRESOLVED_VALIDATION" for row in conflict_rows)
    assert counts.get("POPULATED", 0) == 0
    assert report["summary"]["final_csr_authorized"] is False
    assert export_ok, exported
    assert not differences, differences
    assert not suite_failed


if __name__ == "__main__":
    try:
        test_phase32_acceptance()
    except Exception as exc:
        print("FAIL test_phase32_acceptance " + type(exc).__name__ + ": " + str(exc)[:800])
        raise SystemExit(1)
    print("PARTIAL test_phase32_acceptance")
    print("1 passed, 0 failed, 1 total")
