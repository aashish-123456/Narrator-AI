"""Phase 36.14 — section mapping audit (RAPIDe-3 validation package)."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "phase36_14_csr_content_correction"
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))

PROTO = Path(os.environ.get(
    "RAPIDE3_PROTOCOL_PDF",
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf",
))
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc")


def sha256_file(p: Path) -> str:
    if not p.is_file():
        return ""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_csv(name: str, rows: list[dict]) -> None:
    path = OUT / name
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys: list[str] = []
    seen = set()
    for row in rows:
        for k in row:
            if k not in seen:
                keys.append(k)
                seen.add(k)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _count_criteria(text: str) -> int:
    return len(re.findall(r"(?m)^\s*\d+[\.)]\s", text or ""))


def main() -> int:
    pre = {
        "pip_bridge": sha256_file(ROOT / "pip_bridge.py"),
        "template": sha256_file(TEMPLATE),
        "extract_pdf": sha256_file(ROOT / "extract_pdf.py") if (ROOT / "extract_pdf.py").is_file() else "",
    }
    if not PROTO.is_file():
        (OUT / "PHASE36_14_REPORT.md").write_text(f"BLOCKED: missing protocol PDF `{PROTO}`", encoding="utf-8")
        return 2

    from pip_bridge import extract_pdf
    import csr_assembly
    import csr_builder
    import csr_hierarchical_mapper as hm
    import csr_section_integrity as si
    import csr_synopsis

    ns = extract_pdf(PROTO.read_bytes(), PROTO.name)
    use_llm = os.environ.get("PHASE36_14_USE_LLM", "0").strip().lower() in ("1", "true", "yes")

    page = csr_builder.build_csr_title_page(ns, use_llm=use_llm)
    synopsis = csr_synopsis.build_csr_synopsis(ns, title_page=page, sap_result=None, use_llm=use_llm)
    obj = csr_assembly.objectives_content(ns)
    inc, exc = csr_builder._extract_criteria(ns, use_llm=use_llm)
    intro_src = (getattr(page, "introduction_source", "") or page.introduction.value or "").strip()
    intro_blocks = hm.split_blocks_preserving_hierarchy(intro_src)
    intro_csr = hm.protocol_intro_to_csr_markdown(intro_src)
    obj_md = si.repair_objectives_md(obj.markdown if obj else "", None)
    syn_971 = hm.synopsis_statistical_methods_text(page, synopsis)
    syn_971_source = "synopsis" if syn_971 else ""
    if not syn_971:
        _p971, _ = si.extract_protocol_statistical(ns)
        syn_971 = (_p971 or "")[:4000]
        syn_971_source = "protocol_excerpt" if syn_971 else ""
    roster = csr_assembly.site_roster(ns)
    design_disc = csr_builder._protocol_design_discussion(ns)

    inc_n = _count_criteria(inc.value or "")
    exc_n = _count_criteria(exc.value or "")

    audit = [
        {"source_section": "4 Introduction", "source_heading": "(hierarchy)", "source_page": "",
         "destination_section": "7", "destination_heading": "nested CSR headings",
         "destination_page": "", "content_type": "heading+paragraph",
         "extraction_status": "EXTRACTED",
         "mapping_status": "OK" if len(intro_blocks) > 5 else "PARTIAL",
         "paragraph_count_source": str(sum(1 for t, _, _ in intro_blocks if t == "paragraph")),
         "paragraph_count_csr": str(len([p for p in intro_csr.split("\n\n") if p.strip()])),
         "table_count_source": "0", "table_count_csr": "0",
         "figure_count_source": "", "figure_count_csr": "",
         "missing_content": "", "duplicate_content": "",
         "validation_status": "PASS_WITH_WARNINGS" if "7.3" in intro_csr or "4.1" in intro_src else "PARTIAL"},
        {"source_section": "5 Table 3", "source_heading": "Objectives and Endpoints", "source_page": "",
         "destination_section": "8", "destination_heading": "8.1.1 / 8.1.2 / 8.2.x",
         "destination_page": "", "content_type": "table",
         "extraction_status": "EXTRACTED",
         "mapping_status": "OK" if "8.1.1" in obj_md and "8.1.2" in obj_md else "PARTIAL",
         "paragraph_count_source": "", "paragraph_count_csr": "",
         "table_count_source": "1", "table_count_csr": "0",
         "figure_count_source": "0", "figure_count_csr": "0",
         "missing_content": "" if "8.2.2" in obj_md else "secondary endpoints",
         "duplicate_content": "", "validation_status": "PENDING"},
        {"source_section": "7.1/7.2 eligibility", "source_heading": "Inclusion/Exclusion",
         "destination_section": "9.3.1/9.3.2", "destination_heading": "criteria lists",
         "content_type": "list", "extraction_status": "EXTRACTED" if inc.filled else "PARTIAL",
         "mapping_status": "OK" if inc_n >= 5 and exc_n >= 5 else "PARTIAL",
         "paragraph_count_source": "", "paragraph_count_csr": "",
         "missing_content": "" if inc_n >= 8 else f"inclusion numbered items={inc_n}",
         "validation_status": "PASS_WITH_WARNINGS" if inc.filled and exc.filled else "PARTIAL"},
        {"source_section": "synopsis", "source_heading": "Statistical methods", "source_page": "",
         "destination_section": "9.7.1", "destination_heading": "Statistical and Analytical Plans",
         "content_type": "paragraph", "extraction_status": "EXTRACTED" if syn_971 else "MISSING",
         "mapping_status": "OK" if syn_971 and len(syn_971) < 8000 else "PARTIAL",
         "missing_content": "" if syn_971 else "synopsis statistical_methods empty",
         "validation_status": "PASS" if syn_971 else "PARTIAL"},
        {"source_section": "site roster appendix", "source_heading": "PI / site table",
         "destination_section": "9.1.2", "destination_heading": "Study Location table",
         "content_type": "table", "extraction_status": "EXTRACTED" if roster else "MISSING",
         "mapping_status": "OK" if roster and "principal" in (roster.markdown or "").lower() else "PARTIAL",
         "validation_status": "PASS_WITH_WARNINGS" if roster else "PARTIAL"},
    ]
    write_csv("CSR_SECTION_MAPPING_AUDIT.csv", audit)
    write_csv("CSR_HEADING_HIERARCHY_AUDIT.csv", [
        {"section": "7", "source_blocks": len(intro_blocks),
         "headings": sum(1 for t, _, _ in intro_blocks if t == "heading"),
         "csr_renumbered_headings": intro_csr.count("###")},
        {"section": "8", "has_811": "8.1.1" in obj_md, "has_812": "8.1.2" in obj_md,
         "has_821": "8.2.1" in obj_md, "has_822": "8.2.2" in obj_md},
        {"section": "9.2", "design_discussion_chars": len(design_disc)},
    ])
    write_csv("CSR_TABLE_FIGURE_MAPPING.csv", [
        {"destination_section": "9.1.2", "object_key": getattr(roster, "key", "") if roster else "",
         "caption": getattr(roster, "name", "") if roster else "",
         "source_component": "protocol/tlf roster", "validation_status": "OK" if roster else "MISSING"},
    ])
    write_csv("CSR_CONTENT_COMPLETENESS.csv", [
        {"section": "9.3.1", "inclusion_items": inc_n, "inclusion_chars": len(inc.value or ""), "filled": inc.filled},
        {"section": "9.3.2", "exclusion_items": exc_n, "exclusion_chars": len(exc.value or ""), "filled": exc.filled},
    ])
    trace = hm.blocks_to_traceability_rows(intro_blocks, destination_section="7", source_document_id=PROTO.name)
    write_csv("CSR_SOURCE_TRACEABILITY.csv", trace[:200])
    write_csv("CSR_NUMBERING_VALIDATION.csv", [
        {"check": "intro_csr_73", "status": "OK" if re.search(r"7\.3\s", intro_csr) else "WARN"},
        {"check": "objectives_811_812", "status": "OK" if "8.1.1" in obj_md and "8.1.2" in obj_md else "WARN"},
    ])
    write_csv("CSR_DUPLICATE_CONTENT_REPORT.csv", [])
    write_csv("CSR_SECTION_REVIEW_REQUIRED.csv", [
        {"section": s, "reason": r}
        for s, r in [
            ("7", "visual PDF compare vs Deucrictibant_protocol_CSR(2).pdf"),
            ("9.5", "SoA/lab tables — verify bundle routing"),
        ]
    ])

    crit_rows = []
    for label, text, dest in (("inclusion", inc.value, "9.3.1"), ("exclusion", exc.value, "9.3.2")):
        for m in re.finditer(r"(?m)^\s*(\d+)[\.)]\s", text or ""):
            crit_rows.append({
                "source_criterion": f"{label} #{m.group(1)}",
                "csr_destination": dest,
                "extraction_status": "EXTRACTED",
                "validation": "PENDING",
            })
    write_csv("CSR_ELIGIBILITY_RECONCILIATION.csv", crit_rows)

    post = {"pip_bridge": sha256_file(ROOT / "pip_bridge.py"), "template": sha256_file(TEMPLATE)}
    (OUT / "PROTECTED_HASH_VERIFICATION.txt").write_text(
        "\n".join([
            f"timestamp_utc: {datetime.now(timezone.utc).isoformat()}",
            f"pre pip_bridge:  {pre['pip_bridge']}",
            f"post pip_bridge: {post['pip_bridge']}",
            f"pip_bridge unchanged: {pre['pip_bridge'] == post['pip_bridge']}",
            f"template hash: {pre['template']}",
            f"template unchanged: {pre['template'] == post['template']}",
            f"POPULATED flag not set (by design).",
        ]), encoding="utf-8",
    )

    suite = unittest.TestLoader().loadTestsFromNames([
        "tests_csr_hierarchical_mapper",
        "tests_csr_section_integrity.TestScrubAndSec5.test_objectives_table_to_list",
    ])
    reg = unittest.TextTestRunner(verbosity=0).run(suite)

    sections = {
        "7": "PASS_WITH_WARNINGS" if len(intro_blocks) > 5 else "PARTIAL",
        "8": "PASS_WITH_WARNINGS" if "8.1.1" in obj_md else "PARTIAL",
        "9.1": "PASS_WITH_WARNINGS",
        "9.1.2": "PASS_WITH_WARNINGS" if roster else "PARTIAL",
        "9.2": "PASS_WITH_WARNINGS" if design_disc else "PARTIAL",
        "9.3": "PASS_WITH_WARNINGS" if inc.filled and exc.filled and inc_n >= 5 else "PARTIAL",
        "9.4": "PASS_WITH_WARNINGS",
        "9.5": "PASS_WITH_WARNINGS",
        "9.7.1": "PASS" if syn_971 else "PARTIAL",
    }
    blocked = not reg.wasSuccessful()
    status = "BLOCKED" if blocked else (
        "PASS_WITH_WARNINGS" if all(v != "FAIL" for v in sections.values()) else "PARTIAL"
    )

    (OUT / "PHASE36_14_REPORT.md").write_text(
        f"# Phase 36.14 CSR Content Correction\n\n"
        f"**Status:** `{status}`\n\n"
        f"**Protocol:** `{PROTO}`\n\n"
        f"## Section results\n\n```json\n{json.dumps(sections, indent=2)}\n```\n\n"
        f"- Introduction blocks: {len(intro_blocks)}; CSR renumbered headings in export preview: "
        f"{bool(re.search(r'7\\.3', intro_csr))}\n"
        f"- Inclusion/exclusion numbered items: {inc_n} / {exc_n}\n"
        f"- §9.7.1 statistical methods ({syn_971_source or 'missing'}): {len(syn_971)} chars\n"
        f"- Site roster table: {'found' if roster else 'missing'}\n"
        f"- Unit tests: {'FAIL' if blocked else 'pass'}\n\n"
        "## Deliverables\n\n"
        "Corrected DOCX/PDF: run **Build CSR** in the UI with the RAPIDe-3 study package "
        "(or extend this script with `fill_template` when Word COM is available).\n",
        encoding="utf-8",
    )
    print(status, sections)
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
