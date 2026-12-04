import fitz
from pathlib import Path

pdf = Path(__file__).resolve().parent / "synthetic_csr" / "SYN-P3610_b.pdf"
document = fitz.open(pdf)
text = "\n".join(page.get_text("text") for page in document)
print("pages", document.page_count)
document.close()
for token in ("Efficacy Results", "Table 14.1", "1/10 (10.0%)", "Study Objectives", "Extent of Exposure", "Safety Conclusions", "not stated", "REVIEW", "no adverse", "zero"):
    print(token, text.lower().find(token.lower()) if token != "1/10 (10.0%)" else text.find(token))
lower = text.lower()
for label, token, occurrence in (
    ("objectives-body", "study objectives", 1),
    ("exposure-body", "extent of exposure", 1),
    ("safety-body", "safety conclusion", 1),
    ("table-second", "1/10 (10.0%)", 1),
):
    start = -1
    for _ in range(occurrence + 1):
        start = lower.find(token, start + 1)
    print("---", label, start, "---")
    print(text[start:start + 500] if start >= 0 else "absent")
