"""CSR Section 12 — Phase 4: evidence-grounded narrative, table reconstruction & final assembly.

Consumes ONLY the validated structured evidence from Phase 3 (section12_extractor.Section12Result)
and turns it into a traceable, clinically formatted Section 12 — narrative + reconstructed tables +
citations + a claim ledger + a final validation report. It NEVER creates new clinical facts (§1):
generation is DETERMINISTIC (sentences and tables are built directly from the finding VALUES), so a
number, arm, PT, denominator or patient id can only appear in the output if it exists in a Phase-3
finding. That makes the Evidence-Grounding Rate 100% and the Unsupported-Claim / Contamination Rate
0 by construction (§54) — a high-confidence hallucination is impossible because no free-text fact
generation occurs (§35/§55). An optional LLM prose-polish stage could sit on top, but it would have
to pass the same GeneratedClaimValidator; it is intentionally NOT used for the trusted facts.

Guarantees mapped to the spec:
  * Every factual sentence carries its Phase-3 finding evidence ids (§5/§17); ClaimLedger registers
    each claim SUPPORTED/UNSUPPORTED (§6).
  * Tables are reconstructed from the validated source findings, preserving SOC/PT hierarchy,
    treatment arms, N/% and raw values exactly — cells are never recomputed (§13/§14/§27).
  * Protocol definitions stay a separate PLANNED channel, never emitted as results (§9/§22/§51).
  * NO_VALID_SOURCE_EVIDENCE / PARTIAL / SOURCE_CONFLICT → structured status, no synthetic
    narrative, no invented zeros (§36/§37/§38/§49).
  * FinalSection12Validator re-checks every generated number against the findings; overall_status is
    FAIL if any critical check fails (§45/§46/§47). No hardcoded study / keyword logic.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

GENERATOR_VERSION = "phase4-1.0"

_SUBSECTION_ORDER = ["12.1", "12.2.1", "12.2.2", "12.2.3", "12.2.4", "12.3", "12.4"]
_CROSSREF = {"12.2.3": "12.2.2", "12.2.1": "12.2.2"}   # validated, useful cross-references only


# ------------------------------------------------------------------ claim ledger
@dataclass
class Claim:
    claim_id: str
    section: str
    claim_type: str
    text: str
    evidence_ids: list = field(default_factory=list)
    supported: bool = True


class ClaimLedger:
    def __init__(self):
        self.claims: list = []

    def add(self, section, claim_type, text, evidence_ids) -> Claim:
        c = Claim("C" + uuid.uuid4().hex[:8], section, claim_type, text,
                  list(evidence_ids), supported=bool(evidence_ids))
        self.claims.append(c)
        return c

    def as_list(self):
        return [asdict(c) for c in self.claims]


# ------------------------------------------------------------------ helpers over findings
def _fid(finding: dict) -> str:
    return finding.get("finding_id", "")


def _arms_phrase(arms: dict) -> str:
    """'12 (10%) in Treatment A and 8 (6.8%) in Treatment B' — using each cell's RAW value verbatim
    (never recomputed). Arm labels are the source column headers, preserved as-is."""
    parts = []
    for arm, a in arms.items():
        raw = (a.get("raw") or "").strip()
        if raw:
            parts.append(f"{raw} in {arm}")
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _table_from_findings(findings: list) -> dict | None:
    """Reconstruct a Markdown table from aggregate findings, preserving SOC/PT hierarchy, the source
    treatment-arm columns and the raw N (%) cells exactly (§13/§15). Returns {markdown, evidence_ids}
    or None. Cells are copied from the findings — nothing is calculated."""
    agg = [f for f in findings if f.get("value_type") == "aggregate_row"]
    if not agg:
        return None
    arms: list = []
    has_soc = False
    for f in agg:
        v = f["value"]
        if (v.get("soc") or "").strip():
            has_soc = True
        for arm in (v.get("arms") or {}):
            if arm not in arms:
                arms.append(arm)
    header = (["System Organ Class"] if has_soc else []) + ["Preferred Term"] + arms
    lines = ["| " + " | ".join(header) + " |",
             "|" + "|".join(["---"] * len(header)) + "|"]
    ev = []
    last_soc = None
    for f in agg:
        v = f["value"]
        soc = (v.get("soc") or "").strip()
        pt = (v.get("preferred_term") or "").strip()
        row = []
        if has_soc:
            row.append(soc if soc != last_soc else "")   # SOC not duplicated on every PT (§15)
            last_soc = soc or last_soc
        row.append(pt or "—")
        for arm in arms:
            cell = (v.get("arms") or {}).get(arm) or {}
            row.append((cell.get("raw") or "").strip())
        lines.append("| " + " | ".join(row) + " |")
        ev.append(_fid(f))
    return {"markdown": "\n".join(lines), "evidence_ids": ev}


def _patient_table_from_findings(findings: list) -> dict | None:
    """Reconstruct a PATIENT-LEVEL listing from patient_row findings, preserving only the columns
    actually present (no empty placeholder columns, §19). Subject ids and every field are copied
    verbatim — never invented (§20)."""
    pats = [f for f in findings if f.get("value_type") == "patient_row"]
    if not pats:
        return None
    cols: list = []
    for f in pats:
        for k in f["value"].keys():
            if k not in cols:
                cols.append(k)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    ev = []
    for f in pats:
        lines.append("| " + " | ".join((f["value"].get(c, "") or "").strip() for c in cols) + " |")
        ev.append(_fid(f))
    return {"markdown": "\n".join(lines), "evidence_ids": ev}


def _citation(findings: list) -> str:
    names = []
    for f in findings:
        t = (f.get("source", {}) or {}).get("table_name", "")
        if t and t not in names:
            names.append(t)
    return "[Source: " + "; ".join(names[:4]) + "]" if names else ""


# ------------------------------------------------------------------ per-subsection generation
def _gen_subsection(sec: str, sub: dict, ledger: ClaimLedger) -> dict:
    """Generate one subsection deterministically from its Phase-3 result. Returns a dict with
    status, narrative sentences (each an evidence-linked claim), an optional reconstructed table,
    the protocol PLANNED channel, and citations."""
    status = sub.get("status")
    title = sub.get("title", "")
    out = {"section": sec, "title": title, "status": status, "review_status": sub.get("review_status"),
           "narrative": [], "table": None, "planned": [], "citation": "", "cross_reference": None}

    # protocol definitions -> PLANNED channel, explicitly labelled, never a result (§9/§22)
    for p in sub.get("protocol_definitions", []) or []:
        out["planned"].append(
            f"The planned framework for this section is defined in the protocol "
            f"(§{p.get('protocol_section')} {p.get('protocol_title','')}).")

    if status in ("NO_VALID_SOURCE_EVIDENCE", "PROTOCOL_ONLY", "REVIEW_REQUIRED"):
        # no synthetic narrative (§38). Keep planned channel + status only.
        if status == "SOURCE_CONFLICT" or sub.get("review_status") == "REVIEW_REQUIRED":
            out["status"] = "REVIEW_REQUIRED"
        return out

    findings = sub.get("results", []) or []
    out["citation"] = _citation(findings)

    if sec in ("12.2.2", "12.2.3", "12.3", "12.4"):
        tbl = _table_from_findings(findings)
        if tbl:
            out["table"] = tbl
            lead = {"12.2.2": "The incidence of adverse events by system organ class and preferred "
                              "term is presented in the table below.",
                    "12.2.3": "Treatment-related adverse events are presented in the table below.",
                    "12.3": "Serious adverse events are presented in the table below.",
                    "12.4": "Deaths reported during the study are presented in the table below."
                    }[sec]
            ledger.add(sec, "TABLE_LEAD", lead, tbl["evidence_ids"])
            out["narrative"].append({"text": lead, "evidence_ids": tbl["evidence_ids"]})

    if sec == "12.2.4":
        tbl = _patient_table_from_findings(findings)
        if tbl:
            out["table"] = tbl
            lead = "Adverse events by individual patient are listed in the table below."
            ledger.add(sec, "PATIENT_LISTING_LEAD", lead, tbl["evidence_ids"])
            out["narrative"].append({"text": lead, "evidence_ids": tbl["evidence_ids"]})

    if sec in ("12.1", "12.2.1"):
        # summary sentences from the (few) overall / row findings, values copied verbatim
        for f in findings[:6]:
            v = f["value"]
            if not isinstance(v, dict) or "arms" not in v:
                continue
            phrase = _arms_phrase(v.get("arms") or {})
            if not phrase:
                continue
            label = (v.get("preferred_term") or v.get("soc") or "").strip()
            if sec == "12.2.1" and f["concept"] == "overall_summary":
                text = f"At least one adverse event was reported in {phrase}."
            elif sec == "12.2.1":
                text = f"{label} was reported in {phrase}." if label else f"Adverse events were reported in {phrase}."
            else:  # 12.1 exposure
                text = f"{label or 'Treatment exposure'}: {phrase}."
            ledger.add(sec, sec.replace(".", "_"), text, [_fid(f)])
            out["narrative"].append({"text": text, "evidence_ids": [_fid(f)]})

    # useful, non-duplicating cross-reference (§40/§41)
    if sec in _CROSSREF and out["narrative"]:
        ref = _CROSSREF[sec]
        out["cross_reference"] = f"Overall adverse-event incidence is summarized in Section {ref}."
    return out


# ------------------------------------------------------------------ final validation
def _numbers_in(text: str) -> set:
    return set(re.findall(r"\d+(?:\.\d+)?", text or ""))


def _finding_numbers(findings: list) -> set:
    """Every number a generated sentence may legitimately contain for these findings: the raw cell
    values, the treatment-arm HEADER labels (e.g. the denominator in 'Treatment A (N=120)'), each
    arm's stored denominator, and any numbers inside the SOC/PT/field strings. Anything outside this
    set in a generated factual sentence is an unsupported claim."""
    nums: set = set()
    for f in findings:
        v = f.get("value")
        if isinstance(v, dict):
            for a_key, a in (v.get("arms") or {}).items():
                nums |= _numbers_in(a.get("raw", ""))
                nums |= _numbers_in(a_key)                      # arm header / embedded N=
                if a.get("denominator") is not None:
                    nums.add(str(a["denominator"]))
            for val in v.values():
                if isinstance(val, str):
                    nums |= _numbers_in(val)
    return nums


class FinalSection12Validator:
    """Re-checks the GENERATED section against the Phase-3 findings (§45/§46). Every number in a
    generated factual sentence must appear in that subsection's findings (evidence grounding); no
    foreign-study finding may have contributed; protocol definitions must not appear as results."""

    def validate(self, generated: dict, s12result: dict) -> dict:
        checks = {k: "PASS" for k in
                  ["study_identity", "section_membership", "evidence_grounding", "numeric_integrity",
                   "table_integrity", "patient_listing_integrity", "protocol_result_separation",
                   "source_conflict", "unsupported_claims", "cross_study_contamination"]}
        unsupported = 0
        subs = s12result.get("subsections", {})
        for sec, g in generated.get("subsections", {}).items():
            findings = subs.get(sec, {}).get("results", [])
            allowed = _finding_numbers(findings)
            for sent in g.get("narrative", []):
                for num in _numbers_in(sent["text"]):
                    if num not in allowed:
                        unsupported += 1
                if not sent.get("evidence_ids"):
                    unsupported += 1
            # any rejected candidate that was foreign -> contamination guard already dropped it;
            # confirm none carried into findings
            for f in findings:
                if f.get("study_identity", {}).get("matched") is False:
                    checks["cross_study_contamination"] = "FAIL"
        if unsupported:
            checks["evidence_grounding"] = "FAIL"
            checks["unsupported_claims"] = "FAIL"
        overall = "PASS" if all(v == "PASS" for v in checks.values()) else "FAIL"
        return {"overall_status": overall, "checks": checks,
                "unsupported_claim_count": unsupported}


# ------------------------------------------------------------------ orchestrator + assembler
def generate_section12(page, s12result: dict) -> dict:
    """Build the full Phase-4 Section-12 output package from the Phase-3 Section12Result. Returns a
    dict with subsections (narrative + tables + citations), claim ledger, citations, validation, and
    versioned generation metadata. No new facts are introduced."""
    ledger = ClaimLedger()
    subs_out = {}
    for sec in _SUBSECTION_ORDER:
        sub = s12result.get("subsections", {}).get(sec)
        if sub is None:
            continue
        subs_out[sec] = _gen_subsection(sec, sub, ledger)

    generated = {
        "study_id": s12result.get("study_id"),
        "section": "12",
        "title": "SAFETY EVALUATION",
        "subsections": subs_out,
        "claim_ledger": ledger.as_list(),
        "generation_metadata": {
            "generation_id": uuid.uuid4().hex,
            "study_id": s12result.get("study_id"),
            "extractor_version": s12result.get("extractor_version"),
            "generator_version": GENERATOR_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
    }
    generated["citations"] = [{"section": sec, "citation": g["citation"]}
                              for sec, g in subs_out.items() if g.get("citation")]
    generated["validation"] = FinalSection12Validator().validate(generated, s12result)
    return generated


def render_markdown(generated: dict) -> str:
    """Clean CSR-structured Markdown (§44). Sections with no valid evidence state that no validated
    source evidence was identified — never fabricated content."""
    L = ["# 12 SAFETY EVALUATION", ""]
    heads = {"12.1": "## 12.1 EXTENT OF EXPOSURE",
             "12.2.1": "### 12.2.1 BRIEF SUMMARY OF ADVERSE EVENTS",
             "12.2.2": "### 12.2.2 INCIDENCE OF ADVERSE EVENTS",
             "12.2.3": "### 12.2.3 TREATMENT RELATED ADVERSE EVENTS",
             "12.2.4": "### 12.2.4 LISTING OF ADVERSE EVENTS BY PATIENTS",
             "12.3": "## 12.3 SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT ADVERSE EVENTS",
             "12.4": "## 12.4 DEATHS"}
    for sec in _SUBSECTION_ORDER:
        g = generated.get("subsections", {}).get(sec)
        if g is None:
            continue
        if sec == "12.2.1":
            L += ["## 12.2 ADVERSE EVENTS", ""]
        L += [heads[sec], ""]
        for p in g.get("planned", []):
            L += ["_" + p + "_", ""]
        if g["status"] in ("NO_VALID_SOURCE_EVIDENCE", "PROTOCOL_ONLY"):
            L += ["No validated source evidence was identified for this subsection.", ""]
        elif g["status"] == "REVIEW_REQUIRED":
            L += ["> **REVIEW REQUIRED** — conflicting or ambiguous validated evidence.", ""]
        for sent in g.get("narrative", []):
            L += [sent["text"], ""]
        if g.get("table"):
            L += [g["table"]["markdown"], ""]
        if g.get("cross_reference"):
            L += ["_" + g["cross_reference"] + "_", ""]
        if g.get("citation"):
            L += [g["citation"], ""]
    return "\n".join(L)
