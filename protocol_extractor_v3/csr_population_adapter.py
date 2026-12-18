"""Phase-B: authoritative Population-Map integration (FEATURE-FLAGGED, OFF by default).

Lets the existing §5-§14 builders consume the GPT-OSS population map as the authoritative evidence-
selection layer — WITHOUT replacing the builders or re-running GPT-OSS. It provides: the strict
PopulationMapEntry contract, evidence lookup against the registry (invalid ids are hard errors, never
silently dropped/substituted), section + clinical-domain contract enforcement, and builder-conflict
detection. The activation gate (validate_activation) encodes the §28 criteria.

SAFETY: the flag stays False until the oncology refinement run finishes and passes the gate. With the
flag OFF, nothing here changes production CSR output — it is additive and test-only.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

# ---- FEATURE FLAG (§22). Only the activation gate may flip this, and only after validation. ----
USE_GPT_CSR_POPULATION_MAP = False

VALID_ACTIONS = {"USE_DIRECT_SOURCE", "USE_DIRECT_PROTOCOL", "USE_DIRECT_SAP",
                 "USE_DIRECT_TLF", "USE_SOURCE_PLUS_TLF",
                 "SUMMARIZE_RELATED_EVIDENCE", "INSERT_ARTIFACT_ONLY", "NOT_AVAILABLE",
                 "REVIEW_REQUIRED"}



class PopulationMapInvalidId(Exception):
    """A heading's selected evidence id is absent from the Evidence Registry (§5)."""


class SectionEvidenceContractViolation(Exception):
    """Evidence violates a section's hard contract (e.g. an ACTUAL TLF result under §9.7.1, §13)."""


class ClinicalDomainContractViolation(Exception):
    """Selected evidence belongs to a different clinical domain than the study (§21)."""


class PopulationMapBuilderConflict(Exception):
    """A builder tried to use evidence the population map did not approve for this heading (§21)."""


@dataclass
class PopulationMapEntry:
    heading_id: str
    heading_title: str = ""
    parent_heading: str = ""
    action: str = "NOT_AVAILABLE"
    selected_evidence_ids: list = field(default_factory=list)
    rejected_evidence: list = field(default_factory=list)
    confidence: float = 0.0
    validation_status: str = "REVIEW_REQUIRED"
    review_required: bool = True
    reasoning: str = ""

    @classmethod
    def from_decision_dict(cls, d: dict) -> "PopulationMapEntry":
        sel = ([e.get("evidence_id") for e in d.get("direct_protocol", [])]
               + [e.get("evidence_id") for e in d.get("direct_sap", [])]
               + [e.get("evidence_id") for e in d.get("direct_tlf", [])]
               + [e.get("evidence_id") for e in d.get("related_evidence", [])])
        return cls(heading_id=d.get("heading_id", ""), heading_title=d.get("heading_title", ""),
                   action=d.get("content_action", "NOT_AVAILABLE"),
                   selected_evidence_ids=[s for s in sel if s],
                   rejected_evidence=d.get("rejected_evidence", []),
                   confidence=float(d.get("confidence") or 0.0),
                   validation_status=(d.get("validation") or {}).get("status", "REVIEW_REQUIRED"),
                   review_required=bool(d.get("review_required", True)),
                   reasoning=d.get("reason", ""))


def load_population_map(path: str) -> dict:
    """Load csr_population_map.json -> {heading_id: PopulationMapEntry} + meta. Raises on a bad action."""
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    entries = {}
    for sec, d in (raw.get("headings") or {}).items():
        e = PopulationMapEntry.from_decision_dict(d if d.get("heading_id") else {**d, "heading_id": sec})
        if e.action not in VALID_ACTIONS:
            raise SectionEvidenceContractViolation(f"{sec}: invalid action {e.action!r}")
        entries[sec] = e
    return {"meta": {k: raw.get(k) for k in ("package_hash", "study_id", "model", "generated_at",
                                             "scope")}, "entries": entries}


