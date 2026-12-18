"""Deterministic System-1 signals for the CSR RAG pipeline.

Three built-in, reproducible operations the pipeline uses -- NO external SDK or
vendor, no network, no model:

* ``classify``   -- label a chunk as Protocol / SAP / TLF / Irrelevant (Phase 1 triage).
* ``relevance``  -- rate a chunk's relevance to a CSR heading, 0.0..1.0 (Phase 3 gate).
* ``grounding``  -- is any claim/number in assembled text NOT supported by the source
                    chunks? (Phase 6 guardrail). Returns ``ungrounded`` True/False.

These are our own transparent heuristics; every result carries ``method`` and a
short ``rationale`` so the pipeline's audit trail records why each decision was
made. ``get_provider`` returns the single built-in provider.
"""
from __future__ import annotations

import os
import re
from typing import Protocol, Sequence, runtime_checkable

# Phase 1 triage labels, one source of truth for callers.
CLASSES = ("Protocol", "SAP", "TLF", "Irrelevant")

# Phase 3 gatekeeper threshold (drop a result-heading's top TLF chunk below this).
DROP_THRESHOLD = float(os.getenv("CSR_RELEVANCE_THRESHOLD", "0.85"))


@runtime_checkable
class SignalProviderLike(Protocol):
    name: str

    def classify(self, chunk_text: str, schema: Sequence[str] = CLASSES) -> dict: ...
    def relevance(self, chunk_text: str, heading: str, *, concepts: Sequence[str] = ()) -> dict: ...
    def grounding(self, assembled_text: str, source_texts: Sequence[str], *, question: str = "") -> dict: ...


_TLF_SIGNALS = re.compile(
    r"\btable\s+[0-9IVXLS]+|\bfigure\s+[0-9IVXLS]+|\blisting\b|\bn\s*=\s*\d|"
    r"\b\d+\s*\(\s*\d+(?:\.\d+)?\s*%\s*\)|\bp\s*[=<>]\s*0?\.\d|hazard\s+ratio|"
    r"\bci\b|confidence\s+interval|preferred\s+term|system\s+organ\s+class",
    re.I,
)
_SAP_SIGNALS = re.compile(
    r"statistical\s+analysis\s+plan|\bsap\b|analysis\s+(set|population)|"
    r"intention[- ]to[- ]treat|per[- ]protocol|imputation|missing\s+data|"
    r"primary\s+analysis\s+model|mixed[- ]model|last\s+observation|\bmmrm\b|"
    r"significance\s+level|two[- ]sided|covariate",
    re.I,
)
_PROTOCOL_SIGNALS = re.compile(
    r"\bprotocol\b|inclusion\s+criteria|exclusion\s+criteria|study\s+design|"
    r"primary\s+objective|secondary\s+objective|eligibility|randomi[sz]ation|"
    r"schedule\s+of\s+assessments|informed\s+consent|dose\s+regimen|endpoint",
    re.I,
)
_IRRELEVANT_SIGNALS = re.compile(
    r"page\s+\d+\s+of\s+\d+|confidential|table\s+of\s+contents|^\s*$|"
    r"copyright|all\s+rights\s+reserved",
    re.I,
)

_PROVENANCE_RE = re.compile(
    r"\[[^\]]*\]|"                                   # bracketed citations [Protocol: Section 4.1]
    r"\bpages?\s+\d+(?:\s*of\s*\d+)?|"               # page 10 / page 10 of 340
    r"\b(?:section|table|figure|appendix)\s+[0-9IVXLSA.\-]+|"  # section/table/figure numbers
    r"\bevidence[:\s]+[A-Za-z0-9\-]+",               # evidence: T1
    re.I,
)


def _signal_hits(pattern: re.Pattern, text: str) -> int:
    return len(pattern.findall(text or ""))


def _strip_provenance(text: str) -> str:
    """Remove provenance references so only clinical claims/numbers remain."""
    return _PROVENANCE_RE.sub(" ", text or "")


