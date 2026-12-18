"""Rewrite or remove protocol-only 'Section N…' cross-refs in CSR narrative prose.

Protocol section numbers (e.g. Section 6.2, Section 4.1) often appear in lifted text
but the CSR uses ICH E3 numbering (Section 9.1, Section 7, …). Map the common
protocol top-level blocks to CSR; refs that still target no CSR subsection lose the
pointer phrase only, preserving the rest of the sentence.
"""
from __future__ import annotations

import re

# Protocol top-level section -> CSR prefix (suffix sub-numbers are kept).
_PROTO_TOP_CSR: dict[str, str] = {
    "4": "7",
    "5": "8",
    "6": "9",
    "7": "9.3",
    "8": "10",
    "9": "11",
    "10": "12",
    "12": "9.7",
}

# CSR tops that should stay verbatim when cited (not protocol renumber targets).
_CSR_NATIVE_TOPS = frozenset(str(i) for i in range(1, 17))

# Authoritative set of section numbers that actually exist in the CSR template (populated at
# export time from the open Word document's list numbering). When known, a native-top citation is
# kept ONLY if it corresponds to a real CSR section (itself, or an ancestor of one); otherwise it
# is a dangling protocol reference (e.g. Section 11.8, 11.11, 11.4.1 -- the CSR §11 only has
# 11.2/11.3/11.5) and the pointer is dropped. When unknown (set never populated), behaviour is
# unchanged: native-top refs are kept verbatim.
_VALID_CSR_SECTIONS: frozenset[str] = frozenset()


def set_valid_csr_sections(numbers) -> None:
    """Register the real CSR section numbers (strings like '11.5', '12.2.1') read from the template.
    Pass an empty/None collection to clear (disables template-aware dropping)."""
    global _VALID_CSR_SECTIONS
    _VALID_CSR_SECTIONS = frozenset(
        str(n).strip().rstrip(".") for n in (numbers or []) if str(n).strip())


def _ref_in_csr(num: str) -> bool:
    """True when `num` matches a real CSR section: the number itself, or an ancestor of one
    (e.g. '11' when '11.2' exists). Deeper dangling refs under a real parent are NOT matched."""
    num = (num or "").strip().rstrip(".")
    if not num or not _VALID_CSR_SECTIONS:
        return True                                   # no template knowledge -> don't drop
    if num in _VALID_CSR_SECTIONS:
        return True
    pfx = num + "."
    return any(s.startswith(pfx) for s in _VALID_CSR_SECTIONS)

_SECTION_REF_RE = re.compile(
    r"(?i)\b(?:Section|Sec\.)\s+(\d+(?:\.\d+)*\.?\d*)\b"
)

_PTR_LEAD_RE = re.compile(
    r"(?i)(?:\s*(?:[,;]\s*)?(?:\(?\s*)?"
    r"(?:see|refer to|referring to|"
    r"as (?:described|detailed|outlined|specified|presented|defined|pre-?defined) in|"
    r"(?:is|are|was|were) (?:presented|described|detailed|given|provided|summari[sz]ed|"
    r"outlined|specified|defined|pre-?defined|listed|shown|reported)? ?in|"
    r"presented in|provided in|given in|discussed in|summarized in|summarised in|"
    # bare trailing prepositions, so dropping a dangling ref does not leave "...schedule in." /
    # "...analysis is in." -- only consumed when the ref sits immediately after (tail-empty test).
    r"within|in|at|under|per|following|outlined in|specified in|defined in|pre-?defined in)"
    r"\s+(?:the\s+)?)"
)

_TRAIL_SECTION_ONLY = re.compile(
    r"(?i)\s*\(\s*(?:Section|Sec\.)\s+\d+(?:\.\d+)*\.?\s*\)"
)

_PROTO_CTX_RE = re.compile(r"(?i)\b(?:of|in)\s+the\s+protocol\b")


def _proto_num_to_csr(num: str) -> str | None:
    num = (num or "").strip().rstrip(".")
    if not num:
        return None
    parts = num.split(".")
    top = parts[0]
    if top not in _PROTO_TOP_CSR:
        return None
    csr_top = _PROTO_TOP_CSR[top]
    rest = parts[1:]
    if not rest:
        return csr_top
    if "." in csr_top:
        return csr_top + "." + ".".join(rest)
    return csr_top + "." + ".".join(rest)


