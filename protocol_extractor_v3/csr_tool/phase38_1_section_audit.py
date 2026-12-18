"""Section-by-section audit: RAPIDE3 corrected CSR (docx + PDF vs 13 Nov)."""
from __future__ import annotations

import csv
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
OUT = REPO / "phase38_1"
DOCX = OUT / "RAPIDE3_CORRECTED_CSR.docx"
PDF_NEW = OUT / "RAPIDE3_CORRECTED_CSR.pdf"
PDF_13 = Path(
    r"C:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf"
)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# ICH top-level — exact Heading1 titles in the Word template
H1_TITLES = [
    ("1", "TITLE PAGE"),
    ("2", "SYNOPSIS"),
    ("3", "TABLE OF CONTENTS"),
    ("4", "LIST OF ABBREVIATIONS & DEFINITION OF TERMS"),
    ("5", "ETHICS AND REGULATORY APPROVAL"),
    ("6", "INVESTIGATORS AND STUDY ADMINISTRATIVE STRUCTURE"),
    ("7", "INTRODUCTION"),
    ("8", "STUDY OBJECTIVES"),
    ("9", "INVESTIGATIONAL PLAN"),
    ("10", "STUDY POPULATION"),
    ("11", "EFFICACY EVALUATIONS"),
    ("12", "SAFETY EVALUATION"),
    ("13", "DISCUSSION AND OVERALL CONCLUSIONS"),
    ("14", "TABLES, FIGURES AND GRAPHS"),
    ("15", "REFERENCES"),
    ("16", "APPENDICES"),
]
ICH_SECTIONS = [(a, re.compile(re.escape(b), re.I)) for a, b in H1_TITLES]

SUBSPOTS = [
    ("2", "Synopsis Table 1", re.compile(r"Table\s+I\b|TABLE\s+I\b", re.I)),
    ("2", "Synopsis Table 2", re.compile(r"Table\s+II\b", re.I)),
    ("5.1", "Ethics Table I", re.compile(r"ethics\s+committee|Table\s+I\b", re.I)),
    ("6", "Table II personnel", re.compile(r"Table\s+II\b", re.I)),
    ("7.1", "Therapeutic area", re.compile(r"7\.1|THERAPEUTIC\s+AREA", re.I)),
    ("9.1", "Overall design", re.compile(r"OVERALL\s+STUDY\s+DESIGN", re.I)),
    ("9.1.1", "Study timing + SoA", re.compile(r"STUDY\s+TIMING|Schedule\s+of\s+Events", re.I)),
    ("9.1.2", "Study location", re.compile(r"STUDY\s+LOCATION|Participating", re.I)),
    ("9.2", "Discussion + SoA", re.compile(r"DISCUSSION\s+OF\s+STUDY\s+DESIGN", re.I)),
    ("9.3", "Population lead", re.compile(r"SELECTION\s+OF\s+STUDY\s+POPULATION", re.I)),
    ("9.5.1", "SoA canonical", re.compile(r"9\.5\.1|Schedule\s+of\s+Events|Table\s+III", re.I)),
]

DEFECT_RES = [
    ("placeholder", re.compile(r"\[to be entered\]|\[insert\]|TODO", re.I)),
    ("col_key_leak", re.compile(r"\bcol2\b.*\bcol3\b", re.I)),
    ("not_stated_leak", re.compile(r"NOT_STATED|REVIEW_REQUIRED", re.I)),
    ("extraction_fail", re.compile(r"Table could not be extracted", re.I)),
]


def para_style_text(p) -> tuple[str, str]:
    style = ""
    ppr = p.find(W + "pPr")
    if ppr is not None:
        ps = ppr.find(W + "pStyle")
        if ps is not None:
            style = ps.get(W + "val") or ""
    text = "".join(t.text or "" for t in p.iter(W + "t")).replace("\xa0", " ").strip()
    return style, text


def load_blocks(docx: Path) -> list[tuple[str, str, int]]:
    root = ET.fromstring(zipfile.ZipFile(docx).read("word/document.xml"))
    body = root.find(W + "body")
    out: list[tuple[str, str, int]] = []
    for child in body or []:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            style, text = para_style_text(child)
            lvl = 0
            if style.startswith("Heading"):
                try:
                    lvl = int(style.replace("Heading", "").strip() or "0")
                except ValueError:
                    lvl = 1
            out.append(("p", text, lvl))
        elif tag == "tbl":
            out.append(("tbl", "", 0))
    return out