class SignalProvider:
    """Built-in deterministic signals (classify / relevance / grounding)."""

    name = "deterministic"

    def classify(self, chunk_text: str, schema: Sequence[str] = CLASSES) -> dict:
        text = chunk_text or ""
        if not text.strip() or (_signal_hits(_IRRELEVANT_SIGNALS, text) and len(text.strip()) < 40):
            return self._label("Irrelevant", 0.5, "empty or boilerplate chunk", schema)
        scores = {
            "TLF": _signal_hits(_TLF_SIGNALS, text) * 2.0,
            "SAP": _signal_hits(_SAP_SIGNALS, text) * 1.5,
            "Protocol": _signal_hits(_PROTOCOL_SIGNALS, text) * 1.0,
            "Irrelevant": _signal_hits(_IRRELEVANT_SIGNALS, text) * 0.5,
        }
        label = max(scores, key=scores.get)
        total = sum(v for v in scores.values() if v > 0)
        top = scores[label]
        if top <= 0:
            return self._label("Protocol", 0.34, "no distinctive signal; defaulted to Protocol", schema)
        confidence = round(top / total, 3) if total else 0.34
        return self._label(label, confidence, f"signal counts {scores}", schema)

    def relevance(self, chunk_text: str, heading: str, *, concepts: Sequence[str] = ()) -> dict:
        text = (chunk_text or "").casefold()
        head = (heading or "").casefold()
        concept_list = [c.casefold() for c in (concepts or []) if c]
        if not concept_list:
            concept_list = [w for w in re.findall(r"[a-z][a-z\-]{2,}", head)
                            if w not in {"and", "the", "for", "study", "results", "section"}]
        if not text or not concept_list:
            return {"score": 0.0, "method": "deterministic", "matched": [],
                    "rationale": "no concepts or empty chunk"}
        matched = [c for c in concept_list if c in text]
        base = len(matched) / max(1, len(concept_list))
        bonus = 0.0
        if _signal_hits(_TLF_SIGNALS, chunk_text or ""):
            bonus += 0.15
        if head and any(tok in head for tok in ("result", "adverse", "efficacy", "death", "exposure")) \
                and _signal_hits(_TLF_SIGNALS, chunk_text or ""):
            bonus += 0.1
        value = round(min(1.0, base + bonus), 3)
        return {"score": value, "method": "deterministic", "matched": matched,
                "rationale": f"{len(matched)}/{len(concept_list)} concepts matched; bonus {round(bonus,2)}"}

    def grounding(self, assembled_text: str, source_texts: Sequence[str], *, question: str = "") -> dict:
        """``ungrounded`` True == a claim/number not supported by the source chunks."""
        text = _strip_provenance(assembled_text or "")
        corpus = " ".join(source_texts or [])
        unsupported_numbers = []
        for number in re.findall(r"\b\d+(?:\.\d+)?%?\b", text):
            bare = number.rstrip("%")
            if number not in corpus and bare not in corpus:
                unsupported_numbers.append(number)
        zero_from_absence = bool(
            re.search(r"\b(zero\s+events?|no\s+deaths?|no\s+serious\s+adverse)\b", text, re.I)
        ) and not re.search(r"\b(zero\s+events?|no\s+deaths?|no\s+serious\s+adverse)\b", corpus, re.I)
        ungrounded = bool(unsupported_numbers) or zero_from_absence
        return {
            "ungrounded": ungrounded,
            "method": "deterministic",
            "unsupported_numbers": unsupported_numbers,
            "zero_from_absence": zero_from_absence,
            "rationale": "numbers not found in source chunks" if unsupported_numbers
            else ("absence stated as zero finding" if zero_from_absence else "all claims traceable to source"),
        }

    @staticmethod
    def _label(label: str, confidence: float, rationale: str, schema: Sequence[str]) -> dict:
        if label not in schema:
            label = "Irrelevant"
        return {"label": label, "confidence": float(confidence),
                "method": "deterministic", "rationale": rationale}


_PROVIDER: SignalProviderLike | None = None


def get_provider() -> SignalProviderLike:
    """Return the single built-in signal provider (no external dependency)."""
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = SignalProvider()
    return _PROVIDER
