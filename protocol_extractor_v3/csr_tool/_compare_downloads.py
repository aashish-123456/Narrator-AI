"""Compare the Downloads sample CSR with the zip sample and the rerun."""
from pathlib import Path
import docx

paths = {
    "downloads": Path(r"C:\Users\aashish\Downloads\MED1-202201_CSR_draft.docx"),
    "zip": Path(__file__).resolve().parent / "studies" / "MED1-202201" / "output" / "MED1-202201_CSR_draft.docx",
    "rerun": Path(__file__).resolve().parent / "studies" / "MED1-202201" / "rerun" / "MED1-202201_CSR.docx",
}
docs = {k: docx.Document(str(p)) for k, p in paths.items()}
for k, d in docs.items():
    texts = [p.text.strip() for p in d.paragraphs if p.text.strip()]
    print(k, "paras", len(d.paragraphs), "nonempty", len(texts), "tables", len(d.tables), "styles", len(d.styles))
    print("  first:", texts[0][:180] if texts else "(empty)")
    print("  last:", texts[-1][:180] if texts else "")

dz = [p.text for p in docs["downloads"].paragraphs]
zz = [p.text for p in docs["zip"].paragraphs]
print("downloads vs zip para lens", len(dz), len(zz))
# show first 8 nonempty downloads
print("--- downloads headings ---")
n = 0
for p in docs["downloads"].paragraphs:
    style = p.style.name if p.style else ""
    if "heading" in style.lower() and p.text.strip():
        print(style, p.text.strip()[:120])
        n += 1
print("heading count", n)
