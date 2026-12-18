"""Study-identity gate for §9.5 narrative and figures (separate from the study library).

Wraps `study_context.validate_source_identity` (UNCHANGED) and adds a local check for a
MULTI-SEGMENT study code — letter-digit-WORD[-digit], e.g. `A-101-WART-303` — which the base
label-anchored detector can miss when the code has a single-letter drug prefix and no
'Study'/'Protocol' label. The multi-segment shape is distinctive enough to flag as a foreign
study identifier, while deliberately EXCLUDING `ISO-14155`, `COVID-19` and device models
(no WORD segment between digit groups), so an on-study block that merely cites a standard,
disease or device is never rejected. Identity-based, never a keyword blacklist.

This module lives outside `study_context.py` on purpose: the study library is left untouched.
"""

from __future__ import annotations

import re
from csr_exc import swallow

# letter(s)-digits-WORD[-digits], e.g. A-101-WART-303 / ABC-12-EXT-1. Requires an alphabetic
# segment BETWEEN two number groups (or after the first), which excludes ISO-14155, COVID-19 and
# device models like XYZ-200.
_MULTISEG_CODE_RE = re.compile(r"\b([A-Za-z]{1,6}-\d{1,4}-[A-Za-z]{2,14}(?:-\d{1,4})?)\b")


def _core(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _foreign_population_allowed() -> bool:
    """CSR_ALLOW_FOREIGN_POPULATION=1 -> the study-identity gate is OFF everywhere it is consulted
    (figures, §11/§9.5 routing, etc.), so a foreign/cross-study package is populated AS-IS. Mirrors
    the bypass fill_template already applies to §12 routing, so the UI build and the script build
    produce the SAME output."""
    import os
    return os.environ.get("CSR_ALLOW_FOREIGN_POPULATION", "0").strip().lower() in (
        "1", "true", "yes", "on")


def accepted(text: str, study_ctx) -> bool:
    """True when `text` may belong to the target study; False when it carries an explicit foreign
    study identifier. Accepts everything when the target identity is unknown (no over-blocking)."""
    if _foreign_population_allowed():                      # testing bypass: no identity gating
        return True
    if study_ctx is None or not getattr(study_ctx, "known", False):
        return True
    try:
        import study_context as _sc
        if not _sc.validate_source_identity(text or "", study_ctx).accepted:
            return False                                  # base gate already rejected it
    except Exception as _csr_exc:
        swallow(_csr_exc, "study_gate")
    # local multi-segment foreign-code check
    try:
        cores = set(getattr(study_ctx, "id_cores", set()) or set())
    except Exception:
        cores = set()
    if not cores:
        return True
    for m in _MULTISEG_CODE_RE.finditer(text or ""):
        c = _core(m.group(1))
        if len(c) < 4:
            continue
        # foreign only if this code matches NONE of the target's id cores
        if not any(c == tc or c in tc or tc in c for tc in cores):
            return False
    return True
