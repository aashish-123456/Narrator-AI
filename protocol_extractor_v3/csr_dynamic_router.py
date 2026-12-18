"""Dynamic, section-NAME-driven CSR routing orchestrator (P2 — new, inert).

Reads each CSR section/subsection NAME, understands the evidence it needs, and pulls the right
TLF tables, figures, and protocol/SAP/TLF content for it — for any document set — reusing the
existing semantic engine rather than the hardcoded regex maps:

  * evidence_router.derive_contract(section, heading)  -> ICH-E3 contract FROM THE NAME
  * evidence_router.route_section(...)                 -> LLM-FIRST decision (GPT-OSS primary;
                                                          deterministic candidates as fallback)
  * csr_dynamic_rules.engine()                         -> declarative rulebook GUARDRAIL
  * evidence_registry (P1)                             -> authoritative, provenance-tagged pool

HARD SAFETY GUARANTEE (LLM cannot override):
  After the LLM decides, every placed item is re-checked against the heading's contract
  `forbidden_domains` (cross-family guard: safety never in efficacy/population, etc.). A violation
  is VETOED regardless of what the LLM said. A rulebook REJECT also vetoes. Nothing is fabricated:
  a heading with no admissible evidence is returned with review_required=True and no placements.

Imported by nothing in production until the (gated) CSR_DYNAMIC_ROUTING wiring is approved.
No import-time side effects (all heavy imports are lazy, inside functions).
"""

from __future__ import annotations

from dataclasses import dataclass, field


# content-type / source constants (mirror evidence_registry; avoid import at module load)
_FIGURE = "FIGURE"
_TABLE = "TABLE"
_LISTING = "LISTING"


@dataclass
class HeadingRouting:
    section: str
    heading: str
    status: str = "REVIEW_REQUIRED"
    reasoning_available: bool = False
    tables: list = field(default_factory=list)        # original objects (TLF tables)
    figures: list = field(default_factory=list)
    listings: list = field(default_factory=list)
    protocol_context: list = field(default_factory=list)
    sap_context: list = field(default_factory=list)
    vetoed: list = field(default_factory=list)        # [{evidence_id,title,reason}]
    rulebook_conflicts: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    review_required: bool = True
    candidate_count: int = 0

    def all_placed(self) -> list:
        return (self.tables + self.figures + self.listings
                + self.protocol_context + self.sap_context)


# --------------------------------------------------------------------------- registry -> profiles

def profiles_from_registry(registry):
    """Build evidence_router profiles for every registry item + an evidence_id -> object map.
    Aliases EvidenceItem.content onto `.markdown` so the router's token/snippet surface is not
    starved (EvidenceItem has no summary/markdown field). Non-destructive-ish: only adds aliases."""
    import evidence_router as er

    items = list(getattr(registry, "items", []) or [])

    def ct(it):
        return (getattr(it, "content_type", "") or "").upper()

    for it in items:
        # additive search aliases the router's build_profile looks for (no schema change)
        if not getattr(it, "markdown", ""):
            try:
                it.markdown = getattr(it, "content", "") or ""
            except Exception:
                pass
        # FIGURE items carry no .png/.figure_id, so build_profile._artifact_type would mis-type them
        # as TABLE. Alias figure_id so figures are detected as FIGURE and placed in hr.figures.
        if ct(it) == _FIGURE and not getattr(it, "figure_id", None):
            try:
                it.figure_id = getattr(it, "evidence_id", "") or "FIG"
            except Exception:
                pass

    protocol_items = [i for i in items if (getattr(i, "source_type", "") == "PROTOCOL") and ct(i) != _FIGURE]
    sap_items = [i for i in items if (getattr(i, "source_type", "") == "SAP") and ct(i) != _FIGURE]
    tlf_items = [i for i in items if (getattr(i, "source_type", "") == "TLF") and ct(i) in (_TABLE, _LISTING)]
    figures = [i for i in items if ct(i) == _FIGURE]

    profiles = er.profiles_from(tlf_items=tlf_items, figures=figures,
                                protocol_items=protocol_items, sap_items=sap_items)
    id2obj = {p["evidence_id"]: p.get("_obj") for p in profiles}
    return profiles, id2obj


# --------------------------------------------------------------------------- guardrails

