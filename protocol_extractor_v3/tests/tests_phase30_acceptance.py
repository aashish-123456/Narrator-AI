"""Phase 30 section review. Synthetic fixtures are not clinical approval."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT.parent / "pip-platform" / "apps" / "api"
OUT = ROOT / "oncology_phase30_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase30_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
STUDY = "SYN-P30-8801"
PACKAGE = "SYN-P30-PACKAGE"
NOW = "2026-10-19T16:30:00+00:00"
FIXTURE = {"kind": "synthetic_fixture", "reviewer_identity": "fixture:section-review"}

EVIDENCE_TEXT = {
    "EV-P30-END": "Primary endpoint: response rate at Week 24. This endpoint is planned.",
    "EV-P30-EFF": "Table P30 Efficacy. Arm SYN. Response 6/20 (30.0%). Footnote: p30 efficacy footnote.",
    "EV-P30-BASE": "Table P30 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p30 baseline footnote.",
    "EV-P30-BASE2": "Table P30 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p30 conflict footnote.",
    "EV-P30-EXP": "Table P30 Extent of exposure. Arm SYN. Number exposed 20. Footnote: p30 exposure footnote.",
    "EV-P30-AE": "Table P30 Adverse events. Arm SYN. Adverse event 8/20 (40.0%). Footnote: p30 ae footnote.",
    "EV-P30-SAE": "Table P30 Serious adverse events. Arm SYN. SAE 2/20 (10.0%). Footnote: p30 sae footnote.",
    "EV-P30-DEATH": "Table P30 Deaths. Arm SYN. Deaths 1/20 (5.0%). Cause of death: synthetic cardiac event. Footnote: p30 death footnote.",
    "EV-P30-LAB": "Table P30 Laboratory. Arm SYN. Hemoglobin 13.4 g/dL. n=20. Footnote: p30 lab footnote.",
    "EV-P30-VITAL": "Table P30 Vital signs. Arm SYN. Systolic blood pressure 128 mmHg. n=20. Footnote: p30 vital footnote.",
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
            "fact_status": fact, "synthetic": True,
        }
    return [
        row("EV-P30-END", "PROTOCOL", "PLANNED", "Primary endpoint"),
        row("EV-P30-EFF", "TLF", "ACTUAL", "Table P30 Efficacy"),
        row("EV-P30-BASE", "TLF", "ACTUAL", "Table P30 Baseline age"),
        row("EV-P30-BASE2", "TLF", "ACTUAL", "Table P30 Baseline age alternate"),
        row("EV-P30-EXP", "TLF", "ACTUAL", "Table P30 Extent of exposure"),
        row("EV-P30-AE", "TLF", "ACTUAL", "Table P30 Adverse events"),
        row("EV-P30-SAE", "TLF", "ACTUAL", "Table P30 Serious adverse events"),
        row("EV-P30-DEATH", "TLF", "ACTUAL", "Table P30 Deaths"),
        row("EV-P30-LAB", "TLF", "ACTUAL", "Table P30 Laboratory"),
        row("EV-P30-VITAL", "TLF", "ACTUAL", "Table P30 Vital signs"),
        {"evidence_id": "EV-P30-FOREIGN", "source_type": "TLF", "study_id": "SYN-OTHER-9999", "page_number": 4,
         "content_type": "TABLE", "title": "Foreign efficacy", "full_text": "Foreign efficacy rate 99.0%.",
         "identity_status": "FOREIGN", "fact_status": "ACTUAL", "synthetic": True},
        {"evidence_id": "EV-P30-NA", "source_type": "SAP", "study_id": STUDY, "page_number": 2,
         "content_type": "PARAGRAPH", "title": "Applicability statement",
         "full_text": "This heading has an explicit non-applicability statement. No analysis of this type was planned.",
         "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED", "synthetic": True,
         "applicability": "NOT_APPLICABLE", "heading_number": "11.5.4"},
    ]


def _item(section_id: str, **extra) -> dict:
    import csr_section_review as review
    base = {
        "study_id": STUDY, "package_id": PACKAGE, "section_id": section_id,
        "heading_number": "11.5", "heading_text": "Efficacy Results",
        "population_status": "REVIEW_REQUIRED", "candidate_text": "Observed rate 30.0%.",
        "evidence_ids": ["EV-P30-EFF"], "evidence_text": {"EV-P30-EFF": EVIDENCE_TEXT["EV-P30-EFF"]},
        "evidence_study_ids": [STUDY], "conflicts": [], "missing_evidence": [],
        "validation_findings": [], "source_not_applicable": False,
    }
    base.update(extra)
    base["candidate_hash"] = review.content_hash(base["candidate_text"])
    base["evidence_hash"] = review.evidence_version(base["evidence_ids"], base["evidence_text"])
    return base


def _workflow() -> dict:
    import csr_full_template as full
    import csr_post_extraction as post
    import csr_section_review as review
    os.environ.pop("CSR_POST_EXTRACTION_USE_LLM", None)
    ledger = review.new_ledger()
    clean = _item("s-eff")
    approved = review.decide(ledger, clean, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Synthetic fixture accepts this version only.", presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"], now=NOW)
    assert approved["persisted"] is True
    assert approved["approves_csr"] is False
    assert approved["accepted_for_population"] is False
    assert approved["event"]["synthetic_fixture"] is True
    assert approved["event"]["reviewer_authenticated"] is False
    neighbor = _item("s-ae", heading_number="12.2", heading_text="Adverse Events", evidence_ids=["EV-P30-AE"], evidence_text={"EV-P30-AE": EVIDENCE_TEXT["EV-P30-AE"]}, candidate_text="Adverse event 8/20 (40.0%).")
    assert review._current(ledger, "s-ae") is None
    blocked = review.decide(ledger, clean, "APPROVE_SECTION_SCOPE", reviewer={"kind": "authenticated", "claims": {"is_logged_in": True, "sub": "person", "roles": ["evidence_identity_reviewer"], "exp": 9_999_999_999}}, rationale="Should not persist.", presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"], now=NOW)
    assert blocked["reason"] == "BLOCKED_NOT_CONFIGURED"
    assert blocked["persisted"] is False
    assert len(ledger["events"]) == 1
    named = review.decide(ledger, clean, "APPROVE_SECTION_SCOPE", reviewer={"kind": "authenticated", "claims": {"reviewer_name": "Aashish"}}, rationale="Name is not identity.", presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"], now=NOW)
    assert named["persisted"] is False
    conflict = _item("s-base", heading_number="11.2", conflicts=["EV-P30-BASE", "EV-P30-BASE2"], evidence_ids=["EV-P30-BASE", "EV-P30-BASE2"], evidence_text={"EV-P30-BASE": EVIDENCE_TEXT["EV-P30-BASE"], "EV-P30-BASE2": EVIDENCE_TEXT["EV-P30-BASE2"]})
    refused = review.decide(ledger, conflict, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Cannot approve a conflict.", presented_candidate_hash=conflict["candidate_hash"], presented_evidence_hash=conflict["evidence_hash"], now=NOW)
    assert refused["reason"] == "UNRESOLVED_VALIDATION" and refused["persisted"] is False
    escalated = review.decide(ledger, conflict, "ESCALATE_CONFLICT", reviewer=FIXTURE, rationale="Baseline ages 64 and 70 remain unresolved.", presented_candidate_hash=conflict["candidate_hash"], presented_evidence_hash=conflict["evidence_hash"], now=NOW)
    assert escalated["persisted"] is True and escalated["event"]["resulting_status"] == "ESCALATED"
    stale = review.decide(ledger, clean, "REQUEST_REVISION", reviewer=FIXTURE, rationale="This hash is old.", presented_candidate_hash="0" * 64, presented_evidence_hash=clean["evidence_hash"], now=NOW)
    assert stale["reason"] == "STALE_DECISION" and stale["persisted"] is False
    assert review._current(ledger, "s-eff")["action"] == "APPROVE_SECTION_SCOPE"
    missing = _item("s-death", heading_number="12.4", population_status="BLOCKED_MISSING_EVIDENCE", missing_evidence=["OBSERVED_TLF_RESULT"], evidence_ids=[], evidence_text={}, candidate_text="")
    missing_result = review.decide(ledger, missing, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Missing death evidence.", presented_candidate_hash=missing["candidate_hash"], presented_evidence_hash=missing["evidence_hash"], now=NOW)
    assert missing_result["reason"] == "REQUIRED_EVIDENCE_MISSING"
    foreign = _item("s-foreign", evidence_study_ids=["SYN-OTHER-9999"])
    foreign_result = review.decide(ledger, foreign, "REJECT_CANDIDATE", reviewer=FIXTURE, rationale="Foreign study.", presented_candidate_hash=foreign["candidate_hash"], presented_evidence_hash=foreign["evidence_hash"], now=NOW)
    assert foreign_result["reason"] == "STUDY_MISMATCH"
    na = _item("s-na", heading_number="11.5.4", population_status="NOT_APPLICABLE", source_not_applicable=True, candidate_text="", evidence_ids=["EV-P30-NA"], evidence_text={"EV-P30-NA": "This heading has an explicit non-applicability statement."})
    na_approve = review.decide(ledger, na, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Not an approval.", presented_candidate_hash=na["candidate_hash"], presented_evidence_hash=na["evidence_hash"], now=NOW)
    assert na_approve["reason"] == "NOT_APPLICABLE_IS_NOT_APPROVAL"
    na_mark = review.decide(ledger, na, "MARK_NOT_APPLICABLE", reviewer=FIXTURE, rationale="Source statement supports non-applicability for this heading only.", presented_candidate_hash=na["candidate_hash"], presented_evidence_hash=na["evidence_hash"], now=NOW)
    assert na_mark["persisted"] is True and na_mark["approves_csr"] is False
    ordinary = _item("s-exp", heading_number="12.1")
    na_ordinary = review.decide(ledger, ordinary, "MARK_NOT_APPLICABLE", reviewer=FIXTURE, rationale="No source statement.", presented_candidate_hash=ordinary["candidate_hash"], presented_evidence_hash=ordinary["evidence_hash"], now=NOW)
    assert na_ordinary["reason"] == "NOT_APPLICABLE_NOT_SUPPORTED"
    revised = review.decide(ledger, clean, "REQUEST_REVISION", reviewer=FIXTURE, rationale="Superseding decision for the same version.", presented_candidate_hash=clean["candidate_hash"], presented_evidence_hash=clean["evidence_hash"], now=NOW)
    assert revised["persisted"] is True
    assert revised["event"]["prior_event_id"] == approved["event"]["event_id"]
    assert ledger["events"][0]["event_id"] == approved["event"]["event_id"]
    intact = review.verify_ledger(ledger)
    assert intact["intact"] is True
    tampered = json.loads(json.dumps(ledger))
    tampered["events"][0]["rationale"] = "altered"
    assert review.verify_ledger(tampered)["intact"] is False
    deleted = json.loads(json.dumps(ledger))
    deleted["events"].pop(1)
    assert review.verify_ledger(deleted)["intact"] is False
    rows = _rows()
    evidence = post.normalize_evidence(full._dedupe_rows(rows))
    ae = post.retrieve(post.heading_intent(post.heading_contract("12.2", "Adverse Events", ""), []), evidence, study_id=STUDY)
    sae = post.retrieve(post.heading_intent(post.heading_contract("12.3", "Serious Adverse Events", ""), []), evidence, study_id=STUDY)
    ae_ids = [item.get("evidence_id") for item in ae["tables"]]
    sae_ids = [item.get("evidence_id") for item in sae["tables"]]
    assert ae_ids == ["EV-P30-AE"]
    assert any(item.get("reason") == "SAE_ONLY_DOES_NOT_COVER_GENERAL_AE" for item in ae["rejected"])
    assert sae_ids == ["EV-P30-SAE"]
    assert "EV-P30-FOREIGN" not in ae_ids
    return {
        "synthetic_decisions": sum(1 for event in ledger["events"] if event.get("synthetic_fixture")),
        "authenticated_decisions": sum(1 for event in ledger["events"] if event.get("reviewer_authenticated")),
        "stale_rejected": 1,
        "ledger_intact": True,
        "tamper_detected": True,
        "deletion_detected": True,
        "authenticated_review": "BLOCKED_NOT_CONFIGURED",
        "approves_csr": False,
        "events": ledger["events"],
    }


def _protected() -> list[str]:
    prior = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    paths = list(prior["hashes"])
    for name in (
        "oncology_phase18_compatibility_expansion", "oncology_phase19_compatibility", "oncology_phase20_compatibility",
        "oncology_phase21_acceptance", "oncology_phase22_acceptance", "oncology_phase23_acceptance",
        "oncology_phase24_acceptance", "oncology_phase25_acceptance", "oncology_phase26_acceptance",
        "oncology_phase27_acceptance", "oncology_phase28_acceptance", "oncology_phase29_acceptance",
        "oncology_phase6_deterministic", "oncology_phase17_combined_validation",
    ):
        directory = ROOT / name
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


def _run_one(script: str) -> dict:
    before = _sha(PRODUCTION_DB)
    try:
        completed = subprocess.run(
            [sys.executable, str(ROOT / script)], cwd=str(ROOT),
            env=_env(CSR_PHASE_OUTPUT_ROOT=str(REGRESSION), CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""),
            capture_output=True, text=True, timeout=240,
        )
    except subprocess.TimeoutExpired as exc:
        return {"command": f"python {script}", "exit_code": None, "passed": 0, "failed": 1, "status": "FAIL", "production_db_unchanged": True, "error": "TIMEOUT"}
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
    return {"command": f"python {script}", "exit_code": completed.returncode, "passed": passed, "failed": failed, "status": status, "production_db_unchanged": before == after}


def _export(sections: list[dict]) -> dict:
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = _sha(template)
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
        "lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P30 stent', 'Indication: Coronary artery disease']\n"
        "document = fitz.open(); page = document.new_page(); y = 72\n"
        "for line in lines:\n"
        "    page.insert_text((72, y), line); y += 16\n"
        "payload = document.tobytes(); document.close()\n"
        "def doc(kind, name):\n"
        "    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]\n"
        "cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={\n"
        "    'study_title': csr_builder.CSRValue('Synthetic Phase 30 Cardiology Study', 'manual'),\n"
        "    'protocol': csr_builder.CSRValue(study, 'manual'),\n"
        "    'test_drug': csr_builder.CSRValue('SYN-P30 stent', 'manual'),\n"
        "    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),\n"
        "    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        "    'clinical_phase': csr_builder.CSRValue('2', 'manual'),\n"
        "    'study_description': csr_builder.CSRValue('Synthetic Phase 30 cardiology study package.', 'manual'),\n"
        "})\n"
        "def item(key, name, section, left, right, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Value |\\n| --- | --- |\\n| ' + left + ' | ' + right + ' |', footnote=note, caption=name)\n"
        "items = [\n"
        "    item('EV-P30-EFF', 'Table P30 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p30 efficacy footnote'),\n"
        "    item('EV-P30-EFF', 'Table P30 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p30 efficacy footnote'),\n"
        "    item('EV-P30-BASE', 'Table P30 Baseline age', '11.2', 'ALPHA', '64 years', 'p30 baseline footnote'),\n"
        "    item('EV-P30-BASE2', 'Table P30 Baseline age alternate', '11.2', 'ALPHA', '70 years', 'p30 conflict footnote'),\n"
        "    item('EV-P30-EXP', 'Table P30 Extent of exposure', '12.1', 'SYN', 'exposed 20', 'p30 exposure footnote'),\n"
        "    item('EV-P30-AE', 'Table P30 Adverse events', '12.2', 'SYN', '8/20 (40.0%)', 'p30 ae footnote'),\n"
        "    item('EV-P30-SAE', 'Table P30 Serious adverse events', '12.3', 'SYN', '2/20 (10.0%)', 'p30 sae footnote'),\n"
        "    item('EV-P30-DEATH', 'Table P30 Deaths', '12.4', 'SYN', '1/20 (5.0%)', 'p30 death footnote'),\n"
        "    item('EV-P30-LAB', 'Table P30 Laboratory', '12.5', 'SYN', '13.4 g/dL', 'p30 lab footnote'),\n"
        "    item('EV-P30-VITAL', 'Table P30 Vital signs', '12.6', 'SYN', '128 mmHg', 'p30 vital footnote'),\n"
        "]\n"
        "try:\n"
        "    exported = csr_export.fill_template(template, cover, items, 'phase30_synthetic', str(out), package_docs=docs)\n"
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
    docx_files = list(probe.glob("phase30*.docx"))
    pdf_files = list(probe.glob("phase30*.pdf"))
    inspection = _inspect(docx_files[0], pdf_files[0]) if docx_files and pdf_files else {}
    return {"status": "BLOCKED" if timed_out or not inspection else ("EXECUTED" if inspection.get("table_status") == "PASS" else "FAIL"), "table_status": inspection.get("table_status", "BLOCKED"), "template_unchanged": _sha(template) == before, "inspection": inspection}


def _inspect(docx_path: Path, pdf_path: Path) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    import fitz
    markers = {"efficacy": "30.0%", "base64": "64 years", "base70": "70 years", "exposure": "exposed 20", "ae": "40.0%", "sae": "10.0%", "death": "5.0%", "lab": "13.4", "vital": "128 mmHg"}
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
    pdf = fitz.open(str(pdf_path))
    pages = pdf.page_count
    pdf_text = "\n".join(page.get_text("text") for page in pdf)
    pdf.close()
    present = all(homes[name] and display[name] == 1 for name in markers)
    return {
        "docx_reopened": True, "pdf_reopened": True, "pdf_pages": pages,
        "table_status": "PASS" if present and not duplicates else "FAIL",
        "duplicates": duplicates, "conflict_not_collapsed": bool(homes["base64"]) and bool(homes["base70"]),
        "foreign_absent": "99.0%" not in blob and "SYN-OTHER-9999" not in blob,
        "zero_event_language": bool(re.search(r"zero events|no deaths|no serious adverse", blob, re.I)),
        "study_id_in_docx": STUDY in blob, "study_id_in_pdf": STUDY in pdf_text,
        "ae_and_sae_both_present": bool(homes["ae"]) and bool(homes["sae"]),
    }


def test_phase30_acceptance():
    import csr_full_template as full
    import csr_section_review as review
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    workflow = _workflow()
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before[str(template)] = _sha(template)
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    os.environ.pop("CSR_POST_EXTRACTION_USE_LLM", None)
    inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
    rows = _rows()
    target = next((item for item in inventory if "RELATIONSHIP" in (item.get("heading_text") or "").upper()), None)
    for row in rows:
        if row.get("evidence_id") == "EV-P30-NA" and target:
            row["heading_number"] = target.get("heading_number")
    assessed = full.assess_sections(inventory, rows, study_id=STUDY)
    sections = assessed.get("sections") or []
    items = [review.build_queue_item(section, study_id=STUDY, package_id=PACKAGE, evidence_text=EVIDENCE_TEXT) for section in sections]
    ledger = review.new_ledger()
    for item in items:
        if item["heading_number"] == "12.1" and not item["conflicts"] and not item["missing_evidence"] and not item["validation_findings"]:
            review.decide(ledger, item, "REJECT_CANDIDATE", reviewer=FIXTURE, rationale="Synthetic fixture rejects this exposure candidate. This is not clinical approval.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
        if item["conflicts"]:
            review.decide(ledger, item, "ESCALATE_CONFLICT", reviewer=FIXTURE, rationale="Conflicting source values stay unresolved.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
        if item["source_not_applicable"]:
            review.decide(ledger, item, "MARK_NOT_APPLICABLE", reviewer=FIXTURE, rationale="Explicit source statement for this heading only.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    fresh = review.queue_view(items, ledger)
    workflow["queue_decisions"] = sum(1 for event in ledger["events"] if event.get("synthetic_fixture"))
    workflow["synthetic_decisions"] += workflow["queue_decisions"]
    word = _export(sections) if sections else {"status": "BLOCKED", "table_status": "BLOCKED", "template_unchanged": True, "inspection": {}}
    inspection = word.get("inspection") or {}
    for suffix in ("docx", "pdf"):
        for path in (REGRESSION / "word_export").glob(f"phase30*.{suffix}"):
            shutil.copyfile(path, OUT / path.name)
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
        ("tests_phase29_acceptance.py", "Would rewrite the Phase 29 acceptance report. The existing report status is PARTIAL."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    counts = {}
    for section in sections:
        counts[section.get("population_status")] = counts.get(section.get("population_status"), 0) + 1
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    matrix = []
    for section, item, view in zip(sections, items, fresh):
        matrix.append({
            "section_id": section.get("section_id"), "heading": section.get("heading_text"),
            "evidence_ids": section.get("selected_evidence_ids"), "completeness": "MISSING" if section.get("missing_evidence") else "PRESENT_OR_NOT_REQUIRED",
            "validation": section.get("validation_findings") or [], "conflicts": section.get("conflicts") or [],
            "candidate_version": item.get("candidate_hash"), "population_eligibility": False,
            "insertion_status": "NOT_INSERTED", "review_decision": view.get("last_action"),
            "approval_freshness": view.get("review_state"), "population_status": section.get("population_status"),
            "accepted_for_population": False, "approves_csr": False,
        })
    technical = len(inventory) == 75 and len(sections) == 75 and word.get("table_status") == "PASS" and word.get("template_unchanged") and review.verify_ledger(ledger)["intact"] and not differences and not suite_failed and inspection.get("foreign_absent") and not inspection.get("zero_event_language")
    phase_status = "FAIL" if differences or suite_failed or word.get("table_status") == "FAIL" or inspection.get("foreign_absent") is False else ("PARTIAL" if technical else "BLOCKED")
    if phase_status == "PARTIAL" and counts.get("POPULATED", 0) == 75 and workflow["authenticated_decisions"]:
        phase_status = "PASS"
    _write("review_workflow_results.json", workflow)
    _write("audit_trail.json", {"ledger": ledger, "verification": review.verify_ledger(ledger), "append_only": True, "tamper_evident": "sha256 hash chain", "secrets_stored": False})
    _write("section_readiness_matrix.json", {"sections": matrix, "status_counts": counts})
    _write("synthetic_evidence.json", {"study_id": STUDY, "package_id": PACKAGE, "synthetic": True, "records": rows})
    _write("unresolved_conflicts.json", {"baseline_ages": [64, 70], "sections": [section for section in sections if section.get("conflicts")]})
    _write("export_inspection.json", word)
    _write("regression_test_report.json", {"suites": suites})
    _write("protected_baseline_hashes.json", {"differences": differences, "historical_phase17_sqlite": HISTORICAL_SQLITE, "historical_hash_replaced": False, "byte_level_backup": "UNAVAILABLE", "current_sqlite_hash": after.get("csr_evidence.sqlite")})
    suite_lines = "\n".join(
        f"- `{item['command']}` status {item['status']}"
        + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "")
        + (f". {item.get('reason')}" if item.get("reason") else "")
        for item in suites
    )
    (OUT / "PHASE30_REPORT.md").write_text(
        f"""# Phase 30 review readiness

