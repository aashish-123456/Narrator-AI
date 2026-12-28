"""Format adapters for Phase 20. They do not call Gemma, a hosted model, or the evidence registry.

Native PDF text is read with PyMuPDF. Image-only pages are reported for review.
OCR runs only when a local tesseract binary is already installed. A missing engine
does not turn the page into empty clinical evidence.
"""
from __future__ import annotations

import hashlib
import os
import io
import shutil
import zipfile
from xml.etree import ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}


def file_hash(payload: bytes) -> str:
    return hashlib.sha256(payload or b"").hexdigest()


def _item(**fields) -> dict:
    item = {
        "evidence_id": fields.get("evidence_id") or "",
        "package_id": fields.get("package_id") or "",
        "document_id": fields.get("document_id") or "",
        "filename": fields.get("filename") or "",
        "file_hash": fields.get("file_hash") or "",
        "source_format": fields.get("source_format") or "",
        "study_id": None,
        "protocol_id": None,
        "page_number": fields.get("page_number"),
        "cell_range": fields.get("cell_range"),
        "bbox": fields.get("bbox"),
        "original_heading": fields.get("original_heading"),
        "section_path": fields.get("section_path") or [],
        "content_order": fields.get("content_order"),
        "source_type": fields.get("source_type") or "OTHER",
        "content_type": fields.get("content_type") or "PARAGRAPH",
        "text": fields.get("text"),
        "structured_content": fields.get("structured_content"),
        "extraction_method": fields.get("extraction_method") or "",
        "extraction_confidence": fields.get("extraction_confidence"),
        "warnings": list(fields.get("warnings") or []),
        "identity_status": "UNASSESSED",
        "review_required": bool(fields.get("review_required")),
    }
    return item


def _result(payload: bytes, filename: str, source_format: str, status: str, **extra) -> dict:
    result = {
        "status": status,
        "source_format": source_format,
        "filename": filename,
        "file_hash": file_hash(payload),
        "password_accepted": False,
        "warnings": list(extra.pop("warnings", [])),
        "unsupported": list(extra.pop("unsupported", [])),
        "evidence": list(extra.pop("evidence", [])),
        "pages": list(extra.pop("pages", [])),
        "ingestion_path": "csr_phase20_ingestion",
        "model_invoked": False,
    }
    result.update(extra)
    return result


def ocr_engine_status() -> dict:
    binary = shutil.which("tesseract")
    return {"available": bool(binary), "binary": binary or None, "engine": "tesseract" if binary else None}


def read_image_page(*, page_number: int, image_count: int, file_hash_value: str, filename: str) -> dict:
    """Report an image-only page. Do not invent text when OCR is unavailable."""
    engine = ocr_engine_status()
    if not engine["available"]:
        return _item(
            evidence_id=f"OCR-{page_number}",
            filename=filename,
            file_hash=file_hash_value,
            source_format="pdf",
            page_number=page_number,
            content_type="PAGE",
            text=None,
            extraction_method="ocr-not-run",
            extraction_confidence=None,
            warnings=["OCR_ENGINE_UNAVAILABLE", "IMAGE_ONLY_PAGE_NOT_EMPTY_EVIDENCE"],
            review_required=True,
            content_order=page_number,
        )
    return _item(
        evidence_id=f"OCR-{page_number}",
        filename=filename,
        file_hash=file_hash_value,
        source_format="pdf",
        page_number=page_number,
        content_type="PAGE",
        text=None,
        extraction_method="ocr-available-not-invoked-on-unreadable-region",
        extraction_confidence=None,
        warnings=["IMAGE_ONLY_PAGE_REQUIRES_REVIEW", f"images={image_count}"],
        review_required=True,
        content_order=page_number,
    )


