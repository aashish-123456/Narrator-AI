"""Phase 34 source mapping. A draft paragraph is not clinical approval."""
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT.parent / "pip-platform" / "apps" / "api"
OUT = ROOT / "oncology_phase34_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase34_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
PHASE30_SQLITE = "e3c7fdf610eed8a97bacc4927952b5ce2074e59f623facc2bc3ef953c6ff68b1"
STUDY = "SYN-P34-8801"
NOW = "2026-10-19T18:00:00+00:00"
FIXTURE = {"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase34-population"}
PASSAGES = {
    "5.3": "Written informed consent is required before any study procedure.",
    "7.2": "The study rationale is to estimate the response rate of the SYN-P34 stent at Week 24.",
    "8": "The primary objective is to estimate the response rate at Week 24.",
    "9.1": "The study design is a randomized comparison of Arm SYN and Arm ALPHA.",
    "9.1.2": "The study location is one synthetic center.",
    "9.3.1": "Inclusion criteria: patients aged 18 years or older.",
    "9.3.2": "Exclusion criteria: prior stent placement.",
    "9.4.1": "Treatments administered: Arm SYN receives the SYN-P34 stent.",
    "9.4.6": "Blinding: the study is open-label.",
    "9.5.1": "Efficacy is assessed as the response rate at Week 24. Safety assessments include adverse events, laboratory tests, and vital signs.",
    "9.5.3": "The efficacy variable is the response rate at Week 24.",
    "9.7.1": "The SAP prespecifies estimation of the response rate at Week 24. No hypothesis test is specified.",
    "9.7.2": "The planned sample size is 20 patients.",
    "11.1": "The analysis set includes patients who received the assigned stent. The analysis set includes 20 patients.",
    "11.5.2.1": "Missing Week 24 response assessments are not imputed.",
}
RESULTS = {
    "EV-P34-END": "Primary endpoint: response rate at Week 24. This endpoint is planned.",
    "EV-P34-EFF": "Table P34 Efficacy. Arm SYN. Response 6/20 (30.0%). Footnote: p34 efficacy footnote.",
    "EV-P34-BASE": "Table P34 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p34 baseline footnote.",
    "EV-P34-BASE2": "Table P34 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p34 conflict footnote.",
    "EV-P34-EXP": "Table P34 Extent of exposure. Arm SYN. Number exposed 20. Footnote: p34 exposure footnote.",
    "EV-P34-AE": "Table P34 Adverse events. Arm SYN. Adverse event 8/20 (40.0%). Footnote: p34 ae footnote.",
    "EV-P34-SAE": "Table P34 Serious adverse events. Arm SYN. SAE 2/20 (10.0%). Footnote: p34 sae footnote.",
    "EV-P34-DEATH": "Table P34 Deaths. Arm SYN. Deaths 1/20 (5.0%). Cause of death: synthetic cardiac event. Footnote: p34 death footnote.",
    "EV-P34-LAB": "Table P34 Laboratory. Arm SYN. Hemoglobin 13.4 g/dL. n=20. Footnote: p34 lab footnote.",
    "EV-P34-VITAL": "Table P34 Vital signs. Arm SYN. Systolic blood pressure 128 mmHg. n=20. Footnote: p34 vital footnote.",
}


def _sha(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _env(**extra) -> dict:
    environment = os.environ.copy()
    environment.pop("OLLAMA_API_KEY", None)
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(ENGINE), str(ROOT.parent / "venv" / "Lib" / "site-packages"), environment.get("PYTHONPATH", "")]))
    environment.update(extra)
    environment.pop("OLLAMA_API_KEY", None)
    return environment


def _passage(number: str, source: str) -> dict:
    return {
        "evidence_id": f"EV-P34-{number.replace('.', '-')}", "study_id": STUDY, "source_type": source,
        "document_name": "protocol.pdf" if source == "PROTOCOL" else "sap.pdf", "document_version": "synthetic-1",
        "page_number": 2, "content_type": "PARAGRAPH", "title": number, "full_text": PASSAGES[number],
        "heading_numbers": [number], "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED", "synthetic": True,
        "extraction_status": "PARSED",
    }


