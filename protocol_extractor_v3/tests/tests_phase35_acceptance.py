"""Phase 35 content intelligence. Synthetic drafts are not clinical approval."""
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
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT.parent / "pip-platform" / "apps" / "api"
OUT = ROOT / "oncology_phase35_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase35_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
PHASE34 = ROOT / "oncology_phase34_acceptance" / "population_summary.json"
STUDY = "SYN-P35-8801"
NOW = "2026-10-19T18:40:00+00:00"
FIXTURE = {"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase35-population"}
PASSAGES = {
    "5.3": "Written informed consent is required before any study procedure.",
    "7.2": "The study rationale is to estimate the response rate of the SYN-P35 stent at Week 24.",
    "8": "The primary objective is to estimate the response rate at Week 24.",
    "9.1": "The study design is a randomized comparison of Arm SYN and Arm ALPHA.",
    "9.1.2": "The study location is one synthetic center.",
    "9.3.1": "Inclusion criteria: patients aged 18 years or older.",
    "9.3.2": "Exclusion criteria: prior stent placement.",
    "9.4.1": "Treatments administered: Arm SYN receives the SYN-P35 stent.",
    "9.4.6": "Blinding: the study is open-label.",
    "9.5.1": "Efficacy is assessed as the response rate at Week 24. Safety assessments include adverse events, laboratory tests, and vital signs.",
    "9.5.3": "The efficacy variable is the response rate at Week 24.",
    "9.7.1": "The SAP prespecifies estimation of the response rate at Week 24. No hypothesis test is specified.",
    "9.7.2": "The planned sample size is 20 patients.",
    "11.1": "The analysis set includes patients who received the assigned stent. The analysis set includes 20 patients.",
    "11.5.2.1": "Missing Week 24 response assessments are not imputed.",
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
        "evidence_id": f"EV-P35-{number.replace('.', '-')}", "study_id": STUDY, "source_type": source,
        "document_name": "protocol.pdf" if source == "PROTOCOL" else "sap.pdf", "document_version": "synthetic-1",
        "page_number": 2, "full_text": PASSAGES[number], "heading_numbers": [number],
        "identity_status": "ACCEPTED_FOR_PACKAGE", "fact_status": "PLANNED", "synthetic": True, "extraction_status": "PARSED",
    }


def _result(identifier, text, headings, title, predecessor=""):
    return {
        "evidence_id": identifier, "predecessor_evidence_id": predecessor, "study_id": STUDY, "source_type": "TLF",
        "document_name": "results.pdf", "document_version": "synthetic-1", "page_number": 4, "title": title,
        "content_type": "TABLE", "full_text": text, "heading_numbers": headings, "identity_status": "ACCEPTED_FOR_PACKAGE",
        "fact_status": "ACTUAL", "synthetic": True, "extraction_status": "PARSED",
    }


