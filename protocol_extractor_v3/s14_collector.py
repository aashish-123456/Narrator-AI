"""§14 Complete Artifact Collector  (bounded task: "Semantic Evidence Router + Complete §14").

This module answers ONE question for every extracted TLF artifact:

    "Is this a valid, study-specific TLF artifact that must appear in the CSR §14 appendix?"

It is the COMPLETENESS half of the architecture — deliberately SEPARATE from the §§5-13
semantic relevance router (evidence_router.py). §14 is NOT a semantic routing destination; it
is a complete validated artifact repository. An artifact belongs in §14 because it is a valid
study-specific TLF artifact — NOT because it was "not used elsewhere". An artifact already shown
in §10/§11/§12 STILL appears in §14 (standard CSR practice: the section discusses it, §14 is the
full appendix).

Design rules honoured (from the task spec):
  * Inclusion rule is `all_validated_study_specific_tlf_artifacts`, never `tlfs_not_used_elsewhere`.
  * Reuse in §§10-12 NEVER excludes an artifact from §14 (acceptance test §36).
  * Study-identity gate (reuses study_context.validate_source_identity — NO weaker 2nd system):
        study_match True  -> VALIDATED  -> included
        study_match False -> FOREIGN    -> excluded_wrong_study
        study_match None  -> UNKNOWN    -> included but REVIEW_REQUIRED (never silently)
    When the active study itself has no identity signal, gating is OFF (single-study upload) and
    artifacts are included with identity NO_TARGET_IDENTITY (recorded, not silently assumed).
  * Deterministic de-duplication by content fingerprint (genuine duplicates only; a continuation
    page with extra content is a different fingerprint and is kept).
  * Order: TABLES -> FIGURES/GRAPHS -> LISTINGS, source order preserved within each category.
  * Nothing is ever silently dropped — every exclusion is recorded with a reason in the audit.
  * Numbers are never interpreted here; this layer only decides validity/inclusion. Purely
    deterministic — no model calls.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from csr_exc import swallow

# Identity (VALIDATED / FOREIGN / UNKNOWN)
VALIDATED = "VALIDATED"
FOREIGN = "FOREIGN"
UNKNOWN = "UNKNOWN"
NO_TARGET = "NO_TARGET_IDENTITY"

# Inclusion status
INCLUDED = "INCLUDED"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
EXCLUDED_WRONG_STUDY = "EXCLUDED_WRONG_STUDY"
EXCLUDED_INTEGRITY = "EXCLUDED_INTEGRITY"
DUPLICATE = "DUPLICATE"

# Artifact categories (ordered)
TABLE = "TABLE"
FIGURE = "FIGURE"
LISTING = "LISTING"
_ORDER = {TABLE: 0, FIGURE: 1, LISTING: 2}

_LISTING_TITLE_RE = re.compile(
    r"\blisting\b|line\s+listing|data\s+listing|by\s+(patient|subject)|patient[- ]level|"
    r"subject[- ]level|individual\s+(patient|subject)", re.I)


@dataclass
class S14Artifact:
    """One artifact considered for §14, with its validation + render provenance."""
    evidence_id: str
    artifact_type: str                 # TABLE | FIGURE | LISTING
    title: str = ""
    source_document: str = ""
    source_page: object = None
    study_identity: str = UNKNOWN      # VALIDATED | FOREIGN | UNKNOWN | NO_TARGET_IDENTITY
    validation_status: str = INCLUDED  # INCLUDED | REVIEW_REQUIRED | EXCLUDED_* | DUPLICATE
    render_status: str = "PENDING"     # PENDING | RENDERED | NOT_RENDERED
    reasons: list = field(default_factory=list)
    source_order: int = 0
    obj: object = None                 # the original CSRItem / FigureItem (kept for rendering)

    def summary_row(self) -> dict:
        return {"evidence_id": self.evidence_id, "artifact_type": self.artifact_type,
                "title": self.title, "source_document": self.source_document,
                "source_page": self.source_page, "study_identity": self.study_identity,
                "validation_status": self.validation_status, "render_status": self.render_status,
                "reasons": list(self.reasons)}


@dataclass
class S14Collection:
    tables: list = field(default_factory=list)      # included S14Artifact (TABLE)
    figures: list = field(default_factory=list)     # included S14Artifact (FIGURE)
    listings: list = field(default_factory=list)    # included S14Artifact (LISTING)
    excluded: list = field(default_factory=list)    # S14Artifact that were dropped
    audit: dict = field(default_factory=dict)
    overall: str = INCLUDED
    identity_gating: str = "ON"                     # ON | OFF (no target identity)

    def included(self) -> list:
        return self.tables + self.figures + self.listings


# ---------------------------------------------------------------- classification / profiles
def classify_artifact(obj) -> str:
    """TABLE | FIGURE | LISTING for a CSRItem (table/listing) or FigureItem (figure)."""
    # FigureItem carries a .png / .figure_id
    if getattr(obj, "png", None) is not None or hasattr(obj, "figure_id"):
        return FIGURE
    name = getattr(obj, "name", "") or getattr(obj, "title", "") or ""
    md = getattr(obj, "markdown", "") or ""
    # Prefer the structural classifier when available (patient-level grid => listing even if the
    # title does not say "listing"); fall back to the title pattern.
    try:
        import csr_assembly
        if csr_assembly.is_patient_level_listing(obj):
            return LISTING
    except Exception as _csr_exc:
        swallow(_csr_exc, "s14_collector")
    if _LISTING_TITLE_RE.search(name) or _LISTING_TITLE_RE.search(md[:200]):
        # a listing title with no aggregate grid signature
        return LISTING
    return TABLE


def _artifact_text(obj) -> str:
    parts = [getattr(obj, "name", ""), getattr(obj, "title", ""), getattr(obj, "caption", ""),
             getattr(obj, "footnote", ""), getattr(obj, "surrounding", ""),
             getattr(obj, "markdown", "")]
    return "\n".join(p for p in parts if p)


def _evidence_id(obj, kind: str, i: int) -> str:
    eid = (getattr(obj, "key", None) or getattr(obj, "figure_id", None)
           or getattr(obj, "evidence_id", None))
    if eid:
        return str(eid)
    return f"{kind}_{i:04d}"


def _has_content(obj, kind: str) -> bool:
    if kind == FIGURE:
        return bool(getattr(obj, "png", None))
    md = getattr(obj, "markdown", "") or ""
    return len(re.sub(r"\s+", "", md)) > 0


def _fingerprint(obj, kind: str) -> str:
    if kind == FIGURE:
        png = getattr(obj, "png", b"") or b""
        if png:
            return "f:" + hashlib.md5(png).hexdigest()
        title = (getattr(obj, "title", "") or getattr(obj, "number", "") or "").strip().lower()
        return "ft:" + hashlib.md5(title.encode("utf-8", "ignore")).hexdigest()
    try:
        import csr_assembly
        return csr_assembly._table_fingerprint(obj)
    except Exception:
        md = re.sub(r"\s+", " ", (getattr(obj, "markdown", "") or "")).strip().lower()
        base = md if len(md) >= 40 else (getattr(obj, "name", "") or "").strip().lower()
        return "h:" + hashlib.md5(base.encode("utf-8", "ignore")).hexdigest()


# ---------------------------------------------------------------- identity
def _identity_of(obj, study_ctx) -> tuple[str, list]:
    """Map one artifact to VALIDATED / FOREIGN / UNKNOWN / NO_TARGET_IDENTITY using the EXISTING
    identity gate (study_context.validate_source_identity). No second identity system."""
    if study_ctx is None or not getattr(study_ctx, "known", False):
        return NO_TARGET, ["NO_TARGET_IDENTITY"]
    try:
        import study_context as sc
        res = sc.validate_source_identity(_artifact_text(obj), study_ctx)
        reasons = list(getattr(res, "reasons", []) or [])
        match = getattr(res, "study_match", None)
        if match is True:
            return VALIDATED, reasons
        if match is False:
            return FOREIGN, reasons
        return UNKNOWN, reasons
    except Exception as e:
        return UNKNOWN, [f"IDENTITY_ERROR:{type(e).__name__}"]


# ---------------------------------------------------------------- the collector
def collect(tlf_items=None, figures=None, listings=None, study_ctx=None) -> S14Collection:
    """Build the complete, validated, deduplicated, ordered §14 artifact collection + a
    deterministic completeness audit. `tlf_items` is the full list of extracted TLF table/listing
    CSRItems (tables and listings may be mixed — they are separated here by classification);
    `figures` is the collected FigureItem list; `listings` may hold any explicitly-separated
    listing items (optional). Never mutates its inputs."""
    tlf_items = list(tlf_items or [])
    figures = list(figures or [])
    listings = list(listings or [])

    gating_on = study_ctx is not None and getattr(study_ctx, "known", False)
    coll = S14Collection(identity_gating="ON" if gating_on else "OFF")

    expected = {TABLE: 0, FIGURE: 0, LISTING: 0}
    validated = {TABLE: 0, FIGURE: 0, LISTING: 0}
    rendered = {TABLE: 0, FIGURE: 0, LISTING: 0}
    missing: list = []
    excluded_wrong_study: list = []
    review_required: list = []
    seen_fp: dict = {}

    # Build a single ordered candidate stream so source order is preserved within each category.
    stream = []
    for i, it in enumerate(tlf_items):
        stream.append((it, classify_artifact(it), i))
    base = len(tlf_items)
    for i, it in enumerate(figures):
        stream.append((it, FIGURE, base + i))
    base += len(figures)
    for i, it in enumerate(listings):
        stream.append((it, LISTING, base + i))

    for obj, kind, order in stream:
        expected[kind] += 1
        eid = _evidence_id(obj, kind, order)
        art = S14Artifact(
            evidence_id=eid, artifact_type=kind,
            title=(getattr(obj, "name", "") or getattr(obj, "title", "") or "").strip(),
            source_document=(getattr(obj, "source", "") or getattr(obj, "source_label", "")
                             or getattr(obj, "source_document", "")),
            source_page=getattr(obj, "page", None) or getattr(obj, "source_page", None),
            source_order=order, obj=obj)

        # (1) integrity — an empty artifact cannot be rendered; record, never silently drop.
        if not _has_content(obj, kind):
            art.validation_status = EXCLUDED_INTEGRITY
            art.reasons.append("EMPTY_CONTENT")
            coll.excluded.append(art)
            missing.append({"evidence_id": eid, "artifact_type": kind, "reason": "EMPTY_CONTENT"})
            continue

        # (2) identity gate (reuse existing gate).
        ident, reasons = _identity_of(obj, study_ctx)
        art.study_identity = ident
        art.reasons.extend(reasons)
        if ident == FOREIGN:
            art.validation_status = EXCLUDED_WRONG_STUDY
            coll.excluded.append(art)
            excluded_wrong_study.append({"evidence_id": eid, "artifact_type": kind,
                                         "title": art.title, "reasons": reasons})
            continue

        # (3) de-duplicate genuine duplicates only (content fingerprint).
        fp = _fingerprint(obj, kind)
        if fp in seen_fp:
            art.validation_status = DUPLICATE
            art.reasons.append(f"DUPLICATE_OF:{seen_fp[fp]}")
            coll.excluded.append(art)
            continue
        seen_fp[fp] = eid

        # Validated / included (UNKNOWN identity is included but flagged for review).
        validated[kind] += 1
        if ident == UNKNOWN:
            art.validation_status = REVIEW_REQUIRED
            review_required.append({"evidence_id": eid, "artifact_type": kind,
                                    "title": art.title, "reasons": reasons})
        else:
            art.validation_status = INCLUDED
        art.render_status = "RENDERED"
        rendered[kind] += 1
        (coll.tables if kind == TABLE else coll.figures if kind == FIGURE
         else coll.listings).append(art)

    # stable order within each category by original source order
    for lst in (coll.tables, coll.figures, coll.listings):
        lst.sort(key=lambda a: a.source_order)

    coll.audit = {
        "expected": {"tables": expected[TABLE], "figures": expected[FIGURE],
                     "listings": expected[LISTING]},
        "validated": {"tables": validated[TABLE], "figures": validated[FIGURE],
                      "listings": validated[LISTING]},
        "rendered": {"tables": rendered[TABLE], "figures": rendered[FIGURE],
                     "listings": rendered[LISTING]},
        "missing": missing,
        "excluded_wrong_study": excluded_wrong_study,
        "review_required": review_required,
        "duplicates_removed": sum(1 for a in coll.excluded if a.validation_status == DUPLICATE),
        "identity_gating": coll.identity_gating,
    }
    coll.overall = (REVIEW_REQUIRED
                    if (review_required or missing or
                        (coll.identity_gating == "OFF" and
                         (expected[TABLE] + expected[FIGURE] + expected[LISTING]) > 0))
                    else INCLUDED)
    return coll


def audit_lines(coll: S14Collection) -> list[str]:
    """Human-readable one-liners for logging / the UI header."""
    a = coll.audit
    out = []
    for cat, key in (("TABLES", "tables"), ("FIGURES / GRAPHS", "figures"), ("LISTINGS", "listings")):
        out.append(f"{cat}: expected {a['expected'][key]} · validated {a['validated'][key]} "
                   f"· rendered {a['rendered'][key]}")
    if a["excluded_wrong_study"]:
        out.append(f"Excluded (wrong study): {len(a['excluded_wrong_study'])}")
    if a["review_required"]:
        out.append(f"Review required: {len(a['review_required'])}")
    out.append(f"Overall §14 completeness: {coll.overall}")
    return out
