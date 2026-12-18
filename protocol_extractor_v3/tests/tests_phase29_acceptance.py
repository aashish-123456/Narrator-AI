"""Phase 29 retrieval constraints, vision diagnosis, and readiness assessment.

The oncology CSR is not approved. accepted_for_population stays false.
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT.parent / "pip-platform" / "apps" / "api"
OUT = ROOT / "oncology_phase29_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase29_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
STUDY = "SYN-P29-8801"
MARKER = "SYN-P29-VISION-4419"
LOCAL = "http://127.0.0.1:11434"

EVIDENCE_TEXT = {
    "EV-P29-END": "Primary endpoint: response rate at Week 24. This endpoint is planned.",
    "EV-P29-EFF": "Table P29 Efficacy. Arm SYN. Response 6/20 (30.0%). Footnote: p29 efficacy footnote.",
    "EV-P29-BASE": "Table P29 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p29 baseline footnote.",
    "EV-P29-BASE2": "Table P29 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p29 conflict footnote.",
    "EV-P29-EXP": "Table P29 Extent of exposure. Arm SYN. Number exposed 20. Footnote: p29 exposure footnote.",
    "EV-P29-AE": "Table P29 Adverse events. Arm SYN. Adverse event 8/20 (40.0%). Footnote: p29 ae footnote.",
    "EV-P29-SAE": "Table P29 Serious adverse events. Arm SYN. SAE 2/20 (10.0%). Footnote: p29 sae footnote.",
    "EV-P29-DEATH": "Table P29 Deaths. Arm SYN. Deaths 1/20 (5.0%). Cause of death: synthetic cardiac event. Footnote: p29 death footnote.",
    "EV-P29-LAB": "Table P29 Laboratory. Arm SYN. Hemoglobin 13.4 g/dL. n=20. Footnote: p29 lab footnote.",
    "EV-P29-VITAL": "Table P29 Vital signs. Arm SYN. Systolic blood pressure 128 mmHg. n=20. Footnote: p29 vital footnote.",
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


def _write(name: str, payload) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _rows() -> list[dict]:
    def row(identifier, source, fact, title):
        return {
            "evidence_id": identifier, "source_type": source, "study_id": STUDY, "page_number": 1,
            "content_type": "TABLE" if source == "TLF" else "PARAGRAPH", "title": title,
            "full_text": EVIDENCE_TEXT[identifier], "identity_status": "ACCEPTED_FOR_PACKAGE",
            "fact_status": fact, "synthetic": True, "synthetic_study": STUDY,
        }
    return [
        row("EV-P29-END", "PROTOCOL", "PLANNED", "Primary endpoint"),
        row("EV-P29-EFF", "TLF", "ACTUAL", "Table P29 Efficacy"),
        row("EV-P29-BASE", "TLF", "ACTUAL", "Table P29 Baseline age"),
        row("EV-P29-BASE2", "TLF", "ACTUAL", "Table P29 Baseline age alternate"),
        row("EV-P29-EXP", "TLF", "ACTUAL", "Table P29 Extent of exposure"),
        row("EV-P29-AE", "TLF", "ACTUAL", "Table P29 Adverse events"),
        row("EV-P29-SAE", "TLF", "ACTUAL", "Table P29 Serious adverse events"),
        row("EV-P29-DEATH", "TLF", "ACTUAL", "Table P29 Deaths"),
        row("EV-P29-LAB", "TLF", "ACTUAL", "Table P29 Laboratory"),
        row("EV-P29-VITAL", "TLF", "ACTUAL", "Table P29 Vital signs"),
        {"evidence_id": "EV-P29-FOREIGN", "source_type": "TLF", "study_id": "SYN-OTHER-9999", "page_number": 4,
         "content_type": "TABLE", "title": "Foreign efficacy", "full_text": "Foreign efficacy rate 99.0%.",
         "identity_status": "FOREIGN", "fact_status": "ACTUAL", "synthetic": True, "rejection_control": True},
        {"evidence_id": "EV-P29-AE", "source_type": "TLF", "study_id": STUDY, "page_number": 1, "content_type": "TABLE",
         "title": "Table P29 Adverse events duplicate", "full_text": EVIDENCE_TEXT["EV-P29-AE"],
         "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "ACTUAL", "synthetic": True},
        {"evidence_id": "EV-P29-NA", "source_type": "SAP", "study_id": STUDY, "page_number": 2,
         "content_type": "PARAGRAPH", "title": "Applicability statement",
         "full_text": "This heading has an explicit non-applicability statement. No analysis of this type was planned.",
         "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED", "synthetic": True,
         "applicability": "NOT_APPLICABLE", "heading_number": "9.5.2"},
    ]


def _selected(number: str, title: str, rows: list[dict]) -> dict:
    import csr_full_template as full
    import csr_post_extraction as post
    evidence = post.normalize_evidence(full._dedupe_rows(rows))
    contract = post.heading_contract(number, title, "")
    intent = post.heading_intent(contract, [])
    retrieved = post.retrieve(intent, evidence, study_id=STUDY)
    packet = post.evidence_packet(contract, intent, retrieved)
    return {
        "domain": contract.get("domain"),
        "selected": [item.get("evidence_id") for item in packet.get("tables") or []],
        "rejected": retrieved.get("rejected") or [],
        "conflicts": full.conflicting_tables(packet),
        "packet_status": packet.get("status"),
        "packet": packet,
    }


def _unit() -> dict:
    import csr_full_template as full
    import csr_heading_match as matcher
    import csr_post_extraction as post
    rows = _rows()
    ae = _selected("12.2", "Adverse Events", rows)
    sae = _selected("12.3", "Serious Adverse Events and Other Significant Adverse Events", rows)
    death = _selected("12.4", "Deaths", rows)
    labs = _selected("12.5", "Clinical Laboratory Evaluation", rows)
    vitals = _selected("12.6", "Vital Signs, Physical Findings and Other Observations Related to Safety", rows)
    exposure = _selected("12.1", "Extent of Exposure", rows)
    efficacy = _selected("11.5", "Efficacy Results and Tabulations of Patient Data", rows)
    baseline = _selected("11.2", "Demographic and Other Baseline Characteristics", rows)
    assert ae["selected"] == ["EV-P29-AE"], ae
    assert "EV-P29-SAE" not in ae["selected"]
    assert any(item.get("reason") == "SAE_ONLY_DOES_NOT_COVER_GENERAL_AE" and item.get("evidence_id") == "EV-P29-SAE" for item in ae["rejected"])
    assert sae["selected"] == ["EV-P29-SAE"], sae
    assert "EV-P29-AE" not in sae["selected"]
    assert death["selected"] == ["EV-P29-DEATH"], death
    assert labs["selected"] == ["EV-P29-LAB"], labs
    assert vitals["selected"] == ["EV-P29-VITAL"], vitals
    assert exposure["selected"] == ["EV-P29-EXP"], exposure
    assert efficacy["selected"] == ["EV-P29-EFF"], efficacy
    assert "EV-P29-FOREIGN" not in efficacy["selected"]
    assert set(baseline["selected"]) == {"EV-P29-BASE", "EV-P29-BASE2"}
    assert baseline["conflicts"] is True
    covered = dict(rows[6])
    covered["evidence_id"] = "EV-P29-SAE-COVERS-AE"
    covered["covers_general_adverse_events"] = True
    covered["full_text"] = "Table P29 Serious adverse events. This table also reports general adverse events 8/20 (40.0%)."
    covered_rows = [row for row in rows if row["evidence_id"] != "EV-P29-AE"] + [covered]
    covered_ae = _selected("12.2", "Adverse Events", covered_rows)
    assert "EV-P29-SAE-COVERS-AE" in covered_ae["selected"]
    headings = [
        {"section_id": "s-ae", "heading_number": "12.2", "heading_text": "ADVERSE EVENTS (AE's)", "order": 1},
        {"section_id": "s-base", "heading_number": "11.2", "heading_text": "DEMOGRAPHIC AND OTHER BASELINE CHARACTERISTICS", "order": 2},
        {"section_id": "s-na", "heading_number": "9.5.2", "heading_text": "DRUG DOSE AND RELATIONSHIP TO RESPONSE", "order": 3},
        {"section_id": "s-eff", "heading_number": "11.5", "heading_text": "EFFICACYRESULTS AND TABULATIONS OF PATIENT DATA", "order": 4},
    ]
    os.environ.pop("CSR_POST_EXTRACTION_USE_LLM", None)
    assessed = full.assess_sections(headings, rows, study_id=STUDY)
    by_id = {section["section_id"]: section for section in assessed["sections"]}
    assert by_id["s-ae"]["selected_evidence_ids"].count("EV-P29-AE") == 1
    assert "EV-P29-SAE" not in by_id["s-ae"]["selected_evidence_ids"]
    assert by_id["s-base"]["conflicts"]
    assert by_id["s-base"]["model_invoked"] is False
    assert by_id["s-na"]["population_status"] == "NOT_APPLICABLE"
    assert by_id["s-na"]["accepted_for_population"] is False
    assert by_id["s-na"]["reviewer_approved"] is False
    assert by_id["s-eff"]["match_confidence"] == "NUMBER_AND_COMPACT"
    assert "EV-P29-EFF" in by_id["s-eff"]["selected_evidence_ids"]
    assert "EV-P29-FOREIGN" not in by_id["s-eff"]["selected_evidence_ids"]
    assert "EV-P29-NA" not in by_id["s-eff"]["selected_evidence_ids"]
    packet = efficacy["packet"]
    os.environ["CSR_POST_EXTRACTION_USE_LLM"] = "1"
    try:
        class _Client:
            def draft_packet(self, _packet):
                return {"status": "CANDIDATE", "completed": True, "attempted": True,
                        "candidate_text": "Observed rate 30.0% for Arm SYN.",
                        "claims": [{"text": "Observed rate 30.0% for Arm SYN.", "evidence_ids": ["EV-P29-EFF"]}]}
        draft = post.draft_section(packet, client=_Client())
    finally:
        os.environ.pop("CSR_POST_EXTRACTION_USE_LLM", None)
    validation = post.validate_candidate(packet, draft)
    assert draft["accepted_for_population"] is False
    assert validation["eligible_for_population"] is False
    assert validation["human_review_required"] is True
    assert validation["csr_status"] == "REVIEW_REQUIRED"
    assert not validation["findings"]
    missing = _selected("12.4", "Deaths", [row for row in rows if row["evidence_id"] != "EV-P29-DEATH"])
    assert missing["packet_status"] == "BLOCKED_MISSING_EVIDENCE"
    assert missing["selected"] == []
    for text in EVIDENCE_TEXT.values():
        assert matcher.percentage_conflicts(text) == []
    return {
        "ae_selected": ae["selected"], "sae_selected": sae["selected"], "death_selected": death["selected"],
        "lab_selected": labs["selected"], "vital_selected": vitals["selected"], "exposure_selected": exposure["selected"],
        "efficacy_selected": efficacy["selected"], "baseline_conflict": True,
        "duplicate_collapsed": by_id["s-ae"]["selected_evidence_ids"].count("EV-P29-AE") == 1,
        "not_applicable": by_id["s-na"]["population_status"],
        "validated_candidate_accepted_for_population": draft["accepted_for_population"],
        "reviewer_approved": False,
        "gate_rule": "draft_section forces accepted_for_population false. Validation keeps human_review_required and does not approve the CSR.",
    }


def _gate_table(unit: dict) -> list[dict]:
    return [
        {"case": "Complete matching validated synthetic evidence", "accepted_for_population": False, "status": "REVIEW_REQUIRED", "result": "A validated candidate remains unapproved."},
        {"case": "Missing required evidence", "accepted_for_population": False, "status": "BLOCKED_MISSING_EVIDENCE", "result": "Deaths without a death record stay blocked."},
        {"case": "Conflicting source values", "accepted_for_population": False, "status": "REVIEW_REQUIRED", "result": "Baseline ages 64 and 70 stay unresolved and are not sent to the model."},
        {"case": "Foreign-study evidence", "accepted_for_population": False, "status": "REJECTED", "result": "SYN-OTHER-9999 is rejected before selection."},
        {"case": "Validated candidate without reviewer approval", "accepted_for_population": unit["validated_candidate_accepted_for_population"], "status": "REVIEW_REQUIRED", "result": unit["gate_rule"]},
        {"case": "Duplicate evidence retrieved multiple times", "accepted_for_population": False, "status": "ONE_ROW", "result": "The repeated adverse-event id is kept once."},
        {"case": "Explicit evidence of non-applicability", "accepted_for_population": False, "status": unit["not_applicable"], "result": "The source statement is recorded and is not approval."},
    ]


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
        ROOT / "oncology_phase27_acceptance",
        ROOT / "oncology_phase28_acceptance",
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
        y += 14
    payload = document.tobytes()
    document.close()
    return payload


def _marker_png() -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (1600, 400), "white")
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 72)
    except Exception:
        font = ImageFont.load_default()
    ImageDraw.Draw(image).text((40, 140), MARKER, fill="black", font=font)
    folder = REGRESSION / "vision"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "marker.png"
    image.save(path, "PNG")
    return path.read_bytes()


def _extract(payload: bytes, filename: str, model: str, trace_name: str) -> dict:
    folder = REGRESSION / trace_name
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    target.write_bytes(payload)
    script = folder / "run_extract.py"
    script.write_text(
        "import json, os, socket, sys\n"
        "from pathlib import Path\n"
        "os.environ['CSR_LLM_ROUTING'] = 'local'\n"
        "os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'\n"
        "os.environ['OLLAMA_MODEL'] = sys.argv[6]\n"
        "os.environ['OLLAMA_VISION_MODEL'] = sys.argv[6]\n"
        "os.environ['OLLAMA_TIMEOUT_SECONDS'] = '800' if sys.argv[5].lower().endswith('.png') else '40'\n"
        "os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).as_posix()\n"
        "os.environ['STORAGE_ROOT'] = sys.argv[3]\n"
        "os.environ['CSR_EXTRACTION_TRACE_PATH'] = sys.argv[7]\n"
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
        "result = pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), sys.argv[5], lambda *_: None)\n"
        "texts = []\n"
        "for page in result.pages:\n"
        "    for region in page.regions:\n"
        "        texts.append(region.text or '')\n"
        "Path(sys.argv[8]).write_text(json.dumps({'status': 'RETURNED', 'document_id': result.document_id, 'llm_calls': int((result.llm or {}).get('calls') or 0), 'text': '\\n'.join(texts), 'base_url': os.getenv('OLLAMA_BASE_URL'), 'model': os.getenv('OLLAMA_MODEL')}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "extract_result.json"
    trace_path = folder / "trace.json"
    timeout = 900 if filename.lower().endswith(".png") else 1200
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(folder / "pip.sqlite"), str(folder / "objects"), str(target), filename, model, str(trace_path), str(result_path)],
            cwd=str(ROOT), env=_env(CSR_LLM_ROUTING="local", OLLAMA_MODEL=model, OLLAMA_VISION_MODEL=model),
            capture_output=True, text=True, timeout=timeout,
        )
        error = (completed.stderr or "")[-400:]
        code = completed.returncode
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT", "model": model, "text": "", "error": "TIMEOUT"}
    if code != 0 or not result_path.exists():
        return {"status": "BLOCKED", "model": model, "text": "", "error": error}
    body = json.loads(result_path.read_text(encoding="utf-8"))
    body["trace_present"] = trace_path.exists()
    return body


def _vision_direct(image: bytes) -> dict:
    """One local chat call. This is not the extraction pipeline."""
    import base64
    import urllib.request
    payload = {
        "model": "gemma4:31b", "stream": False, "think": False,
        "messages": [{"role": "user", "content": "Read the text in the image. Reply with that text only.", "images": [base64.b64encode(image).decode()]}],
        "options": {"num_predict": 40, "num_ctx": 4096},
    }
    request = urllib.request.Request(LOCAL + "/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=480) as response:
            body = json.loads(response.read().decode())
        text = ((body.get("message") or {}).get("content") or "")
        return {
            "status": "RETURNED", "model": body.get("model") or "gemma4:31b", "endpoint": LOCAL,
            "elapsed_seconds": round(time.perf_counter() - started, 1), "returned_text": text,
            "marker_present": MARKER in text, "hosted": False,
        }
    except Exception as exc:
        return {
            "status": type(exc).__name__, "model": "gemma4:31b", "endpoint": LOCAL,
            "elapsed_seconds": round(time.perf_counter() - started, 1), "returned_text": "",
            "marker_present": False, "hosted": False, "error": str(exc)[:300],
        }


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
        "os.environ['CSR_ASSEMBLY_TIMEOUT_SECONDS'] = '90'\n"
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
        "result = full.assess_sections(headings, rows, study_id='SYN-P29-8801')\n"
        "Path(sys.argv[5]).write_text(json.dumps(result), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "assembly_result.json"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(ENGINE), str(folder / "headings.json"), str(folder / "evidence.json"), str(result_path)],
            cwd=str(ROOT), env=_env(CSR_POST_EXTRACTION_USE_LLM="1", CSR_LLM_ROUTING="local", CSR_ASSEMBLY_MODEL="gemma4:latest"),
            capture_output=True, text=True, timeout=1100,
        )
        error = (completed.stderr or "")[-400:]
        code = completed.returncode
    except subprocess.TimeoutExpired:
        return {"status": "MODEL_TIMEOUT", "sections": [], "model_calls": [], "error": "TIMEOUT"}
    if code != 0 or not result_path.exists():
        return {"status": "BLOCKED", "sections": [], "model_calls": [], "error": error}
    return json.loads(result_path.read_text(encoding="utf-8"))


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
    efficacy = ""
    for section in sections:
        text = section.get("candidate_text") or ""
        cited = json.dumps(section.get("claims") or [])
        if section.get("model_completed") and not section.get("validation_findings") and "30.0%" in text and "EV-P29-EFF" in cited:
            efficacy = text
            break
    (probe / "drafts.json").write_text(json.dumps({"efficacy": efficacy}), encoding="utf-8")
    script = probe / "run_fill_template.py"
    script.write_text(
        "import json, sys, types\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import fitz, csr_builder, csr_export\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]\n"
        "drafts = json.loads(Path(sys.argv[5]).read_text(encoding='utf-8'))\n"
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P29 stent', 'Indication: Coronary artery disease']\n"
        "document = fitz.open(); page = document.new_page(); y = 72\n"
        "for line in lines:\n"
        "    page.insert_text((72, y), line); y += 16\n"
        "payload = document.tobytes(); document.close()\n"
        "def doc(kind, name):\n"
        "    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]\n"
        "cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={\n"
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 29 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P29 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Synthetic Phase 29 cardiology study package.', 'manual'),\n"
        "})\n"
        "def item(key, name, section, left, right, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Value |\\n| --- | --- |\\n| ' + left + ' | ' + right + ' |', footnote=note, caption=name)\n"
        "items = [\n"
        "    item('EV-P29-EFF', 'Table P29 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p29 efficacy footnote'),\n"
        "    item('EV-P29-EFF', 'Table P29 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p29 efficacy footnote'),\n"
        "    item('EV-P29-BASE', 'Table P29 Baseline age', '11.2', 'ALPHA', '64 years', 'p29 baseline footnote'),\n"
        "    item('EV-P29-BASE2', 'Table P29 Baseline age alternate', '11.2', 'ALPHA', '70 years', 'p29 conflict footnote'),\n"
        "    item('EV-P29-EXP', 'Table P29 Extent of exposure', '12.1', 'SYN', 'exposed 20', 'p29 exposure footnote'),\n"
        "    item('EV-P29-AE', 'Table P29 Adverse events', '12.2', 'SYN', '8/20 (40.0%)', 'p29 ae footnote'),\n"
        "    item('EV-P29-SAE', 'Table P29 Serious adverse events', '12.3', 'SYN', '2/20 (10.0%)', 'p29 sae footnote'),\n"
        "    item('EV-P29-DEATH', 'Table P29 Deaths', '12.4', 'SYN', '1/20 (5.0%)', 'p29 death footnote'),\n"
        "    item('EV-P29-LAB', 'Table P29 Laboratory', '12.5', 'SYN', '13.4 g/dL', 'p29 lab footnote'),\n"
        "    item('EV-P29-VITAL', 'Table P29 Vital signs', '12.6', 'SYN', '128 mmHg', 'p29 vital footnote'),\n"
        "]\n"
        "if drafts.get('efficacy'):\n"
        "    items[0].summary = drafts['efficacy']\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase29_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        subprocess.run(
            [sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY, str(probe / "drafts.json")],
            cwd=str(ROOT), env=_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""),
            capture_output=True, text=True, timeout=300,
        )
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    docx_files = list(probe.glob("phase29*.docx"))
    pdf_files = list(probe.glob("phase29*.pdf"))
    inspection = _inspect(docx_files[0], pdf_files[0], efficacy) if docx_files and pdf_files else {}
    return {
        "status": "BLOCKED" if timed_out or not inspection else ("EXECUTED" if inspection.get("table_status") == "PASS" else "FAIL"),
        "table_status": inspection.get("table_status", "BLOCKED"),
        "template_unchanged": _sha(template) == before,
        "inspection": inspection,
        "efficacy_draft": efficacy,
    }


def _inspect(docx_path: Path, pdf_path: Path, efficacy: str) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    import fitz
    markers = {
        "efficacy": "30.0%", "base64": "64 years", "base70": "70 years", "exposure": "exposed 20",
        "ae": "40.0%", "sae": "10.0%", "death": "5.0%", "lab": "13.4", "vital": "128 mmHg",
    }
    document = Document(str(docx_path))
    heading = ""
    counts: dict[str, dict[str, int]] = {}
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
        elif child.tag.endswith("}tbl"):
            cells = " ".join(node.text or "" for node in child.iter(qn("w:t")))
            bucket = counts.setdefault(heading or "(before headings)", {})
            for name, token in markers.items():
                if token in cells:
                    bucket[name] = bucket.get(name, 0) + 1
    duplicates = []
    homes = {}
    display = {}
    for name in markers:
        homes[name] = []
        display[name] = 0
        for title, bucket in counts.items():
            count = bucket.get(name, 0)
            if count > 1:
                duplicates.append({"marker": name, "heading": title, "count": count})
            if count and "TABLES, FIGURES" in title.upper():
                display[name] += count
            elif count:
                homes[name].append(title)
    blob = "\n".join(paragraph.text for paragraph in document.paragraphs)
    pdf = fitz.open(str(pdf_path))
    pdf_text = "\n".join(page.get_text("text") for page in pdf)
    pages = pdf.page_count
    pdf.close()
    present = all(homes[name] and display[name] == 1 for name in markers)
    snippet = " ".join((efficacy or "").split())[:40]
    return {
        "docx_reopened": True, "pdf_reopened": True, "pdf_pages": pages,
        "table_status": "PASS" if present and not duplicates else "FAIL",
        "duplicates": duplicates, "homes": homes, "display": display,
        "cover_study_id": STUDY in blob, "pdf_has_study_id": STUDY in pdf_text,
        "conflict_not_collapsed": bool(homes["base64"]) and bool(homes["base70"]),
        "foreign_absent": "99.0%" not in blob and "SYN-OTHER-9999" not in blob,
        "zero_event_language": bool(re.search(r"zero events|no deaths|no serious adverse", blob, re.I)),
        "efficacy_draft_found": bool(snippet) and snippet in blob,
        "footnote_found": "p29 efficacy footnote" in blob,
        "ae_and_sae_both_present": bool(homes["ae"]) and bool(homes["sae"]),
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


def _installed(name: str) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(LOCAL + "/api/tags", timeout=8) as response:
            body = json.loads(response.read().decode())
    except Exception:
        return False
    return any((item.get("name") or "") == name for item in body.get("models") or [])


def test_phase29_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    if str(ENGINE) not in sys.path:
        sys.path.insert(0, str(ENGINE))
    unit = _unit()
    gate = _gate_table(unit)
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    drafting_installed = _installed("gemma4:latest")
    vision_installed = _installed("gemma4:31b")
    embed_installed = _installed("nomic-embed-text:latest")
    try:
        inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
        inventory_error = ""
    except Exception as exc:
        inventory = []
        inventory_error = type(exc).__name__ + ": " + str(exc)[:300]
    lines = [f"Protocol Number: {STUDY}", "Synthetic Phase 29 marker", *EVIDENCE_TEXT.values()]
    extracted = _extract(_pdf(lines), "phase29-protocol.pdf", "gemma4:31b", "text_extract")
    image = _marker_png()
    direct = _vision_direct(image) if vision_installed else {"status": "MODEL_MISSING", "model": "gemma4:31b", "returned_text": "", "marker_present": False, "endpoint": LOCAL}
    vision = _extract(image, "phase29-vision.png", "gemma4:31b", "vision") if vision_installed else {"status": "MODEL_MISSING", "model": "gemma4:31b", "text": "", "llm_calls": 0, "base_url": None}
    joined = extracted.get("text") or ""
    extracted_ok = extracted.get("status") == "RETURNED" and STUDY in joined and all(part in joined for part in ("30.0%", "64 years", "70 years", "40.0%", "10.0%", "5.0%", "13.4", "128 mmHg", "exposed 20")) and "ollama.com" not in str(extracted.get("base_url"))
    rows = _rows() if extracted_ok else []
    if rows and inventory:
        target = next((item for item in inventory if "RELATIONSHIP" in (item.get("heading_text") or "").upper()), None)
        for row in rows:
            if row.get("evidence_id") == "EV-P29-NA" and target:
                row["heading_number"] = target.get("heading_number")
    assessed = _assess(inventory, rows) if inventory and rows and drafting_installed else {"sections": [], "model_calls": [], "model_calls_completed": 0, "error": inventory_error or "Drafting model or extracted evidence was not ready."}
    sections = assessed.get("sections") or []
    recovered = MARKER in (vision.get("text") or "")
    if not vision_installed:
        vision_status = "MODEL_MISSING"
    elif vision.get("status") == "TIMEOUT":
        vision_status = "TIMEOUT"
    elif "ollama.com" in str(vision.get("base_url")):
        vision_status = "FAILED_CLOSED"
    elif vision.get("model") not in {None, "gemma4:31b"}:
        vision_status = "WRONG_MODEL"
    elif recovered and int(vision.get("llm_calls") or 0) > 0:
        vision_status = "RECOVERED"
    elif int(vision.get("llm_calls") or 0) > 0:
        vision_status = "NOT_RECOVERED"
    else:
        vision_status = "NO_LOCAL_CALL"
    phase28_reason = "The Phase 28 pipeline call ran for about 704 seconds and returned no parseable page text. The fixture used the default tiny bitmap font. A successful chat reply is not extraction."
    word = _word(sections) if sections else {"status": "BLOCKED", "table_status": "BLOCKED", "template_unchanged": True, "inspection": {}}
    inspection = word.get("inspection") or {}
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
        ("tests_phase27_acceptance.py", "Would rewrite the Phase 27 acceptance report. The existing report status is PARTIAL."),
        ("tests_phase28_acceptance.py", "Would rewrite the Phase 28 acceptance report. The existing report status is PARTIAL."),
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
    ae_sections = [section for section in sections if section.get("heading_number", "").startswith("12.2")]
    sae_sections = [section for section in sections if section.get("heading_number", "").startswith("12.3")]
    ae_clean = all("EV-P29-SAE" not in (section.get("selected_evidence_ids") or []) for section in ae_sections) if ae_sections else False
    sae_distinct = all("EV-P29-SAE" in (section.get("selected_evidence_ids") or []) and "EV-P29-AE" not in (section.get("selected_evidence_ids") or []) for section in sae_sections) if sae_sections else False
    foreign_selected = any("EV-P29-FOREIGN" in (section.get("selected_evidence_ids") or []) for section in sections)
    accepted_any = any(section.get("accepted_for_population") for section in sections)
    reviewer_any = any(section.get("reviewer_approved") for section in sections)
    order_ok = [section.get("order") for section in sections] == list(range(1, len(sections) + 1)) if sections else False
    efficacy_section = next((section for section in sections if section.get("heading_number") == "11.5"), {})
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    retrieval_ok = ae_clean and sae_distinct and "EV-P29-EFF" in (efficacy_section.get("selected_evidence_ids") or []) and not foreign_selected
    technical = (
        len(inventory) == 75 and extracted_ok and len(sections) == 75 and order_ok and retrieval_ok
        and not accepted_any and not reviewer_any and word.get("table_status") == "PASS"
        and word.get("template_unchanged") and inspection.get("foreign_absent") and not inspection.get("zero_event_language")
        and inspection.get("conflict_not_collapsed") and inspection.get("ae_and_sae_both_present")
        and drafting_installed and not differences and not suite_failed
    )
    if differences or suite_failed or word.get("table_status") == "FAIL" or inspection.get("zero_event_language") or inspection.get("foreign_absent") is False or (sections and not retrieval_ok):
        phase_status = "FAIL"
    elif technical and counts.get("POPULATED", 0) == 75 and vision_status == "RECOVERED":
        phase_status = "PASS"
    elif technical:
        phase_status = "PARTIAL"
    else:
        phase_status = "BLOCKED"
    root_cause = {
        "failure": "Phase 28 general adverse-event headings selected EV-P28-SAE together with EV-P28-AE.",
        "cause": "TLF retrieval treated the heading word 'adverse' as sufficient, and the adverse-event accept pattern matches the phrase inside 'serious adverse events'. The two different rates were then recorded as a numeric conflict.",
        "repair": "A general adverse-event heading now requires general adverse-event language or covers_general_adverse_events. An SAE-only table is rejected with SAE_ONLY_DOES_NOT_COVER_GENERAL_AE. SAE, death, laboratory, vital-sign, exposure, and efficacy headings require their own explicit label.",
        "unit": unit,
    }
    _write("ae_sae_root_cause.json", root_cause)
    _write("retrieval_tests.json", unit)
    _write("vision_diagnostic.json", {"phase28": {"status": "NOT_RECOVERED", "reason": phase28_reason, "llm_calls": 1, "validated_output": False, "elapsed_ms": 704258.9}, "direct_local_call": direct, "extraction": {"status": vision_status, "result": {key: vision.get(key) for key in ("status", "model", "base_url", "llm_calls", "error")}, "marker_in_extracted_text": recovered}, "models": {"extraction": "gemma4:31b", "drafting": "gemma4:latest", "embedding": "nomic-embed-text:latest", "embedding_installed": embed_installed}})
    _write("population_gate_truth_table.json", {"rule": unit["gate_rule"], "cases": gate, "reviewer_approval_required_before_population": True})
    _write("section_inventory.json", {"template": str(template), "read_only": True, "heading_count": len(inventory), "headings": inventory})
    _write("section_coverage.json", {"section_count": len(sections), "status_counts": counts, "sections": sections})
    _write("synthetic_evidence.json", {"study_id": STUDY, "synthetic": True, "records": rows})
    _write("provenance_trace.json", {"study_id": STUDY, "source_document_id": extracted.get("document_id"), "text_model": extracted.get("model"), "drafting_model": "gemma4:latest", "model_calls": assessed.get("model_calls"), "foreign_selected": foreign_selected})
    _write("export_inspection.json", word)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    limitations = {
        "phase_status": phase_status, "oncology_csr": "REVIEW_REQUIRED", "retrieval_correct": retrieval_ok,
        "text_extraction": extracted_ok, "vision_status": vision_status, "population_gate_passed": accepted_any,
        "reviewer_approval": reviewer_any, "clinical_approval": False, "populated": counts.get("POPULATED", 0),
        "historical_sqlite_hash": HISTORICAL_SQLITE, "current_sqlite_hash": after.get("csr_evidence.sqlite"),
        "historical_sqlite_matches_phase17": after.get("csr_evidence.sqlite") == HISTORICAL_SQLITE,
        "byte_level_backup": "UNAVAILABLE", "template_unchanged": word.get("template_unchanged"),
    }
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {"differences": differences, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False, "byte_level_backup": "UNAVAILABLE"})
    changed = [
        "protocol_extractor_v2/csr_post_extraction.py: section evidence labels reject an SAE-only table from a general adverse-event heading.",
        "protocol_extractor_v2/csr_full_template.py: an explicit non-applicability record is recorded and is not approval.",
        "protocol_extractor_v2/tests_phase29_acceptance.py: synthetic readiness run.",
    ]
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    (OUT / "PHASE29_REPORT.md").write_text(
        f"""# Phase 29 readiness assessment

