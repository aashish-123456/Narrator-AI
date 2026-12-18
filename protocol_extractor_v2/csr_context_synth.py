"""Protocol+SAP context-paragraph synthesis for CSR §10/11/12 (master prompt: dynamic context).

For each section/subsection this builds ONE coherent 10-12 line (≈150-220 word) CSR context
paragraph by (1) forming a generic semantic profile of the subsection, (2) retrieving ALL relevant
Protocol and SAP passages (semantic concept scoring, not a single keyword), (3) synthesising them —
Protocol = WHAT/WHY/definitions (planned), SAP = HOW (analysis methodology, planned) — into one
paragraph that ends with an explicit transition to the TLF tables/figures that follow (or an
explicit NO_VALID_TLF note). The observed RESULTS are never invented here: this paragraph is
PLANNED context; the numbers live in the TLF beneath it.

Study-independent: the per-subsection `concepts` are generic CSR/ICH-E3 clinical retrieval CUES
(adverse events, safety population, …), NOT study-specific terms — they only steer retrieval over
whatever the uploaded Protocol/SAP actually say. No study names, drugs, diseases or table numbers.

Cross-subsection de-duplication: `covered` (a set of concepts already explained by a parent
subsection) is threaded through so child subsections become progressively more specific (§12 broad
→ §12.2 AE framework → §12.2.2 AE incidence).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from csr_exc import swallow

# ---- generic CSR-structure semantic profiles (retrieval CUES, not study terms) -----------------
# topic + the clinical/statistical CONCEPTS whose presence in the Protocol/SAP is relevant to this
# subsection + the kinds of TLF output expected. Dynamic retrieval is driven by these cues.
_PROFILES: dict = {
    "10":     ("Study Population",
               ["study population", "eligibility", "inclusion", "exclusion", "enrolment",
                "randomisation", "treatment allocation", "disposition", "discontinuation",
                "withdrawal", "completion", "analysis population", "protocol deviation"],
               ["disposition", "analysis populations", "protocol deviations"]),
    "10.1":   ("Disposition of Patients",
               ["disposition", "screened", "enrolled", "randomised", "treated", "completed",
                "discontinued", "withdrawal", "reason for discontinuation", "analysis population"],
               ["disposition", "subject flow"]),
    "10.2":   ("Protocol Deviations",
               ["protocol deviation", "major deviation", "minor deviation", "important deviation",
                "eligibility deviation", "inclusion", "exclusion", "handling of deviations"],
               ["protocol deviations"]),
    "11":     ("Efficacy Evaluation",
               ["efficacy", "objective", "primary endpoint", "secondary endpoint", "exploratory",
                "efficacy variable", "endpoint definition", "assessment", "analysis population",
                "statistical method", "treatment comparison", "responder", "time to event"],
               ["efficacy results", "endpoint analysis", "responder", "time-to-event"]),
    "11.1":   ("Data Sets Analysed",
               ["analysis set", "analysis population", "full analysis set", "intention to treat",
                "per protocol", "efficacy evaluable", "modified intention to treat", "definition"],
               ["analysis populations"]),
    "11.2":   ("Demographic and Baseline Characteristics",
               ["demographic", "baseline", "age", "sex", "race", "ethnicity", "disease",
                "medical history", "baseline characteristic"],
               ["demographics", "baseline characteristics"]),
    "11.4":   ("Study Duration",
               ["study duration", "treatment duration", "follow-up", "observation period",
                "time on study", "exposure period"],
               ["study duration"]),
    "11.5":   ("Efficacy Results",
               ["efficacy", "primary endpoint", "secondary endpoint", "response", "change from "
                "baseline", "treatment difference", "confidence interval", "p-value", "estimand",
                "analysis method", "time to event"],
               ["efficacy results", "endpoint analysis"]),
    "12":     ("Safety Evaluation",
               ["safety", "safety population", "exposure", "adverse event", "treatment-emergent",
                "serious", "severity", "causality", "death", "laboratory", "vital sign",
                "safety analysis"],
               ["exposure", "adverse events", "serious adverse events", "deaths", "laboratory"]),
    "12.1":   ("Extent of Exposure",
               ["exposure", "treatment duration", "dose", "number treated", "safety population",
                "treatment completion", "discontinuation", "exposure analysis", "follow-up"],
               ["exposure", "treatment duration", "dose"]),
    "12.2":   ("Adverse Events",
               ["adverse event", "treatment-emergent", "collection period", "safety population",
                "severity", "seriousness", "causality", "coding", "system organ class",
                "preferred term", "treatment relationship"],
               ["adverse event summary", "incidence"]),
    "12.2.1": ("Brief Summary of Adverse Events",
               ["adverse event", "treatment-emergent", "overall summary", "subjects with",
                "serious", "related", "discontinuation due to", "planned summary"],
               ["overall AE summary"]),
    "12.2.2": ("Incidence of Adverse Events",
               ["adverse event", "incidence", "treatment-emergent", "analysis population",
                "denominator", "treatment group", "system organ class", "preferred term",
                "frequency"],
               ["AE incidence", "SOC/PT"]),
    "12.2.3": ("Treatment-Related Adverse Events",
               ["treatment-related", "drug-related", "device-related", "procedure-related",
                "causality", "relationship", "investigator assessment", "related adverse event"],
               ["treatment-related AE"]),
    "12.2.4": ("Patient-Level Adverse Events",
               ["adverse event", "treatment-emergent", "serious adverse event", "patient-level",
                "adverse event narrative", "individual participant adverse", "listing of adverse"],
               ["patient listing"]),
    "12.3":   ("Serious and Other Significant Adverse Events",
               ["serious adverse event", "sae", "serious device", "procedure-related", "aesi",
                "adverse event of special interest", "mace", "major adverse cardiac",
                "clinically significant", "medically significant", "hospitalis", "hospitaliz",
                "life-threatening"],
               ["serious adverse events", "MACE"]),
    "12.4":   ("Deaths",
               ["death", "mortality", "fatal", "cause of death", "time to death", "survival",
                "relationship to treatment"],
               ["deaths", "mortality", "survival"]),
    "12.5":   ("Clinical Laboratory Evaluation",
               ["laboratory", "haematology", "chemistry", "urinalysis", "parameter",
                "abnormal", "shift", "clinically significant", "reference range"],
               ["laboratory", "shift tables"]),
    "12.5.1": ("Individual Laboratory Parameters",
               ["laboratory parameter", "haematology", "chemistry", "analyte", "unit",
                "change from baseline", "shift"],
               ["parameter-level laboratory"]),
    "12.6":   ("Vital Signs, Physical Findings and Other Safety",
               ["vital sign", "blood pressure", "heart rate", "pulse", "temperature",
                "respiratory rate", "physical examination", "ecg", "electrocardiogram", "weight"],
               ["vital signs", "ECG"]),
    "12.7":   ("Concomitant Medication",
               ["concomitant medication", "concomitant therapy", "prior medication",
                "rescue medication", "prophylaxis", "medication class", "therapeutic class",
                "permitted medication", "prohibited medication"],
               ["concomitant medication"]),
    "12.8":   ("Safety Conclusions",
               ["safety", "overall safety", "tolerability", "benefit-risk", "safety profile"],
               ["safety summary"]),
}

_DEFAULT_TLF = ["the corresponding results"]


@dataclass
class ContextParagraph:
    section: str
    heading: str
    text: str = ""
    tlf_transition: str = ""
    protocol_sources: list = field(default_factory=list)   # [{source,page,evidence}]
    sap_sources: list = field(default_factory=list)
    concepts: list = field(default_factory=list)
    covered_added: list = field(default_factory=list)
    status: str = "GENERATED"          # GENERATED | FALLBACK | NO_SOURCE_CONTEXT
    tlf_present: bool = False

    def to_dict(self) -> dict:
        return {"section": self.section, "heading": self.heading,
                "context_paragraph": {"text": self.text, "target_length": "10-12 lines",
                                      "protocol_sources": self.protocol_sources,
                                      "sap_sources": self.sap_sources},
                "tlf_transition": self.tlf_transition, "status": self.status,
                "tlf_present": self.tlf_present}


def semantic_profile(section: str) -> dict:
    topic, concepts, tlf = _PROFILES.get(section, (section, [], []))
    return {"section": section, "topic": topic, "concepts": list(concepts),
            "expected_tlf_types": list(tlf)}


# ---- retrieval -------------------------------------------------------------------------------
_HEAD_NUM = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+")          # leading "9.5.1.2.2 " section number
_TOC_LINE = re.compile(r"\.{4,}|\s\.\s\.\s\.")             # dotted-leader table-of-contents line
_NOISE = re.compile(                                       # running headers/footers & placeholders
    r"clinical study report template|page\s+\d+\s+of\s+\d+|\[\s*to be entered\s*\]|"
    r"\bconfidential\b|^\s*table of contents|list of (tables|figures|abbreviations)", re.I)
_CITATION = re.compile(r"\bet al\b|\b(19|20)\d\d[a-z]?[.,)]?\s*$|"
                       r"^[A-Z][a-z]+\s+(and|&)\s+[A-Z][a-z]+,", re.I)  # reference-list line
_BULLET = re.compile(r"^[\s•▪●�\-–—•*]+")   # leading bullets/mojibake
_LISTDUMP = re.compile(r"^(open label|double[- ]blind|arm\s|group\s)", re.I)
_FUNC = {"the", "a", "an", "of", "to", "in", "and", "or", "for", "with", "were", "was", "is",
         "are", "will", "be", "by", "that", "this", "on", "as", "at", "from", "which", "each",
         "any", "all", "not", "no", "than", "between", "during", "within", "using", "based"}
# a verb-like token — a real sentence has one; a heading/label fragment usually does not.
_VERBISH = re.compile(
    r"\b(is|are|was|were|will|would|shall|be|been|being|has|have|had|includ|present|specif|defin|"
    r"perform|assess|evaluat|summari[sz]|analys|analyz|use[ds]?|consider|describ|report|categor|"
    r"estimat|compar|conduct|receiv|occur|appl|record|collect|measur|determin|calculat|"
    r"tabulat|graded?|monitor|document)\w*", re.I)


def _is_prose(s: str) -> bool:
    """True when `s` reads like a sentence, not a flattened table / abbreviation list / schedule
    (those are keyword-dense so they out-score real prose in retrieval and must be dropped)."""
    words = s.split()
    if len(words) < 6:
        return False
    func = sum(1 for w in words if w.lower().strip(".,;:()") in _FUNC)
    if func / len(words) < 0.15:                           # too few function words -> a table dump
        return False
    caps = sum(1 for w in words if len(w) >= 2 and w.isupper())
    if caps / len(words) > 0.25:                           # abbreviation/legend heavy -> not prose
        return False
    if len(re.findall(r"\b[A-Za-z]\d\b", s)) >= 3:         # V1 V2 V3 … -> a visit schedule row
        return False
    if not _VERBISH.search(s):                             # no verb -> a heading/label fragment
        return False
    return True


def _clean_passage(s: str) -> str:
    """Turn a raw retrieved chunk into a clean sentence: fix mojibake, drop a leading heading number
    / bullet, collapse whitespace. Returns '' for a chunk that is TOC / list-dump / non-prose."""
    s = (s or "").replace("�", " ").replace("\x07", " ")
    s = re.sub(r"[•▪●▲▼■○–—→]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if _TOC_LINE.search(s) or _NOISE.search(s) or _CITATION.search(s):
        return ""                                           # TOC / running header / placeholder / citation
    s = _BULLET.sub("", s).strip()
    s = _HEAD_NUM.sub("", s).strip()                        # strip a leading section number
    s = _HEAD_NUM.sub("", s).strip()                        # and a second, if the heading nested
    if _LISTDUMP.match(s):                                  # an enumerated arm/group dump line
        return ""
    letters = sum(c.isalpha() for c in s)
    if letters < 20 or letters < 0.5 * len(s):              # mostly numbers/symbols -> not prose
        return ""
    if not _is_prose(s):                                    # flattened table / abbreviation dump
        return ""
    return s


# PROVENANCE (Dec-17 §12 routing audit): planned-context for §10/§11/§12 must come from the
# protocol's METHODS chapters. The Introduction/Background summarises PRIOR studies ("No
# treatment-related severe TEAEs or SAEs were reported" -- the Phase 2 study), and keyword retrieval
# ranked those dense safety sentences HIGHEST, so the LLM re-voiced a prior study's results as this
# study's "planned" safety framework in §12.2.1/12.2.3/12.3/12.5.1. Whole chapters (top-level,
# ALL-CAPS numbered headings) with these titles are excluded; any other sentence that reports an
# OBSERVED outcome is also dropped -- a protocol's only observed results are prior-study data.
_EXCLUDED_CHAPTER_RE = re.compile(
    r"^(?:INTRODUCTION|BACKGROUND(?:\s+INFORMATION)?|TABLE\s+OF\s+CONTENTS\b.*|"
    r"LIST\s+OF\s+(?:TABLES|FIGURES|ABBREVIATIONS)\b.*|(?:LIST\s+OF\s+)?REFERENCES|BIBLIOGRAPHY|"
    r"APPENDI(?:X|CES)\b.*|PUBLICATION\s+POLICY|SUMMARY\s+OF\s+CHANGES)$", re.I)
_OBSERVED_RESULT_RE = re.compile(
    r"\b(?:was|were)\s+(?:reported|observed|identified|noted)\b|\bwell[-\s]tolerated\b|"
    r"\bin\s+\d+\s+(?:participants?|patients?|subjects?)\s+each\b|"
    r"\b(?:have|has)\s+been\s+(?:reported|observed|identified)\b|"
    r"\bthere\s+(?:were|was)\s+(?:also\s+)?no\b|\bidentified\s+to\s+date\b",
    re.I)


def _methods_lines(lines: list[str]) -> list[str]:
    """Drop every line that sits inside an excluded (background / non-methods) top-level chapter."""
    try:
        from csr_section12_evidence import _title_of
    except Exception:
        return lines
    out, skip = [], False
    for ln in lines:
        try:
            num, title, shaped = _title_of(ln)
        except Exception:
            num, title, shaped = "", "", False
        t = (title or "").strip()
        if (num and re.fullmatch(r"\d{1,2}\.?", num.strip()) and shaped and t
                and t.isupper() and len(t) < 90):
            skip = bool(_EXCLUDED_CHAPTER_RE.match(t))      # a new top-level chapter starts
            if skip:
                continue
        if not skip:
            out.append(ln)
    return out


def _sentences(result) -> list[str]:
    try:
        from csr_section12_evidence import _heading_lines, _reflow_wrapped
        lines, _r = _heading_lines(result)
        text = _reflow_wrapped("\n".join(_methods_lines(lines)))
    except Exception:
        return []
    # split on sentence boundaries, hard line breaks AND list bullets -- a bulleted objectives list
    # otherwise merged into one "sentence" ("...on-demand treatment of HAE attacks • To assess the PK
    # ... in a non-attack state"), which made §12.8 claim safety was assessed only in <18-year-olds.
    raw = re.split(r"(?<=[.;:])\s+|\n+|\s+[•●▪]\s+", text)
    out, seen = [], set()
    for r in raw:
        s = _clean_passage(r)
        if not (30 <= len(s) <= 400):
            continue
        if _OBSERVED_RESULT_RE.search(s):                   # observed outcome = prior-study data
            continue
        if s.count(")") > s.count("("):                     # orphan ")" = spliced/truncated passage
            continue                                        # (e.g. two objectives fused: "... <18 years) in a non-attack state")
        key = s.lower()[:80]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


# Efficacy-instrument / endpoint prose that must NOT bleed into a §12 SAFETY narrative
# (blueprint Rule 10: efficacy results must not be placed in a safety subsection). These are
# efficacy-specific signals that generic safety concepts (e.g. "significant", "composite") would
# otherwise pull in — e.g. the AMRA-3/AMRA-5 composite-score sentences that leaked into §12.3.
_EFFICACY_PROSE_RE = re.compile(
    r"\bAMRA(?:-?\d)?\b|\bPGI-?[CS]\b|patient\s+global\s+impression|"
    r"composite\s+score|composite\s+(?:variable\s+)?strateg|symptom\s+relief|"
    r"time\s+to\s+onset|primary\s+endpoint|secondary\s+endpoint|efficacy\s+endpoint|"
    r"efficacy\s+result|supplemental\s+(?:listing|analys)|"
    # estimand / intercurrent-event (ICE) framework language — efficacy analysis constructs that
    # must never populate a §12 SAFETY subsection (e.g. §12.7 Concomitant Medication pulled these
    # in via the shared "rescue medication" keyword). Dec-16 §12 QA.
    r"estimand|intercurrent\s+event|\bICE\b|right[-\s]?censor|time[-\s]?to[-\s]?event|"
    r"treatment\s+policy\s+strateg|treatment\s+failure|hypothetical\s+strateg|"
    r"while[-\s]?on[-\s]?treatment|censor\w*\s+at\s+time",
    re.I,
)


def _drop_efficacy_prose(passages: list[dict]) -> list[dict]:
    """Remove efficacy-instrument/endpoint sentences from retrieved passages (used for §12)."""
    return [p for p in passages if not _EFFICACY_PROSE_RE.search(p.get("evidence", ""))]


# Eligibility-criterion prose (age/body-weight bounds, childbearing potential, inclusion/
# exclusion criteria) that must NOT leak into a §12 safety narrative — it belongs in §9/§10.
# Deliberately NARROW (eligibility BOUNDS only), so legitimate §12.5 lab terms like
# "pregnancy test" / "urinalysis" are untouched. (csr-verify checklist item 10: §12.6 leak.)
_CRITERION_PROSE_RE = re.compile(
    r"\binclusion\s+criteri|\bexclusion\s+criteri|eligibility\s+criteri|"
    r"body\s+weight\s*[≥>=]\s*\d+\s*kg|[≥>=]\s*\d+\s*kg\s+body\s+weight|"
    r"\d+\s*to\s*[≤<=]?\s*\d+\s*years",
    re.I,
)


def _drop_criterion_prose(passages: list[dict]) -> list[dict]:
    """Remove eligibility-criterion sentences from retrieved passages (used for §12)."""
    return [p for p in passages if not _CRITERION_PROSE_RE.search(p.get("evidence", ""))]


# Prose that must NOT enter a §12 LAB / VITAL-SIGNS narrative: enrollment-geography / targets,
# study-drug accountability / destruction, and NONCLINICAL / animal-toxicology statements.
# (Dec-15 review: §12.5.1 showed US-enrollment / long-term-prophylaxis / unused-drug-destruction
# text, and §12.6 carried a rat-reproductive-tract / organ-weight nonclinical statement.)
# Narrow, so real lab analytes / vital-sign measurements are untouched.
_NONSAFETY_PROSE_RE = re.compile(
    r"enroll?\s+approximately|%\s+of\s+participants?\s+in\s+the\s+(?:united|us\b)|"
    r"\bunited\s+states\b|\bpuerto\s+rico\b|enrol\w*\s+target|"
    r"unused\s+study\s+drug|study\s+drug\s+(?:destruction|accountability)|\bdestruction\b|"
    r"\bnon[-\s]?clinical\b|\btoxicolog|\banimal\b|\brat\b|\brats\b|reproductive\s+tract|"
    r"histopatholog|organ\s+weight|"
    # study-population mix / enrolment rationale (Dec-17: "The target proportion of participants
    # using long-term prophylactic medication is intended to increase ..." leaked into §12.5.1)
    r"target\s+proportion\s+of\s+participants|prophylactic\s+medication\s+is\s+intended",
    re.I,
)


def _drop_nonsafety_prose(passages: list[dict]) -> list[dict]:
    """Remove enrollment-geography / drug-accountability / nonclinical-tox sentences (§12.5/12.6)."""
    return [p for p in passages if not _NONSAFETY_PROSE_RE.search(p.get("evidence", ""))]


# Adverse-event anchor: a §12.2.x subsection is strictly about adverse events, so every passage
# that opens it must carry an AE signal. Without this, generic concepts ("individual", "listing",
# "narrative", "subject") let efficacy-subgroup and administrative sentences fill §12.2.4. (Dec-16
# §12 QA: §12.2.4 Patient-Level Adverse Events had pulled "individual efficacy results in
# supplemental listings" and "protocol approved by the sponsor".)
_AE_ANCHOR_RE = re.compile(
    r"adverse\s+event|adverse\s+reaction|treatment[-\s]?emergent|\bTEAE\b|\bSAE\b|\bAE\b|"
    r"serious\s+adverse|side\s+effect|tolerabilit|safety\s+(?:event|finding)|"
    r"system\s+organ\s+class|preferred\s+term",
    re.I,
)


def _require_ae_anchor(passages: list[dict]) -> list[dict]:
    """Keep only passages carrying an adverse-event signal (used for §12.2.x AE subsections)."""
    return [p for p in passages if _AE_ANCHOR_RE.search(p.get("evidence", ""))]


def _score(sent: str, concepts: list[str]) -> int:
    low = sent.lower()
    return sum(1 for c in concepts if c in low)


def retrieve(result, concepts: list[str], source_label: str, *, cap: int = 8) -> list[dict]:
    """Relevant passages from ONE document, scored by how many of the subsection's concepts they
    mention (semantic coverage, not a single keyword). De-duplicated, best first."""
    if result is None or not concepts:
        return []
    scored = []
    seen: set = set()
    for s in _sentences(result):
        sc = _score(s, concepts)
        if sc <= 0:
            continue
        key = re.sub(r"\s+", " ", s.lower())[:80]
        if key in seen:
            continue
        seen.add(key)
        scored.append({"source": source_label, "page": None, "evidence": s, "score": sc})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:cap]


# ---- synthesis -------------------------------------------------------------------------------
def _transition(tlf_names, expected_tlf: list[str], *, is_parent: bool = False):
    """(transition_sentence, tlf_present). tlf_present is True (tables follow), False (a leaf with
    no validated table), or None (a parent/overview section whose tables live in its subsections)."""
    if is_parent:
        return ("The following subsections present the planned analyses and, where available, the "
                "corresponding observed results.", None)
    names = [n for n in (tlf_names or []) if n]
    if names:
        shown = "; ".join(names[:6])
        return (f"The following table(s) present the corresponding observed results: {shown}.", True)
    return ("No validated TLF table was identified for this analysis in the supplied package.", False)


_SYS = (
    "You are a medical writer composing the planned-context paragraph that OPENS a CSR subsection "
    "(v3 population rules). Write ONE connected narrative (~150–220 words) in clinical CSR register.\n"
    "Open with direct factual content about what the protocol planned for this topic — never "
    "'This section/subsection evaluates…' or any meta-commentary about the report structure.\n"
    "Then: protocol definitions (population, criteria, endpoints, assessment windows) in planning tense; "
    "then SAP analysis intent ONLY if the supplied SAP matches this study (ignore foreign SAP text).\n"
    "PLANNED context ONLY — no observed results, counts, p-values, or 'assessed/were' for outcomes.\n"
    "Rephrase source evidence; do not copy side-headings or TOC fragments. Do not repeat concepts "
    "listed as already covered by a parent subsection.\n"
    "End with EXACTLY the provided transition sentence, verbatim, as the final sentence.\n"
    "Reply with ONE JSON object: {\"paragraph\": \"...\"}."
)


def _prompt(profile: dict, proto: list[dict], sap: list[dict], transition: str,
            covered: set) -> str:
    def _fmt(items):
        return "\n".join(f"- {it['evidence']}" for it in items[:8]) or "(none retrieved)"
    cov = ", ".join(sorted(covered)) if covered else "(none)"
    return (
        f"CSR SECTION/SUBSECTION: {profile['section']} — {profile['topic']}\n"
        f"THIS SUBSECTION EVALUATES (topic cues): {', '.join(profile['concepts'])}\n"
        f"ALREADY EXPLAINED BY A PARENT SUBSECTION (do not repeat): {cov}\n\n"
        "PROTOCOL EVIDENCE — what was planned / defined / assessed (understand & rephrase, do not "
        f"copy):\n{_fmt(proto)}\n\n"
        "SAP EVIDENCE — how it was planned to be analysed (understand & rephrase, do not copy):\n"
        f"{_fmt(sap)}\n\n"
        f"FINAL SENTENCE (use verbatim as the last sentence): {transition}\n\n"
        "Now write the single connected planned-context paragraph that bridges this framework to the "
        "results below, as the specified JSON."
    )


def _fallback(profile: dict, proto: list[dict], sap: list[dict], transition: str) -> str:
    """Deterministic structured bridge used when the model is unavailable. It follows the same
    topic → protocol framework → SAP analysis → transition structure, using only clean complete
    sentences (never a raw side-heading), and states honestly when a source is thin."""
    topic = profile["topic"].lower()
    bits = [f"Per the protocol, the planned framework for {topic} was defined as follows."]
    pv = [p["evidence"] for p in proto if _complete(p["evidence"])][:2]
    sv = [s["evidence"] for s in sap if _complete(s["evidence"])][:2]
    if pv:
        bits.append("The protocol defines the relevant framework for this assessment: "
                    + " ".join(_trim(x) + "." for x in pv))
    if sv:
        bits.append("The statistical analysis plan specifies the analysis approach: "
                    + " ".join(_trim(x) + "." for x in sv))
    if not pv and not sv:
        bits.append("The supplied Protocol and SAP did not provide specific planned content for "
                    "this topic.")
    bits.append(transition)
    return " ".join(b.rstrip(".") + "." for b in bits)


def _complete(s: str) -> bool:
    """A well-formed sentence (has a verb-like word) — filters residual heading/fragment lines the
    deterministic fallback would otherwise dump verbatim."""
    return bool(_VERBISH.search(s or ""))


def _trim(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s[:220]


_META_OPEN = re.compile(
    r"^This (?:section|subsection) (?:evaluates|describes|presents|focuses on)[^.]*\.\s*",
    re.I,
)


_STANDALONE_NA = re.compile(r"(?:(?<=[.!?])|^)\s*not\s+applicable\.(?=\s|$)", re.I)


def _scrub_context_meta(text: str) -> str:
    if not text:
        return text
    text = _META_OPEN.sub("", text.strip(), count=1).strip()
    # drop a stray standalone "Not applicable." sentence the model sometimes inserts (the user
    # explicitly does not want "Not Applicable" filler in §12). Only removes it as a whole sentence,
    # never inside a clause like "...was not applicable to...". Dec-16 §12 QA.
    text = _STANDALONE_NA.sub(" ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


_AUX = r"(?:\s+(?:was|were|is|are|be|been|has|have|had))?"


def _loose_transition_pattern(transition: str) -> "re.Pattern | None":
    """A fuzzy matcher for a transition sentence that tolerates a dropped/added auxiliary verb and
    flexible whitespace, so a model PARAPHRASE ("no validated TLF table identified…" vs "…table was
    identified…") is still recognised as the transition and de-duplicated."""
    words = [w for w in (transition or "").strip().rstrip(".").split()
             if w.lower() not in ("was", "were", "is", "are", "be", "been", "has", "have", "had")]
    if len(words) < 3:
        return None
    body = (_AUX + r"\s+").join(re.escape(w) for w in words)
    lead = r"\s*(?:[,;:.]\s*)?(?:\b(?:and|while|with|but)\s+)?"
    return re.compile(lead + body + r"\s*\.?", re.I)


def _dedupe_transition(text: str, transition: str) -> str:
    """Ensure the transition appears EXACTLY ONCE, as the final sentence. The LLM is asked to end
    with the transition verbatim, but it also tends to weave the same clause into the body (e.g.
    "..., and no validated TLF table was identified...") and then append it again — producing a
    doubled sentence. Strip every occurrence (with any leading connector/punctuation) and re-append
    one clean copy. Also guarantees presence if the model dropped it. (Dec-16 §12 QA.)"""
    t = (transition or "").strip().rstrip(".")
    if not t:
        return (text or "").strip()
    body = text or ""
    # exact-match strip first, then a loosened pass that also catches model paraphrases of the
    # transition (e.g. a dropped auxiliary verb: "...table identified..." vs "...table was identified...").
    pat = re.compile(r"\s*(?:[,;:.]\s*)?(?:\b(?:and|while|with|but)\s+)?" + re.escape(t) + r"\s*\.?",
                     re.I)
    body = pat.sub(" ", body)
    loose = _loose_transition_pattern(t)
    if loose is not None:
        body = loose.sub(" ", body)
    body = re.sub(r"\s{2,}", " ", body)
    body = re.sub(r"\s+([.,;:])", r"\1", body).strip()
    body = body.rstrip(" ,;:.").strip()
    return (body + ". " + t + "." ) if body else (t + ".")


_PARENTS = {"10", "11", "12", "12.2"}


def _sap_for_context(protocol_result, sap_result):
    """Drop foreign SAP so warts/HIV analysis text never enters COPD contexts."""
    if sap_result is None or protocol_result is None:
        return sap_result
    try:
        import csr_synopsis

        if csr_synopsis._sap_matches_protocol(protocol_result, sap_result):
            return sap_result
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_context_synth")
    return None


def build_subsection_context(section: str, protocol_result=None, sap_result=None,
                             tlf_names=None, *, covered: set | None = None,
                             use_llm: bool = True, is_parent: bool | None = None) -> ContextParagraph:
    """Build the synthesised planned-context paragraph for one section/subsection. `covered` is the
    set of concepts already explained by parent subsections (updated in place for progressive
    specificity). `tlf_names` are the validated tables that will be shown beneath the paragraph."""
    prof = semantic_profile(section)
    covered = covered if covered is not None else set()
    cp = ContextParagraph(section=section, heading=prof["topic"], concepts=prof["concepts"])
    sap_result = _sap_for_context(protocol_result, sap_result)
    proto = retrieve(protocol_result, prof["concepts"], "PROTOCOL")
    sap = retrieve(sap_result, prof["concepts"], "SAP")
    # §12 is a SAFETY section: strip any efficacy-instrument/endpoint sentences a generic concept
    # pulled in, so efficacy prose (AMRA/PGI/composite-score/endpoints) never enters a §12 narrative
    # (blueprint Rule 10). §11 efficacy subsections are left untouched.
    if str(section).startswith("12"):
        proto = _drop_criterion_prose(_drop_efficacy_prose(proto))
        sap = _drop_criterion_prose(_drop_efficacy_prose(sap))
        # §12.5/§12.5.1 (labs) and §12.6 (vitals/ECG): also strip enrollment-geography,
        # study-drug accountability/destruction and nonclinical/animal-toxicology sentences.
        if str(section) in ("12.5", "12.5.1", "12.6"):
            proto = _drop_nonsafety_prose(proto)
            sap = _drop_nonsafety_prose(sap)
        # §12.2.x (Adverse Events family): every opening passage must carry an AE signal, so generic
        # concepts ("individual", "listing", "narrative") cannot pull in efficacy-subgroup or
        # administrative sentences. (Dec-16 §12 QA: §12.2.4.)
        if str(section).startswith("12.2"):
            proto = _require_ae_anchor(proto)
            sap = _require_ae_anchor(sap)
    # the same sentence can be retrieved from both documents — keep it under the Protocol only, so
    # the SAP passages are genuinely the analysis-methodology content (no duplicate lines).
    _pkeys = {p["evidence"].lower()[:80] for p in proto}
    sap = [s for s in sap if s["evidence"].lower()[:80] not in _pkeys]
    cp.protocol_sources = [{"source": "PROTOCOL", "page": p["page"], "evidence": p["evidence"]}
                           for p in proto]
    cp.sap_sources = [{"source": "SAP", "page": p["page"], "evidence": p["evidence"]} for p in sap]
    if is_parent is None:
        is_parent = section in _PARENTS
    transition, present = _transition(tlf_names, prof["expected_tlf_types"], is_parent=is_parent)
    cp.tlf_transition = transition
    cp.tlf_present = present

    if not proto and not sap:
        cp.status = "NO_SOURCE_CONTEXT"
        cp.text = _dedupe_transition(
            f"This subsection addresses {prof['topic'].lower()}. The supplied Protocol and "
            f"SAP did not provide specific planned content for this topic.", transition)
        return cp

    data = None
    if use_llm:
        data = _llm_synthesise(prof, proto, sap, transition, covered)
    if data and data.get("paragraph"):
        cp.text = _scrub_context_meta(data["paragraph"].strip())
        cp.status = "GENERATED"
    else:
        cp.text = _scrub_context_meta(_fallback(prof, proto, sap, transition))
        cp.status = "FALLBACK"
    # collapse any duplicated transition the model wove into the body + appended, and guarantee the
    # transition is the single final sentence (guards against a model that dropped it). Dec-16 §12 QA.
    cp.text = _dedupe_transition(cp.text, transition)
    # progressive specificity: record this subsection's concepts as covered for children
    newly = [c for c in prof["concepts"] if c not in covered]
    covered.update(prof["concepts"])
    cp.covered_added = newly
    return cp


def _llm_synthesise(profile, proto, sap, transition, covered):
    import csr_llm_json

    rules = csr_llm_json.sections_4_14_rules_excerpt()
    system = _SYS + (
        "\n\nCSR population rules (§4–§14, excerpt):\n" + rules if rules else ""
    )
    data, _err = csr_llm_json.ask_json(
        system=system,
        prompt=_prompt(profile, proto, sap, transition, covered),
        max_tokens=1000,
        retries=2,
    )
    return data


# ---- section orchestrator --------------------------------------------------------------------
# child subsections in render order per top-level section, so `covered` flows parent → child
_ORDER = {
    "12": ["12", "12.1", "12.2", "12.2.1", "12.2.2", "12.2.3", "12.2.4", "12.3", "12.4",
           "12.5", "12.5.1", "12.6", "12.7", "12.8"],
    "11": ["11", "11.1", "11.2", "11.4", "11.5"],
    "10": ["10", "10.1", "10.2"],
}


def build_section_contexts(top: str, protocol_result=None, sap_result=None,
                           tlf_by_section: dict | None = None, *, use_llm: bool = True) -> dict:
    """All context paragraphs for a top-level section, threading `covered` for progressive
    specificity. `tlf_by_section` maps a subsection -> [table names] to show beneath it."""
    tlf_by_section = tlf_by_section or {}
    covered: set = set()
    out: dict = {}
    for sec in _ORDER.get(top, [top]):
        out[sec] = build_subsection_context(
            sec, protocol_result, sap_result, tlf_by_section.get(sec), covered=covered,
            use_llm=use_llm)
    return out
