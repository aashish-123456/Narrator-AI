"""Classify claim and legacy-paragraph provenance without treating similarity as proof."""
from __future__ import annotations

import re

_TEMPLATE_PHRASES = (
    "this study was performed in compliance",
    "clinical study report template",
    "error! bookmark not defined",
    "no directly matching source evidence",
    "individual adverse events for each patient are presented",
    "good clinical practise",
    "good clinical practice",
)


def _compare(text: str) -> str:
    collapsed = re.sub(r"-\s+", "", text or "")
    return re.sub(r"\s+", " ", collapsed).strip().casefold()


def _template(text: str) -> bool:
    raw = re.sub(r"\s+", " ", text or "").strip()
    plain = _compare(text)
    if any(phrase in plain for phrase in _TEMPLATE_PHRASES):
        return True
    if re.match(r"^\d+(?:\.\d+)*\s+\S", raw) and len(raw.split()) <= 18 and len(raw) < 180:
        return True
    return raw.isupper() and 8 <= len(raw) < 140 and not re.search(r"\d", raw)


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\b\d+(?:\.\d+)?%?\b", text or ""))


_HEADER_LINE = re.compile(
    r"^(?:trial short title\s*:.*|trial code\s*:.*|study protocol|confidential|"
    r"supplementary appendix\s*\d*|statistical analysis plan|"
    r"#?\s*protocol approval signatures|signature|"
    r"\d{2}-\d{2}-\d{4}\s+date|\d{2}-[a-z]{3}-\d{4}\s+date|"
    r"version\s+\d.*|drks id\b.*|ev-\d{3,}|i{1,3}|•|\(sap\)|"
    r"table of contents?.*|exclusion criteria|protocol violations|"
    r"sample size calculation|post-study treatment|overall|"
    r"ec ethics committee|general inclusion criteria:?|"
    r"indication-specific inclusion criteria:?|indication specific exclusion criteria:?|"
    r"general exclusion criteria:?|secondary target variables|"
    r"treatment \(intervention\) phase|treatment period)$",
    re.I,
)

_NON_CLAIM_LABEL = re.compile(
    r"^(?:synopsis\s+\d+|term(?:\s*\|\s*|\s+)definition|(?:•\s*(?:\|\s*)?)?treatment:\s*\d+\s*day|"
    r"visit\s*\d+\s*\(day\s*[-\d]+\)|screening\s*\|\s*randomization|"
    r"prohibited concomitant medication|quality parameters|for the trial|"
    r"screening\s+randomization|(?:•\s*(?:\|\s*)?)?missed evaluations|"
    r"trial duration:|outcome measures)$",
    re.I,
)


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", text or "")


def _non_material(text: str) -> bool:
    """Running headers, signature furniture, and evidence-id fragments are not clinical claims."""
    raw = re.sub(r"\s+", " ", text or "").strip()
    if not raw:
        return True
    if _HEADER_LINE.match(raw):
        return True
    if _NON_CLAIM_LABEL.match(raw):
        return True
    if raw.casefold().startswith("supplement to:") and "doi.org" in raw.casefold():
        return True
    if raw.startswith("1 Introduction and General Considerations") and "Statistical Analysis Plan" in raw:
        return True
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    numeric_lines = sum(bool(re.fullmatch(r"\d{1,3}", line)) for line in lines)
    if len(lines) >= 4 and numeric_lines >= 2 and numeric_lines >= len(lines) // 3:
        return True
    if len(_words(raw)) <= 1 and len(raw) < 24:
        return True
    return False


def _substantive(text: str) -> bool:
    raw = re.sub(r"\s+", " ", text or "").strip()
    return len(_compare(raw)) >= 24 and len(_words(raw)) >= 4