def _rows(deviation_text: str) -> list[dict]:
    import csr_population_engine as population
    rows = [
        _passage("5.3", "PROTOCOL"), _passage("7.2", "PROTOCOL"), _passage("8", "PROTOCOL"), _passage("9.1", "PROTOCOL"),
        _passage("9.1.2", "PROTOCOL"), _passage("9.3.1", "PROTOCOL"), _passage("9.3.2", "PROTOCOL"), _passage("9.4.1", "PROTOCOL"),
        _passage("9.4.6", "PROTOCOL"), _passage("9.5.1", "PROTOCOL"), _passage("9.5.3", "PROTOCOL"), _passage("9.7.2", "PROTOCOL"),
        _passage("9.7.1", "SAP"), _passage("11.1", "SAP"), _passage("11.5.2.1", "SAP"),
        _result("EV-P35-END", "Primary endpoint: response rate at Week 24. This endpoint is planned.", ["11.5.1"], "Primary endpoint"),
        _result("EV-P35-EFF", "Table P35 Efficacy. Arm SYN. Response 6/20 (30.0%). Footnote: p35 efficacy footnote.", ["11.5"], "Table P35 Efficacy"),
        _result("EV-P35-BASE", "Table P35 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p35 baseline footnote.", ["9.1.1", "11.2", "11.4"], "Table P35 Baseline age", "EV-P34-BASE"),
        _result("EV-P35-BASE2", "Table P35 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p35 conflict footnote.", ["9.1.1", "11.2", "11.4"], "Table P35 Baseline age alternate", "EV-P34-BASE2"),
        _result("EV-P35-EXP", "Table P35 Extent of exposure. Arm SYN. Number exposed 20. Footnote: p35 exposure footnote.", ["12.1"], "Table P35 Extent of exposure"),
        _result("EV-P35-AE", "Table P35 Adverse events. Arm SYN. Adverse event 8/20 (40.0%). Footnote: p35 ae footnote.", ["12.2.2"], "Table P35 Adverse events"),
        _result("EV-P35-SAE", "Table P35 Serious adverse events. Arm SYN. SAE 2/20 (10.0%). Footnote: p35 sae footnote.", ["12.3"], "Table P35 Serious adverse events"),
        _result("EV-P35-DEATH", "Table P35 Deaths. Arm SYN. Deaths 1/20 (5.0%). Cause of death: synthetic cardiac event. Footnote: p35 death footnote.", ["12.4"], "Table P35 Deaths"),
        _result("EV-P35-LAB", "Table P35 Laboratory. Arm SYN. Hemoglobin 13.4 g/dL. n=20. Footnote: p35 lab footnote.", ["12.5"], "Table P35 Laboratory"),
        _result("EV-P35-VITAL", "Table P35 Vital signs. Arm SYN. Systolic blood pressure 128 mmHg. n=20. Footnote: p35 vital footnote.", ["12.6"], "Table P35 Vital signs"),
        {"evidence_id": "EV-P35-FOREIGN", "study_id": "SYN-OTHER-9999", "source_type": "TLF", "document_name": "foreign.pdf",
         "full_text": "Foreign efficacy rate 99.0%.", "heading_numbers": ["11.5"], "page_number": 9, "synthetic": True},
        {"evidence_id": "EV-P35-NA", "study_id": STUDY, "source_type": "SAP", "document_name": "sap.pdf", "page_number": 6,
         "title": "Applicability statement", "full_text": "This heading has an explicit non-applicability statement. No analysis of this type was planned.",
         "heading_numbers": ["11.5.4"], "applicability": "NOT_APPLICABLE", "heading_number": "11.5.4", "identity_status": "ACCEPTED_FOR_PACKAGE", "synthetic": True, "extraction_status": "PARSED"},
        {"evidence_id": "EV-P35-AMBIG", "study_id": STUDY, "source_type": "PROTOCOL", "document_name": "protocol.pdf", "page_number": 3,
         "full_text": "A result was observed during the study.", "heading_numbers": [], "mapping_status": "MAPPING_REQUIRES_REVIEW", "synthetic": True, "extraction_status": "PARSED"},
        {"evidence_id": "EV-P35-DEVIATION", "study_id": STUDY, "source_type": "PROTOCOL", "document_name": "deviations.pdf", "page_number": 1,
         "full_text": deviation_text, "heading_numbers": ["10.2"], "extraction_status": "PARSED", "extraction_method": "text_layer_fallback", "synthetic": True},
    ]
    parsed = population.parse_csv_records("measure,value\nassigned,20\nreceived treatment,20\n", study_id=STUDY, document_name="disposition.csv", evidence_id="EV-P35-DISP", heading_numbers=["10.1"])
    for index, row in enumerate(parsed, start=1):
        row["evidence_id"] = f"EV-P35-DISP-{index}"
    rows.extend(parsed)
    return rows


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
    for index in range(18, 35):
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


def _pdfs(folder: Path) -> dict:
    import fitz
    folder.mkdir(parents=True, exist_ok=True)
    deviations = folder / "deviations.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "The Week 24 visit window was exceeded for 1 of 20 participants.")
    document.save(str(deviations))
    document.close()
    blank = folder / "blank_data_quality.pdf"
    document = fitz.open()
    document.new_page()
    document.save(str(blank))
    document.close()
    return {"deviations": deviations, "blank": blank}


def _source_figure(folder: Path) -> dict:
    import fitz
    import csr_content_intelligence as content
    drawn = folder / "source_drawn.png"
    content.render_disposition_figure(str(drawn), [("assigned", 20), ("treated", 20)])
    pdf = folder / "source_figure.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Figure S-1. Assigned 20 and treated 20.")
    page.insert_image(fitz.Rect(72, 96, 400, 280), filename=str(drawn))
    document.save(str(pdf))
    document.close()
    opened = fitz.open(str(pdf))
    images = opened[0].get_images()
    extracted = folder / "source_figure_extracted.png"
    if not images:
        opened.close()
        return {"status": "FAILED", "image_path": "", "figures_found": 0}
    pixmap = fitz.Pixmap(opened, images[0][0])
    if pixmap.n - pixmap.alpha > 3:
        pixmap = fitz.Pixmap(fitz.csRGB, pixmap)
    pixmap.save(str(extracted))
    opened.close()
    return {"status": "PASS", "image_path": str(extracted), "figures_found": len(images), "source_pdf": str(pdf)}


