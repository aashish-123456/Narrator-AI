"""CSR Table Review & Composition Engine (deterministic core, no Streamlit).

Sits between table extraction/classification and the CSR export. It surfaces EVERY
extracted table to the reviewer, seeds an AI recommendation for which CSR section each
belongs to (reusing the same routing the export uses, so the recommendation and the
default output agree), and then lets the reviewer compose the final table set:
select / deselect, add, remove (exclude, never delete), restore, move between sections,
reorder, with a version history, undo/redo, an audit trail and an immutable finalized
snapshot. The CSR export consumes the finalized composition instead of re-deciding.

Design rules honoured (from the spec):
  * Extracted inventory != CSR composition. Removing a table EXCLUDES it; the extracted
    table is never destroyed and can be restored (#3, #9, #13, #14).
  * The AI recommends; the USER decides. `ai_recommended` and `user_selected` are
    separate; the final CSR follows `user_selected` (#18, #51, #56).
  * No study-specific table numbers anywhere -- placement is derived from the table's
    semantic classification + the existing routing (#4).
  * One table = one placement by default; a move removes from the old section and adds to
    the new one (no accidental duplicates) (#21).
  * Explicit state model, not one boolean (#19). Audit trail (#20). Versioning (#37),
    undo/redo (#38), immutable finalized snapshot (#36).

This module is pure Python (dataclasses + dicts). The Streamlit panel in
`pdf_extractor_ui.py` drives it; the export reads its `sections_for_export()` output.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Optional
from csr_exc import swallow

# ----------------------------------------------------------------- section catalogue
# The CSR table-bearing target sections, in document order. Titles are the canonical CSR
# headings; §12 subsections come from the safety-evaluation structure, §9.5 is the
# efficacy/safety-variable catch-all every TLF table currently defaults to. This is the
# placement vocabulary -- NOT study-specific and NOT a table list.
SECTION_CATALOG: list[tuple[str, str]] = [
    ("12.1", "Extent of Exposure"),
    ("12.2.1", "Brief Summary of Adverse Events"),
    ("12.2.2", "Incidence of Adverse Events"),
    ("12.2.3", "Treatment Related Adverse Events"),
    ("12.2.4", "Listing of Adverse Events by Patients"),
    ("12.3", "Serious Adverse Events and Other Significant Adverse Events"),
    ("12.4", "Deaths"),
    ("12.5", "Clinical Laboratory Evaluation"),
    ("12.6", "Vital Signs, Physical Findings and Other Observations Related to Safety"),
    ("14", "Tables, Figures and Graphs"),
]
SECTION_TITLES: dict[str, str] = {n: t for n, t in SECTION_CATALOG}
_DEFAULT_SECTION = "14"           # a table with no §12 recommendation defaults here (§14)
EXCLUDED = "__excluded__"          # not in the CSR (kept for restore)

# statuses (#19)
ST_SELECTED = "SELECTED"
ST_EXCLUDED = "EXCLUDED_FROM_CSR"


# ----------------------------------------------------------------- table entity (#40)
@dataclass
class CompTable:
    table_id: str                      # == CSRItem.key (stable inventory id)
    table_title: str
    source: str = "tlf"
    source_table_number: str = ""
    source_document: str = ""
    original_section: str = ""          # AI-recommended section (never changes)
    target_section: str = _DEFAULT_SECTION
    table_type: str = "OTHER"
    population: str = ""
    treatment_arm: str = ""
    ai_recommended: bool = True         # the system recommended placing it (somewhere)
    user_selected: bool = True          # the reviewer wants it in the CSR
    status: str = ST_SELECTED
    display_order: int = 0
    provenance: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ----------------------------------------------------------------- helpers
def _num_from_name(name: str) -> str:
    """Best-effort source table number from a caption, e.g. 'Table 14.3.1 ...' -> '14.3.1',
    'Table S18 ...' -> 'S18'. Empty when none -- never fabricated."""
    m = re.search(r"\b(?:table|listing|figure)\s+([0-9]+(?:[.\-][0-9]+)*[A-Za-z]?|[A-Za-z]?\d+[A-Za-z]?)",
                  name or "", re.I)
    return m.group(1) if m else ""


def _classify(item) -> str:
    try:
        import section12_contracts as C
        return C.classify_table_type(item)
    except Exception:
        return "OTHER"


def _key(item) -> str:
    return getattr(item, "key", None) or getattr(item, "name", None) or str(id(item))


# ----------------------------------------------------------------- recommendation seed
def recommend_placement(tlf_items, page=None) -> dict[str, str]:
    """Return {table_key -> recommended_section}. Reuses the SAME routing the export uses
    (csr_assembly role routing + section12_contracts rules search) so the recommendation and
    the default CSR agree. Each table is assigned to exactly ONE section (first-wins in
    document order); a table with no §12 home defaults to §9.5. No table numbers hardcoded."""
    assign: dict[str, str] = {}
    if not tlf_items:
        return assign
    try:
        import csr_assembly as A
        import section12_contracts as C
    except Exception:
        return {_key(it): _DEFAULT_SECTION for it in tlf_items}

    ae_ctx = getattr(page, "ae_context_text", "") if page is not None else ""
    exp = A.exposure_tlf_routing(tlf_items) or {}
    ae = A.ae_tlf_routing(tlf_items, ae_context=ae_ctx) or {}
    sae = A.sae_tlf_routing(tlf_items) or {}
    dth = A.death_tlf_routing(tlf_items) or {}
    lab = A.labs_tlf_routing(tlf_items) or {}
    vit = A.vitals_tlf_routing(tlf_items) or {}

    # structural role routing -> section (first-wins keeps one placement per table). The
    # SPECIFIC safety families (exposure / SAE / death / labs / vitals) are matched BEFORE the
    # generic AE buckets, because ae_tlf_routing's "summary" bucket is greedy and would
    # otherwise claim a serious-AE / death table that classify_table_type assigns to §12.3/§12.4.
    structural: list[tuple[str, list]] = [
        ("12.1", (exp.get("tables") or []) + (exp.get("listing") or [])),
        ("12.4", (dth.get("tables") or []) + (dth.get("listing") or [])),
        ("12.3", (sae.get("tables") or []) + (sae.get("listing") or [])),
        ("12.5", (lab.get("tables") or []) + (lab.get("listing") or [])),
        ("12.6", (vit.get("tables") or []) + (vit.get("listing") or [])),
        ("12.2.4", ae.get("listing") or []),
        ("12.2.3", ae.get("treatment_related") or []),
        ("12.2.2", (ae.get("incidence") or []) + (ae.get("summary") or [])),
    ]
    for sec, group in structural:
        for it in group:
            assign.setdefault(_key(it), sec)

    # rules-driven name search fills any §12 gap the structural router missed (#6)
    placed = set(assign)
    for sec, _title in SECTION_CATALOG:
        if not sec.startswith("12"):
            continue
        try:
            extra = C.tables_for_section(tlf_items, sec, exclude_keys=placed)
        except Exception:
            extra = []
        for it in extra:
            k = _key(it)
            if k not in assign:
                assign[k] = sec
                placed.add(k)

    # everything else -> §14 Tables, Figures and Graphs (the TLF-table home)
    for it in tlf_items:
        assign.setdefault(_key(it), _DEFAULT_SECTION)
    return assign


# ----------------------------------------------------------------- composition state
@dataclass
class Composition:
    study_key: str = ""
    tables: dict[str, CompTable] = field(default_factory=dict)   # table_id -> CompTable
    version: int = 1
    audit: list[dict] = field(default_factory=list)

    # ---- ordering ----
    def ordered(self, section: str) -> list[CompTable]:
        rows = [t for t in self.tables.values() if t.target_section == section
                and t.status == ST_SELECTED]
        rows.sort(key=lambda t: (t.display_order, t.table_title.lower()))
        return rows

    def excluded(self) -> list[CompTable]:
        return sorted((t for t in self.tables.values() if t.status == ST_EXCLUDED),
                      key=lambda t: t.table_title.lower())

    def sections_present(self) -> list[tuple[str, str]]:
        """Catalogue order, but only sections that hold at least one selected table plus
        every §12 section (so empty §12 subsections still show for review)."""
        have = {t.target_section for t in self.tables.values() if t.status == ST_SELECTED}
        return [(n, t) for n, t in SECTION_CATALOG if n in have or n.startswith("12")]

    # ---- counters (#44) ----
    def counts(self, section: str) -> dict:
        disc = [t for t in self.tables.values()
                if t.original_section == section or t.target_section == section]
        sel = [t for t in disc if t.target_section == section and t.status == ST_SELECTED]
        exc = [t for t in disc if t.status == ST_EXCLUDED]
        return {"discovered": len(disc), "selected": len(sel), "excluded": len(exc)}

    def to_dict(self) -> dict:
        return {"study_key": self.study_key, "version": self.version,
                "tables": {k: v.to_dict() for k, v in self.tables.items()},
                "audit": self.audit}


def _renumber(comp: Composition, section: str) -> None:
    """Compact display_order to 0..n-1 within a section (after add/move/remove)."""
    for i, t in enumerate(comp.ordered(section)):
        t.display_order = i


def build_composition(tlf_items, page=None, study_key: str = "") -> Composition:
    """Seed a fresh composition from the extracted inventory + AI recommendation. Every
    extracted table starts SELECTED under its recommended section (nothing silently dropped)."""
    rec = recommend_placement(tlf_items, page)
    comp = Composition(study_key=study_key)
    per_sec: dict[str, int] = {}
    for it in tlf_items:
        k = _key(it)
        sec = rec.get(k, _DEFAULT_SECTION)
        order = per_sec.get(sec, 0)
        per_sec[sec] = order + 1
        comp.tables[k] = CompTable(
            table_id=k,
            table_title=getattr(it, "name", "") or k,
            source=getattr(it, "source", "tlf") or "tlf",
            source_table_number=_num_from_name(getattr(it, "name", "")),
            source_document=getattr(it, "source", "") or "",
            original_section=sec,
            target_section=sec,
            table_type=_classify(it),
            ai_recommended=True,
            user_selected=True,
            status=ST_SELECTED,
            display_order=order,
            provenance=f"{getattr(it, 'source', 'tlf')} · recommended §{sec}",
        )
    _audit(comp, None, "BUILD", reason=f"seeded {len(comp.tables)} table(s) from recommendation")
    return comp


# ----------------------------------------------------------------- audit (#20)
def _audit(comp: Composition, table_id: Optional[str], action: str, *,
           from_section: str = "", to_section: str = "",
           previous_status: str = "", new_status: str = "", reason: str = "") -> None:
    comp.audit.append({
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "version": comp.version,
        "table_id": table_id,
        "action": action,
        "from_section": from_section,
        "to_section": to_section,
        "previous_status": previous_status,
        "new_status": new_status,
        "reason": reason,
    })


# ----------------------------------------------------------------- operations
# Every mutating op bumps the version and writes an audit record. They mutate `comp` in
# place; the caller (UI) snapshots for undo/redo BEFORE calling.
def select(comp: Composition, table_id: str) -> None:
    t = comp.tables.get(table_id)
    if t is None or t.status == ST_SELECTED:
        return
    prev = t.status
    t.status = ST_SELECTED
    t.user_selected = True
    t.display_order = len(comp.ordered(t.target_section))
    comp.version += 1
    _audit(comp, table_id, "SELECT", to_section=t.target_section,
           previous_status=prev, new_status=ST_SELECTED)
    _renumber(comp, t.target_section)


def deselect(comp: Composition, table_id: str) -> None:
    """Remove from the CSR composition (EXCLUDE) -- the extracted table is preserved (#13)."""
    t = comp.tables.get(table_id)
    if t is None or t.status == ST_EXCLUDED:
        return
    prev, sec = t.status, t.target_section
    t.status = ST_EXCLUDED
    t.user_selected = False
    comp.version += 1
    _audit(comp, table_id, "REMOVE", from_section=sec,
           previous_status=prev, new_status=ST_EXCLUDED)
    _renumber(comp, sec)


def restore(comp: Composition, table_id: str, section: Optional[str] = None) -> None:
    """Bring an excluded table back (#14) -- to its previous section unless told otherwise."""
    t = comp.tables.get(table_id)
    if t is None or t.status == ST_SELECTED:
        return
    sec = section or t.target_section or t.original_section or _DEFAULT_SECTION
    t.target_section = sec
    t.status = ST_SELECTED
    t.user_selected = True
    t.display_order = len(comp.ordered(sec))
    comp.version += 1
    _audit(comp, table_id, "RESTORE", to_section=sec,
           previous_status=ST_EXCLUDED, new_status=ST_SELECTED)
    _renumber(comp, sec)


def move(comp: Composition, table_id: str, to_section: str,
         order: Optional[int] = None) -> None:
    """Move a table to another section (#10, #22). One placement: it leaves the old section
    and joins the new one -- no duplicate instance (#21)."""
    t = comp.tables.get(table_id)
    if t is None:
        return
    frm = t.target_section
    if frm == to_section and t.status == ST_SELECTED and order is None:
        return
    t.target_section = to_section
    t.status = ST_SELECTED
    t.user_selected = True
    dest = comp.ordered(to_section)
    t.display_order = len(dest) if order is None else max(0, min(order, len(dest)))
    comp.version += 1
    _audit(comp, table_id, "MOVE", from_section=frm, to_section=to_section)
    if frm != to_section:
        _renumber(comp, frm)
    _renumber(comp, to_section)


def reorder(comp: Composition, section: str, ordered_ids: list[str]) -> None:
    """Set the exact order of a section's tables from a reviewer-provided id list (#22)."""
    changed = False
    for i, tid in enumerate(ordered_ids):
        t = comp.tables.get(tid)
        if t is not None and t.target_section == section and t.status == ST_SELECTED:
            if t.display_order != i:
                t.display_order = i
                changed = True
    if changed:
        comp.version += 1
        _audit(comp, None, "REORDER", to_section=section,
               reason="reviewer reordered " + ", ".join(ordered_ids[:6]))


# ---- bulk (#11, #23) ----
def bulk(comp: Composition, table_ids: list[str], action: str,
         to_section: Optional[str] = None) -> None:
    fn = {"SELECT": select, "REMOVE": deselect, "RESTORE": restore}.get(action)
    for tid in table_ids:
        if action == "MOVE" and to_section:
            move(comp, tid, to_section)
        elif fn is not None:
            fn(comp, tid)


# ----------------------------------------------------------------- semantic guard (#29)
def semantic_mismatch(comp: Composition, table_id: str, to_section: str) -> str:
    """A human-readable warning if a table's type does not fit the destination §12
    subsection's contract -- or '' when it fits / no contract exists. NEVER blocks the move;
    the reviewer may override (#30)."""
    t = comp.tables.get(table_id)
    if t is None or not to_section.startswith("12"):
        return ""
    try:
        import section12_contracts as C
        contract = C.SECTION_CONTRACTS.get(to_section)
    except Exception:
        contract = None
    if contract is None:
        return ""
    if t.table_type in contract.allowed_table_types:
        return ""
    return (f"“{t.table_title}” is classified as {t.table_type}, which is not the expected "
            f"table type for §{to_section} {SECTION_TITLES.get(to_section, '')}. Move anyway?")


# ----------------------------------------------------------------- export view
def sections_for_export(comp: Composition, tlf_items) -> dict[str, list]:
    """{section -> [CSRItem ordered]} for ONLY the reviewer-selected tables. The export
    renders exactly this -- excluded tables never appear, order is honoured (#47)."""
    by_key = {_key(it): it for it in (tlf_items or [])}
    out: dict[str, list] = {}
    for sec, _title in SECTION_CATALOG:
        items = []
        for t in comp.ordered(sec):
            it = by_key.get(t.table_id)
            if it is not None:
                items.append(it)
        if items:
            out[sec] = items
    return out


def excluded_keys(comp: Composition) -> set:
    return {t.table_id for t in comp.tables.values() if t.status == ST_EXCLUDED}


# ----------------------------------------------------------------- finalize + persist
def finalize_snapshot(comp: Composition) -> dict:
    """An immutable record of the finalized selection the CSR build must use (#36)."""
    return {
        "composition_version": f"v{comp.version}",
        "study_key": comp.study_key,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "tables": [
            {"table_id": t.table_id, "section": t.target_section,
             "selected": t.status == ST_SELECTED, "order": t.display_order,
             "table_title": t.table_title, "table_type": t.table_type,
             "ai_recommended": t.ai_recommended, "user_selected": t.user_selected}
            for t in comp.tables.values()
        ],
    }


def _store_dir() -> str:
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compositions")
    os.makedirs(d, exist_ok=True)
    return d


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name or "study")[:64] or "study"


def save_snapshot(snapshot: dict) -> str:
    """Persist a finalized snapshot to disk; returns the path. Filename carries the study +
    version so a history accumulates."""
    path = os.path.join(_store_dir(),
                        f"{_safe(snapshot.get('study_key'))}_{snapshot.get('composition_version','v1')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)
    return path


def load_snapshots(study_key: str) -> list[dict]:
    """Every finalized snapshot for a study, newest first."""
    out = []
    pre = _safe(study_key) + "_"
    try:
        for fn in os.listdir(_store_dir()):
            if fn.startswith(pre) and fn.endswith(".json"):
                with open(os.path.join(_store_dir(), fn), encoding="utf-8") as f:
                    out.append(json.load(f))
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_composition")
    out.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    return out
