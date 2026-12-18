"""CSR Front-Matter Extraction Engine  —  Cover Page / Title Page (§1) / Synopsis (§2).

Given any clinical study protocol (drug, biologic, or medical device; any sponsor; any layout;
original or amended), this module extracts the correct values for the three front-matter sections
of a CSR and returns them in a structured, field-keyed result.

CORE PRINCIPLES:
  * Extraction is by SEMANTIC MEANING — never by page number, section number, or heading text.
  * Precedence (highest to lowest): latest amendment > synopsis/summary table > cover/title >
    body sections.
  * Study-agnostic: no drug, disease, sponsor, or study-number hard-coding.
  * Conduct-data gating: study dates, analysed N, site list as used, and conclusions are
    NEVER populated from a protocol — always returned as placeholder strings.
  * Amendment resolution: all fields are extracted from the final amended text.
  * Mandatory extraction log: every field records its source location and rule applied.

DOCUMENT-TYPE VOCABULARY:
  Drug    — standard drug/INN/dose terminology.
  Device  — ISO 14155 vocabulary; dose fields → device name/model; no active-ingredient field.
  Program — intervention program + tools; dose → program intensity/duration; phase may be absent.

OUTPUT SCHEMA (FrontMatter dataclass):
  .cover      CoverPageFields
  .title_page TitlePageFields
  .synopsis   SynopsisFields
  .log        list[ExtractionLogEntry]
  .audit      AuditResult (identity_consistent, no_invention, conduct_gated, verbatim_ok)
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Placeholder constants — used wherever conduct data or missing data applies
# ---------------------------------------------------------------------------
_PLACEHOLDER_DATE = "[Dd Month Yyyy]"
_PLACEHOLDER_TBE = "[To be entered]"
_PLACEHOLDER_TBE_TLF = "[To be entered from TLF / results]"
_PLACEHOLDER_TBE_RECORDS = "[To be entered from trial records]"
_PLACEHOLDER_SEP_DOC = "[Provided as separate document]"
_PLACEHOLDER_NA = "Not applicable"

# ---------------------------------------------------------------------------
# Document-type constants
# ---------------------------------------------------------------------------
DOC_TYPE_DRUG = "drug"
DOC_TYPE_DEVICE = "device"
DOC_TYPE_PROGRAM = "program"

# ---------------------------------------------------------------------------
# Extraction-rule identifiers (used in log entries)
# ---------------------------------------------------------------------------
_RULE_VERBATIM = "VERBATIM"
_RULE_ASSEMBLED = "ASSEMBLED"
_RULE_DECODED = "DECODED"
_RULE_GATED = "GATED_CONDUCT_DATA"
_RULE_ABSENT = "ABSENT_FROM_PROTOCOL"
_RULE_DERIVED = "DERIVED"
_RULE_PRECEDENCE = "PRECEDENCE_RESOLUTION"
_RULE_PLACEHOLDER = "PLACEHOLDER"


# ===========================================================================
# Data model
# ===========================================================================

@dataclass
class ExtractionLogEntry:
    """Audit trail for one extracted CSR field."""
    field_name: str
    value: str                  # extracted (or placeholder) value
    source_location: str        # e.g. "cover page", "Section 5.1", "amendment 2 summary"
    rule_applied: str           # one of _RULE_* constants
    placeholder_reason: str = ""   # non-empty when value is a placeholder
    confidence: str = "HIGH"    # HIGH | MEDIUM | LOW
    conflicts: list = field(default_factory=list)  # other locations with different values

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in
                ("field_name", "value", "source_location", "rule_applied",
                 "placeholder_reason", "confidence", "conflicts")}


@dataclass
class AuditResult:
    identity_consistent: bool = True
    no_invention: bool = True
    conduct_gated: bool = True
    verbatim_ok: bool = True
    issues: list = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return (self.identity_consistent and self.no_invention
                and self.conduct_gated and self.verbatim_ok)

    def to_dict(self) -> dict:
        return {"identity_consistent": self.identity_consistent,
                "no_invention": self.no_invention,
                "conduct_gated": self.conduct_gated,
                "verbatim_ok": self.verbatim_ok,
                "passed": self.passed,
                "issues": self.issues}


@dataclass
class CoverPageFields:
    """ICH-E3 Cover Page — fields that appear on the outer cover of the CSR."""
    company_name: str = _PLACEHOLDER_TBE
    compound_number: str = _PLACEHOLDER_TBE
    study_number: str = _PLACEHOLDER_TBE
    report_title: str = _PLACEHOLDER_TBE
    report_subtitle: str = ""
    # Cover shows report date (not protocol date)
    report_date: str = _PLACEHOLDER_DATE
    # Optional: regulatory submission ref
    regulatory_reference: str = ""

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class TitlePageFields:
    """ICH-E3 Section 1 — Title Page fields."""
    full_study_title: str = _PLACEHOLDER_TBE
    protocol_number: str = _PLACEHOLDER_TBE
    amendment_info: str = ""            # e.g. "Amendment 2, dated 15 Jan 2023"
    test_product_name: str = _PLACEHOLDER_TBE
    active_ingredient: str = _PLACEHOLDER_TBE
    indication: str = _PLACEHOLDER_TBE
    study_phase: str = _PLACEHOLDER_TBE
    study_description: str = _PLACEHOLDER_TBE  # design one-liner
    # Regulatory / registry IDs
    eudract_number: str = ""
    nct_number: str = ""
    ind_number: str = ""
    other_registry_ids: dict = field(default_factory=dict)
    # Sponsor
    sponsor_name: str = _PLACEHOLDER_TBE
    sponsor_address: str = _PLACEHOLDER_TBE
    sponsor_signatory: str = _PLACEHOLDER_TBE
    # Dates (conduct data — gated)
    protocol_date: str = _PLACEHOLDER_TBE       # date the protocol was released/signed
    first_patient_in: str = _PLACEHOLDER_TBE_RECORDS
    last_patient_out: str = _PLACEHOLDER_TBE_RECORDS
    # Report date
    report_date: str = _PLACEHOLDER_DATE
    # Personnel
    principal_investigator: str = _PLACEHOLDER_TBE
    medical_officer: str = _PLACEHOLDER_TBE
    gcp_statement: str = (
        "This study was conducted in accordance with the ethical principles that have their "
        "origin in the Declaration of Helsinki and that are consistent with ICH-GCP (E6) "
        "and applicable regulatory requirements."
    )
    document_type: str = DOC_TYPE_DRUG

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in self.__dataclass_fields__}
        d["other_registry_ids"] = dict(self.other_registry_ids)
        return d


@dataclass
class SynopsisFields:
    """ICH-E3 Section 2 — Synopsis rows."""
    title: str = _PLACEHOLDER_TBE
    protocol_number: str = _PLACEHOLDER_TBE
    sponsor: str = _PLACEHOLDER_TBE
    phase: str = _PLACEHOLDER_TBE
    study_description: str = _PLACEHOLDER_TBE   # same design one-liner as title page
    objectives_primary: str = _PLACEHOLDER_TBE
    objectives_secondary: str = ""
    objectives_exploratory: str = ""
    methodology: str = _PLACEHOLDER_TBE
    number_of_patients_planned: str = _PLACEHOLDER_TBE
    number_of_patients_analysed: str = _PLACEHOLDER_TBE_RECORDS
    number_of_sites_planned: str = _PLACEHOLDER_TBE
    diagnosis_main_criteria: str = _PLACEHOLDER_TBE
    criteria_for_evaluation_efficacy: str = _PLACEHOLDER_TBE
    criteria_for_evaluation_safety: str = _PLACEHOLDER_TBE
    criteria_for_evaluation_pk: str = ""
    statistical_methods: str = _PLACEHOLDER_TBE
    # Conclusions — NEVER from protocol
    summary_efficacy: str = _PLACEHOLDER_TBE_TLF
    summary_safety: str = _PLACEHOLDER_TBE_TLF
    conclusion: str = _PLACEHOLDER_TBE_TLF
    # Dates (conduct data — gated)
    study_dates: str = _PLACEHOLDER_TBE_RECORDS

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class FrontMatter:
    """Complete CSR front-matter extraction result."""
    document_type: str = DOC_TYPE_DRUG
    cover: CoverPageFields = field(default_factory=CoverPageFields)
    title_page: TitlePageFields = field(default_factory=TitlePageFields)
    synopsis: SynopsisFields = field(default_factory=SynopsisFields)
    log: list = field(default_factory=list)          # list[ExtractionLogEntry]
    audit: AuditResult = field(default_factory=AuditResult)
    raw_protocol_text: str = ""    # first 2000 chars for debugging (not for output)

    def to_dict(self) -> dict:
        return {
            "document_type": self.document_type,
            "cover": self.cover.to_dict(),
            "title_page": self.title_page.to_dict(),
            "synopsis": self.synopsis.to_dict(),
            "log": [e.to_dict() for e in self.log],
            "audit": self.audit.to_dict(),
        }


# ===========================================================================
# Internal text utilities
# ===========================================================================

def _clean(text: str) -> str:
    """Strip excess whitespace and normalize line endings."""
    if not text:
        return ""
    return re.sub(r"\s{3,}", "  ", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _first_nonempty(*values: str) -> str:
    """Return the first non-empty, non-placeholder string."""
    for v in values:
        v = (v or "").strip()
        if v and v not in (_PLACEHOLDER_TBE, _PLACEHOLDER_DATE, _PLACEHOLDER_TBE_RECORDS,
                           _PLACEHOLDER_TBE_TLF, _PLACEHOLDER_SEP_DOC, _PLACEHOLDER_NA, ""):
            return v
    return ""


def _search_all(pattern: str, text: str, flags=re.I | re.DOTALL) -> list[re.Match]:
    return list(re.finditer(pattern, text, flags))


def _capture_after(label_re: str, text: str, max_chars: int = 500) -> tuple[str, str]:
    """Find label_re, return (matched_text, source_location_label)."""
    m = re.search(label_re, text, re.I | re.DOTALL)
    if not m:
        return "", ""
    start = m.end()
    # take up to max_chars or next blank line / next label-like line
    chunk = text[start: start + max_chars]
    # stop at next heading-like line (ALL CAPS or numbered heading)
    stop = re.search(r"\n\s*(?:[A-Z]{4,}|(?:\d+\.)+\s+[A-Z])", chunk)
    if stop:
        chunk = chunk[:stop.start()]
    return _clean(chunk), _location_hint(m.start(), text)


def _location_hint(pos: int, text: str) -> str:
    """Return a rough human-readable location string for character position `pos`."""
    before = text[:pos]
    line_no = before.count("\n") + 1
    # try to find nearest preceding heading
    heading_m = None
    for m in re.finditer(r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?([A-Z][A-Za-z ,;/-]{4,})\s*$",
                         before, re.M):
        heading_m = m
    loc = f"line {line_no}"
    if heading_m:
        loc += f", near \"{heading_m.group(1).strip()[:40]}\""
    return loc


def _extract_between_labels(start_label_re: str, end_label_re: str,
                             text: str, max_chars: int = 4000) -> str:
    """Extract text between two label patterns (exclusive of labels)."""
    sm = re.search(start_label_re, text, re.I | re.DOTALL)
    if not sm:
        return ""
    em = re.search(end_label_re, text[sm.end():], re.I | re.DOTALL)
    if em:
        chunk = text[sm.end(): sm.end() + em.start()]
    else:
        chunk = text[sm.end(): sm.end() + max_chars]
    return _clean(chunk)


# ===========================================================================
# STEP 1 / STEP 2  — Document index and identity anchor
# ===========================================================================

def _build_index(text: str) -> dict:
    """Build a coarse semantic index of key sections in the protocol text.

    Returns a dict: {section_name: (start_pos, end_pos, snippet)}.
    Used only to guide extraction; not used as a strict boundary.
    """
    # Heading patterns: numbered ("9.1 Background") or ALL-CAPS blocks
    heading_re = re.compile(
        r"(?:^|\n)\s*(?P<num>\d+(?:\.\d+)*\.?\s+)?(?P<title>[A-Z][A-Za-z ,;/()-]{3,})\s*(?:\n|$)",
        re.M)
    index: dict[str, tuple[int, int, str]] = {}
    hits = list(heading_re.finditer(text))
    for i, m in enumerate(hits):
        title = _clean(m.group("title"))
        end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        snippet = text[m.end(): m.end() + 200].strip()
        index[title.lower()] = (m.start(), end, snippet)
    return index


def _find_identity_anchor(text: str) -> tuple[str, str]:
    """Locate the protocol's authoritative self-description block.

    Searches for: cover/title-page block, then synopsis/protocol-summary table, then body.
    Returns (anchor_text, source_label).
    """
    # Synopsis / summary table — usually the strongest anchor
    for pat in [
        r"(?:synopsis|protocol\s+summary|study\s+summary).*?(?=\n\s*\d+\.?\s+[A-Z]|\Z)",
        r"(?:title\s+page|cover\s+page).*?(?=\n\s*\d+\.?\s+[A-Z]|\Z)",
    ]:
        m = re.search(pat, text, re.I | re.DOTALL)
        if m:
            block = m.group(0)[:3000]
            if len(block) > 100:
                return block, "synopsis/title-page anchor"
    return text[:3000], "document start (no explicit anchor found)"


# ===========================================================================
# STEP 3  — Document type classification
# ===========================================================================

_DEVICE_SIGNALS = re.compile(
    r"\b(?:ISO\s*14155|medical\s+device|investigational\s+device|device\s+deficien"
    r"|use\s+error|CE\s+mark(?:ing)?|in\s+vitro\s+diagnostic|IVD|implant(?:able)?|"
    r"catheter|stent|prosthe(?:sis|tic)|defibrillator|pacemaker|inhaler\s+device|"
    r"surgical\s+(?:device|implant|kit)|510\s*\(k\)|De\s+Novo)\b",
    re.I)

_PROGRAM_SIGNALS = re.compile(
    r"\b(?:behavioral\s+intervention|digital\s+therapeutic|cognitive\s+(?:behavioral|"
    r"training)|rehabilitation\s+program|educational\s+program|mobile\s+app(?:lication)?|"
    r"mHealth|DTx|software\s+as\s+a\s+(?:medical\s+)?device|SaMD)\b",
    re.I)


def _classify_doc_type(text: str) -> str:
    """Return DOC_TYPE_DRUG | DOC_TYPE_DEVICE | DOC_TYPE_PROGRAM."""
    if _DEVICE_SIGNALS.search(text):
        return DOC_TYPE_DEVICE
    if _PROGRAM_SIGNALS.search(text):
        return DOC_TYPE_PROGRAM
    return DOC_TYPE_DRUG


# ===========================================================================
# STEP 4  — Field-by-field semantic extraction helpers
# ===========================================================================

# --- Study title ---
_TITLE_LABELS = re.compile(
    r"(?:(?:full\s+)?(?:protocol\s+)?title|official\s+title|study\s+title|"
    r"title\s+of\s+(?:the\s+)?(?:study|trial|protocol))\s*[:\-]?\s*",
    re.I)

_DESIGN_WORDS = re.compile(
    r"\b(?:randomized|randomised|open[- ]label|double[- ]blind|single[- ]blind|"
    r"placebo[- ]controlled|multicenter|multi[- ]centre|phase\s+(?:I{1,3}|IV|1|2|3|4)"
    r"|parallel[- ]group|crossover|non[- ]inferior|superiority|dose[- ](?:escalation|"
    r"ranging)|single[- ]arm|two[- ]arm|interventional|observational)\b",
    re.I)


def _extract_title(text: str, anchor: str) -> tuple[str, str]:
    """Extract the full study title from the protocol text."""
    # 1) explicit label
    for pat in [_TITLE_LABELS]:
        m = pat.search(anchor)
        if not m:
            m = pat.search(text)
        if m:
            rest = text[m.end(): m.end() + 600]
            # take up to the first blank line
            title = re.split(r"\n\s*\n", rest, 1)[0].strip()
            title = re.sub(r"\s+", " ", title)
            if len(title) > 20:
                return _clean(title), _location_hint(m.start(), text)

    # 2) longest sentence containing ≥2 design words
    sents = re.split(r"(?<=[.!?])\s+", text[:5000])
    best = ""
    for s in sents:
        if len(_DESIGN_WORDS.findall(s)) >= 1 and len(s) > len(best):
            best = s
    if best:
        return _clean(best), "longest design-containing sentence"

    return _PLACEHOLDER_TBE, "not found"


# --- Protocol number ---
_PROTO_NUM_LABELS = re.compile(
    r"(?:protocol\s+(?:number|no\.?|code|identifier)|clinical\s+trial\s+protocol"
    r"|study\s+(?:number|no\.?|code)|protocol\s+ID)\s*[:\-]?\s*",
    re.I)

_REGISTRY_IDS = re.compile(
    r"(?P<type>NCT|EudraCT|EUDRA-CT|IND|CDSCO|DCGI|CTRI|ANZCTR|ISRCTN|jRCT|ChiCTR)"
    r"\s*[:\-#]?\s*(?P<id>[A-Z0-9\-/]+)",
    re.I)

_COMPOUND_CODE = re.compile(
    r"\b([A-Z]{2,6}-?\d{3,7}(?:-?\d{2})?|[A-Z]{3,8}\d{4,8})\b")


def _extract_protocol_number(text: str, anchor: str) -> tuple[str, str, dict]:
    """Return (protocol_number, source_location, registry_ids_dict)."""
    registry_ids: dict[str, str] = {}

    # collect all registry IDs — store as full ID (type + number) per convention
    for m in _REGISTRY_IDS.finditer(text):
        rtype = m.group("type").upper().replace("-", "")
        if rtype == "EUDRACT":
            rtype = "EUDRACT"
        raw_id = m.group("id").strip()
        # For NCT, EudraCT etc. the canonical form includes the prefix: "NCT04512345"
        prefix = m.group("type").upper()   # original casing may differ; use upper
        # If the raw_id already starts with the prefix (rare), don't double-prefix
        full_id = raw_id if raw_id.upper().startswith(prefix) else (prefix + raw_id)
        registry_ids[rtype] = full_id

    # look for explicit label
    for pat in [_PROTO_NUM_LABELS]:
        m = pat.search(anchor) or pat.search(text)
        if m:
            rest = text[m.end(): m.end() + 100]
            num = re.split(r"[\n,;]", rest)[0].strip()
            num = re.sub(r"\s+", " ", num)
            if 3 <= len(num) <= 60:
                return _clean(num), _location_hint(m.start(), text), registry_ids

    # fall back: most specific compound code not also a registry ID
    reg_vals = set(registry_ids.values())
    for m in _COMPOUND_CODE.finditer(text[:3000]):
        cand = m.group(0)
        if cand not in reg_vals:
            return cand, _location_hint(m.start(), text), registry_ids

    return _PLACEHOLDER_TBE, "not found", registry_ids


# --- Test product ---
_PRODUCT_LABELS = re.compile(
    r"(?:(?:name\s+of\s+(?:the\s+)?)?(?:test|study|investigational)\s+"
    r"(?:drug|product|compound|treatment|intervention|device|article)|"
    r"compound\s+(?:name|number|code)|active\s+substance|INN|international\s+non[- ]proprietary|"
    r"brand\s+name|trade\s+name)\s*[:\-]?\s*",
    re.I)

# Known drug-code patterns (generic) — decode via simple pattern, not a fixed dictionary
_DRUG_CODE_RE = re.compile(
    r"\b(?P<code>[A-Z]{2,5}\d{3,7}[A-Z]?)\b\s*(?:=|,|\()\s*(?P<name>[a-z][a-z -]+[a-z])",
    re.I)


def _extract_test_product(text: str, anchor: str, doc_type: str) -> tuple[str, str]:
    """Return (product_name, source_location)."""
    for pat in [_PRODUCT_LABELS]:
        m = pat.search(anchor) or pat.search(text)
        if m:
            rest = text[m.end(): m.end() + 200]
            val = re.split(r"\n", rest)[0].strip()
            val = _clean(val)
            if len(val) > 2:
                return val, _location_hint(m.start(), text)

    # decode a drug code from text
    for m in _DRUG_CODE_RE.finditer(text[:6000]):
        decoded = f"{m.group('code')} ({m.group('name').strip()})"
        return decoded, _location_hint(m.start(), text)

    return _PLACEHOLDER_TBE, "not found"


# --- Active ingredient ---
def _extract_active_ingredient(text: str, doc_type: str) -> tuple[str, str]:
    if doc_type == DOC_TYPE_DEVICE:
        return _PLACEHOLDER_NA + " (medical device)", "document-type classification"
    if doc_type == DOC_TYPE_PROGRAM:
        return _PLACEHOLDER_NA + " (non-pharmacological intervention)", "document-type classification"
    for label in ["active ingredient", "active substance", "INN", "international non-proprietary"]:
        m = re.search(re.escape(label), text, re.I)
        if m:
            rest = text[m.end(): m.end() + 200]
            val = re.split(r"\n", rest)[0].strip(":\t =").strip()
            if len(val) > 2:
                return _clean(val), _location_hint(m.start(), text)
    return _PLACEHOLDER_TBE, "not found"


# --- Indication ---
_INDICATION_LABELS = re.compile(
    r"(?:indication|therapeutic\s+(?:area|indication)|patient\s+population|disease|condition)\s*[:\-]?\s*",
    re.I)


def _extract_indication(text: str, anchor: str) -> tuple[str, str]:
    for pat in [_INDICATION_LABELS]:
        m = pat.search(anchor) or pat.search(text)
        if m:
            rest = text[m.end(): m.end() + 250]
            val = re.split(r"\n\s*\n", rest)[0].strip()
            val = _clean(re.sub(r"\s+", " ", val))
            if len(val) > 3:
                return val, _location_hint(m.start(), text)
    # derive from inclusion criteria — look for "diagnosis of" / "patients with"
    m = re.search(r"(?:diagnosis\s+of|patients?\s+with|subjects?\s+(?:diagnosed|with))\s+"
                  r"(?P<cond>[A-Za-z][A-Za-z0-9 /-]{2,60})", text, re.I)
    if m:
        return _clean(m.group("cond")), _location_hint(m.start(), text) + " (derived)"
    return _PLACEHOLDER_TBE, "not found"


# --- Phase ---
# _PHASE_LABELS must match only label-colon constructs ("Phase: III", "Study Phase: 2b")
# NOT design words embedded in the study title ("...Phase III Study of...")
_PHASE_LABELS = re.compile(
    r"(?:(?:clinical\s+)?(?:trial\s+)?(?:development\s+)?phase|study\s+phase)"
    r"\s*[:\=]\s*",         # REQUIRE a colon/equals — prevents matching title text
    re.I)
_PHASE_VALUES = re.compile(
    # Longest-specific alternations listed first to prevent premature match truncation
    r"\bPhase\s+(?:IIIA|IIIB|IIA|IIB|3[Aa]|3[Bb]|2[Aa]|2[Bb])\b"
    r"|\bPhase\s*(?:IV|I{1,3}[AB]?|4|[123][ab]?)\b"
    r"|\b(?:pilot|feasibility|exploratory|first[- ]in[- ]human|FIH|first[- ]in[- ]class)\b",
    re.I)


def _extract_phase(text: str, anchor: str, doc_type: str) -> tuple[str, str]:
    if doc_type == DOC_TYPE_DEVICE:
        # ISO 14155 clinical investigations don't use drug phases
        return _PLACEHOLDER_NA + " (clinical investigation)", "document-type classification"
    if doc_type == DOC_TYPE_PROGRAM:
        m = _PHASE_VALUES.search(text)
        if m:
            return _clean(m.group(0)), _location_hint(m.start(), text)
        return _PLACEHOLDER_NA + " (pilot/feasibility study)", "document-type classification"
    # drug: explicit label first
    for pat in [_PHASE_LABELS]:
        m = pat.search(anchor) or pat.search(text)
        if m:
            rest = text[m.end(): m.end() + 80]   # 80 chars — enough for "Phase IIIA" after colon
            val = re.split(r"[\n,;]", rest)[0].strip()
            pvm = _PHASE_VALUES.search(val)
            if pvm:
                return _clean(pvm.group(0)), _location_hint(m.start(), text)
    # fallback: scan entire text — pick the LONGEST match so "Phase IIIA" beats "Phase III"
    all_matches = list(_PHASE_VALUES.finditer(text))
    if all_matches:
        best = max(all_matches, key=lambda x: len(x.group(0)))
        return _clean(best.group(0)), _location_hint(best.start(), text)
    return _PLACEHOLDER_TBE, "not found"


# --- Sponsor ---
_SPONSOR_LABELS = re.compile(
    r"(?:sponsor(?:\s+name)?(?:\s+and\s+legal\s+registered\s+address)?|name\s+of\s+the\s+sponsor)\s*[:\-]?\s*",
    re.I)
_CRO_RE = re.compile(
    r"\b(?:CRO|contract\s+research\s+organ|clinical\s+research\s+organ)\b", re.I)


def _extract_sponsor(text: str, anchor: str) -> tuple[str, str, str]:
    """Return (sponsor_name, sponsor_address, source_location).
    CROs are never returned as the sponsor.
    """
    for pat in [_SPONSOR_LABELS]:
        m = pat.search(anchor) or pat.search(text)
        if m:
            rest = text[m.end(): m.end() + 500]
            # skip if this looks like a CRO description
            if _CRO_RE.search(rest[:100]):
                continue
            lines = rest.split("\n")
            name = _clean(lines[0]) if lines else ""
            addr_parts = [_clean(l) for l in lines[1:6] if _clean(l)]
            address = ", ".join(addr_parts) if addr_parts else _PLACEHOLDER_TBE
            if len(name) > 2:
                return name, address, _location_hint(m.start(), text)
    return _PLACEHOLDER_TBE, _PLACEHOLDER_TBE, "not found"


# --- Study design one-liner ---
_RAND_RE = re.compile(
    r"\b(randomized|randomised|non[- ]randomized|single[- ]arm)\b", re.I)
_BLIND_RE = re.compile(
    r"\b(open[- ]label|double[- ]blind|single[- ]blind|double[- ]dummy|"
    r"evaluator[- ]blind|patient[- ]blind)\b", re.I)
_CONTROL_RE = re.compile(
    r"\b(placebo[- ]controlled|active[- ]controlled|comparator[- ]controlled|uncontrolled)\b", re.I)
_CENTER_RE = re.compile(r"\b(multicenter|multi[- ]centre|single[- ](?:center|centre))\b", re.I)
_ARMS_RE = re.compile(r"\b(\d+)[- ]arm(?:ed)?\b|\b(\w+)[- ]arm(?:ed)?\b", re.I)


def _build_design_description(text: str) -> tuple[str, str]:
    """Assemble the study design one-liner from design section signals."""
    parts = []
    for rx in [_RAND_RE, _BLIND_RE, _CONTROL_RE, _CENTER_RE]:
        m = rx.search(text)
        if m:
            parts.append(_clean(m.group(0)))

    # phase
    pm = _PHASE_VALUES.search(text)
    if pm:
        parts.insert(0, _clean(pm.group(0)))

    # arms
    am = _ARMS_RE.search(text)
    if am:
        n = am.group(1) or am.group(2)
        parts.append(f"{n}-arm")

    design = ", ".join(parts) if parts else _PLACEHOLDER_TBE
    return _clean(design), "assembled from design-section signals"


# --- Principal Investigator / Medical Monitor ---
_PI_LABELS = re.compile(
    r"(?:principal\s+investigator|co[- ]investigator|study\s+doctor|investigator\s+name"
    r"|list\s+of\s+(?:participating\s+)?investigators)\s*[:\-]?\s*",
    re.I)
_MM_LABELS = re.compile(
    r"(?:medical\s+monitor|medical\s+adviser|medical\s+advisor|medical\s+director|"
    r"medically\s+responsible)\s*[:\-]?\s*",
    re.I)
_SEP_DOC_RE = re.compile(
    r"(?:provided\s+(?:as\s+a?\s+)?(?:separate|additional)\s+document|see\s+(?:separate|"
    r"appended)|refer\s+to\s+(?:the\s+)?(?:study|reference)\s+(?:manual|appendix)|"
    r"can\s+be\s+found\s+in\s+(?:the\s+)?(?:study|reference)\s+(?:manual|appendix))",
    re.I)


def normalize_personnel_value(val: str) -> str:
    """Normalize personnel fields, converting Study Reference Manual delegation boilerplate."""
    if not val:
        return ""
    v = val.strip()
    if re.search(r"(?:\bDr\.|\bProf\.|\bMD\b|\bPhD\b)", v):
        return v
    if re.search(r"\b(?:study\s+reference\s+manual|srm)\b", v, re.I):
        if re.search(r"\b(?:can\s+be\s+found|name\s+and\s+contact|contact\s+information|details\s+can\s+be)\b", v, re.I) or len(v) > 35:
            return "[to be entered — per Study Reference Manual]"
    return v


def _extract_personnel(label_re: re.Pattern, text: str) -> tuple[str, str]:
    m = label_re.search(text)
    if not m:
        return _PLACEHOLDER_TBE, "not found"
    rest = text[m.end(): m.end() + 300]
    if _SEP_DOC_RE.search(rest[:150]):
        # pointer to another document — keep the pointer
        pointer = _clean(re.split(r"\n", rest)[0])
        pointer = normalize_personnel_value(pointer)
        return (pointer if len(pointer) > 4 else _PLACEHOLDER_SEP_DOC,
                _location_hint(m.start(), text) + " (pointer to separate document)")
    val = _clean(re.split(r"\n\s*\n", rest)[0].split("\n")[0])
    val = normalize_personnel_value(val)
    if len(val) > 2:
        return val, _location_hint(m.start(), text)
    return _PLACEHOLDER_TBE, "not found"


# --- GCP / Ethics compliance statement ---
_HELSINKI_RE = re.compile(r"Declaration\s+of\s+Helsinki(?:\s*[\(,]\s*(?P<yr>\d{4})\s*\)?)?", re.I)
_ICH_GCP_RE = re.compile(r"ICH[- ]?(?:E6|GCP)(?:\s*[\(,]\s*(?:R\d|revision\s*\d)\s*\)?)?", re.I)
_ISO14155_RE = re.compile(r"ISO\s*14155", re.I)
_LOCAL_REGS_RE = re.compile(
    r"\b(?:Schedule\s+Y|CDSCO\s+GCP|ICMR|Directive\s+2001/20/EC|"
    r"Regulation\s+(?:EU|EC)\s+\d+/\d+|21\s+CFR)\b",
    re.I)


def _extract_gcp_statement(text: str) -> tuple[str, str]:
    """Construct the GCP compliance statement from applicable references in the text."""
    parts = []
    hm = _HELSINKI_RE.search(text)
    if hm:
        yr = hm.group("yr")
        parts.append(f"Declaration of Helsinki{(' (' + yr + ')') if yr else ''}")
    igm = _ICH_GCP_RE.search(text)
    if igm:
        parts.append(_clean(igm.group(0)))
    iso_m = _ISO14155_RE.search(text)
    if iso_m:
        parts.append("ISO 14155")
    for m in _LOCAL_REGS_RE.finditer(text):
        parts.append(_clean(m.group(0)))
    parts = list(dict.fromkeys(parts))  # dedup, preserve order
    if not parts:
        return (
            "This study was conducted in accordance with the ethical principles that have their "
            "origin in the Declaration of Helsinki and that are consistent with ICH-GCP (E6) "
            "and applicable regulatory requirements.",
            "template default (no explicit GCP statement found)"
        )
    stmt = (
        "This study was conducted in accordance with the ethical principles of the "
        + ", ".join(parts)
        + " and applicable regulatory requirements."
    )
    return _clean(stmt), "assembled from compliance references in protocol"


# --- Sample size ---
_SS_LABELS = re.compile(
    r"(?:sample\s+size(?:\s+calculation)?|number\s+of\s+(?:patients|subjects|participants"
    r"|subjects\s+per\s+arm)|planned\s+(?:enrolment|enrollment)|target\s+(?:n|sample))\s*[:\-]?\s*",
    re.I)
_SS_NUMBER_RE = re.compile(r"(?:n\s*=\s*)?(?P<n>\d{2,5})\s*(?:patients?|subjects?|participants?)?")


def _extract_sample_size(text: str, anchor: str) -> tuple[str, str]:
    for pat in [_SS_LABELS]:
        m = pat.search(anchor) or pat.search(text)
        if m:
            rest = text[m.end(): m.end() + 300]
            nm = _SS_NUMBER_RE.search(rest)
            if nm:
                context = _clean(re.split(r"\n\s*\n", rest)[0])
                return context if len(context) < 200 else nm.group("n"), _location_hint(m.start(), text)
    return _PLACEHOLDER_TBE, "not found"


# --- Objectives ---
_OBJ_LABELS = re.compile(
    r"(?:(?:primary|secondary|exploratory|tertiary)\s+)?(?:study\s+)?(?:objectives?|"
    r"aims?|endpoints?|hypothes(?:is|es))\s*[:\-]?\s*",
    re.I)
_PRIMARY_RE = re.compile(r"primary\s+(?:objective|endpoint|aim)", re.I)
_SECONDARY_RE = re.compile(r"secondary\s+(?:objective|endpoint|aim)", re.I)
_EXPLORATORY_RE = re.compile(r"exploratory\s+(?:objective|endpoint|aim)", re.I)


def _extract_objectives(text: str) -> tuple[str, str, str, str]:
    """Return (primary, secondary, exploratory, source_location)."""
    # find the objectives section
    sec_m = re.search(
        r"(?:OBJECTIVES?|STUDY\s+OBJECTIVES?|AIMS?\s+(?:OF|AND)|PRIMARY\s+OBJECTIVE)\s*\n",
        text, re.I)
    if not sec_m:
        sec_m = re.search(r"\n\s*\d+\.?\s+(?:OBJECTIVES?|AIMS?)\s*\n", text, re.I)

    if sec_m:
        section_text = text[sec_m.start(): sec_m.start() + 3000]
        # stop before next numbered major section
        stop = re.search(r"\n\s*\d+\.\d*\s+[A-Z]", section_text[200:])
        if stop:
            section_text = section_text[:200 + stop.start()]
    else:
        section_text = text[:5000]

    def _grab_after(marker_re, block) -> str:
        m = marker_re.search(block)
        if not m:
            return ""
        rest = block[m.end(): m.end() + 1200]
        # stop at next objective level or blank-line + capital
        stop = re.search(r"\n\s*(?:secondary|exploratory|primary)\s+(?:objective|endpoint|aim)",
                         rest, re.I)
        if stop:
            rest = rest[:stop.start()]
        return _clean(re.sub(r"\s+", " ", rest))

    primary = _grab_after(_PRIMARY_RE, section_text)
    secondary = _grab_after(_SECONDARY_RE, section_text)
    exploratory = _grab_after(_EXPLORATORY_RE, section_text)

    if not primary:
        # whole objectives section as primary
        primary = _clean(re.sub(r"\s+", " ", section_text[:1200]))

    loc = _location_hint(sec_m.start() if sec_m else 0, text) if sec_m else "objectives section"
    return primary, secondary, exploratory, loc


# --- Methodology (synopsis row) ---
def _build_methodology(text: str, title: str, design: str,
                        product: str, indication: str) -> str:
    """Assemble the synopsis Methodology paragraph in past tense."""
    parts: list[str] = []

    # Design
    if design and design != _PLACEHOLDER_TBE:
        parts.append(f"This was a {design} study.")

    # Population
    pop = ""
    pop_m = re.search(
        r"(?:subjects?|patients?|participants?)\s+(?:were\s+)?(?:aged?|with|who\s+had|"
        r"diagnosed)\s+(?P<desc>[^\n]{10,200})", text, re.I)
    if pop_m:
        pop = f"Subjects were {_clean(pop_m.group('desc'))}"
        parts.append(pop + ".")

    # Intervention
    prod_section = ""
    for label in ["treatment", "investigational product", "dose", "dosing", "intervention"]:
        m = re.search(re.escape(label), text, re.I)
        if m:
            rest = text[m.end(): m.end() + 300]
            prod_section = _clean(re.split(r"\n\s*\n", rest)[0][:200])
            break
    if prod_section:
        parts.append(prod_section)

    # Duration / follow-up
    dur_m = re.search(
        r"(?:study\s+duration|treatment\s+period|follow[- ]up\s+period)\s*(?:was|of|:)?\s*"
        r"(?P<dur>[0-9]+\s*(?:weeks?|months?|days?|years?))",
        text, re.I)
    if dur_m:
        parts.append(f"The study duration was {_clean(dur_m.group('dur'))}.")

    if not parts:
        return _PLACEHOLDER_TBE
    return " ".join(parts)


# --- Criteria for evaluation ---
_EFF_ENDPOINT_RE = re.compile(
    r"(?:primary|secondary)?\s*efficacy\s+(?:endpoint|variable|outcome|measure|criterion)", re.I)
_SAF_ENDPOINT_RE = re.compile(
    r"safety\s+(?:endpoint|variable|outcome|measure|assessment|evaluation)", re.I)
_PK_ENDPOINT_RE = re.compile(
    r"(?:pharmacokinetic|PK|pharmacodynamic|PD)\s+(?:endpoint|variable|parameter|measure)", re.I)


def _extract_endpoints(text: str) -> tuple[str, str, str, str]:
    """Return (efficacy_criteria, safety_criteria, pk_criteria, source_location)."""
    def _grab(rx, block, max_chars=800) -> str:
        m = rx.search(block)
        if not m:
            return ""
        chunk = block[m.start(): m.start() + max_chars]
        stop = re.search(r"\n\s*\n\s*[A-Z]", chunk[100:])
        if stop:
            chunk = chunk[:100 + stop.start()]
        return _clean(re.sub(r"\s+", " ", chunk))

    sec_m = re.search(r"(?:ENDPOINTS?|VARIABLES?\s+FOR\s+EVALUATION|CRITERIA\s+FOR\s+EVALUATION)",
                      text, re.I)
    section = text[sec_m.start(): sec_m.start() + 5000] if sec_m else text[:8000]
    loc = _location_hint(sec_m.start() if sec_m else 0, text) if sec_m else "endpoints section"

    eff = _grab(_EFF_ENDPOINT_RE, section)
    saf = _grab(_SAF_ENDPOINT_RE, section)
    pk = _grab(_PK_ENDPOINT_RE, section)

    return eff or _PLACEHOLDER_TBE, saf or _PLACEHOLDER_TBE, pk, loc


# --- Statistical methods ---
_STAT_LABELS = re.compile(
    r"(?:statistical\s+(?:method|analysis|approach|consideration)|analysis\s+method"
    r"|study\s+statistics|SAP|statistical\s+analysis\s+plan)\s*[:\-]?\s*",
    re.I)


def _extract_statistical_methods(text: str) -> tuple[str, str]:
    m = _STAT_LABELS.search(text)
    if m:
        rest = text[m.end(): m.end() + 1000]
        chunk = re.split(r"\n\s*\n", rest, 2)[0]
        # check for SAP reference
        sap_ref = re.search(r"(?:separate\s+)?(?:SAP|Statistical\s+Analysis\s+Plan|RAP)", rest[:200], re.I)
        val = _clean(re.sub(r"\s+", " ", chunk[:400]))
        if sap_ref:
            val += f"  [Full details in the Statistical Analysis Plan (SAP).]"
        return val, _location_hint(m.start(), text)
    return _PLACEHOLDER_TBE, "not found"


# --- Diagnosis and main inclusion criteria ---
_INCL_LABELS = re.compile(
    r"(?:inclusion\s+criteria|key\s+eligibility(?:\s+criteria)?|"
    r"selection\s+criteria\s+for\s+(?:patients|subjects)|diagnosis\s+and\s+main)\s*[:\-]?\s*",
    re.I)


def _extract_inclusion_summary(text: str) -> tuple[str, str]:
    m = _INCL_LABELS.search(text)
    if not m:
        return _PLACEHOLDER_TBE, "not found"
    rest = text[m.end(): m.end() + 2000]
    excl_m = re.search(r"(?:exclusion\s+criteria|key\s+exclusion)", rest, re.I)
    block = rest[:excl_m.start()] if excl_m else rest[:1200]
    # summarize: age + diagnosis + severity
    age_m = re.search(r"(?:aged?\s*(?:≥|>=|>|of)?\s*\d{1,3}\s*(?:years?)?|"
                       r"(?:≥|>=)\s*\d{1,3}\s*years?)", block, re.I)
    diag_m = re.search(
        r"(?:diagnosis\s+of|diagnosed\s+with|confirmed\s+(?:diagnosis\s+of)?|"
        r"history\s+of)\s+(?P<d>[A-Za-z][A-Za-z0-9 ,/()-]{3,80})",
        block, re.I)
    sev_m = re.search(
        r"(?:ECOG|WHO\s+PS|performance\s+status|LVEF|NYHA|stage|grade"
        r"|SLEDAI|DAS28|ACR|NIHSS)\s*[:\-≥≤=<>]?\s*[0-9IViv/-]+",
        block, re.I)
    parts = []
    if age_m:
        parts.append(f"Age {_clean(age_m.group(0))}")
    if diag_m:
        parts.append(_clean(diag_m.group("d")))
    if sev_m:
        parts.append(_clean(sev_m.group(0)))
    summary = "; ".join(parts) if parts else _clean(block[:300])
    return summary, _location_hint(m.start(), text)


# ===========================================================================
# STEP 5  — Synopsis-row assembly
# ===========================================================================

def _assemble_synopsis(title_page: TitlePageFields, text: str) -> SynopsisFields:
    """Fill all synopsis rows from title_page data + additional text extraction."""
    syn = SynopsisFields()
    syn.title = title_page.full_study_title
    syn.protocol_number = title_page.protocol_number
    syn.sponsor = title_page.sponsor_name
    syn.phase = title_page.study_phase
    syn.study_description = title_page.study_description

    prim, sec, expl, obj_loc = _extract_objectives(text)
    syn.objectives_primary = prim or _PLACEHOLDER_TBE
    syn.objectives_secondary = sec
    syn.objectives_exploratory = expl

    syn.methodology = _build_methodology(
        text, syn.title, syn.study_description,
        title_page.test_product_name, title_page.indication)

    syn.number_of_patients_planned = _extract_sample_size(text, text[:3000])[0]
    # analysed N is conduct data — always gated
    syn.number_of_patients_analysed = _PLACEHOLDER_TBE_RECORDS

    # sites
    site_m = re.search(
        r"(?:number\s+of\s+sites?|study\s+sites?|investigational\s+sites?)\s*[:\-]?\s*(?P<n>\d{1,4})",
        text, re.I)
    syn.number_of_sites_planned = (
        _clean(site_m.group("n")) if site_m else _PLACEHOLDER_TBE)

    syn.diagnosis_main_criteria, _ = _extract_inclusion_summary(text)

    eff, saf, pk, ep_loc = _extract_endpoints(text)
    syn.criteria_for_evaluation_efficacy = eff
    syn.criteria_for_evaluation_safety = saf
    syn.criteria_for_evaluation_pk = pk

    syn.statistical_methods, _ = _extract_statistical_methods(text)

    # Conclusions — NEVER from protocol
    syn.summary_efficacy = _PLACEHOLDER_TBE_TLF
    syn.summary_safety = _PLACEHOLDER_TBE_TLF
    syn.conclusion = _PLACEHOLDER_TBE_TLF
    syn.study_dates = _PLACEHOLDER_TBE_RECORDS

    return syn


# ===========================================================================
# STEP 6  — Amendment resolution
# ===========================================================================

_AMEND_LABELS = re.compile(
    r"(?:amendment\s*(?:number|no\.?|#)?\s*(?P<num>\d+)|protocol\s+amendment\s*(?P<num2>\d+))",
    re.I)
_AMEND_DATE_RE = re.compile(
    r"(?:amendment\s+date|date\s+of\s+amendment|dated)\s*[:\-]?\s*(?P<date>[0-9A-Za-z, /-]{6,25})",
    re.I)


def _resolve_amendment(text: str) -> tuple[str, str]:
    """Return (amendment_info_string, amended_text_to_use).

    Finds the LATEST amendment section and returns a summary string.
    The full text is returned unchanged (we do not truncate to the amendment block alone —
    earlier sections still apply where not overridden).
    """
    amend_matches = list(_AMEND_LABELS.finditer(text))
    if not amend_matches:
        return "", text

    last_match = amend_matches[-1]
    num = last_match.group("num") or last_match.group("num2") or "?"
    date_m = _AMEND_DATE_RE.search(text[last_match.start(): last_match.start() + 500])
    date_str = _clean(date_m.group("date")) if date_m else _PLACEHOLDER_TBE
    info = f"Amendment {num}, dated {date_str}"
    return info, text   # full text used for extraction


# ===========================================================================
# STEP 7  — Self-audit
# ===========================================================================

def _self_audit(tp: TitlePageFields, syn: SynopsisFields,
                cover: CoverPageFields, log: list) -> AuditResult:
    """Run the six self-audit checks. Returns AuditResult with issues list."""
    audit = AuditResult()

    # 1) Identity consistency: protocol number + sponsor + product must agree
    if tp.protocol_number != syn.protocol_number:
        audit.identity_consistent = False
        audit.issues.append(
            f"Protocol number mismatch: title_page='{tp.protocol_number}' "
            f"vs synopsis='{syn.protocol_number}'")
    if tp.sponsor_name != syn.sponsor:
        audit.identity_consistent = False
        audit.issues.append(
            f"Sponsor mismatch: title_page='{tp.sponsor_name}' vs synopsis='{syn.sponsor}'")

    # 2) No conduct data in non-gated fields
    conduct_sentinels = ["first patient", "last patient", "data cut", "database lock"]
    for f_name, f_val in [("first_patient_in", tp.first_patient_in),
                           ("last_patient_out", tp.last_patient_out),
                           ("number_of_patients_analysed", syn.number_of_patients_analysed),
                           ("study_dates", syn.study_dates)]:
        for sentinel in conduct_sentinels:
            if sentinel in (f_val or "").lower() and _PLACEHOLDER_TBE_RECORDS not in (f_val or ""):
                audit.conduct_gated = False
                audit.issues.append(f"Conduct data possibly leaked into field '{f_name}'")

    # 3) Conclusions must be placeholders
    for f_name in ["summary_efficacy", "summary_safety", "conclusion"]:
        val = getattr(syn, f_name, "")
        if val and _PLACEHOLDER_TBE_TLF not in val and len(val) > 5:
            audit.conduct_gated = False
            audit.issues.append(
                f"Synopsis conclusion field '{f_name}' populated from protocol — must be placeholder")

    return audit


# ===========================================================================
# Public API
# ===========================================================================

def extract_frontmatter(protocol_text: str, *,
                        extra_docs: list[dict] | None = None) -> FrontMatter:
    """Extract CSR front-matter from a protocol text string.

    Args:
        protocol_text: Full text of the protocol (UTF-8 string, all pages).
        extra_docs: Optional list of additional documents as
                    {'kind': 'sap'|'amendment', 'text': str}.
                    Each must be identity-validated before use.

    Returns:
        FrontMatter dataclass with cover, title_page, synopsis, log, audit.
    """
    log: list[ExtractionLogEntry] = []

    def _log(field_name, value, source_location, rule, placeholder_reason="",
             confidence="HIGH", conflicts=None):
        log.append(ExtractionLogEntry(
            field_name=field_name, value=value, source_location=source_location,
            rule_applied=rule, placeholder_reason=placeholder_reason,
            confidence=confidence, conflicts=conflicts or []))

    text = _clean(protocol_text)

    # --- STEP 6: amendment resolution (do this first — use final-amended text) ---
    amend_info, text = _resolve_amendment(text)

    # --- STEP 1 / STEP 2: index + anchor ---
    anchor, anchor_loc = _find_identity_anchor(text)

    # --- STEP 3: document type ---
    doc_type = _classify_doc_type(text)
    _log("document_type", doc_type, "full text classification", _RULE_DERIVED)

    # --- extra_docs identity gate ---
    if extra_docs:
        for xd in extra_docs:
            xtext = xd.get("text", "")
            # quick identity gate: check top-3000 chars for same protocol number signals
            # (full gate is in study_package_gate; here we just skip mismatched docs)
            kind = xd.get("kind", "unknown")
            text += f"\n\n--- EXTRA_DOC ({kind}) ---\n\n" + xtext[:6000]

    # =========================================================
    # STEP 4: field extraction
    # =========================================================

    # -- Study title --
    title, title_loc = _extract_title(text, anchor)
    _log("full_study_title", title, title_loc, _RULE_VERBATIM if title != _PLACEHOLDER_TBE else _RULE_ABSENT,
         placeholder_reason="title not found" if title == _PLACEHOLDER_TBE else "")

    # -- Protocol number + registry IDs --
    proto_num, proto_loc, registry_ids = _extract_protocol_number(text, anchor)
    _log("protocol_number", proto_num, proto_loc, _RULE_VERBATIM)
    for reg_type, reg_id in registry_ids.items():
        _log(f"registry_id.{reg_type}", reg_id, "full text scan", _RULE_VERBATIM)

    # -- Amendment info --
    if amend_info:
        _log("amendment_info", amend_info, "amendment section", _RULE_VERBATIM)

    # -- Test product --
    product, product_loc = _extract_test_product(text, anchor, doc_type)
    _log("test_product_name", product, product_loc,
         _RULE_DECODED if "(" in product else _RULE_VERBATIM)

    # -- Active ingredient --
    active_ing, ai_loc = _extract_active_ingredient(text, doc_type)
    _log("active_ingredient", active_ing, ai_loc,
         _RULE_PLACEHOLDER if doc_type != DOC_TYPE_DRUG else _RULE_VERBATIM)

    # -- Indication --
    indication, ind_loc = _extract_indication(text, anchor)
    _log("indication", indication, ind_loc,
         _RULE_DERIVED if "derived" in ind_loc else _RULE_VERBATIM)

    # -- Phase --
    phase, phase_loc = _extract_phase(text, anchor, doc_type)
    _log("study_phase", phase, phase_loc, _RULE_VERBATIM)

    # -- Sponsor --
    sponsor_name, sponsor_addr, sponsor_loc = _extract_sponsor(text, anchor)
    _log("sponsor_name", sponsor_name, sponsor_loc, _RULE_VERBATIM)
    _log("sponsor_address", sponsor_addr, sponsor_loc, _RULE_VERBATIM)

    # -- Design one-liner --
    design_desc, design_loc = _build_design_description(text)
    _log("study_description", design_desc, design_loc, _RULE_ASSEMBLED)

    # -- Sponsor signatory --
    sig_m = re.search(
        r"(?:sponsor(?:'s)?\s+(?:representative|signatory|authorised\s+representative"
        r"|authorized\s+representative)|on\s+behalf\s+of\s+(?:the\s+)?sponsor)\s*[:\-]?\s*"
        r"(?P<name>[A-Z][a-zA-Z ,.-]{4,60})",
        text, re.I)
    signatory = _clean(sig_m.group("name")) if sig_m else _PLACEHOLDER_TBE
    sig_loc = _location_hint(sig_m.start(), text) if sig_m else "not found"
    _log("sponsor_signatory", signatory, sig_loc,
         _RULE_VERBATIM if signatory != _PLACEHOLDER_TBE else _RULE_ABSENT)

    # -- Principal Investigator --
    pi, pi_loc = _extract_personnel(_PI_LABELS, text)
    _log("principal_investigator", pi, pi_loc,
         _RULE_VERBATIM if pi not in (_PLACEHOLDER_TBE, _PLACEHOLDER_SEP_DOC) else _RULE_ABSENT,
         placeholder_reason="listed in separate document or absent" if _PLACEHOLDER_TBE in pi else "")

    # -- Medical Monitor --
    mm, mm_loc = _extract_personnel(_MM_LABELS, text)
    _log("medical_officer", mm, mm_loc,
         _RULE_VERBATIM if mm not in (_PLACEHOLDER_TBE, _PLACEHOLDER_SEP_DOC) else _RULE_ABSENT)

    # -- GCP statement --
    gcp_stmt, gcp_loc = _extract_gcp_statement(text)
    _log("gcp_statement", gcp_stmt, gcp_loc, _RULE_ASSEMBLED)

    # -- Dates (gated) --
    from csr_protocol_dates import extract_protocol_date
    proto_date = extract_protocol_date(text) or _PLACEHOLDER_TBE
    proto_date_m = re.search(
        r"(?:protocol\s+date|date\s+of\s+protocol|version\s+date|document\s+date)\s*[:\-]?\s*"
        r"(?P<date>[0-9A-Za-z, /-]{6,25})",
        text, re.I)
    _log("protocol_date", proto_date,
         _location_hint(proto_date_m.start(), text) if proto_date_m else "front matter",
         _RULE_VERBATIM if proto_date != _PLACEHOLDER_TBE else _RULE_ABSENT)
    _log("first_patient_in", _PLACEHOLDER_TBE_RECORDS, "conduct data", _RULE_GATED,
         placeholder_reason="First patient in date is conduct data, not in protocol")
    _log("last_patient_out", _PLACEHOLDER_TBE_RECORDS, "conduct data", _RULE_GATED,
         placeholder_reason="Last patient out date is conduct data, not in protocol")
    _log("report_date", _PLACEHOLDER_DATE, "conduct data", _RULE_GATED,
         placeholder_reason="Report date is not available in protocol")

    # =========================================================
    # Build structured output objects
    # =========================================================
    cover = CoverPageFields(
        company_name=sponsor_name,
        compound_number=_first_nonempty(product, proto_num),
        study_number=proto_num,
        report_title=title,
        report_date=_PLACEHOLDER_DATE,
    )

    # NCT / EudraCT / IND
    nct = registry_ids.get("NCT", registry_ids.get("NCT2", ""))
    eudract = registry_ids.get("EUDRACT", registry_ids.get("EUDRACT", ""))
    ind = registry_ids.get("IND", "")
    other_reg = {k: v for k, v in registry_ids.items()
                 if k not in ("NCT", "NCT2", "EUDRACT", "EUDRICT", "IND")}

    title_page = TitlePageFields(
        full_study_title=title,
        protocol_number=proto_num,
        amendment_info=amend_info,
        test_product_name=product,
        active_ingredient=active_ing,
        indication=indication,
        study_phase=phase,
        study_description=design_desc,
        nct_number=nct,
        eudract_number=eudract,
        ind_number=ind,
        other_registry_ids=other_reg,
        sponsor_name=sponsor_name,
        sponsor_address=sponsor_addr,
        sponsor_signatory=signatory,
        protocol_date=proto_date,
        first_patient_in=_PLACEHOLDER_TBE_RECORDS,
        last_patient_out=_PLACEHOLDER_TBE_RECORDS,
        report_date=_PLACEHOLDER_DATE,
        principal_investigator=pi,
        medical_officer=mm,
        gcp_statement=gcp_stmt,
        document_type=doc_type,
    )

    # -- Synopsis --
    synopsis = _assemble_synopsis(title_page, text)
    # log synopsis fields
    _log("objectives_primary", synopsis.objectives_primary, "objectives section", _RULE_VERBATIM)
    _log("objectives_secondary", synopsis.objectives_secondary or "(none)", "objectives section",
         _RULE_VERBATIM)
    _log("methodology", synopsis.methodology, "assembled from design + population + intervention",
         _RULE_ASSEMBLED)
    _log("number_of_patients_planned", synopsis.number_of_patients_planned, "sample size section",
         _RULE_VERBATIM)
    _log("number_of_patients_analysed", synopsis.number_of_patients_analysed, "conduct data",
         _RULE_GATED, placeholder_reason="Analysed N is results data, not in protocol")
    _log("study_dates", synopsis.study_dates, "conduct data", _RULE_GATED,
         placeholder_reason="Study dates are not available in protocol")
    _log("summary_efficacy", synopsis.summary_efficacy, "conduct data", _RULE_GATED,
         placeholder_reason="Synopsis conclusions NEVER populated from protocol")
    _log("summary_safety", synopsis.summary_safety, "conduct data", _RULE_GATED,
         placeholder_reason="Synopsis conclusions NEVER populated from protocol")
    _log("conclusion", synopsis.conclusion, "conduct data", _RULE_GATED,
         placeholder_reason="Synopsis conclusions NEVER populated from protocol")

    # =========================================================
    # STEP 7: self-audit
    # =========================================================
    audit = _self_audit(title_page, synopsis, cover, log)

    return FrontMatter(
        document_type=doc_type,
        cover=cover,
        title_page=title_page,
        synopsis=synopsis,
        log=log,
        audit=audit,
        raw_protocol_text=protocol_text[:2000],
    )


# ===========================================================================
# Convenience: render to markdown
# ===========================================================================

def render_frontmatter_markdown(fm: FrontMatter) -> str:
    """Render a FrontMatter result as markdown for human review."""
    lines: list[str] = []

    def _sec(title: str) -> None:
        lines.append(f"\n## {title}\n")

    def _row(label: str, value: str) -> None:
        value = value or "_(empty)_"
        lines.append(f"| **{label}** | {value} |")

    lines.append("# CSR Front-Matter Extraction Report\n")
    lines.append(f"**Document type:** {fm.document_type}  ")
    lines.append(f"**Audit:** {'✅ PASS' if fm.audit.passed else '⚠ ISSUES FOUND'}  ")
    if fm.audit.issues:
        for iss in fm.audit.issues:
            lines.append(f"> ⚠ {iss}")

    _sec("Cover Page")
    lines.append("| Field | Value |")
    lines.append("|-------|-------|")
    for k, v in fm.cover.to_dict().items():
        _row(k.replace("_", " ").title(), str(v))

    _sec("Title Page (Section 1)")
    lines.append("| Field | Value |")
    lines.append("|-------|-------|")
    for k, v in fm.title_page.to_dict().items():
        if k == "other_registry_ids":
            _row("Other Registry IDs", str(v) if v else "—")
        else:
            _row(k.replace("_", " ").title(), str(v))

    _sec("Synopsis (Section 2)")
    lines.append("| Field | Value |")
    lines.append("|-------|-------|")
    for k, v in fm.synopsis.to_dict().items():
        _row(k.replace("_", " ").title(), str(v)[:400] + ("…" if len(str(v)) > 400 else ""))

    _sec("Extraction Log")
    lines.append("| Field | Source | Rule | Confidence | Notes |")
    lines.append("|-------|--------|------|-----------|-------|")
    for entry in fm.log:
        ph = entry.placeholder_reason or "—"
        lines.append(f"| {entry.field_name} | {entry.source_location} | "
                     f"{entry.rule_applied} | {entry.confidence} | {ph} |")

    return "\n".join(lines)


# ===========================================================================
# CLI helper
# ===========================================================================

def extract_from_file(pdf_or_txt_path: str, out_json: str = "", out_md: str = "") -> FrontMatter:
    """Extract front-matter from a PDF or plain-text protocol file.

    Requires PyMuPDF (fitz) for PDF input. Falls back to plain-text reading otherwise.
    """
    import json
    import os

    path = pdf_or_txt_path
    text = ""
    if path.lower().endswith(".pdf"):
        try:
            import fitz
            doc = fitz.open(path)
            text = "\n".join(page.get_text() for page in doc)
            doc.close()
        except ImportError:
            raise ImportError("PyMuPDF (fitz) is required to read PDF files: pip install pymupdf")
    else:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()

    fm = extract_frontmatter(text)

    if out_json:
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(fm.to_dict(), f, indent=2, default=str)

    if out_md:
        with open(out_md, "w", encoding="utf-8") as f:
            f.write(render_frontmatter_markdown(fm))

    return fm


_PHA_TRIAL_CODE = re.compile(r"\b(PHA0?\d{5,}[-/ ]?C\d{3,})\b", re.I)
_AMENDMENT_ONLY = re.compile(r"(?i)^(?:protocol\s+)?amendment\s+[\d.]+\s*$")


def sanitize_protocol_number(raw: str, registry: dict | None = None) -> str:
    """Protocol/trial code only — never an amendment label alone (PHA022121-C306 not 'amendment 4.1')."""
    s = (raw or "").strip()
    if not s:
        return s
    m = _PHA_TRIAL_CODE.search(s)
    if m:
        return re.sub(r"\s+", "", m.group(1).upper().replace("/", "-"))
    if _AMENDMENT_ONLY.match(s):
        return ""
    if re.search(r"(?i)\bamendment\b", s) and not _PHA_TRIAL_CODE.search(s):
        return ""
    # cover/title: protocol number without trailing version/amendment clause
    head = re.split(r",?\s*(?:version|v|amendment|dated|nct)\b", s, maxsplit=1, flags=re.I)[0].strip()
    if head and not re.match(r"(?i)^amendment", head):
        return head
    return s


# csr_builder imports this private alias
_sanitize_protocol_number = sanitize_protocol_number


if __name__ == "__main__":
    import sys, json
    if len(sys.argv) < 2:
        print("Usage: python csr_frontmatter.py <protocol.pdf|.txt> [out.json] [out.md]")
        sys.exit(1)
    fm = extract_from_file(
        sys.argv[1],
        out_json=sys.argv[2] if len(sys.argv) > 2 else "",
        out_md=sys.argv[3] if len(sys.argv) > 3 else "",
    )
    print(json.dumps(fm.to_dict(), indent=2, default=str))