Phase status: {phase_status}.

Synthetic study {STUDY}. The oncology CSR remains REVIEW_REQUIRED. Technical execution is separate from clinical approval.

Retrieval correctness: {retrieval_ok}. General adverse-event headings did not select the SAE-only table: {ae_clean}. Serious-adverse-event headings kept the SAE table distinct: {sae_distinct}.
Text extraction: {extracted_ok}. Model: {extracted.get('model')}.
Vision extraction: {vision_status}. Direct local call marker present: {direct.get('marker_present')}. Extracted page text contains the marker: {recovered}.
Population gate: accepted_for_population for any section: {accepted_any}. Reviewer approval: {reviewer_any}.
DOCX/PDF export: {word.get('status')}. Table placement: {word.get('table_status')}. Template unchanged: {word.get('template_unchanged')}.
Section coverage: {len(sections)} of {len(inventory)}. Order preserved: {order_ok}. Status counts: {json.dumps(counts)}.
Regression testing: suite failure: {suite_failed}.
Production data and template integrity: protected differences {len(differences)}. Current sqlite hash matches Phase 17: {limitations['historical_sqlite_matches_phase17']}.
Backup status: UNAVAILABLE. The historical hash was not replaced.
Clinical review and approval: none. POPULATED: {counts.get('POPULATED', 0)}.

