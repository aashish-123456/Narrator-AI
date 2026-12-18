"""Phase 24 checks. Synthetic fixtures, isolated database, no hosted model calls.

The oncology CSR is not rewritten. The Phase 17 database hash is not replaced.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase24_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase24_evidence_copy.sqlite"
PIP_DB = REGRESSION / "phase24_pip.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
STUDY = "SYN-P24-8801"
MARKER = "SYN-P24-8801 efficacy marker"
RATE = "12.0%"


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


def _env_name(key: str) -> str:
    env = ROOT.parent / ".env"
    if not env.exists():
        return ""
    for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _write(name: str, payload) -> None:
    (OUT / name).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _python_env(**extra) -> dict:
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [
        str(ROOT),
        str(ROOT.parent / "venv" / "Lib" / "site-packages"),
        environment.get("PYTHONPATH", ""),
    ]))
    environment.update(extra)
    return environment


def _placement_unit() -> dict:
    import csr_tlf_render_v4 as render
    import types
    efficacy = types.SimpleNamespace(key="EV-P24-EFF", evidence_id="EV-P24-EFF", name="Table P24 Efficacy", markdown="| Arm | Rate |\n| SYN | 12.0% |")
    repeat = types.SimpleNamespace(key="EV-P24-EFF", evidence_id="EV-P24-EFF", name="Table P24 Efficacy", markdown="| Arm | Rate |\n| SYN | 12.0% |")
    baseline = types.SimpleNamespace(key="EV-P24-BASE", evidence_id="EV-P24-BASE", name="Table P24 Baseline age", markdown="| Arm | Rate |\n| ALPHA | 12.0% |")
    compliance = types.SimpleNamespace(key="EV-P24-COMP", evidence_id="EV-P24-COMP", name="Table P24 Treatment compliance", markdown="| Arm | Rate |\n| BETA | 12.0% |")
    kept, dropped = render.unique_for_location([efficacy, repeat, baseline, compliance])
    ids = [render.placement_id(item) for item in kept]
    return {
        "scope": "unit test of unique_for_location",
        "kept_ids": ids,
        "dropped": dropped,
        "status": "PASS" if ids == ["EV-P24-EFF", "EV-P24-BASE", "EV-P24-COMP"] and len(dropped) == 1 else "FAIL",
    }


def _routing() -> dict:
    import csr_llm_routing as routing
    old = os.environ.get("CSR_LLM_ROUTING")
    old_url = os.environ.get("OLLAMA_BASE_URL")
    os.environ["CSR_LLM_ROUTING"] = "local"
    os.environ["OLLAMA_BASE_URL"] = "https://ollama.com"
    refused = routing.resolve_route("https://ollama.com", local_reachable=True)
    down = routing.resolve_route("http://127.0.0.1:11434", local_reachable=False)
    blocked = routing.hosted_call_blocked()
    if old is None:
        os.environ.pop("CSR_LLM_ROUTING", None)
    else:
        os.environ["CSR_LLM_ROUTING"] = old
    if old_url is None:
        os.environ.pop("OLLAMA_BASE_URL", None)
    else:
        os.environ["OLLAMA_BASE_URL"] = old_url
    reachable = False
    try:
        with socket.create_connection(("127.0.0.1", 11434), timeout=2):
            reachable = True
    except OSError:
        reachable = False
    bridge = (ROOT / "pip_bridge.py").read_text(encoding="utf-8")
    local_branch = bridge.split("elif _routing_mode == \"local\":", 1)[-1].split("import fitz", 1)[0]
    hosted_assignments = []
    for path in ROOT.glob("*.py"):
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if "ollama.com" in line:
                hosted_assignments.append(path.name + ":" + str(number))
    ok = (
        refused["status"] == "BLOCKED"
        and refused["fallback"] is None
        and down["status"] == "BLOCKED"
        and down["fallback"] is None
        and blocked is True
        and "ollama.com" not in local_branch
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "scope": "routing guard execution; not a live model call",
        "hosted_url_rejected": refused,
        "unavailable_local_endpoint": down,
        "hosted_call_blocked_when_base_url_is_hosted": blocked,
        "local_branch_assigns_hosted_url": "ollama.com" in local_branch,
        "hosted_url_mentions": hosted_assignments,
        "local_daemon_tcp_reachable": reachable,
        "prompt_sent": False,
        "inference_executed": False,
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


def _run_extract(payload: bytes, name: str) -> dict:
    folder = REGRESSION / name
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
        "os.environ['CSR_EXTRACTION_TRACE_PATH'] = sys.argv[6]\n"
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
        "    result = pip_bridge.extract_pdf(payload, sys.argv[7], lambda *_: None)\n"
        "    joined = []\n"
        "    for page in result.pages:\n"
        "        for region in page.regions:\n"
        "            joined.append(region.text or '')\n"
        "    text = '\\n'.join(joined)\n"
        "    body = {'status': 'RETURNED', 'page_count': result.page_count, 'marker_found': 'SYN-P24-8801 efficacy marker' in text, 'rate_found': '12.0%' in text, 'vision_marker_found': 'SYN-P24-VISION' in text, 'llm': result.llm, 'route': os.getenv('CSR_LLM_ROUTE_STATUS'), 'base_url': os.getenv('OLLAMA_BASE_URL'), 'configured_model': os.getenv('OLLAMA_MODEL', ''), 'document_id': result.document_id}\n"
        "except Exception as exc:\n"
        "    body = {'status': 'BLOCKED', 'error': type(exc).__name__ + ': ' + str(exc)[:400]}\n"
        "Path(sys.argv[5]).write_text(json.dumps(body, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "extract_result.json"
    trace_path = folder / "trace.json"
    database = folder / "pip.sqlite"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(database), str(folder / "objects"), str(folder / "fixture.pdf"), str(result_path), str(trace_path), name + ".pdf"],
            cwd=str(ROOT), env=_python_env(CSR_LLM_ROUTING="local"), capture_output=True, text=True, timeout=180,
        )
        timed_out = False
        stderr = (completed.stderr or "")[-400:]
    except subprocess.TimeoutExpired:
        timed_out = True
        stderr = "TIMEOUT"
    if timed_out or not result_path.exists():
        return {"status": "BLOCKED", "error": stderr or "NO_RESULT", "gemma_invoked": False}
    body = json.loads(result_path.read_text(encoding="utf-8"))
    if trace_path.exists():
        body["trace"] = json.loads(trace_path.read_text(encoding="utf-8"))
    calls = int((body.get("llm") or {}).get("calls") or 0)
    attempted = int(((body.get("trace") or {}).get("counts") or {}).get("gemma_attempted") or 0)
    body["configured_model"] = body.get("configured_model") or _env_name("OLLAMA_VISION_MODEL") or "gemma4:31b"
    body["model_invocation_attempted"] = attempted > 0 or calls > 0
    body["model_invocation_completed"] = calls > 0
    body["validated_model_output"] = False
    body["text_recovered_without_model"] = body.get("status") == "RETURNED" and calls == 0 and attempted == 0
    body["gemma_invoked"] = attempted > 0 or calls > 0
    return body


def _vision_gate(installed: list[str]) -> dict:
    configured = _env_name("OLLAMA_VISION_MODEL") or "gemma4:31b"
    names = {item.split()[0] for item in installed if item.strip()}
    if configured not in names:
        return {
            "status": "BLOCKED",
            "scope": "visual fixture was not sent because the configured vision model is not installed locally",
            "configured_model": configured,
            "installed_models": sorted(names),
            "model_invocation_attempted": False,
            "model_invocation_completed": False,
            "validated_model_output": False,
            "reason": "The application vision path is configured for " + configured + ". A different installed model was not substituted.",
        }
    from PIL import Image, ImageDraw
    image_path = REGRESSION / "vision.png"
    image = Image.new("RGB", (900, 280), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 40), "SYN-P24-VISION marker", fill="black")
    draw.text((40, 100), "Rate 12.0%", fill="black")
    image.save(image_path)
    import fitz
    document = fitz.open()
    page = document.new_page(width=900, height=280)
    page.insert_image(page.rect, filename=str(image_path))
    payload = document.tobytes()
    document.close()
    extracted = _run_extract(payload, "vision")
    extracted["configured_model"] = configured
    extracted["status"] = "PASS" if extracted.get("vision_marker_found") and extracted.get("model_invocation_completed") and "ollama.com" not in str(extracted.get("base_url")) else "BLOCKED"
    return extracted


def _installed_models() -> list[str]:
    try:
        completed = subprocess.run(["ollama", "list"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in (completed.stdout or "").splitlines()[1:] if line.strip()]


def _word() -> dict:
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    template_before = _sha(template)
    if not template.exists() or not csr_export.word_available():
        return {"status": "BLOCKED", "structural_status": "BLOCKED", "content_status": "BLOCKED", "table_status": "BLOCKED"}
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    script = probe / "run_fill_template.py"
    script.write_text(
        "import json, sys, types\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import fitz, csr_builder, csr_export, study_package_gate\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]\n"
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P24 stent', 'Indication: Coronary artery disease', 'Primary endpoint: response rate at Week 24']\n"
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
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 24 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P24 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Synthetic section text for Phase 24.', 'manual'),\n"
        "})\n"
        "def item(key, name, section, arm, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Rate |\\n| --- | --- |\\n| ' + arm + ' | 12.0% |', footnote=note, caption=name)\n"
        "items = [\n"
        "    item('EV-P24-EFF', 'Table P24 Efficacy', '11.5', 'SYN', 'p24 exact footnote'),\n"
        "    item('EV-P24-EFF', 'Table P24 Efficacy', '11.5', 'SYN', 'p24 exact footnote'),\n"
        "    item('EV-P24-BASE', 'Table P24 Baseline age', '11.2', 'ALPHA', 'p24 baseline footnote'),\n"
        "    item('EV-P24-COMP', 'Table P24 Treatment compliance', '11.3', 'BETA', 'p24 compliance footnote'),\n"
        "] if accepted else []\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase24_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'tlf_accepted': accepted, 'input_ids': ['EV-P24-EFF', 'EV-P24-EFF', 'EV-P24-BASE', 'EV-P24-COMP'], 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        subprocess.run(
            [sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY],
            cwd=str(ROOT), env=_python_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM="", CSR_INTELLIGENCE_USE_LLM=""),
            capture_output=True, text=True, timeout=240,
        )
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    template_after = _sha(template)
    result_path = probe / "word_result.json"
    payload = {"status": "BLOCKED", "error": "TIMEOUT"} if timed_out else (json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {"status": "BLOCKED", "error": "NO_RESULT"})
    docx_files = [path for path in probe.glob("*.docx") if path.name.startswith("phase24")]
    pdf_files = [path for path in probe.glob("*.pdf") if path.name.startswith("phase24")]
    inspection = _inspect(docx_files[0], pdf_files[0]) if docx_files and pdf_files else {}
    structural = bool(inspection.get("docx_reopened") and inspection.get("pdf_reopened") and inspection.get("heading_count", 0) > 0 and template_after == template_before)
    content = bool(inspection.get("cover_study_id") and inspection.get("title_found") and inspection.get("footnote_found") and not inspection.get("zero_event_language"))
    expected = inspection.get("same_location_duplicates") == [] and inspection.get("efficacy_home") == 1 and inspection.get("efficacy_display") == 1 and inspection.get("baseline_home") == 1 and inspection.get("compliance_home") == 1 and inspection.get("baseline_display") == 1 and inspection.get("compliance_display") == 1
    return {
        "status": "FAIL" if template_after != template_before or (inspection and not expected) else ("BLOCKED" if not structural else "EXECUTED"),
        "structural_status": "PASS" if structural else "FAIL",
        "content_status": "PASS" if content else "FAIL",
        "table_status": "PASS" if expected else ("BLOCKED" if not inspection else "FAIL"),
        "fill_template_called": True,
        "template_unchanged": template_after == template_before,
        "probe": payload,
        "inspection": inspection,
        "origin": "Section 11.5 and section 14 are different intended locations. The repeated EV-P24-EFF input is the same instance and is rendered once in each of those locations. EV-P24-BASE and EV-P24-COMP stay because their ids differ.",
    }


def _inspect(docx_path: Path, pdf_path: Path) -> dict:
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
            text = "".join(node.text or "" for node in child.iter(qn("w:t"))).strip()
            upper = text.upper()
            if "EFFICACY" in upper and "RESULT" in upper:
                section = "11.5"
            elif "DEMOGRAPHIC" in upper:
                section = "11.2"
            elif "TREATMENT COMPLIANCE" in upper:
                section = "11.3"
            elif "TABLES, FIGURES" in upper:
                section = "14"
            elif text and (upper.startswith("12") or "SAFETY" in upper or "DISCUSSION" in upper):
                section = "other"
        elif child.tag.endswith("}tbl"):
            cells = " ".join(node.text or "" for node in child.iter(qn("w:t")))
            bucket = counts.get(section) or counts["other"]
            for label in ("SYN", "ALPHA", "BETA"):
                if label in cells and "12.0%" in cells:
                    bucket[label] = bucket.get(label, 0) + 1
    blob = "\n".join(paragraph.text for paragraph in document.paragraphs)
    pdf = fitz.open(str(pdf_path))
    pdf_text = "\n".join(page.get_text("text") for page in pdf)
    pages = pdf.page_count
    pdf.close()
    duplicates = []
    for name, label, home, display in (
        ("EV-P24-EFF", "SYN", counts["11.5"]["SYN"], counts["14"]["SYN"]),
        ("EV-P24-BASE", "ALPHA", counts["11.2"]["ALPHA"], counts["14"]["ALPHA"]),
        ("EV-P24-COMP", "BETA", counts["11.3"]["BETA"], counts["14"]["BETA"]),
    ):
        if home > 1 or display > 1 or counts["other"].get(label, 0):
            duplicates.append({"placement_id": name, "home": home, "display": display, "other": counts["other"].get(label, 0)})
    return {
        "docx_reopened": True,
        "pdf_reopened": True,
        "pdf_pages": pages,
        "heading_count": sum(1 for paragraph in document.paragraphs if paragraph.style and paragraph.style.name.startswith("Heading")),
        "cover_study_id": STUDY in blob,
        "title_found": "Synthetic Phase 24 Cardiology Study" in blob,
        "footnote_found": "p24 exact footnote" in blob and "p24 baseline footnote" in blob and "p24 compliance footnote" in blob,
        "zero_event_language": bool(re.search(r"no (deaths|serious adverse events) (were )?observed|0 events", blob, re.I)),
        "efficacy_home": counts["11.5"]["SYN"],
        "efficacy_display": counts["14"]["SYN"],
        "baseline_home": counts["11.2"]["ALPHA"],
        "baseline_display": counts["14"]["ALPHA"],
        "compliance_home": counts["11.3"]["BETA"],
        "compliance_display": counts["14"]["BETA"],
        "same_location_duplicates": duplicates,
        "pdf_has_study_id": STUDY in pdf_text,
        "pdf_has_rate": RATE in pdf_text,
    }


def _ocr() -> dict:
    scanned = ROOT / "oncology_phase18_compatibility_expansion" / "fixtures" / "scanned.pdf"
    detected = False
    if scanned.exists():
        import csr_upload_service as upload
        report = upload.process_upload(scanned.read_bytes(), "scanned.pdf")
        detected = report.get("upload_disposition") == "review_required" or any(page.get("kind") == "IMAGE_ONLY" for page in report.get("pages") or [])
    return {
        "status": "BLOCKED",
        "ocr_executed": False,
        "scan_detected": detected,
        "fixture": str(scanned) if scanned.exists() else "MISSING",
        "tesseract_on_path": bool(shutil.which("tesseract")),
        "prerequisite": "A local tesseract binary on PATH, with English language data, is required. pytesseract is not installed. Scan detection is not OCR success. No hosted OCR service was called.",
    }


def _browser() -> dict:
    import csr_phase15_reviewer_authorization as phase15
    configuration = phase15.auth_configuration_status()
    return {
        "status": "BLOCKED_NOT_CONFIGURED" if not configuration.get("operational") else "BLOCKED_TOOL_UNAVAILABLE",
        "browser_tested": False,
        "oidc_operational": bool(configuration.get("operational")),
        "needed": "A browser automation tool and a .streamlit/secrets.toml OIDC registration whose roles include evidence_identity_reviewer.",
    }


def _shadow() -> dict:
    flag = os.getenv("CSR_POST_EXTRACTION_USE_LLM", "")
    source = (ROOT / "csr_post_extraction.py").read_text(encoding="utf-8")
    has_local_client = "OLLAMA_BASE_URL" in source and "def draft_section" in source
    return {
        "status": "BLOCKED",
        "assembly_flag": flag or "unset",
        "local_client_implemented": has_local_client,
        "live_invocation_count": 0,
        "injected_client_used": False,
        "reason": "CSR_POST_EXTRACTION_USE_LLM is unset, and draft_section calls only an injected client. No local assembly endpoint was invoked.",
    }


def _run_one(script: str) -> dict:
    started = time.perf_counter()
    before = _sha(PRODUCTION_DB)
    completed = subprocess.run(
        [sys.executable, str(ROOT / script)], cwd=str(ROOT),
        env=_python_env(CSR_PHASE_OUTPUT_ROOT=str(REGRESSION), CSR_EVIDENCE_DB=str(ISOLATED_DB)),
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


def test_phase24_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    configuration = {
        "csr_llm_routing.py": _sha(ROOT / "csr_llm_routing.py"),
        "requirements.txt": _sha(ROOT / "requirements.txt"),
    }
    _write("protected_baseline_hashes.json", {"hashes": before, "configuration": configuration, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False})
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    placement = _placement_unit()
    route = _routing()
    text_extract = _run_extract(_pdf([f"Protocol Number: {STUDY}", MARKER, "Table P24 Efficacy", "Arm SYN", f"Rate {RATE}", "Footnote: p24 exact footnote"]), "text")
    text_ok = text_extract.get("status") == "RETURNED" and text_extract.get("marker_found") and text_extract.get("rate_found") and text_extract.get("text_recovered_without_model") and "ollama.com" not in str(text_extract.get("base_url"))
    text_extract["acceptance"] = "PASS" if text_ok else ("FAIL" if text_extract.get("status") == "RETURNED" else "BLOCKED")
    installed = _installed_models()
    vision = _vision_gate(installed)
    word = _word()
    ocr = _ocr()
    browser = _browser()
    shadow = _shadow()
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
        ("tests_phase23_acceptance.py", "Output directory is fixed and would rewrite Phase 23 reports."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason, "passed": 0, "failed": 0})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    critical = route["status"] == "FAIL" or placement["status"] == "FAIL" or word["table_status"] == "FAIL" or differences or stopped or suite_failed
    phase_status = "FAIL" if critical else "PARTIAL"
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
        "vision_gate": vision.get("status"),
        "local_assembly": "BLOCKED",
        "ocr": "BLOCKED",
        "browser": browser["status"],
        "text_extract_acceptance": text_extract.get("acceptance"),
        "table_status": word.get("table_status"),
    }
    _write("extraction_execution_trace.json", {"text_pdf": text_extract.get("trace") or {}, "acceptance": text_extract.get("acceptance"), "marker_found": text_extract.get("marker_found"), "rate_found": text_extract.get("rate_found"), "scope": "pip_bridge.extract_pdf on a synthetic text-layer PDF"})
    _write("model_invocation_audit.json", {
        "configured_model": text_extract.get("configured_model"),
        "text_pdf": {key: text_extract.get(key) for key in ("status", "configured_model", "model_invocation_attempted", "model_invocation_completed", "validated_model_output", "text_recovered_without_model", "route", "base_url", "acceptance")},
        "vision": {key: vision.get(key) for key in ("status", "configured_model", "installed_models", "model_invocation_attempted", "model_invocation_completed", "validated_model_output", "reason", "route", "base_url")},
        "assembly": shadow,
    })
    _write("local_routing_safety_audit.json", route)
    _write("efficacy_table_placement_audit.json", {"unit": placement, "export": word})
    _write("docx_pdf_content_integrity.json", {"structural_status": word.get("structural_status"), "content_status": word.get("content_status"), "table_status": word.get("table_status"), "inspection": word.get("inspection"), "template_unchanged": word.get("template_unchanged")})
    _write("local_shadow_assembly_report.json", shadow)
    _write("ocr_capability_report.json", ocr)
    _write("browser_oidc_acceptance.json", browser)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {"hashes_before": before, "hashes_after": after, "differences": differences, "configuration": configuration, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False})
    (OUT / "PHASE24_REPORT.md").write_text(_report(phase_status, text_extract, vision, route, word, placement, suites, differences, limitations), encoding="utf-8")
    assert route["status"] != "FAIL"
    assert placement["status"] != "FAIL"
    assert word["table_status"] != "FAIL"
    assert not differences, differences
    assert not stopped
    assert not suite_failed
    assert "OLLAMA_API_KEY=" not in (OUT / "local_routing_safety_audit.json").read_text(encoding="utf-8")


def _report(phase_status, text_extract, vision, route, word, placement, suites, differences, limitations) -> str:
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    return f"""# Phase 24 acceptance