def _rows() -> list[dict]:
    def result(identifier, source, fact, title, predecessor=""):
        return {
            "evidence_id": identifier, "predecessor_evidence_id": predecessor, "study_id": STUDY, "source_type": source,
            "document_name": "results.pdf", "document_version": "synthetic-1", "page_number": 4,
            "content_type": "TABLE" if source == "TLF" else "PARAGRAPH", "title": title, "full_text": RESULTS[identifier],
            "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": fact, "synthetic": True, "extraction_status": "PARSED",
        }
    rows = [
        _passage("5.3", "PROTOCOL"), _passage("7.2", "PROTOCOL"), _passage("8", "PROTOCOL"), _passage("9.1", "PROTOCOL"),
        _passage("9.1.2", "PROTOCOL"), _passage("9.3.1", "PROTOCOL"), _passage("9.3.2", "PROTOCOL"), _passage("9.4.1", "PROTOCOL"),
        _passage("9.4.6", "PROTOCOL"), _passage("9.5.1", "PROTOCOL"), _passage("9.5.3", "PROTOCOL"), _passage("9.7.2", "PROTOCOL"),
        _passage("9.7.1", "SAP"), _passage("11.1", "SAP"), _passage("11.5.2.1", "SAP"),
        result("EV-P34-END", "PROTOCOL", "PLANNED", "Primary endpoint"),
        result("EV-P34-EFF", "TLF", "ACTUAL", "Table P34 Efficacy"),
        result("EV-P34-BASE", "TLF", "ACTUAL", "Table P34 Baseline age", "EV-P33-BASE"),
        result("EV-P34-BASE2", "TLF", "ACTUAL", "Table P34 Baseline age alternate", "EV-P33-BASE2"),
        result("EV-P34-EXP", "TLF", "ACTUAL", "Table P34 Extent of exposure"),
        result("EV-P34-AE", "TLF", "ACTUAL", "Table P34 Adverse events"),
        result("EV-P34-SAE", "TLF", "ACTUAL", "Table P34 Serious adverse events"),
        result("EV-P34-DEATH", "TLF", "ACTUAL", "Table P34 Deaths"),
        result("EV-P34-LAB", "TLF", "ACTUAL", "Table P34 Laboratory"),
        result("EV-P34-VITAL", "TLF", "ACTUAL", "Table P34 Vital signs"),
        {"evidence_id": "EV-P34-FOREIGN", "study_id": "SYN-OTHER-9999", "source_type": "TLF", "document_name": "foreign.pdf",
         "full_text": "Foreign efficacy rate 99.0%.", "heading_numbers": ["11.5"], "page_number": 9, "synthetic": True},
        {"evidence_id": "EV-P34-NA", "study_id": STUDY, "source_type": "SAP", "document_name": "sap.pdf", "page_number": 6,
         "title": "Applicability statement", "full_text": "This heading has an explicit non-applicability statement. No analysis of this type was planned.",
         "heading_numbers": ["11.5.4"], "applicability": "NOT_APPLICABLE", "heading_number": "11.5.4", "identity_status": "ACCEPTED_FOR_PACKAGE", "synthetic": True},
        {"evidence_id": "EV-P34-DEVIATION", "study_id": STUDY, "source_type": "PROTOCOL", "document_name": "deviations.pdf",
         "page_number": 8, "full_text": "There were zero protocol deviations.", "heading_numbers": ["10.2"],
         "extraction_status": "FAILED", "synthetic": True},
    ]
    import csr_population_engine as population
    rows.extend(population.parse_csv_records("measure,value\nassigned,20\nreceived treatment,20\n", study_id=STUDY, document_name="disposition.csv", evidence_id="EV-P34-DISP", heading_numbers=["10.1"]))
    return rows


