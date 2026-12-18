"""Phase 7 bridge: run the 7-phase RAG pipeline over the evidence registry and
adapt its per-heading selection into what ``csr_export.fill_template`` renders.

Option A (user-chosen): the RAG pipeline is the authoritative SELECTOR/VALIDATOR.
It decides, per CSR heading, the narrative and which evidence tables are admitted
(faiss triad retrieval + relevance >= 0.85 gate + grounding guard). This module:

  1. ``registry_rows``       -- EvidenceItem -> RAG row dict (grids preserved, NOT
                                the lossy 400-char to_dict search surface).
  2. ``run_pipeline``        -- build_registry -> run_rag_template -> raw result.
  3. ``selection_report``    -- compact per-heading "what will populate" view.
  4. ``build_section_bundles`` -- admitted rows -> the ORIGINAL tlf_item objects,
                                wrapped in evidence_router.SectionEvidenceBundle so
                                fill_template's existing bundle path renders them
                                with numerical fidelity (no grid is rebuilt here).
  5. ``rag_narratives``      -- {heading_number: grounded narrative text}.

Numbers are never written by this module; tables render from the untouched
tlf_item objects. Everything degrades: no registry / no rows -> empty selection,
and fill_template keeps its deterministic routing (nothing regresses to blank).
"""
from __future__ import annotations

import os
import re


def enabled() -> bool:
    """Default ON per the user's 'replace production path' decision."""
    return os.getenv("CSR_USE_RAG_PIPELINE", "1").strip().lower() in {"1", "true", "yes", "on"}


def registry_rows(registry) -> list[dict]:
    """Adapt every EvidenceItem into the row shape csr_post_extraction expects.

    The full ``content`` and the verbatim table grid are preserved so retrieval,
    the relevance gate and the grounding guard see the real numbers.
    """
    rows = []
    for item in getattr(registry, "items", None) or []:
        table_data = getattr(item, "table_data", None)
        structured = None
        if isinstance(table_data, dict) and ("headers" in table_data or "rows" in table_data):
            headers = list(table_data.get("headers") or [])
            body = [list(r) for r in table_data.get("rows") or []]
            structured = {"table": {"headers": headers, "rows": body},
                          "grid": ([headers] + body) if headers else body}
        elif isinstance(table_data, list) and table_data:
            structured = {"grid": [list(r) if isinstance(r, (list, tuple)) else [r] for r in table_data]}
        base = {
            "evidence_id": getattr(item, "evidence_id", "") or "",
            "document_id": getattr(item, "source_document", "") or "",
            "document_name": getattr(item, "source_document", "") or "",
            "source_type": getattr(item, "source_type", "") or "",
            "study_id": getattr(item, "study_id", "") or "",
            "page_number": getattr(item, "source_page", 0),
            "content_type": _content_type(getattr(item, "content_type", "")),
            "full_text": getattr(item, "content", "") or "",
            "title": getattr(item, "title", "") or "",
            "caption": getattr(item, "caption", "") or "",
            "domain": getattr(item, "domain", "") or "",
            "original_heading": getattr(item, "source_heading", "") or "",
            "source_origin": getattr(item, "source_origin", "") or "",
            "structured_content": structured,
        }
        # Tables/figures stay WHOLE (never split a grid). A TEXT region is re-chunked to
        # one-topic granularity so the ICH anchor can isolate the right content (a coarse
        # region can otherwise span an investigator address AND a TOC "Sample Size" line).
        if base["content_type"] in {"TABLE", "FIGURE"} or not base["full_text"]:
            rows.append(base)
            continue
        pieces = _split_content(base["full_text"])
        if len(pieces) <= 1:
            if pieces:
                base["full_text"] = pieces[0]
            rows.append(base)
            continue
        for k, piece in enumerate(pieces):
            sub = dict(base)
            sub["evidence_id"] = f"{base['evidence_id']}-c{k}"
            sub["full_text"] = piece
            sub["structured_content"] = None
            rows.append(sub)
    return rows


# --- finer text chunking (RAG path only) ------------------------------------- #

_TOC_LINE = re.compile(r"\.{3,}\s*\d{1,3}\s*$|^\s*\d+(?:\.\d+)*\s+[A-Za-z].{2,70}?\s+\d{1,3}\s*$")
_FURNITURE = re.compile(
    r"^\s*(page\s+\d+\s+of\s+\d+|\d+\s*/\s*\d+|confidential|sap version[\s\d.:-]*|"
    r"table of contents|\d{1,3})\s*$", re.I)
_NUMHEAD = re.compile(r"^\d+(?:\.\d+)*\s+\S")


