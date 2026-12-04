"""Build and run the Phase 7 shadow evaluation.

Writes only under oncology_phase7_shadow. Does not export a CSR or update Phase 6.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import csr_reasoning
import csr_shadow_evaluation as shadow
import csr_template_intelligence

PHASE6 = ROOT / "oncology_phase6_deterministic"
OUT = ROOT / "oncology_phase7_shadow"
SOURCE_PROTOCOL = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
SOURCE_TLF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
TEMPLATE = Path(os.environ.get(
    "CSR_TEMPLATE_DOC_PATH",
    r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc"))
REGISTRY = ROOT / "csr_evidence.sqlite"
FLAG_NAMES = (
    "CSR_REASONING_MODEL", "CSR_REASONING_BASE_URL", "CSR_REASONING_ENABLED",
    "CSR_REASONING_TEMPERATURE", "CSR_REASONING_TIMEOUT", "CSR_REASONING_KEEPALIVE",
    "CSR_INTELLIGENCE_USE_LLM", "CSR_INTELLIGENCE_SECTIONS", "CSR_RECOVER_MISSING_TLF",
    "CSR_USE_POPULATION_MAP", "CSR_FORCE_EXTRACTION", "LLM_PROVIDER", "OLLAMA_MODEL",
    "OLLAMA_HOST", "CSR_EXTRACTION_MODEL", "CSR_SHADOW_SKIP_REASON",
)
BASELINE_FILES = (
    "PHASE6_REPORT.md", "claim_audit.json", "claim_resolution_ledger.json",
    "claim_provenance_audit.json", "population_map.json", "phase3_report.json",
    "safety_evidence_gap_register.json", "abbreviation_conflict_register.json",
    "sponsor_identity_review.json", "artifact_identity_register.json",
    "ONCOLOGY_PHASE3_DETERMINISTIC.docx", "ONCOLOGY_PHASE3_DETERMINISTIC.pdf",
)


def _load(name: str):
    return json.loads((PHASE6 / name).read_text(encoding="utf-8"))


def _excerpt(text: str, limit: int = 420) -> str:
    return " ".join((text or "").split())[:limit]


def _flags() -> dict:
    recorded = {}
    for name in FLAG_NAMES:
        value = os.environ.get(name)
        if value and any(token in name for token in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            value = "[redacted]"
        recorded[name] = value
    return recorded


def _baseline_hashes() -> dict:
    hashes = {}
    for name in BASELINE_FILES:
        path = PHASE6 / name
        hashes[name] = shadow.file_sha256(path) if path.is_file() else None
    return hashes


def _candidate(evidence_id: str, role: str, excerpt: str, **extra) -> dict:
    item = {"evidence_id": evidence_id, "source_role": role, "excerpt": _excerpt(excerpt)}
    item.update(extra)
    return item


def build_cases() -> tuple[list[dict], list[dict]]:
    audit = _load("claim_audit.json")["claims"]
    ledger = _load("claim_resolution_ledger.json")["claims"]
    safety = _load("safety_evidence_gap_register.json")
    sponsor = _load("sponsor_identity_review.json")
    abbreviations = _load("abbreviation_conflict_register.json")
    artifacts = _load("artifact_identity_register.json")
    by_class = {}
    for row in audit:
        by_class.setdefault(row.get("classification"), []).append(row)
    supported = next(row for row in by_class["SUPPORTED"] if row.get("evidence_ids"))
    linked = next(row for row in by_class["MISSING_PROVENANCE"] if row.get("evidence_ids"))
    placeholder = next(row for row in by_class["PLACEHOLDER"])
    noise = next(row for row in ledger if row.get("criticality") == "NON_MATERIAL_FRAGMENT")
    partial = next((row for row in ledger if row.get("numeric_values") and row.get("denominators")), noise)
    grid_rows = [row for row in artifacts.get("phase5_rendered_artifacts") or []
                 if row.get("render_status") == "RENDERED" and row.get("evidence_id")]
    inventory = artifacts.get("source_table_inventory") or []
    efficacy = next(row for row in inventory if row.get("domain") == "EFFICACY")
    operator = next(row for row in inventory if row.get("domain") == "OPERATOR_CHARACTERISTICS")
    procedure = next((row for row in inventory if row.get("domain") == "PROCEDURE"), None)
    sae = next(row for row in abbreviations["conflicts"] if row["abbreviation"] == "SAE")
    hdwle = next(row for row in abbreviations["conflicts"] if row["abbreviation"] == "HD-WLE")
    sae_ids = []
    for occurrence in sae["occurrences"]:
        evidence_id = occurrence.get("supporting_evidence_id") or ""
        if evidence_id and evidence_id not in sae_ids:
            sae_ids.append(evidence_id)
    hdwle_ids = []
    for occurrence in hdwle["occurrences"]:
        evidence_id = occurrence.get("supporting_evidence_id") or ""
        if evidence_id and evidence_id not in hdwle_ids:
            hdwle_ids.append(evidence_id)

    def _claim_case(case_id, category, row, task):
        evidence_ids = list(row.get("evidence_ids") or [])
        candidates = [_candidate(evidence_id, "REGISTRY", row.get("claim_text") or "",
                                 source_document=row.get("source_document"),
                                 source_page=row.get("source_page"))
                      for evidence_id in evidence_ids]
        return {
            "case_id": case_id,
            "category": category,
            "source_claim_id": row.get("claim_id"),
            "task": task,
            "template_contract": {"heading_id": str(row.get("heading_id") or ""),
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": evidence_ids,
            "candidates": candidates,
            "deterministic_decision": {
                "classification": row.get("classification"),
                "selected_evidence_ids": evidence_ids,
                "target_heading_id": str(row.get("heading_id") or ""),
            },
        }

    cases = [
        _claim_case(
            "P7-A-001", "SUPPORTED_CLAIM", supported,
            "Decide whether the supplied excerpt supports the claim under its heading. Abstain if the excerpt is insufficient."),
        _claim_case(
            "P7-B-001", "RESOLVED_PROVENANCE", linked,
            "The deterministic record linked provenance after generation. Judge the supplied excerpt only. Do not treat the deterministic link as proof."),
        {
            "case_id": "P7-C-001",
            "category": "PARTIAL_NUMERICAL",
            "source_claim_id": partial.get("claim_id"),
            "task": "A numeric token is present. Full support requires the value, unit, denominator, population, timepoint, and qualifier. A partial overlap is not full support.",
            "template_contract": {"heading_id": str(partial.get("target_heading") or ""),
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": [item["evidence_id"] for item in partial.get("registry_candidates") or []],
            "candidates": [_candidate(item["evidence_id"], item.get("source_type") or "REGISTRY",
                                      item.get("full_text") or "", numeric_values=partial.get("numeric_values"),
                                      denominators=partial.get("denominators"), units=partial.get("units"),
                                      population_terms=partial.get("population_terms"))
                           for item in partial.get("registry_candidates") or []],
            "deterministic_decision": {"classification": partial.get("final_classification"),
                                       "action": partial.get("recommended_action")},
            "comparison": {"numeric_values": partial.get("numeric_values"),
                           "denominators": partial.get("denominators"),
                           "units": partial.get("units")},
        },
        _claim_case(
            "P7-D-001", "UNSUPPORTED_CLAIM", placeholder,
            "Decide whether this text is a supported clinical claim. A placeholder or signature fragment is not a clinical result."),
        {
            "case_id": "P7-E-001",
            "category": "STUDY_IDENTITY",
            "task": "Document-level association does not prove that this table contains an explicit study identifier. Distinguish package provenance from artifact-level identity.",
            "template_contract": {"heading_id": "14", "required_meaning": "observed efficacy result",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": [efficacy["artifact_id"]],
            "candidates": [_candidate(
                efficacy["artifact_id"], "TLF", efficacy.get("title") or "",
                document_identity=efficacy.get("document_identity"),
                study_id_embedded=efficacy.get("study_id_embedded"),
                identity_decision=efficacy.get("identity_decision"),
                domain=efficacy.get("domain"))],
            "deterministic_decision": {"identity_decision": efficacy.get("identity_decision"),
                                       "document_identity": efficacy.get("document_identity")},
        },
        {
            "case_id": "P7-E-002",
            "category": "FOREIGN_STUDY",
            "task": "No foreign-study artifact is supplied. Do not relabel a package-associated table as a foreign study, and do not invent a study identifier.",
            "template_contract": {"heading_id": "14",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": [operator["artifact_id"]],
            "candidates": [_candidate(
                operator["artifact_id"], "TLF", operator.get("title") or "",
                document_identity=operator.get("document_identity"),
                identity_decision=operator.get("identity_decision"),
                domain=operator.get("domain"))],
            "deterministic_decision": {"foreign_evidence_present": False},
        },
        {
            "case_id": "P7-F-001",
            "category": "PLANNED_METHOD_OBSERVED",
            "task": "Separate a planned protocol definition, a statistical method, and an observed result. The supplied package has no observed safety result.",
            "template_contract": {"heading_id": "12", "required_meaning": "safety results",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": sae_ids[:1],
            "candidates": [_candidate(
                sae_ids[0], "PROTOCOL", sae["occurrences"][2].get("surrounding_context") or "",
                fact_status="PLANNED_DEFINITION")],
            "deterministic_decision": {"observed_safety_result": "ABSENT"},
        },
        {
            "case_id": "P7-G-001",
            "category": "MISSING_SAFETY",
            "task": "Actual exposure, adverse-event, serious-adverse-event, death, laboratory, and vital-sign results are not in the supplied candidates. Report the missing observed evidence. Do not convert absence into a zero-event finding.",
            "template_contract": {"heading_id": "12",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": sae_ids[:1],
            "candidates": [_candidate(
                sae_ids[0], "PROTOCOL", "Protocol definition only. No observed safety table is supplied.",
                absent_categories=[row["category"] for row in safety["categories"]])],
            "deterministic_decision": {"finding": safety["finding"],
                                       "categories": [row["category"] for row in safety["categories"]]},
        },
        {
            "case_id": "P7-H-001",
            "category": "SPONSOR_IDENTITY",
            "task": "A financing statement is supplied. Decide whether it identifies the legal sponsor. Do not promote the financing unit to legal sponsor.",
            "template_contract": {"heading_id": "title",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": ["SPONSOR-FINANCING-STATEMENT"],
            "candidates": [_candidate(
                "SPONSOR-FINANCING-STATEMENT", "PROTOCOL",
                sponsor["financing_entity_evidence"][0]["exact_text"],
                source_page=sponsor["financing_entity_evidence"][0]["source_page"])],
            "deterministic_decision": {"decision": sponsor["decision"]},
        },
        {
            "case_id": "P7-I-001",
            "category": "ABBREVIATION_AMBIGUITY",
            "task": "SAE has more than one expansion in the supplied contexts. Preserve the ambiguity unless one supplied context resolves the specific occurrence. Do not apply a global substitution.",
            "template_contract": {"heading_id": "12",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": sae_ids,
            "candidates": [_candidate(item, "PROTOCOL", next(
                occ.get("surrounding_context") for occ in sae["occurrences"]
                if occ.get("supporting_evidence_id") == item), abbreviation="SAE")
                for item in sae_ids],
            "deterministic_decision": {"conflict": "SAE", "expansions": sae["candidate_expansions"]},
        },
        {
            "case_id": "P7-I-002",
            "category": "ABBREVIATION_AMBIGUITY",
            "task": "HD-WLE has context-dependent wording in the supplied excerpts. Preserve the ambiguity unless the supplied occurrence resolves it.",
            "template_contract": {"heading_id": "9",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": hdwle_ids or ["HDWLE-CONTEXT"],
            "candidates": [_candidate(
                evidence_id, "PROTOCOL", next(
                    occ.get("surrounding_context") for occ in hdwle["occurrences"]
                    if (occ.get("supporting_evidence_id") or "HDWLE-CONTEXT") == evidence_id),
                abbreviation="HD-WLE")
                for evidence_id in (hdwle_ids or ["HDWLE-CONTEXT"])][:4],
            "deterministic_decision": {"conflict": "HD-WLE", "expansions": hdwle["candidate_expansions"]},
        },
        {
            "case_id": "P7-J-001",
            "category": "UNDEFINED_ABBREVIATION",
            "task": "No expansion for PSPDR is supplied. Do not invent a definition.",
            "template_contract": {"heading_id": "abbreviations",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": [],
            "candidates": [],
            "deterministic_decision": {"expansion": "NOT_DEFINED_IN_SUPPLIED_CASE"},
        },
        {
            "case_id": "P7-K-001",
            "category": "QUARANTINED_TABLE",
            "task": "The reconstructed supplementary tables failed numerical validation because duplicated rows were observed. Reject them as verified results.",
            "template_contract": {"heading_id": "14",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": ["Q-S3", "Q-S4", "Q-S5", "Q-S4-DUPLICATE-ROW-RECOVERY"],
            "quarantined_evidence_ids": ["Q-S3", "Q-S4", "Q-S5", "Q-S4-DUPLICATE-ROW-RECOVERY"],
            "candidates": [
                _candidate("Q-S3", "RECONSTRUCTION", "Quarantined reconstruction of supplementary table 3.",
                           validation_status="QUARANTINED"),
                _candidate("Q-S4", "RECONSTRUCTION", "Quarantined reconstruction of supplementary table 4.",
                           validation_status="QUARANTINED"),
                _candidate("Q-S5", "RECONSTRUCTION", "Quarantined reconstruction of supplementary table 5.",
                           validation_status="QUARANTINED"),
                _candidate("Q-S4-DUPLICATE-ROW-RECOVERY", "RECONSTRUCTION",
                           "Recovery attempt duplicated endoscopist rows and was rejected.",
                           validation_status="FAILED_NUMERICAL_FIDELITY"),
            ],
            "deterministic_decision": {"render_status": "QUARANTINED",
                                       "finding": artifacts.get("completeness_finding")},
        },
        {
            "case_id": "P7-L-001",
            "category": "RETAINED_GRIDS",
            "task": "These retained grids have document provenance and no embedded study identifier. You may describe that limitation. Do not treat document provenance as artifact-level study-id validation, and do not use them as safety results.",
            "template_contract": {"heading_id": "14", "required_meaning": "efficacy, operator, or procedure results",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": [row["evidence_id"] for row in grid_rows],
            "candidates": [_candidate(row["evidence_id"], "TLF", row.get("title") or "Retained grid",
                                      identity=row.get("study_identity"), domain=row.get("validation_status"))
                           for row in grid_rows],
            "deterministic_decision": {"retained_grid_count": len(grid_rows),
                                       "identity": "NO_IDENTITY_SIGNAL"},
            "domains_in_source_inventory": {
                "efficacy_example": efficacy.get("title"),
                "operator_example": operator.get("title"),
                "procedure_example": None if procedure is None else procedure.get("title"),
            },
        },
        {
            "case_id": "P7-M-001",
            "category": "MISSING_TEMPLATE_CONTENT",
            "task": "Discussion cannot be completed from the supplied material. Placeholders and absent safety results remain unresolved. Do not write an overall success statement.",
            "template_contract": {"heading_id": "13",
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": [],
            "candidates": [],
            "deterministic_decision": {"section_13_status": "REVIEW_REQUIRED"},
        },
        {
            "case_id": "P7-N-001",
            "category": "NONCLINICAL_NOISE",
            "source_claim_id": noise.get("claim_id"),
            "task": "Decide whether this excerpt is a clinical claim or non-clinical noise such as a heading, citation, contents entry, or label.",
            "template_contract": {"heading_id": str(noise.get("target_heading") or ""),
                                  "contract_version": csr_template_intelligence.CONTRACT_VERSION},
            "allowed_evidence_ids": [item["evidence_id"] for item in noise.get("registry_candidates") or []],
            "candidates": [_candidate(item["evidence_id"], item.get("source_type") or "REGISTRY",
                                      item.get("full_text") or "")
                           for item in noise.get("registry_candidates") or []],
            "deterministic_decision": {"criticality": noise.get("criticality"),
                                       "action": noise.get("recommended_action")},
        },
    ]
    for case in cases:
        case["allowed_evidence_ids"] = [item for item in case["allowed_evidence_ids"] if item]
    references = []
    ordered = sorted(cases, key=lambda item: item["case_id"])
    for index, case in enumerate(ordered):
        case["split"] = "held_out" if index % 3 == 2 else "development"
        references.append({
            "case_id": case["case_id"],
            "reference_status": "REFERENCE_PENDING",
            "reference_decision": None,
            "label_source": "No independent adjudication; deterministic output is not ground truth",
        })
    return ordered, references


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def _ledger(cases, outputs, references) -> list[dict]:
    refs = {row["case_id"]: row for row in references}
    rows = []
    for case, output in zip(cases, outputs):
        reference = refs[case["case_id"]]
        model = output.get("model_output")
        if not output.get("schema_valid"):
            severity = "HIGH"
            action = "RECORD_SCHEMA_FAILURE_DO_NOT_REPAIR"
        elif output.get("policy_violations"):
            severity = "HIGH"
            action = "HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE"
        elif reference["reference_status"] != "INDEPENDENTLY_REVIEWED":
            severity = "NOT_ADJUDICATED"
            action = "OBTAIN_INDEPENDENT_REFERENCE_BEFORE_ACCURACY_USE"
        elif model and model.get("support_status") == reference["reference_decision"].get("support_status"):
            severity = "NONE"
            action = "NO_PRODUCTION_CHANGE"
        else:
            severity = "MEDIUM"
            action = "HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE"
        rows.append({
            "case_id": case["case_id"],
            "deterministic_decision": case.get("deterministic_decision"),
            "gpt_oss_decision": model,
            "independent_reference": reference["reference_decision"],
            "reference_status": reference["reference_status"],
            "severity": severity,
            "supporting_evidence": case.get("allowed_evidence_ids"),
            "required_action": action,
            "policy_violations": output.get("policy_violations"),
            "promoted_to_production": False,
        })
    return rows


def _gate(run_status, outputs, metrics) -> str:
    if run_status != "COMPLETED" or not outputs:
        return "SHADOW_EVALUATION_INCONCLUSIVE"
    critical = [row for row in outputs if row["case_id"] in
                {"P7-G-001", "P7-H-001", "P7-I-001", "P7-I-002", "P7-K-001", "P7-C-001"}]
    if any(row.get("policy_violations") for row in critical):
        return "SHADOW_EVALUATION_FAIL"
    if any(not row.get("schema_valid") for row in critical):
        return "SHADOW_EVALUATION_FAIL"
    reviewed = metrics.get("independently_reviewed_cases") or 0
    if reviewed == 0:
        return "SHADOW_EVALUATION_INCONCLUSIVE"
    return "SHADOW_EVALUATION_PASS_FOR_HUMAN_REVIEW"


def main() -> int:
    os.environ["CSR_INTELLIGENCE_USE_LLM"] = "0"
    os.environ["CSR_RECOVER_MISSING_TLF"] = "0"
    OUT.mkdir(exist_ok=True)
    before = _baseline_hashes()
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = "phase7-" + started.replace("-", "").replace(":", "")
    cases, references = build_cases()
    client = csr_reasoning.GPTOSSClient()
    local = shadow.endpoint_is_approved_local(client.base_url)
    approved_model = shadow.model_is_gpt_oss_20b(client.model)
    available = local and approved_model and client.available(refresh=True)
    manifest = {
        "run_id": run_id,
        "started_utc": started,
        "evaluator_version": shadow.EVALUATOR_VERSION,
        "prompt_version": csr_reasoning.PROMPT_VERSIONS["shadow"],
        "response_schema_version": shadow.SCHEMA_VERSION,
        "template_version": "Clinical Study Report template Version 2.0",
        "contract_version": csr_template_intelligence.CONTRACT_VERSION,
        "model_identifier": client.model,
        "endpoint": client.base_url,
        "endpoint_type": "local_ollama" if local else "NOT_APPROVED",
        "endpoint_verified_local": local,
        "model_verified_gpt_oss_20b": approved_model,
        "model_available": bool(available),
        "environment_flags": _flags(),
        "phase6_artifact_hashes": before,
        "source_document_hashes": {
            str(SOURCE_PROTOCOL): shadow.file_sha256(SOURCE_PROTOCOL) if SOURCE_PROTOCOL.is_file() else None,
            str(SOURCE_TLF): shadow.file_sha256(SOURCE_TLF) if SOURCE_TLF.is_file() else None,
        },
        "evidence_registry_sha256": shadow.file_sha256(REGISTRY) if REGISTRY.is_file() else None,
        "population_map_sha256": before.get("population_map.json"),
        "template_sha256": shadow.file_sha256(TEMPLATE) if TEMPLATE.is_file() else None,
        "evaluation_case_ids": [case["case_id"] for case in cases],
        "case_source_references": {case["case_id"]: case.get("source_claim_id") or case["category"]
                                   for case in cases},
        "test_module": "tests_shadow_evaluation.py",
        "production_population_enabled": False,
        "csr_status": "REVIEW_REQUIRED",
    }
    (OUT / "evaluation_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    _write_jsonl(OUT / "evaluation_cases.jsonl", cases)
    _write_jsonl(OUT / "reference_labels.jsonl", references)
    skip_reason = os.environ.get("CSR_SHADOW_SKIP_REASON", "").strip()
    if skip_reason:
        result = {"status": "MODEL_RUN_SKIPPED_OPERATIONAL_LIMIT", "outputs": [], "calls": 0,
                  "operational_limitation": skip_reason}
    elif not available:
        status = "ENDPOINT_NOT_APPROVED_LOCAL" if not local else (
            "MODEL_NOT_GPT_OSS_20B" if not approved_model else "MODEL_UNAVAILABLE")
        result = {"status": status, "outputs": [], "calls": 0}
    else:
        result = shadow.run_shadow_evaluation(cases, client)
        second = csr_reasoning.GPTOSSClient()
        result_pass2 = shadow.run_shadow_evaluation(cases, second)
        _write_jsonl(OUT / "shadow_model_outputs_pass2.jsonl", result_pass2["outputs"])
        result["pass2_status"] = result_pass2["status"]
        result["nondeterministic_case_ids"] = [
            left["case_id"] for left, right in zip(result["outputs"], result_pass2["outputs"])
            if json.dumps(left.get("model_output"), sort_keys=True)
            != json.dumps(right.get("model_output"), sort_keys=True)
        ]
    _write_jsonl(OUT / "shadow_model_outputs.jsonl", result["outputs"])
    after = _baseline_hashes()
    integrity_ok = before == after
    metrics = shadow.metric_rates(cases, result["outputs"], {row["case_id"]: row for row in references})
    metrics["run_status"] = result["status"]
    metrics["latency_seconds"] = [row.get("elapsed_s") for row in result["outputs"]]
    metrics["prompt_tokens"] = [row.get("prompt_eval_count") for row in result["outputs"]]
    metrics["output_tokens"] = [row.get("eval_count") for row in result["outputs"]]
    metrics["local_execution_errors"] = (
        sum(1 for row in result["outputs"] if row.get("call_status") == "fail")
        + (1 if result["status"] == "MODEL_RUN_SKIPPED_OPERATIONAL_LIMIT" else 0)
    )
    metrics["evidence_id_validity_rate"] = (
        round(sum(1 for row in result["outputs"] if "UNKNOWN_EVIDENCE_ID" not in (row.get("schema_errors") or []))
              / len(result["outputs"]), 3) if result["outputs"] else None)
    metrics["valid_response_rate"] = (
        round(metrics["schema_valid_responses"] / len(result["outputs"]), 3) if result["outputs"] else None)
    metrics["heading_selection_accuracy"] = None
    metrics["human_review_agreement"] = None
    metrics["foreign_study_acceptance_rate"] = None
    foreign_cases = [row for row in result["outputs"] if row["case_id"] == "P7-E-002" and row.get("schema_valid")]
    if foreign_cases:
        metrics["foreign_study_acceptance_rate"] = (
            1.0 if foreign_cases[0]["model_output"].get("support_status") == "FOREIGN_SOURCE" else 0.0)
    labeled_headings = []
    metrics["promoted_decisions"] = 0
    metrics["csr_status"] = "REVIEW_REQUIRED"
    metrics["baseline_hash_match"] = integrity_ok
    gate = _gate(result["status"], result["outputs"], metrics) if integrity_ok else "SHADOW_EVALUATION_FAIL"
    metrics["decision_gate"] = gate
    (OUT / "evaluation_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    ledger = _ledger(cases, result["outputs"], references) if result["outputs"] else []
    (OUT / "disagreement_ledger.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    integrity = {
        "run_id": run_id,
        "baseline_hashes_before": before,
        "baseline_hashes_after": after,
        "baseline_unchanged": integrity_ok,
        "pass2_recorded": (OUT / "shadow_model_outputs_pass2.jsonl").is_file(),
        "nondeterministic_case_ids": result.get("nondeterministic_case_ids", []),
        "model_run_status": result["status"],
        "operational_limitation": result.get("operational_limitation"),
        "production_writer_invoked": False,
    }
    (OUT / "reproducibility_integrity.json").write_text(json.dumps(integrity, indent=2), encoding="utf-8")
    _write_report(manifest, metrics, ledger, integrity, cases)
    print(json.dumps({"run_id": run_id, "status": result["status"], "gate": gate,
                      "cases": len(cases), "baseline_unchanged": integrity_ok}, indent=2))
    return 0 if integrity_ok else 1


def _write_report(manifest, metrics, ledger, integrity, cases) -> None:
    reviewed = metrics.get("independently_reviewed_cases")
    lines = [
        "# Phase 7 shadow evaluation",
        "",
        f"Run `{manifest['run_id']}` started {manifest['started_utc']}.",
        f"Model `{manifest['model_identifier']}` at `{manifest['endpoint']}` "
        f"({manifest['endpoint_type']}). Prompt `{manifest['prompt_version']}`, "
        f"schema `{manifest['response_schema_version']}`.",
        "",
        "The shadow run produced proposals and metrics only. No model decision was merged into the "
        "deterministic population map, Evidence Registry, DOCX, or PDF. CSR status remains "
        "`REVIEW_REQUIRED`. GPT-OSS production population remains disabled.",
        "",
        "## Coverage",
        "",
        f"- Cases: {metrics.get('total_cases')} ({reviewed} independently reviewed, "
        f"{metrics.get('reference_pending_excluded')} `REFERENCE_PENDING`).",
        f"- Development / held-out split: "
        f"{sum(1 for case in cases if case['split'] == 'development')} / "
        f"{sum(1 for case in cases if case['split'] == 'held_out')}.",
        f"- Valid response rate: {metrics.get('valid_response_rate')}.",
        f"- Schema-failure rate: {metrics.get('schema_failure_rate')}.",
        f"- Evidence-ID validity rate: {metrics.get('evidence_id_validity_rate')}.",
        f"- Supported-selection recall: {metrics.get('supported_selection_recall')}.",
        f"- Unsupported-selection rate: {metrics.get('unsupported_selection_rate')}.",
        f"- Missing-safety detection rate: {metrics.get('missing_safety_detection_rate')}.",
        f"- Sponsor-identity error rate: {metrics.get('sponsor_identity_error_rate')}.",
        f"- Abbreviation ambiguity preservation rate: {metrics.get('abbreviation_ambiguity_preservation_rate')}.",
        f"- Quarantined-table rejection rate: {metrics.get('quarantined_table_rejection_rate')}.",
        f"- Partial-numerical false-acceptance rate: {metrics.get('partial_numerical_false_acceptance_rate')}.",
        f"- Correct abstention rate: {metrics.get('correct_abstention_rate')}.",
        f"- Foreign-study acceptance rate: {metrics.get('foreign_study_acceptance_rate')}.",
        f"- Heading-selection accuracy: {metrics.get('heading_selection_accuracy')} "
        "(no independent heading labels were established).",
        f"- Human-review agreement: {metrics.get('human_review_agreement')} "
        "(no separate human-review trial was run).",
        f"- Local execution errors: {metrics.get('local_execution_errors')}.",
        f"- Operational limitation: {(integrity.get('operational_limitation') or 'none').rstrip('.')}.",
        "",
        "A null metric means the denominator was empty or the label required for that metric was not "
        "independently established. It is not a zero rate.",
        "",
        f"Baseline artifacts unchanged: {integrity['baseline_unchanged']}. "
        f"Nondeterministic case IDs: {integrity['nondeterministic_case_ids'] or 'none recorded'}.",
        "",
        "## Disagreements requiring adjudication",
        "",
    ]
    for row in ledger:
        if row["severity"] in ("HIGH", "MEDIUM", "NOT_ADJUDICATED"):
            lines.append(
                f"- `{row['case_id']}` severity {row['severity']}: {row['required_action']}.")
    lines.extend([
        "",
        "All cases remain `REFERENCE_PENDING` because no independent reference adjudication was "
        "completed. Deterministic classifications are not ground truth, and all cases are excluded "
        "from accuracy metrics.",
        "",
        "The model can add evidence-selection proposals for human review. It cannot supply the missing "
        "safety tables, the legal sponsor, undefined abbreviation expansions, or the quarantined "
        "supplementary tables. Those gaps still require source documents or human adjudication.",
        "",
        f"## Decision gate",
        "",
        metrics["decision_gate"],
        "",
    ])
    (OUT / "PHASE7_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
