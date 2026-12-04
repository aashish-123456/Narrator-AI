"""Read heading text from the regulatory CSR template. Does not modify the file."""
from __future__ import annotations

import json
import sys

sys.path.insert(0, r"c:\Users\aashish\Downloads\AI-Tool-Stack\protocol_extractor_v2")
import csr_export
csr_export._ensure_pywin32()
import pythoncom
import win32com.client as win32

TEMPLATE = r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc"
OUT = r"c:\Users\aashish\Downloads\AI-Tool-Stack\protocol_extractor_v2\template_headings.json"


def main() -> int:
    pythoncom.CoInitialize()
    word = win32.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    doc = word.Documents.Open(TEMPLATE, ReadOnly=True)
    rows = []
    try:
        for p in doc.Paragraphs:
            try:
                style = str(p.Range.Style.NameLocal)
            except Exception:
                continue
            if not style.startswith("Heading"):
                continue
            text = p.Range.Text.replace("\r", "").replace("\x07", "").strip()
            if text:
                rows.append({"style": style, "text": text})
    finally:
        doc.Close(False)
        word.Quit()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1)
    print(f"headings {len(rows)} -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