def ingest_pdf(payload: bytes, filename: str, *, password: str = "", package_id: str = "", source_type: str = "OTHER") -> dict:
    digest = file_hash(payload)
    try:
        import fitz
        document = fitz.open(stream=payload, filetype="pdf")
    except Exception as exc:
        return _result(payload, filename, "pdf", "INCOMPLETE", warnings=["DOCUMENT_OPEN_FAILED"], unsupported=[type(exc).__name__])
    try:
        password_accepted = False
        if document.needs_pass:
            if not password or not document.authenticate(password):
                status = "PASSWORD_REQUIRED" if not password else "PASSWORD_REJECTED"
                return _result(payload, filename, "pdf", status, warnings=[status])
            password_accepted = True
        evidence = []
        pages = []
        order = 0
        for index, page in enumerate(document):
            number = index + 1
            text = page.get_text("text") or ""
            images = page.get_images(full=True) or []
            kind = "TEXT" if text.strip() else ("IMAGE_ONLY" if images else "EMPTY")
            if text.strip() and images:
                kind = "MIXED"
            pages.append({"page": number, "kind": kind, "text_characters": len(text.strip()), "image_count": len(images)})
            if kind == "IMAGE_ONLY":
                evidence.append(read_image_page(page_number=number, image_count=len(images), file_hash_value=digest, filename=filename))
                continue
            blocks = []
            try:
                raw = page.get_text("dict") or {}
                for block in raw.get("blocks") or []:
                    if block.get("type") != 0:
                        continue
                    lines = []
                    for line in block.get("lines") or []:
                        lines.append("".join(span.get("text") or "" for span in line.get("spans") or []))
                    block_text = "\n".join(line for line in lines if line.strip())
                    if block_text.strip():
                        blocks.append({"text": block_text, "bbox": [round(v, 2) for v in block.get("bbox") or []]})
            except Exception:
                blocks = [{"text": text, "bbox": None}] if text.strip() else []
            for block in blocks:
                order += 1
                kind = _pdf_block_kind(block["text"])
                evidence.append(_item(
                    evidence_id=f"PDF-{number}-{order}",
                    package_id=package_id,
                    filename=filename,
                    file_hash=digest,
                    source_format="pdf",
                    source_type=source_type,
                    page_number=number,
                    bbox=block["bbox"],
                    text=block["text"],
                    content_type=kind,
                    extraction_method="pymupdf-text",
                    extraction_confidence=1.0,
                    content_order=order,
                    warnings=["FOOTNOTES_NOT_REVIEWED"] if kind == "FOOTNOTE" else [],
                    review_required=kind == "FOOTNOTE",
                ))
            try:
                found = page.find_tables().tables or []
            except Exception:
                found = []
            for table_index, table in enumerate(found, start=1):
                extracted = table.extract() or []
                if not extracted:
                    continue
                order += 1
                headers = [cell if cell is not None else None for cell in extracted[0]]
                rows = [[cell if cell is not None else None for cell in row] for row in extracted[1:]]
                evidence.append(_item(
                    evidence_id=f"PDF-TABLE-{number}-{table_index}",
                    package_id=package_id,
                    filename=filename,
                    file_hash=digest,
                    source_format="pdf",
                    source_type=source_type,
                    page_number=number,
                    bbox=[round(v, 2) for v in table.bbox],
                    text=None,
                    content_type="TABLE",
                    structured_content={"table": {"headers": headers, "rows": rows}},
                    extraction_method="pymupdf-find-tables",
                    extraction_confidence=1.0,
                    content_order=order,
                    warnings=[] if all(cell is not None for row in rows for cell in row) else ["INCOMPLETE_TABLE_CELL"],
                    review_required=any(cell is None for row in rows for cell in row),
                ))
        status = "EXTRACTED" if any(item["text"] or item["structured_content"] for item in evidence) else "INCOMPLETE"
        if any("OCR_ENGINE_UNAVAILABLE" in item["warnings"] or "IMAGE_ONLY_PAGE_NOT_EMPTY_EVIDENCE" in item["warnings"] for item in evidence):
            status = "REVIEW_REQUIRED"
        return _result(payload, filename, "pdf", status, evidence=evidence, pages=pages, password_accepted=password_accepted)
    finally:
        document.close()


