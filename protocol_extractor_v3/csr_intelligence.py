"""Study-independent CSR intelligence pass.

EXTRACT and the identity gate stay in the existing pipeline. This module STORES the
registry, UNDERSTANDS the selected template, RETRIEVES with the existing ranker,
and VALIDATES. GPT-OSS selection stays off unless use_llm=True. It does not render
the regulatory Word template.
"""
from __future__ import annotations

import json

from abbreviation_engine import AbbreviationIntelligenceEngine, final_abbreviation_rows
from csr_generation_validation import post_generation_checks, pre_generation_checks
from csr_selection import PROMPT_VERSION, population_record, select_heading
from csr_template_intelligence import CONTRACT_VERSION, build_contracts, build_template_tree
from evidence_store import EXTRACTION_SCHEMA_VERSION, EvidenceStore


TEMPLATE_VERSION = "fixed-ich-e3-template"


def deterministic_decisions(registry, headings=None) -> dict:
    """Reuse the existing retrieval and deterministic decision. No model call."""
    import csr_content_contracts as cc
    import csr_population_map as pm
    contracts = cc.build_all_contracts(headings)
    out = {}
    for hid, contract in contracts.items():
        scored = pm._retrieve(contract, registry.items, None)
        decision = pm._deterministic_decision(contract, scored)
        decision.validation = pm._validate(decision, registry, contract)
        out[hid] = decision.to_dict()
    return out


def run_intelligence_pass(registry, *, store_path: str, package_id: str = "",
                          use_llm: bool = False, csr_text: str = "",
                          headings=None, package_status: str = "",
                          rendered_sections: dict | None = None) -> dict:
    """Persist evidence, contracts, abbreviation reconciliation and a validation report.

    `use_llm` defaults to False. Passing True asks GPT-OSS only when that client is enabled
    and reachable; unknown evidence ids are still rejected.
    """
    pkg = package_id or (getattr(registry, "study_id", "") or "package")
    store = EvidenceStore(store_path)
    try:
        key = store.save_registry(
            registry, package_id=pkg, template_version=TEMPLATE_VERSION,
            prompt_version=PROMPT_VERSION, config_fingerprint=f"use_llm={bool(use_llm)}",
        )
        stored = store.load_items(pkg)
        tree = [n.to_dict() for n in build_template_tree(headings)]
        contracts = build_contracts(headings)
        decisions = deterministic_decisions(registry, headings)
        by_legacy = {c.legacy_heading_key: c for c in contracts.values()}
        records = []
        llm_called = False
        for hid, decision in decisions.items():
            tlf_rows = decision.get("direct_tlf") or []
            selected = [r.get("evidence_id") for bucket in (
                "direct_protocol", "direct_sap", "direct_tlf", "related_evidence")
                        for r in (decision.get(bucket) or []) if isinstance(r, dict) and r.get("evidence_id")]
            rejected = [{"evidence_id": r.get("evidence_id"), "relationship": "UNRELATED",
                         "reason": r.get("reason") or ""} for r in (decision.get("rejected_evidence") or [])
                        if isinstance(r, dict)]
            prose = (decision.get("direct_protocol") or []) + (decision.get("direct_sap") or [])
            selection = {
                "target_heading_id": hid,
                "selected_narrative_evidence_ids": [r.get("evidence_id") for r in prose if isinstance(r, dict)],
                "selected_table_evidence_ids": [r.get("evidence_id") for r in tlf_rows
                                                if r.get("content_type") in ("TABLE", "LISTING")],
                "selected_figure_evidence_ids": [r.get("evidence_id") for r in tlf_rows
                                                 if r.get("content_type") == "FIGURE"],
                "selected_supporting_evidence_ids": [r.get("evidence_id") for r in (decision.get("related_evidence") or [])
                                                     if isinstance(r, dict)],
                "rejected_evidence": rejected,
                "selection_rationale": decision.get("reason") or "",
                "confidence": decision.get("confidence") or 0.0,
                "human_review_required": bool(decision.get("review_required")),
                "proposed_population_actions": [decision.get("content_action") or "NOT_AVAILABLE"],
                "missing_content": [] if selected else ["no candidate met the contract"],
            }
            model_version = "deterministic"
            if use_llm:
                import csr_content_contracts as cc
                import csr_population_map as pm
                contract = by_legacy.get(hid)
                title = contract.heading_title if contract is not None else hid
                legacy_contract = cc.build_content_contract(hid, f"{hid} {title}")
                scored = pm._retrieve(legacy_contract, registry.items, None)
                candidates = [{"evidence_id": p["evidence_id"], "source_type": p["source_type"],
                               "content_type": p["content_type"], "title": p.get("title", ""),
                               "snippet": (p.get("snippet") or "")[:240]} for _s, p in scored]
                checked = select_heading(legacy_contract.to_dict(), candidates, use_llm=True)
                llm_called = llm_called or bool(checked.get("llm_called"))
                chosen = checked.get("selection") or {}
                chosen_ids = (chosen.get("selected_narrative_evidence_ids") or []) + (
                    chosen.get("selected_table_evidence_ids") or []) + (
                    chosen.get("selected_figure_evidence_ids") or []) + (
                    chosen.get("selected_supporting_evidence_ids") or [])
                if checked.get("llm_called") and chosen_ids:
                    selection = chosen
                    model_version = "gpt-oss:20b"
            records.append(population_record(
                selection, package_id=pkg, template_version=TEMPLATE_VERSION,
                contract_version=CONTRACT_VERSION, model_version=model_version,
                prompt_version=PROMPT_VERSION))
        engine = AbbreviationIntelligenceEngine(pkg, getattr(registry, "study_id", "") or "")
        abbr = engine.reconcile(engine.discover(registry.items), csr_text=csr_text, use_llm=use_llm)
        rows = final_abbreviation_rows(abbr["accepted"])
        pre = pre_generation_checks(
            registry=registry, contracts=contracts, decisions=decisions,
            abbreviation_qa=abbr["qa"], package_status=package_status)
        post = {"status": "NOT_RUN"}
        if rendered_sections is not None:
            required = [(c.legacy_heading_key, c.heading_title) for c in contracts.values()]
            selected_map = {}
            for hid, decision in decisions.items():
                selected_map[hid] = [r.get("evidence_id") for bucket in (
                    "direct_protocol", "direct_sap", "direct_tlf") for r in (decision.get(bucket) or [])]
            post = post_generation_checks(
                required_headings=required, rendered_sections=rendered_sections,
                abbreviation_rows=rows, selected_evidence=selected_map, registry=registry)
        store.remember(key, "intelligence_pass", pkg, json.dumps({
            "decisions": len(records), "abbreviations": len(rows), "pre": pre["status"],
        }))
        blocks = bool(pre.get("blocks_final") or post.get("blocks_final"))
        return {
            "package_id": pkg,
            "cache_key": key,
            "schema_version": EXTRACTION_SCHEMA_VERSION,
            "stored_items": len(stored),
            "template_nodes": len(tree),
            "contracts": {k: v.to_dict() for k, v in contracts.items()},
            "llm_called": llm_called,
            "population_records": records,
            "decisions": decisions,
            "abbreviations": rows,
            "abbreviation_qa": abbr["qa"],
            "pre_generation": pre,
            "post_generation": post,
            "final_status": "BLOCKED" if blocks else "REVIEW_REQUIRED",
            "store_path": store_path,
        }
    finally:
        store.close()
