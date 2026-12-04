"""Persistent Study Evidence Registry.

The in-memory EvidenceRegistry remains the working object. This module is the storage
interface: SQLite locally, with the same record shape a PostgreSQL adapter can implement.
Extracted tables and figures stay structured JSON. Cache keys change when the package,
template, schema, prompt, or configuration changes, so a previous study's selections
are not reused.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

SCHEMA_VERSION = "evidence-store-1"
EXTRACTION_SCHEMA_VERSION = "registry2_gridcontent"

SOURCE_TYPES = {"PROTOCOL", "SAP", "TLF"}
CONTENT_TYPES = {
    "HEADING", "PARAGRAPH", "LIST", "LISTING", "TABLE", "FIGURE",
    "CAPTION", "FOOTNOTE", "METADATA", "ABBREVIATION_DEFINITION",
}

_DDL = """
CREATE TABLE IF NOT EXISTS packages (
    package_id TEXT PRIMARY KEY,
    study_id TEXT,
    document_hashes TEXT,
    template_version TEXT,
    extraction_schema_version TEXT,
    prompt_version TEXT,
    config_fingerprint TEXT,
    cache_key TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS evidence_items (
    package_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    document_id TEXT,
    document_hash TEXT,
    document_name TEXT,
    source_type TEXT,
    source_version TEXT,
    original_heading TEXT,
    original_subheading TEXT,
    original_subsubheading TEXT,
    parent_heading_id TEXT,
    page_number INTEGER,
    page_range TEXT,
    original_order INTEGER,
    content_type TEXT,
    full_text TEXT,
    structured_content TEXT,
    fact_status TEXT,
    extraction_method TEXT,
    extraction_confidence REAL,
    identity_status TEXT,
    validation_status TEXT,
    created_at TEXT,
    schema_version TEXT,
    study_id TEXT,
    source_origin TEXT,
    domain TEXT,
    title TEXT,
    caption TEXT,
    PRIMARY KEY (package_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS cache_entries (
    cache_key TEXT NOT NULL,
    artifact_kind TEXT NOT NULL,
    package_id TEXT,
    payload_hash TEXT,
    created_at TEXT,
    PRIMARY KEY (cache_key, artifact_kind)
);
"""


def cache_key(*, package_id: str, document_hashes: list, template_version: str,
              extraction_schema_version: str, prompt_version: str,
              config_fingerprint: str) -> str:
    """Identity of one generation configuration. Any input change yields a new key."""
    blob = json.dumps({
        "package_id": package_id or "",
        "document_hashes": sorted(str(h) for h in (document_hashes or [])),
        "template_version": template_version or "",
        "extraction_schema_version": extraction_schema_version or "",
        "prompt_version": prompt_version or "",
        "config_fingerprint": config_fingerprint or "",
    }, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def document_hash(name: str, texts: list) -> str:
    h = hashlib.sha256()
    h.update((name or "").encode("utf-8", "ignore"))
    for t in texts or []:
        h.update(b"\n")
        h.update((t or "").encode("utf-8", "ignore"))
    return h.hexdigest()


def content_fingerprint(text: str, source_type: str, content_type: str) -> str:
    raw = f"{source_type}|{content_type}|{(text or '').strip()}"
    return hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest()


def store_path(fallback: str | Path) -> str:
    """Production registry path, unless CSR_EVIDENCE_DB points at an isolated copy."""
    chosen = os.environ.get("CSR_EVIDENCE_DB", "").strip()
    return chosen or str(fallback)


class EvidenceStore:
    """SQLite-backed registry. `connect` is the only database-specific call."""

    def __init__(self, path: str):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_DDL)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def save_registry(self, registry, *, package_id: str, document_hashes: dict | None = None,
                      template_version: str = "", prompt_version: str = "",
                      config_fingerprint: str = "", identity_by_document: dict | None = None,
                      extraction_method: str = "existing_extraction_pipeline") -> str:
        """Replace this package's evidence rows with the current registry. Returns the cache key."""
        hashes = dict(document_hashes or {})
        by_doc: dict[str, list] = {}
        for it in registry.items:
            by_doc.setdefault(getattr(it, "source_document", "") or "", []).append(it)
        for name, items in by_doc.items():
            hashes.setdefault(name, document_hash(name, [getattr(i, "content", "") or "" for i in items]))
        key = cache_key(
            package_id=package_id,
            document_hashes=list(hashes.values()),
            template_version=template_version,
            extraction_schema_version=EXTRACTION_SCHEMA_VERSION,
            prompt_version=prompt_version,
            config_fingerprint=config_fingerprint,
        )
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        cur = self._db.cursor()
        cur.execute("DELETE FROM evidence_items WHERE package_id = ?", (package_id,))
        cur.execute(
            "INSERT OR REPLACE INTO packages VALUES (?,?,?,?,?,?,?,?,?)",
            (package_id, getattr(registry, "study_id", "") or "",
             json.dumps(hashes, sort_keys=True), template_version, EXTRACTION_SCHEMA_VERSION,
             prompt_version, config_fingerprint, key, now),
        )
        ident = identity_by_document or {}
        seen = {}
        for it in registry.items:
            name = getattr(it, "source_document", "") or ""
            text = getattr(it, "content", "") or ""
            ctype = getattr(it, "content_type", "") or "PARAGRAPH"
            st = getattr(it, "source_type", "") or ""
            fp = content_fingerprint(text, st, ctype)
            dup = fp in seen
            seen.setdefault(fp, getattr(it, "evidence_id", ""))
            structured = _structured(it)
            cur.execute(
                """INSERT OR REPLACE INTO evidence_items VALUES
                   (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (package_id, it.evidence_id, name, hashes.get(name, ""), name, st,
                 "", getattr(it, "source_heading", "") or "", "", "", "",
                 int(getattr(it, "source_page", 0) or 0),
                 str(getattr(it, "source_page", "") or ""),
                 int(getattr(it, "source_order", 0) or 0),
                 ctype, text, json.dumps(structured, default=str),
                 getattr(it, "evidence_status", "") or "",
                 extraction_method, None,
                 ident.get(name, "UNASSESSED"),
                 "DUPLICATE_CONTENT" if dup else "STORED",
                 now, SCHEMA_VERSION,
                 getattr(it, "study_id", "") or getattr(registry, "study_id", "") or "",
                 getattr(it, "source_origin", "") or "",
                 getattr(it, "domain", "") or "",
                 getattr(it, "title", "") or "",
                 getattr(it, "caption", "") or ""),
            )
        self._db.commit()
        return key

    def load_items(self, package_id: str) -> list[dict]:
        rows = self._db.execute(
            "SELECT * FROM evidence_items WHERE package_id = ? ORDER BY original_order",
            (package_id,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["structured_content"] = json.loads(d.get("structured_content") or "null")
            except Exception:
                d["structured_content"] = None
            out.append(d)
        return out

    def package_cache_key(self, package_id: str) -> str:
        row = self._db.execute(
            "SELECT cache_key FROM packages WHERE package_id = ?", (package_id,)
        ).fetchone()
        return row["cache_key"] if row else ""

    def remember(self, cache_key_value: str, artifact_kind: str, package_id: str, payload: str) -> None:
        digest = hashlib.sha256((payload or "").encode("utf-8", "ignore")).hexdigest()
        self._db.execute(
            "INSERT OR REPLACE INTO cache_entries VALUES (?,?,?,?,?)",
            (cache_key_value, artifact_kind, package_id, digest,
             time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
        )
        self._db.commit()

    def recall(self, cache_key_value: str, artifact_kind: str) -> str:
        row = self._db.execute(
            "SELECT payload_hash FROM cache_entries WHERE cache_key = ? AND artifact_kind = ?",
            (cache_key_value, artifact_kind),
        ).fetchone()
        return row["payload_hash"] if row else ""


def _structured(it) -> dict:
    """Keep the original table or figure object. Text search uses full_text separately."""
    grid = getattr(it, "table_data", None)
    kind = getattr(it, "content_type", "") or ""
    if kind in ("TABLE", "LISTING", "LIST") and grid is not None:
        return {"kind": kind, "table": grid, "caption": getattr(it, "caption", "") or "",
                "title": getattr(it, "title", "") or ""}
    if kind == "FIGURE":
        return {"kind": "FIGURE", "title": getattr(it, "title", "") or "",
                "caption": getattr(it, "caption", "") or "",
                "artifact_ref": getattr(it, "artifact_ref", "") or ""}
    return {"kind": kind or "PARAGRAPH"}
