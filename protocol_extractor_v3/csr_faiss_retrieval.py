"""faiss-backed triangulated retrieval for the CSR RAG pipeline (Phase 3, Beseek).

Embeds the stored evidence rows with the local Ollama embedding model
(``OLLAMA_EMBED_MODEL``, default ``nomic-embed-text``) and builds one faiss index
per source role (PROTOCOL / SAP / TLF). A heading's three intents
(protocol/sap/tlf) are embedded and each queried against its own index, so the
retrieval is a true triad rather than a single keyword search.

Everything degrades gracefully and never fabricates:
* faiss missing, embed model unavailable, or endpoint down -> ``available()`` is
  False and ``build_index`` returns None, so the caller keeps using the existing
  deterministic concept-match retrieval in ``csr_post_extraction.retrieve``.
* embeddings are cached per process by text hash to avoid re-embedding on rebuild.

This module only RETRIEVES and RANKS. It never rewrites a grid or a number.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request

LOCAL_URL = "http://127.0.0.1:11434"


def embed_model() -> str:
    return os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text").strip() or "nomic-embed-text"


def endpoint() -> str:
    return os.getenv("OLLAMA_LOCAL_URL", LOCAL_URL).strip() or LOCAL_URL


def _post(base: str, path: str, payload: dict, timeout: float = 20.0) -> dict:
    data = json.dumps(payload).encode()
    request = urllib.request.Request(base.rstrip("/") + path, data=data,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


def available() -> bool:
    """True only when faiss imports AND the embed model is installed locally."""
    if os.getenv("CSR_FAISS_DISABLE", "").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    try:
        import faiss  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    try:
        body = _post(endpoint(), "/api/tags", {}, timeout=5.0) if False else _tags()
    except Exception:  # noqa: BLE001
        return False
    target = embed_model()
    names = {m.get("name") or "" for m in body.get("models") or []}
    return any(target == n or n.startswith(target + ":") or target == n.split(":", 1)[0] for n in names)


def _tags() -> dict:
    request = urllib.request.Request(endpoint().rstrip("/") + "/api/tags")
    with urllib.request.urlopen(request, timeout=5.0) as response:
        return json.loads(response.read().decode())


_EMBED_CACHE: dict[str, list[float]] = {}


def embed(text: str) -> list[float] | None:
    """Embed one string via Ollama. Returns None on any failure (caller degrades)."""
    text = (text or "").strip()[:1200]   # SAME truncation as embed_batch -> shared cache keys
    if not text:
        return None
    key = hashlib.sha1((embed_model() + "\x00" + text).encode("utf-8")).hexdigest()
    if key in _EMBED_CACHE:
        return _EMBED_CACHE[key]
    base = endpoint()
    for path, payload, pick in (
        ("/api/embeddings", {"model": embed_model(), "prompt": text}, lambda b: b.get("embedding")),
        ("/api/embed", {"model": embed_model(), "input": text}, lambda b: (b.get("embeddings") or [None])[0]),
    ):
        try:
            body = _post(base, path, payload)
            vec = pick(body)
            if isinstance(vec, list) and vec:
                self_vec = [float(x) for x in vec]
                _EMBED_CACHE[key] = self_vec
                return self_vec
        except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
            continue
    return None


def embed_batch(texts: list[str]) -> list:
    """Embed many strings in ONE Ollama /api/embed call (list input).

    Ollama serializes concurrent single-embed requests, so batching -- not
    threading -- is what makes bulk embedding fast. Returns a list aligned to
    ``texts`` with None for any that could not be embedded. Uses the per-text
    cache for hits and only sends the misses. Long texts are truncated to keep
    within the embed model's context and keep the call quick."""
    import os as _os
    texts = list(texts or [])
    out: list = [None] * len(texts)
    miss_idx, miss_txt = [], []
    for i, t in enumerate(texts):
        t = (t or "").strip()[:1200]
        if not t:
            continue
        key = hashlib.sha1((embed_model() + "\x00" + t).encode("utf-8")).hexdigest()
        if key in _EMBED_CACHE:
            out[i] = _EMBED_CACHE[key]
        else:
            miss_idx.append(i); miss_txt.append(t)
    if not miss_txt:
        return out
    base = endpoint()
    size = max(1, int(_os.getenv("CSR_EMBED_BATCH", "64")))
    for start in range(0, len(miss_txt), size):
        chunk = miss_txt[start:start + size]
        try:
            body = _post(base, "/api/embed", {"model": embed_model(), "input": chunk},
                         timeout=max(30.0, 0.5 * len(chunk)))
            vecs = body.get("embeddings") or []
        except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
            vecs = []
        for j, t in enumerate(chunk):
            vec = vecs[j] if j < len(vecs) and isinstance(vecs[j], list) else None
            if vec:
                fv = [float(x) for x in vec]
                _EMBED_CACHE[hashlib.sha1((embed_model() + "\x00" + t).encode("utf-8")).hexdigest()] = fv
                out[miss_idx[start + j]] = fv
    return out


