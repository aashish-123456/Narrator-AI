"""Phase 38 — Protocol/SAP version reconciliation (deterministic, no LLM).

The composite RAPIDe-3 package carries a protocol component at Amendment 4.1 (17 Jan 2025)
and a SAP that declares its basis as Amendment 4 (15 Jan 2025). That version relationship
must be RECORDED and FLAGGED — not silently assumed to mean the SAP incorporates every
Amendment 4.1 change. This module reads the amendment/version identifiers out of each
component's text and returns a structured reconciliation with a MATCH / MISMATCH verdict.

It invents nothing: when a field is absent it stays empty and the verdict is UNKNOWN.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# "Amendment 4.1", "Protocol Amendment 4", "Amendment No. 4.1", "Version 4.1"
_AMEND_RE = re.compile(
    r"(?i)\b(?:protocol\s+)?amendment\s*(?:no\.?\s*|number\s*|#\s*)?(\d+(?:\.\d+)?)\b")
_VERSION_RE = re.compile(r"(?i)\bversion\s*(\d+(?:\.\d+)?)\b")
# A date near the amendment line: "17 January 2025", "15 Jan 2025", "2025-01-17".
_DATE_SUB = (
    r"\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4}|"
    r"\d{4}-\d{2}-\d{2}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}")
_DATE_RE = re.compile(r"(?i)\b(" + _DATE_SUB + r")\b")
# The DOCUMENT'S OWN amendment self-identifier, e.g. the running header that repeats on every page
# "Protocol Amendment 4.1: PHA022121-C306". This is the authoritative version of the component, and is
# preferred over any amendment-HISTORY table row (e.g. "Amendment 1.0: 01 February 2024") that also
# appears on the title page.
_DOC_AMEND_RE = re.compile(r"(?i)\bprotocol\s+amendment\s+(\d+(?:\.\d+)?)")
# A SAP line that declares the protocol it is based on, and optionally its date.
_SAP_BASIS_RE = re.compile(
    r"(?i)\b(?:based on|per|according to|in accordance with|references?)\s+"
    r"(?:the\s+)?(?:clinical\s+study\s+)?protocol[^.\n]{0,60}?amendment\s*(\d+(?:\.\d+)?)")
_SAP_BASIS_DATE_RE = re.compile(
    r"(?i)\b(?:based on|per|according to)\s+(?:the\s+)?(?:clinical\s+study\s+)?protocol"
    r"[^.\n]{0,60}?amendment\s*\d+(?:\.\d+)?\s*[,\s]+dated\s+(" + _DATE_SUB + r")")


@dataclass
class VersionReconciliation:
    protocol_amendment: str = ""
    protocol_date: str = ""
    sap_declared_amendment: str = ""     # the amendment the SAP says it is based on
    sap_date: str = ""
    verdict: str = "UNKNOWN"             # MATCH | MISMATCH | UNKNOWN
    note: str = ""

    def as_row(self) -> dict:
        return {
            "protocol_amendment": self.protocol_amendment,
            "protocol_date": self.protocol_date,
            "sap_declared_amendment": self.sap_declared_amendment,
            "sap_date": self.sap_date,
            "verdict": self.verdict,
            "note": self.note,
        }


def _first(pat: re.Pattern, text: str, group: int = 1) -> str:
    m = pat.search(text or "")
    return (m.group(group) or "").strip() if m else ""


def _date_for_amendment(text: str, amend: str) -> str:
    """The date tied to a SPECIFIC amendment id, read from the title-page history row
    'Amendment <id> (...): <date>' (or the reverse order), not just the first date on the page."""
    if not amend:
        return ""
    aid = re.escape(amend)
    # Allow a SHORT cross-line span: a title-page history row often puts the amendment id and its date
    # in adjacent table cells ("Amendment 4.1 (EU only):\n17 January 2025"), so [\s\S]{0,45}? (not
    # [^\n]) is needed, bounded tightly so a neighbouring row's date cannot win.
    for pat in (re.compile(r"(?i)amendment\s*" + aid + r"\b[\s\S]{0,45}?(" + _DATE_SUB + r")"),
                re.compile(r"(?i)(" + _DATE_SUB + r")[\s\S]{0,20}?amendment\s*" + aid + r"\b")):
        m = pat.search(text or "")
        if m:
            return m.group(1).strip()
    return ""


def _amendment_and_date(text: str) -> tuple[str, str]:
    """The DOCUMENT'S OWN amendment id and its date. Prefers the self-identifier that repeats in the
    running header ('Protocol Amendment 4.1') -- taken as the MOST FREQUENT such match so a one-off
    amendment-history row on the title page cannot win -- then ties the date to that amendment."""
    text = text or ""
    doc_hits = _DOC_AMEND_RE.findall(text)
    amend = ""
    if doc_hits:
        amend = max(set(doc_hits), key=doc_hits.count)   # dominant running-header self-identifier
    else:
        m = _AMEND_RE.search(text) or _VERSION_RE.search(text)
        amend = (m.group(1) if m else "") or ""
    date = _date_for_amendment(text, amend)
    if not date:                                          # fallback: first date near first mention
        m = _AMEND_RE.search(text) or _VERSION_RE.search(text)
        if m:
            date = _first(_DATE_RE, text[max(0, m.start() - 120): m.end() + 120], 1)
    if not date:
        date = _first(_DATE_RE, text, 1)
    return amend, date


def reconcile(protocol_text: str, sap_text: str) -> "VersionReconciliation":
    """Record the protocol's amendment/date and the amendment the SAP declares as its basis, and
    flag a mismatch. A mismatch is NOT an error — it is a conflict to preserve for review (a SAP based
    on Amendment 4 must not be assumed to incorporate every Amendment 4.1 provision)."""
    p_amend, p_date = _amendment_and_date(protocol_text)
    s_basis = _first(_SAP_BASIS_RE, sap_text or "")
    # The date the SAP declares for its protocol basis ("...amendment 4, dated 15 January 2025"),
    # NOT the SAP's own issue date. Fall back to the basis amendment's title-page date if present.
    s_date = _first(_SAP_BASIS_DATE_RE, sap_text or "")
    s_amend_fallback, _ = _amendment_and_date(sap_text or "")
    sap_declared = s_basis or s_amend_fallback
    if not s_date and sap_declared:
        s_date = _date_for_amendment(sap_text or "", sap_declared)

    r = VersionReconciliation(
        protocol_amendment=p_amend, protocol_date=p_date,
        sap_declared_amendment=sap_declared, sap_date=s_date)

    if not p_amend or not sap_declared:
        r.verdict = "UNKNOWN"
        r.note = ("Could not read both a protocol amendment and the SAP's declared protocol basis; "
                  "record manually and verify the SAP's applicable protocol version.")
        return r

    if p_amend == sap_declared:
        r.verdict = "MATCH"
        r.note = f"SAP basis (Amendment {sap_declared}) matches the protocol component (Amendment {p_amend})."
    else:
        r.verdict = "MISMATCH"
        r.note = (
            f"SAP declares it is based on Amendment {sap_declared}"
            + (f" ({s_date})" if s_date else "")
            + f", but the protocol component is Amendment {p_amend}"
            + (f" ({p_date})" if p_date else "")
            + ". Do NOT assume the SAP incorporates every change in the later amendment; "
              "reconcile endpoint/population/analysis provisions against the applicable versions "
              "before using SAP statements as the planned-analysis basis.")
    return r