Phase status: {phase_status}.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED and was not rewritten.

Protected file changes during this run: {len(differences)}.
Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.
Byte-level restoration: UNVERIFIABLE. The historical hash was not replaced.

Boundaries:
- Text-layer extract_pdf: {text_extract.get('acceptance')} ({text_extract.get('status')}). Marker recovered: {text_extract.get('marker_found')}. Rate recovered: {text_extract.get('rate_found')}. Model invocation attempted: {text_extract.get('model_invocation_attempted')}. Completed: {text_extract.get('model_invocation_completed')}.
- Vision fixture: {vision.get('status')}. Configured model: {vision.get('configured_model')}.
- Local routing guard: {route.get('status')}. Local daemon TCP reachable: {route.get('local_daemon_tcp_reachable')}. No prompt was sent by the guard test.
- Table placement unit: {placement.get('status')}. Export table status: {word.get('table_status')}. Structural: {word.get('structural_status')}. Content: {word.get('content_status')}.
- Local assembly: BLOCKED. OCR: BLOCKED. Browser and OIDC: {limitations['browser']}.

{limitations['historical_difference']}

Suites:
{suite_lines}
"""


if __name__ == "__main__":
    try:
        test_phase24_acceptance()
    except Exception as exc:
        print("FAIL test_phase24_acceptance " + type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1)
    print("PARTIAL test_phase24_acceptance")
    print("1 passed, 0 failed, 1 total")
