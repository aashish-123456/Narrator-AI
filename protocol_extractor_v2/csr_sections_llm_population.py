"""Split-call LLM population for CSR §4–§14 (field-level engine).

Architecture (mirrors CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT.md):

  Step 0 — package classification once (study_package_gate), shared across all calls
  Phase A — §4–9  (protocol + SAP for 9.7; TLF routing prompt for pending markers)
  Phase B — §10–14 (SAP + TLF; prior §4–9 skeleton; TLF routing prompt)
  Phase C — §13 + optional synopsis conclusion notes (only from §10–12 output so far)

Each phase uses a trimmed system prompt (shared rules + section slice + TLF routing),
not the full stack, to stay within context for local models (e.g. gemma4:31b).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from csr_population_engine_prompt import (
    CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1,
    CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT,
    CSR_TLF_SUMMARY_AND_ROUTING_PROMPT,
)

Phase = Literal["4-9", "10-14", "13"]

_DIR = Path(__file__).resolve().parent
_SECTIONS_MD = CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT

# v3 prompt structure (CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT.md)
_PART_II_START = "## PART II — SECTION-BY-SECTION RULES"
_PART_II_B_START = "## PART II-B — SUB-SUBSECTION CONTENT & TABLE SPECIFICATIONS"
_PART_III_START = "## PART III — STYLE BASELINE"
_PART_IV_START = "## PART IV — SELF-AUDIT"
_S14_IMPL_START = "## Section 14 — implementation"
_SHARED_END = "## SECTION-BY-SECTION FIELD RULES"  # legacy v2 alias at EOF
_NEGATIVE_START = "## NEGATIVE EXAMPLES"
_AUDIT_START = "## SELF-AUDIT"
_MARKER_S4 = "### §4 Abbreviations"
_MARKER_S10 = "### §10 Study patients"
_MARKER_S13 = "### §13 Discussion"
_IIB_S4_8 = "### §4–§8"
_IIB_S9 = "### §9 Investigational plan"
_IIB_S10 = "### §10 Study patients"


@dataclass
class PackageClassificationState:
    """Step 0 result — one evaluation per uploaded package (cached by sig)."""

    sig: str
    package_status: str
    can_generate: bool
    block_reason: str
    strict_mode: bool
    canonical: dict
    documents: list[dict]
    diagnostic_mode: bool = False

    def to_dict(self) -> dict:
        return {
            "sig": self.sig,
            "package_status": self.package_status,
            "can_generate": self.can_generate,
            "block_reason": self.block_reason,
            "strict_mode": self.strict_mode,
            "canonical": self.canonical,
            "documents": self.documents,
            "diagnostic_mode": self.diagnostic_mode,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PackageClassificationState":
        return cls(
            sig=d.get("sig", ""),
            package_status=d.get("package_status", ""),
            can_generate=bool(d.get("can_generate")),
            block_reason=d.get("block_reason", ""),
            strict_mode=bool(d.get("strict_mode", True)),
            canonical=dict(d.get("canonical") or {}),
            documents=list(d.get("documents") or []),
            diagnostic_mode=bool(d.get("diagnostic_mode")),
        )

    def to_prompt_block(self) -> str:
        lines = [
            "STEP 0 — PACKAGE CLASSIFICATION (binding for all section builds in this run):",
            f"Package status: {self.package_status}",
            f"Strict identity gate: {self.strict_mode} (diagnostic={self.diagnostic_mode})",
            f"Canonical study: {json.dumps({k: v for k, v in self.canonical.items() if not k.startswith('_')}, ensure_ascii=False)}",
            "Documents:",
        ]
        for d in self.documents:
            tag = d.get("identity_status", "?")
            if self.diagnostic_mode and tag == "FOREIGN":
                tag = f"{tag} [still tag outputs [P]/[SAP]/[TLF] and ⚠️ — do not merge]"
            elif not self.diagnostic_mode and tag == "FOREIGN":
                tag = f"{tag} [EXCLUDED from inputs — do not use]"
            lines.append(
                f"  - {d.get('source_type')} {d.get('filename')}: {tag}"
                + (f" — {', '.join(d.get('mismatched_fields') or [])}" if d.get("mismatched_fields") else "")
            )
        if not self.can_generate and not self.diagnostic_mode:
            lines.append(f"GENERATION BLOCKED: {self.block_reason}")
        return "\n".join(lines)


@dataclass
class SectionsPopulationResult:
    phase: Phase
    sections: dict[str, str] = field(default_factory=dict)
    section14_inventory: list[dict] = field(default_factory=list)
    synopsis_conclusions: dict[str, str] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)
    audit_notes: list[str] = field(default_factory=list)
    llm_used: bool = False
    error: str = ""
    model: str = ""

    def to_dict(self) -> dict:
        return {
            "phase": self.phase,
            "sections": self.sections,
            "section14_inventory": self.section14_inventory,
            "synopsis_conclusions": self.synopsis_conclusions,
            "log": self.log,
            "audit_notes": self.audit_notes,
            "llm_used": self.llm_used,
            "error": self.error,
            "model": self.model,
        }


def package_signature(docs: list[dict], confirmations: list | None = None) -> str:
    conf = confirmations or []
    return "|".join(f"{d.get('kind')}:{d.get('name')}" for d in docs) + "#" + str(len(conf)) + "|" + ",".join(
        sorted(c.get("document_hash", "")[:8] for c in conf)
    )


def classify_package_step0(
    docs: list[dict],
    confirmations: list | None = None,
    *,
    diagnostic_mode: bool = False,
) -> PackageClassificationState:
    """Run Step 0 once (deterministic study_package_gate)."""
    import study_package_gate as spg

    sig = package_signature(docs, confirmations)
    assessment = spg.assess_package(docs, confirmations=confirmations or [])
    ok, reason = assessment.can_generate()
    canon = dict(assessment.canonical or {})
    canon.pop("_ctx", None)
    doc_rows = []
    for d in assessment.documents:
        doc_rows.append({
            "document_id": d.document_id,
            "filename": d.filename,
            "source_type": d.source_type,
            "identity_status": d.identity_status,
            "mismatched_fields": list(d.mismatched_fields or []),
            "study_id_candidates": list(d.study_id_candidates or [])[:3],
        })
    strict = not diagnostic_mode
    if diagnostic_mode:
        ok = True
        reason = ""
    return PackageClassificationState(
        sig=sig,
        package_status=assessment.package_status,
        can_generate=ok,
        block_reason=reason,
        strict_mode=strict,
        canonical=canon,
        documents=doc_rows,
        diagnostic_mode=diagnostic_mode,
    )


def _slice_between(text: str, start: str, end: str | None) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    if end:
        j = text.find(end, i + len(start))
        if j < 0:
            return text[i:].strip()
        return text[i:j].strip()
    return text[i:].strip()


def _slice_sections_md(start: str, end: str | None) -> str:
    return _slice_between(_SECTIONS_MD, start, end)


def _part_iib_slice(start: str, end: str | None) -> str:
    i = _SECTIONS_MD.find(_PART_II_B_START)
    if i < 0:
        return ""
    return _slice_between(_SECTIONS_MD[i:], start, end)


def _shared_rules_md() -> str:
    text = _SECTIONS_MD
    end = text.find(_PART_II_START)
    if end < 0:
        end = text.find(_SHARED_END)
    if end < 0:
        return text[:8000]
    return text[:end].strip()


def _style_part_md() -> str:
    return _slice_between(_SECTIONS_MD, _PART_III_START, _PART_IV_START)


def _part_iv_md() -> str:
    return _slice_between(_SECTIONS_MD, _PART_IV_START, _S14_IMPL_START)


def _section14_impl_md() -> str:
    return _slice_between(_SECTIONS_MD, _S14_IMPL_START, _NEGATIVE_START)


def _tail_rules_md() -> str:
    neg = _SECTIONS_MD.find(_NEGATIVE_START)
    if neg < 0:
        return ""
    return _SECTIONS_MD[neg:].strip()


def build_system_prompt(phase: Phase, *, include_tlf_routing: bool = True) -> str:
    """Trimmed system prompt for one phase (not the full stack)."""
    shared = _shared_rules_md()
    style = _style_part_md()
    audit = _part_iv_md()
    neg = _tail_rules_md()

    if phase == "4-9":
        body = "\n\n".join(
            p
            for p in (
                _slice_sections_md(_MARKER_S4, _MARKER_S10),
                _part_iib_slice(_IIB_S4_8, _IIB_S10),
            )
            if p.strip()
        )
        tail = "\n\n".join(p for p in (style, audit, neg) if p.strip())
    elif phase == "10-14":
        body = "\n\n".join(
            p
            for p in (
                _slice_sections_md(_MARKER_S10, _PART_II_B_START),
                _part_iib_slice(_IIB_S10, None),
                _section14_impl_md(),
            )
            if p.strip()
        )
        tail = "\n\n".join(p for p in (style, audit, neg) if p.strip())
    else:
        body = _slice_sections_md(_MARKER_S13, _PART_II_B_START)
        tail = "\n\n".join(
            p
            for p in (
                audit,
                _slice_sections_md(_AUDIT_START, None)
                or "Run Section 13 self-audit: only synthesize from §10–12 already presented.",
            )
            if p.strip()
        )

    parts = [shared, body, tail]
    if include_tlf_routing and phase in ("4-9", "10-14"):
        if phase == "10-14":
            parts.append(CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1)
        parts.append(CSR_TLF_SUMMARY_AND_ROUTING_PROMPT)
    return "\n\n---\n\n".join(p for p in parts if p.strip())


def _result_text(result, max_chars: int = 90000) -> str:
    if result is None:
        return ""
    for e in getattr(result, "exports", []) or []:
        if getattr(e, "fmt", "") == "markdown":
            md = e.data.decode("utf-8", "replace")
            md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
            return md[:max_chars]
    try:
        import fitz

        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        out = "\n".join(doc[p].get_text("text") for p in range(min(120, doc.page_count)))
        doc.close()
        return out[:max_chars]
    except Exception:
        return ""


def _tlf_digest(tlf_items: list, max_items: int = 24, per_item: int = 2500) -> str:
    if not tlf_items:
        return "(No TLF tables built — use [pending TLF] and Section 14 expected inventory.)"
    lines = []
    for it in tlf_items[:max_items]:
        name = getattr(it, "name", None) or it.get("name", "Table")
        md = getattr(it, "markdown", None) or it.get("markdown", "")
        summ = getattr(it, "summary", None) or it.get("summary", "")
        chunk = (md or "")[:per_item]
        lines.append(f"### {name}\nSummary: {summ}\n{chunk}")
    if len(tlf_items) > max_items:
        lines.append(f"... and {len(tlf_items) - max_items} more TLF items (truncated).")
    return "\n\n".join(lines)


def _user_prompt(
    phase: Phase,
    classification: PackageClassificationState,
    *,
    protocol_text: str,
    sap_text: str,
    tlf_digest: str,
    tlf_coverage_block: str = "",
    prior_sections: dict[str, str] | None,
    sections_10_12: dict[str, str] | None,
) -> str:
    schema = {
        "phase": phase,
        "sections": {"<ich_id>": "<markdown for that subsection>"},
        "section14_inventory": [{"title": "", "home_subsection": "", "status": "pending TLF|placed"}],
        "synopsis_conclusions": {
            "summary_efficacy": "only for phase 13 if results exist",
            "summary_safety": "",
            "overall_conclusion": "",
        },
        "log": [{"section": "", "source": "PROTOCOL|SAP|TLF", "rule": "", "placeholder_reason": ""}],
        "audit_notes": ["string"],
    }
    if phase != "10-14":
        del schema["section14_inventory"]
    if phase != "13":
        del schema["synopsis_conclusions"]

    parts = [
        f"Populate CSR content for phase {phase}. Return ONE JSON object matching this schema:\n"
        + json.dumps(schema, indent=2),
        "\nRules:",
        "- Apply the gating test: methodology from Protocol/SAP; results numbers only from TLF.",
        "- BEFORE marking any §10–§12 leaf complete: consult TOOL TLF SUBSECTION COVERAGE; "
        "if status=pending for that section_id, use G4 once (no numeric results).",
        "- Use placeholder grammar: [to be entered — <what> from <where>].",
        "- Every sub-subsection heading must appear; empty = placeholder, not omitted.",
        "- Flags must say what to verify against which source (no generic AI-verify).",
        classification.to_prompt_block(),
    ]
    if prior_sections and phase == "10-14":
        parts.append(
            "PRIOR §4–9 SKELETON (extend — do not contradict):\n"
            + json.dumps(prior_sections, ensure_ascii=False)[:12000]
        )
    if sections_10_12 and phase == "13":
        parts.append(
            "§10–§12 CONTENT TO SYNTHESIZE FROM (only source for §13 — add nothing new):\n"
            + json.dumps(sections_10_12, ensure_ascii=False)[:20000]
        )

    if phase in ("4-9", "13"):
        parts.append(f"PROTOCOL TEXT (excerpt):\n{protocol_text[:70000]}")
    if phase in ("4-9", "10-14"):
        parts.append(f"SAP TEXT (excerpt — primary for 9.7, 11 methods):\n{sap_text[:45000]}")
    if phase == "10-14":
        if tlf_coverage_block:
            parts.append(tlf_coverage_block)
        parts.append(f"TLF PACKAGE:\n{tlf_digest}")

    return "\n\n".join(parts)


def _call_llm(system: str, prompt: str, *, max_tokens: int = 6000) -> tuple[dict | None, str, str]:
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception as e:
        return None, f"LLM bridge unavailable: {e}", ""

    gw = gateway()
    if not getattr(gw, "available", False):
        return None, f"No LLM configured (provider={getattr(gw.provider, 'name', '?')})", ""

    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None, "LLM gate not initialised (_ORIG_JSON missing)", ""

    model = f"{gw.provider.name} · {gw.provider.model}"
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=system, prompt=prompt, images=None, max_tokens=max_tokens)
        )
    except Exception as e:
        return None, f"Model call failed: {type(e).__name__}: {e}", model

    if resp is None:
        return None, "Model returned nothing", model
    if not isinstance(getattr(resp, "data", None), dict):
        snip = (getattr(resp, "text", None) or "")[:200].replace("\n", " ")
        return None, f"Reply was not JSON — {snip}", model
    return resp.data, "", model


def run_phase(
    phase: Phase,
    classification: PackageClassificationState,
    *,
    protocol_result=None,
    sap_result=None,
    tlf_items: list | None = None,
    prior_4_9: dict[str, str] | None = None,
    sections_10_12: dict[str, str] | None = None,
    use_llm: bool = True,
) -> SectionsPopulationResult:
    """Run one LLM population phase."""
    out = SectionsPopulationResult(phase=phase)
    if not use_llm:
        out.error = "LLM disabled"
        return out
    if not classification.can_generate and not classification.diagnostic_mode:
        out.error = classification.block_reason or "Package identity gate blocked"
        return out

    system = build_system_prompt(phase)
    coverage_block = ""
    if phase == "10-14" and tlf_items is not None:
        try:
            import csr_subsection_tlf_coverage as _cov

            cov = _cov.build_subsection_tlf_coverage(tlf_items)
            coverage_block = _cov.coverage_prompt_block(cov, phase=phase)
        except Exception:
            coverage_block = ""

    prompt = _user_prompt(
        phase,
        classification,
        protocol_text=_result_text(protocol_result),
        sap_text=_result_text(sap_result),
        tlf_digest=_tlf_digest(tlf_items or []),
        tlf_coverage_block=coverage_block,
        prior_sections=prior_4_9,
        sections_10_12=sections_10_12,
    )
    data, err, model = _call_llm(system, prompt)
    out.model = model
    if err:
        out.error = err
        return out
    assert data is not None
    out.llm_used = True
    secs = data.get("sections")
    if isinstance(secs, dict):
        out.sections = {str(k): str(v) for k, v in secs.items() if v is not None}
    inv = data.get("section14_inventory")
    if isinstance(inv, list):
        out.section14_inventory = [x for x in inv if isinstance(x, dict)]
    sc = data.get("synopsis_conclusions")
    if isinstance(sc, dict):
        out.synopsis_conclusions = {str(k): str(v) for k, v in sc.items() if v}
    if isinstance(data.get("log"), list):
        out.log = [x for x in data["log"] if isinstance(x, dict)]
    if isinstance(data.get("audit_notes"), list):
        out.audit_notes = [str(x) for x in data["audit_notes"]]
    return out


def merge_sections_10_12(result_10_14: SectionsPopulationResult | dict | None) -> dict[str, str]:
    """Extract §10–§12 keys from a phase B result for phase C."""
    if result_10_14 is None:
        return {}
    secs = result_10_14.sections if isinstance(result_10_14, SectionsPopulationResult) else (result_10_14.get("sections") or {})
    out = {}
    for k, v in secs.items():
        ks = str(k)
        if ks == "10" or ks.startswith("10.") or ks == "11" or ks.startswith("11.") or ks == "12" or ks.startswith("12."):
            out[ks] = v
    return out
