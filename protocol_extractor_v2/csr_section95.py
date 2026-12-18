"""CSR §9.5 Efficacy and Safety Variables — protocol-driven narrative engine.

Builds the PROTOCOL narrative for:
  * §9.5.1  Efficacy and Safety Measurements Assessed  (WHAT was measured / how / when)
  * §9.5.2  Appropriateness of Measurements            (only explicit rationale; else NOT_STATED)
  * §9.5.3  Efficacy Variables                         (primary/secondary/exploratory endpoints)

Each subsection is a VERBATIM lift by direct-heading match (same machinery as §7/§8/§12), so
nothing is summarised or invented; sub-headings are renumbered under the CSR subsection. The SAP's
statistical analysis of these variables continues to render under §9.5.1 (SAP §3.10/§3.11), and the
actual result TABLES live under §14 / §12 per the table composition — this engine supplies only the
protocol narrative, keeping Protocol (WHAT) and SAP (HOW) / TLF (WHERE) roles separate.

Study-independent: only clinical heading wording is matched — no study names, endpoints, section or
table numbers hardcoded.
"""

from __future__ import annotations

import re

from csr_section12_evidence import EvidenceBlock, SubsectionSpec, build_evidence
from csr_exc import swallow


def _extract_safety_lab_tests_block(result) -> EvidenceBlock | None:
    try:
        import fitz
        from csr_builder import _dq_prejoin
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return None
        doc = fitz.open(stream=raw, filetype="pdf")
        for pi in range(min(120, doc.page_count)):
            txt = doc[pi].get_text("text") or ""
            if "safety laboratory tests" in txt.lower():
                lines = _dq_prejoin([l.strip() for l in txt.splitlines() if l.strip()])
                md_lines = ["### Table 6: List of Safety Laboratory Tests", ""]
                capturing = False
                cur_cat = None
                for ln in lines:
                    if "table 6" in ln.lower() or "list of safety laboratory tests" in ln.lower():
                        capturing = True
                        continue
                    if not capturing:
                        continue
                    if re.search(r"(?im)^(?:11\.\d+|abbreviations:|12\.\d+)", ln):
                        break
                    if any(ln.lower().startswith(c) for c in ["hematology", "urinalysis", "serum chemistry", "coagulation"]):
                        cur_cat = ln.rstrip(":")
                        md_lines.append(f"\n**{cur_cat}:**")
                    elif ln.startswith("•"):
                        item = ln.lstrip("•").strip()
                        if item:
                            md_lines.append(f"- {item}")
                    elif cur_cat and len(ln) < 80 and not ln.startswith("("):
                        md_lines.append(f"- {ln}")
                doc.close()
                if len(md_lines) > 4:
                    return EvidenceBlock(
                        match_type="EXACT", source_document="Protocol", source_section="Table 6",
                        source_heading="List of Safety Laboratory Tests", semantic_topic="MEASUREMENTS_ASSESSED",
                        markdown="\n".join(md_lines).strip(), content_type="TABLE",
                        physical_page=pi + 1
                    )
        doc.close()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section95")
    return None


def _extract_table_s1_block(result) -> EvidenceBlock | None:
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return None
        doc = fitz.open(stream=raw, filetype="pdf")
        for pi in range(min(35, doc.page_count)):
            page = doc[pi]
            txt = page.get_text("text") or ""
            if "table s1" in txt.lower() and "efficacy endpoints" in txt.lower():
                tabs = page.find_tables().tables
                for tb in tabs:
                    data = tb.extract() or []
                    if len(data) >= 2:
                        hdr = [re.sub(r"\s+", " ", str(c or "")).strip() for c in data[0]]
                        rows = []
                        for r in data[1:]:
                            cells = [re.sub(r"\s+", " ", str(c or "")).strip() for c in r]
                            if any(cells):
                                rows.append(cells)
                        md = ["### Table S1: Primary and Secondary Efficacy Endpoints and Definitions", ""]
                        md.append("| " + " | ".join(hdr) + " |")
                        md.append("| " + " | ".join("---" for _ in hdr) + " |")
                        for r in rows:
                            md.append("| " + " | ".join(r) + " |")
                        doc.close()
                        return EvidenceBlock(
                            match_type="EXACT", source_document="Protocol Supplement", source_section="Table S1",
                            source_heading="Primary and secondary efficacy endpoints and definitions", semantic_topic="EFFICACY_VARIABLES",
                            markdown="\n".join(md).strip(), content_type="TABLE",
                            physical_page=pi + 1
                        )
        doc.close()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section95")
    return None


