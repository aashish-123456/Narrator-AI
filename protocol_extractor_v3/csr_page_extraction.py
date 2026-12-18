"""Page-level OCR overlay.

This store sits beside the extraction library. It does not write the library,
does not replace native text, and does not mark a whole protocol complete
because one page has a transcript.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

NATIVE = "NATIVE_EXTRACTION_COMPLETE"
OCR_COMPLETE = "OCR_COMPLETE"
OCR_REVIEW = "OCR_REQUIRES_MANUAL_VERIFICATION"
NOT_PROCESSED = "PAGE_NOT_PROCESSED"
FAILED = "EXTRACTION_FAILED"
PARTIAL = "PARTIALLY_EXTRACTED"
FULL = "FULLY_EXTRACTED_AND_VALIDATED"


def uncertainty(transcript: str) -> list[str]:
    """Flag illegible lines. The transcript itself is not corrected."""
    flagged = []
    for line in (transcript or "").splitlines():
        text = line.strip()
        if text and ("?" in text or "lalso" in text.lower()):
            flagged.append(text)
    if flagged:
        flagged.append(
            "Partly illegible text remains unverified. No characters were guessed or replaced."
        )
    return flagged


def record_ocr_page(*, source_sha256: str, document_id: str, page_number: int, transcript: str,
                    engine: str, engine_version: str, method: str, native_chars: int,
                    failed: bool = False, error: str = "") -> dict:
    warnings = [] if failed else uncertainty(transcript)
    if failed:
        status = FAILED
    elif warnings:
        status = OCR_REVIEW
    else:
        status = OCR_COMPLETE
    return {
        "source_document_id": document_id,
        "source_sha256": source_sha256,
        "page_number": int(page_number),
        "ocr_engine": engine,
        "ocr_version": engine_version,
        "ocr_method": method,
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "transcript": "" if failed else transcript,
        "transcript_sha256": hashlib.sha256((transcript or "").encode("utf-8")).hexdigest(),
        "text_length": 0 if failed else len(transcript or ""),
        "native_chars": native_chars,
        "native_text_replaced": False,
        "warnings": warnings if not failed else [error or "OCR process failed. No transcript was invented."],
        "status": status,
        "error": error,
        "accepted_for_population": False,
    }


def page_outcome(page: dict, ocr_by_number: dict) -> str:
    number = int(page["page_number"])
    ocr = ocr_by_number.get(number)
    if ocr and ocr.get("status") == FAILED:
        return FAILED
    if int(page.get("text_regions") or 0) > 0 and page.get("kind") != "scanned":
        return NATIVE
    if ocr:
        return ocr.get("status") or OCR_REVIEW
    return NOT_PROCESSED


def coverage(pages: list[dict]) -> dict:
    """Validated text pages over the page count.

    An OCR page that still needs verification is recorded in processed_pages
    and left out of the validated numerator. One finished page cannot make the
    document 100 percent, and a recorded transcript cannot leave the recorded
    count at zero.
    """
    total = len(pages)
    validated = [page for page in pages if page["outcome"] in {NATIVE, OCR_COMPLETE}]
    recorded = [page for page in pages if page["outcome"] != NOT_PROCESSED]
    return {
        "definition": (
            "validated text-page outcomes divided by page count. "
            "OCR requiring manual verification is recorded and is not counted as validated. "
            "The library CoverageValidator value is reported separately and is not overwritten."
        ),
        "page_count": total,
        "validated_pages": len(validated),
        "recorded_pages": len(recorded),
        "coverage_pct": round(100.0 * len(validated) / total, 2) if total else 0.0,
        "recorded_transcript_pct": round(100.0 * len(recorded) / total, 2) if total else 0.0,
    }


def document_state(pages: list[dict], *, library_status: str, pending_regions: int) -> str:
    if not pages:
        return PARTIAL
    outcomes = {page["outcome"] for page in pages}
    complete = outcomes <= {NATIVE, OCR_COMPLETE} and pending_regions == 0 and library_status == "complete"
    if complete:
        return FULL
    return PARTIAL


def read_library(db_path: Path, filename: str) -> dict:
    connection = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        document = connection.execute(
            "select id, status, coverage_pct, page_count, file_hash from documents where filename=?",
            (filename,),
        ).fetchone()
        if document is None:
            raise KeyError(filename)
        pages = connection.execute(
            """
            select p.page_number, p.kind, p.coverage_pct, p.status,
                   sum(case when r.extracting_agent='TextExtractor' and r.status='extracted' then 1 else 0 end),
                   sum(case when r.status='pending' then 1 else 0 end)
            from pages p
            left join regions r on r.page_id = p.id
            where p.document_id = ?
            group by p.id
            order by p.page_number
            """,
            (document[0],),
        ).fetchall()
    finally:
        connection.close()
    return {
        "document_id": document[0],
        "filename": filename,
        "library_status": document[1],
        "pipeline_coverage_pct": document[2],
        "page_count": document[3],
        "file_hash": document[4],
        "pages": [
            {
                "page_number": row[0],
                "kind": row[1],
                "library_coverage_pct": row[2],
                "library_status": row[3],
                "text_regions": row[4] or 0,
                "pending_regions": row[5] or 0,
            }
            for row in pages
        ],
        "library_row_changed": False,
    }


def posture(library: dict, ocr_pages: list[dict]) -> dict:
    by_number = {int(item["page_number"]): item for item in ocr_pages or []}
    pages = []
    for page in library["pages"]:
        item = dict(page)
        item["outcome"] = page_outcome(page, by_number)
        pages.append(item)
    pending = sum(int(page.get("pending_regions") or 0) for page in pages)
    counted = coverage(pages)
    state = document_state(pages, library_status=library["library_status"], pending_regions=pending)
    return {
        "document_id": library["document_id"],
        "filename": library["filename"],
        "source_sha256": library["file_hash"],
        "library_status": library["library_status"],
        "pipeline_coverage_pct": library["pipeline_coverage_pct"],
        "document_state": state,
        "coverage": counted,
        "pending_regions": pending,
        "pages": pages,
        "ocr_pages": list(ocr_pages or []),
        "library_row_changed": False,
        "accepted_for_population": False,
        "populated": False,
    }


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
