"""Phase 36.4 coverage and review acceptance. Does not rewrite earlier phase outputs."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import tests_phase36_acceptance as p36

ROOT = p36.ROOT
OUT = ROOT / "oncology_phase36_4_acceptance"
REGRESSION = OUT / "regression_outputs"
PRODUCTION_DB = p36.PRODUCTION_DB
ISOLATED_DB = REGRESSION / "phase36_4_evidence_copy.sqlite"
PIP_BASELINE = "249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec"


def _bind() -> None:
    p36.OUT = OUT
    p36.RUNS = OUT / "synthetic_runs"
    p36.REGRESSION = REGRESSION
    p36.ISOLATED_DB = ISOLATED_DB


def test_phase36_4_acceptance():
    import csr_evidence_coverage as coverage
    import csr_export
    import csr_population_engine as population
    import csr_study_intelligence as intelligence
    import csr_template_inventory

    _bind()
    OUT.mkdir(parents=True, exist_ok=True)
    REGRESSION.mkdir(parents=True, exist_ok=True)
    pip_hash = p36._sha(ROOT / "pip_bridge.py")
    if pip_hash != PIP_BASELINE:
        raise AssertionError("extract_pdf baseline hash mismatch: " + pip_hash)
    protected = p36._protected()
    protected.extend([
        "oncology_phase36_acceptance/PHASE36_REPORT.md",
        "oncology_phase36_acceptance/PHASE36_1_REPAIR_REPORT.md",
        "oncology_phase36_2_acceptance/PHASE36_2_REPORT.md",
        "oncology_phase36_3_acceptance/PHASE36_3_REPORT.md",
    ])
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = {path: p36._sha(ROOT / path) for path in protected}
    before[str(template)] = p36._sha(template)
    before["pip_bridge.py"] = pip_hash
    if PRODUCTION_DB.exists():
        shutil.copyfile(PRODUCTION_DB, ISOLATED_DB)
    hierarchy = csr_template_inventory.read_template_inventory(str(template))
    specs = population.build_heading_specs(hierarchy)
    rows, gaps, eligibility_rows, audit_rows = [], [], [], []
    safeguards = []
    first_protocol = None
    for study in p36.STUDIES:
        paths = p36._sources(study)
        if first_protocol is None:
            first_protocol = paths[0]
        loads = [intelligence.load_source(str(path), source_id=f"{study['study_id']}-{index + 1}") for index, path in enumerate(paths)]
        discovered = intelligence.discover_attributes(loads, expected_study_id=study["study_id"])
        attributes = discovered.get("attributes") or {}
        sources = [{"study_id": study["study_id"], "document_name": load.public()["file_name"], "sha256": load.sha256} for load in loads]
        evidence = p36._evidence(study)
        planned = population.insertion_plan(specs, evidence, study_id=study["study_id"])
        conflicts = []
        planned_n = attributes.get("planned_n") or {}
        if planned_n.get("status") == "CONFLICT":
            headings = [
                str(spec.get("heading_number"))
                for spec in specs
                if "sample size" in (spec.get("heading_title") or "").casefold()
            ]
            conflicts.append({
                "rule": "PLANNED_N_CONFLICT",
                "heading_numbers": headings,
                "values": [item.get("value") for item in planned_n.get("provenance") or []],
                "resolved": False,
            })
        covered = coverage.coverage_for_study(
            study_id=study["study_id"], sections=specs, evidence_rows=evidence,
            drafts=[{"heading_number": item.get("heading_number"), "text": item.get("text")} for item in planned],
            sources=sources, unresolved_conflicts=conflicts,
        )
        rows.extend(covered)
        gaps.extend(coverage.source_gaps(covered))
        for item in covered:
            decision = coverage.eligibility(item, authenticated=False)
            decision["study_id"] = study["study_id"]
            eligibility_rows.append(decision)
        safeguards.append({
            "study_id": study["study_id"],
            "sponsor_status": (attributes.get("sponsor") or {}).get("status"),
            "sponsor_value": (attributes.get("sponsor") or {}).get("value") or "",
            "planned_n_status": planned_n.get("status"),
            "planned_n_values": [item.get("value") for item in planned_n.get("provenance") or []],
            "planned_n_selected": False,
        })
    summary = coverage.summarize_coverage(rows)
    blocked = coverage.oidc_readiness()
    reprocess = {
        "cross_study_rejected": coverage.associate_source(
            [{"study_id": "SYN-P36-CARD-1001", "document_name": "protocol.pdf", "document_version": "1", "sha256": "a"}],
            {"study_id": "SYN-OTHER-9999", "document_name": "foreign.pdf", "document_version": "1", "sha256": "b"},
            study_id="SYN-P36-CARD-1001",
        )["reason"],
        "version_preserved": coverage.associate_source(
            [{"study_id": "SYN-P36-CARD-1001", "document_name": "protocol.pdf", "document_version": "1", "sha256": "a"}],
            {"study_id": "SYN-P36-CARD-1001", "document_name": "protocol.pdf", "document_version": "2", "sha256": "c"},
            study_id="SYN-P36-CARD-1001",
        )["reason"],
        "stale_on_change": coverage.reprocess_effect(
            {"event_id": "REV-000001", "candidate_hash": "old", "evidence_hash": "old"},
            new_candidate_hash="new", new_evidence_hash="old",
        ),
        "external_inference": False,
    }
    extraction = p36._extract_regression(first_protocol, p36.STUDIES[0]["study_id"], p36.STUDIES[0]["objective"])
    import csr_section_review as section_review
    card = next(row for row in rows if row["study_id"].endswith("1001") and row["heading_number"] == "8")
    item = section_review.build_queue_item(
        {"section_id": "8", "heading_number": "8", "heading_text": card.get("heading_text") or "OBJECTIVES",
         "population_status": "REVIEW_REQUIRED", "candidate_text": "Draft objective.",
         "selected_evidence_ids": card.get("evidence_ids") or [], "evidence_study_ids": ["SYN-P36-CARD-1001"]},
        study_id="SYN-P36-CARD-1001", package_id="SYN-P36-CARD-1001",
        evidence_text={"EV-SYN-P36-CARD-1001-OBJ": "Primary objective."},
    )
    ledger = section_review.new_ledger()
    blocked_decision = coverage.apply_review(
        ledger, item, "APPROVE_SECTION_SCOPE",
        reviewer={"kind": "authenticated", "claims": {}}, rationale="not configured",
        presented_candidate_hash=item["candidate_hash"], presented_evidence_hash=item["evidence_hash"],
        now="2026-10-20T06:40:00+0000",
    )
    fixture_decision = coverage.apply_review(
        ledger, item, "APPROVE_SECTION_SCOPE",
        reviewer={"kind": "synthetic_fixture", "reviewer_identity": "fixture:phase36-4"},
        rationale="fixture only", presented_candidate_hash=item["candidate_hash"],
        presented_evidence_hash=item["evidence_hash"], now="2026-10-20T06:40:00+0000",
    )
    audit_rows.extend([
        {"decision": "APPROVE_SECTION_SCOPE", "result": blocked_decision.get("reason"), "persisted": blocked_decision.get("persisted"), "reviewer_authenticated": False, "accepted_for_population": False},
        {"decision": fixture_decision.get("event", {}).get("action"), "result": "FIXTURE_RECORDED", "persisted": fixture_decision.get("persisted"), "reviewer_identity": "fixture:phase36-4", "reviewer_authenticated": False, "candidate_hash": item["candidate_hash"], "evidence_hash": item["evidence_hash"], "accepted_for_population": False, "approves_csr": False},
    ])
    suites = []
    stopped = False
    for script in (
        "tests_phase36_4_coverage.py", "tests_phase36_3_integrity.py", "tests_phase36_2_quality.py",
        "tests_phase36_1_repair.py", "tests_phase9_gate.py", "tests_phase10_table_integrity.py",
        "tests_phase11_provenance.py", "tests_phase12_provenance.py", "tests_phase13_identity_review.py",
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
    for index in range(17, 37):
        name = f"tests_phase{index}_acceptance.py" if index not in {18, 19, 20} else f"tests_phase{index}_compatibility.py"
        if index == 36:
            name = "tests_phase36_acceptance.py"
        suites.append({"command": f"python {name}", "status": "NOT_RUN", "reason": "Would rewrite historical phase artifacts."})
    suites.extend([
        {"command": "python tests_phase36_2_acceptance.py", "status": "NOT_RUN", "reason": "Would rewrite Phase 36.2 artifacts."},
        {"command": "python tests_phase36_3_acceptance.py", "status": "NOT_RUN", "reason": "Would rewrite Phase 36.3 artifacts."},
        {"command": "python tests_frontmatter.py", "status": "NOT_RUN", "reason": "pytest is not installed."},
        {"command": "browser review workspace", "status": "NOT_RUN", "reason": "Streamlit review page was not opened in a browser."},
        {"command": "production OIDC login", "status": "BLOCKED", "reason": blocked.get("blocker")},
        {"command": "qualified clinical review", "status": "NOT_RUN", "reason": "No qualified clinical reviewer was available."},
    ])
    after = {path: p36._sha(ROOT / path) for path in protected}
    after[str(template)] = p36._sha(template)
    after["pip_bridge.py"] = p36._sha(ROOT / "pip_bridge.py")
    differences = [{"path": path, "before": before[path], "after": after.get(path)} for path in before if before[path] != after.get(path)]
    checks = {
        "coverage_total": summary["total"] == 225,
        "populated_zero": summary["populated"] == 0 and all(not row["accepted_for_population"] for row in rows),
        "foreign_excluded": all("EV-P35-FOREIGN" not in (row.get("evidence_ids") or []) for row in rows),
        "oidc_blocked": blocked.get("end_to_end_oidc") == "BLOCKED",
        "extraction": extraction.get("status") == "PASS" and extraction.get("model") == "gemma4:31b",
        "protected": not differences and pip_hash == PIP_BASELINE,
        "reprocess_isolated": reprocess["cross_study_rejected"] == "STUDY_MISMATCH" and reprocess["stale_on_change"]["stale"] is True,
        "card_age_conflict": len([row for row in rows if row["study_id"].endswith("1001") and row["heading_number"] in {"9.1.1", "11.2", "11.4"} and row["coverage_stage"] == "INSUFFICIENT_OR_CONTRADICTORY"]) == 3,
        "onc_planned_n_unresolved": any(item["study_id"].endswith("3001") and item["planned_n_status"] == "CONFLICT" and item["planned_n_selected"] is False for item in safeguards) and any(row["study_id"].endswith("3001") and row["coverage_stage"] == "INSUFFICIENT_OR_CONTRADICTORY" and "sample size" in (row.get("heading_text") or "").casefold() for row in rows),
        "neuro_sponsor_empty": any(item["study_id"].endswith("2001") and item["sponsor_value"] == "" for item in safeguards),
    }
    phase_status = "PARTIAL"
    if not checks["extraction"] or not checks["protected"] or not checks["populated_zero"]:
        phase_status = "FAIL"
    p36._write_csv(OUT / "EVIDENCE_COVERAGE.csv", rows)
    p36._write_csv(OUT / "SOURCE_GAP_REPORT.csv", gaps)
    p36._write_csv(OUT / "REVIEW_ELIGIBILITY.csv", eligibility_rows)
    p36._write_csv(OUT / "REVIEW_DECISION_AUDIT.csv", audit_rows)
    (OUT / "REPROCESSING_VALIDATION.json").write_text(json.dumps(reprocess, indent=2), encoding="utf-8")
    (OUT / "SAFEGUARD_OBSERVATIONS.json").write_text(json.dumps(safeguards, indent=2), encoding="utf-8")
    (OUT / "EXTRACTION_REGRESSION_REPORT.json").write_text(json.dumps(extraction, indent=2), encoding="utf-8")
    (OUT / "OIDC_READINESS_REPORT.md").write_text(_oidc(blocked), encoding="utf-8")
    (OUT / "TEST_RESULTS.md").write_text("# Phase 36.4 test results\n\n" + "\n".join(
        f"- `{item.get('command')}` — {item.get('status')}" + (f", passed {item.get('passed')}, failed {item.get('failed')}" if item.get("passed") is not None else "")
        for item in suites
    ) + "\n", encoding="utf-8")
    (OUT / "artifact_integrity.json").write_text(json.dumps({
        "template_unchanged": before[str(template)] == after[str(template)],
        "pip_bridge_unchanged": before["pip_bridge.py"] == after["pip_bridge.py"],
        "protected_differences": differences,
        "production_database_unchanged": before.get("csr_evidence.sqlite") == after.get("csr_evidence.sqlite"),
    }, indent=2), encoding="utf-8")
    (OUT / "PHASE36_4_REPORT.md").write_text("\n".join([
        "# Phase 36.4 evidence coverage and controlled review",
        "",
        f"Phase status: **{phase_status}**.",
        "",
        "Software tests can pass while clinical review and production OIDC stay blocked. This run is not clinical validation or production readiness.",
        "",
        "| Layer | Status |",
        "|---|---|",
        "| Code tests | " + str(sum(item.get("passed") or 0 for item in suites)) + " passed, " + str(sum(item.get("failed") or 0 for item in suites)) + " failed |",
        "| End-to-end workflow | PARTIAL |",
        "| OIDC | BLOCKED |",
        "| Clinical review | NOT_VERIFIED |",
        "| Production security | BLOCKED |",
        "",
        f"Coverage rows: {summary['total']}. POPULATED: {summary['populated']}.",
        "",
        "Stage counts:",
        "",
        "```",
        json.dumps(summary["counts"], indent=2),
        "```",
        "",
        "Authenticated acceptance stays fail-closed. A fixture decision is recorded by the existing ledger only in tests and does not set `accepted_for_population`.",
        "",
        "The review page now calls `csr_evidence_coverage.render_workspace` when a coverage package is in session. That page was not opened in a browser during this run.",
        "",
        f"Extraction model gemma4:31b: {extraction.get('model_call')} / {extraction.get('status')}.",
        f"`pip_bridge.py` SHA-256 `{PIP_BASELINE}`.",
        "",
        "Checks:",
        "",
        *[f"- `{key}`: {value}" for key, value in checks.items()],
        "",
    ]), encoding="utf-8")
    assert all(checks.values())
    print(phase_status, "test_phase36_4_acceptance")


def _oidc(blocked: dict) -> str:
    settings = blocked.get("settings") or {}
    lines = [
        "# OIDC readiness",
        "",
        "End-to-end OIDC: **BLOCKED**." if blocked.get("end_to_end_oidc") == "BLOCKED" else "End-to-end OIDC: configured.",
        "",
        "Mechanism: Streamlit `st.login` / `st.user` with Authlib. Secret values are not included.",
        "",
        f"- Authlib installed: {blocked.get('authlib_installed')}",
        f"- Redirect URI state: {blocked.get('redirect_uri')}",
        f"- Required role: `{blocked.get('required_role')}`",
        f"- Issuer validation: {blocked.get('issuer_validation')}",
        f"- Audience validation: {blocked.get('audience_validation')}",
        f"- Token expiry: {blocked.get('token_expiry')}",
        "- Typed reviewer name: rejected",
        "- CSRF/state/nonce: provided by Streamlit OIDC when configured; not exercised",
        "- Logout: not exercised",
        "",
        "Setting presence:",
        "",
    ]
    lines.extend(f"- `{key}`: {value}" for key, value in settings.items())
    lines.extend(["", "Missing configuration blocks production decisions. Isolated claim-set tests in earlier phases do not make this deployment operational.", ""])
    return "\n".join(lines)


if __name__ == "__main__":
    test_phase36_4_acceptance()
    print("1 passed, 0 failed")