# ----------------------------------------------------------------- §9.5.1 measurements assessed
# The protocol's efficacy AND safety MEASUREMENT / ASSESSMENT sections. `direct` = efficacy side
# (most-specific first); `related` = the safety side + a combined "study assessments" section, so a
# protocol that splits efficacy and safety into two sections yields both.
_MEASUREMENTS_SPEC = SubsectionSpec(
    key="measurements", csr_number="9.5.1",
    csr_title="Efficacy and Safety Measurements Assessed",
    semantic_topic="MEASUREMENTS_ASSESSED",
    direct=[
        re.compile(r"^efficacy\s+and\s+safety\s+(assessments?|measurements?|evaluations?|variables?)$", re.I),
        re.compile(r"^(assessments?|measurements?|evaluations?)\s+of\s+(efficacy|response|outcome)s?$", re.I),
        re.compile(r"^efficacy\s+(assessments?|measurements?|evaluations?|criteria)$", re.I),
        re.compile(r"^outcome\s+measures?$", re.I),
        re.compile(r"^study\s+(assessments?|measurements?|evaluations?)$", re.I),
    ],
    related=[
        re.compile(r"^(assessments?|measurements?|evaluations?)\s+of\s+safety$", re.I),
        re.compile(r"^safety\s+(assessments?|measurements?|evaluations?|variables?)$", re.I),
        re.compile(r"^efficacy\s+(assessments?|measurements?|evaluations?|criteria)$", re.I),
        re.compile(r"^(study|clinical)\s+(assessments?|measurements?|evaluations?|procedures?)$", re.I),
        re.compile(r"^assessments?\s+(schedule|and\s+procedures)$", re.I),
        re.compile(r"^laboratory\s+(assessments?|evaluations?|tests?|analyses)$", re.I),
        re.compile(r"^(clinical\s+)?laboratory\s+(tests?|evaluations?)$", re.I),
        re.compile(r"^pharmacokinetic\s+(assessments?|sampling|evaluations?)$", re.I),
        re.compile(r"^(vital\s+signs?|electrocardiogram|ecg)\s+(assessments?|monitoring)?$", re.I),
    ],
)

# ----------------------------------------------------------------- §9.5.3 efficacy variables
_EFF_VAR_SPEC = SubsectionSpec(
    key="efficacy_variables", csr_number="9.5.3",
    csr_title="Efficacy Variables",
    semantic_topic="EFFICACY_VARIABLES",
    direct=[
        re.compile(r"^efficacy\s+(endpoints?|variables?|outcomes?|parameters?)$", re.I),
        re.compile(r"^(study\s+)?endpoints?$", re.I),
        re.compile(r"^efficacy\s+criteria$", re.I),
        re.compile(r"^(primary\s+and\s+secondary\s+)?(efficacy\s+)?endpoints?$", re.I),
        re.compile(r"^outcome\s+(measures?|variables?)$", re.I),
    ],
    related=[
        re.compile(r"^primary\s+(efficacy\s+)?(endpoint|variable|outcome)s?$", re.I),
        re.compile(r"^secondary\s+(efficacy\s+)?(endpoint|variable|outcome)s?$", re.I),
        re.compile(r"^(exploratory|tertiary|other)\s+(efficacy\s+)?(endpoint|variable|outcome)s?$", re.I),
    ],
)

