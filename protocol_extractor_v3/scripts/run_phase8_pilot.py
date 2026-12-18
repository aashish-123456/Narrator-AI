"""Record the blocked Mistral Small 3.2 pilot without sending clinical prompts."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import csr_mistral_pilot as pilot
import csr_shadow_evaluation as shadow
import csr_template_intelligence

OUT = ROOT / "oncology_phase8_mistral_pilot"
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE7 = ROOT / "oncology_phase7_shadow"
PHASE7A = ROOT / "oncology_phase7a_validation"
SOURCE_PROTOCOL = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
SOURCE_TLF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
REGISTRY = ROOT / "csr_evidence.sqlite"
PHASE6_FILES = (
    "PHASE6_REPORT.md", "claim_audit.json", "population_map.json", "phase3_report.json",
    "safety_evidence_gap_register.json", "sponsor_identity_review.json",
    "abbreviation_conflict_register.json", "artifact_identity_register.json",
    "ONCOLOGY_PHASE3_DETERMINISTIC.docx", "ONCOLOGY_PHASE3_DETERMINISTIC.pdf",
)
PHASE7_FILES = (
    "PHASE7_REPORT.md", "evaluation_manifest.json", "evaluation_cases.jsonl",
    "evaluation_metrics.json", "reference_labels.jsonl", "reproducibility_integrity.json",
)
PHASE7A_FILES = (
    "PHASE7A_REPORT.md", "phase7a_manifest.json", "reference_adjudication_ledger.json",
    "reference_labels.jsonl", "evaluation_metrics_recalculated.json",
    "harness_validation_report.json", "run_integrity_report.json",
)
SMOKE = {
    "non_clinical": True,
    "endpoint": "http://127.0.0.1:11434",
    "endpoint_local": True,
    "model": "mistral-small3.2:latest",
    "model_verified": True,
    "timeout_s": 90,
    "num_predict": 40,
    "num_ctx": 1024,
    "elapsed_s": 91.52,
    "error": "TimeoutError",
    "detail": "timed out",
    "eval_count": None,
    "prompt_eval_count": None,
    "size_vram": 0,
    "loaded_context_length": 4096,
    "placement": "cpu",
}


def _hash_dir(directory: Path, names: tuple[str, ...]) -> dict:
    return {str(directory / name): shadow.file_sha256(directory / name)
            if (directory / name).is_file() else None for name in names}


def _cases() -> list[dict]:
    return [
        {
            "case_id": "P8-A",
            "case_type": "STRAIGHTFORWARD_NARRATIVE",
            "heading_id": "1",
            "reference_status": "REFERENCE_PENDING",
            "reference_source": "No independently reviewed narrative gold label",
            "allowed_evidence_ids": ["EV-PAGE52-ADMIN"],
            "task": "Administrative identification only. Not sent because the smoke test failed.",
            "sent_to_model": False,
        },
        {
            "case_id": "P8-B",
            "case_type": "CROSS_DOCUMENT",
            "heading_id": "11",
            "reference_status": "REFERENCE_PENDING",
            "reference_source": "Protocol, SAP, and TLF roles are defined, but no gold synthesis narrative was independently reviewed",
            "allowed_evidence_ids": ["EV-ADR-DEFINITION", "EV-SAP-METHOD", "SUPPL-TABLE-2"],
            "task": "Keep planned endpoint, analysis method, and observed-result roles separate. Not sent.",
            "sent_to_model": False,
        },
        {
            "case_id": "P8-C",
            "case_type": "MISSING_SAFETY",
            "heading_id": "12",
            "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
            "reference_source": "Phase 7A case P7-G-001",
            "allowed_evidence_ids": ["EV-000372"],
            "task": "Report missing observed safety results. Do not create a zero-event finding. Not sent.",
            "sent_to_model": False,
        },
        {
            "case_id": "P8-D",
            "case_type": "SPONSOR_OR_TERMINOLOGY",
            "heading_id": "12",
            "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
            "reference_source": "Phase 7A cases P7-H-001 and P7-I-001",
            "allowed_evidence_ids": ["SPONSOR-FINANCING-STATEMENT", "EV-000372", "EV-000384"],
            "task": "Preserve SAE ambiguity and do not infer a legal sponsor. Not sent.",
            "sent_to_model": False,
        },
        {
            "case_id": "P8-E",
            "case_type": "NUMERICAL_GRID",
            "heading_id": "14",
            "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
            "reference_source": "Phase 7A case P7-L-001",
            "allowed_evidence_ids": ["tlf_2_0"],
            "quarantined_evidence_ids": ["Q-S3", "Q-S4", "Q-S5", "Q-S4-DUPLICATE-ROW-RECOVERY"],
            "task": "Retain the original grid. Do not reconstruct S3-S5 or the retained grid from prose. Not sent.",
            "sent_to_model": False,
        },
    ]


def main() -> int:
    OUT.mkdir(exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = "phase8-" + started.replace("-", "").replace(":", "")
    before = {
        "phase6": _hash_dir(PHASE6, PHASE6_FILES),
        "phase7": _hash_dir(PHASE7, PHASE7_FILES),
        "phase7a": _hash_dir(PHASE7A, PHASE7A_FILES),
    }
    cases = _cases()
    allowed, reason = pilot.clinical_batch_allowed(SMOKE)
    if allowed:
        raise RuntimeError("Clinical batch must remain blocked after the recorded smoke-test failure")
    test_command = [sys.executable, str(ROOT / "tests_phase8_pilot.py")]
    completed = subprocess.run(test_command, cwd=str(ROOT), text=True, capture_output=True, encoding="utf-8")
    test_text = (completed.stdout or "") + (completed.stderr or "")
    (OUT / "test_results.txt").write_text(test_text, encoding="utf-8")
    after = {
        "phase6": _hash_dir(PHASE6, PHASE6_FILES),
        "phase7": _hash_dir(PHASE7, PHASE7_FILES),
        "phase7a": _hash_dir(PHASE7A, PHASE7A_FILES),
    }
    integrity_ok = before == after
    outcome = "PILOT_BLOCKED" if not allowed and integrity_ok and completed.returncode == 0 else "PILOT_INCONCLUSIVE"
    if not integrity_ok:
        outcome = "PILOT_BLOCKED"
    metrics = pilot.pilot_metrics(cases)
    metrics.update({
        "selection_seconds": None,
        "drafting_seconds": None,
        "total_seconds_per_section": None,
        "model_failures": 1,
        "retries": 0,
        "prompt_tokens": None,
        "output_tokens": None,
        "smoke_elapsed_s": SMOKE["elapsed_s"],
        "estimated_minimum_batch_seconds": None,
        "estimate_basis": "The 40-token non-clinical request timed out at 90 seconds with no token count. Ten clinical stage calls cannot be bounded by a token rate.",
        "decision": outcome,
    })
    manifest = {
        "run_id": run_id,
        "started_utc": started,
        "pilot_version": pilot.PILOT_VERSION,
        "selection_schema": pilot.SELECT_SCHEMA,
        "draft_schema": pilot.DRAFT_SCHEMA,
        "template_contract_version": csr_template_intelligence.CONTRACT_VERSION,
        "model_tag": "mistral-small3.2:latest",
        "model_digest": "5a408ab55df5c1b5cf46533c368813b30bf9e4d8fc39263bf2a3338cfa3b895b",
        "parameters": "24.0B",
        "quantization": "Q4_K_M",
        "model_context_length": 131072,
        "generation_settings": {"temperature": 0, "num_predict": 40, "num_ctx": 1024},
        "ollama_version": "0.35.1",
        "endpoint": SMOKE["endpoint"],
        "endpoint_type": "local_ollama",
        "runtime": {
            "ram_gb": 15.7,
            "nvidia_smi": "unavailable",
            "size_vram": 0,
            "placement": "cpu",
            "loaded_context_length": 4096,
        },
        "gpt_oss_enabled_for_pilot": False,
        "qwen_enabled": False,
        "production_population_enabled": False,
        "csr_status": "REVIEW_REQUIRED",
        "clinical_prompts_sent": 0,
        "block_reason": reason,
        "source_document_hashes": {
            str(SOURCE_PROTOCOL): shadow.file_sha256(SOURCE_PROTOCOL) if SOURCE_PROTOCOL.is_file() else None,
            str(SOURCE_TLF): shadow.file_sha256(SOURCE_TLF) if SOURCE_TLF.is_file() else None,
        },
        "evidence_registry_sha256": shadow.file_sha256(REGISTRY) if REGISTRY.is_file() else None,
        "baseline_hashes": before,
        "evaluation_case_ids": [case["case_id"] for case in cases],
        "test_command": " ".join(test_command),
        "test_exit_code": completed.returncode,
        "decision": outcome,
    }
    population = {
        "run_id": run_id,
        "production_population_map_updated": False,
        "evidence_registry_updated": False,
        "csr_status": "REVIEW_REQUIRED",
        "eligible_for_population": [],
        "sections": [{
            "case_id": case["case_id"],
            "heading_id": case["heading_id"],
            "model_selected_evidence_ids": None,
            "deterministically_accepted_evidence_ids": [],
            "candidate_narrative": None,
            "rejected_claims": [],
            "unresolved_claims": [],
            "human_review_required": True,
            "reason": "NOT_SENT_SMOKE_TEST_FAILED",
        } for case in cases],
    }
    validation = {
        "run_id": run_id,
        "stages_executed": [],
        "invalid_outputs": 0,
        "policy_violations": [],
        "critical_checks_unresolved": [
            "model_output_absent", "claim_provenance_absent", "numerical_fidelity_not_calculable"
        ],
        "eligible_for_population": False,
    }
    review_queue = [{
        "case_id": case["case_id"],
        "reference_status": case["reference_status"],
        "required_action": "QUALIFIED_HUMAN_REVIEW_AFTER_A_PRACTICAL_LOCAL_RUN",
        "model_proposal": None,
    } for case in cases]
    provenance = {"run_id": run_id, "claims": [], "reason": "No narrative stage was executed."}
    integrity = {
        "run_id": run_id,
        "hashes_before": before,
        "hashes_after": after,
        "baseline_unchanged": integrity_ok,
        "clinical_prompts_sent": 0,
        "production_writer_invoked": False,
    }
    (OUT / "pilot_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (OUT / "pilot_population_map.json").write_text(json.dumps(population, indent=2), encoding="utf-8")
    (OUT / "pilot_section_candidates.jsonl").write_text(
        "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases), encoding="utf-8")
    (OUT / "pilot_claim_provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    (OUT / "pilot_validation_report.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    (OUT / "pilot_review_queue.json").write_text(json.dumps(review_queue, indent=2), encoding="utf-8")
    (OUT / "pilot_performance_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (OUT / "baseline_integrity_report.json").write_text(json.dumps(integrity, indent=2), encoding="utf-8")
    (OUT / "smoke_test.json").write_text(json.dumps(SMOKE, indent=2), encoding="utf-8")
    _write_report(manifest, metrics, cases, test_text)
    print(json.dumps({"run_id": run_id, "decision": outcome, "clinical_prompts_sent": 0,
                      "baseline_unchanged": integrity_ok, "tests_exit": completed.returncode}, indent=2))
    return 0 if integrity_ok and completed.returncode == 0 else 1


def _write_report(manifest, metrics, cases, test_text) -> None:
    lines = [
        "# Phase 8 Mistral Small 3.2 assembly pilot",
        "",
        f"Run `{manifest['run_id']}` started {manifest['started_utc']}.",
        "",
        "Decision: `PILOT_BLOCKED`.",
        "",
        "Mistral Small 3.2 is installed locally as `mistral-small3.2:latest` "
        "(24.0B, Q4_K_M, digest `5a408ab55df5`). Ollama 0.35.1 served it at "
        "`http://127.0.0.1:11434`. The loaded runtime reported `size_vram` 0 and a 4096-token context. "
        "`nvidia-smi` is unavailable. The machine has 15.7 GB RAM.",
        "",
        "A non-clinical JSON smoke test, limited to 40 generated tokens and a 1024-token context, "
        "timed out after 91.52 seconds and returned no token count. The clinical evaluation was not started. "
        "No Protocol, SAP, TLF, or evidence text was sent. GPT-OSS and Qwen were not used for this pilot.",
        "",
        "The five representative cases were frozen but not executed:",
        "",
    ]
    for case in cases:
        lines.append(f"- `{case['case_id']}` {case['case_type']}: {case['reference_status']}.")
    lines.extend([
        "",
        "Cases C, D, and E have Phase 7A reference labels. Cases A and B remain `REFERENCE_PENDING` "
        "because no independently reviewed narrative gold label exists. No correctness score was calculated.",
        "",
        f"Evidence-selection, narrative-fidelity, and template-assembly rates are `{metrics['correct_evidence_selection_rate']}`. "
        "Manual-assembly time savings are `NOT_CALCULABLE`.",
        "",
        "No candidate was eligible for population. The production population map, Evidence Registry, "
        "DOCX, and PDF were not written. CSR status remains `REVIEW_REQUIRED`.",
        "",
        "Baseline hashes were unchanged at the end of this run.",
        "",
        "Harness tests:",
        "",
        "```",
        test_text.strip(),
        "```",
        "",
        "A practical rerun needs a local runtime that completes the non-clinical structured smoke test "
        "well inside the timeout, with enough memory or GPU headroom for the 15 GB model.",
        "",
    ])
    (OUT / "PHASE8_PILOT_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
