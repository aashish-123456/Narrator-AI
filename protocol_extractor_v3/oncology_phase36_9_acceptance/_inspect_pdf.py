import fitz
from pathlib import Path

pdf = Path(__file__).resolve().parent / "synthetic_csr" / "SYN-P369-8801_supported_draft.pdf"
doc = fitz.open(pdf)
text = "\n".join(page.get_text("text") for page in doc)
print("pages", doc.page_count)
print("chars", len(text))
for token in ("SYN-P369-8801", "A-101-WART-303", "ELCA-1016", "SYNTHETIC", "Draft", "1/10"):
    print(token, text.find(token))
doc.close()