def slice_between(blocks, start_pred, end_pred) -> list:
    i0 = None
    for i, (k, t, lvl) in enumerate(blocks):
        if k == "p" and t and start_pred(t, lvl):
            i0 = i
            break
    if i0 is None:
        return []
    seg = []
    for j in range(i0 + 1, len(blocks)):
        k, t, lvl = blocks[j]
        if k == "p" and t and end_pred(t, lvl, blocks[i0][2]):
            break
        seg.append((k, t))
    return seg


def stats(seg) -> dict:
    paras = [t for k, t in seg if k == "p" and t]
    tbl = sum(1 for k, _ in seg if k == "tbl")
    chars = sum(len(t) for t in paras)
    blob = "\n".join(paras)
    defects = {name: bool(rx.search(blob)) for name, rx in DEFECT_RES}
    soa = bool(re.search(r"Schedule\s+of\s+Events", blob, re.I))
    markers = len(re.findall(r"9\.[123]\([a-z]\)", blob, re.I))
    return {
        "paras": len(paras),
        "tables": tbl,
        "chars": chars,
        "soa": soa,
        "side_markers": markers,
        "defects": defects,
        "empty": len(paras) == 0 and tbl == 0,
    }


def ich_section_stats(blocks, sec_id: str) -> dict:
    titles = {a: b for a, b in H1_TITLES}
    title = titles.get(sec_id, "")
    next_id = str(int(sec_id) + 1) if sec_id.isdigit() else ""
    next_title = titles.get(next_id, "")

    def start(t, lvl):
        return lvl == 1 and t.upper().strip() == title.upper()

    def end(t, lvl, _slvl):
        return lvl == 1 and bool(next_title) and t.upper().strip() == next_title.upper()

    seg = slice_between(blocks, start, end)
    return stats(seg)


def subsection_stat(blocks, sid: str, label: str, hint: re.Pattern) -> dict:
    if sid == "9.1":
        seg = slice_between(
            blocks,
            lambda t, lvl: "OVERALL STUDY DESIGN AND PLAN" in t.upper() and lvl == 2,
            lambda t, lvl, sl: lvl == 3 and "STUDY TIMING" in t.upper(),
        )
    elif sid == "9.2":
        seg = slice_between(
            blocks,
            lambda t, lvl: "DISCUSSION OF STUDY DESIGN" in t.upper() and lvl == 2,
            lambda t, lvl, sl: lvl == 2 and "SELECTION OF STUDY POPULATION" in t.upper(),
        )
    elif sid == "9.3":
        seg = slice_between(
            blocks,
            lambda t, lvl: t.upper().strip() == "SELECTION OF STUDY POPULATION" and lvl == 2,
            lambda t, lvl, sl: "INCLUSION CRITERIA" in t.upper() and lvl == 3,
        )
    elif sid == "5.1":
        seg = slice_between(
            blocks,
            lambda t, lvl: t.upper().strip() == "INDEPENDENT ETHICS COMMITTEE",
            lambda t, lvl, sl: t.upper().strip() == "ETHICAL CONDUCT OF THE STUDY",
        )
    elif sid == "6":
        seg = slice_between(
            blocks,
            lambda t, lvl: "INVESTIGATORS AND STUDY ADMINISTRATIVE" in t.upper() and lvl == 1,
            lambda t, lvl, sl: "INTRODUCTION" == t.upper().strip() and lvl == 1,
        )
    elif sid == "7.1":
        seg = slice_between(
            blocks,
            lambda t, lvl: t.upper().strip() == "THERAPEUTIC AREA",
            lambda t, lvl, sl: t.upper().strip() == "RATIONALE FOR THE STUDY",
        )
    else:
        return {"label": label, "status": "skip"}
    st = stats(seg)
    st["label"] = label
    st["status"] = "empty" if st["empty"] else ("ok" if st["chars"] > 80 or st["tables"] else "thin")
    if sid in ("9.1.1", "9.2") and not st["soa"]:
        st["status"] = "review" if sid == "9.1.1" else st["status"]
    if sid == "9.2" and st["soa"] and st["chars"] > 5000:
        st["status"] = "ok"
    return st


def pdf_section_pages(pdf: Path) -> dict[str, int]:
    import fitz

    doc = fitz.open(pdf)
    pages = {}
    for sec, pat in ICH_SECTIONS:
        for i in range(doc.page_count):
            if pat.search(doc[i].get_text("text") or ""):
                pages[sec] = i + 1
                break
    doc.close()
    return pages