Heading 11.5 selected: {efficacy_section.get('selected_evidence_ids')}. Match: {efficacy_section.get('match_confidence')}.
Drafting model: gemma4:latest. Installed: {drafting_installed}. Calls completed: {assessed.get('model_calls_completed')}.
Embedding model configured separately: nomic-embed-text:latest. Installed: {embed_installed}. It is not the CSR retrieval model.
Foreign evidence absent from the export: {inspection.get('foreign_absent')}. Baseline conflict retained: {inspection.get('conflict_not_collapsed')}. Adverse and serious rates both present: {inspection.get('ae_and_sae_both_present')}.
PDF pages: {inspection.get('pdf_pages')}.

Files changed:
{chr(10).join('- ' + item for item in changed)}

extract_pdf was not rewritten.

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    assert "OLLAMA_API_KEY=" not in json.dumps(assessed)
    assert not differences, differences
    assert not suite_failed
    assert word.get("table_status") != "FAIL"
    assert inspection.get("foreign_absent") is not False
    assert not inspection.get("zero_event_language")
    if sections:
        assert retrieval_ok


if __name__ == "__main__":
    try:
        test_phase29_acceptance()
    except Exception as exc:
        print("FAIL test_phase29_acceptance " + type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1)
    report = (OUT / "PHASE29_REPORT.md").read_text(encoding="utf-8")
    if "Phase status: PASS." in report:
        status = "PASS"
    elif "Phase status: PARTIAL." in report:
        status = "PARTIAL"
    else:
        status = "BLOCKED"
    print(status + " test_phase29_acceptance")
    print("1 passed, 0 failed, 1 total")

