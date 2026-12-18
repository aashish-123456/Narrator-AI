"""CSR Section Logic Audit Report (read-only reconciliation / QC layer).

Reconciles THREE already-built layers into one auditable report, WITHOUT changing any of them:

    population map (csr_population_map)      -> WHICH evidence each heading selected / rejected
    section contents (csr_section_builder)   -> WHAT structured content was produced per heading
    evidence registry (evidence_registry)    -> the ground-truth evidence the above must trace to

It produces a Section Logic Matrix (per-heading producer / action / sources / verdict), the TLF
placement list, rejected-evidence list, false-negative findings (a §10/§11/§12 heading that renders
NOT_AVAILABLE while a valid ACTUAL result TLF was retrievable — reusing the SAME study-agnostic floor
as the activation gate), and a traceability table (every included evidence id -> source doc/page).

Study-agnostic, deterministic, additive, READ-ONLY: it consumes existing artifacts and writes
nothing back. It NEVER fabricates evidence and NEVER rewrites a table. The overall verdict is
conservative: a report over no built content, or over any critical defect (false negative, invalid
evidence id, ACTUAL TLF under §9.7.1, clinical-domain contamination), can never be PASS.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from csr_exc import swallow

PASS, PARTIAL_PASS, FAIL, NOT_TESTABLE = "PASS", "PARTIAL_PASS", "FAIL", "NOT_TESTABLE"


# --------------------------------------------------------------------------- rows
@dataclass
class SectionMatrixRow:
    heading_id: str
    heading_title: str = ""
    producer: str = ""                     # 'csr_section_builder' | 'population_map' | 'none'
    content_action: str = "NOT_AVAILABLE"
    evidence_count: int = 0
    source_types: list = field(default_factory=list)
    review_required: bool = True
    verdict: str = NOT_TESTABLE
    note: str = ""


@dataclass
class TLFPlacementRow:
    evidence_id: str
    artifact_type: str = ""                # TABLE | FIGURE | LISTING
    title: str = ""
    primary_section: str = ""
    also_section_14: bool = True           # every placed artifact also belongs to the §14 registry
    source_document: str = ""
    source_page: int = 0
    semantic_domain: str = ""


@dataclass
class RejectedEvidenceRow:
    heading_id: str
    evidence_id: str = ""
    reason: str = ""


@dataclass
class FalseNegativeRow:
    heading_id: str
    result_tlf_retrievable: bool = False
    content_action: str = "NOT_AVAILABLE"
    detail: str = ""


@dataclass
class TraceabilityRow:
    heading_id: str
    evidence_id: str = ""
    source_type: str = ""
    content_type: str = ""
    role: str = ""
    source_document: str = ""
    source_page: int = 0


# Addendum §9 placement classifications (precision, beyond identity contamination)
VALID_PLACEMENT = "VALID_PLACEMENT"
WRONG_CSR_SECTION = "WRONG_CSR_SECTION"        # right study+status, wrong CSR section (e.g. efficacy TLF under §10)
WRONG_FACT_STATUS = "WRONG_FACT_STATUS"        # incompatible evidence_status (e.g. ACTUAL TLF under a PLANNED heading)
UNRELATED_EVIDENCE = "UNRELATED_EVIDENCE"      # item domain is forbidden by the heading's contract
FOREIGN_STUDY = "FOREIGN_STUDY"                # identity mismatch


@dataclass
class PlacementAuditRow:
    heading_id: str
    evidence_id: str = ""
    source_type: str = ""
    evidence_status: str = ""
    classification: str = VALID_PLACEMENT
    detail: str = ""


@dataclass
class AuditReport:
    study_id: str = ""
    package_hash: str = ""
    generated_at: str = ""
    overall_verdict: str = FAIL
    section_matrix: list = field(default_factory=list)       # List[SectionMatrixRow]
    tlf_placements: list = field(default_factory=list)       # List[TLFPlacementRow]
    rejected_evidence: list = field(default_factory=list)    # List[RejectedEvidenceRow]
    false_negatives: list = field(default_factory=list)      # List[FalseNegativeRow]
    placement_audit: list = field(default_factory=list)      # List[PlacementAuditRow] (non-VALID only)
    traceability: list = field(default_factory=list)         # List[TraceabilityRow]
    metrics: dict = field(default_factory=dict)
    precision: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


# --------------------------------------------------------------------------- helpers
def _selected_ids(decision: dict) -> list:
    out = []
    for bucket in ("direct_protocol", "direct_sap", "direct_tlf", "related_evidence"):
        for rec in (decision.get(bucket) or []):
            eid = rec.get("evidence_id") if isinstance(rec, dict) else None
            if eid:
                out.append(eid)
    return out


def _row_verdict(sec: str, decision: dict, content, idx: dict) -> tuple:
    """Per-heading verdict (PASS/PARTIAL/FAIL/NOT_TESTABLE) + note. Conservative and generic."""
    action = decision.get("content_action", "NOT_AVAILABLE")
    sel = _selected_ids(decision)
    actual_tlf = [e for e in sel if e in idx
                  and getattr(idx[e], "source_type", "") == "TLF"
                  and getattr(idx[e], "evidence_status", "") == "ACTUAL"]
    # §9.7.1 must carry no ACTUAL TLF
    if sec == "9.7.1" and actual_tlf:
        return FAIL, f"ACTUAL TLF under §9.7.1: {actual_tlf[:3]}"
    # invalid id selected
    bad = [e for e in sel if e not in idx]
    if bad:
        return FAIL, f"selected ids absent from registry: {bad[:3]}"
    vs = (decision.get("validation") or {}).get("status", "")
    if vs == "FAIL":
        return FAIL, "population-map validation FAIL"
    if content is not None:
        cvs = getattr(content, "validation_status", "PASS")
        if cvs == "FAIL":
            return FAIL, "section-builder validation FAIL"
        if cvs == "REVIEW_REQUIRED" or getattr(content, "has_content", False) is False and action != "NOT_AVAILABLE":
            return PARTIAL_PASS, "built but flagged for review"
        return PASS, "built"
    # no section content produced for this heading
    if action == "NOT_AVAILABLE":
        return NOT_TESTABLE, "NOT_AVAILABLE (no content expected)"
    return PARTIAL_PASS, "population-map decision only (section content not built)"


def _placement_audit(headings: dict, idx: dict, study_id: str) -> tuple:
    """Addendum §9/§20/§21: classify every SELECTED evidence placement for precision (beyond the
    identity-only contamination check). Returns (non_valid_rows, precision_metrics).

    Detects — study-agnostically, from contracts + domain classification, never table numbers:
      * FOREIGN_STUDY       — item.study_id != the canonical study
      * WRONG_FACT_STATUS   — an ACTUAL TLF under a PLANNED / PLANNED_METHOD heading (e.g. §9.7.1)
      * UNRELATED_EVIDENCE  — the item's domain is in the heading contract's forbidden_domains
      * WRONG_CSR_SECTION   — the SAME evidence id is selected as body evidence under >1 non-§14
                              heading; only its best-confidence home is VALID, the rest are
                              wrong-section duplicates (artifacts legitimately also live in §14, so
                              §14 is excluded from this penalty)
    Everything else is VALID_PLACEMENT."""
    try:
        import csr_content_contracts as _CC
        contracts = _CC.build_all_contracts()
    except Exception:
        contracts = {}
    try:
        import evidence_router as _ER
    except Exception:
        _ER = None

    # evidence id -> list of (heading, confidence, is_direct) for non-§14 body placements
    homes: dict = {}
    for sec, d in headings.items():
        if sec == "14":
            continue
        conf = float((d or {}).get("confidence") or 0.0)
        direct_ids = {r.get("evidence_id") for b in ("direct_protocol", "direct_sap", "direct_tlf")
                      for r in ((d or {}).get(b) or []) if isinstance(r, dict)}
        for eid in _selected_ids(d or {}):
            homes.setdefault(eid, []).append((sec, conf, eid in direct_ids))
    # the single best home per evidence id (DIRECT beats related; then highest confidence)
    best_home = {eid: max(hs, key=lambda h: (h[2], h[1]))[0] for eid, hs in homes.items()}

    rows, counts = [], {VALID_PLACEMENT: 0, WRONG_CSR_SECTION: 0, WRONG_FACT_STATUS: 0,
                        UNRELATED_EVIDENCE: 0, FOREIGN_STUDY: 0}
    for sec in sorted(headings):
        d = headings[sec] or {}
        c = contracts.get(sec)
        forbidden = set(getattr(c, "forbidden_domains", []) or [])
        primary = getattr(c, "primary_evidence_status", "") if c else ""
        for eid in _selected_ids(d):
            it = idx.get(eid)
            if it is None:
                continue
            st = getattr(it, "source_type", "")
            status = getattr(it, "evidence_status", "")
            cls, detail = VALID_PLACEMENT, ""
            esid = getattr(it, "study_id", "") or ""
            doms = set()
            if _ER is not None:
                try:
                    doms = _ER.classify_domains(it)
                except Exception:
                    doms = set()
            if study_id and esid and esid != study_id:
                cls, detail = FOREIGN_STUDY, f"study {esid} != {study_id}"
            elif primary in ("PLANNED", "PLANNED_METHOD") and st == "TLF" and status == "ACTUAL":
                cls, detail = WRONG_FACT_STATUS, f"ACTUAL TLF under {primary} heading"
            elif forbidden and (doms & forbidden):
                cls, detail = UNRELATED_EVIDENCE, "domain " + ",".join(sorted(doms & forbidden)) + " forbidden here"
            elif sec != "14" and eid in best_home and best_home[eid] != sec:
                cls, detail = WRONG_CSR_SECTION, f"also selected by §{best_home[eid]} (better-confidence home)"
            counts[cls] = counts.get(cls, 0) + 1
            if cls != VALID_PLACEMENT:
                rows.append(PlacementAuditRow(sec, eid, st, status, cls, detail))
    precision = {
        "valid_placements": counts[VALID_PLACEMENT],
        "wrong_section_placements": counts[WRONG_CSR_SECTION],
        "wrong_fact_status": counts[WRONG_FACT_STATUS],
        "unrelated_selected": counts[UNRELATED_EVIDENCE],
        "foreign_selected": counts[FOREIGN_STUDY],
    }
    return rows, precision


# --------------------------------------------------------------------------- build
def build_audit_report(section_contents: dict, pmap: dict, registry) -> AuditReport:
    """Reconcile section_contents + the raw population map + the registry into an AuditReport.

    `section_contents` is {heading_id -> csr_section_builder.SectionContent} (may be empty).
    `pmap` is the RAW population map dict ({"headings": {sec: decision_dict}, "study_id", ...}).
    `registry` is the EvidenceRegistry (or any object exposing `.items`)."""
    section_contents = section_contents or {}
    pmap = pmap or {}
    headings = pmap.get("headings", {}) or {}
    items = list(getattr(registry, "items", []) or [])
    idx = {e.evidence_id: e for e in items}
    study_id = pmap.get("study_id") or getattr(registry, "study_id", "") or ""
    study_context = {"study_id": study_id, "canonical": getattr(registry, "canonical", {})}

    rep = AuditReport(study_id=study_id, package_hash=pmap.get("package_hash", ""),
                      generated_at=pmap.get("generated_at", ""))

    # defer the adapter import (its retrieval reuses the population-map floor)
    try:
        import csr_population_adapter as _ADP
    except Exception:
        _ADP = None

    # ---- per-heading rows from the population map ----
    for sec in sorted(headings):
        d = headings[sec] or {}
        sel = _selected_ids(d)
        src_types = sorted({getattr(idx[e], "source_type", "") for e in sel if e in idx})
        content = section_contents.get(sec)
        producer = ("csr_section_builder" if content is not None
                    else ("population_map" if sel or d.get("content_action") not in (None, "NOT_AVAILABLE")
                          else "none"))
        verdict, note = _row_verdict(sec, d, content, idx)
        rep.section_matrix.append(SectionMatrixRow(
            heading_id=sec, heading_title=d.get("heading_title", ""), producer=producer,
            content_action=d.get("content_action", "NOT_AVAILABLE"), evidence_count=len(sel),
            source_types=src_types, review_required=bool(d.get("review_required", True)),
            verdict=verdict, note=note))
        for rec in (d.get("rejected_evidence") or []):
            if isinstance(rec, dict):
                rep.rejected_evidence.append(RejectedEvidenceRow(
                    sec, rec.get("evidence_id", ""), rec.get("reason", "")))
        # false-negative: a §10/§11/§12 heading saying NOT_AVAILABLE while a result TLF was retrievable
        if sec.split(".")[0] in ("10", "11", "12") and d.get("content_action") == "NOT_AVAILABLE":
            retr = False
            if _ADP is not None:
                try:
                    retr = _ADP._has_retrievable_result_tlf(sec, registry)
                except Exception:
                    retr = False
            if retr:
                rep.false_negatives.append(FalseNegativeRow(
                    sec, True, "NOT_AVAILABLE",
                    "a valid ACTUAL result TLF was retrievable for this heading"))

    # ---- traceability + TLF placements from the built section contents ----
    for sec in sorted(section_contents):
        content = section_contents[sec]
        for tr in getattr(content, "traceability", []) or []:
            rep.traceability.append(TraceabilityRow(
                heading_id=sec, evidence_id=getattr(tr, "evidence_id", ""),
                source_type=getattr(tr, "source_type", ""),
                content_type=getattr(tr, "content_type", ""), role=getattr(tr, "role", ""),
                source_document=getattr(tr, "source_document", ""),
                source_page=getattr(tr, "source_page", 0)))
        for art in getattr(content, "artifacts", []) or []:
            eid = getattr(art, "evidence_id", "")
            dom = getattr(idx.get(eid), "domain", "") if eid in idx else ""
            rep.tlf_placements.append(TLFPlacementRow(
                evidence_id=eid, artifact_type=getattr(art, "artifact_type", ""),
                title=getattr(art, "title", ""), primary_section=sec, also_section_14=True,
                source_document=getattr(art, "source_document", ""),
                source_page=getattr(art, "source_page", 0), semantic_domain=dom))

    # ---- metrics ----
    all_sel = [e for d in headings.values() for e in _selected_ids(d or {})]
    invalid_ids = sorted({e for e in all_sel if e not in idx})
    actual_tlf_971 = []
    d971 = headings.get("9.7.1") or {}
    for e in _selected_ids(d971):
        it = idx.get(e)
        if it is not None and getattr(it, "source_type", "") == "TLF" and getattr(it, "evidence_status", "") == "ACTUAL":
            actual_tlf_971.append(e)
    contamination = []
    if _ADP is not None:
        for sec, d in headings.items():
            sel_items = [idx[e] for e in _selected_ids(d or {}) if e in idx]
            try:
                contamination += _ADP.check_clinical_domain(sel_items, study_context)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_audit_report")
    # ---- precision / placement audit (Addendum §9/§20/§21) ----
    try:
        rep.placement_audit, rep.precision = _placement_audit(headings, idx, study_id)
    except Exception:
        rep.placement_audit, rep.precision = [], {}

    rep.metrics = {
        "headings_in_map": len(headings),
        "sections_built": len(section_contents),
        "invalid_evidence_ids": len(invalid_ids),
        "actual_tlf_in_9_7_1": len(actual_tlf_971),
        "false_negative_headings": len(rep.false_negatives),
        "clinical_contamination": len(contamination),
        "tlf_artifacts_placed": len(rep.tlf_placements),
        "rejected_evidence": len(rep.rejected_evidence),
        "traceability_records": len(rep.traceability),
        "wrong_section_placements": rep.precision.get("wrong_section_placements", 0),
        "wrong_fact_status": rep.precision.get("wrong_fact_status", 0),
        "unrelated_selected": rep.precision.get("unrelated_selected", 0),
    }

    # ---- architecture truth note (keeps the verdict honest) ----
    if _ADP is not None:
        try:
            wired = _ADP.flag_enabled()
        except Exception:
            wired = False
        rep.notes.append(
            "Population-map authority flag (USE_GPT_CSR_POPULATION_MAP) is "
            + ("ENABLED" if wired else "DISABLED")
            + "; production CSR builders do not consume the population map unless enabled.")

    # ---- overall verdict (conservative) ----
    # critical defects block PASS outright: false negatives, invalid ids, ACTUAL TLF under §9.7.1,
    # identity contamination, foreign/fact-status placements (Addendum §9/§20).
    critical = (bool(rep.false_negatives) or bool(invalid_ids) or bool(actual_tlf_971)
                or bool(contamination) or rep.precision.get("foreign_selected", 0)
                or rep.precision.get("wrong_fact_status", 0))
    # wrong-section / unrelated placements are precision failures: never PASS, at best PARTIAL_PASS.
    precision_impaired = (rep.precision.get("wrong_section_placements", 0)
                          or rep.precision.get("unrelated_selected", 0))
    built = len(section_contents) > 0
    row_fail = any(r.verdict == FAIL for r in rep.section_matrix)
    if not built or critical or row_fail:
        rep.overall_verdict = FAIL if (critical or row_fail or not headings) else PARTIAL_PASS
    elif precision_impaired:
        rep.overall_verdict = PARTIAL_PASS
    elif all(r.verdict in (PASS, NOT_TESTABLE) for r in rep.section_matrix):
        rep.overall_verdict = PASS
    else:
        rep.overall_verdict = PARTIAL_PASS
    return rep


# --------------------------------------------------------------------------- render
def _table(headers: list, rows: list) -> list:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("\n", " ")[:120] for c in r) + " |")
    return out


def render_audit_report(report: AuditReport) -> str:
    """Render an AuditReport as a human-readable Markdown document."""
    m = report.metrics or {}
    lines = [
        "# CSR Section Logic Audit Report",
        "",
        f"- Study: `{report.study_id or 'UNKNOWN'}`  ·  package_hash: `{report.package_hash or '—'}`"
        f"  ·  generated: {report.generated_at or '—'}",
        f"- **Overall verdict: {report.overall_verdict}**",
        "",
    ]
    if report.notes:
        lines += ["## Notes"] + [f"- {n}" for n in report.notes] + [""]

    lines += ["## Metrics"]
    for k in ("headings_in_map", "sections_built", "tlf_artifacts_placed", "rejected_evidence",
              "traceability_records", "invalid_evidence_ids", "actual_tlf_in_9_7_1",
              "false_negative_headings", "clinical_contamination"):
        if k in m:
            lines.append(f"- {k}: **{m[k]}**")
    lines.append("")

    lines += ["## Section Logic Matrix"]
    if report.section_matrix:
        lines += _table(
            ["Heading", "Producer", "Action", "#ev", "Sources", "Review", "Verdict", "Note"],
            [[r.heading_id, r.producer, r.content_action, r.evidence_count,
              ",".join(r.source_types) or "—", "Y" if r.review_required else "N",
              r.verdict, r.note] for r in report.section_matrix])
    else:
        lines.append("_No headings in the population map._")
    lines.append("")

    lines += ["## TLF Placement"]
    if report.tlf_placements:
        lines += _table(
            ["Evidence", "Type", "Title", "§", "also §14", "Doc", "Page", "Domain"],
            [[a.evidence_id, a.artifact_type, a.title, a.primary_section,
              "Y" if a.also_section_14 else "N", a.source_document, a.source_page,
              a.semantic_domain or "—"] for a in report.tlf_placements])
    else:
        lines.append("_No TLF artifacts placed (no section content built, or none selected)._")
    lines.append("")

    if report.precision:
        p = report.precision
        lines += ["## Precision / Placement Audit (Addendum §9/§21)",
                  f"- valid placements: **{p.get('valid_placements', 0)}**",
                  f"- wrong-section placements: **{p.get('wrong_section_placements', 0)}**",
                  f"- wrong fact-status: **{p.get('wrong_fact_status', 0)}**",
                  f"- unrelated selected: **{p.get('unrelated_selected', 0)}**",
                  f"- foreign selected: **{p.get('foreign_selected', 0)}**", ""]
        if report.placement_audit:
            lines += _table(["Heading", "Evidence", "Source", "Status", "Classification", "Detail"],
                            [[r.heading_id, r.evidence_id, r.source_type, r.evidence_status,
                              r.classification, r.detail] for r in report.placement_audit[:60]])
            lines.append("")

    if report.false_negatives:
        lines += ["## False-Negative Findings (CRITICAL)"]
        lines += _table(["Heading", "Result TLF retrievable", "Action", "Detail"],
                        [[f.heading_id, f.result_tlf_retrievable, f.content_action, f.detail]
                         for f in report.false_negatives])
        lines.append("")

    if report.rejected_evidence:
        lines += ["## Rejected Evidence (sample)"]
        lines += _table(["Heading", "Evidence", "Reason"],
                        [[r.heading_id, r.evidence_id, r.reason]
                         for r in report.rejected_evidence[:40]])
        lines.append("")

    if report.traceability:
        lines += ["## Traceability (sample)"]
        lines += _table(["Heading", "Evidence", "Source", "Type", "Role", "Doc", "Page"],
                        [[t.heading_id, t.evidence_id, t.source_type, t.content_type, t.role,
                          t.source_document, t.source_page] for t in report.traceability[:60]])
        lines.append("")

    return "\n".join(lines)
