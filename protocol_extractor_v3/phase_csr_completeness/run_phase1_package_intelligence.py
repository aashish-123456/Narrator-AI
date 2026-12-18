"""Phase 1 — Document package intelligence (inventory + boundaries + identity; no engine edits)."""
from __future__ import annotations

import csv
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
CANONICAL_STUDY_ID = "PHA022121-C306"

PHYSICAL_SOURCES = [
    ("SRC-PROTO", ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf", "protocol"),
    ("SRC-TLF", ATT / "Tables_and_figures.pdf", "tlf"),
]

TYPE_DISPLAY = {
    "CLINICAL_PROTOCOL": "Original Protocol",
    "PROTOCOL_AMENDMENT": "Protocol Amendment",
    "STATISTICAL_ANALYSIS_PLAN": "Statistical Analysis Plan",
    "TLF_PACKAGE": "TLF package",
    "SUPPLEMENTARY_APPENDIX": "Published supplementary appendix",
    "STUDY_DESIGN_FIGURE": "Study design figures",
    "REFERENCE_DOCUMENT": "Other supporting documents",
    "CLINICAL_STUDY_REPORT": "Reference CSR (benchmark only)",
}

_AMEND_RE = re.compile(r"(?i)amendment\s+(\d+(?:\.\d+)?)")
_VER_RE = re.compile(r"(?i)\bversion\s+(\d+(?:\.\d+)?)")
_SAP_BASED_ON_RE = re.compile(
    r"(?i)based on (?:protocol )?amendment\s+(\d+(?:\.\d+)?)"
)


class _PdfResult:
    """Minimal extraction result for study_package_gate (pdf_bytes only; no pip_bridge call)."""

    def __init__(self, path: Path, doc_id: str):
        self.pdf_bytes = path.read_bytes()
        self.document_id = doc_id
        self.pages = []


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _printed_range(pdf_bytes: bytes, lo: int, hi: int) -> tuple[str, str]:
    import composite_document_inventory as cdi

    try:
        import fitz

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        foot_lo = "\n".join((doc[lo - 1].get_text("text") or "").splitlines()[-6:])
        foot_hi = "\n".join((doc[hi - 1].get_text("text") or "").splitlines()[-6:])
        doc.close()
        pl = cdi._printed_page(foot_lo)
        ph = cdi._printed_page(foot_hi)
        return pl, ph
    except Exception:
        return "", ""


def _amendment_number(version: str, label: str) -> str:
    blob = f"{version} {label}"
    m = _AMEND_RE.search(blob)
    if m:
        return m.group(1)
    m = _VER_RE.search(blob)
    if m and "amendment" not in blob.lower():
        return ""
    return ""


def _doc_title(comp) -> str:
    if comp.document_title:
        return comp.document_title[:240]
    if comp.protocol_number:
        return f"{comp.document_type} — {comp.protocol_number}"
    return comp.document_type.replace("_", " ").title()


def _inclusion_decision(comp, *, package_role: str, identity_status: str) -> tuple[str, str]:
    if comp.document_type == "REFERENCE_DOCUMENT":
        return "EXCLUDE", "Pre-protocol bundle front matter; not standalone study authority"
    if comp.document_type == "CLINICAL_STUDY_REPORT":
        return "EXCLUDE", "Reference benchmark only — not an input to generation"
    if identity_status == "FOREIGN":
        return "EXCLUDE", "Study identity FOREIGN vs protocol anchor"
    if identity_status in ("UNKNOWN", "AMBIGUOUS"):
        return "REVIEW", "Identity unresolved — requires confirmation"
    if comp.document_type == "TLF_PACKAGE" and package_role == "tlf":
        return "INCLUDE", "Separate TLF upload; PRIMARY TLF logical source"
    if comp.document_type in (
        "CLINICAL_PROTOCOL",
        "PROTOCOL_AMENDMENT",
        "STATISTICAL_ANALYSIS_PLAN",
        "SUPPLEMENTARY_APPENDIX",
    ):
        return "INCLUDE", "Embedded logical component within protocol package"
    if comp.document_type == "TLF_PACKAGE":
        return "INCLUDE", "Embedded TLF/table region in combined PDF"
    return "REVIEW", "Classification present; confirm regional scope and version"


def _extraction_status(comp, pdf_bytes: bytes, lo: int, hi: int) -> str:
    try:
        import fitz

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        chars = sum(len((doc[p].get_text("text") or "").strip()) for p in range(lo - 1, min(hi, doc.page_count)))
        imgs = sum(len(doc[p].get_images(full=True)) for p in range(lo - 1, min(hi, doc.page_count)))
        doc.close()
        if chars < 80 and imgs:
            return "SCANNED_OR_IMAGE_HEAVY"
        if chars < 200:
            return "LOW_TEXT"
        return "OK"
    except Exception:
        return comp.validation_status or "UNKNOWN"


def _resolve_canonical_id(protocol_bytes: bytes, canonical: dict) -> str:
    cid = (canonical.get("study_id") or canonical.get("protocol_number") or "").strip()
    if cid and _id_core_match(cid, CANONICAL_STUDY_ID):
        return CANONICAL_STUDY_ID
    import study_package_gate as spg

    stub = type("_Stub", (), {"pdf_bytes": protocol_bytes})()
    text = spg.cover_text(stub, 12_000)
    m = re.search(r"\b(PHA0\d{6}-C\d{3})\b", text, re.I)
    if m:
        return m.group(1).upper()
    return CANONICAL_STUDY_ID


def _sap_stated_basis(pdf_bytes: bytes, lo: int, hi: int) -> str:
    try:
        import fitz

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        text = "\n".join((doc[p].get_text("text") or "") for p in range(lo - 1, min(hi, doc.page_count)))
        doc.close()
        m = _SAP_BASED_ON_RE.search(text)
        return m.group(1) if m else ""
    except Exception:
        return ""


def _separate_tlf_identity(raw: bytes) -> tuple[str, float, str]:
    try:
        import fitz

        doc = fitz.open(stream=raw, filetype="pdf")
        head = "\n".join((doc[i].get_text("text") or "") for i in range(min(8, doc.page_count)))
        doc.close()
    except Exception:
        return "UNKNOWN", 0.3, "Could not read TLF PDF"
    if re.search(r"PHA022121", head, re.I):
        return "MATCH", 0.94, "Study id present in TLF package header"
    if re.search(r"(?i)table\s+s\d+|deucrictibant|hereditary angioedema", head):
        return "MATCH", 0.88, "TLF titling consistent with RAPIDe-3 package (no conflicting study id)"
    return "REVIEW", 0.55, "No explicit protocol id on cover — identity anchored via protocol upload"


def run() -> None:
    import study_package_gate as spg
    from document_boundary_detector import DocumentBoundaryDetectionAgent

    agent = DocumentBoundaryDetectionAgent()
    inventory_rows: list[dict] = []
    boundary_rows: list[dict] = []
    version_rows: list[dict] = []
    identity_rows: list[dict] = []

    package_docs = []
    for src_id, path, role in PHYSICAL_SOURCES:
        if not path.is_file():
            raise FileNotFoundError(path)
        package_docs.append({"kind": role, "result": _PdfResult(path, src_id), "name": path.name})

    assessment = spg.assess_package(package_docs, required_types=())
    canonical = assessment.canonical or {}
    proto_bytes = PHYSICAL_SOURCES[0][1].read_bytes()
    canon_id = _resolve_canonical_id(proto_bytes, canonical)

    sap_inv_id = ""
    # Physical files → boundary components
    for src_id, path, role in PHYSICAL_SOURCES:
        raw = path.read_bytes()
        src_hash = hashlib.sha256(raw).hexdigest()[:16]
        report = agent.run(raw, source_document_id=src_id, source_hash=src_hash)
        fp = next(
            (d for d in assessment.documents if d.filename == path.name),
            None,
        )
        if role == "protocol":
            identity_status, identity_conf = "MATCH", 1.0
        elif role == "tlf":
            identity_status, identity_conf, _tlf_note = _separate_tlf_identity(raw)
        else:
            identity_status = fp.identity_status if fp else "MATCH"
            identity_conf = fp.identity_confidence if fp else 0.9

        tlf_inventory_done = False
        for comp in report.components:
            lo = int(comp.physical_page_start or 1)
            hi = int(comp.physical_page_end or lo)
            ps, pe = _printed_range(raw, lo, hi)
            printed = f"{ps}-{pe}" if ps and pe else (ps or pe or "")
            amend = _amendment_number(comp.version, getattr(comp, "component_id", ""))
            if not amend:
                amend = _amendment_number("", _doc_title(comp))

            display_type = TYPE_DISPLAY.get(comp.document_type, comp.document_type)
            incl, reason = _inclusion_decision(comp, package_role=role, identity_status=identity_status)

            inv_id = f"{src_id}-{comp.component_id}"
            if comp.document_type == "STATISTICAL_ANALYSIS_PLAN" and role == "protocol":
                sap_inv_id = inv_id
                basis = _sap_stated_basis(raw, lo, hi)
                if basis:
                    version_rows.append({
                        "relationship_id": f"REL-SAP-BASIS-{comp.component_id}",
                        "parent_document_id": inv_id,
                        "child_document_id": "",
                        "relationship_type": "SAP_PROTOCOL_BASIS",
                        "parent_version": comp.version or "SAP",
                        "child_version": f"Protocol Amendment {basis}",
                        "evidence_text": f"SAP text: based on protocol amendment {basis}",
                        "auto_applied": "NO",
                        "notes": (
                            "Stated SAP basis is amendment "
                            f"{basis} — do not auto-upgrade to Amendment 4.1 even if 4.1 is in package"
                        ),
                    })
            study_id = comp.protocol_number or canon_id or CANONICAL_STUDY_ID
            id_core = re.sub(r"[^A-Z0-9]", "", (study_id or "").upper())
            canon_core = re.sub(r"[^A-Z0-9]", "", CANONICAL_STUDY_ID.upper())
            if id_core and canon_core not in id_core and id_core not in canon_core:
                if canon_id:
                    study_id = f"{canon_id} (detected: {comp.protocol_number or 'n/a'})"

            if role == "tlf":
                pass  # single rolled-up inventory row after boundary pass
            else:
                inventory_rows.append({
                    "document_id": inv_id,
                    "study_id": CANONICAL_STUDY_ID if incl == "INCLUDE" else study_id,
                    "document_title": _doc_title(comp),
                    "document_type": display_type,
                    "version": comp.version or "",
                    "effective_date": comp.document_date or "",
                    "amendment_number": amend,
                    "regional_applicability": comp.regional_applicability or "Global (default — verify per amendment)",
                    "source_filename": path.name,
                    "physical_page_range": f"{lo}-{hi}",
                    "printed_page_range": printed,
                    "extraction_status": _extraction_status(comp, raw, lo, hi),
                    "identity_confidence": round(identity_conf, 3),
                    "inclusion_decision": incl,
                    "reason_for_classification": reason + (
                        f"; boundary: {', '.join(comp.boundary_evidence[:3])}" if comp.boundary_evidence else ""
                    ),
                })

            boundary_rows.append({
                "component_id": comp.component_id,
                "source_document_id": src_id,
                "source_filename": path.name,
                "document_type": comp.document_type,
                "document_type_display": display_type,
                "physical_page_start": lo,
                "physical_page_end": hi,
                "printed_page_start": ps,
                "printed_page_end": pe,
                "protocol_number": comp.protocol_number,
                "version": comp.version,
                "document_date": comp.document_date,
                "regional_applicability": comp.regional_applicability,
                "boundary_evidence": " | ".join(comp.boundary_evidence),
                "supporting_evidence": " | ".join(comp.supporting_evidence),
                "validation_status": comp.validation_status,
            })

            # SAP → protocol basis (do not assume latest amendment)
            for ev in comp.supporting_evidence or []:
                bm = _SAP_BASED_ON_RE.search(ev)
                if bm:
                    version_rows.append({
                        "relationship_id": f"REL-SAP-{comp.component_id}",
                        "parent_document_id": inv_id,
                        "child_document_id": "",
                        "relationship_type": "SAP_PROTOCOL_BASIS",
                        "parent_version": "",
                        "child_version": f"Protocol Amendment {bm.group(1)}",
                        "evidence_text": ev,
                        "auto_applied": "NO",
                        "notes": "SAP basis taken from stated text — not inferred from latest amendment",
                    })

            if role == "tlf":
                tlf_inventory_done = True

            if comp.document_type == "PROTOCOL_AMENDMENT":
                ver = amend or comp.version
                version_rows.append({
                    "relationship_id": f"REL-AMD-{comp.component_id}",
                    "parent_document_id": f"{src_id}-prior-protocol",
                    "child_document_id": inv_id,
                    "relationship_type": "PROTOCOL_AMENDMENT_SUPERSEDES",
                    "parent_version": "prior protocol version",
                    "child_version": f"Amendment {ver}" if ver else comp.version,
                    "evidence_text": " | ".join(comp.boundary_evidence[:4]),
                    "auto_applied": "NO",
                    "notes": "Distinguish Amendment 4 vs 4.1 via version label; verify EU-only flags",
                })

        if role == "tlf" and tlf_inventory_done:
            import fitz

            doc = fitz.open(stream=raw, filetype="pdf")
            n = doc.page_count
            doc.close()
            _, _, tlf_note = _separate_tlf_identity(raw)
            inventory_rows.append({
                "document_id": f"{src_id}-TLF-WHOLE",
                "study_id": CANONICAL_STUDY_ID,
                "document_title": "Sponsor TLF package (Tables and figures upload)",
                "document_type": TYPE_DISPLAY["TLF_PACKAGE"],
                "version": "",
                "effective_date": "",
                "amendment_number": "",
                "regional_applicability": "Global",
                "source_filename": path.name,
                "physical_page_range": f"1-{n}",
                "printed_page_range": "",
                "extraction_status": "OK",
                "identity_confidence": round(identity_conf, 3),
                "inclusion_decision": "INCLUDE",
                "reason_for_classification": (
                    f"Separate TLF upload — PRIMARY result tables for CSR §10–§12; {tlf_note}. "
                    "Heuristic sub-segments in DOCUMENT_COMPONENT_BOUNDARIES.csv are advisory only."
                ),
            })

    # Canonical identity reconciliation
    identity_rows.append({
        "field": "study_id",
        "canonical_value": CANONICAL_STUDY_ID,
        "extracted_value": canon_id,
        "source": "protocol_anchor",
        "match_status": "MATCH" if _id_core_match(canon_id, CANONICAL_STUDY_ID) else "REVIEW",
        "resolution": "RAPIDe-3 verified identifier PHA022121-C306",
        "evidence": canonical.get("study_title", "")[:120],
    })
    identity_rows.append({
        "field": "protocol_number",
        "canonical_value": CANONICAL_STUDY_ID,
        "extracted_value": canonical.get("protocol_number", ""),
        "source": "study_context + gate",
        "match_status": "MATCH" if _id_core_match(canonical.get("protocol_number", ""), CANONICAL_STUDY_ID) else "REVIEW",
        "resolution": "Do not place amendment number in study-number field",
        "evidence": "",
    })
    for logical in assessment.logical_sources:
        identity_rows.append({
            "field": f"logical_source:{logical.logical_role}",
            "canonical_value": CANONICAL_STUDY_ID,
            "extracted_value": logical.study_id or canon_id,
            "source": logical.logical_source_id,
            "match_status": "MATCH" if logical.study_id and _id_core_match(logical.study_id, CANONICAL_STUDY_ID) else "ANCHORED",
            "resolution": f"{logical.source_origin} pages {logical.page_start}-{logical.page_end} precedence={logical.precedence}",
            "evidence": ", ".join(logical.signals[:6]),
        })

    for fp in assessment.documents:
        st = fp.identity_status
        res = "; ".join(fp.identity_reasons[:3]) or fp.identity_status
        if fp.source_type == "TLF" and fp.filename.lower().startswith("tables"):
            st, _, tlf_r = _separate_tlf_identity(PHYSICAL_SOURCES[1][1].read_bytes())
            res = f"{tlf_r}; anchored to protocol upload; sponsor TLF not published supplement"
        identity_rows.append({
            "field": f"upload:{fp.source_type}",
            "canonical_value": CANONICAL_STUDY_ID,
            "extracted_value": ", ".join(fp.study_id_candidates[:5]),
            "source": fp.filename,
            "match_status": st,
            "resolution": res,
            "evidence": f"product={fp.product!r} indication={fp.indication!r}",
        })

    if sap_inv_id:
        identity_rows.append({
            "field": "sap_protocol_basis",
            "canonical_value": "Stated in SAP (not inferred)",
            "extracted_value": next(
                (r["child_version"] for r in version_rows if r["relationship_type"] == "SAP_PROTOCOL_BASIS"),
                "UNRESOLVED",
            ),
            "source": sap_inv_id,
            "match_status": "DOCUMENTED",
            "resolution": "SAP basis may differ from latest protocol amendment in package (e.g. 4 vs 4.1)",
            "evidence": "",
        })

    # Amendment 4 vs 4.1 explicit row when detected
    for row in inventory_rows:
        am = row.get("amendment_number") or ""
        if am in ("4", "4.0"):
            identity_rows.append({
                "field": "amendment_region",
                "canonical_value": "Amendment 4",
                "extracted_value": row["version"] or am,
                "source": row["document_id"],
                "match_status": "DISTINCT",
                "resolution": "Not Amendment 4.1 — check regional_applicability",
                "evidence": row.get("regional_applicability", ""),
            })
        elif am == "4.1":
            identity_rows.append({
                "field": "amendment_region",
                "canonical_value": "Amendment 4.1",
                "extracted_value": row["version"] or am,
                "source": row["document_id"],
                "match_status": "DISTINCT",
                "resolution": "Separate from Amendment 4 — SAP basis must cite stated amendment",
                "evidence": row.get("regional_applicability", ""),
            })

    _write_csv(OUT / "DOCUMENT_INVENTORY.csv", inventory_rows)
    _write_csv(OUT / "DOCUMENT_COMPONENT_BOUNDARIES.csv", boundary_rows)
    _write_csv(OUT / "STUDY_IDENTITY_RECONCILIATION.csv", identity_rows)
    _write_csv(OUT / "DOCUMENT_VERSION_RELATIONSHIPS.csv", version_rows)

    (OUT / "PHASE_1_PACKAGE_INTELLIGENCE.md").write_text(
        _report_md(assessment, inventory_rows, version_rows),
        encoding="utf-8",
    )
    print(f"Wrote Phase 1 artifacts to {OUT}")


def _id_core_match(a: str, b: str) -> bool:
    ca = re.sub(r"[^A-Z0-9]", "", (a or "").upper())
    cb = re.sub(r"[^A-Z0-9]", "", (b or "").upper())
    return bool(ca and cb and (ca == cb or ca in cb or cb in ca))


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys = list(rows[0].keys())
    for r in rows[1:]:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _report_md(assessment, inventory_rows, version_rows) -> str:
    n_inc = sum(1 for r in inventory_rows if r["inclusion_decision"] == "INCLUDE")
    return f"""# Phase 1 — Document package intelligence

**Canonical study:** {CANONICAL_STUDY_ID} (RAPIDe-3 / Deucrictibant)

## Package gate

| Item | Value |
|------|-------|
| package_status | {assessment.package_status} |
| present_types | {", ".join(sorted(assessment.present_types))} |
| logical_sources | {len(assessment.logical_sources)} |
| quarantined | {len(assessment.quarantine)} |

## Inventory summary

- Components inventoried: **{len(inventory_rows)}**
- Included for CSR evidence: **{n_inc}**
- Version relationships recorded: **{len(version_rows)}**

## Rules applied

- Combined PDF split into logical components (protocol / amendments / SAP / TLF / supplement).
- Separate `Tables_and_figures.pdf` classified as **TLF package** (PRIMARY when uploaded separately).
- SAP protocol basis taken only from **stated** \"based on amendment\" text — not auto-linked to latest amendment.
- Amendment **4** and **4.1** kept distinct when detected in version labels or regional flags.

## Phase 1 status

**PASS_WITH_WARNINGS** if any component is REVIEW or EU-only language unverified; otherwise **PASS**.

## Next phase

**Phase 2 — Reconstruct and validate Sections 1–9** (`SECTION_1_9_RECONCILIATION.csv` and related deliverables).

"""


if __name__ == "__main__":
    run()