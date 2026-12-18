"""Study Package Integrity Gate (P0: cross-study contamination prevention).

A HARD prerequisite that runs at the study-package assembly boundary — BEFORE normal evidence
routing/generation — to guarantee this is impossible:

    Study A Protocol + Study B SAP + Study C TLF  ->  Study A CSR

The Protocol anchors a CANONICAL study identity. Every other uploaded document (SAP, each TLF) is
fingerprinted and classified MATCH / FOREIGN / UNKNOWN / AMBIGUOUS against that canonical identity.
A FOREIGN document (it identifies as another study) quarantines and BLOCKS generation; an UNKNOWN /
AMBIGUOUS one requires review and also blocks until resolved. Nothing foreign ever reaches the
validated Evidence Registry.

STUDY-AGNOSTIC: no study ids, sponsors, drugs or diseases are hardcoded (spec §2). It reuses the
existing identity engine (study_context.extract_study_context + validate_source_identity) — NOT a
weaker second identity system — and adds product/indication CONTRADICTION detection as decisive
negative evidence (spec §23). Deterministic-first (spec §20); GPT-OSS is an optional escalation for
AMBIGUOUS only and is OFF by default (this box is CPU-bound).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from csr_exc import swallow

MATCH = "MATCH"
FOREIGN = "FOREIGN"
UNKNOWN = "UNKNOWN"
AMBIGUOUS = "AMBIGUOUS"
ACCEPTED_FOR_PACKAGE = "ACCEPTED_FOR_PACKAGE"   # UNKNOWN promoted ONLY by explicit human confirmation

VALID = "VALID"
INVALID = "INVALID"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
INCOMPLETE = "INCOMPLETE"

_STOP = {"the", "of", "and", "a", "an", "for", "in", "to", "study", "trial", "clinical", "phase",
         "with", "versus", "vs", "patients", "subjects", "treatment", "therapy", "disease",
         "disorder", "syndrome", "protocol", "investigation", "investigational", "product", "drug",
         "device", "system", "solution", "tablet", "injection", "arm", "group", "placebo"}
# generic clinical/report vocabulary that is NOT distinctive of any one study — excluded from the
# canonical signature terms so contextual matching keys on study-specific terminology only.
_GENERIC = {"adverse", "event", "events", "safety", "efficacy", "endpoint", "endpoints", "primary",
            "secondary", "analysis", "population", "baseline", "visit", "week", "day", "dose",
            "dosing", "serious", "table", "figure", "listing", "summary", "report", "results",
            "result", "number", "total", "mean", "median", "incidence", "assessment", "data",
            "method", "methods", "statistical", "random", "randomized", "randomised", "control",
            "controlled", "sponsor", "site", "sites", "center", "centre", "centres", "subject",
            "enrolled", "screening", "follow", "months", "years", "male", "female", "age", "sex",
            "race", "demographic", "demographics", "criteria", "inclusion", "exclusion", "informed",
            "consent", "ethics", "committee", "objective", "objectives", "variable", "variables"}


def _toks(s: str) -> set:
    return {t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if t and t not in _STOP
            and len(t) > 2}


def _id_core(v: str) -> str:
    try:
        import study_context as sc
        return sc._id_core(v)
    except Exception:
        return re.sub(r"[^a-z0-9]", "", (v or "").lower())


# Generic, label-anchored field extraction (study-agnostic — no study/drug/disease values hardcoded).
# This is broader than study_context's id regex: it also catches identifiers like "A-101-WART-303"
# (one leading letter) that the existing extractor misses, which is why the foreign SAP slipped
# through before.
_ID_LABEL = re.compile(
    r"(?:study|protocol|trial|cip)\s*(?:no\.?|number|id|code)?\s*[:#]\s*"
    r"([A-Za-z0-9][A-Za-z0-9 ®™\-/]{2,34})", re.I)
_ID_INLINE = re.compile(r"\b(?:study|protocol)\s+([A-Za-z0-9]+-[A-Za-z0-9\-]+)\b", re.I)
_PRODUCT_LABEL = re.compile(
    r"(?:investigational\s+(?:product|medicinal\s+product|device)|study\s+(?:drug|device|medication)|"
    r"test\s+(?:product|article)|intervention)\s*[:#]\s*(.+)", re.I)
_INDICATION_LABEL = re.compile(
    r"(?:indication|disease|condition|therapeutic\s+area|(?<!analysis )(?<!study )population)\s*[:#]\s*(.+)", re.I)


def _label_values(text: str, rx) -> list[str]:
    out = []
    for m in rx.finditer(text or ""):
        v = re.sub(r"\s+", " ", m.group(1)).strip(" .:;,")
        # cut a trailing clause that ran onto the same line
        v = re.split(r"\s{2,}|\. ", v)[0].strip(" .:;,")
        if 2 < len(v) < 90:
            out.append(v)
    return out


def _extract_identity(text: str) -> dict:
    """Study-agnostic identity signals from a document's text: id tokens, product, indication."""
    ids = _label_values(text, _ID_LABEL) + [m.group(1) for m in _ID_INLINE.finditer(text or "")]
    ids = [i for i in ids if re.search(r"\d", i)]          # an id token carries a digit
    return {"ids": ids,
            "product": (_label_values(text, _PRODUCT_LABEL) or [""])[0],
            "indication": (_label_values(text, _INDICATION_LABEL) or [""])[0]}


@dataclass
class DocumentFingerprint:
    document_id: str
    filename: str
    source_type: str                       # PROTOCOL | SAP | TLF
    study_id_candidates: list = field(default_factory=list)
    sponsor: str = ""
    product: str = ""
    indication: str = ""
    identity_confidence: float = 0.0
    identity_status: str = UNKNOWN
    matched_fields: list = field(default_factory=list)
    mismatched_fields: list = field(default_factory=list)
    identity_reasons: list = field(default_factory=list)
    content_hash: str = ""

    def row(self) -> dict:
        return {"document_id": self.document_id, "filename": self.filename,
                "source_type": self.source_type, "identity_status": self.identity_status,
                "confidence": round(self.identity_confidence, 3),
                "matched_fields": list(self.matched_fields),
                "mismatched_fields": list(self.mismatched_fields),
                "reasons": list(self.identity_reasons)}


@dataclass
class PackageAssessment:
    package_status: str = INCOMPLETE
    canonical: dict = field(default_factory=dict)
    documents: list = field(default_factory=list)      # DocumentFingerprint
    quarantine: list = field(default_factory=list)      # quarantine records
    present_types: set = field(default_factory=set)
    package_hash: str = ""
    audit: list = field(default_factory=list)
    logical_sources: list = field(default_factory=list)   # LogicalSource (physical->logical views)

    def foreign(self) -> list:
        return [d for d in self.documents if d.identity_status == FOREIGN]

    def review(self) -> list:
        return [d for d in self.documents if d.identity_status in (UNKNOWN, AMBIGUOUS)]

    def accepted(self) -> list:
        return [d for d in self.documents if d.identity_status in (MATCH, ACCEPTED_FOR_PACKAGE)]

    def matched_ids(self) -> set:
        return {d.document_id for d in self.documents if d.identity_status == MATCH}

    def can_generate(self) -> tuple[bool, str]:
        """Hard gate (spec §14): generation is allowed ONLY when the package is VALID."""
        if self.package_status == VALID:
            return True, ""
        if self.package_status == INVALID:
            return False, ("Foreign-study document(s) detected: "
                           + ", ".join(d.filename for d in self.foreign()))
        if self.package_status == REVIEW_REQUIRED:
            return False, ("Document(s) with unresolved study identity require review: "
                           + ", ".join(d.filename for d in self.review()))
        return False, "Study package incomplete — a required source is missing."

    def summary(self) -> dict:
        return {"package_status": self.package_status, "canonical": self.canonical,
                "documents": [d.row() for d in self.documents],
                "logical_sources": [s.row() for s in self.logical_sources],
                "foreign": len(self.foreign()), "review": len(self.review()),
                "present_types": sorted(self.present_types), "package_hash": self.package_hash}


_DOI = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", re.I)


def cover_text(result, max_chars: int = 2500) -> str:
    """First-page text. Identity may be present here when later pages are tables."""
    raw = getattr(result, "pdf_bytes", None)
    if raw:
        try:
            import fitz
            doc = fitz.open(stream=raw, filetype="pdf")
            text = doc[0].get_text("text") if doc.page_count else ""
            doc.close()
            return (text or "")[:max_chars]
        except Exception as _csr_exc:
            swallow(_csr_exc, "study_package_gate")
    return (_result_text(result, max_chars) or "")[:max_chars]


def supplement_dois(text: str) -> set[str]:
    """DOIs printed on a supplement/appendix cover, not citations from the body."""
    head = text or ""
    if not re.search(r"\bsupplement", head, re.I):
        return set()
    return {m.group(0).rstrip(".").lower() for m in _DOI.finditer(head)}


