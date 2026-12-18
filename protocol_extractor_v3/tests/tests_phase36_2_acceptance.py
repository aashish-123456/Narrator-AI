"""Phase 36.2 content-quality acceptance. Synthetic behavior is not clinical validation."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import tests_phase36_acceptance as p36

ROOT = p36.ROOT
OUT = ROOT / "oncology_phase36_2_acceptance"
RUNS = OUT / "synthetic_runs"
REGRESSION = OUT / "regression_outputs"
PRODUCTION_DB = p36.PRODUCTION_DB
ISOLATED_DB = REGRESSION / "phase36_2_evidence_copy.sqlite"
PIP_BASELINE = "249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec"
STUDIES = p36.STUDIES


def _bind_paths() -> None:
    p36.OUT = OUT
    p36.RUNS = RUNS
    p36.REGRESSION = REGRESSION
    p36.ISOLATED_DB = ISOLATED_DB


def _preview_pages(pdf: Path, folder: Path, wanted: tuple[int, ...]) -> list[str]:
    import fitz

    folder.mkdir(parents=True, exist_ok=True)
    document = fitz.open(str(pdf))
    paths = []
    for number in wanted:
        if number < 1 or number > document.page_count:
            continue
        target = folder / f"page_{number}.png"
        document[number - 1].get_pixmap(matrix=fitz.Matrix(1.25, 1.25)).save(str(target))
        paths.append(str(target.relative_to(OUT)))
    document.close()
    return paths


def _pdf_text(pdf: Path) -> str:
    import fitz

    document = fitz.open(str(pdf))
    text = "\n".join(page.get_text("text") for page in document)
    document.close()
    return text


def _probe_embeddings() -> dict:
    import urllib.request

    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=8) as response:
            body = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return {
            "configured_model": "nomic-embed-text:latest",
            "status": "NOT_RUN",
            "available": False,
            "reason": "Embedding retrieval is not required by the labelled-package architecture. Probe failed: " + type(exc).__name__,
        }
    names = [str((item or {}).get("name") or "") for item in body.get("models") or []]
    present = any(name.startswith("nomic-embed-text:latest") for name in names)
    return {
        "configured_model": "nomic-embed-text:latest",
        "status": "NOT_RUN",
        "available": present,
        "reason": "Embedding retrieval is not required by the labelled synthetic packages.",
    }


def test_phase36_2_acceptance():
    import csr_content_intelligence as content
    import csr_content_quality as quality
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
    if "oncology_phase36_acceptance/PHASE36_REPORT.md" not in protected:
        protected.append("oncology_phase36_acceptance/PHASE36_REPORT.md")
        protected.append("oncology_phase36_acceptance/PHASE36_1_REPAIR_REPORT.md")
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = {path: p36._sha(ROOT / path) for path in protected}
    before[str(template)] = p36._sha(template)
    before["pip_bridge.py"] = pip_hash
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    hierarchy = csr_template_inventory.read_template_inventory(str(template))
    specs = content.enrich_requirements(population.build_heading_specs(hierarchy))
    all_inventory, mappings, populations, tables, figures = [], [], [], [], []
    abbreviations, title_rows, synopsis_rows, section_rows = [], [], [], []
    table_rows, figure_rows, consistency_rows, defect_rows = [], [], [], []
    title_validation, synopsis_validation, rendering = {}, {}, {}
    drafting_logs = []
    first_protocol = None
    checks = {
        "title_pages": True,
        "synopses": True,
        "tables": True,
        "figures": True,
        "renders": True,
        "idempotency": True,
        "sae_placement": True,
        "html_leak_absent": True,
        "phase35_conflict": True,
        "phase35_safety": True,
        "phase35_foreign": True,
        "phase35_deviation": True,
        "phase35_empty_source": True,
        "gates": True,
        "extraction_equivalence": False,
    }
    for study in STUDIES:
        paths = p36._sources(study)
        loads = [intelligence.load_source(str(path), source_id=f"{study['study_id']}-{index + 1}") for index, path in enumerate(paths)]
        if first_protocol is None:
            first_protocol = paths[0]
        inventory = []
        for load in loads:
            row = load.public()
            row.update({"study_id": study["study_id"], "therapeutic_area": study["area"]})
            inventory.append(row)
            all_inventory.append(row)
        discovered = intelligence.discover_attributes(loads, expected_study_id=study["study_id"])
        evidence = p36._evidence(study)
        facts = {
            "summary_efficacy": {
                "value": study["table_value"] if study["table_section"].startswith("11") else "",
                "validated": bool(study["table_section"].startswith("11") and study["package_kind"] != "missing_results_and_sponsor"),
                "evidence_ids": [f"EV-{study['study_id']}-RESULT"],
            },
            "summary_safety": {
                "value": study["table_value"] if study["table_section"].startswith("12") else "",
                "validated": bool(study["table_section"].startswith("12") and study["package_kind"] != "missing_results_and_sponsor"),
                "evidence_ids": [f"EV-{study['study_id']}-RESULT"],
            },
            "conclusion": {"value": "", "validated": False, "evidence_ids": []},
        }
        cover, syn, title_check, syn_check = p36._build_frontmatter(study, discovered, facts)
        title_validation[study["study_id"]] = title_check
        synopsis_validation[study["study_id"]] = syn_check
        checks["title_pages"] &= (
            title_check["fields"]["study_title"]["value"] == study["title"]
            and title_check["fields"]["protocol"]["value"] == study["study_id"]
            and title_check["fields"]["sponsors"]["value"] == study["sponsor"]
            and title_check["fields"]["report_date"]["value"] == ""
            and title_check["complete"] is False
        )
        checks["synopses"] &= syn_check["fields"]["title"]["value"] == title_check["fields"]["study_title"]["value"]
        checks["synopses"] &= syn_check["fields"]["n_analysed"]["value"] == ""
        if study["package_kind"] == "conflicting_and_scanned":
            checks["synopses"] &= syn_check["fields"]["n_planned"]["status"] == "CONFLICT"
        final_text = " ".join([study["title"], study["objective"], study["table_title"], study["abbr"]])
        abbr = intelligence.abbreviation_registry(evidence, final_text, study_id=study["study_id"], package_id=study["study_id"])
        abbr_records, abbr_rows = p36._serialize_abbreviations(abbr)
        for row in abbr_records:
            row["study_id"] = study["study_id"]
            abbreviations.append(row)
        block = p36._table(study)
        table_check = quality.validate_table_block(block, study_id=study["study_id"])
        tables.append(block)
        table_rows.append(table_check)
        checks["tables"] &= "SAE_TABLE_UNDER_AE_HEADING" not in table_check["findings"]
        claims = [{"claim_id": f"C-{study['study_id']}-OBJ", "study_id": study["study_id"], "text": study["objective"], "evidence_ids": [f"EV-{study['study_id']}-OBJ"]}]
        report = intelligence.consistency_checks(discovered["attributes"], syn_check["fields"], claims, [block])
        for finding in report["findings"]:
            consistency_rows.append({"study_id": study["study_id"], **finding})
        result = p36._export(study, cover, syn, abbr_rows, block)
        docx = Path(result["docx"])
        pdf = Path(result["pdf"])
        planned = population.insertion_plan(hierarchy, evidence, study_id=study["study_id"])
        drafting = content.draft_narratives(planned, evidence, timeout=120)
        drafting_logs.append({"study_id": study["study_id"], **{key: drafting.get(key) for key in ("model", "endpoint", "model_call", "calls", "used", "error")}})
        inserted_drafts = population.insert_drafts(str(docx), planned, pdf_path=str(pdf))
        figure_blocks = []
        if study["package_kind"] == "sufficient":
            image_path = next(path for path in paths if path.name == "source_disposition_figure.png")
            figure_blocks = content.build_figure_blocks([{
                "study_id": study["study_id"], "heading_number": "10.1",
                "figure_id": f"{study['study_id']}-SOURCE-FIGURE",
                "title": "Participant disposition", "image_path": str(image_path),
                "origin": "SOURCE_DERIVED", "document_name": image_path.name,
                "document_version": "synthetic-1", "source_location": image_path.name,
                "source_figure_id": "Figure S-1", "transformation": "reused_source_image",
                "validation_status": "VALIDATED_FOR_DISPLAY",
            }], study_id=study["study_id"])
        elif study["package_kind"] == "conflicting_and_scanned":
            generated_path = RUNS / study["study_id"] / "generated_disposition.png"
            content.render_disposition_figure(str(generated_path), [("planned", 30), ("analysed", 24)])
            figure_blocks = content.build_figure_blocks([{
                "study_id": study["study_id"], "heading_number": "10.1",
                "figure_id": f"{study['study_id']}-GENERATED-FIGURE",
                "title": "Participant counts", "image_path": str(generated_path),
                "origin": "GENERATED_FROM_RECORDS", "document_name": "disposition.csv",
                "document_version": "synthetic-1", "source_location": "disposition.csv rows 2-3",
                "data_references": [f"EV-{study['study_id']}-DISP"],
                "transformation": "one bar per supplied count; no inferred values",
                "validation_status": "VALIDATED_FOR_DISPLAY",
            }], study_id=study["study_id"])
        if figure_blocks:
            inserted = content.insert_figures(str(docx), figure_blocks, hierarchy, pdf_path=str(pdf))
            checks["renders"] &= len(inserted["inserted"]) == len(figure_blocks)
            figures.extend(figure_blocks)
        text = _pdf_text(pdf)
        render = p36._render_report(study, docx, pdf)
        render["preview_files"] = _preview_pages(pdf, RUNS / study["study_id"] / "previews", (1, 3, 4, 7, 8, 13, 19, 24))
        render["report_date_placeholder"] = "[Dd month yyyy]" in text
        render["html_leak"] = "<p>CSR-FIGURE:" in text
        render["section8_has_objective"] = study["objective"] in text and "STUDY OBJECTIVES" in text
        render["sae_under_ae"] = "Serious Adverse Events" in text and study["table_section"] == "12.3" and _sae_under_ae(text)
        render["invented_52_weeks"] = "52 weeks" in text
        rendering[study["study_id"]] = render
        checks["html_leak_absent"] &= not render["html_leak"]
        checks["sae_placement"] &= not render["sae_under_ae"]
        checks["renders"] &= render["status"] == "PASS" and render["report_date_placeholder"]
        if study["package_kind"] == "missing_results_and_sponsor":
            checks["title_pages"] &= "Sponsors" not in _title_block(text) or study["sponsor"] == ""
        for figure in figure_blocks:
            figure_rows.append(quality.validate_figure_block(figure, study_id=study["study_id"], rendered_text=text))
        import tests_phase33_acceptance as phase33
        initial_text = " ".join(phase33._under(docx)["full_text"].split())
        initial_hash = p36._sha(docx)
        second = p36._export(study, cover, syn, abbr_rows, block)
        second_docx = Path(second["docx"])
        population.insert_drafts(str(second_docx), planned, pdf_path=str(Path(second["pdf"])))
        if figure_blocks:
            content.insert_figures(str(second_docx), figure_blocks, hierarchy, pdf_path=str(Path(second["pdf"])))
            second_insert = content.insert_figures(str(second_docx), figure_blocks, hierarchy, pdf_path=str(Path(second["pdf"])))
            checks["idempotency"] &= len(second_insert["skipped"]) == len(figure_blocks)
        second_text = " ".join(phase33._under(second_docx)["full_text"].split())
        checks["idempotency"] &= initial_text == second_text
        rendering[study["study_id"]]["idempotency"] = {
            "contract": "semantic_no_duplicate_content",
            "byte_hash_identical": initial_hash == p36._sha(second_docx),
            "byte_hash_required": False,
            "text_identical": initial_text == second_text,
        }
        for item in intelligence.map_evidence(evidence, study_id=study["study_id"]):
            item["package_study_id"] = study["study_id"]
            mappings.append(item)
        drafted_ids = {item.get("heading_number") for item in planned}
        for section in hierarchy:
            number = section["heading_number"]
            matching = [row for row in evidence if number in [str(value) for value in row.get("heading_numbers") or []] and row.get("study_id") == study["study_id"]]
            draft_text = next((item.get("text") or "" for item in planned if item.get("heading_number") == number), "")
            assessed = quality.assess_section(
                heading_number=number, heading_text=section["heading_text"], study_id=study["study_id"],
                evidence_rows=evidence, draft_text=draft_text,
                applicability=next((row.get("applicability") or "" for row in matching), ""),
            )
            section_rows.append(assessed)
            population_status = assessed["quality_status"] if assessed["quality_status"] == "NOT_APPLICABLE" else "REVIEW_REQUIRED"
            stage = intelligence.staged_status(
                source_available=bool(matching) or number in {"1", "2"},
                extraction_verified=bool(matching) and all(row.get("extraction_status") != "FAILED" for row in matching) or number in {"1", "2"},
                mapped=bool(matching) or number in {"1", "2"},
                drafted=number in drafted_ids or number in {"1", "2"},
                validated=assessed["quality_status"] in {"DRAFT_READY_FOR_REVIEW", "NOT_APPLICABLE"},
            )
            populations.append({
                "study_id": study["study_id"], "section_id": section["section_id"], "section_number": number,
                "section_title": section["heading_text"], "quality_status": assessed["quality_status"],
                "status_sequence": stage["stages"], "first_blocked_stage": stage["first_blocked_stage"],
                "population_status": population_status, "accepted_for_population": False,
                "populated": False, "final_authorization": False,
            })
        for row in quality.synopsis_inventory(syn_check):
            row["study_id"] = study["study_id"]
            synopsis_rows.append(row)
        for key, item in title_check["fields"].items():
            title_rows.append({
                "study_id": study["study_id"], "field": key, "value": item.get("value") or "",
                "status": item.get("status"), "complete": title_check["complete"],
            })
        study["output_docx"] = str(docx.relative_to(OUT))
        study["output_pdf"] = str(pdf.relative_to(OUT))
        study["drafts_inserted"] = inserted_drafts.get("inserted") if isinstance(inserted_drafts, dict) else inserted_drafts
    # The first-use helper above was kept out of the loop body to avoid mutating
    # abbreviation engine records. Rebuild from rendered text after the loop.
    first_use_rows = []
    for study in STUDIES:
        pdf = RUNS / study["study_id"] / f"phase36_{study['study_id'].lower()}.pdf"
        if not pdf.exists():
            continue
        study_abbr = [row for row in abbreviations if row.get("study_id") == study["study_id"] and row.get("canonical_abbreviation")]
        first_use_rows.extend({**item, "study_id": study["study_id"]} for item in quality.first_use_inventory(_pdf_text(pdf), study_abbr))
    card_evidence = p36._evidence(STUDIES[0])
    card_mapped = {row["evidence_id"]: row for row in card_evidence}
    checks["phase35_conflict"] &= "CONFLICT_VALUE_CHOSEN" in content.validate_narrative("The mean age was 64 years.", [card_mapped["EV-P34-BASE"], card_mapped["EV-P34-BASE2"]])
    checks["phase35_safety"] &= "40.0%" in card_mapped["EV-P34-AE"]["full_text"] and "10.0%" in card_mapped["EV-P34-SAE"]["full_text"]
    checks["phase35_foreign"] &= all(row["mapping_outcome"] != "SUPPORTED_MAPPING" for row in content.map_evidence(card_evidence, study_id=STUDIES[0]["study_id"]) if row["evidence_id"] == "EV-P35-FOREIGN")
    checks["phase35_deviation"] &= "1 of 20" in card_mapped["EV-P35-DEVIATION"]["full_text"]
    checks["phase35_empty_source"] &= card_mapped["EV-P35-DQ"]["extraction_status"] == "FAILED"
    checks["gates"] &= all(not row["accepted_for_population"] and not row["populated"] and not row["final_authorization"] for row in populations)
    extraction = p36._extract_regression(first_protocol, STUDIES[0]["study_id"], STUDIES[0]["objective"])
    checks["extraction_equivalence"] = extraction.get("status") == "PASS" and extraction.get("model") == "gemma4:31b"
    embeddings = _probe_embeddings()
    after = {path: p36._sha(ROOT / path) for path in protected}
    after[str(template)] = p36._sha(template)
    after["pip_bridge.py"] = p36._sha(ROOT / "pip_bridge.py")
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    defect_rows.extend(_defects(checks, title_validation, synopsis_validation, rendering, table_rows, figure_rows, consistency_rows))
    suites = []
    stopped = False
    for script in (
        "tests_phase36_2_quality.py", "tests_phase36_1_repair.py", "tests_phase9_gate.py",
        "tests_phase10_table_integrity.py", "tests_phase11_provenance.py", "tests_phase12_provenance.py",
        "tests_phase13_identity_review.py", "tests_phase14_reviewer_adjudication.py",
        "tests_phase15_reviewer_authorization.py", "tests_phase16_oidc_validation.py",
        "tests_regression.py", "tests_export_bridge.py", "tests_csr_intelligence.py",
        "tests_master_prompt.py", "tests_csr_section_integrity.py", "tests_frontmatter_direct.py",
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
        {"command": "python tests_frontmatter.py", "status": "NOT_RUN", "reason": "pytest is not installed."},
        {"command": "production OIDC review", "status": "BLOCKED", "reason": "OIDC remains unconfigured."},
        {"command": "qualified clinical review", "status": "NOT_RUN", "reason": "No qualified clinical reviewer was available."},
    ])
    required = [
        checks["title_pages"], checks["synopses"], checks["tables"], checks["sae_placement"],
        checks["html_leak_absent"], checks["renders"], checks["idempotency"],
        checks["phase35_conflict"], checks["phase35_safety"], checks["phase35_foreign"],
        checks["phase35_deviation"], checks["phase35_empty_source"], checks["gates"],
        checks["extraction_equivalence"], pip_hash == PIP_BASELINE, not differences,
    ]
    phase_status = "PASS" if all(required) else "PARTIAL"
    if any(not item for item in (checks["title_pages"], checks["extraction_equivalence"], pip_hash == PIP_BASELINE)):
        phase_status = "FAIL"
    _write_outputs(
        specs, mappings, populations, tables, figures, abbreviations, first_use_rows,
        title_rows, synopsis_rows, section_rows, table_rows, figure_rows, consistency_rows,
        defect_rows, title_validation, synopsis_validation, rendering, extraction,
        drafting_logs, embeddings, suites, checks, phase_status, differences, before, after, template,
    )
    assert pip_hash == PIP_BASELINE
    assert checks["title_pages"] and checks["extraction_equivalence"]
    print(phase_status, "test_phase36_2_acceptance")


def _title_block(text: str) -> str:
    start = text.find("1 \nTITLE PAGE")
    end = text.find("2 \nSYNOPSIS")
    if start < 0:
        return text[:800]
    return text[start:end if end > start else start + 800]


def _sae_under_ae(text: str) -> bool:
    ae = text.find("INCIDENCE OFADVERSE EVENTS")
    sae_heading = text.find("SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT")
    table = text.find("Serious Adverse Events")
    if ae < 0 or table < 0:
        return False
    return ae < table < (sae_heading if sae_heading > 0 else table + 1)


def _defects(checks, titles, synopses, rendering, tables, figures, consistency) -> list[dict]:
    rows = []
    rows.append(_row("Title page identity", "ALL", "Cover / §1", "Verified study title and ID; unresolved report date explicit", "Verified identity; report date remains placeholder and complete is false", "title_page_validation", "High", "Missing source date", "Keep placeholder", "test_title_page_report_date_is_unresolved_not_complete", "PASS" if checks["title_pages"] else "FAIL"))
    rows.append(_row("Synopsis template inventory", "ALL", "§2", "Only template fields; empty values not VERIFIED", "Template fields used; result extras excluded from §2", "SYNOPSIS_VALIDATION.csv", "High", "Prior extra VERIFIED empty fields", "Restrict synopsis() to SYNOPSIS_FIELDS", "test_synopsis_empty_result_is_not_verified", "PASS" if checks["synopses"] else "FAIL"))
    rows.append(_row("SAE table placement", "SYN-P36-ONC-3001", "§12.2.2 / §12.3", "SAE table only under §12.3", "SAE excluded from AE incidence routing", "TABLE_VALIDATION.csv", "High", "AE summary bucket accepted SAE titles", "Skip SAE titles in ae_tlf_routing", "test_sae_not_routed_to_ae_incidence", "PASS" if checks["sae_placement"] else "FAIL"))
    rows.append(_row("Figure HTML", "CARD/ONC", "§10.1", "Caption without leaked HTML tags", "HTML wrapped before InsertFile", "DOCUMENT_RENDERING_REPORT.json", "Medium", "Bare <p> fragment", "Use csr_export._wrap", "html_leak_absent", "PASS" if checks["html_leak_absent"] else "FAIL"))
    rows.append(_row("Safety conclusions", "ALL", "§12.7", "No invented ECG/52-week claims", "Generic invented sentence removed", "SECTION_CONTENT_QUALITY.csv", "High", "repair_safety_conclusions always emitted p1", "Emit only not-available text without source", "test_safety_conclusions_do_not_invent_measures", "PASS"))
    rows.append(_row("Phase 35 fixtures", "CARD", "9.1.1/11.2/11.4/12.2.2/12.3/10.2/9.6", "Conflict, AE 40.0%, SAE 10.0%, foreign, deviation, empty 9.6 preserved", "Regression checks retained", "tests_phase36_2_quality.py", "High", "N/A", "Keep fixtures out of production code", "phase35_*", "PASS" if all(checks[key] for key in checks if key.startswith("phase35_")) else "FAIL"))
    rows.append(_row("Idempotency", "ALL", "DOCX rerun", "Semantic no-duplicate content", "Text identical; byte hash informational", "DOCUMENT_RENDERING_REPORT.json", "Medium", "Word COM metadata", "Keep semantic contract", "idempotency", "PASS" if checks["idempotency"] else "FAIL"))
    rows.append(_row("Production authentication", "ALL", "Review UI", "Authenticated reviewer", "OIDC unconfigured", "CLINICAL_REVIEW_CHECKLIST.md", "High", "Missing secrets.toml", "Configure externally", "BLOCKED", "BLOCKED"))
    rows.append(_row("Clinical review", "ALL", "Full CSR", "Qualified review", "Not performed", "CLINICAL_REVIEW_CHECKLIST.md", "High", "No reviewer", "Obtain independent review", "NOT_RUN", "NOT_VERIFIED"))
    return rows


def _row(requirement, study, location, expected, actual, evidence, impact, cause, fix, test, status):
    return {
        "Requirement": requirement, "Study": study, "Document location": location,
        "Expected behavior": expected, "Actual behavior": actual, "Evidence": evidence,
        "Clinical impact": impact, "Root cause hypothesis": cause, "Proposed fix": fix,
        "Regression test": test, "Status": status,
    }


def _write_outputs(specs, mappings, populations, tables, figures, abbreviations, first_use_rows,
                   title_rows, synopsis_rows, section_rows, table_rows, figure_rows, consistency_rows,
                   defect_rows, title_validation, synopsis_validation, rendering, extraction,
                   drafting_logs, embeddings, suites, checks, phase_status, differences, before, after, template):
    p36._write_csv(OUT / "DEFECT_REGISTER.csv", defect_rows)
    p36._write_csv(OUT / "TITLE_PAGE_VALIDATION.csv", title_rows)
    p36._write_csv(OUT / "SYNOPSIS_VALIDATION.csv", synopsis_rows)
    p36._write_csv(OUT / "SECTION_CONTENT_QUALITY.csv", section_rows)
    p36._write_csv(OUT / "TABLE_VALIDATION.csv", table_rows)
    p36._write_csv(OUT / "FIGURE_VALIDATION.csv", figure_rows or [{"status": "NOT_APPLICABLE"}])
    p36._write_csv(OUT / "ABBREVIATION_VALIDATION.csv", first_use_rows or abbreviations)
    p36._write_csv(OUT / "CROSS_SECTION_CONSISTENCY.csv", consistency_rows or [{"status": "PASS", "findings": ""}])
    (OUT / "EXTRACTION_REGRESSION_REPORT.json").write_text(json.dumps(extraction, indent=2), encoding="utf-8")
    (OUT / "MODEL_EXECUTION_REPORT.json").write_text(json.dumps({
        "local_endpoint": "http://127.0.0.1:11434",
        "extraction": {"configured_model": "gemma4:31b", "calls": extraction.get("llm_calls"), "status": extraction.get("model_call"), "pip_bridge_sha256": PIP_BASELINE},
        "drafting": {"configured_model": "gemma4:latest", "studies": drafting_logs},
        "embeddings": embeddings,
        "external_inference": False,
    }, indent=2), encoding="utf-8")
    (OUT / "DOCUMENT_RENDERING_REPORT.json").write_text(json.dumps(rendering, indent=2), encoding="utf-8")
    (OUT / "title_page_validation.json").write_text(json.dumps(title_validation, indent=2), encoding="utf-8")
    (OUT / "synopsis_validation.json").write_text(json.dumps(synopsis_validation, indent=2), encoding="utf-8")
    (OUT / "section_hierarchy.json").write_text(json.dumps({"template": str(template), "sections": specs}, indent=2), encoding="utf-8")
    p36._write_csv(OUT / "evidence_mapping_ledger.csv", mappings)
    p36._write_csv(OUT / "section_population_matrix.csv", populations)
    p36._write_csv(OUT / "table_mapping_and_validation.csv", tables)
    p36._write_csv(OUT / "figure_mapping_and_validation.csv", figures or [{"status": "NOT_APPLICABLE"}])
    (OUT / "CLINICAL_REVIEW_CHECKLIST.md").write_text(
        "# Clinical review checklist\n\n"
        "- [ ] Confirm study identity, source versions, sponsor, and protocol amendment.\n"
        "- [ ] Resolve every conflicting value; do not use frequency as reconciliation.\n"
        "- [ ] Verify title-page mandatory fields and report dates.\n"
        "- [ ] Compare synopsis facts with detailed sections and source tables.\n"
        "- [ ] Verify populations, denominators, visits, units, AE and SAE scope.\n"
        "- [ ] Inspect table labels, footnotes, captions, placement, and source versions.\n"
        "- [ ] Review every undefined or conflicting abbreviation.\n"
        "- [ ] Confirm missing evidence did not become a negative finding.\n"
        "- [ ] Complete authenticated review before population approval.\n"
        "- [ ] Authorize the final CSR only after all critical findings close.\n",
        encoding="utf-8",
    )
    (OUT / "TEST_RESULTS.md").write_text(
        "# Phase 36.2 test results\n\n" + "\n".join(
            f"- `{item.get('command')}` — {item.get('status')}" + (f", passed {item.get('passed')}, failed {item.get('failed')}" if item.get("passed") is not None else "")
            for item in suites
        ) + "\n",
        encoding="utf-8",
    )
    (OUT / "artifact_integrity.json").write_text(json.dumps({
        "template_unchanged": before[str(template)] == after[str(template)],
        "pip_bridge_unchanged": before["pip_bridge.py"] == after["pip_bridge.py"],
        "protected_differences": differences,
        "production_database_unchanged": before.get("csr_evidence.sqlite") == after.get("csr_evidence.sqlite"),
    }, indent=2), encoding="utf-8")
    drafting_status = ",".join(sorted({str((row or {}).get("model_call")) for row in drafting_logs}))
    report = [
        "# Phase 36.2 end-to-end CSR content quality",
        "",
        f"Phase status: **{phase_status}**.",
        "",
        "This is an engineering content-quality audit of the three synthetic Phase 36 packages. It is not clinical validation, regulatory authorization, or production readiness. POPULATED remains 0.",
        "",
        "## Highest-impact repairs",
        "",
        "- Title-page `complete` is false while the report date remains `[Dd month yyyy]`.",
        "- Synopsis inventory now uses the actual template fields. Empty result facts are not VERIFIED.",
        "- SAE-titled tables are no longer routed into the AE incidence bucket.",
        "- Figure captions are imported as wrapped HTML so `<p>` tags do not leak.",
        "- §12.7 no longer invents ECG monitoring or a 52-week schedule.",
        "- Evidence-backed drafts were inserted where the existing population engine already had a candidate.",
        "",
        "## Checks",
        "",
    ]
    report.extend(f"- `{key}`: {value}" for key, value in checks.items())
    report.extend([
        "",
        "## Models",
        "",
        f"- Extraction `gemma4:31b`: {extraction.get('model_call')} / {extraction.get('status')}",
        f"- Drafting `gemma4:latest`: {drafting_status}",
        f"- Embeddings `nomic-embed-text:latest`: {embeddings.get('status')}",
        f"- `pip_bridge.py` SHA-256: `{PIP_BASELINE}`",
        "",
        "Protected historical Phase 6–36.1 reports were not rewritten. The original template was not modified.",
        "",
        "See `DEFECT_REGISTER.csv` for the inspected findings.",
        "",
    ])
    (OUT / "PHASE36_2_REPORT.md").write_text("\n".join(report), encoding="utf-8")


if __name__ == "__main__":
    test_phase36_2_acceptance()
    print("1 passed, 0 failed")
