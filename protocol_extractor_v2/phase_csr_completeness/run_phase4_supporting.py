"""Phase 4 — Discussion, tables/figures, references, appendices reconciliation."""
from __future__ import annotations

import csv
import json
import re

from _phase_common import OUT, pick_csr, docx_text, write_csv, load_tlf_items_light, PROTO, TLF, section_body


def _classify_tlf(name: str, md: str) -> tuple[str, str]:
    blob = f"{name}\n{md[:1200]}"
    if re.search(r"(?i)disposition|screened", blob):
        return "10.1", "disposition"
    if re.search(r"(?i)adverse\s+event|\bteae\b", blob):
        return "12.2", "adverse_events"
    if re.search(r"(?i)efficacy|endpoint", blob):
        return "11.5.1", "efficacy"
    return "14", "other"


def _registry_from_phase3() -> list[dict] | None:
    path = OUT / "RESULTS_EVIDENCE_REGISTRY.csv"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run() -> None:
    csr = pick_csr()
    text = docx_text(csr)
    phase3_rows = _registry_from_phase3()
    if phase3_rows:
        items = phase3_rows
        use_phase3 = True
    else:
        _, _, items = load_tlf_items_light()
        use_phase3 = False

    sec13 = section_body(text, "13", r"13\s+DISCUSSION|DISCUSSION AND OVERALL")
    write_csv(OUT / "SECTION_13_DISCUSSION_RECONCILIATION.csv", [{
        "section_id": "13",
        "csr_chars": len(sec13),
        "awaiting_results": "yes" if "pending" in sec13.lower() or len(sec13) < 200 else "no",
        "validation_status": "REVIEW",
        "notes": "Discussion must follow validated §10–12",
    }])

    registry = []
    for i, it in enumerate(items, start=1):
        if use_phase3:
            name = (it.get("tlf_name") or f"item-{i}")[:180]
            sec = it.get("target_csr_section", "14")
            m = re.search(r"(?i)(Table\s+S\d+|Figure\s+S\d+)", name)
            tid = m.group(1) if m else f"T-{i}"
            embedded = it.get("in_csr_docx", "no")
            registry.append({
                "table_figure_id": tid,
                "caption": name,
                "source_document": TLF.name,
                "source_component": "Sponsor TLF upload",
                "content_type": "table" if "table" in name.lower() else "figure",
                "target_csr_section": sec,
                "insertion_status": "EMBEDDED" if embedded == "yes" else "NOT_EMBEDDED",
                "duplicate_detection_key": re.sub(r"\s+", " ", name.lower())[:80],
                "validation_status": it.get("validation_status", "PENDING"),
                "reviewer_status": it.get("reviewer_status", "PENDING"),
            })
        else:
            name = (getattr(it, "name", "") or f"item-{i}")[:180]
            sec, _ = _classify_tlf(name, getattr(it, "markdown", "") or "")
            m = re.search(r"(?i)(Table\s+S\d+|Figure\s+S\d+)", name)
            tid = m.group(1) if m else f"T-{i}"
            registry.append({
                "table_figure_id": tid,
                "caption": name,
                "source_document": TLF.name,
                "source_component": "Sponsor TLF upload",
                "content_type": "table" if "table" in name.lower() else "figure",
                "target_csr_section": sec,
                "insertion_status": "UNKNOWN",
                "duplicate_detection_key": re.sub(r"\s+", " ", name.lower())[:80],
                "validation_status": "PENDING",
                "reviewer_status": "PENDING",
            })

    refs = re.findall(r"(?i)(?:\[\d+\]|\(\d{4}\)|doi\.org/[^\s]+)", text)
    ref_lines = [ln.strip() for ln in text.splitlines() if re.match(r"(?i)^\d+\.?\s+[A-Z]", ln.strip())]
    write_csv(OUT / "REFERENCE_RECONCILIATION.csv", [{
        "citation_markers_in_body": len(refs),
        "numbered_reference_lines": len(ref_lines),
        "validation_status": "PASS" if ref_lines else "REVIEW",
    }])

    appendices = []
    if PROTO.is_file():
        appendices.append({
            "appendix_id": "A",
            "title": "Clinical Study Protocol and amendments",
            "source": PROTO.name,
            "in_inventory": "yes",
            "attach_status": "SOURCE_ONLY",
        })
    if TLF.is_file():
        appendices.append({
            "appendix_id": "B",
            "title": "Tables, figures and listings",
            "source": TLF.name,
            "in_inventory": "yes",
            "attach_status": "SOURCE_ONLY",
        })
    write_csv(OUT / "TABLE_FIGURE_REGISTRY.csv", registry)
    write_csv(OUT / "APPENDIX_INVENTORY.csv", appendices)
    embedded = sum(1 for r in registry if re.search(re.escape(r["table_figure_id"].split()[0]), text, re.I))
    status = "PASS" if embedded >= 5 else "PARTIAL"
    (OUT / "PHASE_4_SUPPORTING.md").write_text(
        f"# Phase 4 — Supporting material\n\n"
        f"**Status:** {status}\n\n"
        f"Registry rows: {len(registry)}\n",
        encoding="utf-8",
    )
    print(f"Wrote Phase 4 artifacts to {OUT}")


if __name__ == "__main__":
    run()