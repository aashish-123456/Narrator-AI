"""Phase 37.2 — persistent content-addressed cache (SQLite, local only).

Foundation layer: callers opt in. Does not replace ``CSR_JSON_CACHE`` or extraction.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "var" / "phase37_content_cache.sqlite3"
_LOCK = threading.Lock()
_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache_entry (
    category TEXT NOT NULL,
    cache_key TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    algo_version TEXT NOT NULL,
    value_json BLOB NOT NULL,
    meta_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (category, cache_key)
);
CREATE INDEX IF NOT EXISTS idx_cache_content ON cache_entry(content_hash);
"""


def _db_path() -> Path:
    p = os.environ.get("CSR_PHASE37_CACHE_DB", "")
    return Path(p) if p else DEFAULT_DB


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    con.execute("PRAGMA journal_mode=WAL")
    with _LOCK:
        con.executescript(_SCHEMA)
    return con


def content_hash(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update((p or "").encode("utf-8", "ignore"))
        h.update(b"\x1f")
    return h.hexdigest()


def get_entry(category: str, cache_key: str, *, expected_hash: str | None = None) -> dict[str, Any] | None:
    con = _connect()
    try:
        row = con.execute(
            "SELECT value_json, content_hash, meta_json FROM cache_entry WHERE category=? AND cache_key=?",
            (category, cache_key),
        ).fetchone()
        if not row:
            return None
        value_blob, ch, meta_json = row
        if expected_hash and ch != expected_hash:
            return None
        return {
            "value": json.loads(value_blob.decode("utf-8")),
            "content_hash": ch,
            "meta": json.loads(meta_json or "{}"),
        }
    finally:
        con.close()


def put_entry(
    category: str,
    cache_key: str,
    *,
    value: Any,
    content_hash: str,
    algo_version: str,
    meta: dict[str, Any] | None = None,
) -> None:
    payload = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
    meta_json = json.dumps(meta or {}, ensure_ascii=False)
    con = _connect()
    try:
        con.execute(
            """
            INSERT INTO cache_entry(category, cache_key, content_hash, algo_version, value_json, meta_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(category, cache_key) DO UPDATE SET
                content_hash=excluded.content_hash,
                algo_version=excluded.algo_version,
                value_json=excluded.value_json,
                meta_json=excluded.meta_json,
                created_at=excluded.created_at
            """,
            (category, cache_key, content_hash, algo_version, payload, meta_json, time.time()),
        )
    finally:
        con.close()


def invalidate_category(category: str) -> int:
    con = _connect()
    try:
        cur = con.execute("DELETE FROM cache_entry WHERE category=?", (category,))
        return int(cur.rowcount or 0)
    finally:
        con.close()


def invalidate_key(category: str, cache_key: str) -> int:
    con = _connect()
    try:
        cur = con.execute(
            "DELETE FROM cache_entry WHERE category=? AND cache_key=?",
            (category, cache_key),
        )
        return int(cur.rowcount or 0)
    finally:
        con.close()


def stats() -> dict[str, Any]:
    con = _connect()
    try:
        rows = con.execute(
            "SELECT category, COUNT(*) FROM cache_entry GROUP BY category"
        ).fetchall()
        return {"db": str(_db_path()), "by_category": {c: n for c, n in rows}}
    finally:
        con.close()