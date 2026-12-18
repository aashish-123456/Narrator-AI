"""Protocol amendment reconciliation (P2 — new, inert).

SCOPE (as approved): DETERMINISTIC version ordering + effective-protocol selection ONLY.
Clause-level supersession (which specific provisions a later amendment changes) is NOT auto-applied
— it is left to the human reviewer and surfaced as a review note. No LLM is used here.

Reuses the existing version/amendment detection in study_package_gate (no new parsing):
  * list_csr_build_units(pdf_bytes)              -> version/amendment units with pages + date keys
  * strip_superseded_protocol_versions(pdf_bytes) -> (cleaned_bytes, report) selecting the LATEST
  * amendment_statement(report)                   -> the CSR §9.8.1 Protocol Amendments statement

Imported by nothing in production until the (gated) wiring is approved. No import-time side effects.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ProtocolVersion:
    label: str                      # e.g. "Amendment 3.0" / "Version 1.0"
    kind: str = ""                  # "version" | "amendment"
    number: str = ""               # "1.0", "3.0", ...
    date: str = ""                 # "DD Month YYYY" or "" if none detected
    date_key: tuple | None = None   # (year, month, day) sort key, or None
    pages: tuple = (0, 0)           # 1-based (lo, hi) in the source file
    protocol_number: str = ""
    is_effective: bool = False


@dataclass
class AmendmentReconciliation:
    versions: list = field(default_factory=list)       # chronological, earliest first
    effective: object = None                            # the ProtocolVersion in force (latest date)
    superseded: list = field(default_factory=list)
    amendment_statement: str = ""
    multi_version: bool = False
    review_notes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        def v(x):
            return None if x is None else {
                "label": x.label, "kind": x.kind, "number": x.number, "date": x.date,
                "pages": list(x.pages), "protocol_number": x.protocol_number,
                "is_effective": x.is_effective}
        return {
            "multi_version": self.multi_version,
            "effective": v(self.effective),
            "versions": [v(x) for x in self.versions],
            "superseded": [v(x) for x in self.superseded],
            "amendment_statement": self.amendment_statement,
            "review_notes": list(self.review_notes),
        }


_CLAUSE_CAVEAT = ("Clause-level supersession (which specific provisions each amendment changed) is "
                  "NOT auto-applied — the reviewer must confirm superseded provisions against the "
                  "amendment summary of changes.")


def _unit_to_version(u: dict) -> ProtocolVersion:
    sel = str(u.get("selector") or u.get("label") or "")
    kind = "amendment" if "amendment" in sel.lower() else ("version" if "version" in sel.lower() else "")
    number = ""
    for tok in sel.replace(",", " ").split():
        if tok.replace(".", "").isdigit():
            number = tok
            break
    dk = u.get("date_key")
    date = ""
    if dk:
        try:
            import study_package_gate as spg
            date = spg._fmt_date_key(tuple(dk))
        except Exception:
            date = ""
    return ProtocolVersion(
        label=str(u.get("label") or sel).strip(), kind=kind, number=number, date=date,
        date_key=tuple(dk) if dk else None, pages=tuple(u.get("pages") or (0, 0)),
        protocol_number=str(u.get("protocol_number") or ""))


def _order_and_select(versions: list) -> tuple:
    """Order chronologically (date_key asc; undated sort earliest) and pick the latest as effective."""
    def key(v):
        return v.date_key if v.date_key is not None else (0, 0, 0)
    ordered = sorted(versions, key=key)
    effective = None
    if ordered:
        # the latest DATED version is effective; if none dated, the last unit in file order wins
        dated = [v for v in ordered if v.date_key is not None]
        effective = (max(dated, key=key) if dated else ordered[-1])
        for v in ordered:
            v.is_effective = (v is effective)
    superseded = [v for v in ordered if v is not effective]
    return ordered, effective, superseded


def reconcile_from_units(units: list) -> AmendmentReconciliation:
    """Build a reconciliation from already-detected build units (list_csr_build_units output, or a
    synthetic equivalent). Pure, deterministic, no I/O."""
    vunits = [u for u in (units or []) if (u.get("kind") == "version"
              or "amendment" in str(u.get("selector", "")).lower()
              or "version" in str(u.get("selector", "")).lower())]
    versions = [_unit_to_version(u) for u in vunits]
    ordered, effective, superseded = _order_and_select(versions)
    multi = len(ordered) >= 2
    notes = []
    if multi:
        notes.append(_CLAUSE_CAVEAT)
    rec = AmendmentReconciliation(
        versions=ordered, effective=effective, superseded=superseded,
        multi_version=multi, review_notes=notes)
    if multi and effective is not None:
        others = "; ".join(v.label for v in superseded)
        rec.amendment_statement = (
            f"The effective protocol is {effective.label}"
            + (f" dated {effective.date}" if effective.date else "")
            + (f". It supersedes: {others}." if others else "."))
    return rec


def reconcile(pdf_bytes: bytes) -> AmendmentReconciliation:
    """Reconcile protocol versions/amendments in one physical file. Deterministic; reuses
    study_package_gate detection. Returns a single-version (multi_version=False) result when the
    file holds only one protocol version."""
    try:
        import study_package_gate as spg
    except Exception:
        return AmendmentReconciliation(review_notes=["study_package_gate unavailable"])

    units = []
    try:
        units = spg.list_csr_build_units(pdf_bytes) or []
    except Exception:
        units = []

    rec = reconcile_from_units(units)

    # Prefer the authoritative §9.8.1 statement from the strip report when there are >= 2 versions.
    if rec.multi_version:
        try:
            _cleaned, report = spg.strip_superseded_protocol_versions(pdf_bytes)
            stmt = spg.amendment_statement(report) or ""
            if stmt.strip():
                rec.amendment_statement = stmt.strip()
        except Exception:
            pass
    return rec