def page_surface(result, password: str = "") -> dict:
    """Describe the PDF text layer without OCR or a model call.

    An encrypted file is reported as password-required or password-rejected.
    A page with an image and no text layer is IMAGE_ONLY. Text already on the
    page stays TEXT even when the page also contains an image.
    """
    report = {"encrypted": False, "authenticated": False, "open_error": "", "pages": []}
    raw = getattr(result, "pdf_bytes", None) or b""
    if not raw:
        report["open_error"] = "NO_BYTES"
        return report
    try:
        import fitz
        document = fitz.open(stream=raw, filetype="pdf")
    except Exception as exc:
        report["open_error"] = type(exc).__name__
        return report
    try:
        if document.needs_pass:
            report["encrypted"] = True
            if not password or not document.authenticate(password):
                report["open_error"] = "PASSWORD_REQUIRED" if not password else "PASSWORD_REJECTED"
                return report
        report["authenticated"] = True
        for index, page in enumerate(document):
            text = (page.get_text("text") or "").strip()
            images = page.get_images(full=True) or []
            if text:
                kind = "TEXT"
            elif images:
                kind = "IMAGE_ONLY"
            else:
                kind = "EMPTY"
            report["pages"].append({
                "page": index + 1,
                "kind": kind,
                "text_characters": len(text),
                "image_count": len(images),
            })
    finally:
        document.close()
    return report


def _record_surface(assessment: PackageAssessment, name: str, result) -> dict:
    surface = page_surface(result)
    if surface["open_error"]:
        action = surface["open_error"] if surface["open_error"] in {"PASSWORD_REQUIRED", "PASSWORD_REJECTED"} else "DOCUMENT_OPEN_FAILED"
        assessment.audit.append({"document": name, "action": action, "reason": surface["open_error"]})
    kinds = {page["kind"] for page in surface["pages"]}
    image_pages = [page["page"] for page in surface["pages"] if page["kind"] == "IMAGE_ONLY"]
    if "IMAGE_ONLY" in kinds and "TEXT" in kinds:
        assessment.audit.append({
            "document": name, "action": "MIXED_TEXT_AND_SCANNED_PAGES", "pages": image_pages,
        })
    elif image_pages:
        assessment.audit.append({
            "document": name, "action": "IMAGE_ONLY_TEXT_LAYER_ABSENT", "pages": image_pages,
        })
    return surface


_PRIMARY_ENDPOINT = re.compile(r"primary endpoint\s*:\s*(.+)", re.I)


def _primary_endpoint(text: str) -> str:
    match = _PRIMARY_ENDPOINT.search(text or "")
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip(" .")


def _result_text(result, max_chars: int = 20000) -> str:
    # prefer the already-extracted regions; fall back to the PDF text layer (robust to result shape)
    try:
        parts = []
        for p in getattr(result, "pages", [])[:8]:
            for r in getattr(p, "regions", []):
                t = getattr(r, "text", "") or ""
                if t:
                    parts.append(t)
            if sum(len(x) for x in parts) > max_chars:
                break
        if parts:
            return "\n".join(parts)[:max_chars]
    except Exception as _csr_exc:
        swallow(_csr_exc, "study_package_gate")
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        txt = "\n".join(doc[i].get_text("text") for i in range(min(8, doc.page_count)))
        doc.close()
        return txt[:max_chars]
    except Exception:
        return ""


def _content_hash(result) -> str:
    try:
        pb = getattr(result, "pdf_bytes", None)
        if pb:
            return hashlib.md5(pb).hexdigest()
    except Exception as _csr_exc:
        swallow(_csr_exc, "study_package_gate")
    return hashlib.md5(_result_text(result, 4000).encode("utf-8", "ignore")).hexdigest()


def canonical_fingerprint(protocol_result) -> dict:
    """Canonical study identity from the Protocol anchor: the existing extractor (study id/sponsor/
    phase) PLUS gate-local label extraction for product/indication and broader id tokens (which
    study_context does not capture)."""
    import study_context as sc
    ctx = sc.extract_study_context(protocol_result)
    text = _result_text(protocol_result)
    fields = _extract_identity(text)
    id_cores = set(ctx.id_cores) | {_id_core(i) for i in fields["ids"] if _id_core(i)}
    # surface a display study id even when study_context missed it but the gate's broader id
    # extraction found one (e.g. the oncology protocol's MED1-202201) — keeps the 🔐 panel and the
    # confirmation records' canonical_study_id correct.
    _disp = ctx.study_id.normalized or ctx.study_id.value or ""
    if not _disp and fields["ids"]:
        _disp = re.sub(r"\s+", " ", fields["ids"][0]).strip()
    return {"study_id": _disp,
            "protocol_number": ctx.protocol_number.normalized or ctx.protocol_number.value or _disp,
            "study_title": ctx.study_title.value, "sponsor": ctx.sponsor.value,
            "investigational_product": ctx.investigational_product.value or fields["product"],
            "indication": ctx.indication.value or fields["indication"], "phase": ctx.phase.value,
            "id_cores": sorted(c for c in id_cores if c),
            "cover_dois": sorted(supplement_dois(cover_text(protocol_result))),
            "_ctx": ctx}


def _contradiction(canon_val: str, doc_val: str) -> bool:
    """True when both sides carry substantive terms that share NO significant token (decisive
    negative evidence, spec §23) — e.g. 'coronary artery disease' vs 'common warts'."""
    a, b = _toks(canon_val), _toks(doc_val)
    if not a or not b:
        return False
    return not (a & b)


def classify_document(canonical: dict, doc_result, *, source_type: str, document_id: str,
                      filename: str) -> DocumentFingerprint:
    """Classify ONE document against the canonical study identity. Deterministic:
    (1) explicit study-id mismatch via validate_source_identity -> FOREIGN (decisive);
    (2) product OR indication contradiction -> FOREIGN (decisive negative evidence);
    (3) positive id/sponsor/product/indication agreement -> MATCH;
    (4) otherwise UNKNOWN (no identity signal)."""
    import study_context as sc
    canon_ctx = canonical.get("_ctx")
    fp = DocumentFingerprint(document_id=document_id, filename=filename,
                             source_type=source_type, content_hash=_content_hash(doc_result))
    text = _result_text(doc_result)
    fields = _extract_identity(text)
    fp.study_id_candidates = list(fields["ids"])
    fp.product = fields["product"]
    fp.indication = fields["indication"]
    try:
        doc_ctx = sc.extract_study_context(doc_result)
        fp.sponsor = doc_ctx.sponsor.value
        for v in (doc_ctx.study_id.normalized, doc_ctx.protocol_number.normalized):
            if v and v not in fp.study_id_candidates:
                fp.study_id_candidates.append(v)
    except Exception as _csr_exc:
        swallow(_csr_exc, "study_package_gate")

    canon_cores = set(canonical.get("id_cores") or [])
    if not canon_cores:
        fp.identity_status = UNKNOWN
        fp.identity_reasons.append("NO_CANONICAL_IDENTITY")
        fp.identity_confidence = 0.3
        return fp

    doc_cores = {_id_core(i) for i in fp.study_id_candidates if _id_core(i)}

    def _core_match(c):
        return any(c == tc or c in tc or tc in c for tc in canon_cores)

    # (1) explicit study-id MISMATCH -> FOREIGN (decisive). Catches A-101-WART-303 vs ELCA-1016.
    if doc_cores and not any(_core_match(c) for c in doc_cores):
        fp.identity_status = FOREIGN
        fp.mismatched_fields.append("study_id")
        fp.identity_reasons.append("STUDY_ID_MISMATCH")
        fp.identity_confidence = 0.97
        return fp

    # (2) decisive contradiction on product / indication (negative evidence > weak positives, §23)
    if _contradiction(canonical.get("investigational_product", ""), fp.product):
        fp.identity_status = FOREIGN
        fp.mismatched_fields.append("investigational_product")
        fp.identity_reasons.append("PRODUCT_MISMATCH")
        fp.identity_confidence = 0.95
        return fp
    if _contradiction(canonical.get("indication", ""), fp.indication):
        fp.identity_status = FOREIGN
        fp.mismatched_fields.append("indication")
        fp.identity_reasons.append("INDICATION_MISMATCH")
        fp.identity_confidence = 0.95
        return fp

    # (3) positive agreement -> MATCH (explicit id core match, or product/indication/sponsor overlap)
    if doc_cores and any(_core_match(c) for c in doc_cores):
        fp.identity_status = MATCH
        fp.matched_fields.append("study_id")
        fp.identity_reasons.append("STUDY_ID_MATCH")
        fp.identity_confidence = 0.95
        return fp
    # secondary deterministic signal from the existing engine
    if canon_ctx is not None and getattr(canon_ctx, "known", False):
        res = sc.validate_source_identity(text, canon_ctx)
        if getattr(res, "study_match", None) is False:
            fp.identity_status = FOREIGN
            fp.mismatched_fields.append("study_id")
            fp.identity_reasons += list(getattr(res, "reasons", [])) + ["STUDY_ID_MISMATCH"]
            fp.identity_confidence = 0.9
            return fp
        if getattr(res, "study_match", None) is True:
            fp.identity_status = MATCH
            fp.matched_fields.append("study_id")
            fp.identity_confidence = float(getattr(res, "confidence", 0.9))
            return fp
    for fld, key, dval in (("investigational_product", "investigational_product", fp.product),
                           ("indication", "indication", fp.indication),
                           ("sponsor", "sponsor", fp.sponsor)):
        cval = canonical.get(key, "")
        if cval and dval and (_toks(cval) & _toks(dval)):
            fp.matched_fields.append(fld)
    if fp.matched_fields:
        fp.identity_status = MATCH
        fp.identity_confidence = 0.8
        fp.identity_reasons.append("CONTEXT_MATCH:" + ",".join(fp.matched_fields))
        return fp

    # A companion supplement can omit the protocol number while repeating the publication
    # cover. The DOI must be on both covers and the word "supplement" must be present; a DOI
    # cited only in the body is not identity. An explicit foreign study id has already returned.
    shared = set(canonical.get("cover_dois") or []) & supplement_dois(cover_text(doc_result))
    if shared and not doc_cores:
        fp.identity_status = MATCH
        fp.matched_fields.append("publication_supplement")
        fp.identity_reasons.append("SHARED_SUPPLEMENT_DOI:" + sorted(shared)[0])
        fp.identity_confidence = 0.9
        return fp

    # NOTE: a frequency-based signature-term "contextual MATCH" for id-less docs was tried and
    # REMOVED as unsafe — on real files it false-matched a foreign (Common Warts) SAP to ELCA on
    # generic report boilerplate ("case, completion, conduct, medical…"). A false-accept is exactly
    # the contamination we must prevent, so an id-less document stays UNKNOWN and is routed to human
    # review (spec §11/§23: never let weak positives override; prefer REVIEW over silent acceptance).
    fp.identity_status = UNKNOWN
    fp.identity_confidence = 0.4
    fp.identity_reasons.append("NO_IDENTITY_SIGNAL")
    return fp