def _normalize(vec):
    import numpy as np
    arr = np.asarray(vec, dtype="float32")
    norm = float(np.linalg.norm(arr))
    return arr / norm if norm else arr


class TriadIndex:
    """Per-role faiss indexes over evidence rows; cosine via normalized inner product."""

    def __init__(self) -> None:
        self.by_role: dict[str, object] = {}
        self.rows_by_role: dict[str, list[dict]] = {}
        self.dim: int | None = None

    def role_count(self, role: str) -> int:
        return len(self.rows_by_role.get(role, []))

    def search(self, intent_text: str, role: str, top_k: int = 5) -> list[tuple[float, dict]]:
        import numpy as np
        index = self.by_role.get(role)
        rows = self.rows_by_role.get(role) or []
        if index is None or not rows:
            return []
        qvec = embed(intent_text)
        if qvec is None:
            return []
        q = _normalize(qvec).reshape(1, -1).astype("float32")
        scores, idxs = index.search(q, min(top_k, len(rows)))
        out = []
        for score, idx in zip(scores[0], idxs[0]):
            if 0 <= idx < len(rows):
                # inner product of normalized vectors in [-1,1] -> map to [0,1]
                out.append((round((float(score) + 1.0) / 2.0, 3), rows[idx]))
        return out


def build_index(normalized_rows: list[dict]) -> TriadIndex | None:
    """Build per-role faiss indexes from normalized evidence rows.

    ``normalized_rows`` are rows from ``csr_post_extraction.normalize_evidence``
    (they carry ``source_role`` and a text field). Returns None if faiss or the
    embed model is unavailable, so the caller falls back to concept matching.
    """
    if not available():
        return None
    try:
        import faiss
        import numpy as np
    except Exception:  # noqa: BLE001
        return None
    # Collect (role, text, row) for every embeddable row, then embed CONCURRENTLY.
    # Embedding is network/IO-bound (one Ollama call each), so a thread pool turns a
    # serial ~10-min pass over ~1000 rows into ~1 min. Order is preserved per role.
    pending = []
    for row in normalized_rows or []:
        role = (row.get("source_role") or "").upper()
        if role not in {"PROTOCOL", "SAP", "TLF"}:
            continue
        text = " ".join([row.get("title") or "", row.get("caption") or "", row.get("text") or ""]).strip()
        if text:
            pending.append((role, text, row))
    vectors = embed_batch([p[1] for p in pending])   # ONE batched pass (fast)
    staged: dict[str, list[tuple[list[float], dict]]] = {"PROTOCOL": [], "SAP": [], "TLF": []}
    for (role, _text, row), vec in zip(pending, vectors):
        if vec is None:
            continue
        staged[role].append((vec, row))
    triad = TriadIndex()
    for role, pairs in staged.items():
        if not pairs:
            continue
        mat = np.vstack([_normalize(v) for v, _ in pairs]).astype("float32")
        triad.dim = mat.shape[1]
        index = faiss.IndexFlatIP(mat.shape[1])
        index.add(mat)
        triad.by_role[role] = index
        triad.rows_by_role[role] = [r for _, r in pairs]
    return triad if triad.by_role else None
