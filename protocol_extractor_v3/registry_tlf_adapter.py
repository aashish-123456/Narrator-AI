"""Registry-backed evidence adapter (P1 — Option 1 "provenance overlay").

Promotes `evidence_registry` to the AUTHORITATIVE evidence source feeding the
unchanged legacy section builders, WITHOUT changing how tables are rendered and
WITHOUT modifying the legacy producer, the three routers, fill_template() or the
Word template.

Contract — a drop-in for `csr_assembly.collect_tlf_items`:

    collect_tlf_items(sources, progress=None) -> (items, dropped)

Behaviour:
  * CSR_USE_REGISTRY OFF (default): delegates VERBATIM to
    `csr_assembly.collect_tlf_items`. The returned object is the legacy result,
    unchanged — byte-for-byte identical pipeline behaviour.
  * CSR_USE_REGISTRY ON: the legacy producer still renders the CSRItems (so
    `markdown`/fidelity never changes), then this module builds the registry from
    the SAME sources and uses it as the authority for ADMISSION and PROVENANCE:
      - attaches evidence_id / evidence_status / provenance / study_id onto each
        CSRItem (CSRItem is an unslotted dataclass, so this is non-destructive and
        the routers ignore the extra attributes);
      - drops items whose registry identity is a DIFFERENT study (foreign-study
        exclusion), registry-authoritative;
      - de-duplicates by stable key;
      - keeps PLANNED vs PLANNED_METHOD vs ACTUAL distinct.
    It NEVER fabricates evidence: a legacy item with no registry match is kept
    as-is and flagged `registry_matched = False` with an explicit
    `review_status = REVIEW_REQUIRED` (never replaced with prose, never dropped
    for lack of a match).

P1.1 hardening (safeguard 6): when registry mode is ON and the authoritative
registry CANNOT be built, the adapter does NOT silently fall back to legacy
evidence. It raises `RegistryUnavailable` (an explicit BLOCKED outcome) so the
caller fails loudly rather than emitting unvalidated legacy items as if they
were registry-backed. The OFF path is unaffected (verbatim legacy pass-through).

This module is imported by nothing in production until the single approved
integration line (pdf_extractor_ui.py) is switched to call it.
"""

from __future__ import annotations

import re

import csr_pipeline_config as _cfg

# provenance tag names attached to CSRItems (new attributes only; no schema change)
_PROV_ATTRS = ("evidence_id", "evidence_status", "provenance", "study_id",
               "registry_matched", "review_status")

# explicit per-item review states (attached as CSRItem.review_status)
REVIEW_MATCHED = "REGISTRY_MATCHED"      # item backed by a registry EvidenceItem
REVIEW_REQUIRED = "REVIEW_REQUIRED"      # same-study legacy item with no registry match

# diagnostics for the caller / tests (last ON-path run)
last_overlay_report: dict = {}


class RegistryUnavailable(RuntimeError):
    """Raised when CSR_USE_REGISTRY is ON but the authoritative evidence registry could not be
    built. P1.1 safeguard 6: registry mode must never silently emit unvalidated legacy evidence
    as registry-backed. The message is intentionally generic (no source contents / secrets)."""


# --------------------------------------------------------------------------- matching helpers

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _ev_name(ev) -> str:
    return _norm(getattr(ev, "title", "") or getattr(ev, "caption", "") or "")


def _index_registry(registry):
    """source_type(lower) -> {normalized name -> [EvidenceItem]} for matching, preserving order."""
    idx: dict = {}
    for ev in getattr(registry, "items", []) or []:
        src = (getattr(ev, "source_type", "") or "").lower()
        idx.setdefault(src, {}).setdefault(_ev_name(ev), []).append(ev)
    return idx


def _match(item, idx) -> object:
    """Find the EvidenceItem for a legacy CSRItem. Conservative: same source + exact normalized
    name; else name-containment (either direction) within the same source. No cross-source guessing.
    Each registry item is consumed at most once (pop) so two legacy items do not share provenance."""
    src = (getattr(item, "source", "") or "").lower()
    by_name = idx.get(src)
    if not by_name:
        return None
    name = _norm(getattr(item, "name", ""))
    bucket = by_name.get(name)
    if bucket:
        return bucket.pop(0)
    # containment fallback (legacy name may carry extra "— section" noise vs the registry title)
    for ev_name, lst in by_name.items():
        if not lst:
            continue
        if ev_name and (ev_name in name or name in ev_name):
            return lst.pop(0)
    return None


