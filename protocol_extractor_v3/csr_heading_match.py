"""Conservative heading match for retrieval.

Original Word text, numbers, and order stay unchanged. A heading is repaired
only when its compact text equals exactly one known template heading for the
same number. Compact text ignores case, whitespace, and punctuation. It is not
a similarity score.
"""
from __future__ import annotations

import re

_LEADING_NUMBER = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s*")


def compact_heading(text: str) -> str:
    body = _LEADING_NUMBER.sub("", text or "")
    return re.sub(r"[^a-z0-9]+", "", body.casefold())


def match_heading(observed_text: str, observed_number: str, catalog: list[dict]) -> dict:
    """Return the matching key used for retrieval and the reason it was chosen."""
    observed_compact = compact_heading(observed_text)
    hits = []
    for row in catalog:
        title = row.get("heading_text") or ""
        if observed_compact and compact_heading(title) == observed_compact:
            hits.append(row)
    numbered = [row for row in hits if str(row.get("heading_number") or "") == str(observed_number or "")]
    if len(numbered) == 1:
        title = numbered[0].get("heading_text") or observed_text
        changed = compact_heading(title) == observed_compact and _spaced(title) != _spaced(observed_text)
        return {
            "matching_key": title,
            "confidence": "NUMBER_AND_COMPACT" if changed else "UNCHANGED",
            "rationale": "The Word number and compact heading text identify one template heading." if changed
            else "The heading text already matches the template heading.",
            "ambiguous": False,
            "candidates": [],
        }
    if len(hits) == 1 and not str(observed_number or ""):
        title = hits[0].get("heading_text") or observed_text
        return {
            "matching_key": title,
            "confidence": "COMPACT_ONLY",
            "rationale": "The heading has no Word number and its compact text identifies one template heading.",
            "ambiguous": False,
            "candidates": [],
        }
    if len(hits) > 1:
        return {
            "matching_key": observed_text,
            "confidence": "AMBIGUOUS",
            "rationale": "More than one template heading has this compact text. The original heading was kept.",
            "ambiguous": True,
            "candidates": [row.get("heading_text") or "" for row in hits],
        }
    return {
        "matching_key": observed_text,
        "confidence": "UNMATCHED",
        "rationale": "No template heading has the same number and compact text.",
        "ambiguous": False,
        "candidates": [],
    }


def template_catalog() -> list[dict]:
    """Spaced headings previously read from the regulatory template."""
    import csr_contract_coverage as coverage
    return [
        {"heading_number": str(row[0]), "heading_text": row[1]}
        for row in coverage.EXPORTER_TEMPLATE_HEADINGS
    ]


def _spaced(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").casefold()).split())


_PERCENT = re.compile(r"(\d+)\s*/\s*(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)")


def percentage_conflicts(text: str) -> list[str]:
    """A stated n/d (p%) must equal p within 0.05 percentage points."""
    findings = []
    for numerator, denominator, percent in _PERCENT.findall(text or ""):
        den = int(denominator)
        if den == 0:
            findings.append(f"{numerator}/{denominator} has a zero denominator")
            continue
        expected = int(numerator) / den * 100
        if abs(expected - float(percent)) > 0.05:
            findings.append(f"{numerator}/{denominator} is not {percent}%")
    return findings