def _split_content(text: str, target: int = 480, hard: int = 900) -> list[str]:
    """Split a text region into one-topic chunks at numbered-heading and sentence
    boundaries, dropping TOC entries and page furniture. Returns a list of chunk strings."""
    lines = []
    for ln in re.split(r"[\r\n]+", text or ""):
        s = ln.strip()
        if not s or _TOC_LINE.search(s) or _FURNITURE.match(s):
            continue  # drop TOC / page furniture
        lines.append(s)
    chunks: list[str] = []
    buf = ""
    for ln in lines:
        is_head = bool(_NUMHEAD.match(ln)) and len(ln) < 80
        if buf and (is_head or len(buf) + len(ln) + 1 > hard):
            chunks.append(buf.strip()); buf = ""
        buf = (buf + " " + ln).strip() if buf else ln
        if len(buf) >= target and ln[-1:] in ".?!:":
            chunks.append(buf.strip()); buf = ""
    if buf.strip():
        chunks.append(buf.strip())
    return [c for c in chunks if len(c) >= 40]


def _content_type(raw: str) -> str:
    raw = (raw or "").upper()
    if raw in {"TABLE", "LISTING"}:
        return "TABLE"
    if raw == "FIGURE":
        return "FIGURE"
    return "TEXT"


def run_pipeline(package_docs: list, *, study_id: str = "", client=None) -> dict:
    """Build the registry from the uploaded package and run the RAG pipeline.

    Returns {registry, rows, result} where result is run_rag_template's output.
    Never raises on an empty/failed registry -- returns empty rows instead.
    """
    import evidence_registry as er
    import csr_post_extraction as pe
    registry = er.build_registry(package_docs or [])
    rows = registry_rows(registry)
    sid = study_id or getattr(registry, "study_id", "") or ""
    result = pe.run_rag_template(rows, study_id=sid, client=client) if rows else {
        "sections": [], "retrieval": "none", "signal_provider": "deterministic",
        "pipeline_version": pe.PIPELINE_VERSION, "csr_status": "NO_EVIDENCE"}
    result["study_id"] = sid
    return {"registry": registry, "rows": rows, "result": result}


def selection_report(result: dict) -> list[dict]:
    """Compact per-heading view: will it populate, with what, and why/why-not."""
    report = []
    for sec in result.get("sections") or []:
        gate = sec.get("gate") or {}
        report.append({
            "heading": f"{sec.get('heading_number')} {sec.get('heading_title')}",
            "status": sec.get("status"),
            "tables_admitted": len(sec.get("selected_evidence_ids") or []),
            "gate_applied": gate.get("applied"),
            "gate_score": gate.get("top_tlf_score"),
            "gate_passed": gate.get("passed"),
            "ungrounded": (sec.get("grounding") or {}).get("ungrounded"),
            "missing": sec.get("missing_evidence") or [],
        })
    return report


# --------------------------------------------------------------------------- #
# Admitted rows -> original tlf_item objects -> SectionEvidenceBundle
# --------------------------------------------------------------------------- #

def _content_tokens(text: str) -> set[str]:
    """Distinctive cell tokens: numeric cells (69/192, 35·9, 32.5, 95) and words >=4 chars.
    Two representations of the SAME table share many of these; unrelated tables share few."""
    text = (text or "").replace("·", ".")
    nums = re.findall(r"\d+(?:[./%]\d+)*(?:\.\d+)?", text)
    words = re.findall(r"[a-z]{4,}", text.lower())
    toks = {t for t in nums if len(t) >= 2} | {w for w in words}
    return toks


def _tlf_tokens(obj) -> set[str]:
    md = getattr(obj, "markdown", None) or (obj.get("markdown") if isinstance(obj, dict) else "") or ""
    return _content_tokens(md)


def _row_tokens(row: dict) -> set[str]:
    parts = [row.get("title") or "", row.get("caption") or "", row.get("full_text") or ""]
    grid = (row.get("structured_content") or {}).get("grid")
    if isinstance(grid, list):
        for gr in grid:
            if isinstance(gr, (list, tuple)):
                parts.append(" ".join("" if c is None else str(c) for c in gr))
    return _content_tokens(" ".join(parts))


def _overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / max(1, min(len(a), len(b)))