def make_confirmation(canonical_study_id: str, document_hash: str, *, reason: str = "",
                      accepted: bool = True) -> dict:
    """A package/hash-scoped human confirmation record for an id-less (UNKNOWN) document (spec §3).
    It is bound to BOTH the canonical study id AND the exact document content hash — if the document
    changes (new hash) or the study changes, the confirmation no longer applies (spec §4)."""
    import datetime
    return {"canonical_study_id": str(canonical_study_id or ""), "document_hash": str(document_hash),
            "accepted_by_user": bool(accepted), "status": ACCEPTED_FOR_PACKAGE if accepted else FOREIGN,
            "accepted_at": datetime.datetime.now().isoformat(timespec="seconds"), "reason": reason}


def _confirmation_for(confirmations, canonical_study_id: str, document_hash: str) -> dict | None:
    """A confirmation applies ONLY when its canonical study id AND document hash both match — a
    FOREIGN document can never be confirmed (only UNKNOWN/AMBIGUOUS reach this path)."""
    cid = str(canonical_study_id or "")
    for c in (confirmations or []):
        if (str(c.get("document_hash")) == str(document_hash)
                and str(c.get("canonical_study_id") or "") == cid
                and c.get("accepted_by_user")):
            return c
    return None


# ---- logical source segmentation (physical document -> logical source views) ----------------
# PROTOCOL version/amendment identifier + issue date carried in a running header or on a title page.
# Used to detect a bundle that contains MORE THAN ONE version of the same protocol (an original plus
# a later amendment) so the superseded version can be dropped before extraction.
_VER_RE = re.compile(r"(?i)\b(?:protocol\s+)?(version|amendment)\s+(\d+(?:\.\d+)?)")
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_DATE_RE = re.compile(
    r"(?i)\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{4})\b")


_MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
                "September", "October", "November", "December"]


def _date_key(m) -> tuple:
    """(year, month, day) sort key from a `_DATE_RE` match — later date sorts higher."""
    return (int(m.group(3)), _MONTHS.get(m.group(2).lower()[:3], 0), int(m.group(1)))


def _fmt_date_key(dk: tuple) -> str:
    """(year, month, day) -> 'DD Month YYYY' (the CSR cover-date style)."""
    y, mo, d = dk
    return f"{d:02d} {_MONTH_NAMES[mo - 1]} {y}" if 1 <= mo <= 12 else ""


