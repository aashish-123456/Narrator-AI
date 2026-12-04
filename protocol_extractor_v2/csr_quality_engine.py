"""CSR quality findings. Scores do not populate, approve, or authorize a report.

A finding stays open until new evidence, a verified correction, or an authorized
decision is recorded. Fixture decisions stay labeled and are not clinical approval.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import csr_heading_match as heading_match
import csr_phase15_reviewer_authorization as phase15
import csr_section_review as section_review
import csr_tlf_render_v4 as tlf_render

RULE_VERSION = "CSR_QUALITY_ENGINE_V1"
ZERO_EVENT = re.compile(r"\b(zero events?|no deaths|no serious adverse)\b", re.I)
CLAIM_TOKEN = re.compile(r"\d+\s*/\s*\d+\s*\(\s*\d+(?:\.\d+)?\s*%\s*\)|\d+(?:\.\d+)?\s*%|\b\d+\s+years\b", re.I)
AGE_YEARS = re.compile(r"\b(\d+)\s+years\b", re.I)


def _now(stamp: str | None) -> str:
    if stamp:
        return stamp
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")


def _finding(**fields) -> dict:
    fields.setdefault("rule_version", RULE_VERSION)
    fields.setdefault("resolution", "OPEN")
    fields.setdefault("human_judgment_required", False)
    fields.setdefault("blocks_population", False)
    fields.setdefault("blocks_review", False)
    fields.setdefault("blocks_export", False)
    fields.setdefault("blocks_final_authorization", False)
    fields.setdefault("evidence_ids", [])
    return fields


def _ratio(numerator: int, denominator: int, *, exclusions: str, method: str, unresolved: list) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "exclusions": exclusions,
        "method": method,
        "unresolved": unresolved,
        "value": None if denominator == 0 else round(numerator / denominator, 4),
    }


def placement_duplicates(items) -> list[dict]:
    """Detect a repeated stable id inside one intended location."""
    _kept, dropped = tlf_render.unique_for_location(items)
    return dropped


def evaluate(sections: list[dict], evidence_rows: list[dict], ledger: dict | None = None, *, study_id: str, run_id: str, timestamp: str | None = None, placements: dict | None = None, inventory_order: list | None = None) -> dict:
    """Assess one study package. This never sets population or approval flags."""
    stamp = _now(timestamp)
    by_id = {row.get("evidence_id"): row for row in evidence_rows or []}
    findings: list[dict] = []
    trace_rows: list[dict] = []
    conflicts: list[dict] = []
    serial = 0

    def add(finding: dict) -> None:
        nonlocal serial
        serial += 1
        finding["finding_id"] = f"{run_id}-{serial:04d}"
        finding["study_id"] = study_id
        finding["run_id"] = run_id
        finding["executed_at"] = stamp
        findings.append(finding)

    ledger = ledger or section_review.new_ledger()
    chain = section_review.verify_ledger(ledger)
    if not chain.get("intact"):
        add(_finding(
            heading_id="", category="REVIEW_AUTHORIZATION", severity="CRITICAL",
            description="The review audit chain does not verify.",
            expected="Every event hash links to the previous event.",
            observed=chain.get("reason"),
            blocks_population=True, blocks_review=True, blocks_export=True, blocks_final_authorization=True,
            remediation="Restore the unaltered ledger. Do not rewrite a past event.",
            human_judgment_required=True,
        ))

    auth = phase15.auth_configuration_status()
    if not auth.get("operational"):
        add(_finding(
            heading_id="", category="REVIEW_AUTHORIZATION", severity="MAJOR",
            description="Authenticated review is not configured.",
            expected="An operational OIDC reviewer for evidence_identity_reviewer.",
            observed="BLOCKED_NOT_CONFIGURED",
            blocks_review=True, blocks_final_authorization=True,
            remediation="Configure production authentication before any real review decision.",
            human_judgment_required=True,
        ))

    order = [section.get("heading_number") for section in sections]
    expected = list(inventory_order or order)
    if len(sections) != 75 or order != expected:
        add(_finding(
            heading_id="", category="STRUCTURE", severity="CRITICAL",
            description="The assessed headings do not match the template inventory.",
            expected="75 headings in template order.",
            observed=f"{len(sections)} headings",
            blocks_population=True, blocks_export=True, blocks_final_authorization=True,
            remediation="Re-read the template inventory and assess every heading.",
        ))
    else:
        add(_finding(
            heading_id="", category="STRUCTURE", severity="INFO",
            description="All 75 template headings were assessed in inventory order.",
            expected="75", observed="75",
            remediation="None.",
        ))
    add(_finding(
        heading_id="", category="STRUCTURE", severity="INFO",
        description="Heading presence is not an ICH E3 compliance determination.",
        expected="A grounded regulatory checklist where the template defines one.",
        observed="NOT_VERIFIED",
        remediation="Do not treat this run as regulatory certification.",
    ))

    for location, items in (placements or {}).items():
        dropped = placement_duplicates(items)
        if dropped:
            add(_finding(
                heading_id=str(location), category="STRUCTURE", severity="MAJOR",
                description="The same table identity was repeated inside one intended location.",
                expected="One insertion for each evidence id in one location.",
                observed=", ".join(item.get("placement_id", "") for item in dropped),
                evidence_ids=[item.get("placement_id") for item in dropped],
                blocks_export=True, blocks_final_authorization=True,
                remediation="Keep the first instance. A second location, such as section 14, is a separate placement.",
            ))

    clinical_conflict_headings = []
    traceable_tokens = 0
    token_total = 0
    evidence_present = 0
    authenticated_current = 0
    for section in sections:
        heading_id = str(section.get("heading_number") or section.get("section_id") or "")
        title = section.get("heading_text") or ""
        selected = list(section.get("selected_evidence_ids") or [])
        status = section.get("population_status") or ""
        candidate = section.get("candidate_text") or ""
        kind = section.get("candidate_kind") or ""
        if section.get("accepted_for_population") or section.get("reviewer_approved"):
            add(_finding(
                heading_id=heading_id, category="REVIEW_AUTHORIZATION", severity="CRITICAL",
                description="A quality or draft path marked the section populated or approved.",
                expected="accepted_for_population false and reviewer_approved false.",
                observed=status,
                blocks_population=True, blocks_review=True, blocks_final_authorization=True,
                remediation="Clear the flag. A quality result cannot approve a section.",
                human_judgment_required=True,
            ))
        if status == "NOT_APPLICABLE":
            add(_finding(
                heading_id=heading_id, category="DOMAIN_SELECTION", severity="INFO",
                description="Non-applicability is recorded for this heading only and is not a clinical result.",
                expected="An explicit source statement scoped to this heading.",
                observed=", ".join(selected) or "(no evidence id)",
                evidence_ids=selected,
                remediation="Do not reuse this statement for another heading.",
            ))
        elif selected:
            evidence_present += 1
        else:
            add(_finding(
                heading_id=heading_id, category="EVIDENCE_COVERAGE", severity="MAJOR",
                description="No evidence was retrieved for this heading.",
                expected="Same-study source evidence, or an explicit non-applicability statement.",
                observed="missing",
                blocks_population=True, blocks_final_authorization=True,
                remediation="Retrieve the source or leave the heading unresolved. Do not write a zero-event result.",
                human_judgment_required=True,
            ))
        if ZERO_EVENT.search(candidate):
            add(_finding(
                heading_id=heading_id, category="EVIDENCE_COVERAGE", severity="CRITICAL",
                description="Candidate wording states a zero-event result.",
                expected="Missing evidence stays missing.",
                observed=candidate[:240],
                blocks_population=True, blocks_export=True, blocks_final_authorization=True,
                remediation="Remove the zero-event statement unless a source record explicitly establishes it.",
                human_judgment_required=True,
            ))
        if kind == "deterministic_wording":
            add(_finding(
                heading_id=heading_id, category="TRACEABILITY", severity="INFO",
                description="Candidate text is deterministic wording, not a model draft and not an approval.",
                expected="Model-generated text only when a local drafting call completed.",
                observed="deterministic_wording",
                remediation="Keep the wording labeled. Do not present it as reviewer-approved.",
            ))
        source_text = []
        ages = set()
        for evidence_id in selected:
            row = by_id.get(evidence_id)
            text = "" if row is None else (row.get("full_text") or row.get("text") or "")
            owner = "" if row is None else (row.get("study_id") or "")
            if row is None:
                support = "unsupported"
                add(_finding(
                    heading_id=heading_id, category="TRACEABILITY", severity="CRITICAL",
                    description="The evidence identifier does not resolve to a source record.",
                    expected="A stored source record.", observed=evidence_id,
                    evidence_ids=[evidence_id],
                    blocks_population=True, blocks_review=True, blocks_final_authorization=True,
                    remediation="Drop the identifier. Do not substitute another source.",
                ))
            elif owner and owner != study_id:
                support = "contradicted"
                add(_finding(
                    heading_id=heading_id, category="DOMAIN_SELECTION", severity="CRITICAL",
                    description="Selected evidence belongs to a different study.",
                    expected=study_id, observed=owner, evidence_ids=[evidence_id],
                    blocks_population=True, blocks_review=True, blocks_export=True, blocks_final_authorization=True,
                    remediation="Reject the foreign record.",
                    human_judgment_required=True,
                ))
            else:
                support = "supported"
                source_text.append(text)
                ages.update(AGE_YEARS.findall(text))
                if row.get("applicability") == "NOT_APPLICABLE" and str(row.get("heading_number") or "") != heading_id:
                    add(_finding(
                        heading_id=heading_id, category="DOMAIN_SELECTION", severity="CRITICAL",
                        description="A non-applicability statement was applied outside its source heading.",
                        expected=str(row.get("heading_number") or ""),
                        observed=heading_id, evidence_ids=[evidence_id],
                        blocks_population=True, blocks_final_authorization=True,
                        remediation="Keep the statement on the heading named by the source.",
                    ))
                import csr_post_extraction as post
                domain = (post.heading_contract(heading_id, title, section.get("parent_number") or "").get("domain") or "")
                labels = post._evidence_domains(post.normalize_evidence([row])[0])
                reason = "" if status == "NOT_APPLICABLE" else (post._constraint_failure(domain, labels) if domain else "")
                if reason:
                    add(_finding(
                        heading_id=heading_id, category="DOMAIN_SELECTION", severity="CRITICAL",
                        description="Selected evidence does not satisfy this heading's domain.",
                        expected=domain, observed=reason, evidence_ids=[evidence_id],
                        blocks_population=True, blocks_final_authorization=True,
                        remediation="Use evidence from the heading's domain. SAE-only evidence does not cover a general adverse-event heading.",
                        human_judgment_required=True,
                    ))
            footnote = "present" if row and "Footnote:" in text else ("absent" if row else "not_applicable")
            trace_rows.append({
                "study_id": study_id,
                "heading_id": heading_id,
                "heading": title,
                "evidence_id": evidence_id,
                "resolves": row is not None,
                "study_match": bool(row) and owner == study_id,
                "page": None if row is None else row.get("page_number"),
                "caption": None if row is None else row.get("title"),
                "footnote": footnote,
                "support": support,
                "candidate_kind": kind,
            })
            for item in heading_match.percentage_conflicts(text):
                add(_finding(
                    heading_id=heading_id, category="CLINICAL_RECONCILIATION", severity="MAJOR",
                    description="A source percentage does not match its numerator and denominator.",
                    expected="n/d within 0.05 percentage points of the stated percent.",
                    observed=item, evidence_ids=[evidence_id],
                    blocks_population=True, blocks_final_authorization=True,
                    remediation="Keep both the fraction and the stated percent visible. Do not replace either.",
                    human_judgment_required=True,
                ))
        if len(ages) > 1:
            clinical_conflict_headings.append(heading_id)
            conflicts.append({
                "heading_id": heading_id, "heading": title, "values": sorted(ages),
                "evidence_ids": selected, "resolution": "OPEN",
            })
            add(_finding(
                heading_id=heading_id, category="CLINICAL_RECONCILIATION", severity="CRITICAL",
                description="Source records state different values for the same baseline variable.",
                expected="One value, or an authorized resolution that cites both sources.",
                observed=" and ".join(sorted(ages)) + " years",
                evidence_ids=selected,
                blocks_population=True, blocks_review=True, blocks_final_authorization=True,
                remediation="Preserve every source value. Do not average or drop one.",
                human_judgment_required=True,
            ))
        joined = "\n".join(source_text)
        for token in CLAIM_TOKEN.findall(candidate):
            token_total += 1
            if token in joined or token.rstrip("%") in joined:
                traceable_tokens += 1
                claim_support = "supported"
            else:
                claim_support = "unsupported"
                add(_finding(
                    heading_id=heading_id, category="TRACEABILITY", severity="MAJOR",
                    description="Candidate wording contains a number that is not in the selected source text.",
                    expected="Every stated number appears in the selected evidence.",
                    observed=token, evidence_ids=selected,
                    blocks_population=True, blocks_final_authorization=True,
                    remediation="Remove the number or cite the source that contains it.",
                    human_judgment_required=True,
                ))
            trace_rows.append({
                "study_id": study_id, "heading_id": heading_id, "heading": title,
                "evidence_id": "", "resolves": False, "study_match": False,
                "page": None, "caption": None, "footnote": "not_applicable",
                "support": claim_support, "candidate_kind": kind, "claim_token": token,
            })
        decision = None
        for event in ledger.get("events") or []:
            if event.get("section_id") == section.get("section_id") and event.get("persisted"):
                decision = event
        if decision is None:
            continue
        if decision.get("synthetic_fixture"):
            add(_finding(
                heading_id=heading_id, category="REVIEW_AUTHORIZATION", severity="INFO",
                description="The current decision is a synthetic fixture and is not an authenticated approval.",
                expected="An authenticated production reviewer when a real decision is required.",
                observed=decision.get("reviewer_identity"),
                remediation="Do not treat the fixture as clinical approval.",
            ))
        if decision.get("approves_csr") or decision.get("accepted_for_population"):
            add(_finding(
                heading_id=heading_id, category="REVIEW_AUTHORIZATION", severity="CRITICAL",
                description="A section decision attempted to authorize the CSR or populate the section.",
                expected="Section scope only.",
                observed=decision.get("action"),
                blocks_population=True, blocks_final_authorization=True,
                remediation="Keep the decision section-scoped.",
            ))
        item_hashes = section.get("review_hashes") or {}
        current_candidate = item_hashes.get("candidate_hash")
        current_evidence = item_hashes.get("evidence_hash")
        if current_candidate and current_evidence and (
            decision.get("candidate_hash") != current_candidate or decision.get("evidence_hash") != current_evidence
        ):
            add(_finding(
                heading_id=heading_id, category="REVIEW_AUTHORIZATION", severity="CRITICAL",
                description="The review decision is stale because the candidate or evidence version changed.",
                expected=decision.get("evidence_hash"),
                observed=current_evidence,
                evidence_ids=list(decision.get("evidence_ids") or []),
                blocks_review=True, blocks_population=True, blocks_final_authorization=True,
                remediation="Preserve the prior decision and require a new decision for the new version.",
                human_judgment_required=True,
            ))
        elif decision.get("reviewer_authenticated") and decision.get("action") == "APPROVE_SECTION_SCOPE":
            authenticated_current += 1

    add(_finding(
        heading_id="", category="CLINICAL_RECONCILIATION", severity="INFO",
        description="Source tables state rates and counts. They do not define an analysis population, visit window, or assessment date.",
        expected="A source definition before those claims are treated as reconciled.",
        observed="not stated in the synthetic fixture",
        remediation="Do not infer a population or treat separate AE and SAE rates as one reconciled result.",
        human_judgment_required=True,
    ))
    rejected_foreign = [
        row.get("evidence_id") for row in evidence_rows
        if row.get("study_id") and row.get("study_id") != study_id
        and row.get("evidence_id") not in {item for section in sections for item in (section.get("selected_evidence_ids") or [])}
    ]
    if rejected_foreign:
        add(_finding(
            heading_id="", category="DOMAIN_SELECTION", severity="INFO",
            description="Foreign-study evidence was not selected.",
            expected="No selected record from another study.",
            observed=", ".join(rejected_foreign),
            evidence_ids=rejected_foreign,
            remediation="Keep the foreign record out of every heading.",
        ))

    critical = [item for item in findings if item["severity"] == "CRITICAL"]
    major = [item for item in findings if item["severity"] == "MAJOR"]
    blocking = {"AUDIT" if "audit chain" in item["description"] else item["category"] for item in critical}
    integrity = {"REVIEW_AUTHORIZATION", "DOMAIN_SELECTION", "EVIDENCE_COVERAGE", "TRACEABILITY"}
    if any(item["severity"] == "CRITICAL" and item["category"] in integrity and "baseline" not in item["description"] for item in critical):
        overall = "BLOCKED"
    elif critical or major or not auth.get("operational"):
        overall = "REVIEW_REQUIRED"
    else:
        overall = "READY_FOR_AUTHORIZED_REVIEW"
    not_applicable = sum(1 for section in sections if section.get("population_status") == "NOT_APPLICABLE")
    summary = {
        "rule_version": RULE_VERSION,
        "run_id": run_id,
        "study_id": study_id,
        "executed_at": stamp,
        "overall": overall,
        "submission_ready": False,
        "clinical_approval": False,
        "accepted_for_population": False,
        "final_csr_authorized": False,
        "oncology_csr_status": "REVIEW_REQUIRED",
        "synthetic_fixture": True,
        "authentication": "BLOCKED_NOT_CONFIGURED" if not auth.get("operational") else "CONFIGURED",
        "model_calls": {"drafting": "NOT_RUN", "extraction": "NOT_RUN", "embeddings": "NOT_RUN"},
        "browser": "NOT_RUN",
        "critical_count": len(critical),
        "major_count": len(major),
        "critical_findings_visible": True,
        "not_applicable_counted_as_clinical_results": False,
        "scores": {
            "heading_coverage": _ratio(len(sections) if order == expected else 0, 75, exclusions="none", method="Assessed template headings divided by 75.", unresolved=[]),
            "evidence_coverage": _ratio(evidence_present + not_applicable, 75, exclusions="NOT_APPLICABLE is counted as scoped, not as a clinical result.", method="Headings with resolved same-study evidence, plus explicit non-applicability, divided by 75.", unresolved=[section.get("heading_number") for section in sections if not section.get("selected_evidence_ids") and section.get("population_status") != "NOT_APPLICABLE"]),
            "claim_traceability": _ratio(traceable_tokens, token_total, exclusions="Tokens that are not numeric are not claims.", method="Numeric candidate tokens found in selected source text, divided by numeric candidate tokens. A zero denominator is not a pass.", unresolved=[]),
            "clinical_consistency": _ratio(max(evidence_present - len(set(clinical_conflict_headings)), 0), evidence_present, exclusions="NOT_APPLICABLE headings are excluded.", method="Headings with selected evidence and one baseline value, divided by headings with selected evidence.", unresolved=clinical_conflict_headings),
            "structural_integrity": _ratio(1 if len(sections) == 75 and order == expected else 0, 1, exclusions="ICH E3 compliance is NOT_VERIFIED and is not in this ratio.", method="Template heading count and order match.", unresolved=[]),
            "review_audit_readiness": _ratio(1 if chain.get("intact") else 0, 1, exclusions="Fixture decisions are not authenticated approvals.", method="Audit chain verifies. Stale and fixture decisions stay listed as findings.", unresolved=[]),
            "validated_clinical_results": _ratio(authenticated_current, max(len(sections) - not_applicable, 0), exclusions="NOT_APPLICABLE headings are excluded. Fixture decisions are excluded.", method="Current authenticated section approvals divided by headings that are not explicitly non-applicable.", unresolved=clinical_conflict_headings),
        },
        "audit_chain": chain,
        "blocking_categories": sorted(blocking),
    }
    return {
        "summary": summary,
        "findings": findings,
        "traceability": trace_rows,
        "conflicts": conflicts,
        "sections": [{
            "heading_id": section.get("heading_number"),
            "heading": section.get("heading_text"),
            "population_status": section.get("population_status"),
            "evidence_ids": section.get("selected_evidence_ids") or [],
            "candidate_kind": section.get("candidate_kind"),
            "accepted_for_population": False,
            "reviewer_approved": False,
            "approves_csr": False,
        } for section in sections],
    }


def render_quality_dashboard(report: dict | None = None) -> None:
    """Show engine output on the existing Review page. No login is invented."""
    import streamlit as st

    st.warning("Quality results from a synthetic fixture are test artifacts. They are not clinical validation and they do not authorize a CSR.")
    if not report:
        st.info("No quality report is loaded. Production authentication remains BLOCKED_NOT_CONFIGURED when OIDC is not operational. Browser verification of this panel is separate from the engine run.")
        return
    summary = report.get("summary") or {}
    st.markdown(f"**Overall:** {summary.get('overall')}")
    st.caption("This status does not set population eligibility and does not approve the CSR.")
    critical = [item for item in report.get("findings") or [] if item.get("severity") in {"CRITICAL", "MAJOR"}]
    st.dataframe(
        [{"id": item.get("finding_id"), "heading": item.get("heading_id"), "severity": item.get("severity"), "category": item.get("category"), "description": item.get("description"), "resolution": item.get("resolution")} for item in critical],
        use_container_width=True,
    )
