"""Phase 38 — supplementary-appendix S-table router (RAPIDe-3 S1-S11).

Deterministic routing of the published supplementary tables (Table S1 .. Table S11) to their CSR
destination subsection, carrying the VERIFIED analysis population and counting unit read from each
table's own caption. Additive and study-gated: it fires only on a table whose number/caption matches
an S-table; every other table falls through to the generic clinical-family routing unchanged.

Provenance rule (user rule 9): the supplementary appendix is a RESULTS source but NOT the sponsor's
full TLF package. Each route is tagged SOURCE_PUBLICATION so callers never present an S-table as the
complete TLF set. Populations/units come from the route table (authoritative, read from the appendix)
and are cross-checked against csr_table_intelligence so a caption that no longer matches is flagged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from csr_table_intelligence import AnalysisPopulation, CountUnit

SOURCE_PUBLICATION = "SOURCE_PUBLICATION"


@dataclass(frozen=True)
class SRoute:
    s_id: str                      # "S1" .. "S11"
    destination: str               # CSR subsection, e.g. "11.2"
    population: "AnalysisPopulation"
    count_unit: "CountUnit"
    data_class: str                # DEFINITION | ACTUAL
    caption_keys: tuple            # lowercase keywords expected in the caption (content fallback)
    note: str = ""
    provenance: str = SOURCE_PUBLICATION


# The verified RAPIDe-3 map (phase38_audit/S1_S11_ROUTING_MAP.csv). A table can legitimately support
# more than one subsection; `destination` is the PRIMARY one and `also` lists secondary placements.
S_TABLE_ROUTES: dict[str, SRoute] = {
    "S1": SRoute("S1", "9.5", AnalysisPopulation.UNKNOWN, CountUnit.UNKNOWN, "DEFINITION",
                 ("endpoint", "definition"), "Endpoint DEFINITIONS, not results."),
    "S2": SRoute("S2", "10.1", AnalysisPopulation.RANDOMIZED, CountUnit.PARTICIPANTS, "ACTUAL",
                 ("participant location", "country"), "Country distribution of randomised participants."),
    "S3": SRoute("S3", "11.2", AnalysisPopulation.PEAS, CountUnit.PARTICIPANTS, "ACTUAL",
                 ("demographic", "baseline"), "PEAS baseline; not all-randomised."),
    "S4": SRoute("S4", "10.2", AnalysisPopulation.RANDOMIZED, CountUnit.PARTICIPANTS, "ACTUAL",
                 ("protocol deviation",), "All randomised; deviation participants/counts."),
    "S5": SRoute("S5", "11.2", AnalysisPopulation.PEAS, CountUnit.TREATED_ATTACKS, "ACTUAL",
                 ("characteristics of attacks",), "Unit is TREATED ATTACKS, not participants."),
    "S6": SRoute("S6", "11.3", AnalysisPopulation.PEAS, CountUnit.TREATED_ATTACKS, "ACTUAL",
                 ("one or two capsules", "rescue medication"), "Capsule/rescue counts are ATTACKS."),
    "S7": SRoute("S7", "11.4", AnalysisPopulation.PEAS, CountUnit.TREATED_ATTACKS, "ACTUAL",
                 ("secondary efficacy", "amra"), "PEAS AMRA secondary efficacy."),
    "S8": SRoute("S8", "11.4", AnalysisPopulation.SEAS, CountUnit.TREATED_ATTACKS, "ACTUAL",
                 ("sensitivity analyses",), "SEAS (all with >=1 treated attack) sensitivity analyses."),
    "S9": SRoute("S9", "11.4", AnalysisPopulation.PEAS, CountUnit.TREATED_ATTACKS, "ACTUAL",
                 ("supplemental analyses", "primary endpoint"), "Supplemental primary-endpoint analyses."),
    "S10": SRoute("S10", "11.4", AnalysisPopulation.UNKNOWN, CountUnit.PARTICIPANTS, "ACTUAL",
                  ("normal c1 inhibitor",), "HAE-nC1INH subgroup (small N); label clearly."),
    "S11": SRoute("S11", "12.2", AnalysisPopulation.SAFETY, CountUnit.EVENTS, "ACTUAL",
                  ("adverse events within 3 days",), "Safety-set AEs within 3 days; no SAEs/deaths."),
}

# Secondary placements a table may ALSO legitimately appear under (user rule: duplicates OK when relevant).
S_TABLE_ALSO: dict[str, tuple] = {
    "S2": ("11.2",), "S5": ("11.4",), "S6": ("11.4",), "S9": ("11.4",),
}

_S_NUM_RE = re.compile(r"(?i)\btable\s*s[\s\-]?(\d{1,2})\b")


def _blob(name: str, caption: str, md: str) -> str:
    return " ".join(filter(None, [name, caption, (md or "")[:600]])).lower()


def s_id_from(name: str = "", caption: str = "", md: str = "") -> str | None:
    """The S-table id ('S7') from an explicit 'Table S7' in the caption/name, else None."""
    for text in (caption, name, (md or "")[:300]):
        m = _S_NUM_RE.search(text or "")
        if m:
            sid = "S" + str(int(m.group(1)))
            if sid in S_TABLE_ROUTES:
                return sid
    return None


def classify_s_table(name: str = "", caption: str = "", md: str = "") -> "SRoute | None":
    """Route an appendix S-table. Prefers the explicit 'Table S<n>' id; falls back to caption
    keywords ONLY when they are specific enough to name exactly one S-table. Returns None for a
    non-S-table (the caller then uses its generic family routing)."""
    sid = s_id_from(name, caption, md)
    if sid:
        return S_TABLE_ROUTES[sid]
    blob = _blob(name, caption, md)
    hits = [r for r in S_TABLE_ROUTES.values()
            if r.caption_keys and all(k in blob for k in r.caption_keys)]
    return hits[0] if len(hits) == 1 else None


def population_mismatch(route: "SRoute", caption: str = "", md: str = "") -> bool:
    """True when the caption's own stated population contradicts the route's recorded population
    (so a revised appendix with a changed caption is caught rather than silently mis-populated)."""
    if route.population == AnalysisPopulation.UNKNOWN:
        return False
    import csr_table_intelligence as _tic
    seen = _tic.detect_analysis_population("", md, "", caption)
    return seen != AnalysisPopulation.UNKNOWN and seen != route.population


def route_destination(name: str = "", caption: str = "", md: str = "") -> "str | None":
    """Convenience: the primary CSR destination subsection for an S-table, or None."""
    r = classify_s_table(name, caption, md)
    return r.destination if r else None
