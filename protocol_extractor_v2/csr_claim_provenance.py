"""Claim-level provenance for section-builder narratives.

A copied paragraph is supported only when its text is contained in a selected evidence
object. A paragraph assembled from several objects keeps one claim per supporting object
when the texts can be separated, otherwise one combined claim. Text that matches no
selected source is REVIEW_REQUIRED. Selecting an evidence id is not itself a claim.
"""
from __future__ import annotations

import re


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("*", "")).strip().lower()


def claims_from_content(content, registry) -> list[dict]:
    idx = {getattr(e, "evidence_id", ""): e for e in getattr(registry, "items", []) or []}
    traces = [t for t in (getattr(content, "traceability", None) or []) if getattr(t, "evidence_id", "")]
    heading = getattr(content, "heading_id", "") or ""
    out = []
    n = 1
    narrative = getattr(content, "narrative", "") or ""
    for para in re.split(r"\n\s*\n", narrative):
        para = para.strip()
        if not para or _label_only(para):
            continue
        supporters = _supporters(para, traces, idx)
        if len(supporters) == 1 and _norm(para) in _norm(getattr(supporters[0], "content", "") or ""):
            method, status = "COPY", "SUPPORTED"
        elif len(supporters) >= 1:
            method, status = "COMBINED", "SUPPORTED"
        else:
            method, status = "UNVERIFIED", "REVIEW_REQUIRED"
            supporters = []
        if not supporters:
            out.append(_claim(n, heading, para, None, method, status, 0.0 if status != "SUPPORTED" else 0.9))
            n += 1
            continue
        if method == "COMBINED" and len(supporters) > 1:
            for item in supporters:
                out.append(_claim(n, heading, para, item, "COMBINED", "SUPPORTED", 0.7))
                n += 1
        else:
            out.append(_claim(n, heading, para, supporters[0], method, status, 0.9))
            n += 1
    for art in getattr(content, "artifacts", None) or []:
        item = idx.get(getattr(art, "evidence_id", ""))
        text = " ".join(p for p in (getattr(art, "title", ""), getattr(art, "caption", "")) if p).strip()
        out.append(_claim(
            n, heading, text or getattr(art, "evidence_id", ""), item, "COPY_ARTIFACT",
            "SUPPORTED" if item is not None else "REVIEW_REQUIRED", 0.95 if item is not None else 0.0))
        n += 1
    return out


def _label_only(para: str) -> bool:
    plain = para.strip()
    return plain.startswith("**") and plain.endswith("**") and "\n" not in plain


def _supporters(para: str, traces, idx) -> list:
    needle = _norm(para)
    found = []
    seen = set()
    for tr in traces:
        item = idx.get(tr.evidence_id)
        if item is None or tr.evidence_id in seen:
            continue
        src = _norm(getattr(item, "content", "") or "")
        if not needle or not src:
            continue
        if needle in src or src in needle:
            found.append(item)
            seen.add(tr.evidence_id)
    return found


def _claim(n, heading, text, item, method, status, confidence) -> dict:
    return {
        "claim_id": f"{heading}-C{n:03d}",
        "heading_id": heading,
        "claim_text": (text or "")[:500],
        "evidence_ids": [item.evidence_id] if item is not None else [],
        "source_document": getattr(item, "source_document", "") if item is not None else "",
        "source_page": int(getattr(item, "source_page", 0) or 0) if item is not None else None,
        "source_type": getattr(item, "source_type", "") if item is not None else "",
        "fact_status": getattr(item, "evidence_status", "") if item is not None else "",
        "transformation": method,
        "confidence": confidence,
        "validation_status": status,
    }
