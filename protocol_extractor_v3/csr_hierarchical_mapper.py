"""Source-faithful hierarchical mapping (protocol → CSR) with evidence traceability."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class ContentBlock:
    source_document_id: str = ""
    source_component_id: str = ""
    source_version: str = ""
    source_section_number: str = ""
    source_heading: str = ""
    source_subheading: str = ""
    physical_page: int = 0
    printed_page: str = ""
    content_type: str = "paragraph"  # heading|paragraph|list|table|figure|caption
    content_text: str = ""
    source_order: int = 0
    destination_csr_section: str = ""
    destination_heading: str = ""
    mapping_reason: str = ""
    extraction_status: str = "EXTRACTED"
    validation_status: str = "PENDING"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_HEADING_RE = re.compile(r"^(?P<num>\d+(?:\.\d+)*)\.?\s+(?P<title>.+)$")
# a section-number title must not be a DATE ("17 January 2025") or a sentence/measurement
# continuation ("12 hours post-treatment", "2 consecutive timepoints") the number regex also matches.
_HEAD_DATE_RE = re.compile(
    r"(?i)^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*(\s+\d{2,4})?$")
_HEAD_UNIT_RE = re.compile(
    r"(?i)^(hours?|minutes?|mins?|seconds?|secs?|days?|weeks?|months?|years?|consecutive|"
    r"timepoints?|mg|ml|kg|µg|mcg|%|patients?|participants?|subjects?|attacks?|doses?|times?|of|or|and)\b")


def _looks_like_heading(num: str, title: str) -> bool:
    """True when a 'N[.M] Title' line is a real SECTION heading, not a date, a measurement phrase, or
    a sentence that happens to start with a number."""
    if not title or not title[:1].isupper():
        return False
    if _HEAD_DATE_RE.match(title) or _HEAD_UNIT_RE.match(title):
        return False
    if re.search(r"[.;,]$", title):                      # a sentence/clause, not a heading
        return False
    if "." in num:                                       # a dotted sub-section number (4.1, 6.2.1)
        return len(title.split()) <= 14
    # a bare number is a heading only for a short ALL-CAPS/Title-Case section name (e.g. "4 INTRODUCTION")
    return len(title.split()) <= 8 and (title.isupper() or title.istitle())


def split_blocks_preserving_hierarchy(text: str) -> list[tuple[str, str, str]]:
    """Return list of (content_type, source_section_number, text_line_or_para)."""
    out: list[tuple[str, str, str]] = []
    para_buf: list[str] = []

    def flush_para():
        if para_buf:
            body = "\n".join(para_buf).strip()
            if body:
                out.append(("paragraph", "", body))
            para_buf.clear()

    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            flush_para()
            continue
        m = _HEADING_RE.match(s)
        if (m and len(s) < 100 and not re.match(r"^\d+[\.)]\s", s)
                and _looks_like_heading(m.group("num"), m.group("title").strip())):
            flush_para()
            out.append(("heading", m.group("num"), m.group("title").strip()))
            continue
        if re.match(r"^[•●▪\-\*]\s", s) or re.match(r"^\(\d+\)", s):
            flush_para()
            out.append(("list", "", s))
            continue
        if re.match(r"^\d+[\.)]\s", s):
            flush_para()
            out.append(("list", "", s))
            continue
        para_buf.append(s)
    flush_para()
    return out


def _csr_num_for_protocol_heading(
    pnum: str,
    *,
    protocol_root: str,
    csr_parent: str,
    csr_start_index: int,
    proto_to_csr: dict[str, str],
    top_counter: list[int],
    child_counters: dict[str, int],
) -> str:
    if not pnum or pnum == protocol_root:
        return csr_parent
    prefix = protocol_root + "."
    if not pnum.startswith(prefix):
        return ""
    suffix = pnum[len(protocol_root):].lstrip(".")
    parts = suffix.split(".")
    if len(parts) == 1:
        top_counter[0] += 1
        csr = f"{csr_parent}.{top_counter[0]}"
        proto_to_csr[pnum] = csr
        return csr
    parent_p = protocol_root + "." + ".".join(parts[:-1])
    if parent_p not in proto_to_csr:
        _csr_num_for_protocol_heading(
            parent_p, protocol_root=protocol_root, csr_parent=csr_parent,
            csr_start_index=csr_start_index, proto_to_csr=proto_to_csr,
            top_counter=top_counter, child_counters=child_counters,
        )
    parent_csr = proto_to_csr.get(parent_p, csr_parent)
    child_counters[parent_p] = child_counters.get(parent_p, 0) + 1
    csr = f"{parent_csr}.{child_counters[parent_p]}"
    proto_to_csr[pnum] = csr
    return csr


def renumber_protocol_tree_to_csr(
    blocks: list[tuple[str, str, str]],
    *,
    protocol_root: str,
    csr_parent: str,
    csr_start_index: int = 3,
) -> list[ContentBlock]:
    """Map protocol subsection tree (e.g. 4.1.2) under CSR section (e.g. 7.3.1)."""
    records: list[ContentBlock] = []
    proto_to_csr: dict[str, str] = {}
    top_counter = [csr_start_index - 1]
    child_counters: dict[str, int] = {}
    current_dest = csr_parent

    idx = 0
    for ctype, pnum, body in blocks:
        idx += 1
        if ctype == "heading" and pnum:
            dest_num = _csr_num_for_protocol_heading(
                pnum,
                protocol_root=protocol_root,
                csr_parent=csr_parent,
                csr_start_index=csr_start_index,
                proto_to_csr=proto_to_csr,
                top_counter=top_counter,
                child_counters=child_counters,
            ) or current_dest
            current_dest = dest_num.rsplit(".", 1)[0] if "." in dest_num else csr_parent
            records.append(ContentBlock(
                source_section_number=pnum,
                source_heading=body,
                content_type="heading",
                content_text=body,
                source_order=idx,
                destination_csr_section=dest_num,
                destination_heading=f"{dest_num} {body}",
                mapping_reason="protocol_subsection_to_csr_nested_heading",
            ))
        else:
            records.append(ContentBlock(
                content_type=ctype,
                content_text=body,
                source_order=idx,
                destination_csr_section=current_dest,
                mapping_reason="body_under_current_heading",
            ))
    return records


def blocks_to_export_markdown(
    blocks: list[tuple[str, str, str]],
    *,
    csr_renumbered: list[ContentBlock] | None = None,
    title_only_headings: bool = False,
) -> str:
    """Markdown-friendly text with preserved paragraph boundaries."""
    if csr_renumbered:
        lines: list[str] = []
        for rec in csr_renumbered:
            if rec.content_type == "heading":
                depth = min(4, rec.destination_heading.count(".") + 1)
                lines.append("#" * depth + f" {rec.destination_heading}")
            elif rec.content_type == "list":
                lines.append(rec.content_text)
            else:
                lines.append(rec.content_text)
                lines.append("")
        return "\n".join(lines).strip()

    parts: list[str] = []
    for ctype, pnum, body in blocks:
        if ctype == "heading":
            label = body.strip() if title_only_headings else (f"{pnum} {body}".strip() if pnum else body)
            parts.append(f"### {label}")
        elif ctype == "list":
            parts.append(body)
        else:
            parts.append(body)
            parts.append("")
    return "\n\n".join(parts).strip()


def study_design_to_csr_markdown(text: str) -> str:
    """Protocol §6 study-design subsections for CSR §9.1 — title-only bold headings (no baked-in
    9.1.1 / 9.1.1.1 in markdown). Decimal markers (9.1(a) under 9.1, 9.1.1.1 under 9.1.1) are applied
    at Word export so they do not collide with template 9.1.1 STUDY TIMING / 9.1.2 STUDY LOCATION."""
    blocks = split_blocks_preserving_hierarchy(text or "")
    return blocks_to_export_markdown(blocks, title_only_headings=True)


def merge_synopsis_objectives_markdown(obj_md: str, synopsis) -> str:
    """Build CSR §8 Study Objectives from the protocol synopsis objective fields.
    §8.1 = Primary Objectives, §8.2 = Secondary Objectives, §8.3 = Exploratory Objectives
    (only when stated) — OBJECTIVES ONLY, endpoints are not carried into §8."""
    if synopsis is None:
        return structure_objectives_markdown(obj_md or "")
    fields = getattr(synopsis, "fields", None) or {}

    def _val(key: str) -> str:
        cell = fields.get(key)
        if cell is None:
            return ""
        return (getattr(cell, "value", None) or "").strip()

    prim_o = _val("objective_primary") or _val("objectives")
    sec_o = _val("objective_secondary")
    expl_o = _val("objective_exploratory") or _val("objective_tertiary")
    # CSR §8 holds the STUDY OBJECTIVES ONLY (user rule): 8.1 Primary Objectives, 8.2 Secondary
    # Objectives (and 8.3 Exploratory Objectives when the protocol states them). Endpoints are NOT
    # carried into §8 — they belong to the efficacy/safety-variables sections.
    if not any((prim_o, sec_o, expl_o)):
        return structure_objectives_markdown(obj_md or "")

    def _bullets(v: str) -> list[str]:
        """Split a synopsis cell into clean markdown list items — one per objective/endpoint.
        Splits on bullet chars and inline ' - Next' breaks, strips bare sub-label echoes
        ('Primary Efficacy Endpoint', 'Secondary Endpoints') the cell may carry."""
        v = (v or "").strip()
        if not v:
            return []
        # break BEFORE an inline sub-label echo so it lands on its own line (and is dropped below)
        v = re.sub(r"(?i)\s+(?=(?:primary|secondary|exploratory|pharmacokinetic|safety)\s*"
                   r"(?:efficacy|safety)?\s*(?:objectives?|endpoints?)\b)", "\n", v)
        v = re.sub(r"\s*(?:•|·|●|▪|∙)\s*", "\n- ", v)   # bullet chars
        v = re.sub(r"\s+[-–]\s+(?=[A-Z0-9])", "\n- ", v)                     # ' - Next' inline
        items: list[str] = []
        for ln in v.split("\n"):
            s = re.sub(r"^\s*[-–]\s*", "", ln).strip()
            if s and not re.fullmatch(
                    r"(?i)(?:primary|secondary|exploratory|pharmacokinetic|safety)\s*"
                    r"(?:efficacy|safety)?\s*(?:objectives?|endpoints?)(?:\s*\([^)]*\))?\s*:?", s):
                items.append("- " + s)
        return items

    # Peel an Exploratory tail out of the Secondary objectives cell when the source bundled it there.
    if sec_o and re.search(r"(?i)\bexploratory\b", sec_o):
        _sp = re.split(r"(?i)\bexploratory\s*(?:objectives?)?\s*:?\s*", sec_o, maxsplit=1)
        sec_o = _sp[0].strip()
        if len(_sp) > 1 and _sp[1].strip() and not expl_o:
            expl_o = _sp[1].strip()

    def _block(num, title, oval):
        out = [f"### {num} {title}", ""]
        out += _bullets(oval) or ["_Not stated in the protocol synopsis._"]
        return out

    parts = _block("8.1", "Primary Objectives", prim_o)
    parts += [""] + _block("8.2", "Secondary Objectives", sec_o)
    if expl_o:
        parts += [""] + _block("8.3", "Exploratory Objectives", expl_o)
    syn_md = "\n".join(parts).strip()
    # Prefer the protocol OBJECTIVES SECTION (obj_md) when it already carries structured objectives:
    # the synopsis abstract is an LLM summary that can silently drop secondary objectives, while the
    # section lift is deterministic, complete and labelled. Use whichever source lists MORE objective
    # bullets; on a tie the protocol section wins (authoritative, keeps sub-category labels).
    def _obj_bullets(md: str) -> int:
        return sum(1 for ln in (md or "").splitlines() if ln.strip().startswith("- "))
    proto_structured = bool(re.search(r"(?m)^#{2,3}\s*8\.1\b", obj_md or ""))
    if proto_structured and _obj_bullets(obj_md) >= _obj_bullets(syn_md):
        return obj_md.strip()
    return syn_md if syn_md else structure_objectives_markdown(obj_md or "")


def protocol_intro_to_csr_markdown(
    text: str,
    *,
    protocol_root: str = "4",
    csr_parent: str = "7",
    csr_start_index: int = 3,
) -> str:
    """Split introduction prose and renumber protocol §4.x headings to CSR §7.3+."""
    blocks = split_blocks_preserving_hierarchy(text)
    if not any(t == "heading" and n.startswith(protocol_root) for t, n, _ in blocks):
        return blocks_to_export_markdown(blocks)
    mapped = renumber_protocol_tree_to_csr(
        blocks, protocol_root=protocol_root, csr_parent=csr_parent, csr_start_index=csr_start_index,
    )
    return blocks_to_export_markdown(blocks, csr_renumbered=mapped)


# §7 has ONLY two subsections: §7.1 Therapeutic Area (disease / current treatment / unmet need) and
# §7.2 Rationale (the investigational drug, its mechanism/development and the benefit-risk/rationale).
# The protocol's Introduction (§4.x) sub-headings are folded in as SUBTOPICS (bold labels, no CSR
# numbers) under whichever of §7.1 / §7.2 they relate to.
_TA_HEAD_RE = re.compile(
    r"(?i)angioedema|hereditary|\bdisease\b|treatment option|on[-\s]?demand|prophyla|unmet|"
    r"epidemiolog|patho(?:physiolog|genesis)|\bburden\b|current treatment|standard of care|"
    r"\bcondition\b|\bindication\b|clinical (?:presentation|features)|symptom")
_RAT_HEAD_RE = re.compile(
    r"(?i)deucrictibant|mechanism|pharmacolog|pharmacolog|benefit[\s/-]*risk|rationale|"
    r"investigational|clinical development|non[-\s]?clinical|pre[-\s]?clinical|prior (?:study|studies)|"
    r"phase\s*[12]\b|hypothes|\bpurpose\b|study drug|test (?:product|article)|\bPK\b|pharmacokinet")


def split_intro_to_therapeutic_and_rationale(text: str) -> tuple[str, str, str]:
    """Route the protocol Introduction (§4.x) blocks into (intro_lead_md, therapeutic_area_md,
    rationale_md). Text BEFORE the first sub-heading is the §7 Introduction lead; each protocol
    sub-heading becomes a BOLD subtopic (### title, NO CSR number) under §7.1 Therapeutic Area or
    §7.2 Rationale, chosen by its topic; body follows its subtopic. ('', '', '') if no headings."""
    blocks = split_blocks_preserving_hierarchy(text or "")
    if not any(t == "heading" for t, _, _ in blocks):
        return (text or "").strip(), "", ""
    lead: list[str] = []
    ta: list[str] = []
    rat: list[str] = []
    cur = lead                                            # pre-heading overview -> §7 Introduction lead
    seen_heading = False
    for ctype, _num, body in blocks:
        if ctype == "heading":
            seen_heading = True
            is_rat = bool(_RAT_HEAD_RE.search(body))
            is_ta = bool(_TA_HEAD_RE.search(body))
            if is_rat and not is_ta:
                cur = rat
            elif is_ta and not is_rat:
                cur = ta
            elif cur is lead:
                cur = ta                                  # first topical heading defaults to §7.1
            cur.append(f"### {body.strip()}")
            cur.append("")
        elif ctype == "list":
            cur.append(body)
        else:
            cur.append(body)
            cur.append("")
    return "\n".join(lead).strip(), "\n".join(ta).strip(), "\n".join(rat).strip()


# Canonical CSR-Introduction subtopics (ICH E3 §7), in the order they normally appear. Each is a
# GENERIC topic cue (not study-specific): used to fold a FLAT protocol Introduction (prose with no
# numbered sub-headings) into bold subtopic side-headings under §7, so the section is not one slab.
_FLAT_INTRO_SUBTOPICS = [
    ("Disease Background", re.compile(
        r"(?i)\bis a (?:rare |chronic |genetic |progressive )*(?:disease|disorder|condition|syndrome)\b"
        r"|pathophysiolog|pathogenesis|epidemiolog|prevalence|\bincidence\b|mediator|receptor"
        r"|characteri[sz]ed by|\bmanifest|\baffects?\b|caused by|mutation|deficien|clinical (?:presentation|features)")),
    ("Current Treatment Options", re.compile(
        r"(?i)treatment (?:approach|option|landscape|of)|current(?:ly)? (?:available|approved)"
        r"|management of|standard[- ]of[- ]care|on[-\s]?demand|prophyla|therap(?:y|ies)\b"
        r"|are administered|approved (?:medication|product|therap)|mainstay")),
    ("Unmet Medical Need", re.compile(
        r"(?i)unmet (?:medical )?need|high unmet|remains? an unmet|there is a (?:high|significant)"
        r"|\blimitation|no (?:approved|oral|effective)|patient preference|\bburden\b|quality of life")),
    # NOTE: deliberately NOT keying on bare "antagonist"/"inhibitor" — a field full of MARKETED
    # comparators (icatibant, C1-inhibitor, kallikrein inhibitors) would trip it. Key on the
    # study-drug development story instead (drug name is injected dynamically below).
    ("Investigational Product and Supporting Evidence", re.compile(
        r"(?i)mechanism of action|investigational (?:product|medicinal|drug|agent)|non[-\s]?clinical"
        r"|pre[-\s]?clinical|phase\s*[12]\b|prior (?:stud|clinical)|benefit[-\s/]*risk|well[-\s]?tolerated"
        r"|pharmacokinet|\bPK\b|single[-\s]?dose|in development|being developed|under development"
        r"|supports? (?:the|further) (?:inclusion|development)")),
]


def segment_flat_intro(text: str, drug: str | None = None) -> str:
    """Fold a FLAT protocol Introduction (prose, no numbered sub-headings) into bold subtopic
    side-headings under §7 using the generic ICH-E3 intro structure. Returns markdown with
    `### <Subtopic>` labels, or the original text unchanged when < 2 subtopics are recognised
    (so a genuinely short / unusual intro is never forced into a skeleton)."""
    text = (text or "").strip()
    if not text:
        return ""
    topics = list(_FLAT_INTRO_SUBTOPICS)
    drug_re = None
    d = (drug or "").strip()
    if d and len(d) >= 3:
        drug_re = re.compile(r"(?i)\b" + re.escape(d) + r"\b")
    # Prefer blank-line paragraphs; fall back to one-line-per-paragraph for single-spaced prose.
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) < 3:
        paras = [p.strip() for p in text.splitlines() if p.strip()]
    out: list[str] = []
    cur = -1                                   # -1 = overview lead (no heading yet)
    emitted: set[int] = set()
    for p in paras:
        head = p[:160]                         # topic is decided by the opening of the paragraph
        step = -1
        for i, (_title, rx) in enumerate(topics):
            if i <= cur or i in emitted:
                continue
            hit = rx.search(head) or (i == 3 and drug_re is not None and drug_re.search(head))
            if hit:
                step = i                        # smallest NEW subtopic index > cur -> advance one step
                break
        if step > cur:
            out.append(f"### {topics[step][0]}")
            out.append("")
            emitted.add(step)
            cur = step
        out.append(p)
        out.append("")
    if len(emitted) < 2:                        # not enough structure recognised -> leave as-is
        return text
    return "\n".join(out).strip()


def structure_objectives_markdown(md: str) -> str:
    """Split objectives/endpoints into CSR §8 hierarchy (8.1.1 / 8.1.2 / 8.2.1 / 8.2.2)."""
    if re.search(r"8\.1\.1\s+Primary Objectives", md or ""):
        return (md or "").strip()
    from csr_section_integrity import _parse_objectives_table

    converted = _parse_objectives_table(md or "")
    body = (converted or md or "").strip()
    if not body:
        return md or ""

    prim_obj: list[str] = []
    prim_end: list[str] = []
    sec_obj: list[str] = []
    sec_end: list[str] = []
    expl_obj: list[str] = []
    expl_end: list[str] = []
    mode = "scan"

    for ln in body.splitlines():
        s = ln.strip()
        if not s:
            continue
        low = s.lower().rstrip(":")
        if low.startswith("primary objective"):
            mode = "primary_obj"
            rest = re.sub(r"(?i)^primary objectives?:?\s*", "", s).strip()
            if rest and rest.lower() not in ("primary objective", "primary objectives"):
                prim_obj.append(rest)
            continue
        if low.startswith("primary endpoint") or low == "endpoints":
            mode = "primary_end"
            rest = re.sub(r"(?i)^(?:primary\s+)?endpoints?:?\s*", "", s).strip()
            if rest and rest.lower() not in ("endpoint", "endpoints"):
                prim_end.append(rest if rest.startswith("-") else f"- {rest}")
            continue
        if low.startswith("secondary objective"):
            mode = "sec_obj"
            rest = re.sub(r"(?i)^secondary objectives?:?\s*", "", s).strip()
            if rest and rest.lower() not in ("secondary objective", "secondary objectives"):
                sec_obj.append(rest)
            continue
        if low.startswith("secondary endpoint"):
            mode = "sec_end"
            rest = re.sub(r"(?i)^secondary endpoints?:?\s*", "", s).strip()
            if rest and rest.lower() not in ("secondary endpoint", "secondary endpoints"):
                sec_end.append(rest)
            continue
        if "exploratory" in low and "objective" in low:
            mode = "expl_obj"
            rest = re.sub(r"(?i)^exploratory objectives?:?\s*", "", s).strip()
            if rest and rest.lower() not in ("exploratory objective", "exploratory objectives"):
                expl_obj.append(rest)
            continue
        if "exploratory" in low and "endpoint" in low:
            mode = "expl_end"
            rest = re.sub(r"(?i)^exploratory endpoints?:?\s*", "", s).strip()
            if rest and rest.lower() not in ("exploratory endpoint", "exploratory endpoints"):
                expl_end.append(rest)
            continue

        if mode == "primary_obj":
            prim_obj.append(s)
        elif mode == "primary_end":
            prim_end.append(s if s.startswith("-") else f"- {s}")
        elif mode == "sec_obj":
            sec_obj.append(s)
        elif mode == "sec_end":
            sec_end.append(s if (s.startswith("-") or re.match(r"^\d+[\.)]", s)) else f"- {s}")
        elif mode == "expl_obj":
            expl_obj.append(s)
        elif mode == "expl_end":
            expl_end.append(s if (s.startswith("-") or re.match(r"^\d+[\.)]", s)) else f"- {s}")
        elif s.startswith("- ") and not sec_obj:
            prim_end.append(s)
        elif re.match(r"^\d+\.", s):
            sec_obj.append(s)
        else:
            sec_obj.append(s)

    out: list[str] = ["### 8.1 Primary Objectives and Endpoints", ""]
    out.extend(["#### 8.1.1 Primary Objectives", ""])
    out.extend(prim_obj or ["_Primary objective not extracted — review protocol Table 3._"])
    out.extend(["", "#### 8.1.2 Primary Endpoints", ""])
    out.extend(prim_end or ["_Primary endpoint definitions not extracted — review protocol Table 3._"])
    out.extend(["", "### 8.2 Secondary Objectives and Endpoints", "", "#### 8.2.1 Secondary Objectives", ""])
    out.extend(sec_obj or ["_See protocol for secondary objectives._"])
    out.extend(["", "#### 8.2.2 Secondary Endpoints", ""])
    out.extend(sec_end or ["_See protocol Table 3 for secondary endpoint definitions._"])
    if expl_obj or expl_end:
        out.extend(["", "### 8.3 Exploratory Objectives and Endpoints", ""])
        if expl_obj:
            out.extend(["#### 8.3.1 Exploratory Objectives", ""])
            out.extend(expl_obj)
        if expl_end:
            out.extend(["", "#### 8.3.2 Exploratory Endpoints", ""])
            out.extend(expl_end)
    return "\n".join(out).strip()


def synopsis_statistical_methods_text(page, synopsis=None) -> str:
    """Concise statistical methods for §9.7.1 — synopsis first."""
    if synopsis is not None:
        cells = []
        if isinstance(synopsis, dict):
            cells.append(synopsis.get("statistical_methods"))
            for c in (synopsis.get("fields") or {}).values():
                cells.append(c)
        else:
            cells.append(getattr(synopsis, "statistical_methods", None))
            fields = getattr(synopsis, "fields", None) or {}
            cells.append(fields.get("statistical_methods"))
        for cell in cells:
            if cell is None:
                continue
            val = getattr(cell, "value", None) if hasattr(cell, "value") else cell
            if isinstance(val, str) and val.strip():
                return val.strip()
    if page is not None:
        fields = getattr(page, "fields", None) or {}
        sm = fields.get("statistical_methods")
        if sm is not None and getattr(sm, "filled", False):
            return (sm.value or "").strip()
    return ""


def blocks_to_traceability_rows(
    blocks: list[tuple[str, str, str]],
    *,
    destination_section: str,
    source_document_id: str = "",
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i, (ctype, pnum, body) in enumerate(blocks, 1):
        rows.append({
            "source_document_id": source_document_id,
            "source_section_number": pnum,
            "source_heading": body if ctype == "heading" else "",
            "content_type": ctype,
            "content_text_len": len(body),
            "source_order": i,
            "destination_csr_section": destination_section,
            "extraction_status": "EXTRACTED",
            "validation_status": "PENDING",
        })
    return rows
