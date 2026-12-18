"""Export the rulebook CSR to PDF and record a short content check. Does not touch the template."""
import json
from pathlib import Path
import docx
import win32com.client

root = Path(__file__).resolve().parent / "studies" / "MED1-202201" / "rerun"
src = root / "MED1-202201_CSR.docx"
pdf = root / "MED1-202201_CSR.pdf"
document = docx.Document(str(src))
text = "\n".join(p.text for p in document.paragraphs)
for table in document.tables:
    for row in table.rows:
        for cell in row.cells:
            text += "\n" + cell.text
qc = json.loads((root / "qc.json").read_text(encoding="utf-8"))
kinds = {}
for finding in qc["findings"]:
    detail = finding["detail"]
    key = detail.split("—", 1)[0].strip("[] ") if detail.startswith("[") else finding["check"]
    kinds[key] = kinds.get(key, 0) + 1
report = {
    "paragraphs": len(document.paragraphs),
    "tables": len(document.tables),
    "med1_mentions": text.count("MED1-202201"),
    "data_required": text.count("[DATA REQUIRED"),
    "no_source_phrase": text.count("No directly matching source evidence"),
    "draft_label": "Draft" in text,
    "qc": qc["summary"],
    "gap_kinds": kinds,
}
(root / "content_check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
word = win32com.client.Dispatch("Word.Application")
word.Visible = False
word.DisplayAlerts = 0
opened = word.Documents.Open(str(src), ReadOnly=True)
opened.SaveAs2(str(pdf), FileFormat=17)
opened.Close(False)
word.Quit()
print(json.dumps(report))
print(pdf)
