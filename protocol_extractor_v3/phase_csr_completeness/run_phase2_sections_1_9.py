"""Phase 2 — Reconcile CSR Sections 1–9 against protocol source (audit + CSV deliverables)."""
from __future__ import annotations

import csv
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
PROTO = ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
CANON = "PHA022121-C306"

CSR_CANDIDATES = [
    ROOT / "phase_csr_completeness" / "CORRECTED_CSR.docx",
    Path(r"c:\Users\aashish\Downloads\Deucrictibant_CSR_openrouter.docx"),
    ROOT / "csr_tool" / "Deucrictibant_reference_build.docx",
    ROOT / "csr_tool" / "Deucrictibant_openrouter_e2e.docx",
]

SECTIONS_1_9 = [
    ("1", "Title Page", r"(?i)title\s+page|clinical\s+study\s+report"),
    ("2", "Synopsis", r"(?i)\b2\s+synopsis\b|\bsynopsis\b"),
    ("3", "Table of Contents", r"(?i)table\s+of\s+contents"),
    ("4", "Abbreviations", r"(?i)abbreviations"),
    ("5", "Ethics and Regulatory Approval", r"(?i)ethics"),
    ("6", "Investigators and Study Administrative Structure", r"(?i)investigators"),
    ("7", "Introduction", r"(?i)\b7\s+introduction\b"),
    ("7.1", "Therapeutic Area", r"(?i)therapeutic\s+area"),
    ("7.2", "Rationale for the Study", r"(?i)rationale"),
    ("8", "Study Objectives", r"(?i)\b8\s+study\s+objectives\b"),
    ("9.1", "Overall Study Design and Plan", r"(?i)9\.1\s+overall"),
    ("9.1.1", "Study Timing", r"(?i)9\.1\.1\s+study\s+timing"),
    ("9.1.2", "Study Location", r"(?i)9\.1\.2\s+study\s+location"),
    ("9.2", "Discussion of Study Design", r"(?i)9\.2\s+discussion"),
    ("9.3.1", "Inclusion Criteria", r"(?i)9\.3\.1\s+inclusion"),
    ("9.3.2", "Exclusion Criteria", r"(?i)9\.3\.2\s+exclusion"),
    ("9.3.3", "Withdrawal", r"(?i)9\.3\.3\s+withdrawal"),
    ("9.4.1", "Treatments Administered", r"(?i)9\.4\.1\s+treatments"),
    ("9.4.6", "Blinding", r"(?i)9\.4\.6\s+blinding"),
    ("9.4.7", "Prior and Concomitant Therapy", r"(?i)9\.4\.7"),
    ("9.5.1", "Efficacy and Safety Measurements", r"(?i)9\.5\.1"),
    ("9.5.3", "Efficacy Variables", r"(?i)9\.5\.3"),
    ("9.6", "Data Quality Assurance", r"(?i)9\.6\s+data"),
    ("9.7.1", "Statistical and Analytical Plans", r"(?i)9\.7\.1"),
    ("9.7.2", "Determination of Sample Size", r"(?i)9\.7\.2"),
    ("9.8.1", "Protocol Amendments", r"(?i)9\.8\.1"),
]


@dataclass
class SectionSlice:
    section_id: str
    body: str


def _docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join((t.text or "") + "\n" for t in root.iter(f"{ns}t"))


def _pick_csr() -> Path:
    for p in CSR_CANDIDATES:
        if p.is_file():
            return p
    raise FileNotFoundError("No CSR DOCX found among candidates")


def _slice_csr_sections(text: str) -> dict[str, str]:
    """Rough body text after each CSR heading token."""
    heads = list(re.finditer(
        r"(?m)(\d{1,2}(?:\.\d+){0,3})\s+([A-Z][^\n]{2,90})",
        text,
    ))
    out: dict[str, str] = {}
    for i, m in enumerate(heads):
        sid = m.group(1)
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[m.end():end].strip()
        if sid not in out or len(body) > len(out[sid]):
            out[sid] = body
    return out