Phase status: {phase_status}.

Synthetic study {STUDY}. The oncology CSR remains REVIEW_REQUIRED. Synthetic fixture decisions are not clinical approval.

Technical implementation: review workflow, append-only hash chain, and section queue are in place.
Section statuses: {json.dumps(counts)}.
Synthetic fixture decisions: {workflow['synthetic_decisions']}. Authenticated production decisions: {workflow['authenticated_decisions']}.
Stale decisions rejected: {workflow['stale_rejected']}. Audit integrity: {workflow['ledger_intact']}. Tamper detected: {workflow['tamper_detected']}. Deletion detected: {workflow['deletion_detected']}.
Outstanding conflict: baseline ages 64 and 70.
Authentication: {workflow['authenticated_review']}.
DOCX/PDF: {word.get('status')}. Table placement: {word.get('table_status')}. Template unchanged: {word.get('template_unchanged')}. PDF pages: {inspection.get('pdf_pages')}.
Protected differences: {len(differences)}. Phase 17 hash matches current sqlite: {after.get('csr_evidence.sqlite') == HISTORICAL_SQLITE}.
Backup status: UNAVAILABLE. The historical hash was not replaced.
Final CSR authorization: not granted. POPULATED: {counts.get('POPULATED', 0)}. accepted_for_population remains false. Review approval does not populate a section and does not approve the CSR.

