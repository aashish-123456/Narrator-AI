"""Claude 'senior medical writer' QA review of Ollama-drafted CSR content.

The hybrid pipeline lets a cheap model (Ollama) draft the narrative. This module adds a final review
by Claude acting as a senior medical writer (15 years, ICH E3 CSRs): each reviewed item is checked
AGAINST ITS SOURCE (the table's own markdown, or the protocol/SAP excerpt the tool retrieved) so the
corrections are GROUNDED -- it fixes real errors (wrong/unsupported numbers, inconsistencies, wrong
terminology, run-on / unclear prose, invented facts or leftover placeholders) without rewriting
correct text or inventing anything. Every correction is logged to a review report the export/UI can
surface, so the download is a Claude-QA'd document and the user can see what was caught.

Gated: runs only when CSR_CLAUDE_REVIEW is not off AND Claude is configured (ANTHROPIC_API_KEY). It is
ON by default whenever Ollama (local or cloud) drafted the CSR — hybrid, local routing, or cloud Ollama —
and OFF when CSR_LLM_PROVIDER=anthropic (Claude already authored everything). Set CSR_CLAUDE_REVIEW=1 to
force ON; CSR_CLAUDE_REVIEW=0 for a fast rough draft. Reviews use CSR_REVIEW_MODEL (default
claude-sonnet-5-5). Any failure or disabled state is a strict no-op — it can never make content worse.
"""
from __future__ import annotations

import os
import re
from csr_exc import swallow

# [(section, kind, issue)] -- one entry per correction Claude made, for the review report.
_ISSUES: list = []


def clear_issues() -> None:
    """Reset the correction log at the start of a new CSR export."""
    _ISSUES.clear()


def ollama_drafts_csr() -> bool:
    """True when the pipeline uses Ollama for drafting (not all-Anthropic authoring)."""
    prov = os.getenv("CSR_LLM_PROVIDER", "").strip().lower()
    if prov == "anthropic":
        return False
    if prov == "hybrid":
        return True
    try:
        import pip_bridge
        if getattr(pip_bridge, "_HYBRID", False):
            return True
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_claude_review")
    route = (os.getenv("CSR_LLM_ROUTE_STATUS") or "").strip().upper()
    if route in {"LOCAL", "HYBRID"}:
        return True
    if os.getenv("CSR_LLM_ROUTING", "").strip().lower() == "local":
        return True
    if os.getenv("LLM_PROVIDER", "").strip().lower() == "ollama":
        return True
    if os.getenv("OLLAMA_API_KEY") and route != "ANTHROPIC":
        return True
    return False


def enabled() -> bool:
    flag = os.getenv("CSR_CLAUDE_REVIEW", "").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    if not os.getenv("ANTHROPIC_API_KEY"):
        return False
    if flag in ("1", "true", "yes", "on"):
        return True
    return ollama_drafts_csr()


def _review_model():
    """The model used for QC reviews. These are CHECK/REPAIR tasks, not authoring, so a fast Sonnet
    is ~10x faster + much cheaper than Opus with no meaningful quality loss -- a big build-speed win
    since the review adds a call per summary / narrative / figure. Override with CSR_REVIEW_MODEL
    (set it empty to use the main ANTHROPIC_MODEL)."""
    m = os.getenv("CSR_REVIEW_MODEL", "claude-sonnet-5-5").strip()
    return m or None


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _record_correction(section: str, kind: str, issue: str, drafted: str, fixed: str) -> None:
    note = (issue or "").strip() or "QC correction applied"
    _ISSUES.append((section, kind, note[:200]))


def _apply_verified_text(drafted: str, data: dict | None, section: str, kind: str) -> str:
    """Apply Claude's corrected text when it differs from the draft; always log the fix."""
    if not isinstance(data, dict):
        return drafted
    fixed = (data.get("text") or "").strip()
    if not fixed or _norm(fixed) == _norm(drafted):
        return drafted
    _record_correction(section, kind, (data.get("issue") or ""), drafted, fixed)
    return fixed