def _csr_section_plausible(csr_num: str) -> bool:
    top = (csr_num or "").split(".")[0]
    return top in _CSR_NATIVE_TOPS


# ICH E3 CSRs do not nest sections beyond ~3 levels (e.g. 12.2.1). A citation with 4+ dotted
# levels (e.g. 11.1.2.3.1.1, 11.2.3.3.1) is therefore a leftover PROTOCOL cross-reference that has
# no corresponding CSR section -- the pointer is dropped rather than printed as a dead reference.
_MAX_CSR_DEPTH = 3


def _too_deep_for_csr(num: str) -> bool:
    return len((num or "").strip().rstrip(".").split(".")) > _MAX_CSR_DEPTH


def _resolve_section_number(raw: str, *, proto_context: bool) -> str | None:
    """Return CSR section number to keep, or None to drop the reference."""
    raw = (raw or "").strip().rstrip(".")
    if not raw:
        return None
    # A deeply nested citation is a protocol-only reference with no CSR target -> drop it.
    if _too_deep_for_csr(raw):
        return None
    top = raw.split(".")[0]
    if proto_context:
        csr = _proto_num_to_csr(raw)
        if csr and _csr_section_plausible(csr) and not _too_deep_for_csr(csr):
            return csr
        return None
    # No explicit protocol context: a bare "Section N" is ambiguous. Every protocol top (4-10, 12)
    # is ALSO a valid CSR top, so remapping here would CORRUPT genuine CSR self-references --
    # e.g. "Section 9.5.1" (Schedule of Assessments) -> "11.5.1", "Section 12.4" (Deaths) ->
    # "9.7.4". Keep native CSR references verbatim; only an explicit "...of the protocol" phrase
    # (proto_context) licenses the protocol->CSR renumber above.
    if top in _CSR_NATIVE_TOPS:
        # If the real CSR section set is known, a native-top ref that matches NO actual CSR
        # section is a dangling protocol reference (e.g. 11.8, 11.11, 11.4.1) -> drop the pointer.
        if not _ref_in_csr(raw):
            return None
        return raw
    return None


def _strip_pointer_before(text: str, start: int) -> int:
    """If a 'see Section …' lead sits immediately before index `start`, return its start offset."""
    pre = text[:start]
    m = None
    for m in _PTR_LEAD_RE.finditer(pre):
        pass
    if not m:
        return start
    tail = pre[m.end() :]
    if tail.strip():
        return start
    return m.start()


def scrub_protocol_section_refs(text: str) -> str:
    if not (text or "").strip():
        return text or ""

    proto_context = bool(_PROTO_CTX_RE.search(text))
    out = text
    # Process right-to-left so index offsets stay valid.
    matches = list(_SECTION_REF_RE.finditer(out))
    for m in reversed(matches):
        raw = m.group(1).rstrip(".")
        resolved = _resolve_section_number(raw, proto_context=proto_context)
        if resolved:
            repl = f"Section {resolved}"
            out = out[: m.start()] + repl + out[m.end() :]
            continue
        rm_start = _strip_pointer_before(out, m.start())
        out = out[:rm_start] + out[m.end() :]

    out = _TRAIL_SECTION_ONLY.sub("", out)
    out = re.sub(r"(?m)^\s*Home subsection:\s*§?[\d.]+\s+[^\n]*\n?", "", out)
    # Collapse only HORIZONTAL whitespace runs -- never newlines. A blanket `\s{2,}` here flattened
    # every paragraph/line break (\n\n and \n) into a single space, which merged a markdown table
    # into the prose before it so the downstream table detector (block must start with "|") never
    # fired and the table leaked as literal pipes (e.g. the §9.4.2 investigational-product table).
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"[ \t]+([,.;])", r"\1", out)
    out = re.sub(r"\(\s*\)", "", out)
    # A sentence that was NOTHING but a now-dropped reference collapses to a stray period --
    # remove the orphan so it does not read as an empty bullet/sentence.
    out = re.sub(r"(?<=[.!?])\s+\.(?=\s|$)", "", out)     # "...done. ." -> "...done."
    out = re.sub(r"(?m)^\s*\.\s*$", "", out)              # a line that is just "."
    out = re.sub(r"^\s*\.\s+", "", out)                   # leading orphan period
    out = re.sub(r"\n{3,}", "\n\n", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()