def classify_claim(claim: dict, registry) -> dict:
    """Return a copy with classification, candidates, resolution, and review requirement."""
    text = claim.get("claim_text") or ""
    row = dict(claim)
    row["candidate_evidence_ids"] = []
    row["candidate_sources"] = []
    if _template(text):
        row.update(classification="TEMPLATE_TEXT", resolution="RETAIN_TEMPLATE",
                   disposition="RETAIN_AS_TEMPLATE", review_requirement="NONE")
        return row
    if _non_material(text):
        row.update(classification="NON_MATERIAL", resolution="DROP_FRAGMENT",
                   disposition="REMOVE_UNSUPPORTED_TEXT", review_requirement="NONE")
        return row
    if "[" in text and "]" in text:
        row.update(classification="PLACEHOLDER", resolution="CLASSIFY_PLACEHOLDER",
                   disposition="RETAIN_AS_MANUAL_REQUIRED", review_requirement="REVIEW_REQUIRED")
        return row
    items = list(getattr(registry, "items", []) or [])
    study_id = getattr(registry, "study_id", "") or ""
    needle = _compare(text)
    contained, foreign = [], []
    for item in items:
        source = _compare(getattr(item, "content", "") or "")
        if not needle or not source or not _substantive(text):
            continue
        if needle in source or source in needle:
            item_study = getattr(item, "study_id", "") or ""
            if study_id and item_study and item_study != study_id:
                foreign.append(item)
            else:
                contained.append(item)
    if foreign and not contained:
        row.update(classification="FOREIGN_SOURCE", resolution="QUARANTINE",
                   disposition="REJECT_FOREIGN_EVIDENCE", review_requirement="BLOCKED",
                   candidate_evidence_ids=[i.evidence_id for i in foreign[:4]])
        return row
    if contained:
        claim_numbers = _numbers(text)
        source_numbers = set()
        for item in contained:
            source_numbers |= _numbers(getattr(item, "content", "") or "")
        missing_numbers = sorted(claim_numbers - source_numbers)
        row["candidate_evidence_ids"] = [i.evidence_id for i in contained[:4]]
        row["candidate_sources"] = [
            {"evidence_id": i.evidence_id, "source_document": i.source_document,
             "source_page": i.source_page, "source_type": i.source_type,
             "fact_status": i.evidence_status}
            for i in contained[:4]
        ]
        if missing_numbers and claim_numbers:
            row.update(classification="PARTIALLY_SUPPORTED", resolution="REVIEW_PARTIAL",
                       disposition="RETAIN_AS_REVIEW_REQUIRED",
                       review_requirement="REVIEW_REQUIRED")
        elif claim.get("evidence_ids"):
            row.update(classification="SUPPORTED", resolution="RETAIN",
                       disposition="ACCEPT_AS_SUPPORTED", review_requirement="NONE")
        else:
            row.update(classification="MISSING_PROVENANCE", resolution="LINK_PROVENANCE",
                       disposition="ACCEPT_AS_SUPPORTED", review_requirement="NONE")
            row["evidence_ids"] = row["candidate_evidence_ids"][:1]
            row["source_document"] = contained[0].source_document
            row["source_page"] = contained[0].source_page
            row["source_type"] = contained[0].source_type
            row["fact_status"] = contained[0].evidence_status
            row["validation_status"] = "SUPPORTED"
        return row
    corrected = _supported_lines(text, items, study_id)
    if corrected:
        row["candidate_evidence_ids"] = [i.evidence_id for i in corrected[:4]]
        row["candidate_sources"] = [
            {"evidence_id": i.evidence_id, "source_document": i.source_document,
             "source_page": i.source_page, "source_type": i.source_type,
             "fact_status": i.evidence_status}
            for i in corrected[:4]
        ]
        row["evidence_ids"] = row["candidate_evidence_ids"][:1]
        row["source_document"] = corrected[0].source_document
        row["source_page"] = corrected[0].source_page
        row.update(classification="SUPPORTED", resolution="ACCEPT_WITH_CORRECTION",
                   disposition="ACCEPT_WITH_CORRECTION", review_requirement="NONE",
                   validation_status="SUPPORTED")
        return row
    row.update(classification="UNVERIFIED", resolution="BLOCK_UNSUPPORTED",
               disposition="RETAIN_AS_REVIEW_REQUIRED", review_requirement="REVIEW_REQUIRED")
    return row


def _supported_lines(text: str, items, study_id: str) -> list:
    """Accept a glued heading-plus-sentence when every substantive line is copied exactly."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    substantive = [ln for ln in lines if _substantive(ln)]
    if len(substantive) < 1 or len(lines) == 1:
        return []
    matched = []
    for line in substantive:
        needle = _compare(line)
        hit = None
        for item in items:
            source = _compare(getattr(item, "content", "") or "")
            item_study = getattr(item, "study_id", "") or ""
            if study_id and item_study and item_study != study_id:
                continue
            if needle and source and (needle in source or source in needle):
                if _numbers(line) <= _numbers(getattr(item, "content", "") or ""):
                    hit = item
                    break
        if hit is None:
            return []
        matched.append(hit)
    return matched


def audit_claims(claims: list[dict], registry) -> dict:
    rows = [classify_claim(c, registry) for c in claims or []]
    counts = {}
    for row in rows:
        key = row.get("classification", "UNVERIFIED")
        counts[key] = counts.get(key, 0) + 1
    return {
        "claims": rows,
        "counts": counts,
        "critical": (counts.get("UNVERIFIED", 0) + counts.get("CONTRADICTED", 0)
                     + counts.get("FOREIGN_SOURCE", 0) + counts.get("PARTIALLY_SUPPORTED", 0)),
    }
