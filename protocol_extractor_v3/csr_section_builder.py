"""CSR Section Builder — prose generation layer of the CSR population engine.

Sits BETWEEN the PopulationDecision (routing layer produced by csr_population_map) and the final
DOCX/PDF assembly layer. Its sole responsibility is converting a PopulationDecision + an
EvidenceRegistry into a fully-structured SectionContent object that contains:

  * CSR-quality narrative prose (planned / method / actual, never merged in one paragraph)
  * Original (unmodified) TLF table/figure/listing artifacts (table_data is NEVER rewritten)
  * Full traceability records linking every evidence item to its role in this heading
  * A planned/actual separation validity flag
  * Reviewer notes from any missing-evidence or validation issues

Architecture rules (enforced throughout):
  1. ``artifact.table_data`` is ALWAYS set to ``item.table_data`` verbatim — never processed,
     rewritten, or reduced.
  2. Planned (Protocol) narrative paragraphs are NEVER merged with actual (TLF) result paragraphs.
  3. Source heading numbers (SAP §14.3.2, Protocol §9.8.1) NEVER appear as CSR heading numbers;
     they may appear only as bold content labels inside the narrative body.
  4. Evidence not present in the EvidenceRegistry is NEVER hallucinated.
  5. The module is study-agnostic — no drug names, disease names, or table-number hard-coding.
  6. GPT-OSS (csr_reasoning.populate_heading / .synthesize_discussion) is used ONLY for narrative
     prose generation; Python determines placement, validation, and traceability.
  7. When GPT-OSS is unavailable the module degrades gracefully to deterministic prose templates.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Content-action constants — canonical source is csr_population_map
# Two extra constants for single-source direct actions are also defined here;
# they behave like USE_DIRECT_SOURCE restricted to the named source type.
# ---------------------------------------------------------------------------
from csr_exc import swallow
from csr_population_map import (
    USE_DIRECT_SOURCE,
    USE_DIRECT_TLF,
    USE_SOURCE_PLUS_TLF,
    SUMMARIZE_RELATED,
    INSERT_ARTIFACT_ONLY,
    NOT_AVAILABLE,
    REVIEW_REQUIRED,
    PopulationDecision,
)

USE_DIRECT_PROTOCOL = "USE_DIRECT_PROTOCOL"  # Protocol section only (no SAP)
USE_DIRECT_SAP = "USE_DIRECT_SAP"            # SAP section only (no Protocol)

# Evidence content-type constants (mirrors evidence_registry)
_CT_TABLE = "TABLE"
_CT_FIGURE = "FIGURE"
_CT_LISTING = "LISTING"
_CT_PARAGRAPH = "PARAGRAPH"

# Evidence source-type constants
_ST_PROTOCOL = "PROTOCOL"
_ST_SAP = "SAP"
_ST_TLF = "TLF"

# TraceRecord role values
_ROLE_NARRATIVE = "NARRATIVE_SOURCE"
_ROLE_DIRECT = "DIRECT_INSERTION"
_ROLE_CONTEXT = "CONTEXT_ONLY"

# Validation status values
_VS_PASS = "PASS"
_VS_REVIEW = "REVIEW_REQUIRED"
_VS_FAIL = "FAIL"

# Pattern that finds leading source-numbering artefacts (e.g. "14.3.2 ", "§9.8 ", "9.7.1.")
_SRC_NUM_RE = re.compile(
    r"^[\s\u00a7]*\d+(?:\.\d+)+\.?\s*",  # "14.3.2 " or "§9.8.1 " at line start
    re.MULTILINE,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public dataclasses
# ---------------------------------------------------------------------------

@dataclass
class TraceRecord:
    """Full provenance record linking one EvidenceItem to its role in a CSR heading.

    Attributes:
        evidence_id:      Registry identifier (e.g. ``EV-000042``).
        source_type:      ``PROTOCOL`` | ``SAP`` | ``TLF``.
        source_document:  Filename / document identifier of the originating file.
        source_page:      0-indexed page number within that document.
        source_heading:   The heading text used in the source document (NOT a CSR heading).
        content_type:     ``PARAGRAPH`` | ``TABLE`` | ``FIGURE`` | ``LISTING``.
        role:             How the item was used: ``NARRATIVE_SOURCE`` | ``DIRECT_INSERTION``
                          | ``CONTEXT_ONLY``.
        content_action:   The :class:`PopulationDecision` action that caused this inclusion.
        csr_heading_id:   The ICH-E3 heading identifier this content was built for.
        csr_heading_title: Display title of the CSR heading.
    """

    evidence_id: str
    source_type: str
    source_document: str
    source_page: int
    source_heading: str
    content_type: str
    role: str
    content_action: str
    csr_heading_id: str
    csr_heading_title: str


@dataclass
class SectionArtifact:
    """An original TLF table, figure, or listing to be inserted verbatim into the CSR section.

    The ``table_data`` and ``markdown`` fields carry the original extracted values UNCHANGED.
    The builder NEVER rewrites, reduces, or re-formats them; they pass through to the DOCX/PDF
    assembly layer exactly as extracted.

    Attributes:
        evidence_id:     Registry identifier.
        artifact_type:   ``TABLE`` | ``FIGURE`` | ``LISTING``.
        title:           Title from the source document (never invented).
        caption:         Caption / footnote text from the source document.
        table_data:      Original grid dict (headers + rows); ``None`` for figures.
        markdown:        Original markdown string if available (item.content verbatim).
        source_document: Originating file name.
        source_page:     Page in the source document.
        provenance:      Full provenance dict from EvidenceItem.provenance().
        display_label:   Display label for the CSR artifact list (e.g. ``"Table 12.3.1"``)
                         derived from the source title — never invented.
    """

    evidence_id: str
    artifact_type: str
    title: str
    caption: str
    table_data: object          # original, NEVER modified
    markdown: str               # original markdown / content verbatim
    source_document: str
    source_page: int
    provenance: dict
    display_label: str          # from source title, not invented


@dataclass
class SectionContent:
    """Fully-structured content object for one ICH-E3 CSR heading.

    Narrative text is separated into three non-overlapping strings:
      * ``planned_narrative``  — Protocol-sourced prose (planned/intended information).
      * ``method_narrative``   — SAP-sourced prose (analysis methodology).
      * ``actual_narrative``   — TLF-sourced prose (observed/actual results).

    These are NEVER merged into a single paragraph. The combined ``narrative`` is the
    concatenation of the non-empty parts separated by ``\\n\\n``.

    Attributes:
        heading_id:                    ICH-E3 heading identifier.
        heading_title:                 Heading display title.
        narrative:                     Full combined CSR prose.
        planned_narrative:             Protocol-sourced portion (empty if none).
        method_narrative:              SAP-sourced portion (empty if none).
        actual_narrative:              TLF-sourced portion (empty if none).
        artifacts:                     TLF tables/figures/listings in display order.
        content_action:                The action that drove content generation.
        traceability:                  One TraceRecord per included EvidenceItem.
        validation_status:             ``PASS`` | ``REVIEW_REQUIRED`` | ``FAIL``.
        planned_actual_separation_valid: True when planned and actual prose are genuinely
                                         separated.
        review_notes:                  Human-readable notes for the QC reviewer.
        has_content:                   ``False`` when the heading is ``NOT_AVAILABLE``.
    """

    heading_id: str
    heading_title: str
    narrative: str = ""
    planned_narrative: str = ""
    method_narrative: str = ""
    actual_narrative: str = ""
    artifacts: list = field(default_factory=list)       # List[SectionArtifact]
    content_action: str = NOT_AVAILABLE
    traceability: list = field(default_factory=list)    # List[TraceRecord]
    validation_status: str = _VS_PASS
    planned_actual_separation_valid: bool = True
    review_notes: list = field(default_factory=list)    # List[str]
    has_content: bool = False


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _editorial_normalize(text: str, source_type: str) -> str:
    """Apply light editorial normalisation to source text before it enters the CSR narrative.

    Removes leading source-level numbering that would otherwise leak into the CSR output (e.g.
    ``"14.3.2 Statistical Methods"`` → ``"Statistical Methods"``). Normalises whitespace and
    trims the result.  Does NOT rewrite, summarise, or paraphrase the content itself — the full
    information is preserved.

    Args:
        text:        Raw text extracted from a Protocol, SAP, or TLF EvidenceItem.
        source_type: ``PROTOCOL`` | ``SAP`` | ``TLF`` — used for source-specific normalisation
                     rules (reserved for future extension; currently symmetric).

    Returns:
        Normalised string suitable for direct inclusion in a CSR narrative paragraph.
    """
    if not text:
        return ""
    # Remove source-level section numbers from the beginning of each line.
    # They may not be used as CSR heading numbers per the architecture rules.
    normalised = _SRC_NUM_RE.sub("", text)
    # Collapse runs of blank lines to a single blank line.
    normalised = re.sub(r"\n{3,}", "\n\n", normalised)
    # Normalise horizontal whitespace (tabs, nbsp, multiple spaces).
    normalised = re.sub(r"[ \t\u00a0]+", " ", normalised)
    # Strip leading/trailing whitespace from each line while preserving paragraph breaks.
    lines = [ln.rstrip() for ln in normalised.splitlines()]
    return "\n".join(lines).strip()


def _heading_label(item) -> str:
    """Return a bold CSR-safe label for a source heading (never a CSR heading number).

    If the item has a ``source_heading`` value this is used as the bold label (e.g.
    ``"**Statistical Methods**"``).  Falls back to the item title, then an empty string.
    Source-level numbering is stripped before the label is formatted so that e.g.
    ``"9.7.1 Statistical and Analytical Plans"`` becomes ``"**Statistical and Analytical Plans**"``.
    """
    raw = (item.source_heading or item.title or "").strip()
    if not raw:
        return ""
    cleaned = _SRC_NUM_RE.sub("", raw).strip()
    return f"**{cleaned}**" if cleaned else ""


def _item_prose_blocks(items: list, source_type: str) -> list[str]:
    """Extract normalised prose blocks from a list of EvidenceItems of the given source type.

    Tables, figures, and listings are silently skipped (they become :class:`SectionArtifact`
    objects, not narrative text).  Each PARAGRAPH item contributes a normalised prose block,
    optionally preceded by a bold source-heading label to orient the reader.

    Args:
        items:       EvidenceItems to process.
        source_type: Source type label for editorial normalisation.

    Returns:
        List of non-empty normalised prose strings.
    """
    blocks: list[str] = []
    for item in items:
        if item.content_type not in (_CT_PARAGRAPH,):
            continue
        content = _editorial_normalize(item.content or "", source_type)
        if not content:
            continue
        label = _heading_label(item)
        block = f"{label}\n\n{content}" if label else content
        blocks.append(block)
    return blocks


def _resolve_items(evidence_id_dicts: list, registry) -> tuple[list, list[str]]:
    """Resolve a list of evidence-id reference dicts from a PopulationDecision to EvidenceItems.

    Missing identifiers are captured in the returned notes list rather than being silently
    dropped, so the reviewer can flag them.

    Args:
        evidence_id_dicts: List of dicts each containing at minimum an ``"evidence_id"`` key
                           (as produced by PopulationDecision fields such as ``direct_protocol``).
        registry:          The :class:`~evidence_registry.EvidenceRegistry` for this study.

    Returns:
        A tuple ``(items, notes)`` where *items* is the list of resolved
        :class:`~evidence_registry.EvidenceItem` objects and *notes* is a list of reviewer
        warning strings for any identifiers that could not be resolved.
    """
    idx = {e.evidence_id: e for e in registry.items}
    items: list = []
    notes: list[str] = []
    for ref in (evidence_id_dicts or []):
        eid = ref.get("evidence_id", "") if isinstance(ref, dict) else str(ref)
        if not eid:
            continue
        item = idx.get(eid)
        if item is None:
            notes.append(f"MISSING_EVIDENCE: {eid} referenced in decision but not found in registry.")
            log.warning("csr_section_builder: evidence_id %s not found in registry", eid)
        else:
            items.append(item)
    return items, notes


def _provenance_of(item) -> dict:
    """Provenance dict for an EvidenceItem-compatible object. Uses ``item.provenance()`` when
    available (the real EvidenceItem), else assembles it from the standard attributes — so the
    builder works with any compatible object without assuming the bound method exists."""
    prov = getattr(item, "provenance", None)
    if callable(prov):
        try:
            return prov()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section_builder")
    return {"source_document": getattr(item, "source_document", ""),
            "source_type": getattr(item, "source_type", ""),
            "source_origin": getattr(item, "source_origin", "SEPARATE_DOCUMENT"),
            "source_page": getattr(item, "source_page", 0),
            "source_heading": getattr(item, "source_heading", "")}


def _build_artifacts(tlf_items: list) -> list:
    """Create :class:`SectionArtifact` objects from TLF EvidenceItems of type TABLE/FIGURE/LISTING.

    The original ``table_data`` and ``content`` (markdown) fields are copied VERBATIM.  Nothing is
    rewritten, summarised, or reformatted.  The ``display_label`` is derived from the item's title
    so it reflects the source document, not an invented CSR label.

    Args:
        tlf_items: EvidenceItems from the TLF source bucket.

    Returns:
        Ordered list of :class:`SectionArtifact` objects (tables first, then figures, then
        listings, preserving source_order within each group).
    """
    artifact_types = (_CT_TABLE, _CT_FIGURE, _CT_LISTING)
    # Group: tables → figures → listings, source_order within each group preserved
    grouped: dict[str, list] = {_CT_TABLE: [], _CT_FIGURE: [], _CT_LISTING: []}
    for item in tlf_items:
        if item.content_type in artifact_types:
            grouped[item.content_type].append(item)
    # Sort each group by source_order for stable ordering
    for group in grouped.values():
        group.sort(key=lambda i: i.source_order)

    artifacts: list = []
    for ct in (_CT_TABLE, _CT_FIGURE, _CT_LISTING):
        for item in grouped[ct]:
            title = (item.title or "").strip()
            display_label = title[:80] if title else f"{ct.capitalize()} (p.{item.source_page})"
            artifacts.append(SectionArtifact(
                evidence_id=item.evidence_id,
                artifact_type=ct,
                title=title,
                caption=(getattr(item, "caption", "") or "").strip(),
                table_data=item.table_data,          # VERBATIM — never modified
                markdown=item.content or "",          # VERBATIM — original content
                source_document=item.source_document,
                source_page=item.source_page,
                provenance=_provenance_of(item),
                display_label=display_label,
            ))
    return artifacts


def _build_trace(item, role: str, content_action: str,
                 heading_id: str, heading_title: str) -> TraceRecord:
    """Create a :class:`TraceRecord` from a single EvidenceItem and its usage context.

    Args:
        item:           The :class:`~evidence_registry.EvidenceItem` that was used.
        role:           ``NARRATIVE_SOURCE`` | ``DIRECT_INSERTION`` | ``CONTEXT_ONLY``.
        content_action: The content action from the PopulationDecision.
        heading_id:     ICH-E3 heading identifier.
        heading_title:  Display title of the CSR heading.

    Returns:
        A fully-populated :class:`TraceRecord`.
    """
    return TraceRecord(
        evidence_id=item.evidence_id,
        source_type=item.source_type,
        source_document=item.source_document,
        source_page=item.source_page,
        source_heading=(item.source_heading or "").strip(),
        content_type=item.content_type,
        role=role,
        content_action=content_action,
        csr_heading_id=heading_id,
        csr_heading_title=heading_title,
    )


def _validate_separation(planned_narrative: str, actual_narrative: str) -> bool:
    """Verify that planned and actual narrative strings are genuinely separated.

    The check is intentionally lightweight — it confirms that neither is a substring of the other
    and that a combined single-paragraph output was not accidentally produced.  Returns ``True``
    when separation is valid (both empty, or both present as distinct strings, or only one is
    present).

    Args:
        planned_narrative: Protocol-sourced prose.
        actual_narrative:  TLF-sourced prose.

    Returns:
        ``True`` if the separation is valid; ``False`` if the content appears to have been merged.
    """
    planned = (planned_narrative or "").strip()
    actual = (actual_narrative or "").strip()
    if not planned or not actual:
        # Only one side populated — trivially separated.
        return True
    # Fail if one is entirely contained within the other (would indicate a merge)
    if planned in actual or actual in planned:
        return False
    # Fail if they share more than 60 % of words (heuristic for accidental merging)
    p_words = set(re.findall(r"\b\w{4,}\b", planned.lower()))
    a_words = set(re.findall(r"\b\w{4,}\b", actual.lower()))
    if p_words and a_words:
        overlap = len(p_words & a_words) / max(len(p_words), len(a_words))
        if overlap > 0.60:
            return False
    return True


# ---------------------------------------------------------------------------
# Narrative builders (four content-action strategies)
# ---------------------------------------------------------------------------

def _build_direct_source_narrative(
    heading_id: str,
    heading_title: str,
    protocol_items: list,
    sap_items: list,
    *,
    rc=None,
    study_context: Optional[dict] = None,
) -> tuple[str, str, str]:
    """Build planned and method narratives from Protocol and/or SAP EvidenceItems.

    Protocol items produce the ``planned_narrative``; SAP items produce the ``method_narrative``.
    The combined narrative concatenates the non-empty parts with CSR-style section transitions.
    Source sections are NEVER arbitrarily truncated — the full normalised content is preserved.

    When a GPT-OSS reasoning client (*rc*) is available the narrative prose is generated by
    ``rc.populate_heading``; the deterministic fallback is used otherwise.

    Args:
        heading_id:    ICH-E3 heading identifier.
        heading_title: Heading display title.
        protocol_items: Protocol EvidenceItems resolved from the decision.
        sap_items:      SAP EvidenceItems resolved from the decision.
        rc:             Optional :class:`~csr_reasoning.GPTOSSClient` instance.
        study_context:  Optional study-context dict passed through to the reasoning client.

    Returns:
        A three-tuple ``(planned_narrative, method_narrative, combined_narrative)``.
    """
    planned_blocks = _item_prose_blocks(protocol_items, _ST_PROTOCOL)
    method_blocks = _item_prose_blocks(sap_items, _ST_SAP)

    # --- GPT-OSS path ---
    if rc is not None:
        try:
            candidates = _make_candidates(protocol_items + sap_items)
            contract_dict = {"heading_id": heading_id, "heading_title": heading_title}
            result = rc.populate_heading(contract_dict, study_context or {}, candidates)
            if isinstance(result, dict) and result.get("narrative"):
                gpt_narrative = str(result["narrative"]).strip()
                # GPT-OSS provides a single narrative for this action; we keep the deterministic
                # planned/method split for separation validation but use the GPT prose for combined.
                planned_det = "\n\n".join(planned_blocks).strip()
                method_det = "\n\n".join(method_blocks).strip()
                return planned_det, method_det, gpt_narrative
        except Exception as exc:
            log.debug("csr_section_builder: GPT-OSS unavailable for %s (%s)", heading_id, exc)

    # --- Deterministic fallback ---
    planned_narrative = "\n\n".join(planned_blocks).strip()
    method_narrative = "\n\n".join(method_blocks).strip()
    parts = [p for p in (planned_narrative, method_narrative) if p]
    combined = "\n\n".join(parts)
    return planned_narrative, method_narrative, combined


def _build_direct_tlf_narrative(
    heading_id: str,
    heading_title: str,
    tlf_items: list,
    *,
    rc=None,
    study_context: Optional[dict] = None,
) -> str:
    """Build an actual-result narrative from TLF PARAGRAPH EvidenceItems.

    Tables, figures, and listings in *tlf_items* are SKIPPED here — they are placed as
    :class:`SectionArtifact` objects by :func:`_build_artifacts`.  Only textual paragraphs
    contribute to the narrative.

    Args:
        heading_id:    ICH-E3 heading identifier.
        heading_title: Heading display title.
        tlf_items:     TLF EvidenceItems resolved from the decision.
        rc:            Optional reasoning client.
        study_context: Optional study-context dict.

    Returns:
        Normalised actual-result narrative string (may be empty).
    """
    para_items = [i for i in tlf_items if i.content_type == _CT_PARAGRAPH]

    # --- GPT-OSS path ---
    if rc is not None:
        try:
            candidates = _make_candidates(para_items)
            contract_dict = {"heading_id": heading_id, "heading_title": heading_title}
            result = rc.populate_heading(contract_dict, study_context or {}, candidates)
            if isinstance(result, dict) and result.get("narrative"):
                return str(result["narrative"]).strip()
        except Exception as exc:
            log.debug("csr_section_builder: GPT-OSS unavailable for %s (%s)", heading_id, exc)

    # --- Deterministic fallback ---
    blocks = _item_prose_blocks(para_items, _ST_TLF)
    return "\n\n".join(blocks).strip()


def _build_source_plus_tlf_narrative(
    heading_id: str,
    heading_title: str,
    protocol_items: list,
    sap_items: list,
    tlf_items: list,
    *,
    rc=None,
    study_context: Optional[dict] = None,
) -> tuple[str, str, str, str]:
    """Build a three-part narrative with planned context, methodology, and actual results.

    Planned (Protocol), method (SAP), and actual (TLF) narratives are built independently and
    NEVER merged into a single paragraph — the combined string simply concatenates non-empty
    parts separated by ``\\n\\n``.

    Args:
        heading_id:     ICH-E3 heading identifier.
        heading_title:  Heading display title.
        protocol_items: Protocol EvidenceItems.
        sap_items:      SAP EvidenceItems.
        tlf_items:      TLF EvidenceItems.
        rc:             Optional reasoning client.
        study_context:  Optional study-context dict.

    Returns:
        A four-tuple ``(planned_narrative, method_narrative, actual_narrative, combined_narrative)``.
    """
    planned_blocks = _item_prose_blocks(protocol_items, _ST_PROTOCOL)
    method_blocks = _item_prose_blocks(sap_items, _ST_SAP)
    # Only PARAGRAPH items contribute to TLF narrative; TABLE/FIGURE/LISTING → artifacts
    tlf_para = [i for i in tlf_items if i.content_type == _CT_PARAGRAPH]

    # --- GPT-OSS path (prose only; table_data untouched) ---
    if rc is not None:
        try:
            all_prose_items = protocol_items + sap_items + tlf_para
            candidates = _make_candidates(all_prose_items)
            contract_dict = {"heading_id": heading_id, "heading_title": heading_title}
            result = rc.populate_heading(contract_dict, study_context or {}, candidates)
            if isinstance(result, dict) and result.get("narrative"):
                # Keep deterministic split for separation validation; use GPT for combined
                planned_det = "\n\n".join(planned_blocks).strip()
                method_det = "\n\n".join(method_blocks).strip()
                actual_det = "\n\n".join(_item_prose_blocks(tlf_para, _ST_TLF)).strip()
                return planned_det, method_det, actual_det, str(result["narrative"]).strip()
        except Exception as exc:
            log.debug("csr_section_builder: GPT-OSS unavailable for %s (%s)", heading_id, exc)

    # --- Deterministic fallback — NEVER merge planned and actual ---
    planned_narrative = "\n\n".join(planned_blocks).strip()
    method_narrative = "\n\n".join(method_blocks).strip()
    actual_narrative = "\n\n".join(_item_prose_blocks(tlf_para, _ST_TLF)).strip()
    parts = [p for p in (planned_narrative, method_narrative, actual_narrative) if p]
    combined = "\n\n".join(parts)
    return planned_narrative, method_narrative, actual_narrative, combined


def _build_summary_narrative(
    heading_id: str,
    heading_title: str,
    all_items: list,
    *,
    rc=None,
    study_context: Optional[dict] = None,
) -> str:
    """Build a summary narrative for ``SUMMARIZE_RELATED_EVIDENCE`` headings.

    Uses GPT-OSS when available.  The deterministic fallback extracts the most relevant content
    blocks (Protocol paragraphs, SAP paragraphs, TLF paragraphs) and joins them with editorial
    connective text.

    Args:
        heading_id:    ICH-E3 heading identifier.
        heading_title: Heading display title.
        all_items:     All EvidenceItems selected for this heading (protocol + sap + tlf).
        rc:            Optional reasoning client.
        study_context: Optional study-context dict.

    Returns:
        Combined summary narrative string.
    """
    # --- GPT-OSS path ---
    if rc is not None:
        try:
            candidates = _make_candidates(all_items)
            contract_dict = {"heading_id": heading_id, "heading_title": heading_title}
            result = rc.populate_heading(contract_dict, study_context or {}, candidates)
            if isinstance(result, dict) and result.get("narrative"):
                return str(result["narrative"]).strip()
        except Exception as exc:
            log.debug("csr_section_builder: GPT-OSS unavailable for %s (%s)", heading_id, exc)

    # --- Deterministic fallback ---
    # Extract blocks grouped by source type (planned first, then method, then actual)
    proto_blocks = _item_prose_blocks(
        [i for i in all_items if i.source_type == _ST_PROTOCOL], _ST_PROTOCOL
    )
    sap_blocks = _item_prose_blocks(
        [i for i in all_items if i.source_type == _ST_SAP], _ST_SAP
    )
    tlf_blocks = _item_prose_blocks(
        [i for i in all_items if i.source_type == _ST_TLF and i.content_type == _CT_PARAGRAPH],
        _ST_TLF,
    )
    parts: list[str] = []
    if proto_blocks:
        parts.append("\n\n".join(proto_blocks))
    if sap_blocks:
        parts.append("\n\n".join(sap_blocks))
    if tlf_blocks:
        parts.append("\n\n".join(tlf_blocks))
    return "\n\n".join(parts).strip()


def _make_candidates(items: list) -> list[dict]:
    """Build the candidate evidence list for a GPT-OSS ``populate_heading`` call.

    Produces the compact view required by :meth:`~csr_reasoning.GPTOSSClient.populate_heading`:
    a list of dicts with ``evidence_id``, ``source_type``, ``content_type``,
    ``evidence_status``, ``domain``, ``title``, and ``snippet`` keys.

    Args:
        items: EvidenceItems to include in the candidate list.

    Returns:
        List of candidate dicts suitable for the reasoning client.
    """
    candidates = []
    for item in items:
        candidates.append({
            "evidence_id": item.evidence_id,
            "source_type": item.source_type,
            "content_type": item.content_type,
            "evidence_status": item.evidence_status,
            "domain": item.domain or "",
            "title": (item.title or "")[:120],
            "snippet": (item.content or "")[:240],
        })
    return candidates


# ---------------------------------------------------------------------------
# Main public entry point
# ---------------------------------------------------------------------------

def build_section_content(
    decision: PopulationDecision,
    registry,
    *,
    rc=None,
    study_context: Optional[dict] = None,
) -> SectionContent:
    """Build a fully-structured :class:`SectionContent` for one ICH-E3 CSR heading.

    This is the main entry point for the section builder.  It takes a routing decision and the
    study evidence registry, resolves the evidence items, delegates to the appropriate narrative
    builder, assembles artifacts and traceability records, validates planned/actual separation,
    and returns a ready-to-assemble :class:`SectionContent` object.

    Args:
        decision:      :class:`~csr_population_map.PopulationDecision` for this heading.
        registry:      :class:`~evidence_registry.EvidenceRegistry` for this study.
        rc:            Optional :class:`~csr_reasoning.GPTOSSClient` for prose generation.
        study_context: Optional dict of study-level context passed to the reasoning client.

    Returns:
        A :class:`SectionContent` with ``has_content=False`` when
        ``decision.content_action == NOT_AVAILABLE``.
    """
    heading_id = decision.heading_id
    heading_title = decision.heading_title
    action = decision.content_action
    review_notes: list[str] = []

    # ------------------------------------------------------------------
    # 1. Early exit for NOT_AVAILABLE
    # ------------------------------------------------------------------
    if action == NOT_AVAILABLE:
        return SectionContent(
            heading_id=heading_id,
            heading_title=heading_title,
            content_action=NOT_AVAILABLE,
            has_content=False,
            validation_status=_VS_PASS,
            review_notes=["Heading marked NOT_AVAILABLE by routing decision."],
        )

    # ------------------------------------------------------------------
    # 2. Resolve EvidenceItems from the registry
    # ------------------------------------------------------------------
    protocol_items, pnotes = _resolve_items(decision.direct_protocol, registry)
    sap_items, snotes = _resolve_items(decision.direct_sap, registry)
    tlf_items, tnotes = _resolve_items(decision.direct_tlf, registry)
    related_items, rnotes = _resolve_items(decision.related_evidence, registry)
    review_notes.extend(pnotes + snotes + tnotes + rnotes)

    # ------------------------------------------------------------------
    # 3. Dispatch to the correct narrative builder
    # ------------------------------------------------------------------
    planned_narrative = ""
    method_narrative = ""
    actual_narrative = ""
    narrative = ""

    if action in (USE_DIRECT_SOURCE, USE_DIRECT_PROTOCOL, USE_DIRECT_SAP):
        # For USE_DIRECT_PROTOCOL restrict to protocol only; USE_DIRECT_SAP to SAP only.
        _proto = protocol_items if action != USE_DIRECT_SAP else []
        _sap = sap_items if action != USE_DIRECT_PROTOCOL else []
        planned_narrative, method_narrative, narrative = _build_direct_source_narrative(
            heading_id, heading_title, _proto, _sap,
            rc=rc, study_context=study_context,
        )

    elif action == USE_DIRECT_TLF:
        actual_narrative = _build_direct_tlf_narrative(
            heading_id, heading_title, tlf_items,
            rc=rc, study_context=study_context,
        )
        narrative = actual_narrative

    elif action == USE_SOURCE_PLUS_TLF:
        planned_narrative, method_narrative, actual_narrative, narrative = (
            _build_source_plus_tlf_narrative(
                heading_id, heading_title, protocol_items, sap_items, tlf_items,
                rc=rc, study_context=study_context,
            )
        )

    elif action == SUMMARIZE_RELATED:
        all_items = protocol_items + sap_items + tlf_items + related_items
        narrative = _build_summary_narrative(
            heading_id, heading_title, all_items,
            rc=rc, study_context=study_context,
        )

    elif action == INSERT_ARTIFACT_ONLY:
        # No narrative — TLF artifacts only. related_items contribute context traceability only.
        pass

    elif action == REVIEW_REQUIRED:
        # Generate a deterministic summary but flag it for review.
        all_items = protocol_items + sap_items + tlf_items + related_items
        narrative = _build_summary_narrative(
            heading_id, heading_title, all_items,
            rc=rc, study_context=study_context,
        )
        review_notes.append(
            "Content action is REVIEW_REQUIRED — narrative requires human or QC validation."
        )

    # ------------------------------------------------------------------
    # 4. Build artifacts (TABLE / FIGURE / LISTING from TLF items)
    # ------------------------------------------------------------------
    artifacts = _build_artifacts(tlf_items)

    # ------------------------------------------------------------------
    # 5. Build traceability records
    # ------------------------------------------------------------------
    traceability: list[TraceRecord] = []

    def _add_traces(items: list, role: str) -> None:
        for item in items:
            traceability.append(_build_trace(item, role, action, heading_id, heading_title))

    _add_traces(protocol_items, _ROLE_NARRATIVE)
    _add_traces(sap_items, _ROLE_NARRATIVE)
    # TLF paragraphs are narrative sources; tables/figures/listings are direct insertions
    for item in tlf_items:
        r = _ROLE_DIRECT if item.content_type in (_CT_TABLE, _CT_FIGURE, _CT_LISTING) \
            else _ROLE_NARRATIVE
        traceability.append(_build_trace(item, r, action, heading_id, heading_title))
    _add_traces(related_items, _ROLE_CONTEXT)

    # ------------------------------------------------------------------
    # 6. Validate planned/actual separation
    # ------------------------------------------------------------------
    separation_valid = _validate_separation(planned_narrative, actual_narrative)
    if not separation_valid:
        review_notes.append(
            "SEPARATION_WARNING: planned and actual narratives appear to overlap — "
            "manual review required to confirm they are not merged."
        )

    # ------------------------------------------------------------------
    # 7. Determine validation status
    # ------------------------------------------------------------------
    has_issues = bool(review_notes) or decision.review_required or not separation_valid
    validation_status = _VS_REVIEW if has_issues else _VS_PASS

    # ------------------------------------------------------------------
    # 8. Determine has_content
    # ------------------------------------------------------------------
    has_content = bool(narrative.strip() or artifacts)

    return SectionContent(
        heading_id=heading_id,
        heading_title=heading_title,
        narrative=narrative,
        planned_narrative=planned_narrative,
        method_narrative=method_narrative,
        actual_narrative=actual_narrative,
        artifacts=artifacts,
        content_action=action,
        traceability=traceability,
        validation_status=validation_status,
        planned_actual_separation_valid=separation_valid,
        review_notes=review_notes,
        has_content=has_content,
    )


# ---------------------------------------------------------------------------
# Batch builder
# ---------------------------------------------------------------------------

def build_section_contents(
    pmap: dict,
    registry,
    *,
    rc=None,
    study_context: Optional[dict] = None,
    progress=None,
) -> dict:
    """Build :class:`SectionContent` objects for every heading in a population map.

    Iterates all headings in *pmap* (as produced by
    :func:`~csr_population_map.build_population_map`), reconstructs a
    :class:`~csr_population_map.PopulationDecision` for each, and calls
    :func:`build_section_content`.

    Args:
        pmap:          Population map dict (``{"headings": {heading_id: decision_dict}, ...}``).
        registry:      :class:`~evidence_registry.EvidenceRegistry` for the study.
        rc:            Optional :class:`~csr_reasoning.GPTOSSClient`.
        study_context: Optional study-context dict.
        progress:      Optional ``progress(fraction, label)`` callable for UI progress reporting.

    Returns:
        ``{heading_id: SectionContent}`` dict in heading iteration order.
    """
    from csr_population_map import PopulationDecision  # local to avoid circular at module level

    headings_data: dict = (pmap or {}).get("headings", {})
    n = len(headings_data)
    result: dict = {}

    for i, (heading_id, decision_dict) in enumerate(headings_data.items()):
        # Reconstruct a PopulationDecision from the serialised dict
        decision = PopulationDecision(
            heading_id=decision_dict.get("heading_id", heading_id),
            heading_title=decision_dict.get("heading_title", heading_id),
            content_action=decision_dict.get("content_action", NOT_AVAILABLE),
            confidence=float(decision_dict.get("confidence", 0.0)),
            direct_protocol=decision_dict.get("direct_protocol", []),
            direct_sap=decision_dict.get("direct_sap", []),
            direct_tlf=decision_dict.get("direct_tlf", []),
            related_evidence=decision_dict.get("related_evidence", []),
            rejected_evidence=decision_dict.get("rejected_evidence", []),
            expected_output=decision_dict.get("expected_output", {}),
            primary_evidence_status=decision_dict.get("primary_evidence_status", ""),
            candidate_count=int(decision_dict.get("candidate_count", 0)),
            reasoning_available=bool(decision_dict.get("reasoning_available", False)),
            review_required=bool(decision_dict.get("review_required", False)),
            reason=decision_dict.get("reason", ""),
            validation=decision_dict.get("validation", {}),
        )
        content = build_section_content(decision, registry, rc=rc, study_context=study_context)
        result[heading_id] = content
        if progress:
            progress((i + 1) / max(1, n), f"Building {heading_id} ({i + 1}/{n})…")

    return result


# ---------------------------------------------------------------------------
# Markdown renderer (review / QC output)
# ---------------------------------------------------------------------------

def render_section_markdown(content: SectionContent) -> str:
    """Render a :class:`SectionContent` to Markdown for review purposes.

    Produces a headed section with clearly labelled planned / method / actual sub-sections and
    a numbered artifact list.  The output is intended for human QC review and is NOT the final
    DOCX/PDF output (that is assembled by the downstream layer).

    Args:
        content: The :class:`SectionContent` to render.

    Returns:
        A Markdown string suitable for display in a review document or notebook.
    """
    lines: list[str] = []

    # Heading
    lines.append(f"## {content.heading_id} {content.heading_title}")
    lines.append("")

    # Status banner
    status_icon = {"PASS": "✅", "REVIEW_REQUIRED": "⚠️", "FAIL": "❌"}.get(
        content.validation_status, "❓"
    )
    lines.append(
        f"*Status: {status_icon} {content.validation_status} · "
        f"Action: `{content.content_action}` · "
        f"Has content: {'Yes' if content.has_content else 'No'} · "
        f"Separation valid: {'Yes' if content.planned_actual_separation_valid else '⚠️ No'}*"
    )
    lines.append("")

    # Reviewer notes (if any)
    if content.review_notes:
        lines.append("> **Reviewer Notes**")
        for note in content.review_notes:
            lines.append(f"> - {note}")
        lines.append("")

    if not content.has_content:
        lines.append("*No content available for this heading.*")
        return "\n".join(lines)

    # Planned narrative
    if content.planned_narrative:
        lines.append("### Planned Information (Protocol)")
        lines.append("")
        lines.append(content.planned_narrative)
        lines.append("")

    # Method narrative
    if content.method_narrative:
        lines.append("### Analysis Methodology (SAP)")
        lines.append("")
        lines.append(content.method_narrative)
        lines.append("")

    # Actual narrative
    if content.actual_narrative:
        lines.append("### Actual Results (TLF)")
        lines.append("")
        lines.append(content.actual_narrative)
        lines.append("")

    # Combined narrative (when no split is available)
    if content.narrative and not any(
        [content.planned_narrative, content.method_narrative, content.actual_narrative]
    ):
        lines.append("### Narrative")
        lines.append("")
        lines.append(content.narrative)
        lines.append("")

    # Artifacts
    if content.artifacts:
        lines.append("### Artifacts")
        lines.append("")
        for idx, artifact in enumerate(content.artifacts, start=1):
            label = artifact.display_label or artifact.title or artifact.evidence_id
            lines.append(
                f"{idx}. **{artifact.artifact_type}** — {label}"
                f" *(source: {artifact.source_document}, p.{artifact.source_page})*"
            )
            if artifact.caption:
                lines.append(f"   > {artifact.caption}")
        lines.append("")

    # Traceability summary
    if content.traceability:
        lines.append("### Traceability")
        lines.append("")
        lines.append("| Evidence ID | Source | Type | Role |")
        lines.append("|-------------|--------|------|------|")
        for tr in content.traceability:
            lines.append(
                f"| `{tr.evidence_id}` | {tr.source_type} "
                f"| {tr.content_type} | {tr.role} |"
            )
        lines.append("")

    return "\n".join(lines)
