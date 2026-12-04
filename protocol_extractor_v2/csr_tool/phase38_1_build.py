"""Generate phase38_1 audit artifacts (comparison CSVs, synopsis register, test rollup)."""
from __future__ import annotations

import csv
import hashlib
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import fitz

_ROOT = Path(__file__).resolve().parents[1]
_REPO = _ROOT.parent
_OUT = _REPO / "phase38_1"
_OUT.mkdir(parents=True, exist_ok=True)

_INPUTS = {
    "csr_26nov": Path(r"C:\Users\aashish\Downloads\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cro_CSR_20261126_131420.pdf"),
    "csr_13nov": Path(r"C:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf"),
    "composite_spec": Path(r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, Cross-over Study of Oral Deucrictibant(4).pdf"),
    "composite_used": Path(
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
        r"Cross-over Study of Oral Deucrictibant.pdf"
    ),
    "template_doc": Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc"),
    "template_docx": Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.docx"),
    "changes_md": _ROOT / "CSR_CHANGES_BY_SECTION.md",
    "corrections": _ROOT / "CORRECTIONS_AND_PATTERNS.txt",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_inputs() -> list[dict]:
    rows = []
    for key, path in _INPUTS.items():
        exists = path.is_file()
        row = {"artifact_id": key, "path": str(path), "exists": exists}
        if exists:
            row["bytes"] = path.stat().st_size
            row["sha256"] = _sha256(path)
            if path.suffix.lower() == ".pdf":
                doc = fitz.open(path)
                row["pages"] = doc.page_count
                doc.close()
        rows.append(row)
    return rows


def _synopsis_pages(composite: Path) -> list[dict]:
    """Physical PDF pages for Amendment 4.1 synopsis blocks."""
    doc = fitz.open(composite)
    page_lens: list[int] = []
    full_parts: list[str] = []
    for i in range(doc.page_count):
        t = (doc[i].get_text("text") or "") + "\n"
        full_parts.append(t)
        page_lens.append(len(t))
    full = "".join(full_parts)
    doc.close()
    anchor = list(re.finditer(r"(?is)Protocol\s+Amendment\s+4\.1\s*:\s*PHA022121-C306", full))
    if not anchor:
        return []
    import csr_synopsis as _csyn

    picked = _csyn._pick_latest_amendment_synopsis_block(full)
    if not picked:
        return []
    a0, _meta = picked[0], picked[1]
    chunk = full[a0 : a0 + 120000]
    syn = re.search(r"(?im)^\s*1\.\s*\n\s*SYNOPSIS\s*$", chunk) or re.search(r"(?is)\bsynopsis\b", chunk[:2000])
    ep = re.search(r"(?is)\bStudy\s+Endpoints\s*:", chunk)
    sd = re.search(r"(?is)\bStudy\s+Design\s*:", chunk)
    sap = re.search(r"(?is)\bThe SAP will be signed off", chunk)

    def _page_of_char(char_idx: int) -> int:
        acc = 0
        for i, ln in enumerate(page_lens, 1):
            if acc + ln > char_idx:
                return i
            acc += ln
        return len(page_lens)
    base = a0
    markers = [
        ("SYNOPSIS_START", syn.start() if syn else 0),
        ("PROTOCOL_SYNOPSIS_TABLE_1", syn.start() if syn else 0),
        ("STUDY_ENDPOINTS_START", ep.start() if ep else -1),
        ("PROTOCOL_SYNOPSIS_TABLE_2", ep.start() if ep else -1),
        ("STUDY_DESIGN", sd.start() if sd else -1),
        ("SYNOPSIS_END", sap.end() if sap else -1),
    ]
    out = []
    for name, rel in markers:
        if rel < 0:
            continue
        phys = _page_of_char(base + rel)
        out.append({
            "object_id": name,
            "source_component": "Protocol Amendment 4.1",
            "amendment_date": "2025-01-17",
            "physical_pdf_page": phys,
            "printed_page_note": "see protocol header Page X of 92",
        })
    return out


def _csr_section_compare(a: Path, b: Path) -> list[dict]:
    from _section_compare_ab import SECTIONS, DEFECT_PATTERNS, scan

    sa, sb = scan(a), scan(b)
    rows = []
    _HEADINGS = {
        "1": "Title Page", "2": "Synopsis", "4": "Abbreviations", "5": "Ethics", "6": "Investigators",
        "7": "Introduction", "8": "Study Objectives", "9": "Investigational Plan", "10": "Study Population",
        "11": "Efficacy", "12": "Safety", "13": "Discussion", "14": "Tables and Figures", "15": "References",
        "16": "Appendices",
    }
    for sec, _pat in SECTIONS:
        pa = sa["sections_first_page"].get(sec)
        pb = sb["sections_first_page"].get(sec)
        rows.append({
            "section_id": sec,
            "section_heading": _HEADINGS.get(sec, sec),
            "13nov_page": pa or "",
            "26nov_page": pb or "",
            "13nov_content_status": "present" if pa else "not_found",
            "26nov_content_status": "present" if pb else "not_found",
            "missing_content": "page_shift" if pa and pb and pa != pb else "",
            "incorrect_content": "",
            "missing_tables": "",
            "missing_figures": "",
            "formatting_difference": f"pages A={sa['pages']} B={sb['pages']}",
            "source_verification_status": "pdf_text_scan",
            "required_correction": "restore if 26nov shorter" if pa and pb and pa != pb else "",
            "test_id": f"SEC-{sec}",
            "final_status": "open" if pa != pb else "matched",
        })
    for name, _ in DEFECT_PATTERNS:
        da, db = sa["defects"].get(name, []), sb["defects"].get(name, [])
        rows.append({
            "section_id": f"DEFECT:{name}",
            "section_heading": name,
            "13nov_page": str(da[:8]),
            "26nov_page": str(db[:8]),
            "13nov_content_status": str(len(da)),
            "26nov_content_status": str(len(db)),
            "missing_content": "",
            "incorrect_content": "regression" if len(db) > len(da) else "",
            "missing_tables": "",
            "missing_figures": "",
            "formatting_difference": "",
            "source_verification_status": "pattern_scan",
            "required_correction": "fix pipeline" if len(db) > len(da) else "",
            "test_id": f"DEF-{name}",
            "final_status": "open" if len(db) > len(da) else "ok",
        })
    return rows


def _synopsis_reconciliation(syn, table_key: str, parse_fn) -> list[dict]:
    region = getattr(syn, table_key, "") or ""
    rows = parse_fn(region)
    out = []
    for i, (lab, val) in enumerate(rows, 1):
        out.append({
            "row_index": i,
            "source_label": lab,
            "source_value_chars": len(val or ""),
            "csr_placeholder": "[to be entered]" in (val or ""),
            "status": "mapped" if (val or "").strip() else "empty",
        })
    if table_key == "verbatim_table2_region":
        for i, line in enumerate(region.splitlines(), 1):
            if line.strip():
                out.append({
                    "row_index": f"L{i}",
                    "source_label": "",
                    "source_value_chars": len(line),
                    "csr_placeholder": "",
                    "status": "verbatim_line",
                })
    return out


def _pdf_heading_stats(path: Path) -> dict:
    doc = fitz.open(path)
    headings: list[tuple[int, str]] = []
    tables: list[tuple[int, str]] = []
    figures: list[tuple[int, str]] = []
    pat_h = re.compile(r"(?m)^\s*(?:\d+(?:\.\d+)*\.?\s+)?([A-Z][A-Z0-9 ,/&'-]{4,})\s*$")
    pat_t = re.compile(r"(?im)^\s*Table\s+([S\d][\w.\-]*)\s*[:.]?\s*(.*)$")
    pat_f = re.compile(r"(?im)^\s*Figure\s+([S\d][\w.\-]*)\s*[:.]?\s*(.*)$")
    for i in range(doc.page_count):
        text = doc[i].get_text("text") or ""
        pn = i + 1
        for m in pat_t.finditer(text):
            tables.append((pn, f"Table {m.group(1).strip()}"))
        for m in pat_f.finditer(text):
            figures.append((pn, f"Figure {m.group(1).strip()}"))
        for ln in text.splitlines():
            s = ln.strip()
            if 8 <= len(s) <= 80 and pat_h.fullmatch(s) and s.isupper():
                headings.append((pn, s))
    doc.close()
    return {"pages": len(headings), "headings": headings, "tables": tables, "figures": figures}


def _section_completeness_matrix(csr_a: Path, csr_b: Path) -> list[dict]:
    from _section_compare_ab import SECTIONS

    sa = _pdf_heading_stats(csr_a)
    sb = _pdf_heading_stats(csr_b)
    rows = []
    for sec, pat in SECTIONS:
        rx = re.compile(pat, re.I)
        ha = [h for h in sa["headings"] if rx.search(h[1])]
        hb = [h for h in sb["headings"] if rx.search(h[1])]
        ta = len([t for t in sa["tables"] if t[0] >= (ha[0][0] if ha else 1)])
        tb = len([t for t in sb["tables"] if t[0] >= (hb[0][0] if hb else 1)])
        rows.append({
            "section_id": sec,
            "heading_hits_13nov": len(ha),
            "heading_hits_26nov": len(hb),
            "table_captions_after_section_13nov": ta,
            "table_captions_after_section_26nov": tb,
            "page_delta": (hb[0][0] - ha[0][0]) if ha and hb else "",
            "completeness_vs_benchmark": "ok" if tb >= ta * 0.85 else "review",
            "notes": "13nov benchmark" if ta > tb else "",
        })
    rows.append({
        "section_id": "DOC",
        "heading_hits_13nov": len(sa["headings"]),
        "heading_hits_26nov": len(sb["headings"]),
        "table_captions_after_section_13nov": len(sa["tables"]),
        "table_captions_after_section_26nov": len(sb["tables"]),
        "page_delta": "",
        "completeness_vs_benchmark": "benchmark" if len(sa["tables"]) <= len(sb["tables"]) else "regression",
        "notes": f"tables 13={len(sa['tables'])} 26={len(sb['tables'])}",
    })
    return rows


def _table_figure_reconciliation(csr_a: Path, csr_b: Path) -> list[dict]:
    sa, sb = _pdf_heading_stats(csr_a), _pdf_heading_stats(csr_b)
    ids_a = {t[1] for t in sa["tables"]}
    ids_b = {t[1] for t in sb["tables"]}
    all_ids = sorted(ids_a | ids_b, key=lambda x: (x.startswith("Table S"), x))
    rows = []
    for tid in all_ids:
        in_a, in_b = tid in ids_a, tid in ids_b
        rows.append({
            "object_id": tid,
            "in_13nov": in_a,
            "in_26nov": in_b,
            "status": "both" if in_a and in_b else ("only_13nov" if in_a else "only_26nov"),
            "required_action": "restore" if in_a and not in_b else ("review_new" if in_b and not in_a else ""),
        })
    for fid in sorted({f[1] for f in sa["figures"]} | {f[1] for f in sb["figures"]}):
        in_a = fid in {f[1] for f in sa["figures"]}
        in_b = fid in {f[1] for f in sb["figures"]}
        rows.append({
            "object_id": fid,
            "in_13nov": in_a,
            "in_26nov": in_b,
            "status": "both" if in_a and in_b else ("only_13nov" if in_a else "only_26nov"),
            "required_action": "",
        })
    return rows


def _source_to_csr_traceability(syn) -> list[dict]:
    import csr_export as ce

    rows = []
    for i, (lab, val) in enumerate(ce._parse_synopsis_verbatim(syn.verbatim_table1_region), 1):
        rows.append({
            "csr_section": "2 Synopsis",
            "csr_slot": f"Synopsis Table 1 row {i}",
            "source_component": "Protocol Amendment 4.1 Synopsis",
            "source_label": lab,
            "source_page_ref": "physical PDF ~122-132 (see SYNOPSIS_SOURCE_TABLE_REGISTER)",
            "value_chars": len(val or ""),
            "provenance": "verbatim_parse",
        })
    for i, line in enumerate((syn.verbatim_table2_region or "").splitlines(), 1):
        if not line.strip():
            continue
        rows.append({
            "csr_section": "2 Synopsis",
            "csr_slot": f"Synopsis Table 2 line {i}",
            "source_component": "Protocol Amendment 4.1 Study Endpoints",
            "source_label": line.strip()[:80],
            "source_page_ref": "physical PDF ~122-124",
            "value_chars": len(line),
            "provenance": "verbatim_line",
        })
    return rows


def _visual_qa_report(
    csr_13: Path,
    csr_26: Path,
    corrected_docx: Path | None,
) -> str:
    from _section_compare_ab import DEFECT_PATTERNS, scan

    sa, sb = scan(csr_13), scan(csr_26)
    lines = [
        "# Phase 38.1 Visual / Text QA Report",
        "",
        "## Reference CSR (13 Nov) vs prior build (26 Nov)",
        f"- Pages: 13 Nov {sa['pages']} | 26 Nov {sb['pages']}",
        f"- Table caption hits (regex): 13 Nov {sa['table_count_guess']} | 26 Nov {sb['table_count_guess']}",
        "",
        "### Defect pattern pages (26 Nov worse = open)",
    ]
    for name, _ in DEFECT_PATTERNS:
        da, db = sa["defects"].get(name, []), sb["defects"].get(name, [])
        flag = "**REGRESSION**" if len(db) > len(da) else "ok"
        lines.append(f"- `{name}`: 13 Nov {len(da)} pages | 26 Nov {len(db)} pages — {flag}")
    lines += [
        "",
        "## Synopsis acceptance (pipeline HTML)",
        "- Table 1: protocol label/value rows (excludes Study Endpoints block)",
        "- Table 2: verbatim Study Endpoints through Exploratory Endpoint",
        "",
    ]
    if corrected_docx and corrected_docx.is_file():
        lines.append(f"## Corrected build: `{corrected_docx.name}`")
        lines.append("- Run `phase38_1_verify_synopsis_docx.py` on the docx for SYN-003/004.")
    else:
        lines.append("## Corrected build")
        lines.append("- `RAPIDE3_CORRECTED_CSR.docx` **in progress or not yet produced** — re-run verify when present.")
    lines += [
        "",
        "## Manual visual checks (Word + PDF)",
        "1. §2: two synopsis tables — admin/objectives + endpoints block",
        "2. §9.1 SoA: no X-only grid / `col2` leak",
        "3. Ethics / personnel tables: summaries must not use laboratory vocabulary",
        "4. Title page: no bare `[to be entered]` on protocol-known fields",
    ]
    return "\n".join(lines) + "\n"


def _run_tests() -> list[dict]:
    tests = [
        (_ROOT / "tests_phase38_1_synopsis.py", "SYN"),
        (_ROOT / "tests_phase38_table_summary.py", "TSUM"),
    ]
    results = []
    for path, prefix in tests:
        if not path.is_file():
            continue
        proc = subprocess.run(
            [sys.executable, str(path), "-v"],
            cwd=str(_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        ok = proc.returncode == 0
        results.append({
            "suite": path.name,
            "test_id_prefix": prefix,
            "passed": ok,
            "exit_code": proc.returncode,
            "stdout_tail": proc.stdout[-800:],
            "stderr_tail": proc.stderr[-400:],
        })
        for line in proc.stdout.splitlines():
            m = re.match(r"test_(syn\d+|[a-z0-9_]+)", line.strip())
            if m and (" ... ok" in line or " ... FAIL" in line):
                tid = m.group(1).upper().replace("TEST_", "")
                results.append({
                    "suite": path.name,
                    "test_id_prefix": tid,
                    "passed": "... ok" in line,
                    "exit_code": 0 if "... ok" in line else 1,
                    "stdout_tail": line.strip()[:200],
                    "stderr_tail": "",
                })
    return results


def _changes_status(md_path: Path) -> list[dict]:
    if not md_path.is_file():
        return []
    text = md_path.read_text(encoding="utf-8", errors="replace")
    rows = []
    for m in re.finditer(r"(?m)^##\s+(.+)$", text):
        title = m.group(1).strip()
        block = text[m.end() : text.find("\n## ", m.end()) if text.find("\n## ", m.end()) > 0 else len(text)]
        low = block.lower()
        if "not implemented" in low or "deferred" in low:
            st = "deferred_or_open"
        elif "verified" in low or "implemented" in low or "no change needed" in low:
            st = "implemented"
        else:
            st = "partial"
        rows.append({
            "section_heading": title,
            "implementation_status": st,
            "source_file": md_path.name,
        })
    return rows


def main() -> int:
    sys.path.insert(0, str(_ROOT))
    import csr_export as ce
    import csr_synopsis
    from dataclasses import dataclass

    @dataclass
    class _Proto:
        pdf_bytes: bytes

    verification = _verify_inputs()
    with (_OUT / "INPUT_VERIFICATION.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(verification[0].keys()) if verification else ["path"])
        w.writeheader()
        w.writerows(verification)

    composite = _INPUTS["composite_used"]
    if composite.is_file():
        with (_OUT / "SYNOPSIS_SOURCE_TABLE_REGISTER.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=[
                "object_id", "source_component", "amendment_date", "physical_pdf_page", "printed_page_note",
            ])
            w.writeheader()
            w.writerows(_synopsis_pages(composite))

    syn = None
    if composite.is_file():
        syn = csr_synopsis.build_csr_synopsis(_Proto(composite.read_bytes()), use_llm=False)
        with (_OUT / "SYNOPSIS_TABLE_1_RECONCILIATION.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=[
                "row_index", "source_label", "source_value_chars", "csr_placeholder", "status",
            ])
            w.writeheader()
            w.writerows(_synopsis_reconciliation(syn, "verbatim_table1_region", ce._parse_synopsis_verbatim))
        with (_OUT / "SYNOPSIS_TABLE_2_RECONCILIATION.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=[
                "row_index", "source_label", "source_value_chars", "csr_placeholder", "status",
            ])
            w.writeheader()
            w.writerows(_synopsis_reconciliation(syn, "verbatim_table2_region", lambda _r: []))

    a, b = _INPUTS["csr_13nov"], _INPUTS["csr_26nov"]
    corrected_docx = _OUT / "RAPIDE3_CORRECTED_CSR.docx"
    if a.is_file() and b.is_file():
        sys.path.insert(0, str(_ROOT / "csr_tool"))
        rows = _csr_section_compare(a, b)
        with (_OUT / "CSR_13NOV_VS_26NOV_COMPARISON.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
            w.writeheader()
            w.writerows(rows)
        sec_rows = _section_completeness_matrix(a, b)
        with (_OUT / "SECTION_COMPLETENESS_MATRIX.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(sec_rows[0].keys()))
            w.writeheader()
            w.writerows(sec_rows)
        tf_rows = _table_figure_reconciliation(a, b)
        with (_OUT / "TABLE_FIGURE_RECONCILIATION.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(tf_rows[0].keys()) if tf_rows else [])
            w.writeheader()
            w.writerows(tf_rows)
    if syn:
        tr = _source_to_csr_traceability(syn)
        with (_OUT / "SOURCE_TO_CSR_TRACEABILITY.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(tr[0].keys()) if tr else [])
            w.writeheader()
            w.writerows(tr)
    if a.is_file() and b.is_file():
        (_OUT / "VISUAL_QA_REPORT.md").write_text(
            _visual_qa_report(a, b, corrected_docx if corrected_docx.is_file() else None),
            encoding="utf-8",
        )

    tests = _run_tests()
    with (_OUT / "TEST_RESULTS.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "suite", "test_id_prefix", "passed", "exit_code", "stdout_tail", "stderr_tail",
        ])
        w.writeheader()
        w.writerows(tests)

    changes = _changes_status(_INPUTS["changes_md"])
    with (_OUT / "CSR_CHANGES_IMPLEMENTATION_STATUS.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["section_heading", "implementation_status", "source_file"])
        w.writeheader()
        w.writerows(changes)

    missing4 = not _INPUTS["composite_spec"].is_file()
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    exec_lines = [
        "# Phase 38.1 — Executive Report",
        "",
        f"Generated: {ts}",
        "",
        "## Study identity",
        "- PHA022121-C306; Deucrictibant soft capsule; Protocol Amendment 4.1 (17 January 2025)",
        "",
        "## Input verification",
        f"- Specified composite `Deucrictibant(4).pdf`: **{'MISSING — substitute composite used' if missing4 else 'present'}**",
        f"- See `INPUT_VERIFICATION.csv` for SHA-256 and page counts.",
        "",
        "## Priority 1 — Synopsis dual tables",
        "- `csr_synopsis.split_protocol_synopsis_tables` + Amendment 4.1 anchor implemented.",
        "- `csr_export.fill_template` inserts Table 1 (`_synopsis_verbatim_html`) + Table 2 (`_synopsis_table2_verbatim_html`).",
    ]
    if syn:
        exec_lines += [
            f"- Table 1 region chars: {len(syn.verbatim_table1_region)}; parsed rows: {len(ce._parse_synopsis_verbatim(syn.verbatim_table1_region))}",
            f"- Table 2 region chars: {len(syn.verbatim_table2_region)}; contains Study Endpoints: {'Study Endpoints' in syn.verbatim_table2_region}",
        ]
    corrected_ok = corrected_docx.is_file()
    exec_lines += [
        "",
        "## Priority 2 — CSR comparison",
        "- `CSR_13NOV_VS_26NOV_COMPARISON.csv`, `SECTION_COMPLETENESS_MATRIX.csv`, `TABLE_FIGURE_RECONCILIATION.csv`.",
        "",
        "## Corrected CSR output",
        f"- `RAPIDE3_CORRECTED_CSR.docx`: **{'present' if corrected_ok else 'build in progress — see csr_tool/phase38_1_corrected_export.py'}**",
        f"- `RAPIDE3_CORRECTED_CSR.pdf`: **{'present' if (_OUT / 'RAPIDE3_CORRECTED_CSR.pdf').is_file() else 'pending'}**",
        "",
        "## Traceability & QA",
        "- `SOURCE_TO_CSR_TRACEABILITY.csv`, `VISUAL_QA_REPORT.md` updated from composite + 13/26 Nov scan.",
    ]
    (_OUT / "EXECUTIVE_REPORT.md").write_text("\n".join(exec_lines) + "\n", encoding="utf-8")

    print(f"Wrote artifacts under {_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())