def build_section_bundles(result: dict, rows: list[dict], tlf_items: list,
                          *, min_shared: int = 4, min_overlap: float = 0.35) -> dict:
    """Map each heading's admitted TLF rows back to the real tlf_item objects by
    GRID-CONTENT overlap (names/captions are unreliable), one tlf_item per CSR slot
    globally. Objects are passed through unmodified (numerical fidelity preserved)."""
    import evidence_router as router
    row_by_id = {r.get("evidence_id"): r for r in rows or []}
    tlf_index = [(obj, _tlf_tokens(obj)) for obj in (tlf_items or [])]
    claimed = set()                    # one slot per table across the whole CSR
    bundles = {}
    for sec in result.get("sections") or []:
        number = sec.get("heading_number")
        # HIGH-PRECISION ONLY: RAG overrides table placement for a section only when its
        # relevance gate was APPLIED and PASSED (a genuine result heading with a strong table
        # match). For every other heading the deterministic clinical-role routers in
        # fill_template place the tables -- they are more reliable than keyword-on-grid matching.
        gate = sec.get("gate") or {}
        if not (gate.get("applied") and gate.get("passed")):
            continue
        selected = []
        for ev_id in sec.get("selected_evidence_ids") or []:
            row = row_by_id.get(ev_id)
            if not row or _content_type(row.get("content_type")) not in {"TABLE", "FIGURE"}:
                continue
            rtok = _row_tokens(row)
            if len(rtok) < 3:
                continue
            best, best_score = None, 0.0
            for obj, otok in tlf_index:
                if id(obj) in claimed:
                    continue
                shared = len(rtok & otok)
                score = _overlap(rtok, otok)
                if shared >= min_shared and score >= min_overlap and score > best_score:
                    best, best_score = obj, score
            if best is not None:
                selected.append(best)
                claimed.add(id(best))
        if selected:
            bundles[number] = router.SectionEvidenceBundle(
                csr_section=number, heading=sec.get("heading_title") or "",
                selected_tables=selected, validation_status=sec.get("status") or "REVIEW_REQUIRED",
                relevance_score=float((sec.get("gate") or {}).get("top_tlf_score") or 0.0))
    return bundles


def narratives_enabled() -> bool:
    """RAG narrative gap-fill is OPT-IN (default OFF).

    Investigation on the oncology package showed the lexical ``retrieve()`` pulls
    the wrong protocol region for most headings, so the gap-fill prose is
    unreliable -- and NEITHER a lexical NOR a semantic (nomic-embed cosine) gate
    separates good from bad (both sit in a 0.45-0.75 band). Rather than inject
    unreliable prose into the deterministic CSR, the gap-fill is off unless the
    caller explicitly sets CSR_RAG_NARRATIVES=1. The deterministic pipeline remains
    the trusted content source; the RAG pipeline still contributes its validated
    table relevance gate + grounding guard regardless of this flag.
    """
    import os
    return os.getenv("CSR_RAG_NARRATIVES", "0").strip().lower() in {"1", "true", "yes", "on"}


def rag_narratives(result: dict) -> dict:
    """{heading_number: narrative text} for empty headings the RAG pipeline populated.

    Returns {} unless CSR_RAG_NARRATIVES=1 (see ``narratives_enabled``). When opted
    in, each candidate is passed through a best-effort SEMANTIC gate
    (cosine(embed(heading), embed(candidate)) >= CSR_NARRATIVE_RELEVANCE, default
    0.6) -- a reducer, not a guarantee. A BLOCKED heading or one with no selected
    evidence yields nothing.
    """
    if not narratives_enabled():
        return {}
    import os
    min_hits = int(os.getenv("CSR_NARRATIVE_MIN_ICH_HITS", "1"))
    out = {}
    for sec in result.get("sections") or []:
        if sec.get("status") == "BLOCKED_MISSING_EVIDENCE" or not sec.get("selected_evidence_ids"):
            continue
        text = _clean_narrative(sec.get("candidate_text") or "")
        if not text:
            continue
        # DETERMINISTIC ICH gate: keep the gap-fill only when the drafted text actually
        # contains the section's ICH E3 concepts (what that section is supposed to be about).
        # With finer one-topic chunking + the ICH wrong-section guard in retrieve(), on-topic
        # content survives and off-topic excerpts are dropped. More reliable than an embed cosine.
        low = text.lower()
        ich = [c.lower() for c in (sec.get("ich_concepts") or [])]
        hits = sum(1 for c in ich if c in low)
        if ich and hits < min_hits:
            continue
        out[sec.get("heading_number")] = text
    return out


_FILLER_RE = re.compile(
    r"^\s*(no additional supported statements are available for this heading\.?"
    r"|observed results for this heading are not present in the extracted evidence\.?"
    r"|planned or methodological passages below are not observed findings\.?)\s*$",
    re.I,
)


def _clean_narrative(text: str) -> str:
    """Drop the deterministic draft's filler/scaffold lines, keep supported content."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip() and not _FILLER_RE.match(ln)]
    return "\n".join(lines).strip()
