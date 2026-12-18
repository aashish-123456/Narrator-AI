"""Compare table text and run formatting between sample and rerun."""
from pathlib import Path
import docx

root = Path(__file__).resolve().parent / "studies" / "MED1-202201"
sample = docx.Document(str(root / "output" / "MED1-202201_CSR_draft.docx"))
rerun = docx.Document(str(root / "rerun" / "MED1-202201_CSR.docx"))


def table_text(doc):
    out = []
    for ti, table in enumerate(doc.tables):
        rows = []
        for row in table.rows:
            rows.append(" | ".join(cell.text.replace("\n", " ") for cell in row.cells))
        out.append("\n".join(rows))
    return out


st, rt = table_text(sample), table_text(rerun)
print("tables", len(st), len(rt))
tdiffs = 0
for i, (a, b) in enumerate(zip(st, rt)):
    if a != b:
        tdiffs += 1
        print(f"\nTABLE DIFF {i} sample_chars={len(a)} rerun_chars={len(b)}")
        print("S:", a[:400])
        print("R:", b[:400])
print("table diffs", tdiffs)

# formatting: style + bold signature of each paragraph
def sig(doc):
    rows = []
    for p in doc.paragraphs:
        style = p.style.name if p.style else ""
        bold = tuple(bool(r.bold) for r in p.runs)
        rows.append((style, p.text, bold))
    return rows

ss, rs = sig(sample), sig(rerun)
fd = 0
for i, (a, b) in enumerate(zip(ss, rs)):
    if a != b:
        fd += 1
        if fd <= 15:
            print(f"FMT {i}\n S {a[0]} bold={a[2][:8]} {a[1][:80]!r}\n R {b[0]} bold={b[2][:8]} {b[1][:80]!r}")
print("format diffs", fd, "para count", len(ss), len(rs))
