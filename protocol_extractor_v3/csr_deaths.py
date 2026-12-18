"""Generic, concept-driven Death / Mortality extraction engine for CSR §12.4.

Death evidence is discovered by CONCEPT across the WHOLE protocol (headings AND paragraphs),
not by a fixed "Deaths" heading. Every death mention is classified (direct section, SAE
criterion, treatment-discontinuation reason, withdrawal reason, disposition category,
follow-up/survival, reporting requirement, cause/relationship assessment, safety/efficacy/
survival endpoint), separated into PLANNED (protocol framework) vs ACTUAL (results), scored,
and screened so look-alikes never masquerade as deaths:

  * life-threatening ≠ death          (immediate risk of death is not a death)
  * generic SAE example ≠ death       ("an event may be serious if it results in death")
  * withdrawal/discontinuation reason ≠ an observed death
  * study termination ≠ death
  * MACE composite / epidemiology ≠ a study death

The protocol NEVER yields actual death counts -- those come only from the TLF/results
(csr_assembly.death_tlf_routing). This module produces the PLANNED death framework (a
consolidated, provenance-carrying narrative) plus an explicit status, and reports whether
actual death results were found so the CSR build knows what §12.4 can assert.

Nothing here is study-specific: no hardcoded section numbers, drug names or headings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from csr_section12_evidence import (EvidenceBlock, _concept_sentence, _heading_lines,
                                    _is_flattened_row, _looks_heading, _reflow_wrapped)

# ----------------------------------------------------------------- concept + screens
# Any death concept (direct or indirect), searched across the whole protocol.
_DEATH_CONCEPT = re.compile(
    r"\bdeaths?\b|\bdied\b|\bdying\b|\bdie\b|\bfatal\b|\bfatalit|mortalit|deceased|"
    r"cause\s+of\s+death|results?\s+in\s+death|leading?\s+to\s+death|fatal\s+outcome|"
    r"survival\s+(status|follow)|vital\s+status", re.I)

# LIFE-THREATENING is NOT death (immediate risk of death ≠ a death).
_LIFE_THREATENING = re.compile(r"life[- ]?threatening|immediate\s+risk\s+of\s+death", re.I)
# A GENERIC SAE example / seriousness-criteria list (definition, not an event).
_GENERIC_SAE_DEF = re.compile(
    r"important\s+medical\s+event|serious\s+deterioration|an\s+adverse\s+event\s+that|"
    r"medical\s+or\s+surgical\s+intervention|congenital\s+(abnormalit|anomal)|birth\s+defect|"
    r"fo?etal\s+(distress|death)|persistent\s+or\s+significant\s+disabilit|"
    r"may\s+be\s+(considered\s+)?serious", re.I)
# Efficacy MACE composite / background epidemiology (not a safety death).
_MACE = re.compile(r"\bmace\b|major\s+adverse\s+cardiac|composite\s+(endpoint|outcome)|non[- ]fatal", re.I)
_EPI = re.compile(r"leading\s+cause\s+of\s+death|number\s+one\s+killer|epidemiolog|worldwide|"
                  r"globally|morbidity\s+and\s+mortality|burden\s+of|prevalence|\bwho\b\s+(report|"
                  r"global)|\bet\s+al\b", re.I)
# Efficacy mortality ANALYSIS method (not §12.4 safety death).
_MORT_ANALYSIS = re.compile(
    r"time[- ]to[- ]event|hazard\s+ratio|kaplan|log[- ]rank|\bcox\b|proportional\s+hazard|"
    r"survival\s+(analysis|model|curve|function|probabilit)", re.I)

# actual-result phrasing (an OBSERVED death), used only to detect that a source states results.
_ACTUAL_RESULT = re.compile(
    r"\bno\s+deaths?\b|there\s+were\s+no\s+deaths|\b\d+\s+(subjects?|patients?|participants?)?\s*"
    r"(deaths?|died)|deaths?\s*[:=]\s*\d|(\d+)\s+fatal|died\s+during", re.I)
_ZERO_DEATHS = re.compile(r"\bno\s+deaths?\b|there\s+were\s+no\s+deaths|zero\s+deaths|"
                          r"deaths?\s*[:=]\s*0\b|no\s+(subject|patient|participant)s?\s+died", re.I)


# ----------------------------------------------------------------- classification
# classification -> (used in the planned SAFETY framework narrative?, confidence)
_CLASS_META = {
    "DEATH_DIRECT":                     (True, 0.90),
    "DEATH_REPORTING_REQUIREMENT":      (True, 0.85),
    "DEATH_CAUSE_ASSESSMENT":           (True, 0.85),
    "DEATH_RELATIONSHIP_ASSESSMENT":    (True, 0.85),
    "DEATH_AS_SAE_CRITERION":           (True, 0.80),
    "DEATH_AS_FOLLOWUP_EVENT":          (True, 0.75),
    "DEATH_AS_TREATMENT_DISCONTINUATION": (True, 0.75),
    "DEATH_AS_WITHDRAWAL_REASON":       (True, 0.75),
    "DEATH_AS_SUBJECT_DISPOSITION":     (True, 0.75),
    "DEATH_AS_SAFETY_ENDPOINT":         (True, 0.75),
    "DEATH_AS_SURVIVAL_ENDPOINT":       (False, 0.60),   # efficacy/survival -> not §12.4 safety
    "DEATH_AS_EFFICACY_ENDPOINT":       (False, 0.50),
    "ACTUAL_DEATH_RESULT":              (False, 1.00),   # observed result (rare in a protocol)
    # rejected look-alikes
    "LIFE_THREATENING_EVENT":           (False, 0.10),
    "REJECTED_GENERIC_DEFINITION":      (False, 0.10),
    "REJECTED_MACE_COMPOSITE":          (False, 0.20),
    "REJECTED_EPIDEMIOLOGY":            (False, 0.10),
    "REJECTED_MORTALITY_ANALYSIS":      (False, 0.20),
}
_REJECTED = {"LIFE_THREATENING_EVENT", "REJECTED_GENERIC_DEFINITION", "REJECTED_MACE_COMPOSITE",
             "REJECTED_EPIDEMIOLOGY", "REJECTED_MORTALITY_ANALYSIS"}


@dataclass
class DeathFinding:
    source_section: str
    source_heading: str
    source_text: str
    classification: str
    actual_vs_planned: str = "PLANNED"
    confidence: float = 0.0
    usable_framework: bool = False

    def to_dict(self) -> dict:
        return {"section": self.source_section, "heading": self.source_heading,
                "classification": self.classification, "actual_vs_planned": self.actual_vs_planned,
                "confidence": self.confidence, "usable_framework": self.usable_framework,
                "source_text": self.source_text[:300]}


def _classify(line: str, heading_ctx: str) -> str:
    """Classify one death-concept line from its own wording + the nearest heading context.
    Screens (life-threatening / generic SAE example / MACE / epidemiology / mortality-analysis)
    take priority so a look-alike is never counted as a death."""
    s = line
    ctx = (heading_ctx or "") + " " + s
    # --- screens first (a look-alike must not be classed as death) ---
    if _MORT_ANALYSIS.search(s):
        return "REJECTED_MORTALITY_ANALYSIS"
    if _MACE.search(s):
        return "REJECTED_MACE_COMPOSITE"
    if _EPI.search(s):
        return "REJECTED_EPIDEMIOLOGY"
    # life-threatening / important-medical-event etc. that do NOT actually assert death capture
    if (_LIFE_THREATENING.search(s) or _GENERIC_SAE_DEF.search(s)) and not \
            re.search(r"results?\s+in\s+death|led\s+to\s+death|leading\s+to\s+death|"
                      r"reported?\s+as\s+.{0,20}death|fatal\s+(ae|sae|adverse|event|outcome)", s, re.I):
        return "LIFE_THREATENING_EVENT" if _LIFE_THREATENING.search(s) else "REJECTED_GENERIC_DEFINITION"
    # --- actual observed result (rare in a protocol) ---
    if _ACTUAL_RESULT.search(s):
        return "ACTUAL_DEATH_RESULT"
    # --- planned framework classifications, by context ---
    if re.search(r"cause\s+of\s+death", ctx, re.I):
        return "DEATH_CAUSE_ASSESSMENT"
    if re.search(r"relationship.{0,30}(death|fatal)|(death|fatal).{0,30}relationship|"
                 r"causality.{0,20}(death|fatal)", ctx, re.I):
        return "DEATH_RELATIONSHIP_ASSESSMENT"
    if re.search(r"report\w*.{0,40}(death|fatal)|(death|fatal).{0,25}(report|notif)|"
                 r"expedited.{0,20}(death|fatal)|within\s+\d+\s+(hours|days).{0,30}death", ctx, re.I):
        return "DEATH_REPORTING_REQUIREMENT"
    if re.search(r"results?\s+in\s+death|led\s+to\s+death|leading\s+to\s+death|"
                 r"fatal\s+(sae|serious)|sae.{0,20}death|death.{0,20}\bsae\b|"
                 r"serious\s+adverse.{0,30}death", ctx, re.I):
        return "DEATH_AS_SAE_CRITERION"
    if re.search(r"follow(ed|[- ]?up)?.{0,40}(death|survival|vital\s+status)|survival\s+(status|"
                 r"follow)|vital\s+status|until\s+death", ctx, re.I) and re.search(
                 r"follow|survival|vital\s+status", ctx, re.I):
        return "DEATH_AS_FOLLOWUP_EVENT"
    if re.search(r"discontinu\w+.{0,40}(death|die)|(death|die).{0,25}discontinu|"
                 r"treatment\s+(continues?|until).{0,20}death|end\s+of\s+treatment.{0,20}death", ctx, re.I):
        return "DEATH_AS_TREATMENT_DISCONTINUATION"
    if re.search(r"withdraw\w*.{0,40}(death|die)|(death|die).{0,25}withdraw|premature\s+"
                 r"(withdrawal|discontinuation).{0,25}death", ctx, re.I):
        return "DEATH_AS_WITHDRAWAL_REASON"
    if re.search(r"disposition.{0,40}(death|die)|(death|die).{0,25}disposition", ctx, re.I):
        return "DEATH_AS_SUBJECT_DISPOSITION"
    if re.search(r"(overall\s+survival|survival).{0,20}(endpoint|objective)|"
                 r"(endpoint|objective).{0,20}survival", ctx, re.I):
        return "DEATH_AS_SURVIVAL_ENDPOINT"
    if re.search(r"(safety\s+)?(endpoint|objective|outcome).{0,30}(death|mortalit|fatal)|"
                 r"(death|mortalit|fatal).{0,20}(endpoint|objective|outcome)", ctx, re.I):
        return "DEATH_AS_SAFETY_ENDPOINT" if re.search(r"safety", ctx, re.I) \
            else "DEATH_AS_EFFICACY_ENDPOINT"
    return "OTHER_DEATH_RELEVANT"


def discover(protocol_result) -> list[DeathFinding]:
    """Every death-concept mention in the protocol, classified with provenance. Direct 'Deaths' /
    'Mortality' headings are marked DEATH_DIRECT; every other mention is classified by context."""
    import csr_builder as B
    findings: list[DeathFinding] = []
    try:
        lines, _running = _heading_lines(protocol_result)
    except Exception:
        return findings
    lines = _reflow_wrapped("\n".join(lines)).split("\n")
    cur_heading = ""
    cur_num = ""
    seen: set = set()
    for i, ln in enumerate(lines):
        s = ln.strip()
        if _looks_heading(ln):
            cur_heading = B._DQ_NUMPFX.sub("", s).strip()
            cur_num = B._dq_heading_num(s) or ""
            # a heading that itself names a dedicated deaths/mortality section
            if re.match(r"^(deaths?|mortality|fatalit|fatal\s+events?|cause\s+of\s+death|"
                        r"overall\s+survival|death\s+report\w*|survival(\s+follow[- ]?up)?)\b",
                        cur_heading, re.I):
                findings.append(DeathFinding(cur_num, cur_heading, cur_heading, "DEATH_DIRECT",
                                             confidence=0.90, usable_framework=True))
            continue
        if len(s) < 12 or B._DQ_TOC.search(s) or _is_flattened_row(s):
            continue
        if not _DEATH_CONCEPT.search(s):
            continue
        sent = _concept_sentence(s, _DEATH_CONCEPT).strip()
        if len(sent) < 12:
            continue
        key = re.sub(r"\s+", " ", sent).lower()[:90]
        if key in seen:
            continue
        seen.add(key)
        cls = _classify(sent, cur_heading)
        use, conf = _CLASS_META.get(cls, (False, 0.3))
        findings.append(DeathFinding(cur_num, cur_heading, sent, cls,
                                     actual_vs_planned=("ACTUAL" if cls == "ACTUAL_DEATH_RESULT"
                                                        else "PLANNED"),
                                     confidence=conf, usable_framework=use))
    return findings


# ----------------------------------------------------------------- consolidation + status
# theme -> (classifications feeding it, sentence stem for the consolidated framework)
_FRAMEWORK_THEMES = [
    ("SAE capture", {"DEATH_AS_SAE_CRITERION"},
     "any adverse event that results in or leads to death meets the seriousness criteria and is "
     "recorded and reported as a serious adverse event (see Section 12.3)"),
    ("Reporting", {"DEATH_REPORTING_REQUIREMENT"},
     "deaths and fatal events are reported in accordance with the study's safety-reporting "
     "requirements"),
    ("Cause", {"DEATH_CAUSE_ASSESSMENT"},
     "the cause of death is to be documented"),
    ("Relationship", {"DEATH_RELATIONSHIP_ASSESSMENT"},
     "the relationship of each death to study treatment is to be assessed"),
    ("Follow-up", {"DEATH_AS_FOLLOWUP_EVENT"},
     "subjects are followed for survival / vital status after treatment discontinuation"),
    ("Discontinuation", {"DEATH_AS_TREATMENT_DISCONTINUATION"},
     "death is a predefined end-of-treatment / discontinuation condition"),
    ("Withdrawal", {"DEATH_AS_WITHDRAWAL_REASON"},
     "death is a reason for premature withdrawal"),
    ("Disposition", {"DEATH_AS_SUBJECT_DISPOSITION"},
     "death is captured as a subject-disposition category"),
    ("Safety endpoint", {"DEATH_AS_SAFETY_ENDPOINT"},
     "death / mortality is included among the safety endpoints"),
]


@dataclass
class DeathMap:
    findings: list = field(default_factory=list)
    framework_status: str = "NO_DEATH_EVIDENCE_FOUND"
    results_status: str = "ACTUAL_RESULTS_NOT_FOUND"
    overall_status: str = "NO_DEATH_EVIDENCE_FOUND"
    framework_md: str = ""
    themes: list = field(default_factory=list)     # [(theme, [sections])]

    def to_dict(self) -> dict:
        return {"framework_status": self.framework_status, "results_status": self.results_status,
                "overall_status": self.overall_status, "themes": self.themes,
                "findings": [f.to_dict() for f in self.findings]}


def _has_actual_death_tables(tlf_items) -> bool:
    try:
        import csr_assembly as A
        r = A.death_tlf_routing(tlf_items or [])
        return bool((r.get("tables") or []) or (r.get("listing") or []))
    except Exception:
        return False


def build_death_map(protocol_result, tlf_items=None) -> DeathMap:
    """Full death evidence map: classified findings, planned framework narrative, and explicit
    framework/results/overall statuses (scenarios A–F). Actual death COUNTS are never taken from
    the protocol -- results_status reflects whether the TLF has death tables/listings."""
    findings = discover(protocol_result)
    usable = [f for f in findings if f.usable_framework and f.classification not in _REJECTED]
    has_direct = any(f.classification == "DEATH_DIRECT" for f in usable)
    has_indirect = any(f.classification != "DEATH_DIRECT" for f in usable)
    zero = False
    try:
        lines, _r = _heading_lines(protocol_result)
        if _ZERO_DEATHS.search(_reflow_wrapped("\n".join(lines))):
            zero = True
    except Exception:
        zero = False

    dmap = DeathMap(findings=findings)
    # framework status
    if has_direct and has_indirect:
        dmap.framework_status = "DIRECT_AND_INDIRECT_EVIDENCE_FOUND"
    elif has_direct:
        dmap.framework_status = "DIRECT_DEATH_EVIDENCE_FOUND"
    elif has_indirect:
        dmap.framework_status = "INDIRECT_DEATH_EVIDENCE_FOUND"
    else:
        dmap.framework_status = "NO_DEATH_EVIDENCE_FOUND"
    # results status (from the TLF, never the protocol)
    if _has_actual_death_tables(tlf_items):
        dmap.results_status = "ACTUAL_DEATH_RESULTS_FOUND"
    elif zero:
        dmap.results_status = "ZERO_DEATHS_EXPLICITLY_REPORTED"
    else:
        dmap.results_status = "ACTUAL_RESULTS_NOT_FOUND"

    # overall status per scenarios
    if dmap.results_status == "ACTUAL_DEATH_RESULTS_FOUND":
        dmap.overall_status = "ACTUAL_DEATH_RESULTS_FOUND"
    elif dmap.results_status == "ZERO_DEATHS_EXPLICITLY_REPORTED":
        dmap.overall_status = "ZERO_DEATHS_EXPLICITLY_REPORTED"
    elif has_direct:
        dmap.overall_status = "PROTOCOL_FRAMEWORK_ONLY"           # scenario C
    elif has_indirect:
        dmap.overall_status = "PROTOCOL_INDIRECT_EVIDENCE_ONLY"   # scenario D
    else:
        dmap.overall_status = "NO_DEATH_EVIDENCE_FOUND"           # scenario E

    # consolidated PLANNED framework narrative (grouped by theme, deduplicated, provenance kept)
    present = []
    for name, classes, stem in _FRAMEWORK_THEMES:
        secs = sorted({f.source_section for f in usable
                       if f.classification in classes and f.source_section})
        if any(f.classification in classes for f in usable):
            present.append((name, stem, secs))
    dmap.themes = [(n, secs) for (n, _stem, secs) in present]
    if present:
        clauses = "; ".join(stem for (_n, stem, _s) in present)
        lead = ("The protocol addresses deaths within its safety framework"
                if not has_direct else "The protocol addresses deaths as follows")
        dmap.framework_md = (
            f"{lead}: {clauses}. As planned in the protocol, the actual number of deaths, their "
            "causes and their relationship to study treatment are determined from the study "
            "results (below); no death counts are derived from the protocol.")
    return dmap


def death_framework_block(protocol_result, tlf_items=None) -> "tuple[EvidenceBlock | None, DeathMap]":
    """Return (EvidenceBlock | None, DeathMap) for §12.4's PLANNED protocol framework. The block is
    a consolidated, classified, provenance-carrying framework narrative used when there is no
    dedicated deaths section to lift verbatim. None when no usable death framework evidence exists
    (then §12.4 shows the no-source note, unless the TLF supplies actual death tables)."""
    dmap = build_death_map(protocol_result, tlf_items)
    if not dmap.framework_md:
        return None, dmap
    secs = sorted({s for (_n, ss) in dmap.themes for s in ss})
    blk = EvidenceBlock(
        match_type="DEATH_FRAMEWORK",
        source_document="Protocol",
        source_section=(secs[0] if secs else ""),
        source_heading="Deaths — planned safety framework",
        semantic_topic="DEATHS",
        markdown=dmap.framework_md,
        content_type="PARAGRAPH",
    )
    return blk, dmap