def _csr_section(text: str, sid: str, title_pat: str) -> str:
    """Body under a CSR subsection (Word often omits auto-list numbers in flat text)."""
    slices = _slice_csr_sections(text)
    by_num = slices.get(sid, "")
    m = re.search(title_pat, text, re.I)
    by_title = ""
    if m:
        start = m.end() if m.start() == 0 or not re.match(r"^\d", m.group(0)) else m.start()
        rest = text[start : start + 12000]
        nxt = re.search(
            r"(?m)(?:\d{1,2}(?:\.\d+){0,3}\s+[A-Z]|"
            r"INCLUSION CRITERIA|EXCLUSION CRITERIA|WITHDRAWAL|STUDY OBJECTIVES|"
            r"INTRODUCTION|INVESTIGATIONAL PLAN|EFFICACY|ADVERSE EVENTS)",
            rest,
        )
        by_title = (rest[: nxt.start()] if nxt else rest).strip()
    return by_title if len(by_title) > len(by_num) else by_num


def _numbered_criteria(block: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for m in re.finditer(r"(?m)^\s*(\d+)[\.)]\s+", block):
        num = m.group(1)
        if int(num) > 60:
            continue
        end = block.find("\n", m.end() + 1)
        nxt = re.search(r"(?m)^\s*\d+[\.)]\s+", block[m.end():])
        end_pos = m.end() + nxt.start() if nxt else len(block)
        txt = block[m.end():end_pos].strip()
        if len(txt) > 5:
            prev = rows.get(num, "")
            if len(txt) > len(prev):
                rows[num] = txt[:2000]
    return rows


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


def run() -> None:
    from phase36_15_protocol_evidence import (
        extract_eligibility_deterministic,
        extract_introduction_subsections,
        extract_synopsis_statistical_methods,
        extract_table3_objectives,
        normalize_ws,
        text_completeness,
    )
    import csr_assembly as CA
    import csr_builder
    import csr_synopsis
    import study_package_gate as spg

    csr_path = _pick_csr()
    csr_text = _docx_text(csr_path)
    raw = PROTO.read_bytes()
    proto_bytes, iso_rep = spg.isolate_protocol_version(raw, keep="latest")
    stub = type("R", (), {"pdf_bytes": proto_bytes, "pages": [], "document_id": "PROTO"})()

    page = csr_builder.build_csr_title_page(stub, use_llm=False)
    synopsis = csr_synopsis.build_csr_synopsis(stub, title_page=page, sap_result=None, use_llm=False)
    obj_item = CA.objectives_content(stub)

    # --- Section 1–9 master reconciliation
    sec19: list[dict] = []
    proto_fields = {
        "study_id": CANON,
        "title_page_protocol": (page.get("protocol").value if page.get("protocol") else "").strip(),
        "sponsor": (page.get("sponsor").value if page.get("sponsor") else "").strip(),
        "product": (page.get("investigational_product").value if page.get("investigational_product") else "").strip(),
        "phase": (page.get("phase").value if page.get("phase") else "").strip(),
    }

    for sid, title, pat in SECTIONS_1_9:
        body = _csr_section(csr_text, sid, pat)
        status = "POPULATED" if len(body) > 120 else ("STUB" if body else "MISSING")
        if "not applicable" in body.lower()[:200]:
            status = "NOT_APPLICABLE"
        gap = ""
        if sid == "1":
            if re.search(r"\[Study\s*number\]", csr_text, re.I):
                gap = "Unresolved [Study number] placeholder"
            elif CANON not in csr_text:
                gap = "Canonical study id not in DOCX"
            elif re.search(r"amendment\s+4", proto_fields["title_page_protocol"], re.I):
                gap = "Amendment text in protocol number field (source risk)"
            elif CANON in csr_text and proto_fields["title_page_protocol"].upper().startswith("PHA"):
                status = "VERIFIED"
        if sid == "2":
            missing = [k for k in csr_synopsis.SYNOPSIS_FIELDS if not (synopsis.get(k) and (synopsis.get(k).value or "").strip())]
            if synopsis.filled_count < 12:
                gap = f"Synopsis source gaps: {len(missing)} field(s)"
            if re.search(r"120\s+participants", body, re.I) and "analysed" in body.lower():
                gap = (gap + "; " if gap else "") + "Check planned vs analysed N in synopsis"
        if sid in ("9.3.1", "9.3.2") and len(body) < 80:
            gap = "Eligibility section thin or empty in CSR vs protocol"
        if sid == "9.7.1" and len(body) > 8000:
            gap = "§9.7.1 very long — verify not full SAP paste"
        sec19.append({
            "section_id": sid,
            "section_title": title,
            "csr_docx": csr_path.name,
            "csr_status": status,
            "csr_body_chars": len(body),
            "source_authority": "protocol_isolated_latest",
            "protocol_pages_note": str({
                "kept": iso_rep.get("kept"),
                "latest": iso_rep.get("latest"),
                "removed": len(iso_rep.get("removed") or []),
            }),
            "gap_or_action": gap or ("PRESERVE" if status in ("VERIFIED", "POPULATED") else "RECONSTRUCT"),
            "validation_status": "PASS" if status in ("VERIFIED", "POPULATED") and not gap else "REVIEW",
        })

    # --- Objectives / endpoints
    obj_rows: list[dict] = []
    table3 = extract_table3_objectives(proto_bytes)
    csr_sec8 = _csr_section(csr_text, "8", r"(?i)study\s+objectives")
    for i, row in enumerate(table3, start=1):
        obj_id = f"OBJ-{i:03d}"
        obj_txt = row.get("objective_text", "")
        end_txt = row.get("endpoint_text", "")
        tier = row.get("tier", "")
        match = text_completeness(obj_txt[:500], csr_sec8[:8000])
        if tier == "other" and re.search(r"(?i)exploratory", obj_txt):
            tier = "exploratory"
        obj_rows.append({
            "objective_id": obj_id,
            "objective_type": tier,
            "objective_text": obj_txt[:1500],
            "endpoint_id": f"EP-{i:03d}" if end_txt else "",
            "endpoint_definition": end_txt[:1500],
            "source_page": row.get("physical_page", ""),
            "source_ref": "Protocol Table 3",
            "csr_match": match,
            "csr_has_exploratory": "yes" if re.search(r"(?i)exploratory", csr_sec8) else "no",
            "validation_status": "PASS" if match in ("FULL", "PARTIAL") else "GAP",
        })
    if obj_item and obj_item.markdown:
        if not any(r["objective_type"] == "exploratory" for r in obj_rows):
            if re.search(r"(?i)exploratory", obj_item.markdown):
                obj_rows.append({
                    "objective_id": "OBJ-CSR8",
                    "objective_type": "exploratory",
                    "objective_text": "Exploratory (from csr_assembly lift)",
                    "endpoint_id": "",
                    "endpoint_definition": "",
                    "source_page": "",
                    "source_ref": "csr_assembly.objectives_content",
                    "csr_match": "FULL" if re.search(r"(?i)exploratory", csr_sec8) else "MISSING_IN_CSR",
                    "csr_has_exploratory": "yes" if re.search(r"(?i)exploratory", csr_sec8) else "no",
                    "validation_status": "REVIEW",
                })

    # --- Eligibility
    elig_rows: list[dict] = []
    csr_inc = _csr_section(csr_text, "9.3.1", r"9\.3\.1")
    csr_exc = _csr_section(csr_text, "9.3.2", r"9\.3\.2")
    csr_inc_map = _numbered_criteria(csr_inc)
    csr_exc_map = _numbered_criteria(csr_exc)
    for which, csr_map, csr_block in (
        ("inclusion", csr_inc_map, csr_inc),
        ("exclusion", csr_exc_map, csr_exc),
    ):
        for cr in extract_eligibility_deterministic(proto_bytes, which):
            match = text_completeness(cr.source_text[:400], csr_map.get(cr.source_number, csr_block))
            elig_rows.append({
                "criterion_type": which,
                "criterion_number": cr.source_number,
                "source_text": cr.source_text[:1200],
                "source_page": cr.physical_page,
                "printed_page": cr.printed_page,
                "in_csr_numbered": "yes" if cr.source_number in csr_map else "no",
                "csr_match_status": match,
                "validation_status": "PASS" if match == "FULL" and cr.source_number in csr_map else "GAP",
            })

    # --- Sites / investigators
    site_rows: list[dict] = []
    syn_centres = (synopsis.get("study_centres").value or "").strip() if synopsis.get("study_centres") else ""
    syn_inv = (synopsis.get("investigators").value or "").strip() if synopsis.get("investigators") else ""
    csr_912 = _csr_section(csr_text, "9.1.2", r"9\.1\.2")
    csr_6 = _csr_section(csr_text, "6", r"(?i)investigators")
    has_site_table = bool(re.search(r"(?i)principal\s+investigator|patients\s+randomised", csr_912))
    site_rows.extend([
        {
            "field": "synopsis_study_centres",
            "source_value": syn_centres[:800],
            "source_page": "protocol_synopsis",
            "csr_section": "2 Synopsis",
            "csr_value": _csr_section(csr_text, "2", "synopsis")[:400],
            "match_status": text_completeness(syn_centres[:300], csr_text[:50000]),
        },
        {
            "field": "synopsis_investigators",
            "source_value": syn_inv[:400] or "(manual/TLF — not in protocol)",
            "source_page": "n/a",
            "csr_section": "2 / 6 / 9.1.2",
            "csr_value": (csr_6[:300] + " | " + csr_912[:300])[:600],
            "match_status": "ANCHORED" if has_site_table else "REVIEW",
        },
        {
            "field": "section_9.1.2_site_roster",
            "source_value": "TLF / appendix site table when present",
            "source_page": "protocol_or_TLF",
            "csr_section": "9.1.2",
            "csr_value": csr_912[:1200],
            "match_status": "PASS" if has_site_table and len(csr_912) > 100 else "GAP",
        },
        {
            "field": "sponsor_section_6",
            "source_value": proto_fields["sponsor"],
            "source_page": "title/synopsis",
            "csr_section": "6",
            "csr_value": csr_6[:400],
            "match_status": text_completeness(proto_fields["sponsor"], csr_6),
        },
    ])

    # --- Treatments
    treat_rows: list[dict] = []
    treat_pat = re.compile(
        r"(?is)(6\.\d+\s+treatment|investigational\s+product|dose|blinding|randomi[sz])",
    )
    import fitz

    doc = fitz.open(stream=proto_bytes, filetype="pdf")
    proto_full = "\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
    doc.close()
    for sid, label in [
        ("9.4.1", "Treatments Administered"),
        ("9.4.6", "Blinding"),
        ("9.4.7", "Prior and Concomitant Therapy"),
    ]:
        csr_b = _csr_section(csr_text, sid, sid.replace(".", r"\."))
        src_m = re.search(r"(?is)\b6\.\d+[^\n]{0,40}" + label.split()[0], proto_full)
        src_ex = src_m.group(0)[:400] if src_m else "protocol §6 treatment blocks"
        treat_rows.append({
            "subsection": sid,
            "subsection_title": label,
            "source_excerpt": src_ex[:800],
            "source_ref": "protocol §6 investigational plan",
            "csr_excerpt": csr_b[:800],
            "csr_chars": len(csr_b),
            "match_status": text_completeness(
                "deucrictibant placebo crossover" if "9.4.1" in sid else "blind",
                csr_b,
            ),
            "validation_status": "PASS" if len(csr_b) > 80 else "GAP",
        })

    # --- Assessments (9.5.x)
    assess_rows: list[dict] = []
    for sid, label in [
        ("9.5.1", "Efficacy and Safety Measurements Assessed"),
        ("9.5.3", "Efficacy Variables"),
    ]:
        csr_b = _csr_section(csr_text, sid, sid.replace(".", r"\."))
        src_hint = "protocol endpoints / schedule of assessments"
        if re.search(r"(?i)hae|attack|vas|ae", csr_b):
            in_csr = "yes"
        else:
            in_csr = "partial" if len(csr_b) > 60 else "no"
        assess_rows.append({
            "subsection": sid,
            "variable_or_measure": label,
            "source_ref": src_hint,
            "source_page": "",
            "in_csr": in_csr,
            "csr_chars": len(csr_b),
            "match_status": "PASS" if len(csr_b) > 200 else "REVIEW",
            "validation_status": "PASS" if len(csr_b) > 200 else "GAP",
        })

    stat_src, stat_pg, _ = extract_synopsis_statistical_methods(proto_bytes)
    csr_971 = _csr_section(csr_text, "9.7.1", r"9\.7\.1")
    assess_rows.append({
        "subsection": "9.7.1",
        "variable_or_measure": "Statistical methods (synopsis summary vs CSR)",
        "source_ref": f"protocol synopsis p.{stat_pg}",
        "source_page": stat_pg,
        "in_csr": "yes" if stat_src and normalize_ws(stat_src[:200]) in normalize_ws(csr_971) else "partial",
        "csr_chars": len(csr_971),
        "match_status": text_completeness(stat_src[:1500], csr_971[:4000]),
        "validation_status": "REVIEW" if len(csr_971) > 8000 else "PASS",
    })

    _write_csv(OUT / "SECTION_1_9_RECONCILIATION.csv", sec19)
    _write_csv(OUT / "OBJECTIVES_ENDPOINTS_RECONCILIATION.csv", obj_rows)
    _write_csv(OUT / "ELIGIBILITY_CRITERIA_RECONCILIATION.csv", elig_rows)
    _write_csv(OUT / "SITE_INVESTIGATOR_RECONCILIATION.csv", site_rows)
    _write_csv(OUT / "TREATMENT_RECONCILIATION.csv", treat_rows)
    _write_csv(OUT / "ASSESSMENT_RECONCILIATION.csv", assess_rows)

    gaps = sum(1 for r in sec19 if r["validation_status"] != "PASS")
    elig_gaps = sum(1 for r in elig_rows if r["validation_status"] == "GAP")
    (OUT / "PHASE_2_SECTIONS_1_9.md").write_text(
        f"""# Phase 2 — Sections 1–9 reconciliation

**CSR compared:** `{csr_path}`  
**Protocol:** latest isolated version from combined upload ({iso_rep.get('kept', 'latest')})  
**Canonical study:** {CANON}

## Summary

| Deliverable | Rows | Notes |
|-------------|------|-------|
| SECTION_1_9_RECONCILIATION | {len(sec19)} | {gaps} section(s) need review |
| OBJECTIVES_ENDPOINTS | {len(obj_rows)} | Table 3 + §8 CSR match |
| ELIGIBILITY_CRITERIA | {len(elig_rows)} | {elig_gaps} criterion gap(s) |
| SITE_INVESTIGATOR | {len(site_rows)} | §9.1.2 roster check |
| TREATMENT | {len(treat_rows)} | §9.4.x |
| ASSESSMENT | {len(assess_rows)} | §9.5 / §9.7.1 synopsis alignment |

## Critical gaps (preserve verified content elsewhere)

- **§9.3.1 / §9.3.2:** Compare numbered criterion counts — CSR body often thinner than protocol ({len(elig_rows)} source criteria).
- **§9.7.1:** Use protocol synopsis statistical methods only; SAP basis remains Amendment **4** per Phase 1 (not 4.1).
- **Synopsis actual N:** Must not substitute planned **n** for analysed populations.

## Phase 2 status

**PARTIAL** until eligibility and §9.7.1 length issues are closed in export (Phase 2 documents gaps; engine fixes are Phase 5+).

## Next phase

**Phase 3 — Results integration (Sections 10–12)** — requires TLF-linked results registry.
""",
        encoding="utf-8",
    )
    print(f"Wrote Phase 2 artifacts to {OUT}")


if __name__ == "__main__":
    run()