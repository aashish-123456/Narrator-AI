"""Compare the toolkit sample CSR with the rerun."""
import json
from pathlib import Path
import docx

root = Path(__file__).resolve().parent / "studies" / "MED1-202201"
sample = docx.Document(str(root / "output" / "MED1-202201_CSR_draft.docx"))
rerun = docx.Document(str(root / "rerun" / "MED1-202201_CSR.docx"))


def paras(doc):
    return [p.text.strip() for p in doc.paragraphs]


def headings(doc):
    out = []
    for p in doc.paragraphs:
        style = p.style.name if p.style is not None else ""
        if style.lower().startswith("heading") or (p.text.strip() and style.lower().startswith("heading")):
            out.append(f"{style}|{p.text.strip()}")
    return out


sp, rp = paras(sample), paras(rerun)
print("sample paras", len(sp), "tables", len(sample.tables))
print("rerun paras", len(rp), "tables", len(rerun.tables))
print("--- headings sample", len(headings(sample)))
for h in headings(sample):
    print("S", h)
print("--- headings only in rerun / missing")
sh, rh = headings(sample), headings(rerun)
ss, rs = set(sh), set(rh)
for h in sh:
    if h not in rs:
        print("MISSING", h)
for h in rh:
    if h not in ss:
        print("EXTRA", h)

# paragraph text diff, ignoring blank
sb = [x for x in sp if x]
rb = [x for x in rp if x]
print("nonempty sample", len(sb), "rerun", len(rb))
# first divergence
n = min(len(sb), len(rb))
diffs = 0
for i in range(n):
    if sb[i] != rb[i]:
        diffs += 1
        if diffs <= 25:
            print(f"\nDIFF {i}")
            print("S:", sb[i][:300].replace("\n", " "))
            print("R:", rb[i][:300].replace("\n", " "))
print("total differing aligned paras", diffs, "len delta", len(rb) - len(sb))
