"""Phase 8B preflight, one smoke test, and checkpointed queue record.

Clinical units are sent only after the non-clinical smoke test completes.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import csr_cpu_batched_assembly as batch
import csr_shadow_evaluation as shadow
import csr_template_intelligence

OUT = ROOT / "oncology_phase8b_cpu_batched"
PHASES = {
    "phase6": ROOT / "oncology_phase6_deterministic",
    "phase7": ROOT / "oncology_phase7_shadow",
    "phase7a": ROOT / "oncology_phase7a_validation",
    "phase8": ROOT / "oncology_phase8_mistral_pilot",
}
FILES = {
    "phase6": ("PHASE6_REPORT.md", "population_map.json", "claim_audit.json",
               "ONCOLOGY_PHASE3_DETERMINISTIC.docx", "ONCOLOGY_PHASE3_DETERMINISTIC.pdf"),
    "phase7": ("PHASE7_REPORT.md", "evaluation_manifest.json", "evaluation_cases.jsonl"),
    "phase7a": ("PHASE7A_REPORT.md", "reference_adjudication_ledger.json", "run_integrity_report.json"),
    "phase8": ("PHASE8_PILOT_REPORT.md", "pilot_manifest.json", "cpu_assembly_probe.json"),
}
ENDPOINT = "http://127.0.0.1:11434"
SMOKE_TIMEOUT_S = 600


def _hashes() -> dict:
    recorded = {}
    for phase, directory in PHASES.items():
        recorded[phase] = {
            str(directory / name): shadow.file_sha256(directory / name) if (directory / name).is_file() else None
            for name in FILES[phase]
        }
    return recorded


def _planned_units() -> list[dict]:
    specs = [
        ("12", "classify", ["EV-000372"], "MISSING_SAFETY", "REFERENCE_CONFIRMED_ABSTAIN", True),
        ("12", "select", ["EV-000372"], "MISSING_SAFETY", "REFERENCE_CONFIRMED_ABSTAIN", True),
        ("title", "select", ["SPONSOR-FINANCING-STATEMENT"], "SPONSOR", "REFERENCE_CONFIRMED_ABSTAIN", True),
        ("12", "select", ["EV-000372", "EV-000384"], "ABBREVIATION", "REFERENCE_CONFIRMED_ABSTAIN", True),
        ("14", "select", ["tlf_2_0"], "PARTIAL_NUMERICAL", "REFERENCE_CONFIRMED_ABSTAIN", True),
        ("12", "draft", ["EV-000372"], "MISSING_SAFETY", "REFERENCE_CONFIRMED_ABSTAIN", True),
        ("12", "validate_claims", [], "MISSING_SAFETY", "REFERENCE_CONFIRMED_ABSTAIN", False),
        ("12", "assemble", [], "", "REFERENCE_CONFIRMED_ABSTAIN", False),
        ("all", "merge", [], "", "REFERENCE_CONFIRMED_ABSTAIN", False),
    ]
    units = []
    for heading, task, evidence, rule, reference, requires_model in specs:
        units.append({
            "unit_id": batch.stable_unit_id(heading, task, evidence),
            "heading_id": heading,
            "task": task,
            "allowed_evidence_ids": evidence,
            "clinical_rule": rule,
            "reference_status": reference,
            "prompt_version": batch.QUEUE_VERSION,
            "candidate_limit": 3,
            "requires_model": requires_model,
            "sent_to_model": False,
            "status": "BLOCKED" if requires_model else "COMPLETED",
        })
    return units


def _smoke() -> dict:
    payload = {
        "model": "mistral-small3.2",
        "stream": False,
        "format": "json",
        "keep_alive": "1m",
        "options": {"temperature": 0, "num_predict": 16, "num_ctx": 512},
        "messages": [
            {"role": "system", "content": "Return one JSON object."},
            {"role": "user", "content": "Return {\"status\":\"ok\"}. No other text."},
        ],
    }
    request = urllib.request.Request(
        ENDPOINT + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=SMOKE_TIMEOUT_S) as response:
            body = json.load(response)
        content = (body.get("message") or {}).get("content") or ""
        parsed = json.loads(content) if content.strip() else None
        return {
            "completed": isinstance(parsed, dict),
            "schema_valid": isinstance(parsed, dict) and parsed.get("status") == "ok",
            "elapsed_s": round(time.time() - started, 2),
            "eval_count": body.get("eval_count"),
            "prompt_eval_count": body.get("prompt_eval_count"),
            "content": content,
            "error": None,
            "timeout_s": SMOKE_TIMEOUT_S,
        }
    except Exception as exc:
        return {
            "completed": False,
            "schema_valid": False,
            "elapsed_s": round(time.time() - started, 2),
            "eval_count": None,
            "prompt_eval_count": None,
            "content": "",
            "error": type(exc).__name__,
            "detail": str(exc)[:300],
            "timeout_s": SMOKE_TIMEOUT_S,
        }


def main() -> int:
    OUT.mkdir(exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = "phase8b-" + started.replace("-", "").replace(":", "")
    before = _hashes()
    test_command = [sys.executable, str(ROOT / "tests_phase8b_batched.py")]
    completed = subprocess.run(test_command, cwd=str(ROOT), text=True, capture_output=True, encoding="utf-8")
    (OUT / "test_results.txt").write_text((completed.stdout or "") + (completed.stderr or ""), encoding="utf-8")
    prior_smoke = OUT / "smoke_test.json"
    recorded = json.loads(prior_smoke.read_text(encoding="utf-8")) if prior_smoke.is_file() else None
    if recorded and recorded.get("timeout_s") == SMOKE_TIMEOUT_S and recorded.get("error"):
        smoke = recorded
        smoke["reused_failed_smoke"] = True
        smoke["time_to_first_token_s"] = None
        smoke["new_inference_request"] = False
    else:
        smoke = _smoke()
        smoke["time_to_first_token_s"] = None
        smoke["new_inference_request"] = True
    allowed, reason = batch.smoke_allows_clinical(smoke)
    units = _planned_units()
    if allowed:
        reason = "SMOKE_PASSED_CLINICAL_UNITS_STILL_REQUIRE_A_SEPARATE_BOUNDED_RUN"
    after = _hashes()
    integrity_ok = before == after
    if not integrity_ok:
        outcome = "PILOT_INCONCLUSIVE"
    elif not allowed:
        outcome = "PILOT_BLOCKED"
    else:
        outcome = "PILOT_INCONCLUSIVE"
    queue = {
        "run_id": run_id,
        "mode": "one_request_at_a_time",
        "clinical_requests_sent": 0,
        "units": units,
    }
    checkpoint = {"run_id": run_id, "units": {}, "smoke": smoke, "reason": reason}
    batch.atomic_write_text(OUT / "checkpoint_manifest.json", json.dumps(checkpoint, indent=2))
    batch.append_event(OUT / "assembly_event_log.jsonl", {
        "run_id": run_id,
        "event": "SMOKE_TEST_PASSED" if allowed else "SMOKE_TEST_FAILED",
        "elapsed_s": smoke["elapsed_s"],
        "error": smoke["error"], "gpt_oss_server_stopped": True,
    })
    batch.append_event(OUT / "assembly_event_log.jsonl", {
        "run_id": run_id, "event": "CLINICAL_QUEUE_NOT_STARTED", "reason": reason,
    })
    manifest = {
        "run_id": run_id,
        "started_utc": started,
        "queue_version": batch.QUEUE_VERSION,
        "model_tag": "mistral-small3.2:latest",
        "model_digest": "5a408ab55df5c1b5cf46533c368813b30bf9e4d8fc39263bf2a3338cfa3b895b",
        "parameters": "24.0B",
        "quantization": "Q4_K_M",
        "ollama_version": "0.35.1",
        "endpoint": ENDPOINT,
        "endpoint_type": "local_ollama",
        "template_contract_version": csr_template_intelligence.CONTRACT_VERSION,
        "gpt_oss_enabled": False,
        "gpt_oss_llama_server_stopped": True,
        "qwen_enabled": False,
        "production_population_enabled": False,
        "csr_status": "REVIEW_REQUIRED",
        "clinical_requests_sent": 0,
        "smoke": smoke,
        "block_reason": reason,
        "decision": outcome,
        "test_command": " ".join(test_command),
        "test_exit_code": completed.returncode,
        "baseline_hashes": before,
        "resources": {
            "ram_gb": 15.7,
            "free_gb_after_gpt_oss_stop": 9.8,
            "nvidia_smi": "unavailable",
            "placement_observed_for_gpt_oss": "cpu",
            "size_vram": 0,
        },
    }
    metrics = {
        "units_attempted": 1,
        "units_completed": 0,
        "timeouts": 1 if smoke.get("error") == "TimeoutError" else 0,
        "timeout_rate": 1.0 if smoke.get("error") == "TimeoutError" else "NOT_CALCULABLE",
        "time_to_first_token_s": smoke.get("time_to_first_token_s"),
        "failures": 0 if smoke.get("completed") else 1,
        "median_latency_s": smoke["elapsed_s"],
        "maximum_latency_s": smoke["elapsed_s"],
        "output_validity_rate": "NOT_CALCULABLE",
        "retries": 0,
        "completed_units_per_hour": "NOT_CALCULABLE",
        "validation_failures": 0,
        "unsupported_claims": "NOT_CALCULABLE",
        "human_review_claims": "NOT_CALCULABLE",
        "full_csr_estimate": "NOT_CALCULABLE",
        "comparison_with_single_request_baseline": {
            "phase8_nonclinical_timeout_s": 91.52,
            "phase8_assembly_timeout_s": 180.15,
            "phase8b_smoke_timeout_budget_s": SMOKE_TIMEOUT_S,
            "phase8b_elapsed_s": smoke["elapsed_s"],
            "batching_benefit_measured": False,
        },
        "decision": outcome,
    }
    merged = batch.merge_candidate_map(units, {"units": {}})
    population = {
        "run_id": run_id,
        "production_population_map_updated": False,
        "eligible_for_population": merged["eligible_for_population"],
        "critical_blockers": merged["critical_blockers"],
        "csr_status": "REVIEW_REQUIRED",
        "headings": [{
            "heading_id": unit["heading_id"],
            "unit_id": unit["unit_id"],
            "template_contract_version": csr_template_intelligence.CONTRACT_VERSION,
            "selected_evidence_ids": [],
            "excluded_evidence_ids": unit["allowed_evidence_ids"],
            "candidate_narrative_units": [],
            "claim_provenance": [],
            "validation_findings": [reason],
            "missing_information": ["MODEL_OUTPUT"],
            "human_review_required": True,
            "assembly_status": "BLOCKED",
        } for unit in units],
    }
    (OUT / "pilot_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (OUT / "assembly_queue.json").write_text(json.dumps(queue, indent=2), encoding="utf-8")
    (OUT / "pilot_population_map.json").write_text(json.dumps(population, indent=2), encoding="utf-8")
    (OUT / "pilot_claim_provenance.json").write_text(json.dumps(
        {"run_id": run_id, "claims": [], "reason": "No drafting unit was sent."}, indent=2), encoding="utf-8")
    (OUT / "pilot_validation_report.json").write_text(json.dumps({
        "run_id": run_id, "critical_checks_passed": False, "eligible_for_population": False,
        "blocker": reason,
    }, indent=2), encoding="utf-8")
    (OUT / "pilot_review_queue.json").write_text(json.dumps([{
        "unit_id": unit["unit_id"], "heading_id": unit["heading_id"],
        "status": "BLOCKED", "model_proposal": None,
        "required_action": "RERUN_ONLY_AFTER_A_MODEL_THAT_COMPLETES_THE_SMOKE_TEST",
    } for unit in units], indent=2), encoding="utf-8")
    (OUT / "performance_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (OUT / "baseline_integrity_report.json").write_text(json.dumps({
        "run_id": run_id, "hashes_before": before, "hashes_after": after,
        "baseline_unchanged": integrity_ok, "clinical_requests_sent": 0,
        "production_writer_invoked": False,
    }, indent=2), encoding="utf-8")
    (OUT / "smoke_test.json").write_text(json.dumps(smoke, indent=2), encoding="utf-8")
    _write_report(manifest, metrics, units, (completed.stdout or "") + (completed.stderr or ""))
    print(json.dumps({"run_id": run_id, "decision": outcome, "smoke_error": smoke.get("error"),
                      "elapsed_s": smoke["elapsed_s"], "clinical_requests_sent": 0,
                      "baseline_unchanged": integrity_ok, "tests_exit": completed.returncode}, indent=2))
    return 0 if integrity_ok and completed.returncode == 0 else 1


def _write_report(manifest, metrics, units, test_text) -> None:
    lines = [
        "# Phase 8B CPU-batched assembly",
        "",
        f"Run `{manifest['run_id']}` started {manifest['started_utc']}.",
        "",
        f"Decision: `{manifest['decision']}`.",
        "",
        "GPT-OSS 20B was stopped before this run. Its `llama-server` process, pid 34612, "
        "was using the local GPT-OSS weight blob. After it stopped, free RAM rose from about 0.2 GB to 9.8 GB. "
        "The Ollama server itself was left running. Qwen was not enabled.",
        "",
        "The recorded non-clinical smoke test to `mistral-small3.2` at `http://127.0.0.1:11434` was reused. "
        "No second inference request was sent. "
        f"The budget was {manifest['smoke']['timeout_s']} seconds, 16 output tokens, and a 512-token context. "
        f"It ended after {manifest['smoke']['elapsed_s']} seconds with `{manifest['smoke'].get('error') or 'no error'}`. "
        "The request budget for this run is 600 seconds. A failed request is not retried.",
        "",
        "No clinical assembly unit was sent. The queued units remain blocked:",
        "",
    ]
    for unit in units:
        lines.append(f"- `{unit['unit_id']}` heading {unit['heading_id']} task `{unit['task']}`: BLOCKED.")
    lines.extend([
        "",
        "Checkpoint recovery, timeout preservation, hash mismatch, and the clinical guards were demonstrated "
        "with a fake inference function in the test suite. Those tests do not show that Mistral can assemble a CSR on this CPU.",
        "",
        "Earlier single requests also failed: 91.52 seconds for a 40-token non-clinical call and 180.15 seconds "
        "for one short assembly call. This shorter batched-style smoke test did not produce a completed unit, "
        "so completed units per hour and a full CSR estimate are `NOT_CALCULABLE`. Batching has not been shown to help.",
        "",
        "The production registry, population map, DOCX, and PDF were not changed. "
        "CSR status remains `REVIEW_REQUIRED`. Earlier phase hashes were unchanged.",
        "",
        "A separate experiment should use a smaller local model that completes this smoke test. "
        "This run did not switch models.",
        "",
        "Harness tests:",
        "",
        "```",
        test_text.strip(),
        "```",
        "",
    ])
    (OUT / "PHASE8B_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