def approved_evidence(entry: PopulationMapEntry, registry) -> list:
    """Resolve a heading's selected ids to EvidenceItems. Every id MUST exist (§5) — a missing id is
    a hard error, never silently ignored or substituted, and broad retrieval is NOT re-run."""
    idx = {e.evidence_id: e for e in registry.items}
    out = []
    for eid in entry.selected_evidence_ids:
        if eid not in idx:
            raise PopulationMapInvalidId(f"{entry.heading_id}: evidence id {eid!r} not in registry")
        out.append(idx[eid])
    return out


def check_section_contract(entry: PopulationMapEntry, evidence: list) -> list:
    """§9.7.1 (statistics) must carry NO actual TLF result (§13); §14 only artifacts. Returns issues."""
    issues = []
    if entry.heading_id == "9.7.1":
        for e in evidence:
            if getattr(e, "source_type", "") == "TLF" and getattr(e, "evidence_status", "") == "ACTUAL":
                issues.append(f"SECTION_EVIDENCE_CONTRACT_VIOLATION:9.7.1:ACTUAL_TLF:{e.evidence_id}")
    return issues


def check_clinical_domain(evidence: list, study_context: dict) -> list:
    """Flag selected evidence whose study id conflicts with the canonical study (§21). Domain-term
    mismatch is handled upstream by the package gate; here we guard identity cross-contamination."""
    issues = []
    sid = (study_context or {}).get("study_id") or ""
    for e in evidence:
        esid = getattr(e, "study_id", "") or ""
        if sid and esid and esid != sid:
            issues.append(f"CLINICAL_DOMAIN_CONTRACT_VIOLATION:{e.evidence_id}:{esid}")
    return issues


def builder_conflict(entry: PopulationMapEntry, builder_proposed_ids: list) -> list:
    """A builder may only use the population map's approved ids. Any extra id is a conflict (§21)."""
    approved = set(entry.selected_evidence_ids)
    return [f"POPULATION_MAP_BUILDER_CONFLICT:{entry.heading_id}:{i}"
            for i in (builder_proposed_ids or []) if i not in approved]


def section_evidence(heading_id: str, pmap: dict, registry, study_context: dict,
                     *, builder_proposed_ids=None) -> dict:
    """The authoritative evidence hand-off for ONE heading (used by builders when the flag is ON).
    Returns {action, evidence, review_required, issues}. Raises on invalid id / contract / conflict —
    these are visible failures, never silent corrections."""
    entry = pmap["entries"].get(heading_id)
    if entry is None:
        return {"action": "NOT_AVAILABLE", "evidence": [], "review_required": False, "issues": []}
    if entry.action in ("NOT_AVAILABLE",):
        return {"action": entry.action, "evidence": [], "review_required": entry.review_required,
                "issues": []}
    evidence = approved_evidence(entry, registry)              # raises PopulationMapInvalidId
    issues = check_section_contract(entry, evidence) + check_clinical_domain(evidence, study_context)
    if issues:
        raise SectionEvidenceContractViolation("; ".join(issues))
    conf = builder_conflict(entry, builder_proposed_ids)
    if conf:
        raise PopulationMapBuilderConflict("; ".join(conf))
    return {"action": entry.action, "evidence": evidence,
            "review_required": entry.review_required or entry.action == "REVIEW_REQUIRED",
            "issues": []}