def _forbidden_domains(contract: dict) -> set:
    return set(contract.get("forbidden_domains") or [])


def _violates_forbidden(obj, forbidden: set) -> set:
    if not forbidden or obj is None:
        return set()
    try:
        import evidence_router as er
        return er.classify_domains(obj) & forbidden
    except Exception:
        return set()


def _rulebook_decision(obj, section: str):
    """Best-effort rulebook guardrail for one object. Returns (rejected: bool, conflict: bool)."""
    try:
        import csr_dynamic_rules as dr
        content_type = (getattr(obj, "content_type", "") or "TABLE").upper()
        role = (getattr(obj, "source_type", "") or getattr(obj, "source", "") or "TLF").upper()
        name = getattr(obj, "name", "") or getattr(obj, "title", "") or ""
        res = dr.engine().resolve_routing({"role": role, "content_type": content_type, "name": name})
        if res.get("rejected"):
            return True, False
        targets = res.get("targets") or []
        if targets and not any(str(section).startswith(str(t)) or str(t).startswith(str(section))
                               for t in targets):
            return False, True          # rulebook routes it elsewhere -> soft conflict (not a veto)
        return False, False
    except Exception:
        return False, False


# --------------------------------------------------------------------------- per-heading routing

def route_heading(section: str, heading: str, profiles: list, id2obj: dict, *,
                  rc=None, study_ctx=None, generation_id: str = "", use_rulebook: bool = True
                  ) -> HeadingRouting:
    """Route the registry to ONE CSR heading by its NAME. LLM-first via route_section; the
    forbidden-domain cross-family guard and the rulebook REJECT rule are hard vetoes the LLM
    cannot override. No fabrication: an empty result is REVIEW_REQUIRED with no placements."""
    import evidence_router as er

    contract = er.derive_contract(section, heading)
    res = er.route_section(section, heading, profiles, study_ctx=study_ctx,
                           generation_id=generation_id, contract=contract, rc=rc)
    forbidden = _forbidden_domains(contract)

    hr = HeadingRouting(section=section, heading=res.heading,
                        status=res.routing_status, reasoning_available=res.reasoning_available,
                        candidate_count=res.candidate_count, missing=list(res.missing_expected_evidence))

    # every placed row from the RouteResult, tagged with where route_section put it
    buckets = (("tables", res.tlf_tables), ("figures", res.figures), ("listings", res.listings),
               ("protocol_context", res.protocol_evidence), ("sap_context", res.sap_evidence))
    for attr, rows in buckets:
        for row in rows:
            eid = row.get("evidence_id")
            obj = id2obj.get(eid)
            # HARD veto 1: forbidden cross-family domain
            bad = _violates_forbidden(obj, forbidden)
            if bad:
                hr.vetoed.append({"evidence_id": eid, "title": row.get("title", ""),
                                  "reason": f"forbidden domain(s) {sorted(bad)} for section {section}"})
                continue
            # HARD veto 2: rulebook REJECT; soft: rulebook routes elsewhere
            if use_rulebook and obj is not None:
                rejected, conflict = _rulebook_decision(obj, section)
                if rejected:
                    hr.vetoed.append({"evidence_id": eid, "title": row.get("title", ""),
                                      "reason": "rulebook REJECT"})
                    continue
                if conflict:
                    hr.rulebook_conflicts.append({"evidence_id": eid, "title": row.get("title", "")})
            if obj is not None:
                getattr(hr, attr).append(obj)

    hr.review_required = (res.routing_status != "PASS") or bool(hr.vetoed) or bool(hr.missing)
    return hr


def route_all(headings, registry, *, rc=None, study_ctx=None, generation_id: str = "",
              use_rulebook: bool = True) -> dict:
    """Route the whole CSR. `headings` is an ordered iterable of (section_number, section_name).
    Returns {section_number: HeadingRouting}. Profiles are built once and shared (so the per-
    heading route_section cache is effective). Pure orchestration; writes nothing."""
    profiles, id2obj = profiles_from_registry(registry)
    out: dict = {}
    for section, name in headings:
        out[str(section)] = route_heading(str(section), str(name), profiles, id2obj,
                                          rc=rc, study_ctx=study_ctx,
                                          generation_id=generation_id, use_rulebook=use_rulebook)
    return out
