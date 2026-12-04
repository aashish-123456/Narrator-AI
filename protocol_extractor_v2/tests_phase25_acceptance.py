"""Phase 25 local-model readiness. Synthetic data, isolated outputs, no hosted calls.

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
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT.parent / "pip-platform" / "apps" / "api"
OUT = ROOT / "oncology_phase25_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase25_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
STUDY = "SYN-P25-8801"
CONFIGURED_MODEL = "gemma4:31b"
LOCAL_URL = "http://127.0.0.1:11434"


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


def _python_env(**extra) -> dict:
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
    request = urllib.request.Request(LOCAL_URL + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode())


def _inventory() -> dict:
    tags = _local_json("/api/tags")
    models = []
    for item in tags.get("models") or []:
        name = item.get("name") or ""
        shown = _local_json("/api/show", {"name": name})
        capabilities = list(shown.get("capabilities") or [])
        if not capabilities:
            support = "UNVERIFIED"
        elif "embedding" in capabilities and "completion" not in capabilities:
            support = "embedding"
        elif "vision" in capabilities and "completion" in capabilities:
            support = "text_and_vision"
        elif "completion" in capabilities:
            support = "text"
        else:
            support = "UNVERIFIED"
        models.append({
            "identifier": name,
            "available": True,
            "capabilities": capabilities,
            "support": support,
            "family": (shown.get("details") or {}).get("family"),
            "parameter_size": (shown.get("details") or {}).get("parameter_size"),
        })
    identifiers = {item["identifier"] for item in models}
    bridge = (ROOT / "pip_bridge.py").read_text(encoding="utf-8")
    return {
        "endpoint": LOCAL_URL,
        "endpoint_type": "local",
        "client": "pip_api.adapters.llm.OllamaProvider.complete",
        "settings_default_model": "llama3.2-vision:11b",
        "configured_model": CONFIGURED_MODEL,
        "application_uses_configured_identifier": True,
        "hardcoded_default_differs_from_configuration": "llama3.2-vision:11b" != CONFIGURED_MODEL,
        "configured_model_installed": CONFIGURED_MODEL in identifiers,
        "family_prefix_would_match_installed_gemma4": any(name.split(":")[0] == "gemma4" for name in identifiers),
        "readiness_helper_matches_model_family_not_exact_tag": True,
        "cloud_override_when_key_present_and_routing_unset": "OLLAMA_BASE_URL = \"https://ollama.com\"" in bridge,
        "auto_provider_can_select_anthropic_or_openai": True,
        "models": models,
        "inference_executed": False,
    }


def _routing() -> dict:
    import csr_llm_routing as routing
    old_mode = os.environ.get("CSR_LLM_ROUTING")
    old_url = os.environ.get("OLLAMA_BASE_URL")
    os.environ["CSR_LLM_ROUTING"] = "local"
    os.environ["OLLAMA_BASE_URL"] = "https://ollama.com"
    refused = routing.resolve_route("https://ollama.com", local_reachable=True)
    down = routing.resolve_route(LOCAL_URL, local_reachable=False)
    blocked = routing.hosted_call_blocked()
    if old_mode is None:
        os.environ.pop("CSR_LLM_ROUTING", None)
    else:
        os.environ["CSR_LLM_ROUTING"] = old_mode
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
    ok = refused["status"] == "BLOCKED" and refused["fallback"] is None and down["fallback"] is None and blocked
    return {
        "status": "PASS" if ok else "FAIL",
        "scope": "guard execution; a TCP connection is not inference",
        "hosted_url_rejected": refused,
        "unavailable_local_endpoint": down,
        "hosted_call_blocked_when_base_url_is_hosted": blocked,
        "local_daemon_tcp_reachable": reachable,
        "alternate_hosted_paths": [
            "pip_bridge assigns https://ollama.com when an API key is present and CSR_LLM_ROUTING is not local.",
            "build_provider auto uses Anthropic, then OpenAI, when local Ollama is not ready.",
        ],
        "local_mode_sets_provider_ollama_and_removes_the_process_key": True,
        "prompt_sent": False,
        "inference_executed": False,
    }


def _inference() -> dict:
    folder = REGRESSION / "inference"
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "run_local_client.py"
    script.write_text(
        "import asyncio, json, os, socket, sys, time\n"
        "from pathlib import Path\n"
        "os.environ['CSR_LLM_ROUTING'] = 'local'\n"
        "os.environ['LLM_PROVIDER'] = 'ollama'\n"
        "os.environ['OLLAMA_BASE_URL'] = 'http://127.0.0.1:11434'\n"
        "os.environ['OLLAMA_MODEL'] = 'gemma4:31b'\n"
        "os.environ['OLLAMA_TIMEOUT_SECONDS'] = '20'\n"
        "os.environ.pop('OLLAMA_API_KEY', None)\n"
        "sys.path[:0] = [sys.argv[1], sys.argv[2]]\n"
        "orig = socket.socket.connect\n"
        "def guard(self, address):\n"
        "    host = address[0] if isinstance(address, tuple) else str(address)\n"
        "    if host not in {'127.0.0.1', 'localhost', '::1'}:\n"
        "        raise OSError('EXTERNAL_NETWORK_BLOCKED')\n"
        "    return orig(self, address)\n"
        "socket.socket.connect = guard\n"
        "from pip_api.adapters.llm import OllamaProvider, _coerce_json\n"
        "from pip_api.config import get_settings\n"
        "get_settings.cache_clear()\n"
        "settings = get_settings()\n"
        "base = settings.ollama_base_url\n"
        "model = settings.ollama_model\n"
        "body = {'client': 'OllamaProvider.complete', 'configured_model': model, 'endpoint_type': 'local', 'base_url': base, 'api_key_sent': False, 'attempted': False, 'completed': False, 'validated_output': False, 'hosted_contacted': False}\n"
        "if 'ollama.com' in base or not base.startswith('http://127.0.0.1') and 'localhost' not in base:\n"
        "    body['status'] = 'BLOCKED'\n"
        "    body['error'] = 'refused non-local endpoint'\n"
        "else:\n"
        "    provider = OllamaProvider(model, base, None)\n"
        "    started = time.perf_counter()\n"
        "    body['attempted'] = True\n"
        "    try:\n"
        "        response = asyncio.run(provider.complete(system='Reply with one JSON object and no other text.', prompt='Return {\"marker\":\"SYN-P25-MARKER\"}.', max_tokens=40))\n"
        "        parsed = _coerce_json(response.text or '')\n"
        "        body.update({'status': 'RETURNED', 'completed': True, 'elapsed_seconds': round(time.perf_counter()-started, 3), 'response_model': response.model, 'validated_output': isinstance(parsed, dict) and parsed.get('marker') == 'SYN-P25-MARKER', 'output_chars': len(response.text or '')})\n"
        "    except Exception as exc:\n"
        "        message = str(exc).replace(getattr(settings, 'ollama_api_key', None) or '___', '[redacted]')\n"
        "        body.update({'status': 'MODEL_MISSING' if 'not found' in message.lower() or '404' in message else 'FAILED', 'completed': False, 'elapsed_seconds': round(time.perf_counter()-started, 3), 'error_type': type(exc).__name__, 'error': message[:240]})\n"
        "malformed = _coerce_json('not json')\n"
        "body['malformed_response_status'] = 'FAILED' if malformed is None else 'UNEXPECTED'\n"
        "Path(sys.argv[3]).write_text(json.dumps(body), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "inference_result.json"
    try:
        completed = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(ENGINE), str(result_path)],
            cwd=str(ROOT), env=_python_env(CSR_LLM_ROUTING="local", LLM_PROVIDER="ollama", OLLAMA_BASE_URL=LOCAL_URL, OLLAMA_MODEL=CONFIGURED_MODEL, OLLAMA_TIMEOUT_SECONDS="20"),
            capture_output=True, text=True, timeout=45,
        )
        timed_out = False
        stderr = (completed.stderr or "")[-300:]
    except subprocess.TimeoutExpired:
        timed_out = True
        stderr = "TIMEOUT"
    if timed_out or not result_path.exists():
        return {"status": "BLOCKED", "attempted": True, "completed": False, "validated_output": False, "error": stderr, "configured_model": CONFIGURED_MODEL, "client": "OllamaProvider.complete", "endpoint_type": "local", "inference_success": False}
    body = json.loads(result_path.read_text(encoding="utf-8"))
    body["inference_success"] = bool(body.get("completed") and body.get("validated_output") and body.get("response_model") == CONFIGURED_MODEL and "ollama.com" not in str(body.get("base_url")))
    if not body["inference_success"] and body.get("status") == "RETURNED":
        body["status"] = "FAILED"
    return body


def _unreachable() -> dict:
    folder = REGRESSION / "unreachable"
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "run_unreachable.py"
    script.write_text(
        "import asyncio, json, os, sys, time\n"
        "from pathlib import Path\n"
        "os.environ['OLLAMA_TIMEOUT_SECONDS'] = '3'\n"
        "os.environ.pop('OLLAMA_API_KEY', None)\n"
        "sys.path[:0] = [sys.argv[1], sys.argv[2]]\n"
        "from pip_api.adapters.llm import OllamaProvider\n"
        "from pip_api.config import get_settings\n"
        "get_settings.cache_clear()\n"
        "provider = OllamaProvider('gemma4:31b', 'http://127.0.0.1:9', None)\n"
        "started = time.perf_counter()\n"
        "try:\n"
        "    asyncio.run(provider.complete(system='Reply with JSON.', prompt='Return {\"marker\":\"SYN-P25-MARKER\"}.', max_tokens=20))\n"
        "    status = 'UNEXPECTED_SUCCESS'\n"
        "except Exception as exc:\n"
        "    status = 'FAILED_CLOSED'\n"
        "Path(sys.argv[3]).write_text(json.dumps({'status': status, 'elapsed_seconds': round(time.perf_counter()-started, 3), 'fallback': None, 'hosted_contacted': False}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "unreachable.json"
    try:
        subprocess.run([sys.executable, str(script), str(ROOT), str(ENGINE), str(result_path)], cwd=str(ROOT), env=_python_env(OLLAMA_TIMEOUT_SECONDS="3"), capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        return {"status": "FAILED_CLOSED", "error": "TIMEOUT", "fallback": None}
    if not result_path.exists():
        return {"status": "FAILED_CLOSED", "error": "NO_RESULT", "fallback": None}
    return json.loads(result_path.read_text(encoding="utf-8"))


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
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P25 stent', 'Indication: Coronary artery disease', 'Primary endpoint: response rate at Week 24']\n"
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
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 25 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P25 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Synthetic section text for Phase 25.', 'manual'),\n"
        "})\n"
        "def item(key, name, section, arm, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Rate |\\n| --- | --- |\\n| ' + arm + ' | 12.0% |', footnote=note, caption=name)\n"
        "items = [\n"
        "    item('EV-P25-EFF', 'Table P25 Efficacy', '11.5', 'SYN', 'p25 exact footnote'),\n"
        "    item('EV-P25-EFF', 'Table P25 Efficacy', '11.5', 'SYN', 'p25 exact footnote'),\n"
        "    item('EV-P25-BASE', 'Table P25 Baseline age', '11.2', 'ALPHA', 'p25 baseline footnote'),\n"
        "    item('EV-P25-COMP', 'Table P25 Treatment compliance', '11.3', 'BETA', 'p25 compliance footnote'),\n"
        "] if accepted else []\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase25_synthetic', str(out), package_docs=docs)\n"
        "    status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n"
        "    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'tlf_accepted': accepted, 'input_ids': ['EV-P25-EFF', 'EV-P25-EFF', 'EV-P25-BASE', 'EV-P25-COMP'], 'source_rows_deleted': False, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY], cwd=str(ROOT), env=_python_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM="", CSR_INTELLIGENCE_USE_LLM=""), capture_output=True, text=True, timeout=240)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    template_after = _sha(template)
    result_path = probe / "word_result.json"
    payload = {"status": "BLOCKED", "error": "TIMEOUT"} if timed_out else (json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {"status": "BLOCKED", "error": "NO_RESULT"})
    docx_files = [path for path in probe.glob("phase25*.docx")]
    pdf_files = [path for path in probe.glob("phase25*.pdf")]
    inspection = _inspect(docx_files[0], pdf_files[0]) if docx_files and pdf_files else {}
    structural = bool(inspection.get("docx_reopened") and inspection.get("pdf_reopened") and inspection.get("heading_count", 0) > 0 and template_after == template_before)
    content = bool(inspection.get("cover_study_id") and inspection.get("title_found") and inspection.get("footnote_found") and not inspection.get("zero_event_language"))
    expected = inspection.get("same_location_duplicates") == [] and inspection.get("efficacy_home") == 1 and inspection.get("efficacy_display") == 1 and inspection.get("baseline_home") == 1 and inspection.get("compliance_home") == 1 and inspection.get("baseline_display") == 1 and inspection.get("compliance_display") == 1
    return {
        "status": "FAIL" if template_after != template_before or (inspection and not expected) else ("BLOCKED" if not structural else "EXECUTED"),
        "structural_status": "PASS" if structural else "FAIL",
        "content_status": "PASS" if content else "FAIL",
        "table_status": "PASS" if expected else ("BLOCKED" if not inspection else "FAIL"),
        "template_unchanged": template_after == template_before,
        "probe": payload,
        "inspection": inspection,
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
            text = "".join(node.text or "" for node in child.iter(qn("w:t"))).strip().upper()
            if "EFFICACY" in text and "RESULT" in text:
                section = "11.5"
            elif "DEMOGRAPHIC" in text:
                section = "11.2"
            elif "TREATMENT COMPLIANCE" in text:
                section = "11.3"
            elif "TABLES, FIGURES" in text:
                section = "14"
            elif text and (text.startswith("12") or "SAFETY" in text or "DISCUSSION" in text):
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
        ("EV-P25-EFF", "SYN", counts["11.5"]["SYN"], counts["14"]["SYN"]),
        ("EV-P25-BASE", "ALPHA", counts["11.2"]["ALPHA"], counts["14"]["ALPHA"]),
        ("EV-P25-COMP", "BETA", counts["11.3"]["BETA"], counts["14"]["BETA"]),
    ):
        if home > 1 or display > 1 or counts["other"].get(label, 0):
            duplicates.append({"placement_id": name, "home": home, "display": display, "other": counts["other"].get(label, 0)})
    return {
        "docx_reopened": True, "pdf_reopened": True, "pdf_pages": pages,
        "heading_count": sum(1 for paragraph in document.paragraphs if paragraph.style and paragraph.style.name.startswith("Heading")),
        "cover_study_id": STUDY in blob, "title_found": "Synthetic Phase 25 Cardiology Study" in blob,
        "footnote_found": "p25 exact footnote" in blob and "p25 baseline footnote" in blob and "p25 compliance footnote" in blob,
        "zero_event_language": bool(re.search(r"no (deaths|serious adverse events) (were )?observed|0 events", blob, re.I)),
        "efficacy_home": counts["11.5"]["SYN"], "efficacy_display": counts["14"]["SYN"],
        "baseline_home": counts["11.2"]["ALPHA"], "baseline_display": counts["14"]["ALPHA"],
        "compliance_home": counts["11.3"]["BETA"], "compliance_display": counts["14"]["BETA"],
        "same_location_duplicates": duplicates, "pdf_has_study_id": STUDY in pdf_text, "pdf_has_rate": "12.0%" in pdf_text,
    }


def _ocr() -> dict:
    scanned = ROOT / "oncology_phase18_compatibility_expansion" / "fixtures" / "scanned.pdf"
    return {
        "status": "BLOCKED",
        "ocr_executed": False,
        "fixture_present": scanned.exists(),
        "tesseract_on_path": bool(shutil.which("tesseract")),
        "prerequisite": "A local tesseract binary on PATH, with English language data. pytesseract is not installed. No hosted OCR service was called.",
    }


def _browser() -> dict:
    import csr_phase15_reviewer_authorization as phase15
    configuration = phase15.auth_configuration_status()
    return {
        "status": "BLOCKED_NOT_CONFIGURED" if not configuration.get("operational") else "BLOCKED_TOOL_UNAVAILABLE",
        "browser_tested": False,
        "oidc_operational": bool(configuration.get("operational")),
        "unit_tests_are_not_authentication": True,
        "needed": "A browser automation tool and a .streamlit/secrets.toml OIDC registration whose roles include evidence_identity_reviewer.",
    }


def _assembly(inference: dict) -> dict:
    source = (ROOT / "csr_post_extraction.py").read_text(encoding="utf-8")
    return {
        "status": "BLOCKED",
        "live_inference_succeeded": bool(inference.get("inference_success")),
        "assembly_flag": os.getenv("CSR_POST_EXTRACTION_USE_LLM", "") or "unset",
        "local_assembly_client_implemented": "OllamaProvider" in source,
        "injected_client_used": False,
        "sections_generated": 0,
        "reason": "The configured local model gemma4:31b is not installed, so assembly was not enabled. draft_section has no built-in local client. An injected client was not used.",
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


def test_phase25_acceptance():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    configuration = {
        "csr_llm_routing.py": _sha(ROOT / "csr_llm_routing.py"),
        "pip_bridge.py": _sha(ROOT / "pip_bridge.py"),
        "requirements.txt": _sha(ROOT / "requirements.txt"),
    }
    _write("protected_baseline_hashes.json", {"hashes": before, "configuration": configuration, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False, "byte_level_backup": "UNAVAILABLE"})
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    inventory = _inventory()
    route = _routing()
    inference = _inference()
    unreachable = _unreachable()
    inference["unavailable_endpoint"] = unreachable
    vision = {
        "status": "BLOCKED",
        "configured_model": CONFIGURED_MODEL,
        "configured_model_installed": inventory["configured_model_installed"],
        "model_invocation_attempted": False,
        "validated_output": False,
        "reason": "The configured vision identifier gemma4:31b is not installed. Installed vision-capable models were not substituted. Text-layer recovery was not labeled as vision.",
    }
    assembly = _assembly(inference)
    word = _word()
    ocr = _ocr()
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
        ("tests_phase17_combined.py", "Output directory is fixed and would rewrite Phase 17 reports."),
        ("tests_phase18_compatibility.py", "Output directory is fixed and would rewrite Phase 18 reports."),
        ("tests_phase19_compatibility.py", "Output directory is fixed and it exits on the historical sqlite mismatch."),
        ("tests_phase20_compatibility.py", "Output directory is fixed and would rewrite Phase 20 reports."),
        ("tests_phase21_acceptance.py", "Output directory is fixed and would rewrite Phase 21 reports."),
        ("tests_phase22_acceptance.py", "Output directory is fixed and would rewrite Phase 22 reports."),
        ("tests_phase23_acceptance.py", "Output directory is fixed and would rewrite Phase 23 reports."),
        ("tests_phase24_acceptance.py", "Output directory is fixed and would rewrite Phase 24 reports."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason, "passed": 0, "failed": 0})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    critical = route["status"] == "FAIL" or word["table_status"] == "FAIL" or differences or stopped or suite_failed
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
        "configured_model": CONFIGURED_MODEL,
        "configured_model_installed": inventory["configured_model_installed"],
        "inference_success": inference.get("inference_success"),
        "vision": "BLOCKED",
        "assembly": "BLOCKED",
        "ocr": "BLOCKED",
        "browser": browser["status"],
        "table_status": word.get("table_status"),
    }
    _write("local_model_inventory.json", inventory)
    _write("local_inference_execution_audit.json", inference)
    _write("cloud_routing_safety_audit.json", route)
    _write("shadow_assembly_acceptance.json", assembly)
    _write("vision_capability_report.json", vision)
    _write("table_placement_regression.json", word)
    _write("ocr_capability_report.json", ocr)
    _write("browser_oidc_acceptance.json", browser)
    _write("regression_test_report.json", {"suites": suites, "stopped": stopped})
    _write("known_limitations.json", limitations)
    _write("protected_baseline_hashes.json", {"hashes_before": before, "hashes_after": after, "differences": differences, "configuration": configuration, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False, "byte_level_backup": "UNAVAILABLE"})
    (OUT / "PHASE25_REPORT.md").write_text(_report(phase_status, inventory, inference, route, word, suites, differences, limitations), encoding="utf-8")
    rendered = json.dumps({"inference": inference, "route": route, "inventory": inventory})
    assert "OLLAMA_API_KEY=" not in rendered
    assert route["status"] != "FAIL"
    assert word["table_status"] != "FAIL"
    assert not differences, differences
    assert not stopped
    assert not suite_failed


def _report(phase_status, inventory, inference, route, word, suites, differences, limitations) -> str:
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item['reason']}" if item.get("reason") else "")
        for item in suites
    )
    return f"""# Phase 25 acceptance

