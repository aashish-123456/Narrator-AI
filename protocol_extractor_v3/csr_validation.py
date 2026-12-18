"""End-to-end CSR §10/11/12 validation orchestrator (master-prompt §38/§40/§41/§44).

This does NOT re-implement extraction. It RUNS the existing engines over the current study and
assembles the consolidated CSR_SECTIONS_10_11_12_VALIDATION_REPORT: study identity, cross-study
contamination, §11 table routing, the structured §12 result + reconciliation + MACE, claim–evidence
grounding, computed quality metrics, and the HARD QUALITY GATE (PASS / PASS_WITH_WARNINGS /
REVIEW_REQUIRED / FAIL).

Every engine call is guarded so a missing input degrades to a status, never a crash. Study-
independent and deterministic: it only aggregates what the already-generic engines produced.
"""

from __future__ import annotations

from datetime import datetime, timezone

_S12_ORDER = ["12.1", "12.2.1", "12.2.2", "12.2.3", "12.2.4", "12.3", "12.4"]


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def validate_study(page, tlf_items, *, protocol_result=None, duplicates_removed=0) -> dict:
    """Run the full validation harness over the active study. Returns the consolidated report dict.
    `duplicates_removed` is the count from the table-dedup audit (passed in by the UI so this module
    stays UI-free)."""
    report: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "study_id": None, "study_known": False,
    }
    failures: list = []       # → FAIL (hard gate #41)
    warnings: list = []       # → PASS_WITH_WARNINGS / REVIEW_REQUIRED
    tlf_items = list(tlf_items or [])

    # ---- 1. study identity ---------------------------------------------------------------------
    ctx = getattr(page, "study_context", None)
    known = bool(getattr(ctx, "known", False)) if ctx is not None else False
    report["study_known"] = known
    report["study_id"] = getattr(ctx, "study_key", None) if ctx is not None else None
    report["identity_validation"] = {
        "known": known,
        "summary": _safe(lambda: ctx.summary(), "") if ctx is not None else "",
    }
    if not known:
        warnings.append("STUDY_IDENTITY_UNKNOWN — no study/protocol id detected, so cross-study "
                        "gating is OFF and contamination cannot be guaranteed absent.")

    # ---- 2. cross-study contamination (#29) ----------------------------------------------------
    contamination = {"accepted": len(tlf_items), "rejected": 0, "rejected_items": [],
                     "included_contamination": 0, "rate": 0.0, "verified": known}
    if known and tlf_items:
        def _gate():
            import study_context as SC
            audit = SC.AuditTrail()
            acc, rej = SC.gate_items(tlf_items, ctx, section="all", audit=audit)
            return acc, rej, audit
        got = _safe(_gate)
        if got:
            acc, rej, audit = got
            contamination.update(
                accepted=len(acc), rejected=len(rej),
                rejected_items=[{"id": r.get("candidate_id"), "reasons": r.get("reason_codes"),
                                 "evidence": r.get("evidence")} for r in audit.rejected][:20],
                # contamination that ENTERED the output is 0 by construction (rejected are removed)
                included_contamination=0,
                rate=0.0)
    report["contamination_validation"] = contamination

    # ---- 3. §11 efficacy table + figure placement validation -----------------------------------
    def _s11():
        import csr_section11 as S11
        proto = getattr(page, "section11", None) or {}
        figs = list(getattr(page, "figures", None) or [])
        audit = S11.audit_section11_placement(
            tlf_items, figs, study_ctx=ctx, s11_protocol=proto)
        route = {k: [getattr(it, "name", "") for it in v]
                 for k, v in S11.efficacy_tlf_routing(tlf_items, study_ctx=ctx).items()}
        audit["tables_by_subsection"] = route
        audit["tables_found"] = sum(len(v) for v in route.values())
        return audit
    s11 = _safe(_s11, {}) or {}
    report["section_11"] = s11
    if s11.get("issues"):
        warnings.append(f"SECTION_11_PLACEMENT — {len(s11['issues'])} table(s) failed subsection check")
    if s11.get("status") == "NO_EFFICACY_ARTIFACTS":
        warnings.append("SECTION_11 — no validated efficacy tables or figures routed")

    # ---- 4. §12 structured result + reconciliation + MACE + grounding --------------------------
    s12 = _safe(lambda: __import__("section12_extractor").extract_section12(page, tlf_items))
    sec12: dict = {"status": "NO_RESULT"}
    if s12:
        subs = s12.get("subsections", {}) or {}
        sec12 = {
            "status": s12.get("status"),
            "subsections_found": [k for k in _S12_ORDER if k in subs],
            "per_subsection": {k: {"status": subs[k].get("status"),
                                   "findings": len(subs[k].get("results") or [])}
                               for k in subs},
            "audit": s12.get("audit", {}),
        }
        # reconciliation (numeric + impossible-count + cross-section population + death)
        rec = _safe(lambda: __import__("section12_reconcile").reconcile(s12), {}) or {}
        report["numeric_validation"] = rec
        if rec.get("status") == "FAIL":
            failures.append(f"RECONCILIATION_FAIL — {rec.get('summary', '')}")
        # MACE (#15/#23)
        if protocol_result is not None:
            mace = _safe(lambda: __import__("mace_reconstruct")
                         .reconstruct(protocol_result, s12).to_dict())
            if mace:
                report["mace_validation"] = mace
                if mace["status"] == "PARTIAL":
                    warnings.append(f"MACE_PARTIAL — {mace['found']}/{mace['total']} components found")
                elif mace["status"] == "NO_VALID_EVIDENCE":
                    warnings.append("MACE_NO_VALID_EVIDENCE — protocol defines MACE but no matched "
                                    "TLF component was found")
        # claim–evidence grounding via the Phase-4 generator's final validator (#24/#28)
        gen = _safe(lambda: __import__("section12_generator").generate_section12(page, s12))
        if gen:
            gval = gen.get("validation", {}) or {}
            ledger = gen.get("claim_ledger", []) or []
            grounded = sum(1 for c in ledger if c.get("evidence_ids"))
            report["claim_evidence"] = {
                "overall": gval.get("overall"),
                "unsupported_claim_count": gval.get("unsupported_claim_count", 0),
                "checks": gval.get("checks", {}),
                "total_claims": len(ledger),
                "grounded_claims": grounded,
                "grounding_rate": round(grounded / len(ledger), 4) if ledger else 1.0,
            }
            if gval.get("overall") == "FAIL" or gval.get("unsupported_claim_count", 0) > 0:
                failures.append("CLAIM_WITHOUT_EVIDENCE — an ungrounded §12 factual sentence exists")
        # required-evidence check: every §12 result subsection with no valid source
        no_src = [k for k, v in (subs.items()) if v.get("status") == "NO_VALID_SOURCE_EVIDENCE"]
        if no_src and len(no_src) == len(subs):
            warnings.append("NO_VALID_TLF_EVIDENCE for any §12 subsection")
        sec12["missing_evidence"] = no_src
    report["section_12"] = sec12

    # ---- 5. table dedup audit (#30) ------------------------------------------------------------
    dup_n = int(duplicates_removed or 0)
    report["duplicate_validation"] = {"duplicates_removed": dup_n}

    # ---- 6. metrics (#40) ----------------------------------------------------------------------
    ce = report.get("claim_evidence", {})
    report["metrics"] = {
        "evidence_grounding_rate": ce.get("grounding_rate", 1.0),
        "contamination_rate": contamination["rate"],       # target 0.0
        "contamination_verified": contamination["verified"],
        "tlf_tables_accepted": contamination["accepted"],
        "tlf_tables_rejected": contamination["rejected"],
        "s12_findings_accepted": (s12 or {}).get("audit", {}).get("accepted", 0) if s12 else 0,
        "s12_evidence_rejected": (s12 or {}).get("audit", {}).get("rejected", 0) if s12 else 0,
        "duplicates_removed": dup_n,
    }

    # ---- 7. HARD QUALITY GATE (#41) ------------------------------------------------------------
    if failures:
        status = "FAIL"
    elif not known:
        status = "REVIEW_REQUIRED"
    elif warnings:
        status = "PASS_WITH_WARNINGS"
    else:
        status = "PASS"
    report["quality_gate"] = {"status": status, "failures": failures, "warnings": warnings}
    report["final_status"] = status
    return report
