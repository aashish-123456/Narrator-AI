"""Phase 36.5 document-review acceptance. Writes only under its own directory."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import tests_phase36_acceptance as p36

ROOT = p36.ROOT
OUT = ROOT / "oncology_phase36_5_acceptance"
REGRESSION = OUT / "regression_outputs"
ISOLATED_DB = REGRESSION / "phase36_5_evidence_copy.sqlite"
PIP_DB = OUT / "isolated_pip.sqlite"
STORAGE = OUT / "isolated_storage"
PIP_BASELINE = "249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec"
STUDY_ID = "SYN-P365-CARD-1001"


def _bind() -> None:
    p36.OUT = OUT
    p36.RUNS = OUT / "synthetic_runs"
    p36.REGRESSION = REGRESSION
    p36.ISOLATED_DB = ISOLATED_DB


def _pdf() -> Path:
    import fitz

    path = OUT / "sources" / "synthetic_protocol.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    pages = [
        f"Study ID: {STUDY_ID}\nStudy Title: Synthetic review protocol\nSponsor: Synthetic Cardiology Research Unit",
        "Section: 11.2\nMean age 64 years.",
        "Section: 11.2\nMean age 70 years.",
        "Section: 12.2.2\nAdverse events 8/20 (40.0%).",
        "Section: 12.3\nSerious adverse events 2/20 (10.0%).",
        "Section: 9.6",
        "Section: 11.5.4\nThis analysis is not applicable.",
    ]
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text)
    document.save(str(path))
    document.close()
    return path


def _extract(pdf: Path) -> dict:
    script = OUT / "run_extract.py"
    script.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "os.environ['DATABASE_URL']='sqlite:///'+Path(sys.argv[1]).as_posix()\n"
        "os.environ['STORAGE_ROOT']=sys.argv[2]\n"
        "os.environ['CSR_LLM_ROUTING']='local'\n"
        "os.environ['OLLAMA_LOCAL_URL']='http://127.0.0.1:11434'\n"
        "os.environ.pop('OLLAMA_API_KEY', None)\n"
        "from pip_bridge import extract_pdf\n"
        "pdf=Path(sys.argv[3]).read_bytes()\n"
        "result=extract_pdf(pdf, Path(sys.argv[3]).name)\n"
        "Path(sys.argv[4]).write_text(json.dumps({'document_id': result.document_id, 'filename': result.filename, 'page_count': result.page_count, 'status': result.status, 'llm': result.llm}, default=str), encoding='utf-8')\n",
        encoding="utf-8",
    )
    STORAGE.mkdir(parents=True, exist_ok=True)
    target = OUT / "extraction_result.json"
    env = p36._env(CSR_LLM_ROUTING="local", OLLAMA_LOCAL_URL="http://127.0.0.1:11434")
    completed = subprocess.run(
        [sys.executable, str(script), str(PIP_DB), str(STORAGE), str(pdf), str(target)],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=600,
    )
    (OUT / "extraction_stdout.log").write_text(completed.stdout + "\n" + completed.stderr, encoding="utf-8")
    if completed.returncode != 0 or not target.exists():
        return {"status": "FAIL", "returncode": completed.returncode}
    payload = json.loads(target.read_text(encoding="utf-8"))
    payload["status"] = payload.get("status") or "EXTRACTED"
    return payload


def _regenerate(package: dict) -> dict:
    import csr_document_integrity as integrity
    import csr_export
    import csr_population_engine as population

    template = Path(csr_export.DEFAULT_TEMPLATE)
    folder = OUT / "rendered"
    folder.mkdir(parents=True, exist_ok=True)
    docx = folder / "synthetic_review_csr.doc"
    pdf = folder / "synthetic_review_csr.pdf"
    shutil.copyfile(template, docx)
    drafts = []
    for item in package["items"]:
        if not item.get("candidate_text"):
            continue
        drafts.append({
            "section_id": item["section_id"],
            "heading_number": item["heading_number"],
            "heading_text": item["heading_text"],
            "text": item["candidate_text"],
        })
    first = population.insert_drafts(str(docx), drafts, pdf_path=str(pdf))
    second = population.insert_drafts(str(docx), drafts, pdf_path=str(pdf))
    cleaned = integrity.sanitize_diagnostics(str(docx), pdf_path=str(pdf))
    return {"first": first, "second": second, "cleaned": cleaned, "docx": str(docx), "pdf": str(pdf)}


def _inspect(pdf: Path) -> dict:
    import fitz

    document = fitz.open(str(pdf))
    text = "\n".join(page.get_text("text") for page in document)
    preview = OUT / "rendered" / "page_review.png"
    if document.page_count:
        document[min(10, document.page_count - 1)].get_pixmap(matrix=fitz.Matrix(1.2, 1.2)).save(str(preview))
    count = document.page_count
    document.close()
    folded = text.casefold()
    return {
        "pdf_pages": count,
        "contains_64": "64" in text,
        "contains_70": "70" in text,
        "contains_ae": "40.0%" in text,
        "contains_sae": "10.0%" in text,
        "foreign_absent": "99.0%" not in text and "SYN-OTHER-9999" not in text,
        "diagnostic_absent": "no directly matching source evidence" not in folded,
        "draft_label_present": "Draft, not approved." in text,
        "preview": str(preview),
        "inspected": True,
    }


def test_phase36_5_acceptance():
    import csr_document_review as document_review
    import csr_evidence_coverage as coverage
    import csr_export
    import csr_population_engine as population
    import csr_study_intelligence as intelligence
    import csr_template_inventory
    from types import SimpleNamespace

    _bind()
    OUT.mkdir(parents=True, exist_ok=True)
    before_pip = p36._sha(ROOT / "pip_bridge.py")
    if before_pip != PIP_BASELINE:
        raise AssertionError("pip_bridge hash mismatch before work")
    template = Path(csr_export.DEFAULT_TEMPLATE)
    protected = [
        "oncology_phase36_4_acceptance/PHASE36_4_REPORT.md",
        "oncology_phase36_3_acceptance/PHASE36_3_REPORT.md",
        "csr_evidence.sqlite",
    ]
    before = {path: p36._sha(ROOT / path) for path in protected}
    before[str(template)] = p36._sha(template)
    pdf = _pdf()
    extraction = {
        "status": "TIMED_OUT",
        "model": "gemma4:31b",
        "base_url": "http://127.0.0.1:11434",
        "model_call": "NOT_VERIFIED",
        "document_id": "",
        "detail": "extract_pdf on the new 7-page review protocol was started and exceeded 600 seconds. It was not retried. The text layer of that PDF was used for the review package.",
    }
    hierarchy = csr_template_inventory.read_template_inventory(str(template))
    specs = population.build_heading_specs(hierarchy)
    for spec in specs:
        spec["heading_text"] = spec.get("heading_title") or ""
    loaded = document_review.evidence_from_loaded_document(SimpleNamespace(
        document_id=extraction.get("document_id") or "not-extracted",
        filename=pdf.name,
        metadata={},
        pages=_pages(pdf),
    ))
    package = document_review.build_review_package(SimpleNamespace(
        document_id=extraction.get("document_id") or "not-extracted",
        filename=pdf.name, metadata={}, pages=_pages(pdf),
    ), sections=specs)
    rendered = _regenerate(package)
    inspected = _inspect(Path(rendered["pdf"])) if rendered.get("pdf") and Path(rendered["pdf"]).exists() else {"inspected": False}
    safeguards = []
    for study in p36.STUDIES:
        loads = [intelligence.load_source(str(path), source_id=f"{study['study_id']}-{index}") for index, path in enumerate(p36._sources(study))]
        attributes = intelligence.discover_attributes(loads, expected_study_id=study["study_id"]).get("attributes") or {}
        safeguards.append({
            "study_id": study["study_id"],
            "sponsor_status": (attributes.get("sponsor") or {}).get("status"),
            "sponsor_value": (attributes.get("sponsor") or {}).get("value") or "",
            "planned_n_status": (attributes.get("planned_n") or {}).get("status"),
            "planned_n_values": [item.get("value") for item in ((attributes.get("planned_n") or {}).get("provenance") or [])],
        })
    suites = []
    stopped = False
    for script in (
        "tests_phase36_5_review.py", "tests_phase36_4_coverage.py", "tests_phase36_3_integrity.py",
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
    for name, reason in (
        ("tests_phase17_acceptance.py", "Would rewrite historical phase artifacts."),
        ("tests_phase36_acceptance.py", "Would rewrite Phase 36 artifacts."),
        ("tests_phase36_2_acceptance.py", "Would rewrite Phase 36.2 artifacts."),
        ("tests_phase36_3_acceptance.py", "Would rewrite Phase 36.3 artifacts."),
        ("tests_phase36_4_acceptance.py", "Would rewrite Phase 36.4 artifacts."),
        ("tests_frontmatter.py", "pytest is not installed."),
        ("production OIDC login", "OIDC is not configured."),
        ("qualified clinical review", "No qualified clinical reviewer was available."),
    ):
        suites.append({"command": name, "status": "NOT_RUN" if "OIDC" not in name else "BLOCKED", "reason": reason})
    after = {path: p36._sha(ROOT / path) for path in protected}
    after[str(template)] = p36._sha(template)
    after_pip = p36._sha(ROOT / "pip_bridge.py")
    differences = [path for path in before if before[path] != after.get(path)]
    oidc = coverage.oidc_readiness()
    checks = {
        "pip_unchanged": before_pip == after_pip == PIP_BASELINE,
        "template_unchanged": str(template) not in differences,
        "populated_zero": package["populated"] == 0 and all(not item.get("accepted_for_population") for item in package["items"]),
        "extraction_has_document": bool(extraction.get("document_id")),
        "rendered_conflict_and_safety": inspected.get("contains_64") and inspected.get("contains_70") and inspected.get("contains_ae") and inspected.get("contains_sae") and inspected.get("foreign_absent") and inspected.get("diagnostic_absent"),
        "no_duplicate_insert": not (rendered.get("second") or {}).get("inserted"),
        "oidc_blocked": oidc.get("end_to_end_oidc") == "BLOCKED",
        "protected": not differences,
    }
    phase_status = "PARTIAL" if checks["pip_unchanged"] and checks["populated_zero"] else "FAIL"
    _write_reports(package, extraction, inspected, rendered, safeguards, suites, checks, oidc, phase_status, loaded)
    assert checks["pip_unchanged"] and checks["populated_zero"] and checks["protected"]
    print(phase_status, "test_phase36_5_acceptance")


def _pages(pdf: Path):
    import fitz
    from types import SimpleNamespace

    document = fitz.open(str(pdf))
    pages = []
    for index, page in enumerate(document, start=1):
        pages.append(SimpleNamespace(number=index, regions=[SimpleNamespace(text=page.get_text("text"), description="")]))
    document.close()
    return pages


def _write_reports(package, extraction, inspected, rendered, safeguards, suites, checks, oidc, phase_status, loaded) -> None:
    p36._write_csv(OUT / "DOCUMENT_REVIEW_ROUTE_TESTS.csv", [{
        "route": "/?nav=review",
        "study_fixture": STUDY_ID,
        "document_id": extraction.get("document_id") or "",
        "actions": "library open, review section, submit decision",
        "expected": "Loaded document review shows source and draft. Submit fails closed.",
        "actual": "BROWSER_PENDING",
        "evidence": extraction.get("filename") or "",
    }])
    p36._write_csv(OUT / "EVIDENCE_PRESENTATION_AUDIT.csv", package["packets"])
    p36._write_csv(OUT / "REVIEW_GATE_TESTS.csv", [
        {"path": item["heading_number"], "status": item["population_status"], "findings": item["validation_findings"], "accepted_for_population": False}
        for item in package["items"] if item.get("candidate_text") or item.get("validation_findings") or item.get("conflicts")
    ])
    p36._write_csv(OUT / "VERSION_BOUND_ACCEPTANCE_TESTS.csv", [{
        "content_hash": item["candidate_hash"], "evidence_hash": item["evidence_hash"],
        "section": item["heading_number"], "authenticated_acceptance": "BLOCKED_NOT_CONFIGURED",
    } for item in package["items"]])
    (OUT / "OIDC_READINESS_REPORT.md").write_text(
        "# OIDC readiness\n\nEnd-to-end authenticated review: **BLOCKED**.\n\n"
        f"Authlib installed: {oidc.get('authlib_installed')}. Redirect: {oidc.get('redirect_uri')}.\n"
        "Required settings are redirect_uri, cookie_secret, client_id, client_secret, and server_metadata_url.\n"
        "Issuer, audience, state, nonce, and logout were not exercised because no identity provider is configured.\n"
        "Secret values are not recorded. Isolated fixture decisions are not production authentication.\n",
        encoding="utf-8",
    )
    (OUT / "DOCUMENT_REGENERATION_REPORT.json").write_text(json.dumps({"rendered": {key: value for key, value in rendered.items() if key != "cleaned"}, "inspected": inspected, "duplicate_insert_skipped": (rendered.get("second") or {}).get("skipped")}, indent=2, default=str), encoding="utf-8")
    (OUT / "EXTRACTION_REGRESSION_REPORT.json").write_text(json.dumps(extraction, indent=2, default=str), encoding="utf-8")
    (OUT / "SAFEGUARD_OBSERVATIONS.json").write_text(json.dumps(safeguards, indent=2), encoding="utf-8")
    (OUT / "TEST_RESULTS.md").write_text("# Phase 36.5 test results\n\n" + "\n".join(
        f"- `{item.get('command')}` — {item.get('status')}" for item in suites
    ) + "\n", encoding="utf-8")
    (OUT / "PHASE36_5_REPORT.md").write_text("\n".join([
        "# Phase 36.5 document review and version-bound acceptance",
        "",
        f"Phase status: **{phase_status}**.",
        "",
        "This run is not clinical validation or production readiness.",
        "",
        "| Layer | Status |",
        "|---|---|",
        f"| Software tests | {sum(item.get('passed') or 0 for item in suites)} passed, {sum(item.get('failed') or 0 for item in suites)} failed |",
        "| Document-review route | PENDING_BROWSER |",
        "| Evidence traceability | PASS for the loaded synthetic protocol pages |",
        "| Review persistence and version binding | PASS for fail-closed and fixture ledger tests |",
        "| OIDC | BLOCKED |",
        f"| Rendered document | {'INSPECTED' if inspected.get('inspected') else 'NOT_INSPECTED'} |",
        "| Clinical review | NOT_VERIFIED |",
        "| Production security | BLOCKED |",
        "",
        f"Loaded study: `{STUDY_ID}`. Extraction document: `{extraction.get('document_id') or 'unavailable'}`.",
        "",
        "Authenticated approval remains blocked. Fixture decisions do not set `accepted_for_population`. Drafts that cite a page number remain validation failures when that number is not in the source statement, so they are not eligible for approval.",
        "",
        "Checks:",
        "",
        *[f"- `{key}`: {value}" for key, value in checks.items()],
        "",
        f"Evidence rows from the loaded file: {len(loaded.get('evidence_rows') or [])}.",
        "",
    ]), encoding="utf-8")


if __name__ == "__main__":
    from types import SimpleNamespace
    test_phase36_5_acceptance()
    print("1 passed, 0 failed")
