"""Phase 33 draft population. Inserted text is not clinical approval."""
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
OUT = ROOT / "oncology_phase33_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase33_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
PHASE30_SQLITE = "e3c7fdf610eed8a97bacc4927952b5ce2074e59f623facc2bc3ef953c6ff68b1"
STUDY = "SYN-P33-8801"
PACKAGE = "SYN-P33-PACKAGE"
NOW = "2026-10-19T17:40:00+00:00"
FIXTURE = {"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase33-population"}
STATEMENTS = {"11.5", "12.1", "12.2.2", "12.3", "12.4", "12.5", "12.6"}
EVIDENCE_TEXT = {
    "EV-P33-END": "Primary endpoint: response rate at Week 24. This endpoint is planned.",
    "EV-P33-EFF": "Table P33 Efficacy. Arm SYN. Response 6/20 (30.0%). Footnote: p33 efficacy footnote.",
    "EV-P33-BASE": "Table P33 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p33 baseline footnote.",
    "EV-P33-BASE2": "Table P33 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p33 conflict footnote.",
    "EV-P33-EXP": "Table P33 Extent of exposure. Arm SYN. Number exposed 20. Footnote: p33 exposure footnote.",
    "EV-P33-AE": "Table P33 Adverse events. Arm SYN. Adverse event 8/20 (40.0%). Footnote: p33 ae footnote.",
    "EV-P33-SAE": "Table P33 Serious adverse events. Arm SYN. SAE 2/20 (10.0%). Footnote: p33 sae footnote.",
    "EV-P33-DEATH": "Table P33 Deaths. Arm SYN. Deaths 1/20 (5.0%). Cause of death: synthetic cardiac event. Footnote: p33 death footnote.",
    "EV-P33-LAB": "Table P33 Laboratory. Arm SYN. Hemoglobin 13.4 g/dL. n=20. Footnote: p33 lab footnote.",
    "EV-P33-VITAL": "Table P33 Vital signs. Arm SYN. Systolic blood pressure 128 mmHg. n=20. Footnote: p33 vital footnote.",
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


def _rows() -> list[dict]:
    def row(identifier, source, fact, title, predecessor=""):
        return {
            "evidence_id": identifier, "predecessor_evidence_id": predecessor, "source_type": source,
            "study_id": STUDY, "page_number": 1, "content_type": "TABLE" if source == "TLF" else "PARAGRAPH",
            "title": title, "full_text": EVIDENCE_TEXT[identifier], "identity_status": "ACCEPTED_FOR_PACKAGE",
            "fact_status": fact, "synthetic": True, "document_name": f"{source.lower()}.pdf", "document_version": "synthetic-1",
        }
    return [
        row("EV-P33-END", "PROTOCOL", "PLANNED", "Primary endpoint"),
        row("EV-P33-EFF", "TLF", "ACTUAL", "Table P33 Efficacy"),
        row("EV-P33-BASE", "TLF", "ACTUAL", "Table P33 Baseline age", "EV-P32-BASE"),
        row("EV-P33-BASE2", "TLF", "ACTUAL", "Table P33 Baseline age alternate", "EV-P32-BASE2"),
        row("EV-P33-EXP", "TLF", "ACTUAL", "Table P33 Extent of exposure"),
        row("EV-P33-AE", "TLF", "ACTUAL", "Table P33 Adverse events"),
        row("EV-P33-SAE", "TLF", "ACTUAL", "Table P33 Serious adverse events"),
        row("EV-P33-DEATH", "TLF", "ACTUAL", "Table P33 Deaths"),
        row("EV-P33-LAB", "TLF", "ACTUAL", "Table P33 Laboratory"),
        row("EV-P33-VITAL", "TLF", "ACTUAL", "Table P33 Vital signs"),
        {"evidence_id": "EV-P33-FOREIGN", "source_type": "TLF", "study_id": "SYN-OTHER-9999", "page_number": 4,
         "content_type": "TABLE", "title": "Foreign efficacy", "full_text": "Foreign efficacy rate 99.0%.",
         "identity_status": "FOREIGN", "fact_status": "ACTUAL", "synthetic": True},
        {"evidence_id": "EV-P33-NA", "source_type": "SAP", "study_id": STUDY, "page_number": 2,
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
        "oncology_phase30_acceptance", "oncology_phase31_acceptance", "oncology_phase32_acceptance",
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
        completed = subprocess.run([sys.executable, str(ROOT / script)], cwd=str(ROOT), env=_env(CSR_PHASE_OUTPUT_ROOT=str(REGRESSION), CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=240)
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


def _under(docx_path: Path) -> dict[str, str]:
    from docx import Document
    from docx.oxml.ns import qn
    chunks: dict[str, list[str]] = {}
    heading = ""
    headings = []
    everything: list[str] = []
    for child in Document(str(docx_path)).element.body.iterchildren():
        if child.tag.endswith("}p"):
            style = ""
            properties = child.find(qn("w:pPr"))
            if properties is not None:
                named = properties.find(qn("w:pStyle"))
                if named is not None:
                    style = named.get(qn("w:val")) or ""
            text = "".join(node.text or "" for node in child.iter(qn("w:t")))
            everything.append(text)
            if "Heading" in style:
                heading = text.strip()
                headings.append(heading)
                chunks.setdefault(heading, [])
            elif heading:
                chunks.setdefault(heading, []).append(text)
        elif child.tag.endswith("}tbl"):
            cells = " ".join(node.text or "" for node in child.iter(qn("w:t")))
            everything.append(cells)
            if heading:
                chunks.setdefault(heading, []).append(cells)
    return {"headings": headings, "body": {key: "\n".join(value) for key, value in chunks.items()}, "full_text": "\n".join(everything)}


def _body_for(parts: dict, fragment: str) -> str:
    import csr_heading_match as headings
    target = headings.compact_heading(fragment)
    for title, body in parts["body"].items():
        if headings.compact_heading(title) == target or target in headings.compact_heading(title):
            return body
    return ""


def test_phase33_acceptance():
    import csr_export
    import csr_full_template as full
    import csr_population_engine as population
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
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
    rows = _rows()
    target = next((item for item in inventory if "RELATIONSHIP" in (item.get("heading_text") or "").upper()), None)
    for row in rows:
        if row.get("evidence_id") == "EV-P33-NA" and target:
            row["heading_number"] = target.get("heading_number")
    parents = {row.get("parent_section_id") for row in inventory if row.get("parent_section_id")}
    child = next(row for row in inventory if row.get("parent_section_id"))
    parent = next(row for row in inventory if row.get("section_id") == child.get("parent_section_id"))
    assessed = full.assess_sections(inventory, rows, study_id=STUDY)
    sections = assessed["sections"]
    for section in sections:
        section["study_id"] = STUDY
    plan = population.insertion_plan(sections, rows, study_id=STUDY, statement_numbers=STATEMENTS)
    specs = population.mark_containers(population.build_heading_specs(inventory), plan)
    by_number = {section.get("heading_number"): section for section in sections}
    by_draft = {item.get("heading_number"): item for item in plan}
    conflict = by_draft["11.2"]["text"]
    ae = by_draft["12.2.2"]["text"]
    sae = by_draft["12.3"]["text"]
    checks = {
        "heading_count": len(inventory) == 75 and len(sections) == 75,
        "parent_link": child.get("parent_section_id") == parent.get("section_id") and parent.get("section_id") in parents,
        "depths": len({row.get("level") for row in inventory}) > 1,
        "conflict_quotes_both": "64 years" in conflict and "70 years" in conflict and "Neither value is selected" in conflict and "EV-P32-BASE" in conflict and "EV-P32-BASE2" in conflict,
        "conflict_not_chosen": "mean age is 64" not in conflict.casefold() and "mean age is 70" not in conflict.casefold(),
        "ae_scope": "40.0%" in ae and "EV-P33-AE" in ae and "10.0%" not in ae,
        "sae_scope": "10.0%" in sae and "EV-P33-SAE" in sae and "40.0%" not in sae,
        "foreign_not_drafted": all("EV-P33-FOREIGN" not in item["text"] and "99.0%" not in item["text"] for item in plan),
        "zero_not_drafted": all("zero events" not in item["text"].casefold() and "no deaths" not in item["text"].casefold() for item in plan),
        "na_scoped": by_draft.get("11.5.4", {}).get("kind") == "not_applicable" and sum(1 for item in plan if item["kind"] == "not_applicable") == 1,
        "parent_not_copied": "12.2" not in by_draft and "11.5.1" not in by_draft,
        "gate": all(section.get("accepted_for_population") is False for section in sections) and assessed["status_counts"].get("POPULATED", 0) == 0,
        "draft_not_approved": all(item["accepted_for_population"] is False and item["approves_csr"] is False and item["model_invoked"] is False for item in plan),
    }
    ledger = review.new_ledger()
    for number in ("9.1.1", "11.2", "11.4"):
        item = review.build_queue_item(by_number[number], study_id=STUDY, package_id=PACKAGE, evidence_text=EVIDENCE_TEXT)
        review.decide(ledger, item, "ESCALATE_CONFLICT", reviewer=FIXTURE, rationale="Fixture escalation. Both ages remain unresolved.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
        refused = review.decide(ledger, item, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="Must not approve the conflict.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
        checks[f"approval_blocked_{number}"] = refused["reason"] == "UNRESOLVED_VALIDATION" and refused["persisted"] is False
    report = quality.evaluate(sections, rows, ledger, study_id=STUDY, run_id="P33-SYN-8801", timestamp=NOW, inventory_order=[row.get("heading_number") for row in inventory])
    checks["quality_open"] = all(any(item.get("heading_id") == number and item.get("severity") == "CRITICAL" and item.get("resolution") == "OPEN" for item in report["findings"]) for number in ("9.1.1", "11.2", "11.4"))
    checks["authorization_blocked"] = report["summary"]["final_csr_authorized"] is False and report["summary"]["submission_ready"] is False
    evidence = post.normalize_evidence(full._dedupe_rows(rows))
    retrieved = post.retrieve(post.heading_intent(post.heading_contract("12.2", "Adverse Events", ""), []), evidence, study_id=STUDY)
    checks["sae_rejected_for_ae"] = any(item.get("reason") == "SAE_ONLY_DOES_NOT_COVER_GENERAL_AE" for item in retrieved["rejected"])
    extraction = _extract()
    exported = _export(template)
    insertion = {"inserted": [], "skipped": [], "rerun_skipped": []}
    docx = next(iter((REGRESSION / "word_export").glob("phase33*.docx")), None)
    pdf = OUT / "phase33_synthetic.pdf"
    if docx is not None:
        shutil.copyfile(docx, OUT / docx.name)
        insertion = population.insert_drafts(str(OUT / docx.name), plan, pdf_path=str(pdf))
        rerun = population.insert_drafts(str(OUT / docx.name), plan, pdf_path=str(pdf))
        insertion["rerun_skipped"] = rerun.get("skipped")
        parts = _under(OUT / docx.name)
        populated = _body_for(parts, "DEMOGRAPHIC AND OTHER BASELINE CHARACTERISTICS")
        incidence = _body_for(parts, "INCIDENCE OFADVERSE EVENTS")
        serious = _body_for(parts, "SERIOUS ADVERSE EVENTS")
        checks["inserted_conflict"] = "64 years" in populated and "70 years" in populated and "Neither value is selected" in populated
        checks["inserted_ae"] = "40.0%" in incidence and "EV-P33-AE" in incidence
        checks["inserted_sae"] = "10.0%" in serious and "EV-P33-SAE" in serious
        checks["heading_count_after_insert"] = sum(1 for item in parts["headings"] if item.strip()) == 75
        checks["no_duplicate_draft"] = (OUT / docx.name).read_bytes().count(b"CSR-DRAFT:") == len(plan) or sum(1 for title, body in parts["body"].items() for _ in re.findall(r"CSR-DRAFT:", body)) == len(plan)
        checks["rerun_idempotent"] = set(rerun.get("skipped") or []) >= {item.get("section_id") for item in plan}
        checks["foreign_absent_docx"] = "99.0%" not in "\n".join(parts["body"].values())
        checks["study_id_present"] = STUDY in parts["full_text"] or STUDY in "\n".join(parts["headings"])
    else:
        checks["export_created"] = False
    if pdf.exists():
        import fitz
        opened = fitz.open(str(pdf))
        pdf_text = "\n".join(page.get_text("text") for page in opened)
        page_count = opened.page_count
        opened.close()
        checks["pdf_reopened"] = STUDY in pdf_text and "64 years" in pdf_text and "70 years" in pdf_text
        checks["pdf_pages"] = page_count
    suites = []
    stopped = False
    for script in (
        "tests_phase9_gate.py", "tests_phase10_table_integrity.py", "tests_phase11_provenance.py", "tests_phase12_provenance.py",
        "tests_phase13_identity_review.py", "tests_phase14_reviewer_adjudication.py", "tests_phase15_reviewer_authorization.py",
        "tests_phase16_oidc_validation.py", "tests_regression.py", "tests_export_bridge.py", "tests_csr_intelligence.py",
        "tests_master_prompt.py", "tests_csr_section_integrity.py",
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
        ("tests_phase32_acceptance.py", "Would rewrite the Phase 32 report. Existing status PARTIAL."),
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    counts = assessed["status_counts"]
    matrix = []
    for spec, section in zip(specs, sections):
        draft = by_draft.get(section.get("heading_number"))
        matrix.append({
            "section_id": section.get("section_id"), "heading_number": section.get("heading_number"), "heading": section.get("heading_text"),
            "parent_section_id": section.get("parent_section_id"), "depth": section.get("level"),
            "expected_content": spec.get("purpose") or spec.get("requirement_note"), "requirement_uncertain": spec.get("requirement_uncertain"),
            "evidence_ids": section.get("selected_evidence_ids"), "candidate_status": "" if draft is None else draft.get("kind"),
            "validation": section.get("population_status"), "insertion": "INSERTED_DRAFT" if draft and draft.get("section_id") in insertion.get("inserted", []) else "NOT_INSERTED",
            "review_status": "ESCALATED" if section.get("heading_number") in {"9.1.1", "11.2", "11.4"} else "UNREVIEWED",
            "accepted_for_population": False, "approves_csr": False,
            "blocker": "unresolved ages 64 and 70" if section.get("heading_number") in {"9.1.1", "11.2", "11.4"} else ("" if draft else "no source-backed draft for this heading"),
        })
    (OUT / "csr_heading_spec.json").write_text(json.dumps({"version": population.ENGINE_VERSION, "heading_count": len(specs), "headings": specs}, indent=2), encoding="utf-8")
    _write_csv("heading_population_matrix.csv", matrix)
    _write_csv("evidence_to_content_traceability.csv", [{"heading_number": item.get("heading_number"), "evidence_ids": item.get("evidence_ids"), "kind": item.get("kind"), "candidate_kind": item.get("candidate_kind"), "model_invoked": False, "text": item.get("text")} for item in plan])
    _write_csv("population_validation_findings.csv", report["findings"])
    (OUT / "population_summary.json").write_text(json.dumps({
        "study_id": STUDY, "synthetic": True, "status_counts": counts, "drafts_planned": len(plan),
        "drafts_inserted": insertion.get("inserted"), "rerun_skipped": insertion.get("rerun_skipped"),
        "accepted_for_population": False, "populated": counts.get("POPULATED", 0), "final_csr_authorized": False,
        "submission_ready": False, "figures_inserted": 0,
        "model_calls": {"drafting_gemma4_latest": "NOT_RUN", "extraction_gemma4_31b": extraction.get("model_call"), "embeddings_nomic_embed_text": "NOT_RUN"},
        "extraction": extraction,
        "candidate_kind": "deterministic_wording", "export": exported, "pdf_pages": checks.get("pdf_pages"),
    }, indent=2, default=str), encoding="utf-8")
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    phase_status = "FAIL" if differences or suite_failed or not all(checks.values()) else "PARTIAL"
    suite_lines = "\n".join(f"- `{item['command']}` — {item['status']}" + (f", exit {item.get('exit_code')}, passed {item.get('passed', 0)}, failed {item.get('failed', 0)}" if "exit_code" in item else "") + (f". {item.get('reason')}" if item.get("reason") else "") for item in suites)
    (OUT / "test_results.md").write_text("# Phase 33 tests\n\nCommand: `python tests_phase33_acceptance.py`\n\n" + "\n".join(f"- {key}: {value}" for key, value in checks.items()) + "\n\n" + suite_lines + "\n", encoding="utf-8")
    (OUT / "PHASE33_REPORT.md").write_text(
        f"""# Phase 33 evidence-grounded draft population

Phase status: {phase_status}.

Synthetic study {STUDY}. The drafts are deterministic source quotations, not model prose and not clinical approval. The oncology CSR remains REVIEW_REQUIRED. Final authorization remains blocked.

Heading tree: {len(inventory)} headings. Parent links and more than one nesting depth were read from the template.
Drafts planned: {len(plan)}. Drafts inserted: {len(insertion.get('inserted') or [])}. Figures inserted: 0.
Section statuses: {json.dumps(counts)}. POPULATED: {counts.get('POPULATED', 0)}.

Sections 9.1.1, 11.2, and 11.4 quote both ages and both source lineages, EV-P32-BASE and EV-P32-BASE2. Neither value is selected. Fixture approval did not persist.
Heading 12.2.2 carries the 40.0% adverse-event source. Heading 12.3 carries the 10.0% serious-event source. Those rates are not reconciled.
Heading 11.5.4 keeps its own non-applicability statement.
Headings without a source-backed draft were left empty. No filler paragraph was added.

Model calls: drafting gemma4:latest NOT_RUN. Extraction gemma4:31b {extraction.get('model_call')}. Text extraction status: {extraction.get('status')}. Embeddings nomic-embed-text:latest NOT_RUN.
The template already contains one empty heading paragraph. The inventory skips it, and the populated file still has 75 non-empty headings.
Fresh export: {exported.get('status')}. PDF pages: {checks.get('pdf_pages')}.
Rerun skipped existing draft markers: {len(insertion.get('rerun_skipped') or [])}.
Protected differences: {len(differences)}. Template unchanged: {before[str(template)] == after[str(template)]}.
Authentication remains BLOCKED_NOT_CONFIGURED. Browser verification: NOT_RUN.

Checks:
{chr(10).join(f'- {key}: {value}' for key, value in checks.items())}

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    assert all(checks.values()), {key: value for key, value in checks.items() if not value}
    assert not differences, differences
    assert not suite_failed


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


def _extract() -> dict:
    import fitz
    folder = REGRESSION / "text_extract"
    folder.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in [f"Protocol Number: {STUDY}", *EVIDENCE_TEXT.values()]:
        page.insert_text((72, y), line[:140])
        y += 16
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
        "def guard(self, address):\n"
        "    host=address[0] if isinstance(address, tuple) else str(address)\n"
        "    if host not in {'127.0.0.1','localhost','::1'}:\n        raise OSError('EXTERNAL_NETWORK_BLOCKED')\n"
        "    return orig(self, address)\n"
        "socket.socket.connect=guard\nimport pip_bridge\n"
        "result=pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), 'protocol.pdf', lambda *_: None)\n"
        "texts=[]\n"
        "for extracted in result.pages:\n"
        "    for region in extracted.regions:\n        texts.append(region.text or '')\n"
        "joined='\\n'.join(texts)\n"
        "Path(sys.argv[5]).write_text(json.dumps({'status':'RETURNED','llm_calls':int((result.llm or {}).get('calls') or 0),'base_url':os.getenv('OLLAMA_BASE_URL'),'model':os.getenv('OLLAMA_MODEL'),'study_present':'SYN-P33-8801' in joined,'age64':'64 years' in joined,'age70':'70 years' in joined,'ae':'40.0%' in joined}), encoding='utf-8')\n",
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
    body["status"] = "PASS" if body.get("study_present") and body.get("age64") and body.get("age70") and body.get("ae") and "ollama.com" not in (body.get("base_url") or "") else "FAILED"
    return body


def _export(template: Path) -> dict:
    probe = REGRESSION / "word_export"
    probe.mkdir(parents=True, exist_ok=True)
    copy = probe / template.name
    shutil.copyfile(template, copy)
    script = probe / "run_fill_template.py"
    script.write_text(
        "import sys, types\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\nimport fitz, csr_builder, csr_export\n"
        "out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]\n"
        "document = fitz.open(); page = document.new_page(); page.insert_text((72, 72), f'Protocol Number: {study}')\n"
        "payload = document.tobytes(); document.close()\n"
        "def doc(kind, name):\n    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}\n"
        "docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]\n"
        "cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={\n"
        " 'study_title': csr_builder.CSRValue('Synthetic Phase 33 Cardiology Study', 'manual'),\n"
        " 'protocol': csr_builder.CSRValue(study, 'manual'), 'test_drug': csr_builder.CSRValue('SYN-P33 stent', 'manual'),\n"
        " 'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'), 'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),\n"
        " 'clinical_phase': csr_builder.CSRValue('2', 'manual'), 'study_description': csr_builder.CSRValue('Synthetic Phase 33 cardiology study package.', 'manual')})\n"
        "def item(key, name, section, left, right, note):\n"
        "    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Value |\\n| --- | --- |\\n| ' + left + ' | ' + right + ' |', footnote=note, caption=name)\n"
        "items = [item('EV-P33-EFF','Table P33 Efficacy','11.5','SYN','6/20 (30.0%)','p33 efficacy footnote'), item('EV-P33-EFF','Table P33 Efficacy','11.5','SYN','6/20 (30.0%)','p33 efficacy footnote'),"
        " item('EV-P33-BASE','Table P33 Baseline age','11.2','ALPHA','64 years','p33 baseline footnote'), item('EV-P33-BASE2','Table P33 Baseline age alternate','11.2','ALPHA','70 years','p33 conflict footnote'),"
        " item('EV-P33-EXP','Table P33 Extent of exposure','12.1','SYN','exposed 20','p33 exposure footnote'), item('EV-P33-AE','Table P33 Adverse events','12.2.2','SYN','8/20 (40.0%)','p33 ae footnote'),"
        " item('EV-P33-SAE','Table P33 Serious adverse events','12.3','SYN','2/20 (10.0%)','p33 sae footnote'), item('EV-P33-DEATH','Table P33 Deaths','12.4','SYN','1/20 (5.0%)','p33 death footnote'),"
        " item('EV-P33-LAB','Table P33 Laboratory','12.5','SYN','13.4 g/dL','p33 lab footnote'), item('EV-P33-VITAL','Table P33 Vital signs','12.6','SYN','128 mmHg','p33 vital footnote')]\n"
        "try:\n exported = csr_export.fill_template(template, cover, items, 'phase33_synthetic', str(out), package_docs=docs)\n status, error = 'RETURNED', ''\n"
        "except Exception as exc:\n exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]\n"
        "(out / 'word_result.json').write_text(__import__('json').dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    try:
        completed = subprocess.run([sys.executable, str(script), str(ROOT), str(probe), str(copy), STUDY], cwd=str(ROOT), env=_env(CSR_EVIDENCE_DB=str(ISOLATED_DB), CSR_POST_EXTRACTION_USE_LLM=""), capture_output=True, text=True, timeout=300)
        timed_out = False
    except subprocess.TimeoutExpired:
        completed, timed_out = None, True
    produced = list(probe.glob("phase33*.docx"))
    return {"status": "BLOCKED" if timed_out or not produced else "PASS", "error": "" if completed is None else (completed.stderr or "")[-300:]}


if __name__ == "__main__":
    try:
        test_phase33_acceptance()
    except Exception as exc:
        print("FAIL test_phase33_acceptance " + type(exc).__name__ + ": " + str(exc)[:800])
        raise SystemExit(1)
    print("PARTIAL test_phase33_acceptance")
    print("1 passed, 0 failed, 1 total")