def main() -> int:
    if not DOCX.is_file():
        print("Missing", DOCX, file=sys.stderr)
        return 2
    blocks = load_blocks(DOCX)
    rows = []
    for sec_id, _pat in ICH_SECTIONS:
        st = ich_section_stats(blocks, sec_id)
        defect_hits = [k for k, v in st["defects"].items() if v]
        rows.append({
            "section": sec_id,
            "paras": st["paras"],
            "tables": st["tables"],
            "chars": st["chars"],
            "status": "EMPTY" if st["empty"] else ("DEFECT" if defect_hits else "ok"),
            "flags": ";".join(defect_hits) or "",
        })

    sub_rows = []
    for sid, label, _ in SUBSPOTS:
        if sid in ("2", "9.5.1"):
            continue
        sub_rows.append(subsection_stat(blocks, sid, label, _))

    # Known §9 sub-sections from headings
    for sid, label, pred in [
        ("9.1.1", "Study timing + SoA", None),
        ("9.1.2", "Study location", None),
    ]:
        if sid == "9.1.1":
            seg = slice_between(
                blocks,
                lambda t, lvl: t.upper().strip() == "STUDY TIMING",
                lambda t, lvl, sl: t.upper().strip() == "STUDY LOCATION",
            )
        else:
            seg = slice_between(
                blocks,
                lambda t, lvl: t.upper().strip() == "STUDY LOCATION",
                lambda t, lvl, sl: "DISCUSSION OF STUDY DESIGN" in t.upper(),
            )
        st = stats(seg)
        st["label"] = label
        st["status"] = "empty" if st["empty"] else ("ok" if st["soa"] or st["chars"] > 200 else "review")
        sub_rows.append(st)

    out_md = OUT / "CSR_SECTION_BY_SECTION_AUDIT.md"
    lines = [
        "# RAPIDE3 CSR — section-by-section audit",
        "",
        f"**Document:** `{DOCX.name}`",
        f"**Generated:** from docx XML structure + PDF compare",
        "",
        "## ICH sections (body)",
        "",
        "| § | Paragraphs | Tables | Chars | Status | Flags |",
        "|---|------------|--------|-------|--------|-------|",
    ]
    for r in rows:
        lines.append(
            f"| {r['section']} | {r['paras']} | {r['tables']} | {r['chars']} | {r['status']} | {r['flags']} |"
        )

    lines += ["", "## Key subsections (13 Nov focus)", "", "| Slot | Paras | Tables | SoA | Markers | Status |", "|------|-------|--------|-----|----------|--------|"]
    for s in sub_rows:
        if s.get("status") == "skip":
            continue
        lines.append(
            f"| {s['label']} | {s.get('paras', '')} | {s.get('tables', '')} | "
            f"{'Y' if s.get('soa') else 'N'} | {s.get('side_markers', '')} | {s.get('status', '')} |"
        )

    if PDF_NEW.is_file() and PDF_13.is_file():
        p13 = pdf_section_pages(PDF_13)
        pnew = pdf_section_pages(PDF_NEW)
        lines += ["", "## PDF start page (13 Nov vs corrected)", "", "| § | 13 Nov | Corrected | Δ |", "|---|--------|-----------|---|"]
        for sec, _ in ICH_SECTIONS:
            a, b = p13.get(sec), pnew.get(sec)
            d = (b - a) if a and b else ""
            lines.append(f"| {sec} | {a or '—'} | {b or '—'} | {d} |")

        sys.path.insert(0, str(ROOT / "csr_tool"))
        from _section_compare_ab import scan

        sa, sb = scan(PDF_13), scan(PDF_NEW)
        lines += [
            "",
            "## PDF defects scan",
            "",
            f"- 13 Nov pages: {sa['pages']}, table refs: {sa['table_count_guess']}",
            f"- Corrected pages: {sb['pages']}, table refs: {sb['table_count_guess']}",
            "",
        ]
        for k in sa["defects"]:
            pa, pb = sa["defects"][k], sb["defects"].get(k, [])
            if pa or pb:
                lines.append(f"- **{k}:** 13 Nov {len(pa)} pgs, corrected {len(pb)} pgs")

    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out_md)
    for r in rows:
        print(f"§{r['section']:>2} {r['status']:8} paras={r['paras']:4} tbl={r['tables']:3} chars={r['chars']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())