_SYSTEM = (
    "You are a senior medical writer with 15 years of experience authoring and QC-reviewing ICH E3 "
    "Clinical Study Reports. You are doing the FINAL review of ONE piece of a CSR that was drafted by a "
    "weaker model. Verify it strictly AGAINST THE SOURCE provided. Catch and correct: any number that is "
    "wrong or not supported by the source; internal inconsistencies; incorrect or non-standard clinical "
    "terminology; unclear, ungrammatical, run-on or merged text; invented facts; and leftover "
    "placeholders or draft markers. Correct ONLY what is wrong -- keep correct text verbatim, keep the "
    "same meaning, length and regulatory register, add no new claims, invent nothing. "
    "Whenever you fix anything, return the FULL corrected paragraph in \"text\", set \"changed\" to true, "
    "and describe the fix in \"issue\". If nothing is wrong, return the draft unchanged with "
    "\"changed\": false and empty \"issue\". Reply with one JSON object only."
)


def review_against(kind: str, section: str, drafted: str, source: str, max_tokens: int = 1000) -> str:
    """Senior-medical-writer QA of `drafted` against `source`. Returns the corrected (or unchanged)
    text; logs an issue when a correction is made. No-op (returns `drafted`) when disabled or on error."""
    if not enabled() or not (drafted or "").strip() or not (source or "").strip():
        return drafted
    try:
        import pip_bridge
        prompt = (
            f"SOURCE ({kind}):\n{(source or '')[:7000]}\n\n"
            f"DRAFTED CSR TEXT ({section}):\n{drafted}\n\n"
            'Return {"text": "the verified or corrected text", "changed": true or false, '
            '"issue": "one short line naming the error you fixed, or empty if unchanged"}.'
        )
        data = pip_bridge.claude_json_sync(
            _SYSTEM, prompt, max_tokens=max_tokens, model=_review_model(), review_qc=True)
        return _apply_verified_text(drafted, data, section, kind)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_claude_review")
    return drafted


_CLEANUP_SYSTEM = (
    "You are a senior medical writer with 15 years of experience QC-reviewing ICH E3 Clinical Study "
    "Reports. The text below was extracted/drafted for one CSR section by a weaker pipeline and may "
    "carry defects. Produce the PRODUCTION-GRADE version. FIX: words merged together, broken or missing "
    "line/paragraph breaks, run-on sentences, OCR garble, stray markup or draft markers, duplicated "
    "phrases, and obvious grammatical slips -- and the ALIGNMENT/STRUCTURE (numbered lists, bullet "
    "sub-points, and headings must be clean and consistent). PRESERVE the wording, meaning, every number "
    "and all clinical content EXACTLY -- this is largely verbatim source text, so do NOT reword, "
    "paraphrase, summarise, shorten, or add anything; only repair defects. If the text is already clean, "
    "return it unchanged with \"changed\": false. Whenever you repair anything, return the FULL cleaned "
    "text in \"text\", set \"changed\" to true, and name the defect in \"issue\". Reply with one JSON "
    "object only."
)


def review_cleanup(section: str, text: str, max_tokens: int = 1400) -> str:
    """Production-grade cleanup of one section's narrative text: fixes extraction/alignment/grammar
    defects while preserving wording, numbers and meaning verbatim. No-op when disabled / on error /
    for short boilerplate. Logs when a change is made."""
    t = (text or "").strip()
    if not enabled() or len(t) < 300:          # skip trivial mandated statements / empty inserts
        return text
    try:
        import pip_bridge
        prompt = (
            f"CSR SECTION: {section}\n\nTEXT:\n{t[:9000]}\n\n"
            'Return {"text": "the cleaned, production-grade text (verbatim wording preserved)", '
            '"changed": true or false, "issue": "one short line naming the defect fixed, or empty"}.'
        )
        data = pip_bridge.claude_json_sync(
            _CLEANUP_SYSTEM, prompt, max_tokens=max_tokens, model=_review_model(), review_qc=True)
        if isinstance(data, dict):
            fixed = (data.get("text") or "").strip()
            if fixed and len(fixed) >= 0.75 * len(t):
                return _apply_verified_text(text, data, section, "cleanup")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_claude_review")
    return text


def issues() -> list:
    return list(_ISSUES)


def report_md() -> str:
    """Markdown summary of what the Claude review corrected (empty when nothing was changed)."""
    if not _ISSUES:
        return ""
    out = ["Claude senior-medical-writer QA review",
           f"{len(_ISSUES)} issue(s) spotted and corrected in the exported CSR:", ""]
    for sec, kind, note in _ISSUES:
        out.append(f"- {sec} ({kind}): {note}")
    return "\n".join(out)