def _sources() -> list[dict]:
    import csr_population_engine as population
    documents = [
        {"study_id": STUDY, "document_id": "protocol", "document_type": "PROTOCOL", "title": "Synthetic protocol", "version": "synthetic-1", "format": "pdf", "extraction_status": "SEE_EXTRACT_RUN", "page_count": 1, "eligible": True},
        {"study_id": STUDY, "document_id": "sap", "document_type": "SAP", "title": "Synthetic SAP", "version": "synthetic-1", "format": "pdf", "extraction_status": "PARSED", "page_count": 1, "eligible": True},
        {"study_id": STUDY, "document_id": "results", "document_type": "TLF", "title": "Synthetic result tables", "version": "synthetic-1", "format": "structured-record", "extraction_status": "PARSED", "record_count": 10, "eligible": True},
        {"study_id": STUDY, "document_id": "disposition", "document_type": "DATASET", "title": "Disposition", "version": "synthetic-1", "format": "csv", "extraction_status": "PARSED", "record_count": 1, "eligible": True},
        {"study_id": STUDY, "document_id": "deviations", "document_type": "PROTOCOL", "title": "Deviations", "version": "synthetic-1", "format": "pdf", "extraction_status": "FAILED", "page_count": 1, "heading_numbers": ["10.2"], "warning": "Extraction failed. The file was not treated as empty.", "eligible": True},
        {"study_id": "SYN-OTHER-9999", "document_id": "foreign", "document_type": "TLF", "title": "Foreign efficacy", "format": "pdf", "extraction_status": "NOT_USED", "eligible": False},
    ]
    return population.inventory_sources(documents)


def _write_csv(name: str, rows: list[dict]) -> None:
    keys = []
    for row in rows:
        for key in row:
            if key not in keys:
                keys.append(key)
    with (OUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys or ["empty"])
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value) if isinstance(value, (list, dict)) else value for key, value in row.items()})


