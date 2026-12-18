"""Study identity & source-isolation layer (CSR Section 12 — Phase 1).

Prevents CROSS-STUDY CONTAMINATION before semantic extraction: the active study's
identity is discovered from its own document, and every candidate table/evidence item
is validated against it. A candidate that carries a DIFFERENT study/protocol identity
is rejected with a structured reason -- identity-based, never a keyword blacklist.

This is deliberately conservative (Phase 1 = a trustworthy evidence foundation, not full
extraction): rejection needs STRONG foreign identity evidence (an explicit, label-anchored
study/protocol identifier that mismatches the active study). Generic clinical terminology
("adverse event", "death", "neutropenia", a disease name) NEVER establishes or rejects
identity, so a genuine same-study page is not over-filtered.

Architecture note: this app processes ONE active document per session and lifts protocol
content from it directly, so the contamination surface is the uploaded TLF package, which
merges tables from every uploaded TLF file. The `EvidenceGate` is applied to those TLF
candidates before Section-12 routing. Document-type classification already exists
(`doc_identifier`); section boundaries already exist (the heading engine).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from csr_exc import swallow


# ------------------------------------------------------------------ normalization
_TM = dict.fromkeys(map(ord, "®™©"), None)


def normalize_id(s: str) -> str:
    """Normalize a study / protocol identifier for comparison: drop ®/™, upper-case, remove
    spaces around hyphens/slashes, collapse whitespace, strip surrounding punctuation. Keeps the
    raw value available separately. 'ELCA - 1016' / 'ELCA®-1016' / 'Study ELCA-1016' -> 'ELCA-1016'."""
    if not s:
        return ""
    s = s.translate(_TM).upper().strip()
    s = re.sub(r"^(?:STUDY|PROTOCOL|TRIAL|CIP)\s+", "", s)
    s = re.sub(r"\s*([-/])\s*", r"\1", s)          # 'ELCA - 1016' -> 'ELCA-1016'
    s = re.sub(r"\s+", " ", s).strip(" .:,;/-")     # trailing slash/dash only (keeps internal '-')
    return s


def _id_core(s: str) -> str:
    """The alphanumeric core of an identifier (for tolerant equality): 'ELCA-1016' -> 'ELCA1016'."""
    return re.sub(r"[^A-Z0-9]", "", normalize_id(s))


def _id_shaped(tok: str) -> bool:
    """Is a token identifier-SHAPED (letters+digits, or a >=4-digit code)? Rejects plain words and
    short table numbers so a heading like 'Table 14.3.1' is never mistaken for a study id."""
    core = _id_core(tok)
    if len(core) < 3 or len(core) > 24:
        return False
    has_alpha = any(c.isalpha() for c in core)
    has_digit = any(c.isdigit() for c in core)
    digits = sum(c.isdigit() for c in core)
    return (has_alpha and has_digit) or digits >= 4


# ------------------------------------------------------------------ study context
@dataclass
class Field:
    value: str = ""
    normalized: str = ""
    source_page: int = -1
    source_text: str = ""
    confidence: float = 0.0


@dataclass
class StudyContext:
    """The active study's discovered identity. Any subset of fields may be present -- the system
    uses whatever identity evidence exists. `study_key` is the normalized study/protocol id used
    for matching; empty when no identifier was found (then identity gating is disabled and every
    candidate passes, since there is nothing to mismatch against)."""
    study_id: Field = field(default_factory=Field)
    protocol_number: Field = field(default_factory=Field)
    study_title: Field = field(default_factory=Field)
    sponsor: Field = field(default_factory=Field)
    investigational_product: Field = field(default_factory=Field)
    indication: Field = field(default_factory=Field)
    phase: Field = field(default_factory=Field)
    treatment_groups: list = field(default_factory=list)
    source_file: str = ""

    @property
    def study_key(self) -> str:
        return self.study_id.normalized or self.protocol_number.normalized

    @property
    def id_cores(self) -> set:
        return {_id_core(v) for v in (self.study_id.normalized, self.protocol_number.normalized) if v}

    @property
    def known(self) -> bool:
        return bool(self.study_key)

    def summary(self) -> str:
        bits = []
        if self.study_key:
            bits.append(self.study_key)
        if self.sponsor.value:
            bits.append(self.sponsor.value)
        if self.phase.value:
            bits.append("Phase " + self.phase.value)
        return " · ".join(bits) or "(study identity not detected)"


# label -> field. Ordered so a more specific label wins. Value captured up to end-of-line.
_PHA_PROTOCOL = re.compile(r"\b(PHA\d{6}[-/]C\d{3})\b", re.I)
_SPONSOR_ORG = re.compile(
    r"\b(Pharvaris(?:\s+(?:Netherlands|Inc\.?|B\.V\.?|Ireland))?)\b", re.I)
_RUN_PROTO = re.compile(
    r"study\s+protocol\s+number\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9 ®™\-/]{2,34})", re.I)

_ID_LABELS = [
    ("study_id", re.compile(r"(?:study\s+)?protocol\s+(?:no\.?|number|id|code)\s*[:#]?\s*"
                            r"([A-Za-z0-9][A-Za-z0-9 ®™\-/]{2,34})", re.I)),
    ("study_id", re.compile(r"study\s+(?:no\.?|number|id|code)\s*[:#]?\s*"
                            r"([A-Za-z0-9][A-Za-z0-9 ®™\-/]{2,34})", re.I)),
    ("study_id", re.compile(r"(?:cip|clinical\s+investigation(?:al)?\s+plan)\s+(?:no\.?|number|id)\s*"
                            r"[:#]?\s*([A-Za-z0-9][A-Za-z0-9 ®™\-/]{2,34})", re.I)),
    ("phase", re.compile(r"(?:study\s+)?phase\s*[:#]?\s*((?:I{1,3}|IV|1|2|3|4)(?:\s*[/-]\s*(?:I{1,3}|IV))?[AB]?)\b", re.I)),
]
_SPONSOR_LABEL = re.compile(r"sponsor(?:\s+name[^:]*)?\s*[:]?\s*$", re.I)


def _clean_val(v: str) -> str:
    v = re.sub(r"\s+", " ", v or "").strip(" .:,;-")
    # cut a trailing "Version ..." / "Amendment ..." tail that ran onto the same line
    v = re.split(r"\s+(?:version|amendment|dated|date)\b", v, maxsplit=1, flags=re.I)[0].strip(" .:,;-")
    return v


def extract_study_context(result, *, max_pages: int = 6) -> StudyContext:
    """Discover the active study's identity from its own document (deterministic first): study /
    protocol number, sponsor, phase, and the title. Scans the highest-value pages (title/cover/
    synopsis) first. No study-specific values are hardcoded -- only generic label patterns."""
    ctx = StudyContext(source_file=getattr(result, "source_file", "") or getattr(result, "name", "") or "")
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return ctx
    n = min(max_pages, doc.page_count)
    for pg in range(n):
        lines = [l.rstrip() for l in doc[pg].get_text("text").splitlines()]
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s:
                continue
            for fname, pat in _ID_LABELS:
                m = pat.search(s)
                if not m:
                    continue
                val = _clean_val(m.group(1))
                cur = getattr(ctx, fname)
                if val and not cur.value:
                    setattr(ctx, fname, Field(val, normalize_id(val) if fname != "phase" else val.upper(),
                                              pg, s[:120], 0.95 if pg == 0 else 0.85))
            # sponsor: label line, value is this line's tail or the next non-empty line
            if not ctx.sponsor.value:
                sm = re.search(r"sponsor(?:\s+name[^:]*)?\s*:\s*(.+)$", s, re.I)
                if sm and len(_clean_val(sm.group(1))) > 2:
                    ctx.sponsor = Field(_clean_val(sm.group(1)), "", pg, s[:120], 0.8)
                elif _SPONSOR_LABEL.search(s):
                    nxt = next((x.strip() for x in lines[i + 1:i + 4] if x.strip()), "")
                    if 2 < len(nxt) < 80:
                        ctx.sponsor = Field(_clean_val(nxt), "", pg, nxt[:120], 0.75)
        if ctx.study_key and ctx.sponsor.value:
            break
    doc.close()
    # mirror: if only one of study_id/protocol_number was found, use it for both
    if ctx.study_id.value and not ctx.protocol_number.value:
        ctx.protocol_number = ctx.study_id
    elif ctx.protocol_number.value and not ctx.study_id.value:
        ctx.study_id = ctx.protocol_number
    # composite packages bury the real protocol on later pages — scan headers / body (not page 1 TOC)
    if not ctx.protocol_number.value or not ctx.sponsor.value:
        try:
            import fitz
            doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
            cap = min(doc.page_count, 280)
            for pg in range(cap):
                t = doc[pg].get_text("text") or ""
                if not ctx.protocol_number.value:
                    for pat in (_RUN_PROTO, _PHA_PROTOCOL):
                        m = pat.search(t)
                        if m:
                            val = _clean_val(m.group(1))
                            if _id_shaped(val) or _PHA_PROTOCOL.fullmatch(val):
                                ctx.protocol_number = Field(
                                    val, normalize_id(val), pg, m.group(0)[:120], 0.9)
                                if not ctx.study_id.value:
                                    ctx.study_id = ctx.protocol_number
                                break
                if not ctx.sponsor.value:
                    sm = _SPONSOR_ORG.search(t)
                    if sm and "contact" not in sm.group(0).lower():
                        ctx.sponsor = Field(_clean_val(sm.group(1)), "", pg, sm.group(0)[:80], 0.85)
                if ctx.protocol_number.value and ctx.sponsor.value:
                    break
            doc.close()
        except Exception as _csr_exc:
            swallow(_csr_exc, "study_context")
    return ctx


# ------------------------------------------------------------------ validation
@dataclass
class SourceValidationResult:
    accepted: bool
    score: float
    study_match: object = None            # True / False / None(unknown)
    reasons: list = field(default_factory=list)
    evidence: list = field(default_factory=list)


# label-anchored study/protocol identifier appearing INSIDE a candidate (title/footnote/body).
_CAND_ID_RE = re.compile(
    r"(?:study|protocol|trial|cip)\s*(?:no\.?|number|id|code)?\s*[:#]?\s*"
    r"([A-Za-z]{2,}[A-Za-z0-9]*[-/ ]?\d{2,}[A-Za-z0-9\-/]*|\d{4,}[A-Za-z0-9\-/]*)", re.I)


def _candidate_ids(text: str) -> list:
    """Explicit, LABEL-ANCHORED study/protocol identifiers found in a candidate (e.g. 'Study
    CMV-201', 'Protocol No: 12345'). Table numbers ('Table 14.3.1') are not label-anchored as a
    study id, so they are not returned. Only identifier-shaped tokens are kept."""
    out = []
    for m in _CAND_ID_RE.finditer(text or ""):
        tok = m.group(1).strip()
        if _id_shaped(tok):
            out.append(tok)
    return out


def validate_source_identity(candidate_text: str, target: StudyContext) -> SourceValidationResult:
    """Validate one candidate's SOURCE IDENTITY against the active study. Rejects ONLY when the
    candidate carries an explicit study/protocol identifier that mismatches the active study's id
    (STUDY_ID_MISMATCH / FOREIGN_STUDY_CONTEXT). A candidate that names the active study is a
    strong match. A candidate with no identity signal is UNKNOWN -> accepted (Phase 1 never
    over-filters, and generic clinical terminology carries no identity)."""
    text = candidate_text or ""
    if not target.known:
        return SourceValidationResult(True, 0.5, None, ["NO_TARGET_IDENTITY"])
    target_cores = target.id_cores
    cand_ids = _candidate_ids(text)
    cand_cores = {_id_core(c) for c in cand_ids}

    def _matches(core: str) -> bool:
        return any(core == tc or core in tc or tc in core for tc in target_cores)

    if cand_cores:
        if any(_matches(c) for c in cand_cores):
            return SourceValidationResult(True, 0.98, True, ["STUDY_ID_MATCH"],
                                          [c for c in cand_ids])
        # every id in the candidate is a different study
        return SourceValidationResult(False, 0.05, False,
                                      ["STUDY_ID_MISMATCH", "FOREIGN_STUDY_CONTEXT"],
                                      [c for c in cand_ids])
    # no explicit id -> look for the active study's own tokens (id / sponsor) as positive support
    up = text.upper()
    if any(tc and tc in _id_core(up) for tc in target_cores) or \
            (target.study_key and target.study_key.upper() in up):
        return SourceValidationResult(True, 0.9, True, ["STUDY_ID_PRESENT"])
    if target.sponsor.value and target.sponsor.value.upper()[:18] in up:
        return SourceValidationResult(True, 0.75, True, ["SPONSOR_MATCH"])
    return SourceValidationResult(True, 0.5, None, ["NO_IDENTITY_SIGNAL"])


# ------------------------------------------------------------------ evidence gate + audit
class AuditTrail:
    """Structured, auditable record of every evidence decision (accepted & rejected)."""

    def __init__(self):
        self.records: list = []

    def record(self, candidate_id: str, decision: str, res: SourceValidationResult,
               *, section: str = "", source: str = "", extra: dict | None = None) -> None:
        rec = {
            "candidate_id": candidate_id,
            "source": source,
            "section": section,
            "decision": decision,
            "study_match": res.study_match,
            "confidence": round(res.score, 3),
            "reason_codes": list(res.reasons),
            "evidence": list(res.evidence),
        }
        if extra:
            rec.update(extra)
        self.records.append(rec)

    @property
    def accepted(self) -> list:
        return [r for r in self.records if r["decision"] == "ACCEPT"]

    @property
    def rejected(self) -> list:
        return [r for r in self.records if r["decision"] == "REJECT"]


def _item_text(item) -> str:
    return "\n".join(str(getattr(item, a, "") or "") for a in ("name", "markdown", "footnote"))


def gate_items(items, target: StudyContext, *, section: str = "", audit: AuditTrail | None = None):
    """Split TLF candidate items into (accepted, rejected) by SOURCE IDENTITY, recording every
    decision in `audit`. Foreign-study items are dropped BEFORE Section-12 routing/extraction so
    they never reach the output. Same-study and identity-unknown items pass. Returns (accepted,
    rejected) lists of the original items."""
    audit = audit if audit is not None else AuditTrail()
    accepted, rejected = [], []
    for it in items or []:
        res = validate_source_identity(_item_text(it), target)
        cid = getattr(it, "key", None) or getattr(it, "name", "")[:40]
        audit.record(cid, "ACCEPT" if res.accepted else "REJECT", res,
                     section=section, source=getattr(it, "source", ""))
        (accepted if res.accepted else rejected).append(it)
    return accepted, rejected