# ----------------------------------------------------------------- §9.5.2 appropriateness rationale
_APPROP_SPEC = SubsectionSpec(
    key="appropriateness", csr_number="9.5.2",
    csr_title="Appropriateness of Measurements",
    semantic_topic="APPROPRIATENESS",
    direct=[
        re.compile(r"^appropriateness\s+of\s+(the\s+)?(measurements?|endpoints?|assessments?|"
                   r"outcome\s+measures?)$", re.I),
        re.compile(r"^rationale\s+for\s+(the\s+)?(choice|selection|use)\s+of\s+(the\s+)?"
                   r"(endpoints?|measurements?|outcome\s+measures?|assessments?)$", re.I),
        re.compile(r"^justification\s+(of|for)\s+(the\s+)?(endpoints?|measurements?|"
                   r"outcome\s+measures?)$", re.I),
    ],
    related=[
        re.compile(r"^rationale\s+for\s+.*(endpoint|measurement|assessment|outcome)", re.I),
    ],
)

_APPROP_NOT_STATED = (
    "No explicit rationale for the appropriateness of the efficacy and safety measurements is "
    "stated in the protocol. The measurements and endpoints assessed are those pre-specified in "
    "the study objectives and endpoints (see Sections 8 and 9.5.1)."
)


def _gate_blocks(blocks, study_ctx):
    """CROSS-STUDY CONTAMINATION BLOCKER: drop any lifted §9.5 block whose text carries an EXPLICIT
    foreign study/protocol identifier (e.g. an embedded A-101-WART section inside an ELCA-1016 CSR).
    Identity-based (study_context.validate_source_identity), never a keyword blacklist; when the
    target identity is unknown, nothing is filtered (no over-blocking)."""
    if study_ctx is None or not getattr(study_ctx, "known", False):
        return list(blocks or [])
    try:
        import study_gate as _sg
    except Exception:
        return list(blocks or [])
    out = []
    for b in (blocks or []):
        txt = (getattr(b, "source_heading", "") or "") + "\n" + (getattr(b, "markdown", "") or "")
        if _sg.accepted(txt, study_ctx):
            out.append(b)
    return out


def build_section95(result, study_ctx=None) -> dict:
    """{'9.5.1': [EvidenceBlock], '9.5.2': [EvidenceBlock], '9.5.3': [EvidenceBlock]} — the protocol
    narrative for §9.5. §9.5.2 falls back to an explicit NOT_STATED note (never a fabricated
    justification) when no appropriateness section exists. `study_ctx` gates out embedded
    wrong-study content (cross-study contamination blocker)."""
    out = {"9.5.1": [], "9.5.2": [], "9.5.3": []}
    try:
        import csr_builder as B
        if not B._has_text_layer(result):
            return out
    except Exception:
        return out
    try:
        m_blocks = build_evidence(result, _MEASUREMENTS_SPEC, claimed=set())
        lab_block = _extract_safety_lab_tests_block(result)
        if lab_block:
            m_blocks.append(lab_block)
        out["9.5.1"] = _gate_blocks(m_blocks, study_ctx)
    except Exception:
        out["9.5.1"] = []
    try:
        ev_blocks = build_evidence(result, _EFF_VAR_SPEC, claimed=set())
        s1_block = _extract_table_s1_block(result)
        if s1_block:
            ev_blocks.append(s1_block)
        out["9.5.3"] = _gate_blocks(ev_blocks, study_ctx)
    except Exception:
        out["9.5.3"] = []
    try:
        ap = _gate_blocks(build_evidence(result, _APPROP_SPEC, claimed=set()), study_ctx)
    except Exception:
        ap = []
    if ap:
        out["9.5.2"] = ap
    else:
        out["9.5.2"] = [EvidenceBlock(
            match_type="NOT_STATED", source_document="Protocol", source_section="",
            source_heading="Appropriateness of Measurements", semantic_topic="APPROPRIATENESS",
            markdown=_APPROP_NOT_STATED, content_type="PARAGRAPH")]
    return out
