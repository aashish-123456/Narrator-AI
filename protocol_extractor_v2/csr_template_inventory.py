"""Read the CSR Word template heading hierarchy. The template is opened read-only."""
from __future__ import annotations

import re

_HEADING_LEVEL = re.compile(r"Heading\s+(\d+)", re.I)
_NUMBER = re.compile(r"^\d+(?:\.\d+)*$")


def read_template_inventory(template_path: str) -> list[dict]:
    """Return one record per Heading-styled paragraph, in document order.

    List numbers come from Word. The template file is not saved.
    """
    import csr_export
    csr_export._ensure_pywin32()
    import pythoncom
    import win32com.client as win32

    pythoncom.CoInitialize()
    word = win32.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    document = word.Documents.Open(template_path, ReadOnly=True)
    rows = []
    try:
        stack: list[tuple[int, str, str]] = []
        for paragraph in document.Paragraphs:
            try:
                style = str(paragraph.Range.Style.NameLocal)
            except Exception:
                continue
            match = _HEADING_LEVEL.search(style)
            if match is None:
                continue
            text = paragraph.Range.Text.replace("\r", "").replace("\x07", "").strip()
            if not text:
                continue
            level = int(match.group(1))
            number = _list_number(paragraph)
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent_number = stack[-1][1] if stack else ""
            parent_id = stack[-1][2] if stack else ""
            section_id = number or f"H{len(rows) + 1:03d}"
            if any(row["section_id"] == section_id for row in rows):
                section_id = f"{section_id}-{len(rows) + 1}"
            row = {
                "section_id": section_id,
                "heading_number": number,
                "heading_text": text,
                "style": style,
                "level": level,
                "parent_number": parent_number,
                "parent_section_id": parent_id,
                "order": len(rows) + 1,
                "number_source": "word_list" if number else "unnumbered",
            }
            rows.append(row)
            stack.append((level, number, section_id))
    finally:
        document.Close(False)
        word.Quit()
    return rows


def _list_number(paragraph) -> str:
    try:
        raw = str(paragraph.Range.ListFormat.ListString or "").strip()
    except Exception:
        return ""
    token = raw.split()[0].rstrip(".") if raw else ""
    return token if _NUMBER.match(token) else ""
