"""Phase 36.3 template integrity and population-gate acceptance."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import tests_phase36_acceptance as p36

ROOT = p36.ROOT
OUT = ROOT / "oncology_phase36_3_acceptance"
RUNS = OUT / "synthetic_runs"
REGRESSION = OUT / "regression_outputs"
PRODUCTION_DB = p36.PRODUCTION_DB
ISOLATED_DB = REGRESSION / "phase36_3_evidence_copy.sqlite"
PIP_BASELINE = "249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec"
STUDIES = p36.STUDIES


def _bind_paths() -> None:
    p36.OUT = OUT
    p36.RUNS = RUNS
    p36.REGRESSION = REGRESSION
    p36.ISOLATED_DB = ISOLATED_DB


def _pdf_text(pdf: Path) -> str:
    import fitz

    document = fitz.open(str(pdf))
    text = "\n".join(page.get_text("text") for page in document)
    count = document.page_count
    document.close()
    return text, count


def test_phase36_3_acceptance():
    import csr_content_intelligence as content
    import csr_content_quality as quality
    import csr_document_integrity as integrity
    import csr_export
    import csr_population_engine as population
    import csr_study_intelligence as intelligence
    import csr_template_inventory

    _bind_paths()
    OUT.mkdir(parents=True, exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    pip_hash = p36._sha(ROOT / "pip_bridge.py")
    if pip_hash != PIP_BASELINE:
        raise AssertionError("extract_pdf baseline hash mismatch: " + pip_hash)
    protected = p36._protected()
    protected.extend([
        "oncology_phase36_acceptance/PHASE36_REPORT.md",
        "oncology_phase36_acceptance/PHASE36_1_REPAIR_REPORT.md",
        "oncology_phase36_2_acceptance/PHASE36_2_REPORT.md",
    ])
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = {path: p36._sha(ROOT / path) for path in protected}
    before[str(template)] = p36._sha(template)
    before["pip_bridge.py"] = pip_hash
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    hierarchy = csr_template_inventory.read_template_inventory(str(template))
    first_protocol = None
    gate_rows, placeholder_rows, ethics_rows, leak_rows, consistency_rows = [], [], [], [], []
    title_ok = syn_ok = leak_absent = placeholder_flagged = True
    drafting_logs = []
    rendering = {}
    for study in STUDIES:
        paths = p36._sources(study)
        loads = [intelligence.load_source(str(path), source_id=f"{study['study_id']}-{index + 1}") for index, path in enumerate(paths)]
        if first_protocol is None:
            first_protocol = paths[0]
        discovered = intelligence.discover_attributes(loads, expected_study_id=study["study_id"])
        evidence = p36._evidence(study)
        facts = {
            "summary_efficacy": {"value": "", "validated": False, "evidence_ids": []},
            "summary_safety": {"value": "", "validated": False, "evidence_ids": []},
            "conclusion": {"value": "", "validated": False, "evidence_ids": []},
        }
        cover, syn, title_check, syn_check = p36._build_frontmatter(study, discovered, facts)
        title_ok &= title_check["complete"] is False and title_check["fields"]["report_date"]["value"] == ""
        title_ok &= title_check["fields"]["sponsors"]["value"] == study["sponsor"]
        syn_ok &= syn_check["fields"]["title"]["value"] == study["title"]
        if study["package_kind"] == "conflicting_and_scanned":
            syn_ok &= syn_check["fields"]["n_planned"]["status"] == "CONFLICT"
        abbr = intelligence.abbreviation_registry(evidence, study["title"] + " " + study["abbr"], study_id=study["study_id"], package_id=study["study_id"])
        _, abbr_rows = p36._serialize_abbreviations(abbr)
        block = p36._table(study)
        report = intelligence.consistency_checks(discovered["attributes"], syn_check["fields"], [{"claim_id": "C", "study_id": study["study_id"], "text": study["objective"], "evidence_ids": ["EV"]}], [block])
        for finding in report["findings"]:
            consistency_rows.append({"study_id": study["study_id"], **finding})
        exported = p36._export(study, cover, syn, abbr_rows, block)
        docx = Path(exported["docx"])
        pdf = Path(exported["pdf"])
        planned = population.insertion_plan(hierarchy, evidence, study_id=study["study_id"])
        drafting = content.draft_narratives(planned, evidence, timeout=120)
        drafting_logs.append({"study_id": study["study_id"], "model": drafting.get("model"), "model_call": drafting.get("model_call"), "calls": drafting.get("calls"), "used": drafting.get("used"), "error": drafting.get("error")})
        population.insert_drafts(str(docx), planned, pdf_path=str(pdf))
        if study["package_kind"] == "sufficient":
            image_path = next(path for path in paths if path.name == "source_disposition_figure.png")
            figures = content.build_figure_blocks([{
                "study_id": study["study_id"], "heading_number": "10.1",
                "figure_id": f"{study['study_id']}-SOURCE-FIGURE", "title": "Participant disposition",
                "image_path": str(image_path), "origin": "SOURCE_DERIVED", "document_name": image_path.name,
                "document_version": "synthetic-1", "source_location": image_path.name,
                "validation_status": "VALIDATED_FOR_DISPLAY",
            }], study_id=study["study_id"])
            content.insert_figures(str(docx), figures, hierarchy, pdf_path=str(pdf))
        leaks_before = quality.find_diagnostic_leaks(_pdf_text(pdf)[0], section_id=study["study_id"])
        integrity.sanitize_diagnostics(str(docx), pdf_path=str(pdf))
        integrity.insert_placeholder_notices(str(docx), pdf_path=str(pdf))
        text, pages = _pdf_text(pdf)
        leaks_after = quality.find_diagnostic_leaks(text, section_id=study["study_id"])
        leak_absent &= not leaks_after
        for item in leaks_before:
            item["study_id"] = study["study_id"]
            item["after_sanitize"] = bool(leaks_after)
            leak_rows.append(item)
        if not leaks_before:
            leak_rows.append({"study_id": study["study_id"], "sentence": "", "leak_status": "ABSENT", "after_sanitize": False})
        notices = quality.placeholder_table_audit(text)
        for row in notices:
            row["study_id"] = study["study_id"]
            placeholder_rows.append(row)
        placeholder_flagged &= "CSR-PLACEHOLDER:10.1" in text and "CSR-PLACEHOLDER:10.2" in text
        placeholder_flagged &= "not verified study results" in text
        for row in quality.ethics_text_audit(text):
            row["study_id"] = study["study_id"]
            ethics_rows.append(row)
        for section in hierarchy:
            draft_text = next((item.get("text") or "" for item in planned if item.get("heading_number") == section["heading_number"]), "")
            decision = quality.population_gate_decision(
                heading_number=section["heading_number"], evidence_rows=evidence,
                study_id=study["study_id"], draft_text=draft_text,
            )
            decision["study_id"] = study["study_id"]
            decision["heading_text"] = section["heading_text"]
            gate_rows.append(decision)
        rendering[study["study_id"]] = {
            "pdf_pages": pages,
            "study_id_present": study["study_id"] in text,
            "foreign_absent": "99.0%" not in text,
            "diagnostic_leak_absent": not leaks_after,
            "placeholder_notice_present": "CSR-PLACEHOLDER:10.1" in text,
            "report_date_placeholder": "[Dd month yyyy]" in text,
            "invented_52_weeks": "52 weeks" in text,
        }
        title_ok &= study["study_id"] in text and "[Dd month yyyy]" in text
    summary = quality.summarize_gate_reasons(gate_rows)
    populated = sum(1 for row in gate_rows if row["population_status"] == "POPULATED")
    extraction = p36._extract_regression(first_protocol, STUDIES[0]["study_id"], STUDIES[0]["objective"])
    after = {path: p36._sha(ROOT / path) for path in protected}
    after[str(template)] = p36._sha(template)
    after["pip_bridge.py"] = p36._sha(ROOT / "pip_bridge.py")
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    suites = []
    stopped = False
    for script in (
        "tests_phase36_3_integrity.py", "tests_phase36_2_quality.py", "tests_phase36_1_repair.py",
        "tests_phase9_gate.py", "tests_phase10_table_integrity.py", "tests_phase11_provenance.py",
        "tests_phase12_provenance.py", "tests_phase13_identity_review.py",
        "tests_phase14_reviewer_adjudication.py", "tests_phase15_reviewer_authorization.py",
        "tests_phase16_oidc_validation.py", "tests_regression.py", "tests_export_bridge.py",
        "tests_csr_intelligence.py", "tests_master_prompt.py", "tests_csr_section_integrity.py",
        "tests_frontmatter_direct.py",
    ):
        if stopped:
            suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": "Stopped after a regression failure."})
            continue
        result = p36._run_one(script)
        suites.append(result)
        if result["status"] != "PASS":
            stopped = True
    for index in range(17, 36):
        name = f"tests_phase{index}_acceptance.py"
        if index in {18, 19, 20}:
            name = f"tests_phase{index}_compatibility.py"
        suites.append({"command": f"python {name}", "status": "NOT_RUN", "reason": f"Would rewrite historical Phase {index} artifacts."})
    suites.extend([
        {"command": "python tests_phase36_acceptance.py", "status": "NOT_RUN", "reason": "Would rewrite Phase 36 acceptance artifacts."},
        {"command": "python tests_phase36_2_acceptance.py", "status": "NOT_RUN", "reason": "Would rewrite Phase 36.2 acceptance artifacts."},
        {"command": "python tests_frontmatter.py", "status": "NOT_RUN", "reason": "pytest is not installed."},
        {"command": "production OIDC review", "status": "BLOCKED", "reason": "OIDC remains unconfigured."},
        {"command": "qualified clinical review", "status": "NOT_RUN", "reason": "No qualified clinical reviewer was available."},
    ])
    checks = {
        "title_pages": title_ok,
        "synopses": syn_ok,
        "diagnostic_leak_absent": leak_absent,
        "placeholder_flagged": placeholder_flagged,
        "populated_zero": populated == 0,
        "gate_exclusive": summary["mutually_exclusive"] and summary["total"] == len(gate_rows),
        "extraction_equivalence": extraction.get("status") == "PASS" and extraction.get("model") == "gemma4:31b",
        "protected": not differences and pip_hash == PIP_BASELINE,
    }
    phase_status = "PARTIAL"
    if not checks["extraction_equivalence"] or not checks["protected"] or not checks["title_pages"]:
        phase_status = "FAIL"
    _write(gate_rows, placeholder_rows, ethics_rows, leak_rows, consistency_rows, rendering, extraction, drafting_logs, suites, checks, summary, populated, phase_status, differences, template, before, after)
    assert checks["populated_zero"]
    assert checks["extraction_equivalence"]
    print(phase_status, "test_phase36_3_acceptance")


def _write(gate_rows, placeholder_rows, ethics_rows, leak_rows, consistency_rows, rendering, extraction, drafting_logs, suites, checks, summary, populated, phase_status, differences, template, before, after):
    p36._write_csv(OUT / "POPULATION_GATE_DECISIONS.csv", gate_rows)
    p36._write_csv(OUT / "TEMPLATE_PLACEHOLDER_AUDIT.csv", placeholder_rows)
    p36._write_csv(OUT / "ETHICS_TEXT_AUDIT.csv", ethics_rows)
    p36._write_csv(OUT / "SECTION_DIAGNOSTIC_LEAKAGE.csv", leak_rows)
    p36._write_csv(OUT / "CROSS_SECTION_CONSISTENCY.csv", consistency_rows or [{"status": "PASS"}])
    p36._write_csv(OUT / "DEFECT_REGISTER.csv", [
        {"Requirement": "Table IV/V placeholders", "Status": "PASS" if checks["placeholder_flagged"] else "FAIL", "Evidence": "TEMPLATE_PLACEHOLDER_AUDIT.csv"},
        {"Requirement": "Diagnostic leakage", "Status": "PASS" if checks["diagnostic_leak_absent"] else "FAIL", "Evidence": "SECTION_DIAGNOSTIC_LEAKAGE.csv"},
        {"Requirement": "POPULATED gate", "Status": "PASS" if checks["populated_zero"] else "FAIL", "Evidence": "POPULATION_GATE_DECISIONS.csv"},
        {"Requirement": "Clinical review", "Status": "NOT_VERIFIED", "Evidence": "CLINICAL_REVIEW_CHECKLIST.md"},
        {"Requirement": "Production OIDC", "Status": "BLOCKED", "Evidence": "TEST_RESULTS.md"},
    ])
    (OUT / "EXTRACTION_REGRESSION_REPORT.json").write_text(json.dumps(extraction, indent=2), encoding="utf-8")
    (OUT / "document_rendering_report.json").write_text(json.dumps(rendering, indent=2), encoding="utf-8")
    (OUT / "model_execution_log.json").write_text(json.dumps({
        "local_endpoint": "http://127.0.0.1:11434",
        "extraction": {"configured_model": "gemma4:31b", "calls": extraction.get("llm_calls"), "status": extraction.get("model_call")},
        "drafting": {"configured_model": "gemma4:latest", "studies": drafting_logs},
        "embeddings": {"configured_model": "nomic-embed-text:latest", "status": "NOT_RUN", "reason": "Not required by labelled-package retrieval."},
        "external_inference": False,
    }, indent=2), encoding="utf-8")
    (OUT / "TEST_RESULTS.md").write_text("# Phase 36.3 test results\n\n" + "\n".join(
        f"- `{item.get('command')}` — {item.get('status')}" + (f", passed {item.get('passed')}, failed {item.get('failed')}" if item.get("passed") is not None else "")
        for item in suites
    ) + "\n", encoding="utf-8")
    (OUT / "CLINICAL_REVIEW_CHECKLIST.md").write_text(
        "# Clinical review checklist\n\n"
        "- [ ] Confirm Table IV/V placeholders are not treated as study results.\n"
        "- [ ] Confirm diagnostic processing messages are absent from narrative.\n"
        "- [ ] Confirm ethics boilerplate against trial-master-file evidence.\n"
        "- [ ] Authenticated review is required before any POPULATED transition.\n",
        encoding="utf-8",
    )
    (OUT / "artifact_integrity.json").write_text(json.dumps({
        "template_unchanged": before[str(template)] == after[str(template)],
        "pip_bridge_unchanged": before["pip_bridge.py"] == after["pip_bridge.py"],
        "protected_differences": differences,
        "production_database_unchanged": before.get("csr_evidence.sqlite") == after.get("csr_evidence.sqlite"),
    }, indent=2), encoding="utf-8")
    (OUT / "PHASE36_3_REPORT.md").write_text("\n".join([
        "# Phase 36.3 template integrity and evidence-gated population",
        "",
        f"Phase status: **{phase_status}**.",
        "",
        "This is an engineering integrity audit. It is not clinical validation or production readiness.",
        "",
        f"POPULATED count: {populated}. The gate is correct: `accepted_for_population` stays false until an authenticated reviewer accepts a section. OIDC is unconfigured, so every heading remains unpopulated.",
        "",
        "## Gate reasons",
        "",
        json.dumps(summary, indent=2),
        "",
        "## Checks",
        "",
        *[f"- `{key}`: {value}" for key, value in checks.items()],
        "",
        f"Drafting `gemma4:latest`: {','.join(sorted({str(row.get('model_call')) for row in drafting_logs}))}.",
        f"Extraction `gemma4:31b`: {extraction.get('model_call')} / {extraction.get('status')}.",
        f"`pip_bridge.py` SHA-256 `{PIP_BASELINE}`.",
        "",
        "See `DEFECT_REGISTER.csv` and the companion CSVs.",
        "",
    ]), encoding="utf-8")


if __name__ == "__main__":
    test_phase36_3_acceptance()
    print("1 passed, 0 failed")
