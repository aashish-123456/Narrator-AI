"""Canonical CSR Population Engine prompts (§1–2, §4–14, TLF routing).

Markdown sources:

- ``GENERIC_CSR_POPULATION_ENGINE_PROMPT.md`` — Title Page & Synopsis (§1–2)
- ``CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT.md`` — Sections 4–14 v3 population & repair engine
- ``CSR_TLF_SUMMARY_AND_ROUTING_PROMPT.md`` — table/figure summaries & TLF home routing (legacy map)
- ``CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1.md`` — inline 4-part tables / 3-part figures + Stages A–G
- ``CSR_SECTION_REPAIR_PROMPT.md`` — copy-ready repair pass for assembled §5–§12 sections

Import module-level constants or call ``load_full_csr_population_system_prompt()`` for a
combined system prompt stack. Use ``load_section_repair_prompt()`` for a post-build correction pass.
"""
from __future__ import annotations

from pathlib import Path

_DIR = Path(__file__).resolve().parent

_PROMPT_FILES = {
    "sections_1_2": "GENERIC_CSR_POPULATION_ENGINE_PROMPT.md",
    "sections_4_14": "CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT.md",
    "tlf_routing": "CSR_TLF_SUMMARY_AND_ROUTING_PROMPT.md",
    "inline_placement_v4_1": "CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1.md",
    "section_repair": "CSR_SECTION_REPAIR_PROMPT.md",
}


def _read(name: str) -> str:
    return (_DIR / name).read_text(encoding="utf-8")


def load_population_engine_prompt() -> str:
    """§1 Title Page and §2 Synopsis field-level population rules."""
    return _read(_PROMPT_FILES["sections_1_2"])


def load_sections_4_14_population_prompt() -> str:
    """§4–§14 dynamic CSR population (governance, gating, per-subsection field rules)."""
    return _read(_PROMPT_FILES["sections_4_14"])


def load_tlf_summary_routing_prompt() -> str:
    """Table/figure summary format and TLF → home-subsection routing map."""
    return _read(_PROMPT_FILES["tlf_routing"])


def load_inline_table_figure_placement_prompt() -> str:
    """v4.1 writer/router rules: inline placement, G1–G10, capture Stages A–G."""
    return _read(_PROMPT_FILES["inline_placement_v4_1"])


def load_section_repair_prompt() -> str:
    """Repair-pass rules for already-generated CSR sections (§5–§12 + global checks)."""
    return _read(_PROMPT_FILES["section_repair"])


def load_full_csr_population_system_prompt(
    *,
    include_tlf: bool = True,
    include_inline_v4_1: bool = True,
) -> str:
    """Full stack: §1–2 + §4–14, optional v4.1 inline placement + legacy TLF routing map."""
    parts = [load_population_engine_prompt(), load_sections_4_14_population_prompt()]
    if include_inline_v4_1:
        parts.append(load_inline_table_figure_placement_prompt())
    if include_tlf:
        parts.append(load_tlf_summary_routing_prompt())
    return "\n\n---\n\n".join(parts)


GENERIC_CSR_POPULATION_ENGINE_PROMPT = load_population_engine_prompt()
CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT = load_sections_4_14_population_prompt()
CSR_TLF_SUMMARY_AND_ROUTING_PROMPT = load_tlf_summary_routing_prompt()
CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1 = load_inline_table_figure_placement_prompt()
CSR_SECTION_REPAIR_PROMPT = load_section_repair_prompt()
FULL_CSR_POPULATION_SYSTEM_PROMPT = load_full_csr_population_system_prompt()
