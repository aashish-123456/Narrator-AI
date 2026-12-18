"""Protocol document dates for CSR cover / title page (not conduct dates)."""
from __future__ import annotations

import re

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_DD_MON_YYYY = rf"\d{{1,2}}-{_MONTH}-\d{{4}}"
_DATE_PATTERNS = [
    _DD_MON_YYYY,
    rf"\d{{1,2}}\s+{_MONTH}\.?\s+\d{{4}}",
    rf"{_MONTH}\.?\s+\d{{1,2}},?\s+\d{{4}}",
    r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}",
    r"\d{4}-\d{2}-\d{2}",
]
_DATE_CAPTURE = "(?:" + "|".join(f"(?:{p})" for p in _DATE_PATTERNS) + ")"

# Labeled fields on sponsor title pages (e.g. GSK "Approval Date:").
_LABELED_DATE = re.compile(
    r"(?:approval\s+date|protocol\s+date|date\s+of\s+protocol|version\s+date|document\s+date)"
    r"\s*[:\-]?\s*(" + _DATE_CAPTURE + r")",
    re.IGNORECASE,
)

_MONTH_FULL = {
    "jan": "January", "feb": "February", "mar": "March", "apr": "April",
    "may": "May", "jun": "June", "jul": "July", "aug": "August",
    "sep": "September", "oct": "October", "nov": "November", "dec": "December",
}


def format_protocol_date_display(raw: str) -> str:
    """Human-readable CSR cover date (e.g. 06-DEC-2021 → 06 December 2021)."""
    s = (raw or "").strip()
    if not s:
        return s
    m = re.match(rf"(\d{{1,2}})-({_MONTH})-(\d{{4}})\b", s, re.IGNORECASE)
    if m:
        mon = _MONTH_FULL.get(m.group(2).lower()[:3], m.group(2))
        return f"{int(m.group(1)):02d} {mon} {m.group(3)}"
    m = re.match(rf"(\d{{1,2}})\s+({_MONTH})\.?\s+(\d{{4}})\b", s, re.IGNORECASE)
    if m:
        mon = _MONTH_FULL.get(m.group(2).lower()[:3], m.group(2))
        return f"{int(m.group(1))} {mon} {m.group(3)}"
    return s


def extract_protocol_date(text: str, *, max_chars: int = 12000) -> str:
    """Best protocol release/approval date from title-page front matter."""
    head = (text or "")[:max_chars]
    m = _LABELED_DATE.search(head)
    if m:
        return format_protocol_date_display(m.group(1))
    versioned = re.search(
        r"\bversion\s+\d+(?:\.\d+)?\s*,\s*(\d{1,2})[.](\d{1,2})[.](\d{4})\b",
        head, re.IGNORECASE)
    if versioned:
        day, month, year = (int(versioned.group(i)) for i in (1, 2, 3))
        if 1 <= day <= 31 and 1 <= month <= 12:
            mon = list(_MONTH_FULL.values())[month - 1]
            return f"{day:02d} {mon} {year}"
    for cue in (r"dated\s*[:\-]?\s*", r"\bdate\s*[:\-]?\s*"):
        for pat in _DATE_PATTERNS:
            m = re.search(cue + f"({pat})", head, re.IGNORECASE)
            if m:
                return format_protocol_date_display(m.group(1))
    return ""
