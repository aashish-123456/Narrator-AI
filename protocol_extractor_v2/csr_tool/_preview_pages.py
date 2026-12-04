"""Render a few CSR PDF pages so layout can be checked against the sample."""
from pathlib import Path
import fitz

pdf = Path(__file__).resolve().parent / "studies" / "MED1-202201" / "rerun" / "MED1-202201_CSR.pdf"
out = Path(__file__).resolve().parent / "_preview"
out.mkdir(exist_ok=True)
doc = fitz.open(pdf)
print("pages", doc.page_count)
# pick cover, synopsis, a table-heavy page, section 14
wanted = [0, 1, 2, 8, 20, 30, 40, doc.page_count - 1]
for i in wanted:
    page = doc[i]
    pix = page.get_pixmap(matrix=fitz.Matrix(1.3, 1.3))
    dest = out / f"page_{i+1:02d}.png"
    pix.save(dest)
    print(i + 1, dest.name, page.rect)