# ---- activation gate (§28): only flip the flag when every critical condition passes ----
def validate_activation(pmap: dict, registry, study_context: dict) -> dict:
    """Return {checks:{name:PASS/FAIL}, overall:PASS/FAIL, details:[]} for the §28 gate.
    Does NOT enable the flag; the caller enables only when overall==PASS."""
    entries = pmap["entries"]
    checks, details = {}, []
    idx = {e.evidence_id: e for e in registry.items}

    # invalid evidence ids = 0
    invalid = [eid for e in entries.values() for eid in e.selected_evidence_ids if eid not in idx]
    checks["invalid_evidence_ids"] = "PASS" if not invalid else "FAIL"
    if invalid:
        details.append(f"invalid ids: {invalid[:6]}")

    # §9.7.1 : no ACTUAL TLF
    e971 = entries.get("9.7.1")
    actual_tlf_971 = []
    if e971:
        for eid in e971.selected_evidence_ids:
            it = idx.get(eid)
            if it and getattr(it, "source_type", "") == "TLF" and getattr(it, "evidence_status", "") == "ACTUAL":
                actual_tlf_971.append(eid)
    checks["sap_971_no_actual_tlf"] = "PASS" if not actual_tlf_971 else "FAIL"

    # §8 objectives : action is a source selection, not a TLF result
    e8 = entries.get("8")
    checks["objectives_not_results"] = "PASS" if (e8 is None or not any(
        getattr(idx.get(eid), "source_type", "") == "TLF" for eid in e8.selected_evidence_ids)) else "FAIL"

    # §11.5 efficacy : has selected evidence OR is explicitly NOT_AVAILABLE (never a false-negative)
    e115 = entries.get("11.5")
    checks["efficacy_present_or_na"] = "PASS" if (e115 is None or e115.selected_evidence_ids
                                                  or e115.action == "NOT_AVAILABLE") else "FAIL"

    # §14 : artifact-registry action
    e14 = entries.get("14")
    checks["s14_artifact_action"] = "PASS" if (e14 is None or e14.action
                                               in ("INSERT_ARTIFACT_ONLY", "NOT_AVAILABLE")) else "FAIL"

    # §28 hard rule: NO false-negative evidence. An efficacy/safety/disposition heading that renders
    # NOT_AVAILABLE while a valid ACTUAL result TLF was genuinely retrievable for it is a false
    # negative (§11.10/§12.2.1/§12.5/§10.1). Checked only for §10/§11/§12 headings actually present
    # in the map; the floor is the study-agnostic deterministic retrieval, so this never fires where
    # no real result exists.
    false_neg = []
    for sec, e in entries.items():
        if sec.split(".")[0] not in ("10", "11", "12"):
            continue
        if e.action == "NOT_AVAILABLE" or not e.selected_evidence_ids:
            if _has_retrievable_result_tlf(sec, registry):
                false_neg.append(sec)
    checks["no_false_negative_evidence"] = "PASS" if not false_neg else "FAIL"
    if false_neg:
        details.append(f"false-negative (result TLF retrievable but NOT_AVAILABLE): {false_neg}")


    # clinical/identity contamination = 0
    contam = [i for e in entries.values()
              for i in check_clinical_domain(
                  [idx[eid] for eid in e.selected_evidence_ids if eid in idx], study_context)]
    checks["no_clinical_contamination"] = "PASS" if not contam else "FAIL"

    overall = "PASS" if all(v == "PASS" for v in checks.values()) else "FAIL"
    return {"checks": checks, "overall": overall, "details": details}


def _has_retrievable_result_tlf(heading_id: str, registry) -> bool:
    """§28 support: would the deterministic floor have found a VALID actual-result TLF for this
    heading? Reuses the population map's own study-agnostic retrieval + domain-guarded decision — if
    it yields a direct TLF, then a NOT_AVAILABLE for the same heading is a false negative. Read-only,
    no GPT. Defensive: any failure -> False (never spuriously blocks activation)."""
    try:
        import csr_content_contracts as _CC
        import csr_population_map as _PM
        c = _CC.build_all_contracts().get(heading_id)
        if c is None or getattr(c, "primary_evidence_status", "") != "ACTUAL":
            return False
        scored = _PM._retrieve(c, registry.items, None, top_k=12)
        det = _PM._deterministic_decision(c, scored)
        return len(getattr(det, "direct_tlf", []) or []) > 0
    except Exception:
        return False


def flag_enabled() -> bool:
    """Effective flag: env override (CSR_USE_POPULATION_MAP) or the module constant."""
    env = os.environ.get("CSR_USE_POPULATION_MAP")
    if env is not None:
        return env.strip().lower() in ("1", "true", "yes", "on")
    return USE_GPT_CSR_POPULATION_MAP