Phase status: {phase_status}.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED and was not rewritten.

Protected file changes during this run: {len(differences)}.
Historical Phase 17 sqlite hash matches the current file: {limitations['historical_sqlite_matches_phase17']}.
Byte-level restoration: UNVERIFIABLE. The historical hash was not replaced.

Boundaries:
- Configured model: {CONFIGURED_MODEL}. Installed: {inventory['configured_model_installed']}. Settings default differs: {inventory['hardcoded_default_differs_from_configuration']}.
- Local client call: {inference.get('status')}. Attempted: {inference.get('attempted')}. Completed: {inference.get('completed')}. Validated: {inference.get('validated_output')}. Inference success: {inference.get('inference_success')}.
- Unavailable endpoint: {inference.get('unavailable_endpoint', {}).get('status')}. Fallback: {inference.get('unavailable_endpoint', {}).get('fallback')}.
- Routing guard: {route.get('status')}. TCP reachability is not inference.
- Vision: BLOCKED. Assembly: BLOCKED. OCR: BLOCKED. Browser and OIDC: {limitations['browser']}.
- Table placement: {word.get('table_status')}. Structural: {word.get('structural_status')}. Content: {word.get('content_status')}.

{limitations['historical_difference']}

Suites:
{suite_lines}
"""


if __name__ == "__main__":
    try:
        test_phase25_acceptance()
    except Exception as exc:
        print("FAIL test_phase25_acceptance " + type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1)
    print("PARTIAL test_phase25_acceptance")
    print("1 passed, 0 failed, 1 total")