def ingest_docx(payload: bytes, filename: str, *, package_id: str = "", source_type: str = "OTHER") -> dict:
    digest = file_hash(payload)
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
        # M3 zip-bomb guard: refuse a document.xml that inflates beyond the cap (default 200 MB)
        _cap = int(os.environ.get("CSR_DOCX_XML_MAX_BYTES", str(200 * 1024 * 1024)))
        _info = archive.getinfo("word/document.xml")
        if _info.file_size > _cap:
            raise ValueError(f"word/document.xml inflates to {_info.file_size} bytes (cap {_cap})")
        with archive.open(_info) as _fh:
            xml = _fh.read(_cap + 1)
        if len(xml) > _cap:
            raise ValueError("word/document.xml exceeds the size cap")
    except Exception as exc:
        return _result(payload, filename, "docx", "UNSUPPORTED", warnings=["DOCX_OPEN_FAILED"], unsupported=[type(exc).__name__])
    root = ET.fromstring(xml)
    body = root.find("w:body", NS)
    evidence = []
    order = 0
    section_path = []
    for child in list(body or []):
        tag = child.tag
        if tag == f"{{{W}}}p":
            style = child.find("w:pPr/w:pStyle", NS)
            style_name = style.get(f"{{{W}}}val") if style is not None else ""
            text = "".join(node.text or "" for node in child.findall(".//w:t", NS))
            if not text.strip():
                continue
            order += 1
            heading = style_name.lower().startswith("heading")
            if heading:
                section_path = section_path[: _heading_depth(style_name)] + [text]
            evidence.append(_item(
                evidence_id=f"DOCX-{order}",
                package_id=package_id,
                filename=filename,
                file_hash=digest,
                source_format="docx",
                source_type=source_type,
                original_heading=text if heading else None,
                section_path=list(section_path),
                text=text,
                content_type="HEADING" if heading else "PARAGRAPH",
                extraction_method="ooxml-paragraph",
                extraction_confidence=1.0,
                content_order=order,
            ))
        elif tag == f"{{{W}}}tbl":
            grid = []
            for row in child.findall("w:tr", NS):
                grid.append(["".join(node.text or "" for node in cell.findall(".//w:t", NS)) for cell in row.findall("w:tc", NS)])
            if not grid:
                continue
            order += 1
            evidence.append(_item(
                evidence_id=f"DOCX-TABLE-{order}",
                package_id=package_id,
                filename=filename,
                file_hash=digest,
                source_format="docx",
                source_type=source_type,
                section_path=list(section_path),
                text=None,
                content_type="TABLE",
                structured_content={"table": {"headers": grid[0], "rows": grid[1:]}},
                extraction_method="ooxml-table",
                extraction_confidence=1.0,
                content_order=order,
            ))
    return _result(payload, filename, "docx", "EXTRACTED" if evidence else "INCOMPLETE", evidence=evidence)


def _heading_depth(style_name: str) -> int:
    digits = "".join(ch for ch in style_name if ch.isdigit())
    return max(int(digits) - 1, 0) if digits else 0


def ingest_xlsx(payload: bytes, filename: str, *, package_id: str = "", source_type: str = "TLF") -> dict:
    digest = file_hash(payload)
    try:
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(payload), data_only=False)
        cached = openpyxl.load_workbook(io.BytesIO(payload), data_only=True)
    except Exception as exc:
        return _result(payload, filename, "xlsx", "UNSUPPORTED", warnings=["XLSX_OPEN_FAILED"], unsupported=[type(exc).__name__])
    evidence = []
    warnings = []
    for sheet, cached_sheet in zip(book.worksheets, cached.worksheets):
        rows = []
        formula_cells = []
        for row in sheet.iter_rows():
            values = []
            for cell in row:
                value = cell.value
                if isinstance(value, str) and value.startswith("="):
                    displayed = cached_sheet[cell.coordinate].value
                    formula_cells.append({
                        "cell": cell.coordinate,
                        "formula": value,
                        "cached_value": displayed,
                    })
                    if displayed is None:
                        warnings.append(f"FORMULA_NOT_CACHED:{sheet.title}!{cell.coordinate}")
                        values.append({"formula": value, "value": None})
                    else:
                        values.append({"formula": value, "cached_value": displayed})
                else:
                    values.append(value)
            if any(cell is not None for cell in values):
                rows.append(values)
        merges = [str(item) for item in sheet.merged_cells.ranges]
        evidence.append(_item(
            evidence_id=f"XLSX-{sheet.title}",
            package_id=package_id,
            filename=filename,
            file_hash=digest,
            source_format="xlsx",
            source_type=source_type,
            cell_range=sheet.dimensions,
            text=None,
            content_type="TABLE",
            structured_content={
                "worksheet": sheet.title,
                "rows": rows,
                "merged_cells": merges,
                "formulas": formula_cells,
            },
            extraction_method="openpyxl",
            extraction_confidence=1.0,
            warnings=[item for item in warnings if sheet.title in item],
            review_required=any(sheet.title in item for item in warnings),
            content_order=len(evidence) + 1,
        ))
    return _result(payload, filename, "xlsx", "EXTRACTED" if evidence else "INCOMPLETE", evidence=evidence, warnings=warnings)


def _pdf_block_kind(text: str) -> str:
    stripped = (text or "").strip()
    if stripped.lower().startswith("footnote"):
        return "FOOTNOTE"
    if stripped.lower().startswith("figure "):
        return "CAPTION"
    if stripped.lower().startswith("table "):
        return "CAPTION"
    return "PARAGRAPH"


def ingest(payload: bytes, filename: str, **kwargs) -> dict:
    suffix = filename.lower().rsplit(".", 1)[-1]
    password = kwargs.pop("password", "")
    if suffix == "pdf":
        return ingest_pdf(payload, filename, password=password, **kwargs)
    if suffix == "docx":
        return ingest_docx(payload, filename, **kwargs)
    if suffix == "xlsx":
        return ingest_xlsx(payload, filename, **kwargs)
    return _result(payload, filename, suffix, "UNSUPPORTED", unsupported=[suffix])