def protocol_cover_date(pdf_bytes: bytes) -> str:
    """The protocol's issue date for the CSR front cover, read from the version/amendment headers
    (e.g. 'Protocol Amendment 4.1 ... 17 January 2025' -> '17 January 2025'). Returns the LATEST such
    date in the protocol region (before any embedded SAP) so a combined file whose front matter is a
    publication supplement — where the normal front-text date scan finds nothing — still yields the
    current protocol's date. Empty when no protocol version header carries a date. Study-agnostic."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return ""
    upto = doc.page_count
    try:
        _stub = type("_S", (), {"pdf_bytes": pdf_bytes, "document_id": "DOC", "pages": []})()
        _sap = next((s for s in detect_embedded_sources(_stub) if s.logical_role == "SAP"), None)
        if _sap is not None:
            upto = max(0, _sap.page_start - 1)
    except Exception:
        upto = doc.page_count
    dates = []
    for i in range(upto):
        head = "\n".join((doc[i].get_text("text") or "").splitlines()[:6])
        if "protocol" not in head.lower() or not _VER_RE.search(head):
            continue
        md = _DATE_RE.search(head)
        if md:
            dates.append(_date_key(md))
    doc.close()
    return _fmt_date_key(max(dates)) if dates else ""


def strip_superseded_protocol_versions(pdf_bytes: bytes):
    """A single physical file sometimes bundles MORE THAN ONE version of the same protocol — an
    original plus a later amendment (e.g. "Protocol, Version 1.0, 03 November 2023" and "Protocol
    Amendment 4.1 ... 17 January 2025"). Only the LATEST version is authoritative; keeping both makes
    §7/§8/§9 and the synopsis retrieve duplicated / stale text. This drops the pages of every
    superseded protocol version and returns (cleaned_bytes, report). Study-agnostic: a version block
    is the span of pages carrying one protocol version/amendment header+date; the block with the
    latest date is kept, the rest removed; the supplement/SAP/TLF (no protocol version header) are
    untouched. No-op (returns the original bytes) when fewer than two versions are present."""
    out, report = _select_protocol_version(pdf_bytes, keep="latest")
    return out, report


def _protocol_region_end(doc, pdf_bytes, sap_start: int | None = None) -> int:
    """Last page index (0-based, inclusive) of the protocol region before embedded SAP."""
    n = doc.page_count
    upto = sap_start if sap_start is not None else n
    if upto == n and pdf_bytes:
        for i in range(min(n, 400)):
            head = "\n".join((doc[i].get_text("text") or "").splitlines()[:5]).lower()
            if "statistical analysis plan" in head and i > 5:
                return i - 1 if i > 0 else 0
    return upto - 1 if upto > 0 else 0


def _version_start_pages(doc, upto: int) -> list:
    """Pages where a NEW protocol version/amendment begins (running-header or title-page style)."""
    starts: list[dict] = []
    last_key = None
    for i in range(upto + 1):
        head = "\n".join((doc[i].get_text("text") or "").splitlines()[:8])
        if "protocol" not in head.lower():
            continue
        mv = _VER_RE.search(head)
        md = _DATE_RE.search(head)
        if not mv or not md:
            continue
        key = (mv.group(1).lower(), mv.group(2), _date_key(md))
        if key == last_key:
            continue
        last_key = key
        starts.append({
            "label": f"{key[0]} {key[1]}",
            "kind": key[0],
            "num": key[1],
            "date_key": key[2],
            "lo": i,
        })
    return starts


def _protocol_version_blocks(doc, pdf_bytes, sap_start: int | None = None) -> list:
    """Detect distinct PROTOCOL version/amendment blocks (original + amendments in one file).
    Uses version START pages and spans each block until the next version (not a count of repeated
    running headers). Returns [] when fewer than two blocks are present."""
    upto = _protocol_region_end(doc, pdf_bytes, sap_start=sap_start)
    starts = _version_start_pages(doc, upto)
    if len(starts) < 2:
        return []
    out: list[dict] = []
    for idx, s in enumerate(starts):
        hi = starts[idx + 1]["lo"] - 1 if idx + 1 < len(starts) else upto
        lo = s["lo"]
        candidate_lo = lo - 1
        if candidate_lo >= 0:
            try:
                txt = doc[candidate_lo].get_text("text").lower()
                if "study title" in txt or "clinical study protocol" in txt:
                    lo = candidate_lo
            except Exception as _csr_exc:
                swallow(_csr_exc, "study_package_gate")
        if hi - lo + 1 < 3:
            continue
        out.append({**s, "lo": lo, "hi": hi})
    out.sort(key=lambda b: b["date_key"])
    return out if len(out) >= 2 else []


_PROTO_ID_RE = re.compile(
    r"(?i)(?:protocol\s+(?:number|no\.?|#|identification)|study\s+(?:number|no\.?|identification))"
    r"\s*[:.]?\s*([A-Z0-9][A-Z0-9\-/\.]{3,})")
_CSP_TITLE_RE = re.compile(r"(?i)clinical\s+study\s+protocol")


def _protocol_id_on_page(doc, page_idx: int) -> str:
    try:
        text = doc[page_idx].get_text("text") or ""
    except Exception:
        return ""
    head = "\n".join(text.splitlines()[:35])
    m = _PROTO_ID_RE.search(head)
    return (m.group(1).strip() if m else "")


def _protocol_study_blocks(doc, pdf_bytes, sap_start: int | None = None) -> list:
    """Distinct protocol STUDY ids (different protocol numbers) in one physical file — not amendments
    of the same study. Returns [{protocol_number, label, lo, hi}] sorted by page."""
    upto = _protocol_region_end(doc, pdf_bytes, sap_start=sap_start)
    markers: list[tuple[int, str]] = []
    for i in range(upto + 1):
        try:
            text = doc[i].get_text("text") or ""
        except Exception:
            continue
        head = "\n".join(text.splitlines()[:40])
        if not (_CSP_TITLE_RE.search(head) or _PROTO_ID_RE.search(head)):
            continue
        pid = _protocol_id_on_page(doc, i)
        if not pid:
            continue
        if markers and markers[-1][1].upper() == pid.upper():
            continue
        markers.append((i, pid))
    if len(markers) < 2:
        return []
    out = []
    for idx, (lo, pid) in enumerate(markers):
        hi = markers[idx + 1][0] - 1 if idx + 1 < len(markers) else upto
        if hi - lo + 1 < 5:
            continue
        out.append({
            "protocol_number": pid,
            "label": pid,
            "lo": lo,
            "hi": hi,
        })
    return out if len(out) >= 2 else []


def list_csr_build_units(pdf_bytes: bytes) -> list:
    """Logical protocol units that each receive their own CSR when >= 2 are present in one file.
    Prefer version/amendment splits when detected; otherwise distinct protocol numbers. Each item:
    {kind: 'version'|'study', selector, label, pages: (1-based lo, hi), protocol_number?}."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return []
    vers = _protocol_version_blocks(doc, pdf_bytes)
    if len(vers) >= 2:
        units = [{
            "kind": "version",
            "selector": b["label"],
            "label": b["label"].title(),
            "pages": (b["lo"] + 1, b["hi"] + 1),
            "protocol_number": _protocol_id_on_page(doc, b["lo"]),
            "date_key": b.get("date_key"),
        } for b in vers]
        doc.close()
        return units
    studies = _protocol_study_blocks(doc, pdf_bytes)
    doc.close()
    if len(studies) >= 2:
        return [{
            "kind": "study",
            "selector": s["protocol_number"],
            "label": s["protocol_number"],
            "pages": (s["lo"] + 1, s["hi"] + 1),
            "protocol_number": s["protocol_number"],
        } for s in studies]
    return []


def slice_pdf_pages(pdf_bytes: bytes, pages: tuple) -> bytes:
    """Extract inclusive 1-based page range into a new PDF byte stream."""
    if not pdf_bytes or not pages:
        return pdf_bytes or b""
    lo, hi = int(pages[0]), int(pages[1])
    if lo < 1 or hi < lo:
        return pdf_bytes
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        doc.select(list(range(lo - 1, min(hi, doc.page_count))))
        out = doc.tobytes()
        doc.close()
        return out
    except Exception:
        return pdf_bytes


def slice_pdf_page_list(pdf_bytes: bytes, pages_1based: list) -> bytes:
    """Extract an ordered set of 1-based pages (tables-only TLF packs) into a new PDF."""
    if not pdf_bytes or not pages_1based:
        return b""
    idx = sorted({int(p) for p in pages_1based if int(p) >= 1})
    if not idx:
        return b""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        sel = [p - 1 for p in idx if p - 1 < doc.page_count]
        if not sel:
            doc.close()
            return b""
        doc.select(sel)
        out = doc.tobytes()
        doc.close()
        return out
    except Exception:
        return b""


def _page_has_detected_table(pg) -> bool:
    """True when fitz detects a grid with at least two populated rows and two columns."""
    try:
        finder = pg.find_tables()
        for tbl in (finder.tables if finder else []):
            rows = tbl.extract() or []
            populated = [
                r for r in rows
                if r and sum(1 for c in r if (c or "").strip()) >= 2
            ]
            if len(populated) >= 2:
                return True
    except Exception as _csr_exc:
        swallow(_csr_exc, "study_package_gate")
    return False


def list_document_table_pages(pdf_bytes: bytes) -> list[int]:
    """TLF scope: every 1-based page in the document that contains at least one detected table."""
    if not pdf_bytes:
        return []
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return []
    out = [i + 1 for i in range(doc.page_count) if _page_has_detected_table(doc[i])]
    doc.close()
    return out


def _merge_table_pages_to_ranges(table_pages: list[int], *, bridge_gap: int = 2) -> list[tuple[int, int]]:
    """Merge sorted table pages into inclusive (lo, hi) ranges (bridges small non-table gaps)."""
    if not table_pages:
        return []
    pages = sorted(set(table_pages))
    ranges: list[tuple[int, int]] = []
    lo = hi = pages[0]
    for p in pages[1:]:
        if p - hi - 1 <= bridge_gap:
            hi = p
        else:
            ranges.append((lo, hi))
            lo = hi = p
    ranges.append((lo, hi))
    return ranges


def _sap_page_numbers(pdf_bytes: bytes) -> set[int]:
    out: set[int] = set()
    for seg in list_sap_segments(pdf_bytes):
        lo, hi = seg.get("pages") or (0, 0)
        out.update(range(int(lo), int(hi) + 1))
    return out


def table_pages_in_protocol_window(
    table_pages: list[int],
    proto_unit: dict,
    index: int,
    all_protos: list,
    *,
    exclude_pages: set[int] | None = None,
) -> list[int]:
    """Table pages for one CSR: inside this protocol's page span, excluding SAP (and other docs)."""
    p_lo = int((proto_unit.get("pages") or (1, 1))[0])
    p_hi = int((proto_unit.get("pages") or (1, 1))[1])
    skip = exclude_pages or set()
    in_block = [p for p in table_pages if p_lo <= p <= p_hi and p not in skip]
    if index == 0:
        front = [p for p in table_pages if p < p_lo and p not in skip]
        in_block = sorted(set(front + in_block))
    return in_block


def list_protocol_segments(pdf_bytes: bytes) -> list:
    """All protocol slices in a file (versions, distinct studies, or one protocol region)."""
    multi = list_csr_build_units(pdf_bytes)
    if multi:
        return multi
    try:
        import fitz
        stub = type("_Stub", (), {"pdf_bytes": pdf_bytes, "document_id": "DOC", "pages": []})()
        views = detect_embedded_sources(stub, "DOC")
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        n = doc.page_count
        doc.close()
        proto = next((v for v in views if v.logical_role == "PROTOCOL"), None)
        if proto and proto.page_end >= proto.page_start:
            return [{
                "kind": "single",
                "selector": "only",
                "label": "Protocol",
                "pages": (proto.page_start, proto.page_end),
                "protocol_number": "",
            }]
        return [{
            "kind": "single",
            "selector": "only",
            "label": "Protocol",
            "pages": (1, n),
            "protocol_number": "",
        }]
    except Exception:
        return []


_SAP_VER_RE = re.compile(r"(?i)\b(?:statistical\s+analysis\s+plan\s+)?(version|amendment)\s+(\d+(?:\.\d+)?)")


def _sap_start_pages(doc, page_text: list) -> list:
    """Pages where a distinct embedded SAP document begins."""
    n = len(page_text)
    body_hits = [sum(1 for rx in _SAP_BODY_SIGNALS if rx.search(t)) for t in page_text]
    starts: list[dict] = []
    last_key = None
    for i in range(n):
        if i < 2:
            continue
        if sum(body_hits[i:i + 4]) < 2:
            continue
        head = "\n".join(page_text[i].splitlines()[:10])
        if not any(_SAP_TITLE_RE.match(ln) for ln in page_text[i].splitlines()[:6]):
            if not re.search(r"(?i)statistical\s+analysis\s+plan", head):
                continue
        mv = _SAP_VER_RE.search(head) or _VER_RE.search(head)
        md = _DATE_RE.search(head)
        label = "SAP"
        date_key = md and _date_key(md) or (0, 0, 0)
        if mv:
            label = f"SAP {mv.group(1).lower()} {mv.group(2)}"
            key = (label.lower(), date_key)
        else:
            key = (f"sap@{i}", date_key)
        if key == last_key:
            continue
        last_key = key
        starts.append({"label": label, "lo": i, "date_key": date_key})
    if not starts:
        title_pages = [i for i, t in enumerate(page_text)
                       if any(_SAP_TITLE_RE.match(ln) for ln in t.splitlines()) and i >= 2
                       and sum(body_hits[i:i + 4]) >= 2]
        for i in title_pages:
            if not any(abs(i - s["lo"]) <= 2 for s in starts):
                starts.append({"label": "SAP", "lo": i, "date_key": (0, 0, 0)})
        starts.sort(key=lambda s: s["lo"])
    return starts


def list_sap_segments(pdf_bytes: bytes) -> list:
    """Every embedded SAP slice in a combined file (0..n)."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return []
    n = doc.page_count
    page_text = [doc[i].get_text("text") or "" for i in range(n)]
    starts = _sap_start_pages(doc, page_text)
    if not starts:
        doc.close()
        return []
    out = []
    for idx, s in enumerate(starts):
        hi = starts[idx + 1]["lo"] - 1 if idx + 1 < len(starts) else n - 1
        lo = s["lo"]
        while hi > lo and not page_text[hi].strip():
            hi -= 1
        if hi - lo + 1 < 4:
            continue
        pid = _protocol_id_on_page(doc, lo)
        out.append({
            "label": s["label"].title() if s["label"] != "SAP" else (pid or f"SAP pp. {lo + 1}-{hi + 1}"),
            "pages": (lo + 1, hi + 1),
            "protocol_number": pid,
            "date_key": s.get("date_key"),
        })
    doc.close()
    return out


def list_embedded_sap_units(pdf_bytes: bytes) -> list:
    """Distinct embedded SAP documents in one file (>= 2)."""
    segs = list_sap_segments(pdf_bytes)
    return segs if len(segs) >= 2 else []


def _select_protocol_pages(pdf_bytes: bytes, keep_lo: int, keep_hi: int):
    """Keep one protocol page span; drop other protocol-version/study spans; retain SAP/TLF pages."""
    report = {"versions": 0, "removed": [], "kept": f"pages {keep_lo + 1}-{keep_hi + 1}"}
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return pdf_bytes, report
    vers = _protocol_version_blocks(doc, pdf_bytes)
    studies = _protocol_study_blocks(doc, pdf_bytes) if len(vers) < 2 else []
    blocks = vers if len(vers) >= 2 else studies
    report["versions"] = len(blocks)
    if not blocks:
        doc.close()
        return pdf_bytes, report
    remove: set = set()
    for b in blocks:
        lo, hi = b["lo"], b["hi"]
        if lo == keep_lo and hi == keep_hi:
            report["kept"] = b.get("label") or report["kept"]
            continue
        remove.update(range(lo, hi + 1))
        report["removed"].append({
            "version": b.get("label") or b.get("protocol_number") or "protocol block",
            "pages": (lo + 1, hi + 1),
        })
    if not remove:
        doc.close()
        return pdf_bytes, report
    keep_pages = [i for i in range(doc.page_count) if i not in remove]
    doc.select(keep_pages)
    out = doc.tobytes()
    doc.close()
    report["kept_pages"] = len(keep_pages)
    if blocks:
        report["latest"] = blocks[-1].get("label") or blocks[-1].get("protocol_number") or ""
    return out, report


def isolate_csr_build_unit(pdf_bytes: bytes, unit: dict):
    """Build a PDF for one CSR: the chosen protocol unit plus shared SAP/TLF tail."""
    pages = unit.get("pages") or (1, 1)
    lo, hi = int(pages[0]) - 1, int(pages[1]) - 1
    if unit.get("kind") == "version":
        return _select_protocol_version(pdf_bytes, keep=unit.get("selector") or "latest")
    return _select_protocol_pages(pdf_bytes, keep_lo=lo, keep_hi=hi)


def list_protocol_versions(pdf_bytes: bytes) -> list:
    """Public: the distinct protocol versions bundled in a file (earliest first). Each item has
    `label` ('version 1.0' / 'amendment 4.1'), `date_key` (year,month,day) and `pages` (1-indexed
    inclusive span). Empty when the file holds a single protocol version."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return []
    blocks = _protocol_version_blocks(doc, pdf_bytes)
    doc.close()
    return [{"label": b["label"], "date_key": b["date_key"], "pages": (b["lo"] + 1, b["hi"] + 1)}
            for b in blocks]


def _select_protocol_version(pdf_bytes: bytes, keep="latest"):
    """Keep exactly ONE protocol version and drop the pages of every other version block. `keep` is
    'latest'/'newest', 'earliest'/'oldest'/'original', an integer index into the date-sorted list, or
    a label substring (e.g. 'version 1.0', 'amendment 4.1'). Non-version pages (supplement / SAP /
    TLF) are untouched. Returns (bytes, report); a no-op (original bytes) when < 2 versions."""
    report = {"versions": 0, "removed": []}
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return pdf_bytes, report
    blocks = _protocol_version_blocks(doc, pdf_bytes)
    report["versions"] = len(blocks)
    if len(blocks) < 2:
        doc.close()
        return pdf_bytes, report
    # resolve which block to keep
    tgt = None
    if isinstance(keep, int):
        if 0 <= keep < len(blocks):
            tgt = blocks[keep]
    elif isinstance(keep, str):
        k = keep.strip().lower()
        if k in ("latest", "newest", "current"):
            tgt = blocks[-1]
        elif k in ("earliest", "oldest", "original", "first"):
            tgt = blocks[0]
        else:
            tgt = next((b for b in blocks if k in b["label"].lower()), None)
    if tgt is None:
        tgt = blocks[-1]                           # default: the latest
    report["kept"] = tgt["label"]
    n = doc.page_count
    remove: set = set()
    for b in blocks:
        if b is tgt:
            continue
        remove.update(range(b["lo"], b["hi"] + 1))
        report["removed"].append({"version": b["label"], "pages": (b["lo"] + 1, b["hi"] + 1)})
    report["latest"] = blocks[-1]["label"]
    keep_pages = [i for i in range(n) if i not in remove]
    if not keep_pages or not remove:
        doc.close()
        return pdf_bytes, report
    doc.select(keep_pages)
    out = doc.tobytes()
    doc.close()
    report["kept_pages"] = len(keep_pages)
    return out, report


def isolate_protocol_version(pdf_bytes: bytes, keep="latest"):
    """Public wrapper of `_select_protocol_version` — build a PDF containing only the chosen protocol
    version (plus the supplement/SAP/TLF), e.g. keep='original' vs keep='latest' to produce one CSR
    per protocol version."""
    return _select_protocol_version(pdf_bytes, keep=keep)


def amendment_statement(report: dict) -> str:
    """A CSR §9.8.1 Protocol Amendments statement derived from a strip/isolate `report`: it names the
    protocol version this report is built on and the version(s) excluded. Empty when the package held
    a single protocol version (nothing to state). Direction-aware — a report built on the latest
    version states supersession; one deliberately built on an older version says the later version
    was excluded. Study-agnostic: all names/dates come from the detected report."""
    removed = report.get("removed") or []
    kept = (report.get("kept") or "").strip()
    latest = (report.get("latest") or "").strip()
    if not removed or not kept:
        return ""
    others = "; ".join((r.get("version") or "").title() for r in removed if r.get("version"))
    if latest and kept.lower() == latest.lower():
        return (f"This clinical study report is based on {kept.title()}, the current protocol "
                f"version in the study package, which superseded {others}. Sections 7 through 9 "
                f"reflect {kept.title()}; the superseded protocol version(s) were excluded from CSR "
                f"population to prevent duplicated or outdated content.")
    return (f"This clinical study report is based on {kept.title()}. A later protocol version "
            f"({others}) is present in the study package but was deliberately excluded so this "
            f"report reflects {kept.title()} only.")


_SAP_TITLE_RE = re.compile(
    r"^\s*(?:(?:section|appendix)\s+)?(?:\d+\.?\d*\s+)?statistical\s+analysis\s+plan\b", re.I)
_SAP_BODY_SIGNALS = [
    re.compile(r"analysis\s+(set|population)s?|full\s+analysis\s+set|per[-\s]protocol\s+set|"
               r"safety\s+(analysis\s+)?set|intention[-\s]to[-\s]treat", re.I),
    re.compile(r"statistical\s+method|statistical\s+model|hypothesis\s+test", re.I),
    re.compile(r"missing\s+data|imputation|multiplicity|sensitivity\s+analysis", re.I),
    re.compile(r"primary\s+(efficacy\s+)?(endpoint|analysis)|secondary\s+(endpoint|analysis)", re.I),
    re.compile(r"interim\s+analysis|sample\s+size\s+(determination|calculation|justification)", re.I),
]


@dataclass
class LogicalSource:
    """A logical evidence source VIEW of (part of) a physical document (spec §3/§6). One combined
    Protocol+SAP PDF yields a PROTOCOL view and an EMBEDDED SAP view with distinct page ranges."""
    logical_source_id: str
    document_id: str
    logical_role: str                   # PROTOCOL | SAP | TLF | FIGURE | LISTING
    source_origin: str                  # SEPARATE_DOCUMENT | EMBEDDED
    page_start: int = 0
    page_end: int = 0
    confidence: float = 0.0
    signals: list = field(default_factory=list)
    precedence: str = "PRIMARY"         # PRIMARY | SECONDARY
    study_id: str = ""

    def row(self) -> dict:
        return {"logical_source_id": self.logical_source_id, "document_id": self.document_id,
                "logical_role": self.logical_role, "source_origin": self.source_origin,
                "page_start": self.page_start, "page_end": self.page_end,
                "confidence": round(self.confidence, 3), "signals": list(self.signals),
                "precedence": self.precedence}


# A Tables/Listings/Figures (TLF) PAGE: output numbering + result-grid cells. Mirrors
# doc_identifier._PAGE_TLF but also accepts the "Table S1..Sn" supplement style.
_TLF_PAGE_RE = re.compile(
    r"\btable\s+(?:s?\d|1[456]\.|iv\b|v\b|xx\b)|\blisting\s+\d|\bfigure\s+(?:s?\d|1[456]\.)|"
    r"\bn\s*\(\s*%\s*\)|\d+\s*/\s*\d+\s*\(\s*\d+[.·]\d+\s*\)|\b95%\s*ci\b|treatment (group|arm)|"
    r"\bodds ratio\b|\brisk ratio\b|\bn\s*/\s*N\b", re.I)


# A SUPPLEMENTARY result caption ("Table S1".."Table Sn" / "Figure S1..Sn") — the journal-supplement
# style TLF that can sit at the FRONT or middle of a bundle (not only trailing).
_SUPP_CAP_RE = re.compile(r"(?im)^\s*(?:supplementary\s+|appendix\s+|e)?(?:table|figure)\s+s\d+\b")


def _supplementary_tlf_block(page_text):
    """A contiguous block of pages carrying 'Table S1..Sn' / 'Figure S1..Sn' SUPPLEMENTARY result
    captions — a publication-supplement TLF that is NOT trailing (e.g. the Lancet supplementary
    appendix bound at the FRONT of a protocol+SAP package). Returns (start0, end1): 0-indexed first
    page and 1-indexed last page (inclusive end), or None. Conservative: >=3 caption pages forming a
    real cluster (merged across gaps of <=2); a lone table-of-contents page that merely LISTS the
    captions is excluded because it is isolated from the cluster of actual table pages."""
    hits = [i for i, t in enumerate(page_text) if _SUPP_CAP_RE.search(t)]
    if len(hits) < 3:
        return None
    clusters: list[list[int]] = [[hits[0]]]
    for p in hits[1:]:
        # allow gaps of a few pages: a supplementary table can span several pages before the next
        # "Table Sn" caption, and figure pages sit between the figures and tables of one appendix.
        if p - clusters[-1][-1] <= 5:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    best = max(clusters, key=len)
    if len(best) < 3:
        return None
    return (best[0], best[-1] + 1)


def _list_tlf_segments_text_heuristic(pdf_bytes: bytes) -> list:
    """Fallback TLF regions when table detection finds nothing (scanned / borderless grids)."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return []
    n = doc.page_count
    page_text = [doc[i].get_text("text") or "" for i in range(n)]
    doc.close()
    segments: list[dict] = []
    sup = _supplementary_tlf_block(page_text)
    if sup:
        segments.append({
            "label": "TLF supplementary",
            "pages": (sup[0] + 1, sup[1]),
        })
    flags = [bool(_TLF_PAGE_RE.search(t)) for t in page_text]
    i = 0
    while i < n:
        if not flags[i]:
            i += 1
            continue
        j = i + 1
        gap = 0
        while j < n and (flags[j] or gap < 3):
            if not flags[j]:
                gap += 1
            else:
                gap = 0
            j += 1
        win = flags[i:j]
        if len(win) >= 3 and sum(win) / len(win) >= 0.45:
            seg = (i + 1, j)
            if not any(abs(seg[0] - s["pages"][0]) <= 2 for s in segments):
                segments.append({"label": f"TLF pp. {seg[0]}-{seg[1]}", "pages": seg})
        i = j
    segments.sort(key=lambda s: s["pages"][0])
    return segments


def list_tlf_segments(pdf_bytes: bytes) -> list:
    """TLF = pages with detected tables; merged into contiguous ranges for inventory."""
    table_pages = list_document_table_pages(pdf_bytes)
    if not table_pages:
        return _list_tlf_segments_text_heuristic(pdf_bytes)
    segments = []
    for lo, hi in _merge_table_pages_to_ranges(table_pages):
        n_in = sum(1 for p in table_pages if lo <= p <= hi)
        segments.append({
            "label": f"TLF tables ({n_in} pp.) {lo}-{hi}",
            "pages": (lo, hi),
            "table_pages": [p for p in table_pages if lo <= p <= hi],
        })
    return segments


def _pick_aligned_segment(segments: list, index: int, proto_unit: dict) -> dict | None:
    """Pair protocol unit *index* with the best SAP/TLF segment (by protocol id, else chronological)."""
    if not segments:
        return None
    if len(segments) == 1:
        return segments[0]
    pn = (proto_unit.get("protocol_number") or "").upper()
    if pn:
        for s in segments:
            if (s.get("protocol_number") or "").upper() == pn:
                return s
    if index < len(segments):
        return segments[index]
    return segments[-1]


def _segment_sap_for_protocol(
    segments: list, proto_unit: dict, index: int, all_protos: list,
) -> dict | None:
    """SAP slice aligned to protocol *index* (after this block, before the next protocol, else by order)."""
    if not segments:
        return None
    p_lo, p_hi = proto_unit.get("pages") or (1, 1)
    p_lo, p_hi = int(p_lo), int(p_hi)
    next_lo = int(all_protos[index + 1]["pages"][0]) if index + 1 < len(all_protos) else 10**9
    after_block = [
        s for s in segments
        if int(s["pages"][0]) >= p_hi and int(s["pages"][0]) < next_lo
    ]
    if after_block:
        return sorted(after_block, key=lambda s: s["pages"][0])[0]
    if index == len(all_protos) - 1:
        trailing = [s for s in segments if int(s["pages"][0]) >= p_hi]
        if trailing:
            return sorted(trailing, key=lambda s: s["pages"][0])[0]
    if index < len(segments):
        return segments[index]
    return segments[-1] if segments else None


def _tlf_table_pages_for_protocol(
    table_pages: list[int],
    proto_unit: dict,
    index: int,
    all_protos: list,
    *,
    exclude_pages: set[int] | None = None,
) -> list[int]:
    """All table pages in this protocol's window (TLF intake for one CSR)."""
    return table_pages_in_protocol_window(
        table_pages, proto_unit, index, all_protos, exclude_pages=exclude_pages,
    )


def identify_multi_csr_build(combined_pdf_bytes: bytes) -> dict:
    """Whether the package needs one CSR per protocol version (>=2 protocol segments)."""
    protos = list_protocol_segments(combined_pdf_bytes)
    return {
        "multi_csr_required": len(protos) >= 2,
        "protocol_count": len(protos),
        "protocols": [
            {"label": p.get("label"), "pages": p.get("pages"), "protocol_number": p.get("protocol_number")}
            for p in protos
        ],
        "embedded_sap_count": len(list_sap_segments(combined_pdf_bytes)),
        "embedded_tlf_table_page_count": len(list_document_table_pages(combined_pdf_bytes)),
        "embedded_tlf_segment_count": len(list_tlf_segments(combined_pdf_bytes)),
    }


def plan_csr_builds(
    combined_pdf_bytes: bytes,
    *,
    external_sap_bytes: bytes | None = None,
    external_tlf_bytes: bytes | None = None,
    external_sap_bytes_list: list | None = None,
    external_tlf_bytes_list: list | None = None,
) -> list:
    """Build plan for one CSR per protocol version/study in a combined upload.

    Handles: protocol+SAP+TLF together; protocol+SAP; protocol + amendment + matching SAP/TLF
    slices. External SAP/TLF uploads are used when no embedded slice exists, or as the shared
    results pack when only one TLF/SAP file was uploaded for all protocol versions.

    Returns [] when fewer than two protocol segments exist (single CSR path only).
    Each item: {label, protocol_unit, protocol_bytes, sap_bytes, tlf_bytes, pairing_notes}."""
    protos = list_protocol_segments(combined_pdf_bytes)
    if len(protos) < 2:
        return []
    emb_sap = list_sap_segments(combined_pdf_bytes)
    doc_table_pages = list_document_table_pages(combined_pdf_bytes)
    sap_page_skip = _sap_page_numbers(combined_pdf_bytes)
    ext_saps = [b for b in (external_sap_bytes_list or []) if b]
    ext_tlfs = [b for b in (external_tlf_bytes_list or []) if b]
    plans = []
    for i, pu in enumerate(protos):
        notes = []
        proto_bytes = slice_pdf_pages(combined_pdf_bytes, pu["pages"])
        sap_seg = _segment_sap_for_protocol(emb_sap, pu, i, protos)
        tlf_pages = _tlf_table_pages_for_protocol(
            doc_table_pages, pu, i, protos, exclude_pages=sap_page_skip,
        )
        if sap_seg:
            sap_bytes = slice_pdf_pages(combined_pdf_bytes, sap_seg["pages"])
            notes.append(f"SAP: {sap_seg.get('label')} ({sap_seg['pages'][0]}-{sap_seg['pages'][1]})")
        elif i < len(ext_saps):
            sap_bytes = ext_saps[i]
            notes.append(f"SAP: uploaded file #{i + 1}")
        elif external_sap_bytes:
            sap_bytes = external_sap_bytes
            notes.append(
                "SAP: uploaded file (shared across protocol versions)"
                if len(protos) > 1 and len(emb_sap) <= 1 else "SAP: uploaded file"
            )
        else:
            sap_bytes = None
            notes.append("SAP: none matched")
        if tlf_pages:
            tlf_bytes = slice_pdf_page_list(combined_pdf_bytes, tlf_pages)
            if len(tlf_pages) == 1:
                notes.append(f"TLF: 1 table page (p. {tlf_pages[0]})")
            else:
                notes.append(
                    f"TLF: {len(tlf_pages)} table pages (pp. {tlf_pages[0]}-{tlf_pages[-1]})"
                )
        elif i < len(ext_tlfs):
            tlf_bytes = ext_tlfs[i]
            notes.append(f"TLF: uploaded file #{i + 1}")
        elif external_tlf_bytes:
            tlf_bytes = external_tlf_bytes
            notes.append(
                "TLF: uploaded file (shared across protocol versions)"
                if len(protos) > 1 and len(ext_tlfs) <= 1 else "TLF: uploaded file"
            )
        else:
            tlf_bytes = None
            notes.append("TLF: none matched")
        plans.append({
            "index": i,
            "label": pu.get("label") or pu.get("selector") or f"Protocol {i + 1}",
            "protocol_unit": pu,
            "protocol_bytes": proto_bytes,
            "sap_bytes": sap_bytes,
            "tlf_bytes": tlf_bytes,
            "pairing_notes": "; ".join(notes),
            "csr_role": f"CSR {i + 1} of {len(protos)} — protocol + paired SAP + paired TLF",
        })
    return plans


def plan_csr_builds_from_docs(
    docs: list,
    *,
    combined_protocol_bytes: bytes | None = None,
) -> list:
    """Build multi-CSR plans from intake docs (combined protocol PDF + optional separate SAP/TLF files)."""
    proto = next((d for d in (docs or []) if d.get("kind") == "protocol"), None)
    combined = combined_protocol_bytes
    if combined is None and proto and getattr(proto.get("result"), "pdf_bytes", None):
        combined = proto["result"].pdf_bytes
    if not combined:
        return []
    sap_docs = [d for d in (docs or []) if d.get("kind") == "sap"]
    tlf_docs = [d for d in (docs or []) if d.get("kind") == "tlf"]
    sap_list = [getattr(d["result"], "pdf_bytes", None) for d in sap_docs]
    sap_list = [b for b in sap_list if b]
    tlf_list = [getattr(d["result"], "pdf_bytes", None) for d in tlf_docs]
    tlf_list = [b for b in tlf_list if b]
    return plan_csr_builds(
        combined,
        external_sap_bytes=sap_list[0] if len(sap_list) == 1 else None,
        external_tlf_bytes=tlf_list[0] if len(tlf_list) == 1 else None,
        external_sap_bytes_list=sap_list if len(sap_list) > 1 else None,
        external_tlf_bytes_list=tlf_list if len(tlf_list) > 1 else None,
    )


def _embedded_tlf_start(result, page_text, after: int):
    """First page (>= `after`, 0-indexed) that begins the TRAILING block of TLF-dominated pages — the
    ICH E3 Tables/Listings/Figures appended after the protocol (and SAP) in a single combined
    document. Uses the extracted table REGIONS when present, otherwise the per-page TLF text signal.
    Conservative: requires >=3 TLF pages that make up >=60% of the trailing block. Returns the start
    page or None (no embedded TLF — the common Protocol-only / Protocol+SAP case)."""
    n = len(page_text)
    if n - after < 3:
        return None
    pages_by_num: dict = {}
    _vt = None
    try:
        from pip_bridge import visible_tables as _vt
        for p in (getattr(result, "pages", None) or []):
            pages_by_num[int(getattr(p, "number", 0))] = p
    except Exception:
        pages_by_num, _vt = {}, None

    def _has_data_table(i: int) -> bool:
        if _vt is None or not pages_by_num:
            return True                                  # no region info -> rely on the text signal
        p = pages_by_num.get(i) or pages_by_num.get(i + 1)
        if p is None:
            return False
        try:
            for x in _vt(p.regions):
                g = getattr(x, "table_grid", None)
                if g and sum(1 for r in (g.get("rows") or [])
                             if any((c or "").strip() for c in r)) >= 2:
                    return True
        except Exception:
            return False
        return False

    flags = [bool(_TLF_PAGE_RE.search(page_text[i])) and _has_data_table(i)
             if i >= after else False for i in range(n)]
    for t in range(after, n - 2):
        if not flags[t]:
            continue
        win = flags[t:]
        hits = sum(win)
        if hits >= 3 and hits / len(win) >= 0.6:
            return t
    return None


def detect_embedded_sources(result, document_id: str = "DOC") -> list[LogicalSource]:
    """Segment a physical document into logical source views (spec §4/§5). Conservatively detects an
    EMBEDDED SAP (SAP-title page whose following pages carry real SAP body signals) AND an EMBEDDED
    TLF (a trailing block of Tables/Listings/Figures pages) — so a single combined Protocol+SAP+TLF
    document is split into PROTOCOL / SAP / TLF views with distinct page ranges. Study-agnostic; no
    page numbers or study names hardcoded."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return [LogicalSource(f"{document_id}_PROTO", document_id, "PROTOCOL", "SEPARATE_DOCUMENT")]
    n = doc.page_count
    page_text = [doc[i].get_text("text") for i in range(n)]

    # pages whose text carries SAP body signals, and pages that look like a SAP TITLE
    body_hits = [sum(1 for rx in _SAP_BODY_SIGNALS if rx.search(t)) for t in page_text]
    title_pages = [i for i, t in enumerate(page_text)
                   if any(_SAP_TITLE_RE.match(ln) for ln in t.splitlines())]

    # a genuine embedded SAP DOCUMENT carries its title / running-header across many consecutive
    # pages; an isolated "Statistical Analysis Plan" line inside the protocol (a ToC entry or a
    # cross-reference heading) does not. So first prefer the earliest title page that BEGINS a dense
    # title cluster, and only fall back to the earliest title-with-body when no such cluster exists
    # (a short embedded SAP / appendix whose title appears on just one page).
    title_set = set(title_pages)
    def _title_cluster(p: int, w: int = 10) -> int:
        return sum(1 for q in range(p, min(n, p + w)) if q in title_set)

    sap_start = None
    for p in title_pages:
        if p < 2:                          # a SAP title on page 0-1 is usually the protocol's own ToC
            continue
        if _title_cluster(p) >= 3 and sum(body_hits[p:p + 4]) >= 2:
            sap_start = p
            break
    if sap_start is None:
        for p in title_pages:
            if p < 2:
                continue
            # require real SAP body in the title page's neighbourhood (skips pure ToC entries)
            if sum(body_hits[p:p + 4]) >= 2:
                sap_start = p
                break

    # EMBEDDED TLF: the trailing Tables/Listings/Figures block (after the SAP, or after the protocol
    # when there is no embedded SAP) — so a combined Protocol+SAP+TLF file is fully segmented.
    _after = (sap_start + 1) if sap_start is not None else 2
    tlf_start = _embedded_tlf_start(result, page_text, after=_after)

    # TLF range as (start0, end1). A TRAILING block runs to the end of the document; a FRONT/middle
    # SUPPLEMENTARY block (journal-supplement "Table S1..Sn", common when a published paper's
    # supplementary appendix is bound ahead of the protocol) has its own bounded range and must NOT
    # move the protocol/SAP boundaries.
    tlf_range = (tlf_start, n) if tlf_start is not None else None
    if tlf_range is None:
        tlf_range = _supplementary_tlf_block(page_text)

    blocks = _protocol_version_blocks(doc, result.pdf_bytes, sap_start=sap_start) if getattr(result, "pdf_bytes", None) else []
    if blocks:
        if blocks[0]["lo"] > 0 and tlf_range is not None:
            tlf_range = (0, blocks[0]["lo"])
        protos = [
            LogicalSource(f"{document_id}_PROTO_{b['label'].replace(' ', '_').upper()}",
                          document_id, "PROTOCOL", "SEPARATE_DOCUMENT",
                          page_start=b["lo"] + 1, page_end=b["hi"] + 1,
                          signals=[b["label"]])
            for b in blocks
        ]
    else:
        proto_start = 1
        if tlf_range is not None and tlf_range[0] < 5:
            proto_start = tlf_range[1] + 1
        proto_end = sap_start if sap_start is not None else (tlf_start if tlf_start is not None else n)
        protos = [LogicalSource(f"{document_id}_PROTO", document_id, "PROTOCOL", "SEPARATE_DOCUMENT",
                                page_start=proto_start, page_end=proto_end)]
    views = protos
    if sap_start is not None:
        sap_end = tlf_start if (tlf_start is not None and tlf_start > sap_start) else n
        sig = []
        for rx, name in zip(_SAP_BODY_SIGNALS, ["analysis_sets", "statistical_methods",
                                                "missing_data", "endpoints", "interim_samplesize"]):
            if any(rx.search(t) for t in page_text[sap_start:sap_end]):
                sig.append(name)
        conf = round(min(0.99, 0.6 + 0.08 * len(sig)), 3)
        views = views + [LogicalSource(f"{document_id}_SAP_EMB", document_id, "SAP", "EMBEDDED",
                                       page_start=sap_start + 1, page_end=sap_end, confidence=conf,
                                       signals=["STATISTICAL_ANALYSIS_PLAN"] + sig)]
    if tlf_range is not None:
        ts, te = tlf_range
        tsig = [name for rx, name in ((_TLF_PAGE_RE, "tlf_output_grids"),)
                if any(rx.search(t) for t in page_text[ts:te])]
        tsig.append("trailing_block" if tlf_start is not None else "supplementary_block")
        views = views + [LogicalSource(f"{document_id}_TLF_EMB", document_id, "TLF", "EMBEDDED",
                                       page_start=ts + 1, page_end=te,
                                       confidence=round(min(0.95, 0.6 + 0.1 * len(tsig)), 3),
                                       signals=["TABLES_LISTINGS_FIGURES"] + tsig)]
    try:
        doc.close()
    except Exception as _csr_exc:
        swallow(_csr_exc, "study_package_gate")
    return views


class _SourceView:
    """A lightweight page-range VIEW of an ExtractionResult: the SAME pdf_bytes / metadata, but only
    the pages in the given 1-indexed [page_start, page_end] range. Lets the TLF table engine
    (csr_assembly.tlf_items) read ONLY the embedded-TLF pages of a combined Protocol+SAP+TLF file,
    while unrelated attributes still proxy to the underlying result."""

    def __init__(self, result, page_start: int, page_end: int, role: str = "TLF"):
        self._r = result
        self.pdf_bytes = getattr(result, "pdf_bytes", None)
        self.document_id = f"{getattr(result, 'document_id', 'DOC')}_{role}"
        self.pages = [p for p in (getattr(result, "pages", None) or [])
                      if page_start <= int(getattr(p, "number", 0)) <= page_end]

    def __getattr__(self, name):                 # proxy everything else to the real result
        return getattr(self._r, name)


class _TablePagesView:
    """TLF view: only pages that contain tables (may be non-contiguous in the source PDF)."""

    def __init__(self, result, table_pages_1based: list[int], role: str = "TLF"):
        self._r = result
        tp = {int(p) for p in table_pages_1based if int(p) >= 1}
        raw = getattr(result, "pdf_bytes", None) or b""
        self.pdf_bytes = slice_pdf_page_list(raw, sorted(tp)) if raw and tp else raw
        self.document_id = f"{getattr(result, 'document_id', 'DOC')}_{role}"
        self.pages = [
            p for p in (getattr(result, "pages", None) or [])
            if int(getattr(p, "number", 0)) in tp
        ]

    def __getattr__(self, name):
        return getattr(self._r, name)


def table_pages_from_extraction(result, *, exclude_sap_pages: bool = True) -> list[int]:
    """Prefer extracted table regions; fall back to fitz find_tables on pdf_bytes."""
    pages: list[int] = []
    try:
        from pip_bridge import visible_tables as _vt
        for p in getattr(result, "pages", None) or []:
            if any(_vt(p.regions)):
                pages.append(int(p.number))
    except Exception:
        pages = []
    if not pages:
        raw = getattr(result, "pdf_bytes", None)
        pages = list_document_table_pages(raw) if raw else []
    else:
        pages = sorted(set(pages))
    if exclude_sap_pages and getattr(result, "pdf_bytes", None):
        skip = _sap_page_numbers(result.pdf_bytes)
        pages = [p for p in pages if p not in skip]
    return pages


def embedded_tlf_view(result, document_id: str = "DOC"):
    """Combined upload with no separate TLF file: return a view of **all table-bearing pages**."""
    table_pages = table_pages_from_extraction(result, exclude_sap_pages=True)
    if not table_pages:
        try:
            seg = detect_embedded_sources(result, document_id)
            tlf = next((s for s in seg if s.logical_role == "TLF" and s.source_origin == "EMBEDDED"), None)
            if tlf is not None:
                table_pages = list(range(int(tlf.page_start), int(tlf.page_end) + 1))
        except Exception:
            return None
    if not table_pages:
        return None
    view = _TablePagesView(result, table_pages, "TLF")
    if view.pages or view.pdf_bytes:
        try:
            view.embedded_same_file = True   # it's the protocol's OWN pages -> same study, trusted
        except Exception as _csr_exc:
            swallow(_csr_exc, "study_package_gate")
        return view
    return None


def _embeds_sap(result) -> bool:
    """True when a document substantively EMBEDS SAP content (a combined Protocol+SAP file, common
    for smaller studies). Uses the existing document classifier's deterministic SAP signals — a
    sizeable SAP page fraction or strong SAP-plan evidence — so the package isn't marked INCOMPLETE
    just because the SAP is not a separate file. Study-agnostic."""
    try:
        import doc_identifier as DI
        dc = DI.classify_bytes(getattr(result, "pdf_bytes", b"") or b"", use_llm=False)
        if dc.substantive.get("sap"):
            return True
        dist = dc.distribution or {}
        if dist.get("sap_frac", 0) >= 0.08 or dist.get("sap_plan_frac", 0) >= 0.03:
            return True
        ev = (dc.evidence or {}).get("sap") or []
        strong = sum(1 for e in ev if "VERY_STRONG" in e or "STRONG" in e)
        return strong >= 3
    except Exception:
        return False


def assess_package(docs: list, *, required_types=("sap",), confirmations=None) -> PackageAssessment:
    """Assess a study package (list of {kind, result, name}). The Protocol anchors identity; every
    SAP/TLF is classified and the overall status is derived. `required_types` are source types whose
    UNKNOWN identity blocks generation (SAP by default; TLF unknowns are common and only block when
    explicitly required). Protocol-less packages are INCOMPLETE."""
    a = PackageAssessment()
    proto = next((d for d in (docs or []) if d.get("kind") == "protocol"), None)
    if proto is None:
        a.package_status = INCOMPLETE
        a.audit.append({"action": "NO_PROTOCOL", "reason": "No protocol anchor uploaded"})
        return a
    protocol_surface = _record_surface(a, proto.get("name", "protocol"), proto["result"])
    if protocol_surface["open_error"]:
        a.package_status = INCOMPLETE
        return a
    canonical = canonical_fingerprint(proto["result"])
    a.canonical = {k: v for k, v in canonical.items() if k != "_ctx"}
    canon_id = canonical.get("study_id") or canonical.get("protocol_number") or ""
    a.present_types.add("protocol")
    hashes = [_content_hash(proto["result"])]

    # LOGICAL SOURCE SEGMENTATION (spec §3/§4): one physical protocol PDF -> PROTOCOL view (+ EMBEDDED
    # SAP view with page range when a combined file). The embedded SAP inherits the protocol identity.
    seg = detect_embedded_sources(proto["result"], document_id="DOC_PROTO")
    for s in seg:
        s.study_id = canon_id
    a.logical_sources.extend(seg)
    embedded_sap = next((s for s in seg if s.logical_role == "SAP"), None)
    # fallback: segmentation needs a clean SAP-title page boundary; when there is none but the
    # content classifier still sees substantive SAP content (short/combined docs), register an
    # embedded SAP logical source without a precise page range (spec §4/§5 conservative content path).
    if embedded_sap is None and _embeds_sap(proto["result"]):
        embedded_sap = LogicalSource("DOC_PROTO_SAP_EMB", "DOC_PROTO", "SAP", "EMBEDDED",
                                     page_start=0, page_end=0, confidence=0.7,
                                     signals=["EMBEDDED_SAP_CONTENT"], study_id=canon_id)
        a.logical_sources.append(embedded_sap)
    if embedded_sap is not None:
        a.present_types.add("sap")
        a.audit.append({"document": proto.get("name", "protocol"), "action": "SAP_EMBEDDED",
                        "logical_source_id": embedded_sap.logical_source_id,
                        "page_start": embedded_sap.page_start, "page_end": embedded_sap.page_end,
                        "confidence": embedded_sap.confidence, "signals": embedded_sap.signals})

    separate_sap_ok = False               # a separately-uploaded, identity-valid SAP present?
    for i, d in enumerate(docs):
        if d is proto:
            continue
        kind = (d.get("kind") or "other").lower()
        a.present_types.add(kind)
        companion_surface = page_surface(d["result"])
        if companion_surface["open_error"] in {"PASSWORD_REQUIRED", "PASSWORD_REJECTED"}:
            _record_surface(a, d.get("name", f"{kind}_{i}"), d["result"])
            a.quarantine.append({
                "document_id": f"{kind}_{i}", "filename": d.get("name", f"{kind}_{i}"),
                "source_type": kind.upper(), "status": "ENCRYPTED",
                "reason": companion_surface["open_error"], "detected": [], "review_status": "PENDING",
            })
            continue
        fp = classify_document(canonical, d["result"], source_type=kind.upper(),
                               document_id=f"{kind}_{i}", filename=d.get("name", f"{kind}_{i}"))
        # explicit human confirmation can promote an UNKNOWN/AMBIGUOUS doc (NEVER a FOREIGN one) to
        # ACCEPTED_FOR_PACKAGE — hash+study scoped (spec §2/§3). FOREIGN is never confirmable.
        if fp.identity_status in (UNKNOWN, AMBIGUOUS):
            conf = _confirmation_for(confirmations, canonical.get("study_id")
                                     or canonical.get("protocol_number"), fp.content_hash)
            if conf is not None:
                fp.identity_status = ACCEPTED_FOR_PACKAGE
                fp.identity_reasons.append("HUMAN_CONFIRMED:" + (conf.get("reason") or "accepted"))
        a.documents.append(fp)
        a.audit.append({"document": fp.filename, "status": fp.identity_status,
                        "reasons": fp.identity_reasons})
        _record_surface(a, fp.filename, d["result"])
        if kind == "amendment" and fp.identity_status in (MATCH, ACCEPTED_FOR_PACKAGE):
            protocol_endpoint = _primary_endpoint(_result_text(proto["result"]))
            amendment_endpoint = _primary_endpoint(_result_text(d["result"]))
            if protocol_endpoint and amendment_endpoint and protocol_endpoint.casefold() != amendment_endpoint.casefold():
                a.audit.append({
                    "document": fp.filename,
                    "action": "AMENDMENT_CONFLICT",
                    "protocol_endpoint": protocol_endpoint,
                    "amendment_endpoint": amendment_endpoint,
                })
        if fp.identity_status in (MATCH, ACCEPTED_FOR_PACKAGE):
            hashes.append(fp.content_hash)
            a.logical_sources.append(LogicalSource(
                f"{kind}_{i}", fp.document_id, kind.upper(), "SEPARATE_DOCUMENT",
                confidence=fp.identity_confidence, study_id=canon_id))
            if kind == "sap":
                separate_sap_ok = True
        else:
            a.quarantine.append({"document_id": fp.document_id, "filename": fp.filename,
                                 "source_type": fp.source_type, "status": fp.identity_status,
                                 "reason": ",".join(fp.identity_reasons) or fp.identity_status,
                                 "detected": fp.study_id_candidates, "review_status": "PENDING"})

    # MULTIPLE-SAP RESOLUTION (spec §9): a separately-validated SAP takes PRECEDENCE; the embedded
    # SAP is retained as SECONDARY (never blindly merged, never dropped). A FOREIGN separate SAP is
    # already quarantined above and does NOT displace the legitimate embedded SAP.
    if embedded_sap is not None and separate_sap_ok:
        embedded_sap.precedence = "SECONDARY"
        for s in a.logical_sources:
            if s.logical_role == "SAP" and s.source_origin == "SEPARATE_DOCUMENT":
                s.precedence = "PRIMARY"
        a.audit.append({"action": "SAP_PRECEDENCE",
                        "reason": "Separate validated SAP is PRIMARY; embedded SAP retained as SECONDARY"})

    # overall status (spec §13): FOREIGN -> INVALID; unresolved required UNKNOWN/AMBIGUOUS -> REVIEW
    if a.foreign():
        a.package_status = INVALID
    elif any(d.identity_status in (UNKNOWN, AMBIGUOUS) and d.source_type.lower() in required_types
             for d in a.documents):
        a.package_status = REVIEW_REQUIRED
    elif any(t not in a.present_types for t in required_types):
        a.package_status = INCOMPLETE
    else:
        a.package_status = VALID
    if a.package_status == VALID and any(item.get("action") == "AMENDMENT_CONFLICT" for item in a.audit):
        a.package_status = REVIEW_REQUIRED

    a.package_hash = hashlib.md5(
        ("|".join([str(canonical.get("study_id") or canonical.get("protocol_number") or "")]
                  + sorted(hashes))).encode("utf-8", "ignore")).hexdigest()
    return a
