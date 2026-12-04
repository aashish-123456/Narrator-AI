"""Production upload entry used by the Streamlit intake handler.

This module does not call Gemma ``extract_pdf``. A password is accepted only as
the ``password`` argument and is not copied into the result.
"""
from __future__ import annotations

from pathlib import Path

import csr_phase20_ingestion as ingestion

LEGACY_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
STOP_STATUSES = {"PASSWORD_REQUIRED", "PASSWORD_REJECTED", "INCOMPLETE"}


def process_upload(payload: bytes, filename: str, *, password: str = "", source_type: str = "OTHER", package_id: str = "") -> dict:
    """Ingest one uploaded file through the format adapter."""
    result = ingestion.ingest(
        payload,
        filename,
        password=password,
        source_type=source_type or "OTHER",
        package_id=package_id,
    )
    result.pop("password", None)
    result["production_service"] = "csr_upload_service.process_upload"
    result["gemma_extract_pdf_called"] = False
    result["legacy_format"] = _suffix(filename) in LEGACY_SUFFIXES
    result["upload_disposition"] = upload_disposition(result, filename)
    return result


def upload_disposition(record: dict, filename: str) -> str:
    """Decide what the intake handler does after the adapter returns."""
    if record.get("status") in STOP_STATUSES:
        return "stop"
    pages = record.get("pages") or []
    if pages and all(page.get("kind") == "IMAGE_ONLY" for page in pages):
        return "review_required"
    if _suffix(filename) not in LEGACY_SUFFIXES:
        return "adapter_only"
    return "legacy_extract"


def public_ingestion(record: dict) -> dict:
    """Session-safe summary. Evidence text stays in the service result, not in this view."""
    return {
        "filename": record.get("filename"),
        "file_hash": record.get("file_hash"),
        "source_format": record.get("source_format"),
        "status": record.get("status"),
        "ingestion_path": record.get("ingestion_path"),
        "production_service": record.get("production_service"),
        "upload_disposition": record.get("upload_disposition"),
        "evidence_count": len(record.get("evidence") or []),
        "warnings": list(record.get("warnings") or []),
        "password_accepted": bool(record.get("password_accepted")),
        "gemma_extract_pdf_called": False,
    }


def _suffix(filename: str) -> str:
    return Path(filename or "").suffix.lower()