def test_phase35_acceptance():
    import csr_content_intelligence as content
    import csr_export
    import csr_full_template as full
    import csr_heading_match as headings
    import csr_population_engine as population
    import csr_quality_engine as quality
    import csr_section_review as review
    import csr_tlf_render_v4 as tables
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
    folder = REGRESSION / "sources"
    pdfs = _pdfs(folder)
    deviation = content.read_text_layer(str(pdfs["deviations"]))
    blank = content.read_text_layer(str(pdfs["blank"]))
    figure_source = _source_figure(folder)
    generated = content.render_disposition_figure(str(folder / "disposition_generated.png"), [("assigned", 20), ("received treatment", 20)])
    rows = _rows(deviation["text"].strip())
    phase34_counts = json.loads(PHASE34.read_text(encoding="utf-8"))["diagnostic_counts"]
    reconciliation = content.reconcile_counts(phase34_counts, conflict_drafts=3, not_applicable_drafts=1)
    inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
    specs = population.build_heading_specs(inventory)
    assessed = full.assess_sections(inventory, rows, study_id=STUDY)
    sections = assessed["sections"]
    for section in sections:
        section["study_id"] = STUDY
    plan = population.insertion_plan(sections, rows, study_id=STUDY)
    content.enrich_requirements(population.mark_containers(specs, plan))
    sources = population.inventory_sources([
        {"study_id": STUDY, "document_id": "protocol", "document_type": "PROTOCOL", "title": "Synthetic protocol", "version": "synthetic-1", "format": "pdf", "extraction_status": "SEE_EXTRACT_RUN", "page_count": 1, "eligible": True},
        {"study_id": STUDY, "document_id": "sap", "document_type": "SAP", "title": "Synthetic SAP", "version": "synthetic-1", "format": "pdf", "extraction_status": "PARSED", "page_count": 1, "eligible": True},
        {"study_id": STUDY, "document_id": "results", "document_type": "TLF", "title": "Synthetic result tables", "version": "synthetic-1", "format": "structured-record", "extraction_status": "PARSED", "record_count": 10, "eligible": True},
        {"study_id": STUDY, "document_id": "disposition", "document_type": "DATASET", "title": "Disposition", "version": "synthetic-1", "format": "csv", "extraction_status": "PARSED", "record_count": 2, "eligible": True},
        {"study_id": STUDY, "document_id": "deviations", "document_type": "PROTOCOL", "title": "Deviations", "version": "synthetic-1", "format": "pdf", "extraction_status": deviation["extraction_status"], "page_count": deviation["pages_processed"], "eligible": True, "warning": "Phase 34 marked this slot FAILED without opening a PDF. This file was read with the text-layer fallback."},
        {"study_id": STUDY, "document_id": "data-quality-gap", "document_type": "DATASET", "title": "Unreadable data-quality file", "version": "synthetic-1", "format": "pdf", "extraction_status": blank["extraction_status"], "page_count": blank["pages_processed"], "heading_numbers": ["9.6"], "eligible": True, "warning": blank["failure_detail"]},
        {"study_id": "SYN-OTHER-9999", "document_id": "foreign", "document_type": "TLF", "title": "Foreign efficacy", "format": "pdf", "extraction_status": "NOT_USED", "eligible": False},
    ])
    diagnostics = population.diagnose_headings(sections, rows, sources, plan, study_id=STUDY)
    by_draft = {item["heading_number"]: item for item in plan}
    by_reason = {item["heading_number"]: item["diagnostic_reason"] for item in diagnostics}
    table_items = [
        {"study_id": STUDY, "heading_number": "11.5", "title": "Table P35 Efficacy", "evidence_id": "EV-P35-EFF", "document_name": "results.pdf", "document_version": "synthetic-1", "source_location": "results.pdf page 4", "footnote": "p35 efficacy footnote", "markdown": "| Arm | Value |\n| --- | --- |\n| SYN | 6/20 (30.0%) |", "summary": "This table reports the Arm SYN response 6/20 (30.0%).", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "11.2", "title": "Table P35 Baseline age", "evidence_id": "EV-P35-BASE", "document_name": "results.pdf", "document_version": "synthetic-1", "source_location": "results.pdf page 4", "footnote": "p35 baseline footnote", "markdown": "| Arm | Mean age |\n| --- | --- |\n| ALPHA | 64 years |", "summary": "This table reports the Arm ALPHA mean age of 64 years.", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "11.2", "title": "Table P35 Baseline age alternate", "evidence_id": "EV-P35-BASE2", "document_name": "results.pdf", "document_version": "synthetic-1", "source_location": "results.pdf page 4", "footnote": "p35 conflict footnote", "markdown": "| Arm | Mean age |\n| --- | --- |\n| ALPHA | 70 years |", "summary": "This table reports the alternate Arm ALPHA mean age of 70 years.", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "12.1", "title": "Table P35 Extent of exposure", "evidence_id": "EV-P35-EXP", "document_name": "results.pdf", "document_version": "synthetic-1", "footnote": "p35 exposure footnote", "markdown": "| Arm | Exposed |\n| --- | --- |\n| SYN | 20 |", "summary": "This table reports the Arm SYN exposed count of 20.", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "12.2.2", "title": "Summary of adverse events", "evidence_id": "EV-P35-AE", "document_name": "results.pdf", "document_version": "synthetic-1", "footnote": "p35 ae footnote", "markdown": "| Arm | Numerator | Denominator | Percent | Population | Time point | Unit |\n| --- | --- | --- | --- | --- | --- | --- |\n| SYN | 8 | 20 | 40.0 | Arm SYN | Week 24 | % |", "summary": "This table reports Arm SYN adverse events 8/20 (40.0%).", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "12.3", "title": "Summary of serious adverse events", "evidence_id": "EV-P35-SAE", "document_name": "results.pdf", "document_version": "synthetic-1", "footnote": "p35 sae footnote", "markdown": "| Arm | Value |\n| --- | --- |\n| SYN | 2/20 (10.0%) |", "summary": "This table reports Arm SYN serious adverse events 2/20 (10.0%).", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "12.4", "title": "Table P35 Deaths", "evidence_id": "EV-P35-DEATH", "document_name": "results.pdf", "document_version": "synthetic-1", "footnote": "p35 death footnote", "markdown": "| Arm | Value |\n| --- | --- |\n| SYN | 1/20 (5.0%) |", "summary": "This table reports Arm SYN deaths 1/20 (5.0%).", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "12.5", "title": "Table P35 Laboratory", "evidence_id": "EV-P35-LAB", "document_name": "results.pdf", "document_version": "synthetic-1", "footnote": "p35 lab footnote", "markdown": "| Arm | Hemoglobin |\n| --- | --- |\n| SYN | 13.4 g/dL |", "summary": "This table reports Arm SYN hemoglobin 13.4 g/dL.", "origin": "SOURCE_DERIVED"},
        {"study_id": STUDY, "heading_number": "12.6", "title": "Table P35 Vital signs", "evidence_id": "EV-P35-VITAL", "document_name": "results.pdf", "document_version": "synthetic-1", "footnote": "p35 vital footnote", "markdown": "| Arm | Systolic blood pressure |\n| --- | --- |\n| SYN | 128 mmHg |", "summary": "This table reports Arm SYN systolic blood pressure 128 mmHg.", "origin": "SOURCE_DERIVED"},
    ]
    disposition_rows = [row for row in rows if str(row.get("evidence_id") or "").startswith("EV-P35-DISP-")]
    generated_table = content.disposition_table(disposition_rows, study_id=STUDY, evidence_id="EV-P35-DISP", heading_number="10.1")
    table_items.append(generated_table)
    table_items.append({"study_id": "SYN-OTHER-9999", "heading_number": "11.5", "title": "Foreign", "evidence_id": "EV-P35-FOREIGN", "markdown": "| Arm | Value |\n| --- | --- |\n| X | 99.0% |"})
    blocks = content.build_table_blocks(table_items, study_id=STUDY)
    figures = content.build_figure_blocks([
        {"study_id": STUDY, "heading_number": "10.1", "figure_id": "P35-SOURCE", "title": "Source disposition figure", "image_path": figure_source.get("image_path"), "origin": "SOURCE_DERIVED", "document_name": "source_figure.pdf", "document_version": "synthetic-1", "source_location": "source_figure.pdf page 1", "source_figure_id": "Figure S-1", "transformation": "reused_source_image", "validation_status": "VALIDATED_FOR_DISPLAY" if figure_source.get("status") == "PASS" else "FAILED"},
        {"study_id": STUDY, "heading_number": "10.1", "figure_id": "P35-GENERATED", "title": "Disposition counts", "image_path": generated["image_path"], "origin": "GENERATED_FROM_RECORDS", "document_name": "disposition.csv", "document_version": "synthetic-1", "source_location": "disposition.csv", "data_references": ["EV-P35-DISP-1", "EV-P35-DISP-2"], "transformation": "bars_for_recorded_counts_only", "validation_status": "VALIDATED_FOR_DISPLAY"},
    ], study_id=STUDY)
    mapping = content.map_evidence(rows, study_id=STUDY)
    duplicate_kept, duplicate_dropped = tables.unique_for_location([
        type("Item", (), {"evidence_id": "EV-P35-AE", "name": "Summary of adverse events"})(),
        type("Item", (), {"evidence_id": "EV-P35-AE", "name": "Summary of adverse events"})(),
    ])
    conflict = by_draft["11.2"]["text"]
    objective = by_draft["8"]["text"]
    checks = {
        "headings": len(inventory) == 75 and len({row.get("section_id") for row in inventory}) == 75,
        "phase34_reconciliation": reconciliation["primary_sum"] == 75 and reconciliation["apparent_undrafted_if_content_ready_is_the_only_draft_class"] == 52 and reconciliation["headings_without_a_candidate"] == 48,
        "objective_paragraph": "primary objective" in objective.casefold() and "Week 24" in objective and "randomized comparison" not in objective,
        "design_distinct": "randomized comparison" in by_draft["9.1"]["text"] and "primary objective" not in by_draft["9.1"]["text"].casefold(),
        "disposition_csv": "assigned: 20" in by_draft["10.1"]["text"],
        "deviation_recovered": deviation["extraction_status"] == "PASS" and "1 of 20" in by_draft["10.2"]["text"] and "zero protocol deviations" not in by_draft["10.2"]["text"].casefold(),
        "blank_not_zero": blank["extraction_status"] == "FAILED" and blank["narrative_characters"] == 0 and by_reason["9.6"] == "EXTRACTION_INCOMPLETE",
        "conflict_open": "64 years" in conflict and "70 years" in conflict and "Neither value is selected" in conflict and "EV-P34-BASE" in conflict,
        "conflict_choice_rejected": "CONFLICT_VALUE_CHOSEN" in content.validate_narrative("The mean age was 64 years.", [{"full_text": "Mean age 64 years. Mean age 70 years.", "evidence_id": "EV-P35-BASE"}]),
        "ae_sae": "40.0%" in by_draft["12.2.2"]["text"] and "10.0%" not in by_draft["12.2.2"]["text"] and "10.0%" in by_draft["12.3"]["text"] and "40.0%" not in by_draft["12.3"]["text"],
        "na_only": by_reason["11.5.4"] == "EXPLICITLY_NOT_APPLICABLE",
        "foreign": all("99.0%" not in item["text"] for item in plan) and all(item["mapping_outcome"] != "SUPPORTED_MAPPING" for item in mapping if item["evidence_id"] == "EV-P35-FOREIGN"),
        "ambiguous": all("A result was observed" not in item["text"] for item in plan),
        "conclusion_blocked": by_reason["11.5.6"] == "DEPENDENCY_NOT_READY" and "11.5.6" not in by_draft,
        "gate": all(item["accepted_for_population"] is False for item in plan) and assessed["status_counts"].get("POPULATED", 0) == 0,
        "tables_distinct": all(block["table_heading"] and block["table_summary"] and block["table_caption"] and block["table_heading"] != block["table_caption"] for block in blocks) and all(block["table_validation_status"] == "VALIDATED_FOR_DISPLAY" for block in blocks),
        "table_numbers": len({block["table_caption"] for block in blocks}) == len(blocks) and any(block["heading_number"] == "11.2" for block in blocks) and sum(1 for block in blocks if block["heading_number"] == "11.2") == 2,
        "generated_table": any(block["origin"] == "GENERATED_FROM_RECORDS" and "20" in block["markdown"] for block in blocks),
        "figures": figure_source.get("status") == "PASS" and len(figures) == 2 and {item["origin"] for item in figures} == {"SOURCE_DERIVED", "GENERATED_FROM_RECORDS"},
        "duplicate_table": len(duplicate_kept) == 1 and len(duplicate_dropped) == 1,
        "percentages": headings.percentage_conflicts("8/20 (40.0%)") == [] and headings.percentage_conflicts("2/20 (10.0%)") == [],
        "more_than_phase34": len(plan) > 27,
        "ledger_pre": False,
        "model_invoked": False,
        "model_used": False,
        "conflict_not_sent": False,
        "inserted_objective": False,
        "inserted_conflict": False,
        "inserted_deviation": False,
        "table_visible": False,
        "figure_visible": False,
        "wide_table": False,
        "headings_preserved": False,
        "idempotent": False,
        "study_id": False,
        "foreign_absent": False,
        "pdf_reopened": False,
        "figure_images": False,
        "ledger_final": False,
    }
    pre_ledger = content.build_ledger(sections, diagnostics, plan, table_numbers={block["heading_number"] for block in blocks}, figure_numbers={block["heading_number"] for block in figures})
    pre_counts = {}
    for item in pre_ledger:
        pre_counts[item["primary_diagnostic"]] = pre_counts.get(item["primary_diagnostic"], 0) + 1
    checks["ledger_pre"] = len(pre_ledger) == 75 and len({item["heading_id"] for item in pre_ledger}) == 75 and sum(pre_counts.values()) == 75 and all(item["populated"] is False and item["section_approved"] is False and item["final_csr_authorized"] is False for item in pre_ledger)
    early = {key: value for key, value in checks.items() if isinstance(value, bool) and key not in {"model_invoked", "model_used", "conflict_not_sent", "inserted_objective", "inserted_conflict", "inserted_deviation", "table_visible", "figure_visible", "figure_images", "wide_table", "headings_preserved", "idempotent", "study_id", "foreign_absent", "pdf_reopened", "ledger_final", "approval_blocked", "quality_conflict"}}
    failed = {key: value for key, value in early.items() if not value}
    if failed:
        raise AssertionError(failed)
    drafting = content.draft_narratives(plan, rows, timeout=240)
    checks["model_invoked"] = drafting.get("model_call") == "EXECUTED" and str(drafting.get("returned_model") or "").startswith("gemma4:latest") and int(drafting.get("calls") or 0) >= 1
    checks["model_used"] = int(drafting.get("used") or 0) >= 1 and any(item.get("candidate_kind") == "model_generated" and item.get("model_response_used") is True for item in plan)
    checks["conflict_not_sent"] = any(item.get("heading_number") == "11.2" and item.get("model_call") == "NOT_RUN" for item in drafting.get("rows") or []) and "Neither value is selected" in by_draft["11.2"]["text"] and "64 years" in by_draft["11.2"]["text"] and "70 years" in by_draft["11.2"]["text"]
    ledger = review.new_ledger()
    refused = None
    for number in ("9.1.1", "11.2", "11.4"):
        item = review.build_queue_item(next(section for section in sections if section["heading_number"] == number), study_id=STUDY, package_id="SYN-P35-PACKAGE", evidence_text={"EV-P35-BASE": "Mean age 64 years.", "EV-P35-BASE2": "Mean age 70 years."})
        refused = review.decide(ledger, item, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Must not approve the conflict.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    checks["approval_blocked"] = refused["persisted"] is False and refused["reason"] == "UNRESOLVED_VALIDATION"
    report = quality.evaluate(sections, rows, ledger, study_id=STUDY, run_id="P35-SYN-8801", timestamp=NOW, inventory_order=[row.get("heading_number") for row in inventory])
    checks["quality_conflict"] = any(item.get("heading_id") == "11.2" and item.get("severity") == "CRITICAL" and item.get("resolution") == "OPEN" for item in report["findings"])
    extraction = _extract()
    if extraction.get("status") == "PASS":
        for item in sources:
            if item.get("document_id") == "protocol":
                item["extraction_status"] = "PASS"
                item["warning"] = "extract_pdf recovered the study identifier and the primary objective from the text layer."
    exported = _export(template, blocks)
    insertion = {"inserted": [], "skipped": []}
    figure_insertion = {"inserted": [], "skipped": []}
    docx = next(iter((REGRESSION / "word_export").glob("phase35*.docx")), None)
    pdf = OUT / "phase35_synthetic.pdf"
    if docx is not None:
        shutil.copyfile(docx, OUT / docx.name)
        target = OUT / docx.name
        insertion = population.insert_drafts(str(target), plan, pdf_path=str(pdf))
        figure_insertion = content.insert_figures(str(target), figures, sections, pdf_path=str(pdf))
        rerun = population.insert_drafts(str(target), plan, pdf_path=str(pdf))
        figure_rerun = content.insert_figures(str(target), figures, sections, pdf_path=str(pdf))
        import tests_phase33_acceptance as prior
        parts = prior._under(target)
        body = parts["full_text"]
        checks["inserted_objective"] = "primary objective" in prior._body_for(parts, "STUDY OBJECTIVES").casefold()
        checks["inserted_conflict"] = "Neither value is selected" in prior._body_for(parts, "DEMOGRAPHIC AND OTHER BASELINE CHARACTERISTICS")
        checks["inserted_deviation"] = "1 of 20" in prior._body_for(parts, "PROTOCOL DEVIATIONS")
        checks["table_visible"] = "8/20 (40.0%)" in body and "p35 ae footnote" in body and "Table 12.2.2-1. Summary of adverse events" in body
        checks["figure_visible"] = "CSR-FIGURE:FIG-P35-SOURCE" in body and "CSR-FIGURE:FIG-P35-GENERATED" in body
        checks["wide_table"] = all(header in body for header in ("Numerator", "Denominator", "Percent", "Population", "Time point"))
        checks["headings_preserved"] = sum(1 for item in parts["headings"] if item.strip()) == 75
        checks["idempotent"] = len(rerun.get("skipped") or []) == len(plan) and len(figure_rerun.get("skipped") or []) == len(figures)
        checks["study_id"] = STUDY in body
        checks["foreign_absent"] = "99.0%" not in body and "zero protocol deviations" not in body.casefold()
        with zipfile.ZipFile(target) as package:
            checks["figure_images"] = sum(1 for name in package.namelist() if name.startswith("word/media/")) >= 2
    if pdf.exists():
        import fitz
        opened = fitz.open(str(pdf))
        text = "\n".join(page.get_text("text") for page in opened)
        checks["pdf_pages"] = opened.page_count
        opened.close()
        checks["pdf_reopened"] = "primary objective" in text.casefold() and "64 years" in text and "70 years" in text and "99.0%" not in text
    final_ledger = content.build_ledger(sections, diagnostics, plan, inserted_ids=set(insertion.get("inserted") or []), table_numbers={block["heading_number"] for block in blocks}, figure_numbers={block["heading_number"] for block in figures})
    final_counts = {}
    for item in final_ledger:
        final_counts[item["primary_diagnostic"]] = final_counts.get(item["primary_diagnostic"], 0) + 1
    drafted = sum(1 for item in final_ledger if item["candidate_generated"])
    bearing = sum(1 for item in final_ledger if item["primary_diagnostic"] in content.DRAFT_BEARING)
    checks["ledger_final"] = len(final_ledger) == 75 and sum(final_counts.values()) == 75 and drafted == bearing and drafted == len(plan) and all(item["populated"] is False for item in final_ledger)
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
        ("tests_phase33_acceptance.py", "Would rewrite the Phase 33 report."),
        ("tests_phase34_acceptance.py", "Would rewrite the Phase 34 report. Existing status PARTIAL."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    (OUT / "csr_heading_spec.json").write_text(json.dumps({"headings": specs}, indent=2), encoding="utf-8")
    (OUT / "heading_ledger.json").write_text(json.dumps({"headings": final_ledger, "primary_counts": final_counts, "phase34_reconciliation": reconciliation}, indent=2), encoding="utf-8")
    _write_csv("heading_ledger.csv", final_ledger)
    _write_csv("source_inventory.csv", sources)
    (OUT / "extraction_coverage.json").write_text(json.dumps({
        "narrative": {"deviations": deviation, "blank_data_quality": {key: value for key, value in blank.items() if key != "text"}, "protocol_extract_pdf": extraction},
        "tables": {"discovered": len(blocks), "source_derived": sum(1 for item in blocks if item["origin"] == "SOURCE_DERIVED"), "generated": sum(1 for item in blocks if item["origin"] == "GENERATED_FROM_RECORDS"), "limitation": "Structured result records were supplied as tables. A PARSED status does not mean a PDF table parser recovered every grid."},
        "figures": {"discovered": len(figures), "source_extraction": figure_source.get("status"), "source_images_found": figure_source.get("figures_found"), "generated": 1},
        "embeddings": "NOT_RUN",
    }, indent=2, default=str), encoding="utf-8")
    _write_csv("evidence_heading_mapping.csv", mapping)
    _write_csv("heading_population_matrix.csv", [{"heading_number": item["heading_number"], "heading": item["heading_text"], "primary_diagnostic": item["primary_diagnostic"], "secondary_flags": item["secondary_flags"], "population_status": item["population_status"], "candidate_generated": item["candidate_generated"], "inserted_into_docx": item["inserted_into_docx"], "accepted_for_population": False, "populated": False} for item in final_ledger])
    _write_csv("empty_heading_diagnostics.csv", [item for item in final_ledger if not item["candidate_generated"]])
    (OUT / "narrative_drafting_log.json").write_text(json.dumps(drafting, indent=2), encoding="utf-8")
    _write_csv("content_traceability.csv", [{"heading_number": item["heading_number"], "evidence_ids": item["evidence_ids"], "candidate_kind": item.get("candidate_kind"), "model_response_used": item.get("model_response_used", False), "text": item["text"]} for item in plan])
    _write_csv("table_inventory.csv", blocks)
    _write_csv("table_validation.csv", [{"content_block_id": item["content_block_id"], "table_heading": item["table_heading"], "table_summary": item["table_summary"], "table_caption": item["table_caption"], "table_validation_status": item["table_validation_status"], "validation_findings": item["validation_findings"]} for item in blocks])
    _write_csv("figure_inventory.csv", figures)
    (OUT / "transformation_metadata.json").write_text(json.dumps({"tables": blocks, "figures": figures}, indent=2), encoding="utf-8")
    summary = {
        "study_id": STUDY, "synthetic": True, "headings": 75, "drafts": len(plan),
        "narrative_inserted": len(insertion.get("inserted") or []), "tables_discovered": len(blocks),
        "tables_mapped": len(blocks), "tables_inserted_by_template_fill": len(blocks),
        "figures_discovered": len(figures), "figures_inserted": len(figure_insertion.get("inserted") or []),
        "source_derived_tables": sum(1 for item in blocks if item["origin"] == "SOURCE_DERIVED"),
        "generated_tables": sum(1 for item in blocks if item["origin"] == "GENERATED_FROM_RECORDS"),
        "primary_counts": final_counts, "populated": 0, "final_csr_authorized": False,
        "model_calls": {"drafting_gemma4_latest": drafting.get("model_call"), "drafting_calls": drafting.get("calls"), "drafting_responses_used": drafting.get("used"), "extraction_gemma4_31b": extraction.get("model_call"), "embeddings_nomic_embed_text": "NOT_RUN"},
        "phase34_reconciliation": reconciliation,
    }
    (OUT / "population_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    (OUT / "integrity_report.json").write_text(json.dumps({"protected_differences": differences, "template_unchanged": before[str(template)] == after[str(template)], "production_database_hash_before": before.get("csr_evidence.sqlite"), "production_database_hash_after": after.get("csr_evidence.sqlite")}, indent=2), encoding="utf-8")
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    required = {key: value for key, value in checks.items() if isinstance(value, bool)}
    phase_status = "FAIL" if differences or suite_failed or not all(required.values()) else "PARTIAL"
    suite_lines = "\n".join(f"- `{item['command']}` — {item['status']}" + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "") + (f". {item.get('reason')}" if item.get("reason") else "") for item in suites)
    (OUT / "test_results.md").write_text("# Phase 35 tests\n\nCommand: `python tests_phase35_acceptance.py`\n\n" + "\n".join(f"- {key}: {value}" for key, value in checks.items()) + "\n\n" + suite_lines + "\n", encoding="utf-8")
    (OUT / "PHASE35_REPORT.md").write_text(
        f"""# Phase 35 content intelligence

Phase status: {phase_status}.

Synthetic study {STUDY}. This run is not clinical validation. The oncology CSR remains REVIEW_REQUIRED. Final authorization remains blocked. POPULATED remains 0.

## Phase 34 diagnostic reconciliation

The Phase 34 primary categories already summed to 75. Subtracting only CONTENT_READY_FOR_DRAFT (23) left 52. That 52 included 3 conflict drafts and 1 not-applicable draft. Headings without a candidate were 48. Primary diagnostics are mutually exclusive. Draft presence is a separate stage, so a conflict draft is not counted as an empty heading.

{reconciliation['explanation']}

## This run

Sources inventoried: {len(sources)}. Deviations text-layer fallback: {deviation['extraction_status']}. Blank data-quality file: {blank['extraction_status']} ({blank['failure_detail']}).
The Phase 34 deviations failure was a fixture status. No deviations PDF was opened in that run, and the zero-deviation sentence was not drafted. This run opened a text PDF and did not create a zero-deviation statement.
Drafts: {len(plan)}. Narrative inserted: {len(insertion.get('inserted') or [])}. Tables: {len(blocks)}. Figures discovered: {len(figures)}. Figures inserted: {len(figure_insertion.get('inserted') or [])}.
Primary counts: {json.dumps(final_counts)}.
Ages 64 and 70 remain unresolved in 9.1.1, 11.2, and 11.4. AE 40.0% stays on EV-P35-AE. SAE 10.0% stays on EV-P35-SAE. Foreign 99.0% stays out.
Drafting model: {drafting.get('model_call')}. Returned model: {drafting.get('returned_model')}. Calls: {drafting.get('calls')}. Responses used: {drafting.get('used')}. Unused replies stayed deterministic and are not described as model narrative.
Extraction: {extraction.get('status')}. Model call: {extraction.get('model_call')}. LLM calls: {extraction.get('llm_calls')}. Embeddings: NOT_RUN.
Fresh PDF pages: {checks.get('pdf_pages')}.
Protected differences: {len(differences)}. Template unchanged: {before[str(template)] == after[str(template)]}.
Browser verification: NOT_RUN. Authentication: BLOCKED_NOT_CONFIGURED.
Excel files were not tested. CSV parsing was tested. PDF text fallback does not replace extract_pdf.

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    assert all(required.values()), {key: value for key, value in required.items() if not value}
    assert not differences, differences
    assert not suite_failed, suites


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
        "Path(sys.argv[5]).write_text(json.dumps({'status':'RETURNED','llm_calls':int((result.llm or {}).get('calls') or 0),'base_url':os.getenv('OLLAMA_BASE_URL'),'model':os.getenv('OLLAMA_MODEL'),'study_present':'SYN-P35-8801' in joined,'objective':'primary objective' in joined.casefold()}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    result_path = folder / "extract_result.json"
    try:
        completed = subprocess.run([sys.executable, str(script), str(ROOT), str(folder / "pip.sqlite"), str(folder / "objects"), str(target), str(result_path)], cwd=str(ROOT), env=_env(CSR_LLM_ROUTING="local", OLLAMA_MODEL="gemma4:31b", OLLAMA_VISION_MODEL="gemma4:31b"), capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": "TIMEOUT"}
    if completed.returncode != 0 or not result_path.exists():
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": (completed.stderr or completed.stdout or "")[-400:]}
    body = json.loads(result_path.read_text(encoding="utf-8"))
    body["model_call"] = "EXECUTED" if body.get("llm_calls") else "NOT_RUN"
    body["status"] = "PASS" if body.get("study_present") and body.get("objective") and "ollama.com" not in (body.get("base_url") or "") else "FAILED"
    return body


def _export(template: Path, blocks: list[dict]) -> dict:
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    payload = json.dumps([{
        "key": item["source_table_id"], "evidence_id": item["source_table_id"], "name": item["table_heading"],
        "section": item["heading_number"], "markdown": item["markdown"], "footnote": item["footnote"],
        "summary": item["table_summary"], "formal_caption": item["table_caption"],
    } for item in blocks])
    (probe / "tables.json").write_text(payload, encoding="utf-8")
    script = probe / "run_fill_template.py"
    script.write_text(
        "import json, sys, types\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\nimport fitz, csr_builder, csr_export\n"
        "out=Path(sys.argv[2]); template=sys.argv[3]; study=sys.argv[4]\n"
        "document=fitz.open(); page=document.new_page(); page.insert_text((72,72), f'Protocol Number: {study}')\n"
        "payload=document.tobytes(); document.close()\n"
        "def doc(kind, name):\n return {'kind':kind,'name':name,'result':types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs=[doc('protocol','protocol.pdf'), doc('sap','sap.pdf'), doc('tlf','tlf.pdf')]\n"
        "cover=csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={'study_title':csr_builder.CSRValue('Synthetic Phase 35 Cardiology Study','manual'),'protocol':csr_builder.CSRValue(study,'manual'),'test_drug':csr_builder.CSRValue('SYN-P35 stent','manual'),'indication':csr_builder.CSRValue('Coronary artery disease','manual'),'sponsors':csr_builder.CSRValue('Synthetic Sponsor Unit','manual'),'clinical_phase':csr_builder.CSRValue('2','manual'),'study_description':csr_builder.CSRValue('Synthetic Phase 35 cardiology study package.','manual')})\n"
        "items=[]\n"
        "for raw in json.loads(Path(sys.argv[5]).read_text(encoding='utf-8')):\n"
        " items.append(types.SimpleNamespace(**raw, title=raw['name'], caption=raw['name']))\n"
        "try:\n exported=csr_export.fill_template(template, cover, items, 'phase35_synthetic', str(out), package_docs=docs)\n status, error='RETURNED',''\nexcept Exception as exc:\n exported, status, error={}, 'BLOCKED', type(exc).__name__+': '+str(exc)[:300]\n"
        "(out/'word_result.json').write_text(json.dumps({'status':status,'error':error}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        completed = subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY, str(probe / "tables.json")], cwd=str(ROOT), env=_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=300)
        timed_out = False
    except subprocess.TimeoutExpired:
        completed, timed_out = None, True
    produced = list(probe.glob("phase35*.docx"))
    return {"status": "BLOCKED" if timed_out or not produced else "PASS", "error": "" if completed is None else (completed.stderr or "")[-200:]}


if __name__ == "__main__":
    try:
        test_phase35_acceptance()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print("FAIL test_phase35_acceptance " + type(exc).__name__ + ": " + str(exc)[:800])
        raise SystemExit(1)
    print("PARTIAL test_phase35_acceptance")
    print("1 passed, 0 failed, 1 total")
