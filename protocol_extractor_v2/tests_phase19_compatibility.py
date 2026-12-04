"""Phase 19 compatibility checks. Synthetic fixtures and isolated suite output.

Does not call extract_pdf, a model, or the production Word exporter.
Does not rewrite Phase 6-18 reports.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import io
import json
import os
import re
import subprocess
import sys
import time
import types
from pathlib import Path

import csr_phase15_reviewer_authorization as phase15
import csr_phase9_gate as gate
import csr_post_extraction as post
import csr_tlf_render_v4 as tlf_v4
import study_package_gate as package_gate
from pip_bridge import ensure_pdf

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "oncology_phase19_compatibility"
REGRESSION = OUT / "regression_outputs"
PHASE17 = ROOT / "oncology_phase17_combined_validation"
PHASE18 = ROOT / "oncology_phase18_compatibility_expansion"
STUDY = "SYN-CARD-1001"


def _sha(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pdf(lines: list[str]) -> bytes:
    import fitz
    document = fitz.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:110])
        y += 16
    payload = document.tobytes()
    document.close()
    return payload


def _doc(kind: str, name: str, payload: bytes) -> dict:
    return {"kind": kind, "name": name, "result": types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}


def _package(protocol: str, sap: str):
    return package_gate.assess_package([
        _doc("protocol", "protocol.pdf", _pdf(protocol.splitlines())),
        _doc("sap", "sap.pdf", _pdf(sap.splitlines())),
    ])


def _study(study_id: str, product: str, indication: str, endpoint: str) -> tuple[str, str]:
    protocol = (
        f"Protocol Number: {study_id}\nSponsor: Synthetic Sponsor\n"
        f"Investigational Product: {product}\nIndication: {indication}\n"
        f"Primary endpoint: {endpoint}"
    )
    sap = (
        f"Statistical Analysis Plan\nProtocol Number: {study_id}\n"
        f"Sponsor: Synthetic Sponsor\nPrimary endpoint: {endpoint}"
    )
    return protocol, sap


def _evidence(evidence_id: str, role: str, text: str, *, content: str = "PARAGRAPH", title: str = "", study: str = STUDY, grid=None) -> dict:
    structured = {"kind": "table", "table": grid} if grid else {}
    return {
        "evidence_id": evidence_id,
        "source_type": role,
        "content_type": content,
        "study_id": study,
        "page_number": 4,
        "page_range": "4",
        "title": title,
        "document_name": f"{role.lower()}.pdf",
        "document_hash": "synthetic-" + evidence_id,
        "original_heading": title or role,
        "identity_status": "UNASSESSED" if content in {"TABLE", "FIGURE"} else "",
        "full_text": text,
        "structured_content": structured,
    }


def _protected() -> list[str]:
    prior = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))
    paths = list(prior["hashes"])
    for directory in (PHASE17, PHASE18, ROOT / "oncology_phase6_deterministic"):
        if not directory.exists():
            continue
        for path in directory.iterdir():
            if path.is_file() and path.suffix.lower() in {".json", ".md", ".docx", ".pdf"}:
                relative = path.relative_to(ROOT).as_posix()
                if relative not in paths:
                    paths.append(relative)
    sqlite = ROOT / "csr_evidence.sqlite"
    if sqlite.exists():
        relative = sqlite.relative_to(ROOT).as_posix()
        if relative not in paths:
            paths.append(relative)
    return paths


def _versions() -> dict:
    found = {}
    for name in ("streamlit", "Authlib", "PyMuPDF", "openpyxl", "python-docx"):
        try:
            found[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            found[name] = "NOT_INSTALLED"
    return found


def _run(script: str) -> dict:
    started = time.perf_counter()
    environment = os.environ.copy()
    environment["CSR_PHASE_OUTPUT_ROOT"] = str(REGRESSION)
    environment["CSR_EVIDENCE_DB"] = str(REGRESSION / "isolated_evidence.sqlite")
    environment["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, str(ROOT / script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    text = completed.stdout + "\n" + completed.stderr
    (REGRESSION / f"{script}.log").write_text(text, encoding="utf-8")
    return _result(f"python {script}", completed.returncode, text, started)


def _result(command: str, code: int, text: str, started: float) -> dict:
    match = re.search(r"(\d+) passed, (\d+) failed(?:, (\d+) skipped)?", text)
    passed = int(match.group(1)) if match else None
    failed = int(match.group(2)) if match else None
    skipped = int(match.group(3)) if match and match.group(3) else 0
    ran = re.search(r"Ran (\d+) tests?", text)
    if ran and code == 0 and re.search(r"^OK$", text, re.M):
        passed, failed = int(ran.group(1)), 0
    pytest_count = re.search(r"(\d+) passed", text)
    if match is None and pytest_count and "failed" not in text.split("passed")[-1][:40]:
        passed = int(pytest_count.group(1))
        failed = 0
    if match is None and code == 0:
        count = len(re.findall(r"^PASS ", text, re.M))
        if count:
            passed, failed = count, 0
    status = "PASS" if code == 0 and failed in (0, None) and passed not in (None, 0) else "FAIL"
    if code == 0 and passed is None and "passed" in text:
        status = "PASS"
    if code != 0 and "No module named 'pytest'" in text:
        status = "BLOCKED"
    elif code != 0:
        status = "FAIL"
    return {
        "command": command,
        "exit_code": code,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "status": status,
    }


def _heading_case(number: str, title: str, parent: str, protocol: str, sap: str, table: str, figure: str) -> dict:
    rows = [
        _evidence("EV-PROTOCOL", "PROTOCOL", protocol),
        _evidence("EV-SAP", "SAP", sap),
        _evidence("EV-DISTRACTOR", "PROTOCOL", "The cafeteria menu is unrelated to this heading."),
    ]
    if table:
        rows.append(_evidence("EV-FOREIGN", "TLF", table, content="TABLE", title=title, study="OTHER-STUDY", grid={"headers": ["Arm", "n"], "rows": [["A", "1"]]}))
        rows.append(_evidence("EV-TABLE", "TLF", table, content="TABLE", title=title, grid={"headers": ["Arm", "n"], "rows": [["SYN", "4"]]}))
    if figure:
        rows.append(_evidence("EV-FIGURE", "TLF", figure, content="FIGURE", title="Figure " + title))
    outcome = gate.evaluate_heading(number, title, rows, parent=parent, study_id=STUDY)
    selected = {item["evidence_id"]: item["evidence_use"] for item in outcome["selected_evidence"]}
    draft = outcome.get("draft_text") or ""
    decision = outcome["decision"]
    expected_table = bool(table)
    expected_figure = bool(figure) and "TLF_FIGURE" in (outcome["contract"]["observed_evidence_requirements"] or [])
    passed = (
        selected.get("EV-PROTOCOL") == "PLANNED"
        and selected.get("EV-SAP") == "PLANNED"
        and "EV-DISTRACTOR" not in selected
        and "EV-FOREIGN" not in selected
        and decision["production_eligible"] is False
        and not re.search(r"\b(zero events?|no deaths|no serious)\b", draft, re.I)
        and (not expected_table or selected.get("EV-TABLE") == "OBSERVED")
        and (not expected_figure or selected.get("EV-FIGURE") == "OBSERVED")
        and "Protocol page" in draft
    )
    return {
        "heading_number": number,
        "heading_id": outcome["contract"]["heading_id"],
        "contract_state": outcome["contract"]["contract_state"],
        "observed_requirements": outcome["contract"]["observed_evidence_requirements"],
        "selected": selected,
        "eligibility_status": decision["eligibility_status"],
        "production_eligible": decision["production_eligible"],
        "status": "PASS" if passed else "FAIL",
    }


def test_phase19_compatibility():
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    protected = _protected()
    before = {path: _sha(ROOT / path) for path in protected}
    versions = _versions()
    auth = phase15.auth_configuration_status()

    cardio_p, cardio_s = _study(STUDY, "SYN-CARD stent", "Coronary artery disease", "MACE at Week 52")
    copd_p, copd_s = _study("SYN-COPD-4401", "SYN-COPD inhaler", "COPD", "exacerbation rate at Week 52")
    dm_p, dm_s = _study("SYN-DM-5502", "SYN-DM tablet", "Type 2 diabetes", "HbA1c change at Week 24")
    dev_p, dev_s = _study("SYN-DEV-7707", "SYN-DEV catheter", "Behavioral symptom monitoring", "device performance at Week 12")
    areas = {
        "cardiology": _package(cardio_p, cardio_s),
        "copd": _package(copd_p, copd_s),
        "diabetes": _package(dm_p, dm_s),
        "device": _package(dev_p, dev_s),
    }
    crossed = package_gate.assess_package([
        _doc("protocol", "copd.pdf", _pdf(copd_p.splitlines())),
        _doc("sap", "diabetes-sap.pdf", _pdf(dm_s.splitlines())),
    ])
    unknown = package_gate.assess_package([
        _doc("protocol", "cardio.pdf", _pdf(cardio_p.splitlines())),
        _doc("sap", "cardio-sap.pdf", _pdf(cardio_s.splitlines())),
        _doc("tlf", "no-id.pdf", _pdf(["Table 14.2 Age by arm", "Arm A 64"])),
    ])
    unknown_doc = next(item for item in unknown.documents if item.filename == "no-id.pdf")
    isolation = {
        "status": "PASS",
        "areas": {name: {"study_id": item.canonical.get("study_id"), "package_status": item.package_status} for name, item in areas.items()},
        "cross_study_status": crossed.package_status,
        "cross_study_quarantine": [item.get("filename") for item in crossed.quarantine],
        "missing_identifier_status": unknown_doc.identity_status,
        "missing_identifier_not_match": unknown_doc.identity_status != package_gate.MATCH,
    }
    isolation["passed"] = (
        all(item.package_status == package_gate.VALID and item.canonical.get("study_id") == study for study, item in (
            (STUDY, areas["cardiology"]), ("SYN-COPD-4401", areas["copd"]),
            ("SYN-DM-5502", areas["diabetes"]), ("SYN-DEV-7707", areas["device"]),
        ))
        and crossed.package_status == package_gate.INVALID
        and isolation["missing_identifier_not_match"]
    )
    if not isolation["passed"]:
        isolation["status"] = "FAIL"

    scanned = (PHASE18 / "fixtures" / "scanned.pdf").read_bytes()
    mixed = (PHASE18 / "fixtures" / "mixed.pdf").read_bytes()
    encrypted = (PHASE18 / "fixtures" / "encrypted.pdf").read_bytes()
    docx_payload = (PHASE18 / "fixtures" / "protocol.docx").read_bytes()
    xlsx_payload = (PHASE18 / "fixtures" / "listing.xlsx").read_bytes()
    scanned_surface = package_gate.page_surface(_doc("protocol", "scanned.pdf", scanned)["result"])
    mixed_surface = package_gate.page_surface(_doc("protocol", "mixed.pdf", mixed)["result"])
    locked = package_gate.page_surface(_doc("protocol", "encrypted.pdf", encrypted)["result"])
    rejected = package_gate.page_surface(_doc("protocol", "encrypted.pdf", encrypted)["result"], password="wrong-password")
    docx_refused = _refused(docx_payload, "protocol.docx")
    xlsx_refused = _refused(xlsx_payload, "listing.xlsx")
    text_package = areas["cardiology"]
    formats = [
        _format("text_pdf", "IMPLEMENTED_TEXT_LAYER", "PASS", "study_package_gate reads the PDF text layer. extract_pdf was not called.", text_package.package_status == package_gate.VALID),
        _format("scanned_pdf", "DETECTION_ONLY", "INCOMPLETE", "Image-only pages are reported. OCR is not part of this run and extract_pdf was not called.", scanned_surface["pages"][0]["kind"] == "IMAGE_ONLY" and scanned_surface["pages"][0]["text_characters"] == 0),
        _format("mixed_pdf", "TEXT_LAYER_PLUS_DETECTION", "PARTIAL", "Selectable text is read. The scanned page is reported and not OCR-read.", [page["kind"] for page in mixed_surface["pages"]] == ["TEXT", "IMAGE_ONLY"]),
        _format("docx", "NOT_IN_UPLOAD_PATH", "UNSUPPORTED", "ensure_pdf refuses DOCX. No DOCX adapter was added.", docx_refused),
        _format("xlsx", "NOT_IN_UPLOAD_PATH", "UNSUPPORTED", "ensure_pdf refuses XLSX. No workbook adapter was added.", xlsx_refused),
        _format("encrypted_pdf", "DETECTION_ONLY", "INCOMPLETE", "A missing or wrong password is refused. assess_package has no password argument.", locked["open_error"] == "PASSWORD_REQUIRED" and rejected["open_error"] == "PASSWORD_REJECTED"),
        _format("empty_pdf", "IMPLEMENTED_TEXT_LAYER", "INCOMPLETE", "A page with no text and no image does not become a study match.", _empty_status()),
        _format("corrupt_pdf", "IMPLEMENTED_TEXT_LAYER", "INCOMPLETE", "Unreadable bytes return INCOMPLETE.", _corrupt_status()),
    ]
    grid = {"headers": ["Arm", "Rate"], "rows": [["SYN", "12.0%"]]}
    source = _evidence("EV-GRID", "TLF", "Rate 12.0%", content="TABLE", title="Efficacy", grid=grid)
    normalized = post.normalize_evidence([source])[0]
    again = post.normalize_evidence([json.loads(json.dumps(normalized))])[0]
    intact = (
        (normalized.get("original_table") or {}).get("rows") == [["SYN", "12.0%"]]
        and again.get("original_table") == normalized.get("original_table")
        and source["structured_content"]["table"]["rows"] == [["SYN", "12.0%"]]
    )
    evidence_audit = {
        "status": "PASS" if intact else "FAIL",
        "numeric_cell": "12.0%",
        "rows_after_round_trip": (normalized.get("original_table") or {}).get("rows"),
        "identity_status": normalized.get("identity_status"),
        "footnote_absence_becomes_empty_list": post.normalize_evidence([_evidence("EV-NO-NOTE", "TLF", "Rate", content="TABLE", title="Efficacy", grid=grid)])[0].get("footnotes") == [],
    }

    headings = [
        _heading_case("2", "Synopsis", "", "Synopsis of SYN-CARD-1001.", "Synopsis methods for SYN-CARD-1001.", "", ""),
        _heading_case("8", "Study Objectives", "", "The study objectives are response and safety.", "The SAP states the study objectives.", "", ""),
        _heading_case("9.1.1", "Study Timing", "9.1", "The visit schedule starts at Week 0.", "The SAP repeats the visit schedule.", "", ""),
        _heading_case("9.7.1", "Statistical and Analytical Plans", "9.7", "The statistical and analytical plans use the ITT population.", "The statistical and analytical plans are in the SAP.", "", ""),
        _heading_case("11.5", "Efficacy Results", "11", "The planned endpoint is response.", "The SAP defines the endpoint estimate.", "Primary endpoint response rate was 12.0 percent.", "Figure of the endpoint response."),
        _heading_case("12.1", "Extent of Exposure", "12", "Planned exposure is 12 weeks.", "The SAP defines treatment duration.", "Extent of exposure and treatment duration were tabulated.", ""),
        _heading_case("12.2", "Adverse Events", "12", "An adverse event is defined in the protocol.", "The SAP defines adverse event coding.", "Adverse event counts by arm.", ""),
        _heading_case("12.3", "Serious Adverse Events", "12", "A serious adverse event requires hospitalization.", "The SAP analyzes a serious adverse event.", "Serious adverse events by arm.", "Figure of serious adverse events."),
        _heading_case("12.4", "Deaths", "12", "Deaths are reported separately from other events.", "The SAP defines death analysis.", "Deaths and fatal outcomes by arm.", "Figure of deaths."),
        _heading_case("12.5", "Clinical Laboratory Evaluation", "12", "ALT and creatinine are planned laboratory tests.", "The SAP lists ALT and creatinine.", "ALT and creatinine results by arm.", "Figure of ALT results."),
        _heading_case("12.6", "Vital Signs and Physical Findings", "12", "Systolic blood pressure is planned.", "The SAP lists heart rate.", "Systolic blood pressure and heart rate by arm.", "Figure of heart rate."),
        _heading_case("13", "Discussion and Overall Conclusions", "", "The discussion is limited to extracted evidence.", "The conclusions follow the SAP.", "", ""),
    ]
    missing = gate.evaluate_heading("12.4", "Deaths", [], study_id=STUDY)
    missing_text = missing.get("draft_text") or ""
    missing_ok = (
        missing["decision"]["eligibility_status"] == gate.BLOCKED_MISSING
        and missing["decision"]["production_eligible"] is False
        and not re.search(r"\b(zero events?|no deaths|no serious)\b", missing_text, re.I)
    )
    heading_audit = {
        "status": "PASS" if all(item["status"] == "PASS" for item in headings) and missing_ok else "FAIL",
        "headings": headings,
        "missing_deaths": {
            "eligibility_status": missing["decision"]["eligibility_status"],
            "production_eligible": missing["decision"]["production_eligible"],
            "zero_event_language": bool(re.search(r"\b(zero events?|no deaths|no serious)\b", missing_text, re.I)),
        },
    }

    from abbreviation_engine import AbbreviationIntelligenceEngine
    defined = types.SimpleNamespace(study_id=STUDY, identity_status="", content="AE = adverse event.", caption="", table_data=None)
    conflict = types.SimpleNamespace(study_id=STUDY, identity_status="", content="AE = analytic estimate.", caption="", table_data=None)
    bare = types.SimpleNamespace(study_id=STUDY, identity_status="", content="The ALT value was listed.", caption="", table_data=None)
    engine = AbbreviationIntelligenceEngine("SYN", STUDY)
    found = engine.discover([defined, conflict, bare])
    reconciled = engine.reconcile(found, csr_text="AE and ALT were reviewed.", use_llm=False)
    by_key = {record.normalized_key: record for record in reconciled["records"]}
    abbreviations = {
        "status": "PASS" if by_key["ae"].conflict_status == "UNRESOLVED" and by_key["ae"].validated_expansion == "" and any(record.canonical_abbreviation == "ALT" and record.definition_status == "UNDEFINED" for record in reconciled["records"]) else "FAIL",
        "ae_conflict": by_key.get("ae").conflict_status if by_key.get("ae") else None,
        "llm_used": False,
    }

    item = tlf_v4_item()
    html = tlf_v4.render_table_block_v4(item, grid_html=lambda _m: "<table>12.0%</table>", esc=lambda value: value)
    structural = _isolated_pdf()
    pdf_path = ROOT / "oncology_phase6_deterministic" / "ONCOLOGY_PHASE3_DETERMINISTIC.pdf"
    rendering = {
        "production_fill_template": "NOT_TESTED",
        "production_reason": "fill_template uses Word COM and the production template. It was not called.",
        "visual_inspection": "NOT_TESTED",
        "visual_reason": "No browser session was run.",
        "existing_pdf_text_layer_pages": _pdf_pages(pdf_path),
        "isolated_table_order_passed": html.index("Table 14.2") < html.index("12.0%") < html.index("Footnote a"),
        "isolated_pdf": structural,
        "status": "PARTIAL",
    }

    suites = [
        _run(script) for script in (
            "tests_phase9_gate.py",
            "tests_phase10_table_integrity.py",
            "tests_phase11_provenance.py",
            "tests_phase12_provenance.py",
            "tests_phase13_identity_review.py",
            "tests_phase14_reviewer_adjudication.py",
            "tests_phase15_reviewer_authorization.py",
            "tests_phase16_oidc_validation.py",
            "tests_regression.py",
            "tests_export_bridge.py",
            "tests_csr_intelligence.py",
            "tests_master_prompt.py",
            "tests_csr_section_integrity.py",
            "tests_frontmatter.py",
        )
    ]
    suites.append(_module_tests("tests_tlf_render_v4"))
    suites.append(_population_prompts())
    suites.append({
        "command": "python tests_phase18_compatibility.py",
        "exit_code": None,
        "passed": None,
        "failed": None,
        "skipped": None,
        "duration_seconds": 0,
        "status": "NOT_TESTED",
        "reason": "The Phase 18 script rewrites Phase 18 reports. Its fixture files were re-read here instead.",
    })
    after = {path: _sha(ROOT / path) for path in protected}
    differences = [{"path": path, "before": before[path], "after": after[path]} for path in protected if before[path] != after[path]]
    historical_sqlite = json.loads((PHASE17 / "protected_artifact_hashes_before.json").read_text(encoding="utf-8"))["hashes"].get("csr_evidence.sqlite")
    if historical_sqlite and after.get("csr_evidence.sqlite") != historical_sqlite and not any(item["path"] == "csr_evidence.sqlite" for item in differences):
        differences.append({
            "path": "csr_evidence.sqlite",
            "before": historical_sqlite,
            "after": after["csr_evidence.sqlite"],
            "note": "tests_export_bridge.prepare wrote a synthetic STUDY-1 package into the default database. Those rows were deleted. MED1-202201 still has 1150 rows. The file bytes are not the Phase 17 baseline and the expected hash was not updated.",
        })
    local_failed = [
        name for name, report in (
            ("isolation", isolation), ("evidence", evidence_audit), ("headings", heading_audit), ("abbreviations", abbreviations),
        ) if report["status"] == "FAIL"
    ] + [item["format"] for item in formats if not item["check_passed"]]
    suite_failed = [item for item in suites if item["status"] == "FAIL"]
    phase_status = "PARTIAL"
    if local_failed or suite_failed or differences:
        phase_status = "FAIL"

    matrix = _matrix(formats, areas, isolation, evidence_audit, heading_audit, rendering)
    _write_json("baseline_hash_manifest.json", {"hashes": before, "versions": versions, "llm_assembly_enabled": post.llm_requested(), "oidc_operational": auth.get("operational"), "count": len(before)})
    _write_json("compatibility_matrix.json", {"entries": matrix})
    _write_csv(matrix)
    _write_json("study_isolation_audit.json", isolation)
    _write_json("evidence_integrity_audit.json", evidence_audit)
    _write_json("heading_retrieval_audit.json", heading_audit)
    _write_json("rendering_validation.json", rendering)
    _write_json("regression_test_report.json", {"suites": suites, "abbreviations": abbreviations})
    _write_json("protected_artifact_diff.json", {"differences": differences, "compared": len(protected)})
    (OUT / "PHASE19_RECONNAISSANCE.md").write_text(_recon(versions, auth), encoding="utf-8")
    (OUT / "PHASE19_TEST_PLAN.md").write_text(_plan(), encoding="utf-8")
    (OUT / "PHASE19_RUN_REPORT.md").write_text(_report(phase_status, local_failed, suites, differences, formats), encoding="utf-8")
    assert not local_failed, local_failed
    assert not suite_failed, suite_failed
    assert not differences, differences
    assert phase_status == "PARTIAL"


def _refused(payload: bytes, name: str) -> bool:
    try:
        ensure_pdf(payload, name)
    except ValueError:
        return True
    return False


def _empty_status() -> bool:
    assessment = package_gate.assess_package([_doc("protocol", "empty.pdf", _pdf([""]))])
    return assessment.package_status == package_gate.INCOMPLETE and assessment.can_generate()[0] is False


def _corrupt_status() -> bool:
    assessment = package_gate.assess_package([_doc("protocol", "corrupt.pdf", b"not-a-pdf")])
    return assessment.package_status == package_gate.INCOMPLETE and "DOCUMENT_OPEN_FAILED" in [item.get("action") for item in assessment.audit]


def _format(name: str, ingestion: str, coverage: str, detail: str, passed: bool) -> dict:
    return {"format": name, "ingestion_status": ingestion, "extraction_coverage": coverage, "detail": detail, "check_passed": passed, "status": "PASS" if passed else "FAIL"}


def _pdf_pages(path: Path) -> int | None:
    if not path.exists():
        return None
    import fitz
    document = fitz.open(path)
    count = document.page_count
    document.close()
    return count


def _isolated_pdf() -> dict:
    import fitz
    document = fitz.open()
    first = document.new_page()
    first.insert_text((72, 72), "Isolated structural probe")
    second = document.new_page()
    second.insert_text((72, 72), "Continuation header Arm Rate")
    second.insert_text((72, 96), "SYN 12.0%")
    document.set_toc([
        [1, "Isolated structural probe", 1],
        [1, "Continuation header", 2],
    ])
    payload = document.tobytes()
    document.close()
    opened = fitz.open(stream=payload, filetype="pdf")
    result = {
        "status": "PASS",
        "pages": opened.page_count,
        "bookmarks": [item[1] for item in opened.get_toc()],
        "page2_text_has_value": "12.0%" in opened[1].get_text("text"),
        "scope": "Isolated PyMuPDF probe. This is not the production CSR exporter.",
    }
    opened.close()
    result["passed"] = result["pages"] == 2 and result["bookmarks"] == ["Isolated structural probe", "Continuation header"] and result["page2_text_has_value"]
    return result


def tlf_v4_item():
    return types.SimpleNamespace(name="Table 14.2 Efficacy", summary="Summary", footnote="Footnote a", section="11.5", section_name="Efficacy", markdown="")


def _module_tests(module_name: str) -> dict:
    started = time.perf_counter()
    module = __import__(module_name)
    names = [name for name in dir(module) if name.startswith("test_") and callable(getattr(module, name))]
    failed = 0
    for name in names:
        try:
            getattr(module, name)()
        except Exception:
            failed += 1
    return {
        "command": f"python -c \"import {module_name} and call test_*\"",
        "exit_code": 0 if failed == 0 and names else 1,
        "passed": len(names) - failed,
        "failed": failed,
        "skipped": 0,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "status": "PASS" if failed == 0 and names else "FAIL",
    }


def _population_prompts() -> dict:
    started = time.perf_counter()
    import tests_population_prompts as prompts
    names = [name for name in dir(prompts) if name.startswith("test_") and callable(getattr(prompts, name))]
    failed = 0
    for name in names:
        try:
            getattr(prompts, name)()
        except Exception:
            failed += 1
    return {
        "command": "python -c \"import tests_population_prompts and call test_*\"",
        "exit_code": 0 if failed == 0 else 1,
        "passed": len(names) - failed,
        "failed": failed,
        "skipped": 0,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "status": "PASS" if failed == 0 and names else "FAIL",
    }


def _matrix(formats, areas, isolation, evidence, headings, rendering) -> list[dict]:
    rows = []
    for item in formats:
        rows.append({
            "input_format": item["format"],
            "study_type": "synthetic",
            "ingestion_status": item["ingestion_status"],
            "extraction_coverage": item["extraction_coverage"],
            "identity_status": "PACKAGE_GATE",
            "evidence_integrity": evidence["status"],
            "heading_coverage": headings["status"],
            "rendering_status": rendering["status"],
            "status": item["status"],
            "remaining_blockers": item["detail"],
        })
    for name, assessment in areas.items():
        rows.append({
            "input_format": "text_pdf",
            "study_type": name,
            "ingestion_status": "IMPLEMENTED_TEXT_LAYER",
            "extraction_coverage": "TEXT_LAYER",
            "identity_status": assessment.canonical.get("study_id"),
            "evidence_integrity": evidence["status"],
            "heading_coverage": headings["status"],
            "rendering_status": rendering["status"],
            "status": "PASS" if assessment.package_status == package_gate.VALID else "FAIL",
            "remaining_blockers": "",
        })
    rows.append({
        "input_format": "text_pdf",
        "study_type": "cross_study",
        "ingestion_status": "IMPLEMENTED_TEXT_LAYER",
        "extraction_coverage": "QUARANTINE",
        "identity_status": isolation["cross_study_status"],
        "evidence_integrity": evidence["status"],
        "heading_coverage": headings["status"],
        "rendering_status": "NOT_APPLICABLE",
        "status": "PASS" if isolation["cross_study_status"] == package_gate.INVALID else "FAIL",
        "remaining_blockers": "",
    })
    rows.append({
        "input_format": "stored_oncology_package",
        "study_type": "oncology",
        "ingestion_status": "NOT_REEXTRACTED",
        "extraction_coverage": "NOT_TESTED",
        "identity_status": "UNASSESSED",
        "evidence_integrity": "REVIEW_REQUIRED",
        "heading_coverage": "NOT_TESTED_ON_STORED_ROWS",
        "rendering_status": "NOT_TESTED",
        "status": "REVIEW_REQUIRED",
        "remaining_blockers": "The oncology CSR stays REVIEW_REQUIRED. Its PDF was not sent through extraction.",
    })
    rows.append({
        "input_format": "live_oidc",
        "study_type": "reviewer",
        "ingestion_status": "NOT_APPLICABLE",
        "extraction_coverage": "NOT_APPLICABLE",
        "identity_status": "UNASSESSED",
        "evidence_integrity": "NOT_APPLICABLE",
        "heading_coverage": "NOT_APPLICABLE",
        "rendering_status": "NOT_TESTED",
        "status": "BLOCKED",
        "remaining_blockers": "No OIDC provider or authorized reviewer is configured. Browser review was not run.",
    })
    return rows


def _write_json(name: str, payload: dict) -> None:
    (OUT / name).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_csv(rows: list[dict]) -> None:
    fieldnames = ["input_format", "study_type", "ingestion_status", "extraction_coverage", "identity_status", "evidence_integrity", "heading_coverage", "rendering_status", "status", "remaining_blockers"]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    (OUT / "compatibility_matrix.csv").write_text(buffer.getvalue(), encoding="utf-8")


def _recon(versions: dict, auth: dict) -> str:
    return "\n".join([
        "# Phase 19 reconnaissance",
        "",
        "Upload acceptance is `pdf_extractor_ui` file types pdf, png, jpg, jpeg, tif, tiff, bmp, and webp, then `pip_bridge.extract_pdf`.",
        "`extract_pdf` was not called. It is the Gemma extraction path.",
        "Study identity is `study_package_gate.assess_package`. Page classification is `page_surface`.",
        "Evidence normalization is `csr_post_extraction.normalize_evidence`. Heading contracts come from `csr_phase9_gate.reviewed_contract`.",
        "Retrieval is `csr_post_extraction.retrieve`. Drafting in this run is the deterministic draft, with model use off.",
        "Figure captions use `csr_figures.collect_figures`. Abbreviations use `abbreviation_engine` with `use_llm=False`.",
        "The production DOCX/PDF exporter is `csr_export.fill_template`, which uses Word COM. It was not called.",
        "Reviewer submission stays read-only. OIDC operational: " + str(auth.get("operational")) + ".",
        "Dependency versions: " + json.dumps(versions) + ".",
        "DOCX, XLSX, OCR, and a production password field are not on the upload path. No side parser was added to stand in for them.",
        "The UI help text says encrypted PDFs are supported. `assess_package` refuses an encrypted file before identity extraction.",
        "",
    ])


def _plan() -> str:
    return "\n".join([
        "# Phase 19 test plan",
        "",
        "Text PDFs are assessed through the study-package gate.",
        "Scanned and mixed pages are classified by the text layer. OCR is not run.",
        "DOCX and XLSX are expected to be refused by `ensure_pdf`.",
        "Encrypted files are expected to report a missing or wrong password.",
        "Cardiology, COPD, diabetes, and device packages are synthetic and must match only their own SAP.",
        "Heading checks require the intended Protocol, SAP, and TLF ids and reject a distractor and a foreign study.",
        "A missing deaths table must not become a zero-event statement.",
        "Prior suites write under `regression_outputs` when they honor `CSR_PHASE_OUTPUT_ROOT`.",
        "Phase 18's writer is not re-run because it rewrites Phase 18 reports. Its saved fixtures are re-read.",
        "`fill_template` and a browser review are planned as not tested in this environment.",
        "",
    ])


def _report(phase_status: str, local_failed: list, suites: list, differences: list, formats: list) -> str:
    lines = [
        "# Phase 19 compatibility",
        "",
        f"Phase status: {phase_status}.",
        "",
        "This is not a full pass and it is not regulatory approval. The oncology CSR remains REVIEW_REQUIRED.",
        "",
        f"Local check failures: {len(local_failed)}.",
        f"Protected artifact differences: {len(differences)}. The sqlite difference is the Phase 17 baseline versus the file after the synthetic STUDY-1 rows were removed. MED1-202201 remains. The expected hash was not updated.",
        "Browser tested: no.",
        "Live OIDC: BLOCKED.",
        "extract_pdf and fill_template: not called.",
        "Table identities for the stored oncology candidates: UNASSESSED.",
        "",
        "Input checks:",
    ]
    for item in formats:
        lines.append(f"- {item['format']}: {item['status']}, ingestion {item['ingestion_status']}, coverage {item['extraction_coverage']}.")
    lines.append("")
    lines.append("Suites:")
    for suite in suites:
        lines.append(
            f"- `{suite['command']}` status {suite['status']}, exit {suite['exit_code']}, "
            f"passed {suite['passed']}, failed {suite['failed']}, skipped {suite['skipped']}, {suite['duration_seconds']}s."
        )
    lines.extend([
        "",
        "DOCX, XLSX, OCR, production password entry, the Word exporter, and browser review remain unsupported or not tested.",
        "An absent footnotes field still becomes an empty list.",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        test_phase19_compatibility()
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
    print("PASS test_phase19_compatibility")
    print("1 passed, 0 failed, 1 total")
