import fitz
from pathlib import Path

protocol = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
tables = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
doc = fitz.open(protocol)
page3 = doc[2].get_text("text") or ""
print("PAGE3_CHARS", len(page3.strip()))
print("PAGE3_IMAGES", len(doc[2].get_images()))
print("--- PAGE1 ---")
print((doc[0].get_text("text") or "")[:900])
print("--- PAGE52 ---")
print((doc[51].get_text("text") or "")[:700])
doc.close()
td = fitz.open(tables)
print("--- TABLES PAGE1 ---")
print((td[0].get_text("text") or "")[:900])
td.close()