def _run_one(script: str) -> dict:
    before = _sha(PRODUCTION_DB)
    try:
        completed = subprocess.run([sys.executable, str(ROOT / script)], cwd=str(ROOT), env=_env(CSR_PHASE_OUTPUT_ROOT=str(REGRESSION), CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        return {"command": f"python {script}", "exit_code": None, "passed": 0, "failed": 1, "status": "FAIL"}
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


def _protected() -> list[str]:
    prior = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    paths = list(prior["hashes"])
    for index in range(18, 34):
        directory = ROOT / f"oncology_phase{index}_acceptance"
        if not directory.exists():
            directory = ROOT / f"oncology_phase{index}_compatibility"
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


def test_phase34_acceptance():
    import csr_export
    import csr_full_template as full
    import csr_heading_match as headings
    import csr_population_engine as population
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
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
    rows = _rows()
    sources = _sources()
    assessed = full.assess_sections(inventory, rows, study_id=STUDY)
    sections = assessed["sections"]
    for section in sections:
        section["study_id"] = STUDY
    plan = population.insertion_plan(sections, rows, study_id=STUDY)
    diagnostics = population.diagnose_headings(sections, rows, sources, plan, study_id=STUDY)
    by_draft = {item["heading_number"]: item for item in plan}
    by_reason = {item["heading_number"]: item["diagnostic_reason"] for item in diagnostics}
    objective = by_draft["8"]["text"]
    conflict = by_draft["11.2"]["text"]
    checks = {
        "headings": len(inventory) == 75 and len(diagnostics) == 75,
        "sources": len(sources) == 6 and any(item["format"] == "csv" and item["extraction_status"] == "PARSED" for item in sources),
        "objective_paragraph": "primary objective" in objective.casefold() and "Week 24" in objective and "EV-P34-8" in objective and "Draft, not approved." in objective,
        "design_distinct": "randomized comparison" in by_draft["9.1"]["text"] and "randomized comparison" not in by_draft["8"]["text"],
        "disposition_csv": "assigned: 20" in by_draft["10.1"]["text"],
        "conflict_open": "64 years" in conflict and "70 years" in conflict and "Neither value is selected" in conflict and "EV-P33-BASE" in conflict,
        "ae_sae": "40.0%" in by_draft["12.2.2"]["text"] and "10.0%" not in by_draft["12.2.2"]["text"] and "10.0%" in by_draft["12.3"]["text"],
        "na_only": by_reason["11.5.4"] == "EXPLICITLY_NOT_APPLICABLE" and sum(1 for item in diagnostics if item["diagnostic_reason"] == "EXPLICITLY_NOT_APPLICABLE") == 1,
        "failed_extract": by_reason["10.2"] == "EXTRACTION_INCOMPLETE" and all("zero protocol deviations" not in item["text"].casefold() for item in plan),
        "foreign": all("99.0%" not in item["text"] for item in plan),
        "conclusion_blocked": by_reason["11.5.6"] == "DEPENDENCY_NOT_READY" and "11.5.6" not in by_draft,
        "empty_explained": all(item["diagnostic_reason"] for item in diagnostics),
        "gate": all(item["accepted_for_population"] is False for item in plan) and assessed["status_counts"].get("POPULATED", 0) == 0,
        "percentages": headings.percentage_conflicts(RESULTS["EV-P34-AE"]) == [] and headings.percentage_conflicts(RESULTS["EV-P34-SAE"]) == [],
        "more_than_phase33": len(plan) > 11,
        "inserted_objective": False,
        "inserted_conflict": False,
        "headings_preserved": False,
        "idempotent": False,
        "study_id": False,
        "foreign_absent": False,
        "pdf_reopened": False,
    }
    ledger = review.new_ledger()
    refused = None
    for number in ("9.1.1", "11.2", "11.4"):
        item = review.build_queue_item(next(section for section in sections if section["heading_number"] == number), study_id=STUDY, package_id="SYN-P34-PACKAGE", evidence_text=RESULTS)
        refused = review.decide(ledger, item, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Must not approve the conflict.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    checks["approval_blocked"] = refused["persisted"] is False and refused["reason"] == "UNRESOLVED_VALIDATION"
    report = quality.evaluate(sections, rows, ledger, study_id=STUDY, run_id="P34-SYN-8801", timestamp=NOW, inventory_order=[row.get("heading_number") for row in inventory])
    checks["quality_conflict"] = any(item.get("heading_id") == "11.2" and item.get("severity") == "CRITICAL" and item.get("resolution") == "OPEN" for item in report["findings"])
    extraction = _extract()
    if extraction.get("status") == "PASS":
        for item in sources:
            if item.get("document_id") == "protocol":
                item["extraction_status"] = "PASS"
                item["warning"] = "extract_pdf recovered the study identifier and the primary objective from the text layer."
    exported = _export(template)
    insertion = {"inserted": [], "skipped": []}
    docx = next(iter((REGRESSION / "word_export").glob("phase34*.docx")), None)
    pdf = OUT / "phase34_synthetic.pdf"
    if docx is not None:
        shutil.copyfile(docx, OUT / docx.name)
        insertion = population.insert_drafts(str(OUT / docx.name), plan, pdf_path=str(pdf))
        rerun = population.insert_drafts(str(OUT / docx.name), plan, pdf_path=str(pdf))
        import tests_phase33_acceptance as prior
        parts = prior._under(OUT / docx.name)
        checks["inserted_objective"] = "primary objective" in prior._body_for(parts, "STUDY OBJECTIVES").casefold()
        checks["inserted_conflict"] = "Neither value is selected" in prior._body_for(parts, "DEMOGRAPHIC AND OTHER BASELINE CHARACTERISTICS")
        checks["headings_preserved"] = sum(1 for item in parts["headings"] if item.strip()) == 75
        checks["idempotent"] = len(rerun.get("skipped") or []) == len(plan)
        checks["study_id"] = STUDY in parts["full_text"]
        checks["foreign_absent"] = "99.0%" not in parts["full_text"]
    if pdf.exists():
        import fitz
        opened = fitz.open(str(pdf))
        text = "\n".join(page.get_text("text") for page in opened)
        checks["pdf_pages"] = opened.page_count
        opened.close()
        checks["pdf_reopened"] = "primary objective" in text.casefold() and "64 years" in text and "70 years" in text
    suites = []
    stopped = False
    for script in ("tests_phase9_gate.py", "tests_phase10_table_integrity.py", "tests_phase11_provenance.py", "tests_phase12_provenance.py", "tests_phase13_identity_review.py", "tests_phase14_reviewer_adjudication.py", "tests_phase15_reviewer_authorization.py", "tests_phase16_oidc_validation.py", "tests_regression.py", "tests_export_bridge.py", "tests_csr_intelligence.py", "tests_master_prompt.py", "tests_csr_section_integrity.py"):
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
        ("tests_phase19_compatibility.py", "Would rewrite Phase 19 reports and can write STUDY-1 into the evidence database."),
        ("tests_phase20_compatibility.py", "Would rewrite Phase 20 reports."),
        ("tests_phase21_acceptance.py", "Would rewrite Phase 21 reports."),
        ("tests_phase22_acceptance.py", "Would rewrite Phase 22 reports."),
        ("tests_phase23_acceptance.py", "Would rewrite Phase 23 reports."),
        ("tests_phase24_acceptance.py", "Would rewrite Phase 24 reports."),
        ("tests_phase25_acceptance.py", "Would rewrite Phase 25 reports."),
        ("tests_phase26_acceptance.py", "Would rewrite Phase 26 reports."),
        ("tests_phase27_acceptance.py", "Would rewrite Phase 27 reports."),
        ("tests_phase28_acceptance.py", "Would rewrite Phase 28 reports."),
        ("tests_phase29_acceptance.py", "Would rewrite Phase 29 reports."),
        ("tests_phase30_acceptance.py", "Would rewrite the Phase 30 report."),
        ("tests_phase31_acceptance.py", "Would rewrite the Phase 31 report."),
        ("tests_phase32_acceptance.py", "Would rewrite the Phase 32 report."),
        ("tests_phase33_acceptance.py", "Would rewrite the Phase 33 report. Existing status PARTIAL."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    specs = population.mark_containers(population.build_heading_specs(inventory), plan)
    (OUT / "csr_heading_spec.json").write_text(json.dumps({"headings": specs}, indent=2), encoding="utf-8")
    _write_csv("source_inventory.csv", sources)
    _write_csv("heading_source_mapping.csv", [{"heading_number": item["heading_number"], "evidence_ids": item["evidence_ids"], "kind": item["kind"], "candidate_kind": "deterministic_wording"} for item in plan])
    _write_csv("heading_population_matrix.csv", [{"heading_number": item["heading_number"], "heading": item["heading"], "reason": item["diagnostic_reason"], "population_status": item["population_status"], "draft": item["draft_kind"], "accepted_for_population": False} for item in diagnostics])
    _write_csv("empty_heading_diagnostics.csv", diagnostics)
    _write_csv("content_traceability.csv", [{"heading_number": item["heading_number"], "evidence_ids": item["evidence_ids"], "text": item["text"]} for item in plan])
    reason_counts = {}
    for item in diagnostics:
        reason_counts[item["diagnostic_reason"]] = reason_counts.get(item["diagnostic_reason"], 0) + 1
    summary = {
        "study_id": STUDY, "synthetic": True, "sources_inventoried": len(sources),
        "sources_extracted_or_parsed": sum(1 for item in sources if item["extraction_status"] in {"PARSED", "PASS"}),
        "headings": 75, "drafts": len(plan), "inserted": len(insertion.get("inserted") or []),
        "diagnostic_counts": reason_counts, "populated": 0, "final_csr_authorized": False,
        "model_calls": {"drafting_gemma4_latest": "NOT_RUN", "extraction_gemma4_31b": extraction.get("model_call"), "embeddings_nomic_embed_text": "NOT_RUN"},
        "extraction": extraction, "pdf_pages": checks.get("pdf_pages"),
        "phase33_gap": "Phase 33 drafted only 11 allow-listed headings. Headings with no assigned source stayed empty for that reason, not because every heading had been searched.",
    }
    (OUT / "population_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    phase_status = "FAIL" if differences or suite_failed or not all(value is True and not isinstance(value, int) for value in checks.values() if not isinstance(value, int)) else "PARTIAL"
    # integer checks such as pdf_pages are informational
    required = {key: value for key, value in checks.items() if isinstance(value, bool)}
    phase_status = "FAIL" if differences or suite_failed or not all(required.values()) else "PARTIAL"
    suite_lines = "\n".join(f"- `{item['command']}` — {item['status']}" + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "") + (f". {item.get('reason')}" if item.get("reason") else "") for item in suites)
    (OUT / "test_results.md").write_text("# Phase 34 tests\n\nCommand: `python tests_phase34_acceptance.py`\n\n" + "\n".join(f"- {key}: {value}" for key, value in checks.items()) + "\n\n" + suite_lines + "\n", encoding="utf-8")
    (OUT / "PHASE34_REPORT.md").write_text(
        f"""# Phase 34 source discovery and heading population

Phase status: {phase_status}.

Synthetic study {STUDY}. These drafts are not clinical validation. The oncology CSR remains REVIEW_REQUIRED. Final authorization remains blocked. POPULATED remains 0.

## Why Phase 33 left 64 headings empty

The Phase 33 drafter only wrote headings 9.1.1, 11.2, 11.4, 11.5, 11.5.4, 12.1, 12.2.2, 12.3, 12.4, 12.5, and 12.6. The fixture had result tables for those sections and no protocol or SAP passage for the others. Empty was therefore an allow-list and missing-source result. It was not a finding that every other heading had been searched and found unsupported.

## This run

Sources inventoried: {len(sources)}. Parsed or structured sources include the protocol passages, SAP passages, result tables, and disposition CSV. The deviations file is FAILED and was not read as an empty document. The foreign file is not eligible.
Drafts: {len(plan)}. Inserted: {len(insertion.get('inserted') or [])}. Diagnostic counts: {json.dumps(reason_counts)}.
Every heading has one diagnostic reason. Conclusions in 11.5.6, 12.7, and 13 stay dependency-blocked while the age conflict is open.
Ages 64 and 70 remain unresolved in 9.1.1, 11.2, and 11.4. The 40.0% and 10.0% rates stay on their own sources.
Extraction: {extraction.get('status')}. Model call: {extraction.get('model_call')}. LLM calls: {extraction.get('llm_calls')}. Drafting gemma4:latest: NOT_RUN. Embeddings: NOT_RUN.
Fresh PDF pages: {checks.get('pdf_pages')}.
Protected differences: {len(differences)}. Template unchanged: {before[str(template)] == after[str(template)]}.
Browser verification: NOT_RUN. Authentication: BLOCKED_NOT_CONFIGURED.
Excel files were not tested. CSV parsing was tested. PDF extraction uses the existing extract_pdf path.

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    assert all(required.values()), {key: value for key, value in required.items() if not value}
    assert not differences, differences
    assert not suite_failed


def _extract() -> dict:
    import fitz
    folder = REGRESSION / "text_extract"
    folder.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    page = document.new_page()
    y = 72
    page.insert_text((72, y), f"Protocol Number: {STUDY}")
    y += 16
    for sentence in PASSAGES.values():
        page.insert_text((72, y), sentence[:140])
        y += 14
        if y > 760:
            page = document.new_page()
            y = 72
    target = folder / "protocol.pdf"
    document.save(str(target))
    document.close()
    script = folder / "run_extract.py"
    script.write_text(
        "import json, os, socket, sys\nfrom pathlib import Path\n"
        "os.environ['CSR_LLM_ROUTING']='local'\nos.environ['OLLAMA_LOCAL_URL']='http://127.0.0.1:11434'\n"
        "os.environ['OLLAMA_MODEL']='gemma4:31b'\nos.environ['OLLAMA_VISION_MODEL']='gemma4:31b'\n"
        "os.environ['OLLAMA_TIMEOUT_SECONDS']='40'\nos.environ['DATABASE_URL']='sqlite:///'+Path(sys.argv[2]).as_posix()\n"
        "os.environ['STORAGE_ROOT']=sys.argv[3]\nos.environ.pop('OLLAMA_API_KEY', None)\nsys.path.insert(0, sys.argv[1])\n"
        "orig=socket.socket.connect\n"
        "def guard(self, address):\n host=address[0] if isinstance(address, tuple) else str(address)\n"
        " if host not in {'127.0.0.1','localhost','::1'}:\n  raise OSError('EXTERNAL_NETWORK_BLOCKED')\n return orig(self, address)\n"
        "socket.socket.connect=guard\nimport pip_bridge\n"
        "result=pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), 'protocol.pdf', lambda *_: None)\n"
        "texts=[]\n"
        "for extracted in result.pages:\n"
        " for region in extracted.regions:\n  texts.append(region.text or '')\n"
        "joined='\\n'.join(texts)\n"
        "Path(sys.argv[5]).write_text(json.dumps({'status':'RETURNED','llm_calls':int((result.llm or {}).get('calls') or 0),'base_url':os.getenv('OLLAMA_BASE_URL'),'model':os.getenv('OLLAMA_MODEL'),'study_present':'SYN-P34-8801' in joined,'objective':'primary objective' in joined.casefold()}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "extract_result.json"
    try:
        completed = subprocess.run([sys.executable, str(script), str(ROOT), str(folder / "pip.sqlite"), str(folder / "objects"), str(target), str(result_path)], cwd=str(ROOT), env=_env(CSR_LLM_ROUTING="local", OLLAMA_MODEL="gemma4:31b", OLLAMA_VISION_MODEL="gemma4:31b"), capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": "TIMEOUT"}
    if completed.returncode != 0 or not result_path.exists():
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": (completed.stderr or "")[-300:]}
    body = json.loads(result_path.read_text(encoding="utf-8"))
    body["model_call"] = "EXECUTED" if body.get("llm_calls") else "NOT_RUN"
    body["status"] = "PASS" if body.get("study_present") and body.get("objective") and "ollama.com" not in (body.get("base_url") or "") else "FAILED"
    return body


def _export(template: Path) -> dict:
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    script = probe / "run_fill_template.py"
    script.write_text(Path(ROOT / "tests_phase33_acceptance.py").read_text(encoding="utf-8").split("def _export")[0] + "print('skip')\n", encoding="utf-8")
    # Use the Phase 33 filler with P34 identifiers by writing a small script.
    script.write_text(
        "import sys, types\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\nimport fitz, csr_builder, csr_export\n"
        "out=Path(sys.argv[2]); template=sys.argv[3]; study=sys.argv[4]\n"
        "document=fitz.open(); page=document.new_page(); page.insert_text((72,72), f'Protocol Number: {study}')\n"
        "payload=document.tobytes(); document.close()\n"
        "def doc(kind, name):\n return {'kind':kind,'name':name,'result':types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs=[doc('protocol','protocol.pdf'), doc('sap','sap.pdf'), doc('tlf','tlf.pdf')]\n"
        "cover=csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={'study_title':csr_builder.CSRValue('Synthetic Phase 34 Cardiology Study','manual'),'protocol':csr_builder.CSRValue(study,'manual'),'test_drug':csr_builder.CSRValue('SYN-P34 stent','manual'),'indication':csr_builder.CSRValue('Coronary artery disease','manual'),'sponsors':csr_builder.CSRValue('Synthetic Sponsor Unit','manual'),'clinical_phase':csr_builder.CSRValue('2','manual'),'study_description':csr_builder.CSRValue('Synthetic Phase 34 cardiology study package.','manual')})\n"
        "def item(key, name, section, left, right, note):\n return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Value |\\n| --- | --- |\\n| '+left+' | '+right+' |', footnote=note, caption=name)\n"
        "items=[item('EV-P34-EFF','Table P34 Efficacy','11.5','SYN','6/20 (30.0%)','p34 efficacy footnote'), item('EV-P34-BASE','Table P34 Baseline age','11.2','ALPHA','64 years','p34 baseline footnote'), item('EV-P34-BASE2','Table P34 Baseline age alternate','11.2','ALPHA','70 years','p34 conflict footnote'), item('EV-P34-EXP','Table P34 Extent of exposure','12.1','SYN','exposed 20','p34 exposure footnote'), item('EV-P34-AE','Table P34 Adverse events','12.2.2','SYN','8/20 (40.0%)','p34 ae footnote'), item('EV-P34-SAE','Table P34 Serious adverse events','12.3','SYN','2/20 (10.0%)','p34 sae footnote'), item('EV-P34-DEATH','Table P34 Deaths','12.4','SYN','1/20 (5.0%)','p34 death footnote'), item('EV-P34-LAB','Table P34 Laboratory','12.5','SYN','13.4 g/dL','p34 lab footnote'), item('EV-P34-VITAL','Table P34 Vital signs','12.6','SYN','128 mmHg','p34 vital footnote')]\n"
        "try:\n exported=csr_export.fill_template(template, cover, items, 'phase34_synthetic', str(out), package_docs=docs)\n status, error='RETURNED',''\nexcept Exception as exc:\n exported, status, error={}, 'BLOCKED', type(exc).__name__+': '+str(exc)[:300]\n"
        "(out/'word_result.json').write_text(__import__('json').dumps({'status':status,'error':error}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        completed = subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY], cwd=str(ROOT), env=_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=300)
        timed_out = False
    except subprocess.TimeoutExpired:
        completed, timed_out = None, True
    produced = list(probe.glob("phase34*.docx"))
    return {"status": "BLOCKED" if timed_out or not produced else "PASS", "error": "" if completed is None else (completed.stderr or "")[-200:]}


if __name__ == "__main__":
    try:
        test_phase34_acceptance()
    except Exception as exc:
        print("FAIL test_phase34_acceptance " + type(exc).__name__ + ": " + str(exc)[:800])
        raise SystemExit(1)
    print("PARTIAL test_phase34_acceptance")
    print("1 passed, 0 failed, 1 total")
