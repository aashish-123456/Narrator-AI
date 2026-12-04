"""Renders csr_rulebook.json as a reviewable Excel matrix (one row per CSR section)."""
import json
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
rb = json.load(open("csr_rulebook.json"))
wb = Workbook(); ws = wb.active; ws.title = "Section Map"
hdr = ["CSR §", "Template heading", "ICH E3", "Content class", "What the section must contain", "PROTOCOL — locate by heading (regex alternatives) → extract",
       "SAP — locate by heading → extract", "TLF categories (auto-classified)", "Study conduct records (CTMS/eTMF)", "Template boilerplate", "Prohibited sources",
       "Template tables / fields and how to fill", "Output rules", "Fallback when source missing", "QC checks"]
ws.append(hdr)
def pulls(s, doc):
    out = []
    for p in s["sources"]:
        if p["doc"] != doc: continue
        h = " | ".join(p.get("headings", [])) or "(whole doc)"
        x = f"[P{p['priority']}] {h} → {p['extract']}"
        if p.get("exclude_headings"): x += f" (exclude: {', '.join(p['exclude_headings'])})"
        if p.get("keywords"): x += f"; rank by: {', '.join(p['keywords'])}"
        if p.get("max_words"): x += f"; ≤{p['max_words']} words"
        if p.get("note"): x += f"; {p['note']}"
        out.append(x)
    return "\n".join(out)
fills = {"ADMIN": "E8EEF7", "BOILERPLATE": "EFEFEF", "METHODS": "E6F2E6", "RESULTS": "FDEBD3", "SYNTHESIS": "F3E5F5", "CONDUCT": "FFF6CC", "INDEX": "F2F2F2"}
for s in rb["sections"]:
    objs = "\n".join(f"{o.get('object') or o.get('field')}: {o.get('fill') or o.get('from')}" for o in s["template_objects"])
    outp = "; ".join(f"{k}: {v if not isinstance(v, list) else ' / '.join(v)}" for k, v in s["output"].items())
    ws.append([s["id"], s["template_heading"], s["ich_e3"] or "", s["content_class"], s["purpose"], pulls(s, "PROTOCOL"), pulls(s, "SAP"),
               ", ".join(s["tlf_categories"]), pulls(s, "CONDUCT"), pulls(s, "TEMPLATE"), ", ".join(s["prohibited_sources"]), objs, outp, s["fallback"] or "", "\n".join(s["qc"])])
thin = Side(style="thin", color="BFBFBF")
widths = [8, 30, 8, 12, 45, 55, 45, 28, 30, 25, 14, 50, 40, 40, 35]
for i, w in enumerate(widths): ws.column_dimensions[chr(65 + i)].width = w
for r in ws.iter_rows():
    for c in r:
        c.font = Font(name="Arial", size=9, bold=(c.row == 1), color="FFFFFF" if c.row == 1 else "000000")
        c.alignment = Alignment(wrap_text=True, vertical="top"); c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
        if c.row == 1: c.fill = PatternFill("solid", fgColor="1F3864")
        elif c.column == 4: c.fill = PatternFill("solid", fgColor=fills.get(c.value, "FFFFFF"))
ws.freeze_panes = "C2"; ws.auto_filter.ref = ws.dimensions
# TLF taxonomy
t = wb.create_sheet("TLF Taxonomy"); t.append(["Category", "Title patterns (regex, case-insensitive)", "Feeds CSR sections", "ICH E3 §14/16", "Expected content / note"])
for c in rb["tlf_taxonomy"]:
    t.append([c["category"], "\n".join(c["title_patterns"]), ", ".join(c["csr_targets"]), c.get("ich_e3_14", ""), c.get("expected_content") or c.get("note") or c.get("rank") or ""])
# global rules
g = wb.create_sheet("Global Rules"); g.append(["ID", "Rule", "Specification", "Fixes (observed in current draft)"])
for r in rb["global_rules"]: g.append([r["id"], r["name"], r["rule"], r.get("fixes", "")])
p = wb.create_sheet("LLM Prompts"); p.append(["Prompt ID", "Prompt template"])
for k, v in rb["prompts"].items(): p.append([k, v])
for sh, ws_ in [(t, [26, 60, 30, 12, 50]), (g, [6, 26, 100, 50]), (p, [22, 120])]:
    for i, w in enumerate(ws_): sh.column_dimensions[chr(65 + i)].width = w
    for r in sh.iter_rows():
        for c in r:
            c.font = Font(name="Arial", size=9, bold=(c.row == 1), color="FFFFFF" if c.row == 1 else "000000")
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if c.row == 1: c.fill = PatternFill("solid", fgColor="1F3864")
    sh.freeze_panes = "A2"
wb.save("CSR_Section_Source_Matrix.xlsx"); print("ok", ws.max_row - 1)
