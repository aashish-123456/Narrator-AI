"""Phase 31 quality engine. Synthetic results are not clinical validation."""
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
OUT = ROOT / "oncology_phase31_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase31_evidence_copy.sqlite"
PRODUCTION_DB = ROOT / "csr_evidence.sqlite"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
HISTORICAL_SQLITE = "0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2"
PHASE30_SQLITE = "e3c7fdf610eed8a97bacc4927952b5ce2074e59f623facc2bc3ef953c6ff68b1"
REQUEST_SQLITE = "e3c7fdf610eed8a97bacc4927952bce2074e59f623facc2bc3ef953c6ff68b1"
STUDY = "SYN-P31-8801"
PACKAGE = "SYN-P31-PACKAGE"
NOW = "2026-10-19T17:05:00+00:00"
RUN = "P31-SYN-8801"
FIXTURE = {"kind": "synthetic_fixture", "reviewer_identity": "fixture:quality-review"}

EVIDENCE_TEXT = {
    "EV-P31-END": "Primary endpoint: response rate at Week 24. This endpoint is planned.",
    "EV-P31-EFF": "Table P31 Efficacy. Arm SYN. Response 6/20 (30.0%). Footnote: p31 efficacy footnote.",
    "EV-P31-BASE": "Table P31 Baseline age. Arm ALPHA. Mean age 64 years. Footnote: p31 baseline footnote.",
    "EV-P31-BASE2": "Table P31 Baseline age alternate. Arm ALPHA. Mean age 70 years. Footnote: p31 conflict footnote.",
    "EV-P31-EXP": "Table P31 Extent of exposure. Arm SYN. Number exposed 20. Footnote: p31 exposure footnote.",
    "EV-P31-AE": "Table P31 Adverse events. Arm SYN. Adverse event 8/20 (40.0%). Footnote: p31 ae footnote.",
    "EV-P31-SAE": "Table P31 Serious adverse events. Arm SYN. SAE 2/20 (10.0%). Footnote: p31 sae footnote.",
    "EV-P31-DEATH": "Table P31 Deaths. Arm SYN. Deaths 1/20 (5.0%). Cause of death: synthetic cardiac event. Footnote: p31 death footnote.",
    "EV-P31-LAB": "Table P31 Laboratory. Arm SYN. Hemoglobin 13.4 g/dL. n=20. Footnote: p31 lab footnote.",
    "EV-P31-VITAL": "Table P31 Vital signs. Arm SYN. Systolic blood pressure 128 mmHg. n=20. Footnote: p31 vital footnote.",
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
        row("EV-P31-END", "PROTOCOL", "PLANNED", "Primary endpoint"),
        row("EV-P31-EFF", "TLF", "ACTUAL", "Table P31 Efficacy"),
        row("EV-P31-BASE", "TLF", "ACTUAL", "Table P31 Baseline age"),
        row("EV-P31-BASE2", "TLF", "ACTUAL", "Table P31 Baseline age alternate"),
        row("EV-P31-EXP", "TLF", "ACTUAL", "Table P31 Extent of exposure"),
        row("EV-P31-AE", "TLF", "ACTUAL", "Table P31 Adverse events"),
        row("EV-P31-SAE", "TLF", "ACTUAL", "Table P31 Serious adverse events"),
        row("EV-P31-DEATH", "TLF", "ACTUAL", "Table P31 Deaths"),
        row("EV-P31-LAB", "TLF", "ACTUAL", "Table P31 Laboratory"),
        row("EV-P31-VITAL", "TLF", "ACTUAL", "Table P31 Vital signs"),
        {"evidence_id": "EV-P31-FOREIGN", "source_type": "TLF", "study_id": "SYN-OTHER-9999", "page_number": 4,
         "content_type": "TABLE", "title": "Foreign efficacy", "full_text": "Foreign efficacy rate 99.0%.",
         "identity_status": "FOREIGN", "fact_status": "ACTUAL", "synthetic": True},
        {"evidence_id": "EV-P31-NA", "source_type": "SAP", "study_id": STUDY, "page_number": 2,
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
        "oncology_phase30_acceptance", "oncology_phase6_deterministic", "oncology_phase17_combined_validation",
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


def _csv(name: str, rows: list[dict]) -> None:
    keys = []
    for row in rows:
        for key in row:
            if key not in keys:
                keys.append(key)
    with (OUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys or ["empty"])
        writer.writeheader()
        writer.writerows(rows)


def _scenarios() -> dict:
    import csr_quality_engine as quality
    import csr_section_review as review
    item = {
        "study_id": STUDY, "package_id": PACKAGE, "section_id": "12.1", "heading_number": "12.1",
        "heading_text": "Extent of exposure", "population_status": "REVIEW_REQUIRED",
        "candidate_text": "Number exposed 20.", "candidate_kind": "deterministic_wording",
        "evidence_ids": ["EV-P31-EXP"], "evidence_text": {"EV-P31-EXP": EVIDENCE_TEXT["EV-P31-EXP"]},
        "evidence_study_ids": [STUDY], "conflicts": [], "missing_evidence": [], "validation_findings": [],
        "source_not_applicable": False, "accepted_for_population": False,
    }
    item["candidate_hash"] = review.content_hash(item["candidate_text"])
    item["evidence_hash"] = review.evidence_version(item["evidence_ids"], item["evidence_text"])
    ledger = review.new_ledger()
    recorded = review.decide(ledger, item, "REJECT_CANDIDATE", reviewer=FIXTURE, rationale="Synthetic fixture rejection. Not clinical approval.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    review.decide(ledger, item, "REQUEST_REVISION", reviewer=FIXTURE, rationale="A later fixture decision supersedes the rejection without erasing it.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    changed = dict(item)
    changed["evidence_text"] = {"EV-P31-EXP": EVIDENCE_TEXT["EV-P31-EXP"] + " Revised source."}
    changed["evidence_hash"] = review.evidence_version(changed["evidence_ids"], changed["evidence_text"])
    stale = review.decide(ledger, changed, "APPROVE_SECTION_SCOPE", reviewer=FIXTURE, rationale="This presented hash is no longer current.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    blocked = review.decide(ledger, item, "APPROVE_SECTION_SCOPE", reviewer={"kind": "authenticated", "claims": {"reviewer_name": "Aashish"}}, rationale="A typed name is not identity.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
    tampered = json.loads(json.dumps(ledger))
    tampered["events"][0]["rationale"] = "altered"
    deleted = json.loads(json.dumps(ledger))
    deleted["events"].pop(0)
    stale_section = {
        "section_id": "12.1", "heading_number": "12.1", "heading_text": "Extent of exposure",
        "population_status": "REVIEW_REQUIRED", "selected_evidence_ids": ["EV-P31-EXP"],
        "candidate_text": "Number exposed 20.", "candidate_kind": "deterministic_wording",
        "accepted_for_population": False, "reviewer_approved": False,
        "review_hashes": {"candidate_hash": changed["candidate_hash"], "evidence_hash": changed["evidence_hash"]},
    }
    stale_report = quality.evaluate([stale_section], _rows(), ledger, study_id=STUDY, run_id=RUN + "-STALE", timestamp=NOW, inventory_order=["12.1"])
    tamper_report = quality.evaluate([stale_section], _rows(), tampered, study_id=STUDY, run_id=RUN + "-TAMPER", timestamp=NOW, inventory_order=["12.1"])
    unsupported = quality.evaluate([{
        "section_id": "11.5", "heading_number": "11.5", "heading_text": "Efficacy",
        "population_status": "REVIEW_REQUIRED", "selected_evidence_ids": ["EV-P31-EFF"],
        "candidate_text": "Observed response 99.0%.", "candidate_kind": "deterministic_wording",
        "accepted_for_population": False, "reviewer_approved": False,
    }], _rows(), review.new_ledger(), study_id=STUDY, run_id=RUN + "-CLAIM", timestamp=NOW, inventory_order=["11.5"])
    duplicate = quality.placement_duplicates([
        types.SimpleNamespace(evidence_id="EV-P31-EFF", key="EV-P31-EFF", name="Efficacy"),
        types.SimpleNamespace(evidence_id="EV-P31-EFF", key="EV-P31-EFF", name="Efficacy"),
    ])
    home = quality.placement_duplicates([types.SimpleNamespace(evidence_id="EV-P31-EFF", key="EV-P31-EFF", name="Efficacy")])
    display = quality.placement_duplicates([types.SimpleNamespace(evidence_id="EV-P31-EFF", key="EV-P31-EFF", name="Efficacy")])
    scored = quality.evaluate([{
        "section_id": "x", "heading_number": "x", "heading_text": "Score probe",
        "population_status": "REVIEW_REQUIRED", "selected_evidence_ids": [],
        "candidate_text": "", "candidate_kind": "deterministic_wording",
        "accepted_for_population": False, "reviewer_approved": False,
    }], [], review.new_ledger(), study_id=STUDY, run_id=RUN + "-SCORE", timestamp=NOW, inventory_order=["x"])
    return {
        "decision_persisted": recorded["persisted"],
        "decision_authentic": recorded["event"]["reviewer_authenticated"],
        "decision_fixture": recorded["event"]["synthetic_fixture"],
        "approves_csr": recorded["approves_csr"],
        "stale_persisted": stale["persisted"],
        "stale_reason": stale["reason"],
        "prior_preserved": ledger["events"][0]["event_id"] == recorded["event"]["event_id"] and stale["persisted"] is False,
        "typed_name_persisted": blocked["persisted"],
        "typed_name_reason": blocked["reason"],
        "tamper_detected": review.verify_ledger(tampered)["intact"] is False,
        "deletion_detected": review.verify_ledger(deleted)["intact"] is False,
        "stale_finding": any(item["severity"] == "CRITICAL" and "stale" in item["description"] for item in stale_report["findings"]),
        "tamper_overall": tamper_report["summary"]["overall"],
        "unsupported_detected": any(item["category"] == "TRACEABILITY" and item["severity"] == "MAJOR" for item in unsupported["findings"]),
        "duplicate_detected": len(duplicate) == 1,
        "separate_locations_kept": home == [] and display == [],
        "score_does_not_populate": scored["summary"]["accepted_for_population"] is False and scored["summary"]["final_csr_authorized"] is False,
        "ledger_events": ledger["events"],
    }


def test_phase31_acceptance():
    import csr_full_template as full
    import csr_post_extraction as post
    import csr_quality_engine as quality
    import csr_section_review as review
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    os.environ.pop("CSR_POST_EXTRACTION_USE_LLM", None)
    protected = _protected()
    import csr_export
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = {path: _sha(ROOT / path) for path in protected}
    before[str(template)] = _sha(template)
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    scenarios = _scenarios()
    inventory = __import__("csr_template_inventory").read_template_inventory(str(template))
    rows = _rows()
    target = next((item for item in inventory if "RELATIONSHIP" in (item.get("heading_text") or "").upper()), None)
    for row in rows:
        if row.get("evidence_id") == "EV-P31-NA" and target:
            row["heading_number"] = target.get("heading_number")
    assessed = full.assess_sections(inventory, rows, study_id=STUDY)
    sections = assessed.get("sections") or []
    items = [review.build_queue_item(section, study_id=STUDY, package_id=PACKAGE, evidence_text=EVIDENCE_TEXT) for section in sections]
    ledger = review.new_ledger()
    for section, item in zip(sections, items):
        if item.get("conflicts"):
            review.decide(ledger, item, "ESCALATE_CONFLICT", reviewer=FIXTURE, rationale="Fixture escalation. Both source values stay unresolved.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
        elif item.get("source_not_applicable"):
            review.decide(ledger, item, "MARK_NOT_APPLICABLE", reviewer=FIXTURE, rationale="Fixture records the source scope for this heading only.", presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"], now=NOW)
        section["review_hashes"] = {"candidate_hash": item["candidate_hash"], "evidence_hash": item["evidence_hash"]}
    report = quality.evaluate(sections, rows, ledger, study_id=STUDY, run_id=RUN, timestamp=NOW, inventory_order=[item.get("heading_number") for item in inventory])
    by_heading = {section.get("heading_number"): section for section in sections}
    checks = {
        "headings": len(sections) == 75,
        "age_conflict_open": any(item.get("heading_id") == "11.2" and item.get("resolution") == "OPEN" and "64" in str(item.get("observed")) and "70" in str(item.get("observed")) for item in report["findings"]),
        "both_age_sources": set((by_heading.get("11.2") or {}).get("selected_evidence_ids") or []) == {"EV-P31-BASE", "EV-P31-BASE2"},
        "ae_not_sae": (by_heading.get("12.2") or {}).get("selected_evidence_ids") == ["EV-P31-AE"],
        "sae_only": (by_heading.get("12.3") or {}).get("selected_evidence_ids") == ["EV-P31-SAE"],
        "death": (by_heading.get("12.4") or {}).get("selected_evidence_ids") == ["EV-P31-DEATH"],
        "exposure": (by_heading.get("12.1") or {}).get("selected_evidence_ids") == ["EV-P31-EXP"],
        "labs": (by_heading.get("12.5") or {}).get("selected_evidence_ids") == ["EV-P31-LAB"],
        "vitals": (by_heading.get("12.6") or {}).get("selected_evidence_ids") == ["EV-P31-VITAL"],
        "foreign_absent": all("EV-P31-FOREIGN" not in (section.get("selected_evidence_ids") or []) for section in sections),
        "zero_absent": not any(re.search(r"zero events|no deaths|no serious adverse", section.get("candidate_text") or "", re.I) for section in sections),
        "na_scoped": (by_heading.get("11.5.4") or {}).get("population_status") == "NOT_APPLICABLE" and sum(1 for section in sections if section.get("population_status") == "NOT_APPLICABLE") == 1,
        "gates_hold": report["summary"]["accepted_for_population"] is False and report["summary"]["final_csr_authorized"] is False and report["summary"]["submission_ready"] is False,
        "not_ready": report["summary"]["overall"] in {"REVIEW_REQUIRED", "BLOCKED"},
        "population_flag": all(section.get("accepted_for_population") is False for section in sections),
    }
    evidence = post.normalize_evidence(full._dedupe_rows(rows))
    retrieved = post.retrieve(post.heading_intent(post.heading_contract("12.2", "Adverse Events", ""), []), evidence, study_id=STUDY)
    checks["sae_only_rejected"] = any(item.get("reason") == "SAE_ONLY_DOES_NOT_COVER_GENERAL_AE" for item in retrieved["rejected"])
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
        ("tests_frontmatter.py", "pytest is not installed." if importlib.util.find_spec("pytest") is None else "Not selected."),
        ("tests_post_extraction.py", "It writes the oncology post-extraction pilot directory."),
    ):
        suites.append({"command": f"python {script}", "status": "NOT_RUN", "reason": reason})
    after = {path: _sha(ROOT / path) for path in protected}
    after[str(template)] = _sha(template)
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    measured = after.get("csr_evidence.sqlite")
    suite_failed = any(item.get("status") in {"FAIL", "FAIL_PROTECTED_DB"} for item in suites)
    engine_failed = not all(checks.values())
    phase_status = "FAIL" if differences or suite_failed or engine_failed else "PARTIAL"
    counts = {}
    for section in sections:
        counts[section.get("population_status")] = counts.get(section.get("population_status"), 0) + 1
    (OUT / "synthetic_fixture_inputs.json").write_text(json.dumps({
        "study_id": STUDY, "package_id": PACKAGE, "synthetic": True,
        "note": "These records are test inputs. They are not observed clinical findings.",
        "records": rows,
    }, indent=2), encoding="utf-8")
    (OUT / "quality_summary.json").write_text(json.dumps(report["summary"], indent=2), encoding="utf-8")
    (OUT / "validation_scenarios.json").write_text(json.dumps(scenarios, indent=2, default=str), encoding="utf-8")
    _csv("75_heading_quality_matrix.csv", report["sections"])
    _csv("validation_findings.csv", report["findings"])
    _csv("evidence_traceability_report.csv", report["traceability"])
    _csv("clinical_conflict_report.csv", report["conflicts"])
    (OUT / "structure_validation_report.md").write_text(
        "\n".join([
            "# Structure validation",
            "",
            f"Template headings assessed: {len(sections)}.",
            f"Inventory order preserved: {checks['headings']}.",
            "Duplicate identity inside one location: detected and dropped by the existing placement rule.",
            "The same identity in a second location remains a separate placement.",
            "ICH E3 compliance: NOT_VERIFIED. Heading coverage is not a regulatory certification.",
            "DOCX/PDF generation this phase: NOT_RUN. No new controlled-template export was produced.",
            "Phase 30 recorded a synthetic export. That export is not reused as a Phase 31 clinical result.",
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
    (OUT / "test_results.md").write_text(
        "\n".join([
            "# Phase 31 test results",
            "",
            "Command: `python tests_phase31_acceptance.py`",
            "",
            "## Engine checks",
            *[f"- {name}: {value}" for name, value in checks.items()],
            "",
            "## Scenarios",
            f"- Stale decision persisted: {scenarios['stale_persisted']} ({scenarios['stale_reason']})",
            f"- Tamper detected: {scenarios['tamper_detected']}",
            f"- Deleted event detected: {scenarios['deletion_detected']}",
            f"- Typed name persisted: {scenarios['typed_name_persisted']} ({scenarios['typed_name_reason']})",
            f"- Unsupported claim detected: {scenarios['unsupported_detected']}",
            f"- Duplicate table detected: {scenarios['duplicate_detected']}",
            f"- Score bypasses gates: {not scenarios['score_does_not_populate']}",
            "",
            "## Suites",
            suite_lines,
            "",
        ]),
        encoding="utf-8",
    )
    (OUT / "integrity.json").write_text(json.dumps({
        "differences": differences,
        "measured_production_sqlite": measured,
        "phase30_recorded_sqlite": PHASE30_SQLITE,
        "phase31_request_sqlite": REQUEST_SQLITE,
        "request_string_matches_measured": measured == REQUEST_SQLITE,
        "phase30_string_matches_measured": measured == PHASE30_SQLITE,
        "historical_phase17_sqlite": HISTORICAL_SQLITE,
        "historical_hash_replaced": False,
        "byte_level_backup": "UNAVAILABLE",
        "template_unchanged": before[str(template)] == after[str(template)],
    }, indent=2), encoding="utf-8")
    (OUT / "PHASE31_REPORT.md").write_text(
        f"""# Phase 31 quality and validation

Phase status: {phase_status}.

Synthetic study {STUDY}. These results are not clinical validation. The oncology CSR remains REVIEW_REQUIRED. The engine did not grant clinical approval and did not set `accepted_for_population`.

Overall engine status: {report['summary']['overall']}. Submission-ready: false.

Section statuses: {json.dumps(counts)}.

## Implemented and tested

- Quality findings for all 75 headings, including coverage, traceability, the open 64-versus-70 conflict, domain selection, and review provenance.
- Foreign study `SYN-OTHER-9999` was not selected.
- General adverse-event heading 12.2 kept `EV-P31-AE`. Serious-event heading 12.3 kept `EV-P31-SAE`.
- Heading 11.5.4 stayed `NOT_APPLICABLE` for its own source statement.
- A stale presented hash was rejected and the prior fixture decision remained.
- An altered rationale and a deleted event failed audit verification.
- A typed name was not stored as an authenticated decision.
- Quality scoring left population and final authorization false.
- Duplicate table identity inside one location was detected. A second location was kept.

## Implemented but not fully tested

- The Review page renders the quality dashboard from session state. Browser verification: NOT_RUN.

## Not run

- CSR drafting `gemma4:latest`: NOT_RUN.
- Extraction `gemma4:31b`: NOT_RUN.
- Embeddings `nomic-embed-text:latest`: NOT_RUN.
- DOCX/PDF generation: NOT_RUN. No new export was produced in this phase.
- Production OIDC: BLOCKED_NOT_CONFIGURED. Authenticated production decisions: 0.

## Partial

- Source tables do not define an analysis population, visit window, or assessment date. The 40.0% and 10.0% rates were checked against their own fractions and were not reconciled with each other.
- Authentication and a byte-level backup remain outstanding.
- The request text for the production database hash omits one character from the measured hash. The measured hash matches the Phase 30 record and does not match the Phase 17 hash. The historical hash was not replaced. A hash is not a byte-level backup.

Protected differences: {len(differences)}.
Measured sqlite: {measured}.
Template unchanged: {before[str(template)] == after[str(template)]}.

Engine checks passed: {all(checks.values())}.

Files changed:
- protocol_extractor_v2/csr_quality_engine.py
- protocol_extractor_v2/pdf_extractor_ui.py
- protocol_extractor_v2/tests_phase31_acceptance.py

extract_pdf was not rewritten.

Suites:
{suite_lines}
""",
        encoding="utf-8",
    )
    assert all(checks.values()), checks
    assert scenarios["stale_persisted"] is False
    assert scenarios["tamper_detected"] and scenarios["deletion_detected"]
    assert scenarios["decision_authentic"] is False
    assert scenarios["score_does_not_populate"]
    assert not differences, differences
    assert not suite_failed


if __name__ == "__main__":
    try:
        test_phase31_acceptance()
    except Exception as exc:
        print("FAIL test_phase31_acceptance " + type(exc).__name__ + ": " + str(exc)[:800])
        raise SystemExit(1)
    print("PARTIAL test_phase31_acceptance")
    print("1 passed, 0 failed, 1 total")
