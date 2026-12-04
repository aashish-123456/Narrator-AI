"""Abbreviation intelligence over validated Protocol, SAP and TLF evidence.

Candidates come from the evidence text already stored. Expansions are accepted only
when the source text supports them. Identical expansions collapse to one entry.
Distinct supported meanings stay separate and are flagged. GPT-OSS may compare
candidates when use_llm=True; a model expansion that is not in the candidate set is discarded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PROMPT_VERSION = "CSR_ABBREVIATION_V1"

ABBREVIATION_SYSTEM_PROMPT = (
    "You compare abbreviation candidates already extracted from one study package. "
    "Use only the candidate expansions and their source context. "
    "Do not invent an expansion from general knowledge. "
    "Do not merge two candidates merely because the abbreviation spelling matches "
    "when their expansions differ. "
    "If the expansions are the same, return one canonical expansion and every supporting evidence id. "
    "If they differ and both are supported, set conflict_status to UNRESOLVED and leave "
    "validated_expansion empty. "
    "Reply with ONE JSON object: {\"decisions\":[{\"normalized_key\":\"\",\"validated_expansion\":\"\","
    "\"evidence_ids\":[],\"conflict_status\":\"NONE|UNRESOLVED\",\"reason\":\"\"}]}"
)

_CODE_RE = re.compile(r"^[A-Z]{1,8}\d[\w./-]*$")
_EQ_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z][A-Za-z0-9/\-]{1,14})\s*=\s*([A-Za-z][^,;\n.]{2,80})"
)


@dataclass
class AbbreviationRecord:
    abbreviation_id: str
    package_id: str
    canonical_abbreviation: str
    normalized_key: str
    candidate_expansion: str = ""
    validated_expansion: str = ""
    source_type: str = ""
    document_id: str = ""
    source_page: int = 0
    source_heading: str = ""
    source_evidence_id: str = ""
    source_context: str = ""
    occurrence_type: str = ""
    occurrence_count: int = 1
    first_occurrence: str = ""
    last_occurrence: str = ""
    study_specific: bool = True
    clinical_relevance: str = ""
    used_in_csr: bool = False
    definition_status: str = "UNDEFINED"
    conflict_status: str = "NONE"
    validation_status: str = "UNREVIEWED"
    review_required: bool = False
    sources: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def normalized_key(abbr: str) -> str:
    """Case-fold for grouping. The displayed abbreviation is stored separately."""
    return re.sub(r"\s+", "", (abbr or "")).casefold()


def _norm_expansion(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip(" .,;:")).casefold()


_FUNCTION_WORDS = {"for", "of", "the", "and"}


def _orthographic_key(text: str) -> str:
    """Punctuation and hyphen differences only. Endoscope/endoscopy and severe/serious stay distinct."""
    folded = _norm_expansion(text).replace("-", " ").replace("–", " ")
    folded = re.sub(r"[^\w\s]", "", folded)
    return re.sub(r"\s+", " ", folded).strip()


def _same_expansion(a: str, b: str, abbr: str) -> bool:
    """Identical wording, punctuation-only variants, or one source phrase contains the other."""
    import csr_assembly as asm
    na, nb = _norm_expansion(a), _norm_expansion(b)
    if not na or not nb:
        return False
    if na == nb or _orthographic_key(a) == _orthographic_key(b):
        return True
    wa = [w for w in _orthographic_key(a).split() if w not in _FUNCTION_WORDS]
    wb = [w for w in _orthographic_key(b).split() if w not in _FUNCTION_WORDS]
    if wa and wa == wb and asm._abbr_acronym_match(abbr, a) and asm._abbr_acronym_match(abbr, b):
        return True
    if na in nb or nb in na:
        return asm._abbr_acronym_match(abbr, a) and asm._abbr_acronym_match(abbr, b)
    return False


class AbbreviationIntelligenceEngine:
    def __init__(self, package_id: str, study_id: str = ""):
        self.package_id = package_id
        self.study_id = study_id or ""

    def discover(self, items) -> list[dict]:
        import csr_assembly as asm
        found = []
        for it in items or []:
            if self.study_id and getattr(it, "study_id", "") and getattr(it, "study_id") != self.study_id:
                continue
            if (getattr(it, "identity_status", "") or "") == "FOREIGN":
                continue
            blobs = [(getattr(it, "content", "") or "", "NARRATIVE")]
            cap = getattr(it, "caption", "") or ""
            if cap:
                blobs.append((cap, "FOOTNOTE"))
            grid = getattr(it, "table_data", None)
            if isinstance(grid, dict):
                headers = grid.get("headers") or grid.get("columns") or []
                if headers:
                    blobs.append((" | ".join(str(h) for h in headers), "TABLE_HEADER"))
            for text, where in blobs:
                found.extend(self._scan(text, it, where, asm))
        return found

    def _scan(self, text: str, it, where: str, asm) -> list[dict]:
        if not text:
            return []
        flat = re.sub(r"\s+", " ", text)
        rows = []

        def add(abbr, expansion, kind):
            if not asm._abbr_is_key(abbr) or asm._ABBR_LABEL.match(abbr):
                return
            if abbr.upper() in asm._ABBR_STOPACR:
                return
            rows.append(self._row(it, abbr, expansion or "", kind or where, flat))

        for m in asm._ABBR_PAIR.finditer(flat):
            key, dfn = m.group(1), m.group(2)
            add(key, dfn if asm._abbr_def_ok(key, dfn) else "", "EXPLICIT_LIST")
        for m in asm._ABBR_PAREN.finditer(flat):
            before, abbr = m.group(1), m.group(2)
            add(abbr, asm._abbr_expand_paren(before, abbr), "PARENTHETICAL")
        for m in asm._ABBR_PAREN_REV.finditer(flat):
            abbr, full = m.group(1), " ".join(m.group(2).split())
            if asm._abbr_acronym_match(abbr, full) or asm._abbr_def_ok(abbr, full):
                add(abbr, full, "PARENTHETICAL")
        for m in _EQ_RE.finditer(flat):
            abbr, full = m.group(1), m.group(2).strip()
            if asm._abbr_def_ok(abbr, full) or asm._abbr_acronym_match(abbr, full):
                add(abbr, full, "EXPLICIT_LIST")
        for m in asm._ABBR_ACRONYM.finditer(flat):
            add(m.group(1), "", "BARE_USE")
        return rows

    def _row(self, it, abbr, expansion, kind, context) -> dict:
        eid = getattr(it, "evidence_id", "") or ""
        page = int(getattr(it, "source_page", 0) or 0)
        return {
            "abbreviation": abbr,
            "normalized_key": normalized_key(abbr),
            "expansion": " ".join((expansion or "").split()).strip(" .,;:"),
            "source_type": getattr(it, "source_type", "") or "",
            "document_id": getattr(it, "source_document", "") or "",
            "source_page": page,
            "source_heading": getattr(it, "source_heading", "") or "",
            "source_evidence_id": eid,
            "source_context": (context or "")[:240],
            "occurrence_type": kind,
            "study_id": getattr(it, "study_id", "") or "",
        }

    def reconcile(self, candidates: list[dict], *, csr_text: str = "",
                  include_source_inventory: bool = False, use_llm: bool = False) -> dict:
        """Group candidates. Same expansion -> one record. Different supported expansions -> conflict."""
        grouped: dict[str, list] = {}
        for c in candidates or []:
            grouped.setdefault(c["normalized_key"], []).append(c)
        model_notes = self._model_compare(grouped) if use_llm else {"applied": False, "rejected": []}
        records = []
        n = 1
        for key, group in grouped.items():
            display = _display_form(group)
            expansions = []
            for c in group:
                exp = c.get("expansion") or ""
                if exp and not any(_same_expansion(exp, prev, display) for prev in expansions):
                    expansions.append(exp)
            code = bool(_CODE_RE.match(display)) and not expansions
            conflict = len(expansions) > 1
            if code:
                status, validated, review = "NOT_AN_ABBREVIATION", "", False
                conflict_status = "NONE"
            elif conflict:
                status, validated, review = "CONFLICT", "", True
                conflict_status = "UNRESOLVED"
            elif expansions:
                status, validated, review = "DEFINED", expansions[0], False
                conflict_status = "NONE"
            else:
                status, validated, review = "UNDEFINED", "", True
                conflict_status = "NONE"
            if model_notes.get("applied") and key in model_notes.get("rejected", []):
                validated, status, review = "", "MODEL_EXPANSION_REJECTED", True
            used = _used(display, csr_text)
            primary = next((c for c in group if c.get("expansion")), group[0])
            rec = AbbreviationRecord(
                abbreviation_id=f"AB-{n:05d}",
                package_id=self.package_id,
                canonical_abbreviation=display,
                normalized_key=key,
                candidate_expansion=expansions[0] if len(expansions) == 1 else "",
                validated_expansion=validated,
                source_type=primary.get("source_type", ""),
                document_id=primary.get("document_id", ""),
                source_page=int(primary.get("source_page") or 0),
                source_heading=primary.get("source_heading", ""),
                source_evidence_id=primary.get("source_evidence_id", ""),
                source_context=primary.get("source_context", ""),
                occurrence_type=primary.get("occurrence_type", ""),
                occurrence_count=len(group),
                first_occurrence=primary.get("source_evidence_id", ""),
                last_occurrence=group[-1].get("source_evidence_id", ""),
                used_in_csr=used,
                definition_status=status,
                conflict_status=conflict_status,
                validation_status="SUPPORTED" if validated else "REVIEW",
                review_required=review or (used and not validated),
                sources=[{k: c.get(k) for k in (
                    "source_type", "document_id", "source_page", "source_evidence_id", "expansion"
                )} for c in group if c.get("expansion") or c.get("occurrence_type") != "BARE_USE"][:12],
            )
            records.append(rec)
            n += 1
        accepted, excluded = [], []
        for rec in records:
            if rec.definition_status == "NOT_AN_ABBREVIATION":
                excluded.append(rec)
            elif rec.conflict_status == "UNRESOLVED":
                accepted.append(rec)
            elif rec.used_in_csr and rec.validated_expansion:
                accepted.append(rec)
            elif rec.used_in_csr and not rec.validated_expansion:
                accepted.append(rec)
            elif include_source_inventory and rec.validated_expansion:
                accepted.append(rec)
            else:
                excluded.append(rec)
        accepted.sort(key=lambda r: r.canonical_abbreviation.casefold())
        return {
            "records": records,
            "accepted": accepted,
            "excluded": excluded,
            "model": model_notes,
            "qa": self.qa_report(records, accepted, excluded),
        }

    def _model_compare(self, grouped: dict) -> dict:
        try:
            import csr_reasoning
            rc = csr_reasoning.client()
            if not rc.available():
                return {"applied": False, "reason": "CSR_REASONING_UNAVAILABLE", "rejected": []}
        except Exception:
            return {"applied": False, "reason": "CSR_REASONING_UNAVAILABLE", "rejected": []}
        payload = []
        allowed = {}
        for key, group in grouped.items():
            exps = sorted({c.get("expansion", "") for c in group if c.get("expansion")})
            allowed[key] = {_norm_expansion(e) for e in exps}
            payload.append({"normalized_key": key, "forms": sorted({c["abbreviation"] for c in group}),
                            "expansions": [{"text": c.get("expansion", ""),
                                            "evidence_id": c.get("source_evidence_id", ""),
                                            "source_type": c.get("source_type", "")} for c in group if c.get("expansion")]})
        if not payload:
            return {"applied": False, "reason": "no_defined_candidates", "rejected": []}
        import json
        raw = rc.reconcile_abbreviations(
            ABBREVIATION_SYSTEM_PROMPT, json.dumps({"candidates": payload})[:12000],
            prompt_version=PROMPT_VERSION)
        rejected = []
        if not isinstance(raw, dict):
            return {"applied": False, "reason": "no_model_json", "rejected": []}
        for d in raw.get("decisions") or []:
            key = normalized_key(d.get("normalized_key") or "")
            exp = d.get("validated_expansion") or ""
            if exp and _norm_expansion(exp) not in allowed.get(key, set()):
                rejected.append(key)
        return {"applied": True, "rejected": rejected, "raw_decision_count": len(raw.get("decisions") or [])}

    def qa_report(self, records, accepted, excluded) -> dict:
        return {
            "discovered": len(records),
            "accepted": [r.canonical_abbreviation for r in accepted],
            "excluded": [r.canonical_abbreviation for r in excluded],
            "conflicts": [r.canonical_abbreviation for r in records if r.conflict_status == "UNRESOLVED"],
            "conflict_details": [
                {"abbreviation": r.canonical_abbreviation,
                 "classification": "GENUINE_UNRESOLVED_CONFLICT",
                 "candidate_expansions": sorted({s.get("expansion", "") for s in r.sources if s.get("expansion")}),
                 "evidence_ids": sorted({s.get("source_evidence_id", "") for s in r.sources if s.get("source_evidence_id")}),
                 "review_status": "REVIEW_REQUIRED",
                 "reason": "Distinct source expansions; none was selected."}
                for r in records if r.conflict_status == "UNRESOLVED"
            ],
            "missing_definitions": [r.canonical_abbreviation for r in records
                                    if r.used_in_csr and r.definition_status == "UNDEFINED"],
            "undefined_details": [
                {"abbreviation": r.canonical_abbreviation,
                 "classification": "UNDEFINED_IN_AVAILABLE_SOURCES",
                 "reason": "No explicit or contextual expansion in the package sources.",
                 "review_status": "REVIEW_REQUIRED",
                 "used_in_csr": True}
                for r in records if r.used_in_csr and r.definition_status == "UNDEFINED"
            ],
            "duplicates_consolidated": sum(1 for r in records if r.occurrence_count > 1),
            "foreign_excluded": True,
        }


def _display_form(group: list[dict]) -> str:
    forms = [c.get("abbreviation") or "" for c in group if c.get("abbreviation")]
    return max(forms, key=lambda s: (sum(ch.isupper() for ch in s), len(s))) if forms else ""


def _used(abbr: str, csr_text: str) -> bool:
    if not abbr or not csr_text:
        return False
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(abbr) + r"(?![A-Za-z0-9])", csr_text) is not None


def final_abbreviation_rows(accepted: list) -> list[dict]:
    """Fields rendered into the CSR abbreviation section. Unresolved conflicts stay visible."""
    rows = []
    for r in accepted:
        if r.definition_status == "NOT_AN_ABBREVIATION":
            continue
        rows.append({
            "Abbreviation": r.canonical_abbreviation,
            "Validated expansion": r.validated_expansion,
            "Supporting evidence IDs": sorted({s.get("source_evidence_id", "") for s in r.sources if s.get("source_evidence_id")}
                                              or ({r.source_evidence_id} if r.source_evidence_id else set())),
            "Source documents": sorted({s.get("document_id", "") for s in r.sources if s.get("document_id")}
                                       or ({r.document_id} if r.document_id else set())),
            "Source pages": sorted({s.get("source_page") for s in r.sources if s.get("source_page") is not None}
                                   or ({r.source_page} if r.source_page else set())),
            "Definition status": r.definition_status,
            "Review status": "REVIEW" if r.review_required else "ACCEPTED",
        })
    return rows
