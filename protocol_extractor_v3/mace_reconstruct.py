"""Deterministic MACE reconstruction (master-prompt #23, acceptance criterion 9).

MACE (a composite cardiac/cardiovascular safety-efficacy endpoint) is rarely a single TLF table —
its components (cardiac death, myocardial infarction, revascularisation, stroke, cardiac tamponade,
…) are distributed across separate tables. This engine:

  1. reads the MACE DEFINITION from the PROTOCOL — study-independent: whatever the protocol lists as
     the composite's components BECOMES the component set (no hardcoded component list, no study
     terms),
  2. searches the already study-gated, validated Phase-3 §12 findings for each component,
  3. builds a MACE evidence set (component → matched finding(s)/arms), never inventing counts, and
  4. returns a status: NO_MACE_DEFINITION | RECONSTRUCTED | PARTIAL | NO_VALID_EVIDENCE.

Study identity is enforced upstream (Phase-3 findings are already gated); the component→result
mapping is driven ONLY by the protocol's own definition, so it generalises to any study's composite
endpoint. Actual counts come only from the validated TLF findings — the protocol supplies the
definition, never the numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# a MACE-style composite name (cardiac / cardiovascular / cardiac-and-cerebrovascular)
_MACE_NAME = re.compile(
    r"\bMACE\b|\bMACCE\b|major\s+adverse\s+(cardiac|cardiovascular|cardiac\s+and\s+cerebrovascular|"
    r"coronary)\s+events?", re.I)
# the marker after which the component list is enumerated
_DEF_MARKER = re.compile(
    r"defined\s+as|composite\s+(?:endpoint\s+)?of|consist(?:s|ed|ing)?\s+of|comprising|"
    r"comprised(?:\s+of)?|made\s+up\s+of|includ(?:ing|ed|es|e)|:", re.I)
_ACRO = re.compile(r"\(([A-Za-z][A-Za-z0-9/\-]{1,9})\)")
_STOP = {"the", "a", "an", "of", "and", "or", "any", "all", "new", "acute", "study", "event",
         "events", "composite", "endpoint", "outcome", "related", "subject", "subjects", "first"}


@dataclass
class MaceComponent:
    phrase: str                       # the component as written in the protocol definition
    terms: list = field(default_factory=list)   # salient match terms (phrase + acronym + words)
    matched_findings: list = field(default_factory=list)   # [{section, concept, table_id, arms}]
    status: str = "MISSING"           # FOUND | MISSING


@dataclass
class MaceResult:
    status: str = "NO_MACE_DEFINITION"      # RECONSTRUCTED | PARTIAL | NO_VALID_EVIDENCE | …
    definition: str = ""                    # the MACE definition sentence, verbatim
    definition_section: str = ""
    components: list = field(default_factory=list)   # [MaceComponent]
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "status": self.status, "definition": self.definition,
            "definition_section": self.definition_section,
            "components": [{"phrase": c.phrase, "status": c.status,
                            "matched_findings": c.matched_findings} for c in self.components],
            "note": self.note,
            "found": sum(1 for c in self.components if c.status == "FOUND"),
            "total": len(self.components),
        }


# --------------------------------------------------------------- component extraction (protocol)
def _salient(phrase: str) -> list[str]:
    low = phrase.lower()
    terms: list[str] = []
    base = re.sub(r"\s*\([^)]*\)\s*", " ", low).strip(" .,:;-")
    base = re.sub(r"\s+", " ", base)
    if 3 <= len(base) <= 60:
        terms.append(base)
    for m in _ACRO.finditer(phrase):
        terms.append(m.group(1).lower())
    for w in re.findall(r"[a-z][a-z\-]{3,}", low):
        if w not in _STOP and w not in terms:
            terms.append(w)
    out, seen = [], set()
    for t in terms:
        if t and t not in seen:
            seen.add(t); out.append(t)
    return out[:6]


def _split_components(tail: str) -> list[str]:
    """Split the enumerated component list after the definition marker into component phrases."""
    tail = re.split(r"(?<=[.)])\s+[A-Z][a-z]+\s+(?:will|was|were|is|are|shall)\b", tail)[0]
    tail = tail.strip().rstrip(".")
    # strip a leading "a/an composite (endpoint) of" / "any of the following" the marker left behind
    tail = re.sub(r"^\s*(?:a|an|the|any)?\s*composite\s+(?:endpoint\s+)?of\s+", "", tail, flags=re.I)
    tail = re.sub(r"^\s*any\s+of\s+the\s+following[:\s]+", "", tail, flags=re.I)
    # split on list separators
    parts = re.split(r"\s*,\s*|\s*;\s*|\s+/\s+|\s+\bor\b\s+|\s+\band\b\s+", tail)
    comps = []
    for p in parts:
        p = re.sub(r"^\s*(?:the|a|an|either|and|or|of)\s+", "", p.strip(), flags=re.I).strip(" .,:;-")
        p = re.sub(r"^\s*composite\s+(?:endpoint\s+)?of\s+", "", p, flags=re.I).strip(" .,:;-")
        p = re.sub(r"\s+", " ", p)
        # drop trailing clauses that are clearly not a component ("as adjudicated by ...")
        p = re.split(r"\b(?:as\s+adjudicated|according\s+to|per\s+the|within\s+\d)\b", p, flags=re.I)[0]
        p = p.strip(" .,:;-")
        if 3 <= len(p) <= 70 and re.search(r"[a-z]", p):
            comps.append(p)
    return comps[:12]


def extract_mace_definition(protocol_result) -> tuple[str, str, list[str]]:
    """(definition_sentence, section, [component phrases]) from the protocol, or ('','',[])."""
    try:
        import csr_deaths as D
        lines, _r = D._heading_lines(protocol_result)
        text = D._reflow_wrapped("\n".join(lines))
    except Exception:
        return "", "", []
    # scan sentence windows (period-bounded only — keep ';' so a ';'-separated component list stays
    # intact for _split_components) containing a MACE name AND a definition marker
    blocks = re.split(r"(?<=[.])\s+", text)
    for i, b in enumerate(blocks):
        if not _MACE_NAME.search(b):
            continue
        window = b if _DEF_MARKER.search(b) else (b + " " + (blocks[i + 1] if i + 1 < len(blocks) else ""))
        m = _DEF_MARKER.search(window)
        if not m:
            continue
        tail = window[m.end():]
        comps = _split_components(tail)
        if len(comps) >= 2:                       # a real composite lists ≥2 components
            return re.sub(r"\s+", " ", window).strip()[:600], "", comps
    return "", "", []


# --------------------------------------------------------------- component ↔ finding matching
def _finding_arms(f: dict) -> dict:
    v = f.get("value")
    return (v.get("arms") or {}) if isinstance(v, dict) else {}


def _match(terms: list[str], concept: str) -> bool:
    c = (concept or "").lower()
    if not c or not terms:
        return False
    if terms[0] and len(terms[0]) >= 5 and terms[0] in c:
        return True
    # acronym as a whole word
    for t in terms[1:]:
        if len(t) <= 5 and re.search(rf"\b{re.escape(t)}\b", c):
            return True
    hits = sum(1 for t in terms if t in c)
    return hits >= 2


def reconstruct(protocol_result, section12_result: dict) -> MaceResult:
    """Reconstruct the MACE evidence set from the protocol definition + validated Phase-3 findings."""
    definition, section, comp_phrases = extract_mace_definition(protocol_result)
    res = MaceResult(definition=definition, definition_section=section)
    if not comp_phrases:
        res.status = "NO_MACE_DEFINITION"
        res.note = ("No composite MACE (or equivalent) endpoint definition with ≥2 components was "
                    "found in the protocol; MACE is not reconstructed.")
        return res
    comps = [MaceComponent(phrase=p, terms=_salient(p)) for p in comp_phrases]
    subs = (section12_result or {}).get("subsections", {}) or {}
    for comp in comps:
        for sec, d in subs.items():
            for f in (d.get("results") or []):
                concept = str(f.get("concept", "") or "")
                if _match(comp.terms, concept):
                    comp.matched_findings.append({
                        "section": sec, "concept": concept[:80],
                        "table_id": (f.get("source", {}) or {}).get("table_id", ""),
                        "arms": _finding_arms(f)})
        comp.status = "FOUND" if comp.matched_findings else "MISSING"
    found = sum(1 for c in comps if c.status == "FOUND")
    res.components = comps
    if found == 0:
        res.status = "NO_VALID_EVIDENCE"
        res.note = (f"The protocol defines MACE as a composite of {len(comps)} component(s), but no "
                    "study-matched validated result was found for any component in the TLF; MACE "
                    "results cannot be reported.")
    elif found == len(comps):
        res.status = "RECONSTRUCTED"
        res.note = (f"All {len(comps)} MACE component(s) were located in validated study results and "
                    "assembled into a MACE evidence set; component counts are taken verbatim from the "
                    "TLF (no composite total is computed unless a MACE table reports one).")
    else:
        res.status = "PARTIAL"
        missing = ", ".join(c.phrase for c in comps if c.status == "MISSING")
        res.note = (f"{found} of {len(comps)} MACE component(s) were located in validated results; "
                    f"missing: {missing}. MACE is reported as PARTIAL — the missing components must "
                    "be supplied or explicitly noted as not observed.")
    return res