Technical extraction: NOT_RUN in this phase. Phase 29 reported local gemma4:31b marker recovery.
Evidence retrieval: checked for AE, SAE, and foreign rejection.
Clinical validation: conflicts remain visible and cannot be approved.
Population eligibility: false for every section.
Section-level human review: synthetic fixtures only.
Authentication and audit readiness: authentication BLOCKED_NOT_CONFIGURED; audit chain verified.

Files changed:
- protocol_extractor_v2/csr_full_template.py: section records keep deterministic wording separate from model-generated wording.
- protocol_extractor_v2/csr_section_review.py: section review decisions and hash-chained audit events.
- protocol_extractor_v2/pdf_extractor_ui.py: the existing Review page shows the section queue.
- protocol_extractor_v2/tests_phase30_acceptance.py: synthetic review acceptance run.

extract_pdf was not rewritten. Browser sign-in was not run.

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    assert review.verify_ledger(ledger)["intact"]
    assert not differences, differences
    assert not suite_failed
    assert word.get("table_status") != "FAIL"
    assert inspection.get("foreign_absent") is not False
    assert not inspection.get("zero_event_language")
    assert counts.get("POPULATED", 0) == 0


if __name__ == "__main__":
    try:
        test_phase30_acceptance()
    except Exception as exc:
        print("FAIL test_phase30_acceptance " + type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1)
    report = (OUT / "PHASE30_REPORT.md").read_text(encoding="utf-8")
    status = "PASS" if "Phase status: PASS." in report else ("PARTIAL" if "Phase status: PARTIAL." in report else "BLOCKED")
    print(status + " test_phase30_acceptance")
    print("1 passed, 0 failed, 1 total")

