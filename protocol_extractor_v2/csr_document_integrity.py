"""Downstream document filters for template placeholders and diagnostic leakage.

These functions do not change the original Word template, do not set
accepted_for_population, and do not authorize the CSR.
"""
from __future__ import annotations

import os
import tempfile

import csr_content_quality as quality
import csr_export
import csr_heading_match as heading_match

VERSION = "CSR_DOCUMENT_INTEGRITY_V1"


def sanitize_diagnostics(docx_path: str, *, pdf_path: str = "") -> dict:
    """Remove internal processing sentences from the rendered CSR. Keep them in the audit."""
    csr_export._ensure_pywin32()
    import pythoncom
    import win32com.client as win32

    pythoncom.CoInitialize()
    word = win32.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    document = word.Documents.Open(os.path.abspath(docx_path), ReadOnly=False)
    removed = []
    try:
        for index in range(int(document.Paragraphs.Count), 0, -1):
            paragraph = document.Paragraphs(index)
            text = str(paragraph.Range.Text or "").replace("\r", "").replace("\x07", "").strip()
            if not quality.is_diagnostic_sentence(text):
                continue
            paragraph.Range.Delete()
            removed.append(text)
        document.Save()
        if pdf_path:
            document.SaveAs2(os.path.abspath(pdf_path), FileFormat=csr_export._WD_PDF)
    finally:
        document.Close(False)
        word.Quit()
    return {"removed": removed, "accepted_for_population": False}


def insert_placeholder_notices(docx_path: str, *, pdf_path: str = "") -> dict:
    """Flag Table IV/V as unresolved template placeholders without changing the template."""
    csr_export._ensure_pywin32()
    import pythoncom
    import win32com.client as win32

    pythoncom.CoInitialize()
    word = win32.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    document = word.Documents.Open(os.path.abspath(docx_path), ReadOnly=False)
    inserted, skipped = [], []
    notices = (
        ("DISPOSITION OF PATIENTS", "10.1", "IV"),
        ("PROTOCOL DEVIATIONS", "10.2", "V"),
    )
    try:
        existing = str(document.Content.Text)
        index = csr_export._heading_index(document)
        ordered = []
        for title, number, table_id in notices:
            marker = f"CSR-PLACEHOLDER:{number}"
            if marker in existing:
                skipped.append(number)
                continue
            target = heading_match.compact_heading(title)
            match = next((entry for entry in index if heading_match.compact_heading(entry.get("text") or "") == target), None)
            if match is None:
                skipped.append(number)
                continue
            ordered.append((match, number, table_id, marker))
        for match, number, table_id, marker in reversed(ordered):
            body = csr_export._wrap(
                f"<p>{csr_export._esc(marker)} {csr_export._esc(quality.PLACEHOLDER_NOTICE.format(table=table_id))}</p>"
            )
            handle = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
            handle.write(body)
            handle.close()
            try:
                csr_export._insert_after(document, match["para"], handle.name)
            finally:
                os.unlink(handle.name)
            inserted.append(number)
        document.Save()
        if pdf_path:
            document.SaveAs2(os.path.abspath(pdf_path), FileFormat=csr_export._WD_PDF)
    finally:
        document.Close(False)
        word.Quit()
    return {"inserted": inserted, "skipped": skipped, "accepted_for_population": False}