# --------------------------------------------------------------------------- overlay / admission

def reconcile(items: list, registry) -> dict:
    """Attach registry provenance onto each legacy CSRItem in place. Returns a report dict.
    Non-destructive: never removes, reorders, or rewrites item content here."""
    idx = _index_registry(registry)
    matched = unmatched = 0
    for it in items or []:
        ev = _match(it, idx)
        if ev is not None:
            it.evidence_id = getattr(ev, "evidence_id", "")
            it.evidence_status = getattr(ev, "evidence_status", "")
            it.provenance = ev.provenance() if hasattr(ev, "provenance") else None
            it.study_id = getattr(ev, "study_id", "") or getattr(it, "study_id", "")
            it.registry_matched = True
            it.review_status = REVIEW_MATCHED
            matched += 1
        else:
            # NO fabrication: keep the real legacy item; flag the gap explicitly, do not fill it.
            it.evidence_id = getattr(it, "evidence_id", "") or ""
            it.evidence_status = getattr(it, "evidence_status", "") or ""
            it.provenance = getattr(it, "provenance", None)
            it.registry_matched = False
            it.review_status = REVIEW_REQUIRED
            unmatched += 1
    return {"matched": matched, "unmatched": unmatched}


def admit(items: list, registry) -> tuple[list, list]:
    """Registry-authoritative admission: drop foreign-study items and de-duplicate by key.
    Returns (admitted, dropped). Order preserved. Unknown/unmatched identity is KEPT
    (conservative — same philosophy as study_context: only a DIFFERENT known study is foreign)."""
    study_id = _norm(getattr(registry, "study_id", ""))
    admitted, dropped, seen = [], [], set()
    for it in items or []:
        key = getattr(it, "key", None)
        if key is not None and key in seen:
            dropped.append(it)                       # duplicate -> no second output
            continue
        it_study = _norm(getattr(it, "study_id", ""))
        if study_id and it_study and it_study != study_id:
            dropped.append(it)                       # foreign study -> blocked
            continue
        if key is not None:
            seen.add(key)
        admitted.append(it)
    return admitted, dropped


# --------------------------------------------------------------------------- public entry

def _registry_from_sources(sources):
    import evidence_registry as _er
    docs = []
    for kind, res in sources or []:
        if res is None:
            continue
        docs.append({"kind": kind, "result": res,
                     "name": getattr(res, "name", None) or getattr(res, "source_file", None) or kind})
    return _er.build_registry(docs)


def collect_tlf_items(sources, progress=None):
    """Drop-in for csr_assembly.collect_tlf_items. See module docstring."""
    import csr_assembly as _assembly
    global last_overlay_report

    legacy_items, legacy_dropped = _assembly.collect_tlf_items(sources, progress=progress)

    if not _cfg.use_registry():
        last_overlay_report = {"enabled": False}
        return legacy_items, legacy_dropped          # VERBATIM legacy behaviour

    # Registry mode is ON. The registry is AUTHORITATIVE — if it cannot be built we must NOT
    # emit the legacy items as if they were registry-backed (P1.1 safeguard 6). Fail loudly.
    try:
        registry = _registry_from_sources(sources)
    except Exception as _exc:
        last_overlay_report = {"enabled": True, "outcome": "BLOCKED",
                               "registry_error": type(_exc).__name__,
                               "note": "registry construction failed; refused legacy fallback"}
        raise RegistryUnavailable(
            "CSR_USE_REGISTRY is ON but the evidence registry could not be built; refusing to "
            "emit unvalidated legacy evidence as registry-backed."
        ) from _exc

    rep = reconcile(legacy_items, registry)
    admitted, foreign_or_dup = admit(legacy_items, registry)
    last_overlay_report = {
        "enabled": True, "outcome": "OK", "study_id": getattr(registry, "study_id", ""),
        "registry_items": len(getattr(registry, "items", []) or []),
        "legacy_items": len(legacy_items), "admitted": len(admitted),
        "dropped_foreign_or_dup": len(foreign_or_dup),
        **rep,
    }
    return admitted, list(legacy_dropped) + foreign_or_dup
