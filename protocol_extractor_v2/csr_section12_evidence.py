"""CSR Section 12 (Safety) VERBATIM EVIDENCE ENGINE.

Implements the "Verbatim Source Preservation + Direct Heading Priority" contract:

    UNDERSTAND -> LOCATE -> EXTRACT -> PRESERVE -> ORDER -> POPULATE

The semantic layer decides WHAT to extract and WHERE it lives (which protocol
heading owns a CSR subsection, which related sections also apply). Once located,
the SOURCE content is lifted AS-IS -- no summarising, paraphrasing, rewriting,
normalising or table<->prose conversion. Paragraphs stay paragraphs, tables stay
tables, lists stay lists, source order is preserved, and every block carries its
provenance and match type.

This engine replaces the LLM-summarised protocol narratives that previously fed
CSR sub-sections 12.1-12.4 (extract_adverse_events / extract_serious_adverse_events
/ extract_deaths). The TLF result tables were already rendered verbatim and remain
so; this module governs the PROTOCOL side.

Match types (spec s28), highest priority first:
    DIRECT_HEADING_MATCH   the protocol heading that names the CSR subsection
    CHILD_HEADING_MATCH    a numbered child of the direct heading (lifted with it)
    EXACT_TERM_MATCH       an exact-terminology heading elsewhere in the protocol
    SEMANTIC_TOPIC_MATCH   a semantically related heading elsewhere

It is deliberately built on the same proven verbatim-lift machinery already used
for CSR s7 Introduction and s8 Objectives (csr_builder._section_window /
_intro_capture and csr_assembly._sap_content_stream / _stream_to_md), so its
fidelity matches those accepted sections.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from csr_exc import swallow


_RENUM_HEAD = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(\S.*)$")


def _renumber_under(text: str, base: str, counters: list) -> str:
    """Renumber every sub-heading in a lifted block so it nests under the CSR subsection `base`
    (e.g. a protocol "14.1 AE DEFINITION" under CSR 12.2.1 becomes "12.2.1.1 AE DEFINITION", the
    next "12.2.1.2 ...", a child "12.2.1.2.1 ..."). `counters` is a shared MUTABLE list carried
    across all blocks of one CSR subsection so the numbering runs continuously (a related block
    lifted from another protocol section keeps counting: 12.3.1 then 12.3.2). Depth follows the
    original number's level; an unnumbered ALL-CAPS side-heading is a new heading at depth 1."""
    lines = text.split("\n")
    dots = [_RENUM_HEAD.match(l.strip()).group(1).count(".")
            for l in lines if _RENUM_HEAD.match(l.strip()) and len(l.strip()) < 80]
    min_dots = min(dots) if dots else 0
    out: list = []
    for ln in lines:
        s = ln.strip()
        m = _RENUM_HEAD.match(s)
        is_caps = s.isupper() and 3 < len(s) < 80
        if (m and len(s) < 80) or is_caps:
            if m:
                depth = max(1, m.group(1).count(".") - min_dots + 1)
                title = m.group(2)
            else:
                depth, title = 1, s
            depth = min(depth, len(counters) + 1)
            if depth > len(counters):
                counters += [0] * (depth - len(counters))
            else:
                del counters[depth:]
            counters[depth - 1] += 1
            out.append(f"{base}." + ".".join(str(c) for c in counters) + " " + title)
        else:
            out.append(ln)
    return "\n".join(out)


# --------------------------------------------------------------------------- model
@dataclass
class EvidenceBlock:
    """One verbatim source block owned by a CSR subsection, with its provenance."""
    match_type: str                       # DIRECT_HEADING_MATCH / CHILD.. / SEMANTIC..
    source_document: str                  # "Protocol" (SAP/other later)
    source_section: str                   # protocol number, e.g. "8.3" ("" if unnumbered)
    source_heading: str                   # protocol heading title, verbatim
    semantic_topic: str                   # internal concept label (never alters content)
    markdown: str = ""                    # the lifted content, AS-IS (prose/tables/figures)
    content_type: str = "MIXED_BLOCK"     # PARAGRAPH / TABLE / MIXED_BLOCK

    @property
    def provenance(self) -> str:
        num = ("§" + self.source_section + " ") if self.source_section else ""
        return f"Source: {self.source_document} {num}{self.source_heading}".strip()


@dataclass
class SubsectionSpec:
    """What a CSR subsection looks for in the protocol. `direct` patterns are ordered
    MOST-SPECIFIC first (spec s26: exact > minor-variation > semantic > related); the
    first heading in the protocol matching any direct pattern is the DIRECT match.
    `related` patterns find supplementary sections elsewhere (EXACT_TERM / SEMANTIC)."""
    key: str
    csr_number: str
    csr_title: str
    semantic_topic: str
    direct: list = field(default_factory=list)     # list[re.Pattern] (title-anchored)
    related: list = field(default_factory=list)     # list[re.Pattern]
    # When set, scattered content matching this concept anywhere in the protocol (headings AND
    # paragraphs) is collected as BULLET POINTS instead of full related-section blocks. Used for
    # §12.3 (SAE content spread under different sideheadings) and §12.4 (any death-related content,
    # extracted dynamically). `scatter_exclude` drops lines that are actually another topic
    # (e.g. an efficacy mortality-ANALYSIS method line for §12.4).
    scatter_concept: object = None                  # re.Pattern | None
    scatter_exclude: object = None                  # re.Pattern | None


# ---------------------------------------------------------------- heading scanning
def _heading_lines(result) -> tuple[list, set]:
    """The protocol's clean body lines (text layer) plus the running-header noise set,
    exactly as the s7/s8 lift sees them."""
    import csr_builder as B
    running = B._running_lines(result) | B._repeated_lines(result)
    lines = B._dq_prejoin(B._dq_body_lines(result))
    return lines, running


def _title_of(line: str) -> tuple[str, str, bool]:
    """(number, title, is_heading_shaped) for a candidate heading line. number is ""
    when the heading is unnumbered; is_heading_shaped is True for a numbered OR ALL-CAPS
    short line (so a bare synopsis cell is not mistaken for a section)."""
    import csr_builder as B
    s = line.strip()
    num = B._dq_heading_num(s) or ""
    title = B._DQ_NUMPFX.sub("", s).strip()
    shaped = bool(num) or (s.isupper() and len(s) > 4)
    return num, title, shaped


def _is_claimed(num: str, title: str, claimed: set) -> bool:
    """A candidate is already covered when its OWN section was lifted, or when it is a
    DESCENDANT of a lifted section (its content was included in that parent lift). A
    numbered ancestor of a claimed child is NOT covered -- the parent can still be lifted
    (its claimed child is pruned out). Claiming is section-specific, never chapter-wide."""
    key = num if num else title.lower()
    if key in claimed:
        return True
    if num:
        return any(num == c or num.startswith(c + ".") for c in claimed if c and c[0].isdigit())
    return False


def _find_matches(result, pats, *, claimed: set) -> list:
    """Every heading (top-level or sub) whose TITLE matches one of `pats`, in document
    order, skipping TOC lines and any section already covered by a lifted one. Returns
    [(line_index, number, title)]. Section numbers are never hardcoded."""
    import csr_builder as B
    lines, _running = _heading_lines(result)
    out = []
    seen_here: set = set()
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or len(s) > 70 or B._DQ_TOC.search(s):
            continue
        num, title, shaped = _title_of(s)
        if not shaped or not title:
            continue
        # a bare single-word title needs to be a real (numbered / ALL-CAPS) heading
        if " " not in title and not (num or s.isupper()):
            continue
        if not any(p.match(title) for p in pats):
            continue
        key = num if num else title.lower()
        if key in seen_here or _is_claimed(num, title, claimed):
            continue
        seen_here.add(key)
        out.append((i, num, title))
    return out


# ------------------------------------------------------------------ verbatim lift
def _section_tables(result, start_page: int, end_page: int) -> list:
    """Real tables and figures inside a page span, as an ordered ('table'|'figure', payload)
    stream -- lifted with csr_assembly._sap_content_stream so tables stay TABLES (headers,
    rows, footnotes) and figures stay figures. Nothing is converted to prose."""
    import csr_assembly as A
    try:
        import fitz
        src = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        sub = fitz.open()
        sub.insert_pdf(src, from_page=max(0, start_page),
                       to_page=min(end_page, src.page_count) - 1)
        sub_bytes = sub.tobytes()
        src.close(); sub.close()
    except Exception:
        return []

    class _Sub:
        pass
    rr = _Sub()
    rr.pdf_bytes = sub_bytes
    try:
        stream = A._sap_content_stream(rr)
    except Exception:
        return []
    return [(k, p) for (k, p) in stream if k in ("table", "figure")]


_OFFTOPIC_SAFETY_TABLE_RE = re.compile(
    r"(?i)treatment\s+error|study\s+drug\s+(?:administration\s+)?error|\bmisuse\b|\babuse\b|"
    r"overdose|medication\s+error|dispensing\s+error|protocol\s+deviation")


def _is_offtopic_safety_table(payload) -> bool:
    """True for a table that is NOT a laboratory / vital-sign result — e.g. the protocol's 'Study
    Treatment Error / Misuse & Abuse' table — so it is not captured into §12.5.1 Labs or §12.6
    Vital Signs by page-span proximity."""
    try:
        return bool(_OFFTOPIC_SAFETY_TABLE_RE.search(str(payload)))
    except Exception:
        return False


def _prune_children(body_lines: list, own_num: str, prune: set) -> list:
    """Drop any child subtree of the lifted section that a MORE-SPECIFIC CSR subsection owns
    (e.g. the "Cardiovascular and Death Events" child of a combined "Adverse Events and Serious
    Adverse Events" section, owned by CSR 12.4). From the pruned child heading, skip lines until
    a heading that is NOT within that child's subtree. Prevents the same content appearing under
    two CSR sections (spec s31), while each subsection still holds its own source verbatim.

    Only DESCENDANTS of the lifted section are prunable -- an ancestor or sibling in `prune`
    (e.g. the parent "8.3" while lifting its child "8.3.6") is irrelevant and must never remove
    the section itself."""
    import csr_builder as B
    prune = {p for p in prune if p and p[0].isdigit()
             and own_num and p.startswith(own_num + ".")}
    if not prune:
        return body_lines
    out, skip_under = [], None
    for ln in body_lines:
        num = B._dq_heading_num(ln.strip())
        if num and len(ln.strip()) < 90:
            if skip_under and not (num == skip_under or num.startswith(skip_under + ".")):
                skip_under = None                       # left the pruned subtree
            if skip_under is None and any(num == p or num.startswith(p + ".") for p in prune):
                skip_under = num
        if skip_under is None:
            out.append(ln)
    return out


def _body_is_substantive(md: str) -> bool:
    """Reject a lifted block that is really just orphaned heading numbers / TOC crumbs (e.g.
    "10.8.5. 10.8.6. 10.9. TMF-...") rather than actual source prose or a table. A short but real
    sentence (e.g. a one-line planned-exposure statement) is kept -- the test is the count of real
    words AFTER dropping heading lines and bare section numbers, not the raw length."""
    if "|" in md:                                        # a real table -> keep
        return True
    words = re.sub(r"^\s*#{1,6}\s+.*$", "", md, flags=re.M)   # drop heading lines
    words = re.sub(r"\b\d+(?:\.\d+)*\.?\b", "", words)        # drop bare section numbers
    words = re.sub(r"[^A-Za-z]+", " ", words).split()
    return len([w for w in words if len(w) > 2]) >= 10


def _place_figures(prose_md: str, figs: list) -> str:
    """Insert each captured figure image immediately BEFORE the prose paragraph that carries its
    "Figure N" caption, in order, so the figure sits with its caption instead of being dumped at
    the end of the block. Any leftover figures (no matching caption) are appended after the prose."""
    if not figs:
        return prose_md
    import base64

    def _img(png) -> str:
        return ('<img src="data:image/png;base64,%s" style="max-width:100%%;height:auto;" '
                'alt="Figure"/>' % base64.b64encode(png).decode())

    paras = prose_md.split("\n\n")
    out: list = []
    fi = 0
    for p in paras:
        if fi < len(figs) and re.search(r"\bfigure\s*\d", p, re.I):
            out.append(_img(figs[fi]))
            fi += 1
        out.append(p)
    while fi < len(figs):
        out.append(_img(figs[fi]))
        fi += 1
    return "\n\n".join(out)


def _lift_block(result, line_index: int, number: str, title: str, *,
                match_type: str, semantic_topic: str,
                prune: set | None = None, base: str = "", counters: list | None = None,
                with_tables: bool = True) -> EvidenceBlock | None:
    """Lift the section that begins at `line_index` VERBATIM: its prose (precise text-layer
    boundaries, children included, bullets/lists preserved) plus any real tables/figures on
    its pages. Child subtrees in `prune` (owned by a more-specific CSR subsection) are dropped.
    Mirrors csr_builder._extract_introduction / csr_assembly.objectives_content."""
    import csr_builder as B
    import csr_assembly as A
    lines, running = _heading_lines(result)
    win, root_num, _rt = B._intro_capture(lines, line_index, running)
    if len(win.strip()) <= len(title) + 20:      # captured only the heading, no body
        return None
    win = B._join_orphan_bullets(win)
    # PROSE, verbatim -- drop only the section's OWN heading line (the CSR heading names it);
    # child headings and all body text/lists are preserved exactly.
    body_lines = win.split("\n")
    if body_lines:
        import csr_builder as _B
        first = _B._DQ_NUMPFX.sub("", body_lines[0].strip()).strip()
        if first == title:
            body_lines = body_lines[1:]
    body_lines = _prune_children(body_lines, number or root_num or "", prune or set())
    body_text = _reflow_wrapped("\n".join(body_lines))       # join hard-wrapped continuation lines
    body_text = _strip_flattened_table_headers(body_text)    # drop flattened "No. Description" headers
    # Renumber lifted sub-headings under the CSR subsection (e.g. 14.1 -> 12.2.1.1), continuously
    # across this subsection's blocks via the shared `counters` list. Done AFTER pruning so pruned
    # children don't consume a number. Purely cosmetic (heading labels) -- body text is untouched.
    if base and counters is not None:
        body_text = _renumber_under(body_text, base, counters)
    # flow=True: the §12 verbatim framework reads as flowing paragraphs, not one line per sentence.
    prose_md = A._stream_to_md([("text", ln) for ln in body_text.split("\n")], flow=True)

    content_type = "PARAGRAPH"

    if with_tables and re.search(r"\btable\b|\bfigure\b", win, re.I):
        num = number or root_num or ""
        span = None
        if num:
            # page span of THIS section (top-level number preferred; sub if that's what matched)
            try:
                pat = re.compile(r"^" + re.escape(title) + r"$", re.I)
                span = B._intro_section_pages(result, root=num, pats=[pat],
                                              strong=True, allow_sub=("." in num))
            except Exception:
                span = None
        if span:
            s_pg, e_pg, _ = span
            tstream = _section_tables(result, s_pg, min(e_pg, s_pg + 8))
            figs = [p for (k, p) in tstream if k == "figure"]
            tbls = [p for (k, p) in tstream if k == "table" and not _is_offtopic_safety_table(p)]
            # place each figure NEXT TO its "Figure N" caption in the prose (not dumped at the end),
            # so the image sits with its caption; leftover figures go after the prose.
            if figs:
                prose_md = _place_figures(prose_md, figs)
                content_type = "MIXED_BLOCK"
            if tbls:
                tbl_md = A._stream_to_md([("table", t) for t in tbls])
                if tbl_md.strip():
                    prose_md = (prose_md + "\n\n" + tbl_md) if prose_md.strip() else tbl_md
                    content_type = "MIXED_BLOCK"

    parts = [prose_md] if prose_md.strip() else []

    md = "\n\n".join(p for p in parts if p.strip())
    if not md.strip() or not _body_is_substantive(md):
        return None
    return EvidenceBlock(
        match_type=match_type,
        source_document="Protocol",
        source_section=number or root_num or "",
        source_heading=title,
        semantic_topic=semantic_topic,
        markdown=md,
        content_type=content_type,
    )


# --------------------------------------------------------------- scattered mentions (bullets)
# Flattened 2-column table HEADERS that bleed into prose when a ruleless table is read as text:
# a row-number header ("No." / "S. No." / "Sr. No." / "Sl. No.") + a "Description"/"Criteria"
# header, and a lone Yes/No cell left before them (e.g. "at any dose: No. Description Results in
# death ..."). These are table furniture, not content -> removed so the sentence reads cleanly.
_FLAT_TBL_HDR = re.compile(
    r"(?::\s*)?(?:(?:Yes|No)\.\s+)?(?:S\.?\s*|Sr\.?\s*|Sl\.?\s*)?No\.?\s+"
    r"(?:Description|Criteri(?:on|a)|Seriousness(?:\s+criteri(?:on|a))?)\b\s*"
    r"(?:\d{1,2}[.)]?\s+)?",     # also swallow the first flattened row number ("… Description 1 Results…")
    re.I)


def _strip_flattened_table_headers(text: str) -> str:
    """Remove flattened table-header furniture ('No. Description', 'S. No. Criteria', a stray Yes/No
    cell) that a ruleless 2-column table drops into the prose. Keeps a sentence-leading colon."""
    def _repl(m):
        return ": " if m.group(0).lstrip().startswith(":") else " "
    return re.sub(r"\s{2,}", " ", _FLAT_TBL_HDR.sub(_repl, text or "")).strip()


def _is_flattened_row(s: str) -> bool:
    """A line that is really a row of a SCHEDULE-OF-ASSESSMENTS / tick grid flattened into text by
    the PDF text layer (e.g. "Vital Signs X X X X Clinical Laboratory Chemistry1 X2 ..."). find_tables
    cannot rebuild these grids (no ruled lines), so rather than emit them as garbled prose we drop
    them (the real schedule table is shown as an image under §9.5.1). Detected by >=2 standalone
    'X'/'X<digit>' schedule ticks, or a line dominated by 1-2 char tokens. A real MARKDOWN pipe-table
    row (starts with '|') is a genuine table and is never treated as flattened."""
    if s.lstrip().startswith("|"):
        return False
    toks = s.split()
    if len(toks) < 3:
        return False
    ticks = sum(1 for t in toks if re.fullmatch(r"[Xx]\d{0,2}\.?", t))
    if ticks >= 2:
        return True
    singles = sum(1 for t in toks if len(t.strip(".,()")) <= 2)
    return len(toks) >= 7 and singles / len(toks) >= 0.45


def _reflow_wrapped(text: str, strict: bool = False) -> str:
    """Join hard-wrapped continuation lines so a bullet or sentence is not split across lines (the
    protocol's text layer breaks a single point into several physical lines, e.g. "... together with
    an" / "assessment"). A line is a CONTINUATION of the previous when the previous line is 'open'
    (does not end in terminal punctuation and is not a heading) and the current line does not start a
    new structural element (bullet, numbered item, heading, or a short "Label:" line)."""
    out: list = []
    for ln in (text or "").split("\n"):
        st = ln.strip()
        if not st:
            out.append("")
            continue
        # strict (USER Dec-22): only a real tick grid (>=2 'X' ticks) is a flattened row -- a prose
        # line full of short tokens ("... of 3 ml, containing 30 mg solution for sc") is kept.
        if (_is_flattened_row(st) if not strict
                else sum(1 for t in st.split() if re.fullmatch(r"[Xx]\d{0,2}\.?", t)) >= 2):
            continue                        # the SoA is shown as its image under §12.5.1/§12.6
        new_struct = (bool(re.match(r"^[••▪◦*\-–]\s+", st))
                      or bool(re.match(r"^\d+[.)]\s+\S", st))
                      or _looks_heading(ln)
                      or bool(re.match(r"^[A-Z][A-Za-z /()]{0,22}:\s+\S", st)))
        if out and out[-1].strip():
            prev = out[-1].rstrip()
            open_prev = prev[-1] not in ".;:!?)•" and not _looks_heading(prev)
            # An UNCLOSED "(" on the previous line means the current line continues the parenthetical
            # (e.g. "... ICH-GCP (E6, step" + "5) guidelines ...") -- the "5)" closes the paren, it is
            # NOT a new numbered list item, so join it even though it matches the N) pattern.
            open_paren = prev.count("(") > prev.count(")")
            # strict: a short stand-alone sub-label line ("Day 1 Visit", "Treatment Phase") that
            # follows a closed sentence / blank line is a label, not a wrapped line -- keep it alone.
            if strict and open_prev and len(prev) <= 40 and len(prev.split()) <= 5 and (
                    len(out) < 2 or not out[-2].strip() or out[-2].rstrip()[-1:] in ".;:!?)"
                    or _looks_heading(out[-2])):
                open_prev = False
            if open_prev and (not new_struct or open_paren):
                out[-1] = prev + " " + st
                continue
        out.append(st)
    return "\n".join(out)


def _looks_heading(line: str) -> bool:
    import csr_builder as B
    s = line.strip()
    if not s or len(s) > 80:
        return False
    return bool(B._dq_heading_num(s)) or (s.isupper() and 4 < len(s) < 80)


def _concept_sentence(text: str, concept_re) -> str:
    """The sentence(s) within a paragraph line that actually mention the concept (up to two),
    so a bullet quotes the relevant clause rather than the whole paragraph."""
    parts = re.split(r"(?<=[.;])\s+", text.strip())
    hits = [p.strip() for p in parts if concept_re.search(p)]
    return " ".join(hits[:2]) if hits else text.strip()


def _scattered_bullets(result, concept_re, *, exclude_text: str = "", exclude_re=None,
                       exclude_num: str = "", cap: int = 16) -> "EvidenceBlock | None":
    """Collect content matching `concept_re` scattered across the protocol (headings AND
    paragraphs) as BULLET POINTS, one per distinct mention. A heading mention becomes
    "§num Title — <relevant sentence>"; a paragraph mention becomes the sentence(s) that mention
    the concept. Lines already contained in `exclude_text` (the direct-heading block) are skipped
    so nothing is duplicated; `exclude_re` drops off-topic lines. Deterministic, verbatim wording
    (no summarising). Returns an EvidenceBlock whose markdown is a bullet list, or None."""
    import csr_builder as B
    lines, _running = _heading_lines(result)
    lines = _reflow_wrapped("\n".join(lines)).split("\n")   # join hard-wrapped continuation lines
    ex = re.sub(r"\s+", "", exclude_text or "").lower()
    seen: set = set()
    bullets: list = []
    n = len(lines)
    for i, ln in enumerate(lines):
        s = ln.strip()
        if len(s) < 14 or B._DQ_TOC.search(s) or _is_flattened_row(s):
            continue
        # skip a BARE enumeration sub-item ("4) medical or surgical intervention…", "c) led to …") --
        # these are fragments of a definition list, not standalone mentions, and only fragment §12.
        if re.match(r"^[•●▪◦\-\s]*(?:\d{1,2}|[a-z])\)\s", s):
            continue
        if not concept_re.search(s):
            continue
        if exclude_re is not None and exclude_re.search(s):
            continue
        if ex and re.sub(r"\s+", "", s).lower()[:80] in ex:      # already in the direct block
            continue
        if _looks_heading(ln):
            num = B._dq_heading_num(s) or ""
            # skip the direct-heading section itself (already lifted whole above) and its children
            if exclude_num and num and (num == exclude_num or num.startswith(exclude_num + ".")):
                continue
            title = B._DQ_NUMPFX.sub("", s).strip()
            follow = ""
            for j in range(i + 1, min(i + 8, n)):
                fj = lines[j].strip()
                if fj and not _looks_heading(lines[j]):
                    follow = _concept_sentence(fj, concept_re) if concept_re.search(fj) else fj
                    break
            # no "§num" prefix (a heading like "12 Lead Electrocardiogram" would read as a section
            # number); just the heading title and its relevant sentence.
            txt = title + ((" — " + follow) if follow else "")
            is_heading_bullet = True
        else:
            txt = _concept_sentence(s, concept_re)
            is_heading_bullet = False
        txt = re.sub(r"\s+", " ", txt).strip(" —-")
        txt = re.sub(r"^[•●▪◦\-\s]+", "", txt).strip()       # strip stray leading bullet glyphs
        # drop TOC crumbs (dotted leaders / a trailing page number), citations, and flattened
        # schedule/tick-grid rows (the SoA is shown as its image, not as garbled bullet text)
        if (re.search(r"\.{4,}", txt) or re.search(r"\s\d{1,3}$", txt) or re.search(r"\[\d", txt)
                or _is_flattened_row(txt)):
            continue
        # a mention must be a real clause, not a wrapped fragment (>= 5 words), and not a bare
        # trailing-colon label ("SAE – Serious Adverse Event:") which only fragments the section.
        if not is_heading_bullet and (len(txt.split()) < 5 or
                                      (txt.endswith(":") and len(txt.split()) < 6)):
            continue
        key = re.sub(r"\s+", "", txt).lower()[:110]
        if len(txt) < 18 or key in seen:
            continue
        seen.add(key)
        bullets.append(txt)
        if len(bullets) >= cap:
            break
    if not bullets:
        return None
    # render as FLOWING paragraphs (one per distinct mention), not a "- " bullet list, so §12 reads
    # as prose rather than fragmented points.
    return EvidenceBlock("SEMANTIC_TOPIC_MATCH", "Protocol", "", "mentions across the protocol",
                         "", "\n\n".join(bullets), "PARAGRAPH")


# --------------------------------------------------------------- package builder
def _direct_number(result, spec: SubsectionSpec, claimed: set) -> tuple | None:
    """The (line_index, number, title) of this subsection's DIRECT heading -- the first
    protocol heading, top-down, matching a direct pattern and not already claimed. Section
    numbers are never hardcoded; specificity comes from the ordering of `spec.direct`."""
    ms = _find_matches(result, spec.direct, claimed=claimed)
    return ms[0] if ms else None


def build_evidence(result, spec: SubsectionSpec, *, claimed: set | None = None,
                   prune: set | None = None, max_related: int = 3) -> list:
    """Verbatim evidence package for ONE CSR subsection: its DIRECT heading section first
    (highest priority, never buried by related content -- spec s10/s11/s27), then related
    sections found elsewhere (SEMANTIC_TOPIC_MATCH). `claimed` (mutated) records sections
    already lifted, so nothing duplicates across CSR sections (spec s31); `prune` names child
    subtrees a more-specific subsection owns, removed from a combined-section lift. Returns
    list[EvidenceBlock]. Prefer `build_all` for the whole of Section 12 (correct claim order)."""
    import csr_builder as B
    if not B._has_text_layer(result):
        return []
    claimed = claimed if claimed is not None else set()
    blocks: list = []
    counters: list = []                      # continuous 12.x.y numbering across this subsection

    hit = _direct_number(result, spec, claimed)
    direct_key: str | None = None
    if hit is not None:
        i, num, title = hit
        blk = _lift_block(result, i, num, title, match_type="DIRECT_HEADING_MATCH",
                          semantic_topic=spec.semantic_topic, prune=prune,
                          base=spec.csr_number, counters=counters)
        if blk is not None:
            blocks.append(blk)
            direct_key = num if num else title.lower()
            claimed.add(direct_key)

    # SCATTERED-CONTENT MODE (§12.3 / §12.4): keep the whole-section DIRECT block above, then list
    # every other place the concept appears in the protocol as bullet points (one per mention). For
    # §12.4 this dynamically pulls death content from wherever it is written (SAE reporting, CV/death
    # events, follow-up, definitions, ...). Replaces the full related-section blocks for these specs.
    if getattr(spec, "scatter_concept", None) is not None:
        exclude_text = blocks[0].markdown if (blocks and direct_key) else ""
        exclude_num = direct_key if (direct_key and direct_key[0].isdigit()) else ""
        sblk = _scattered_bullets(result, spec.scatter_concept,
                                  exclude_text=exclude_text, exclude_re=spec.scatter_exclude,
                                  exclude_num=exclude_num)
        if sblk is not None:
            blocks.append(sblk)
        return blocks

    if spec.related:
        for i, num, title in _find_matches(result, spec.related, claimed=claimed):
            if len(blocks) - (1 if direct_key else 0) >= max_related:
                break
            blk = _lift_block(result, i, num, title, match_type="SEMANTIC_TOPIC_MATCH",
                              semantic_topic=spec.semantic_topic, prune=prune,
                              base=spec.csr_number, counters=counters)
            if blk is not None:
                blocks.append(blk)
                claimed.add(num if num else title.lower())
    return blocks


# Order in which subsections CLAIM protocol sections: most-specific safety concept first, so a
# combined "Adverse Events and Serious Adverse Events" section's death/SAE children are owned by
# 12.4/12.3 before the general 12.2 lift, and pruned out of it. Output stays in CSR order.
_CLAIM_ORDER = ["deaths", "sae", "exposure", "ae"]
_CSR_ORDER = ["exposure", "ae", "sae", "deaths"]


def build_all(result) -> dict:
    """Verbatim evidence packages for ALL of CSR Section 12 (12.1/12.2.1/12.3/12.4) in one pass,
    with cross-subsection ownership resolved. Subsections are processed MOST-SPECIFIC first
    (`_CLAIM_ORDER`: deaths, sae, exposure, ae) sharing one `claimed` set: each lifts and claims its
    own sections (direct + related), and a later, less-specific subsection's combined-CHAPTER lift
    (e.g. the whole "ADVERSE EVENTS" chapter for 12.2.1) has every already-claimed DESCENDANT pruned
    out -- so the SAE subsections go to 12.3 and death subsections to 12.4, not into 12.2.1. Sub-
    heading numbers are renumbered under each CSR subsection (12.2.1.x, 12.3.x). Returns
    {key: list[EvidenceBlock]} keyed by 'exposure'/'ae'/'sae'/'deaths' in CSR order."""
    import csr_builder as B
    out = {k: [] for k in SPECS}
    if not B._has_text_layer(result):
        return out
    claimed: set = set()
    for key in _CLAIM_ORDER:
        # prune=claimed: a lift keeps only the parts of its section NOT already owned by a more
        # specific subsection (_prune_children restricts this to descendants of the lifted section).
        out[key] = build_evidence(result, SPECS[key], claimed=claimed, prune=claimed)
    # §12.4 DEATHS -- concept-driven refinement (csr_deaths): keep a REAL deaths section's verbatim
    # lift when one exists; otherwise REPLACE the raw death-scatter with a classified, consolidated
    # PLANNED framework narrative (SAE-death capture / reporting / cause / follow-up / etc.), or
    # nothing when there is no usable death evidence. Actual death counts still come only from the
    # TLF (death_tlf_routing), never the protocol.
    try:
        import csr_deaths
        dblocks = out.get("deaths") or []
        has_direct = any(getattr(b, "match_type", "") == "DIRECT_HEADING_MATCH" for b in dblocks)
        if has_direct:
            out["deaths"] = [b for b in dblocks if b.match_type == "DIRECT_HEADING_MATCH"]
        else:
            fb, _dmap = csr_deaths.death_framework_block(result, tlf_items=None)
            out["deaths"] = [fb] if fb is not None else []
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section12_evidence")                                        # keep build_evidence's result on any failure
    return {k: out[k] for k in _CSR_ORDER}


# An SAE seriousness criterion that establishes death is captured within the SAE framework.
_SAE_DEATH_CRITERION = re.compile(
    r"results?\s+in\s+death|led\s+to\s+death|leading\s+to\s+death|"
    r"an\s+adverse\s+event\s+that\b[^.]{0,60}\bdeath|\bfatal\b", re.I)


def _death_captured_as_sae(result, sae_blocks) -> "EvidenceBlock | None":
    """When the protocol defines NO separate deaths section but its SERIOUS-ADVERSE-EVENT framework
    lists death as a seriousness criterion (an SAE "results in"/"leads to" death), CSR §12.4 should
    not be empty: it carries a DERIVED statement that deaths are recorded and reported as serious
    adverse events, cross-referencing §12.3. Grounded in the protocol's own SAE definition -- it
    invents no death counts, causes or results. Returns the block, or None when the SAE framework
    does not establish that death is captured (then §12.4 legitimately shows the no-source note)."""
    src_section = ""
    found = False
    for b in (sae_blocks or []):
        if _SAE_DEATH_CRITERION.search(getattr(b, "markdown", "") or ""):
            found, src_section = True, (getattr(b, "source_section", "") or "")
            break
    if not found:
        try:
            lines, _running = _heading_lines(result)
            if _SAE_DEATH_CRITERION.search(_reflow_wrapped("\n".join(lines))):
                found = True
        except Exception:
            found = False
    if not found:
        return None
    md = (
        "No separate deaths section is defined in the study protocol. Under the protocol's "
        "safety-reporting framework, any adverse event that results in or leads to death meets the "
        "seriousness criteria and is recorded and reported as a serious adverse event (see "
        "Section 12.3, Serious Adverse Events and Other Significant Adverse Events). All deaths "
        "occurring during the study, including the cause of death and the relationship to study "
        "treatment, are therefore captured through serious adverse event reporting and are "
        "summarised from the study results below."
    )
    return EvidenceBlock(
        match_type="DERIVED_FROM_SAE",
        source_document="Protocol",
        source_section=src_section,
        source_heading="Deaths captured within the serious adverse event framework",
        semantic_topic="DEATHS",
        markdown=md,
        content_type="PARAGRAPH",
    )


# ------------------------------------------------------------------- CSR subsections
# Heading pattern-sets. Titles are matched with their number stripped (see _title_of), so
# "8.3 Adverse Events and Serious Adverse Events" matches by its title. Ordered specific-first.
# Section / table numbers are NEVER hardcoded -- only clinical heading wording is matched.

# CSR 12.2.1 BRIEF SUMMARY OF ADVERSE EVENTS -- the protocol's PLANNED AE framework.
_AE_SPEC = SubsectionSpec(
    key="ae", csr_number="12.2.1",
    csr_title="Brief Summary of Adverse Events",
    semantic_topic="ADVERSE_EVENTS",
    direct=[
        re.compile(r"^adverse\s+events?$", re.I),
        re.compile(r"^adverse\s+events?\s+and\s+serious\s+adverse\s+events?$", re.I),
        re.compile(r"^(recording|reporting|assessment|collection|documentation)\s+of\s+adverse\s+events?$", re.I),
        re.compile(r"^adverse\s+(events?|experiences?|reactions?|drug\s+reactions?)(\s+.*)?$", re.I),
        re.compile(r"^(treatment[- ]emergent\s+)?adverse\s+events?(\s+\(aes?\))?$", re.I),
    ],
    related=[
        re.compile(r"^adverse\s+events?:.*", re.I),      # "Adverse Events: Definitions and Procedures"
        re.compile(r"^definitions?\s+(and\s+procedures?\s+)?(of|for)\s+adverse\s+events?$", re.I),
        re.compile(r"^(definition|assessment)\s+of\s+(an?\s+)?adverse\s+events?$", re.I),
        re.compile(r"^recording\s+and\s+follow[- ]?up\s+of\s+ae", re.I),
    ],
    # also gather AE-FRAMEWORK mentions scattered elsewhere as bullets (definition/classification/
    # severity/causality/TEAE/collection & reporting period), EXCLUDING serious-AE and death text
    # (those are owned by §12.3/§12.4 and pruned out of the direct AE lift).
    scatter_concept=re.compile(
        r"treatment[- ]emergent|\bteae\b|adverse\s+drug\s+reaction|adverse\s+experience|"
        r"(severity|intensity|grading|toxicity\s+grade)\b|causality|relatedness|"
        r"relationship\s+to\s+(the\s+)?(study\s+)?(treatment|drug|product)|"
        r"collection\s+(period|of\s+adverse)|recording\s+of\s+adverse|reporting\s+period|"
        r"definition\s+of\s+(an?\s+)?adverse\s+event", re.I),
    scatter_exclude=re.compile(r"serious\s+adverse|\bsaes?\b|\bdeaths?\b|\bfatal|mortalit", re.I),
)

# CSR 12.1 EXTENT OF EXPOSURE -- extract the planned exposure ANALYSIS from the SAP too (not just
# the protocol). The SAP commonly defines "Extent of Exposure" (duration / cumulative dose / % of
# subjects exposed) inside its Safety-Analyses section, which the CSR otherwise shows only under
# §9.5.1. Heading wording only -- no SAP section numbers hardcoded.
_SAP_EXPOSURE_TITLE = re.compile(
    r"extent\s+of\s+exposure|duration\s+of\s+(exposure|treatment|dosing|therapy|study\s+(drug|"
    r"treatment|medication))|(study\s+(drug|treatment|medication)|treatment|drug|investigational"
    r"\s+product)\s+exposure|exposure\s+to\s+(the\s+)?(study\s+)?(drug|treatment|medication|"
    r"investigational|therapy)|treatment\s+(compliance\s+and\s+)?exposure", re.I)


def exposure_from_sap(sap_result) -> "EvidenceBlock | None":
    """Lift the SAP's planned EXTENT-OF-EXPOSURE analysis (duration / cumulative dose / % exposed)
    so CSR §12.1 reflects the SAP as well as the protocol. Finds the first exposure-titled heading
    in the SAP body and captures its section (its own subsections included) up to the next
    non-subsection heading; verbatim, no summarising. Returns None when the SAP has no exposure
    section (then §12.1 falls back to the protocol source only)."""
    if sap_result is None or not getattr(sap_result, "pdf_bytes", None):
        return None
    import csr_assembly as A
    try:
        lines = A._sap_body_lines(sap_result)
    except Exception:
        return None
    start = -1
    start_num = ""
    start_title = ""
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or A._SAP_TOC_RE.search(s):                 # skip TOC / dotted-leader lines
            continue
        m = A._SAP_NUMHEAD2.match(s)
        title = (m.group(2) if m else s).strip()
        num = m.group(1) if m else ""
        is_head = (bool(m) and len(title) < 80) or (s.isupper() and 4 < len(s) < 80)
        if is_head and _SAP_EXPOSURE_TITLE.search(title):
            start, start_num, start_title = i, num, title
            break
    if start < 0:
        return None
    body: list = []
    for j in range(start + 1, len(lines)):
        s = lines[j].strip()
        if not s:
            continue
        m = A._SAP_NUMHEAD2.match(s)
        if m and len(m.group(2)) < 80:
            jn = m.group(1)
            if start_num:
                # stop at a heading that is NOT a subsection of the exposure section
                if not jn.startswith(start_num + "."):
                    break
            else:
                break                                        # unnumbered start: stop at any heading
        elif s.isupper() and 4 < len(s) < 80 and not start_num:
            break
        if A._SAP_TOC_RE.search(s):
            continue
        body.append(lines[j])
    if not any(b.strip() for b in body):
        return None
    md = A._stream_to_md([("text", x) for x in body])
    if not md.strip():
        return None
    return EvidenceBlock(
        match_type="SAP_EXPOSURE",
        source_document="SAP",
        source_section=start_num,
        source_heading=start_title,
        semantic_topic="TREATMENT_EXPOSURE",
        markdown=md,
        content_type="PARAGRAPH",
    )


# CSR 12.3 SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT ADVERSE EVENTS.
_SAE_SPEC = SubsectionSpec(
    key="sae", csr_number="12.3",
    csr_title="Serious Adverse Events and Other Significant Adverse Events",
    semantic_topic="SERIOUS_ADVERSE_EVENTS",
    direct=[
        re.compile(r"^serious\s+adverse\s+events?(\s+.*)?$", re.I),
        re.compile(r"^(reporting|definition|recording|management|assessment)\s+of\s+(a\s+)?serious\s+adverse\s+events?.*$", re.I),
        re.compile(r"^definition\s+of\s+sae$", re.I),
        re.compile(r"^(other\s+)?significant\s+adverse\s+events?$", re.I),
        re.compile(r"^adverse\s+events?\s+of\s+special\s+interest$", re.I),
        re.compile(r"^serious\s+(events?|safety\s+events?)$", re.I),
        re.compile(r"^seriousness(\s+criteria)?$", re.I),
    ],
    related=[
        re.compile(r"^reporting\s+of\s+sae\b.*", re.I),
        re.compile(r"^(reporting|recording|management|follow[- ]?up|documentation)\s+of\s+"
                   r"(a\s+)?serious\s+adverse\s+events?.*$", re.I),
        re.compile(r"^procedures?\s+for\s+reporting\s+(a\s+)?serious\s+adverse\s+events?.*$", re.I),
        re.compile(r"^definition\s+of\s+(medical\s+device\s+)?sae\b.*", re.I),
        re.compile(r"^(other\s+)?significant\s+(adverse\s+events?|safety\s+events?)$", re.I),
        re.compile(r"^(important|medically\s+important)\s+(adverse\s+)?events?$", re.I),
        re.compile(r"^events?\s+of\s+(special|clinical)\s+interest$", re.I),
        re.compile(r"^\s*aesi\b.*", re.I),
    ],
    scatter_concept=re.compile(
        r"serious\s+adverse\s+event|\bsaes?\b|life[- ]threatening|medically\s+important\s+event|"
        r"(other\s+)?significant\s+adverse\s+event|congenital\s+anomal|seriousness\s+criteria|"
        r"persistent\s+.{0,24}(disab|incapac)|adverse\s+events?\s+of\s+special\s+interest",
        re.I),
    # Lines that trip the SAE concept word (e.g. "life-threatening", "SAE") but are NOT SAE-framework
    # content must not be scattered into §12.3 (mirrors the AE/Deaths scatter_exclude). Drops:
    #  - blinding / emergency-unblinding text ("...in an emergency, potentially life-threatening...");
    #  - efficacy instruments / endpoints (PGI-C/PGI-S, AMRA, "time to ... symptom relief",
    #    hazard ratios, p-values, 95% CI) that belong in §11, not §12.3;
    #  - run-on ABBREVIATION-glossary rows ("...SAE serious adverse event SAP statistical analysis
    #    plan...", "PK pharmacokinetics", "SOC system organ class", "QoL quality of life").
    # The direct SAE-heading block is NOT filtered by this, so the real SAE definition / seriousness
    # criteria (including the legitimate "is life-threatening" criterion) are always kept.
    scatter_exclude=re.compile(
        r"unblind|break\s+the\s+(study\s+)?blind|medical\s+monitor|"
        r"\bPGI-?[CS]\b|\bAMRA\b|hazard\s+ratio|\b95%\s*ci\b|\bp[\s-]*(?:value)?\s*[<=]\s*0|"
        r"time\s+to\s+(?:onset|substantial|reduction|complete|end\b)|symptom\s+relief|"
        r"\b(?:primary|secondary)\s+(?:efficacy\s+)?endpoint\b|"
        r"SAP\s+statistical\s+analysis\s+plan|PK\s+pharmacokinetics|"
        r"SOC\s+system\s+organ\s+class|QoL\s+quality\s+of\s+life",
        re.I),
)

# CSR 12.4 DEATHS -- death AS A SAFETY EVENT (not mortality as an efficacy endpoint).
_DEATH_SPEC = SubsectionSpec(
    key="deaths", csr_number="12.4", csr_title="Deaths",
    semantic_topic="DEATHS",
    direct=[
        re.compile(r"^deaths?$", re.I),
        re.compile(r"^(patient|subject|participant)\s+deaths?$", re.I),
        re.compile(r"^(cardiovascular\s+and\s+death|death\s+and\s+cardiovascular)\s+events?$", re.I),
        re.compile(r"^(deaths?\s+and\s+serious\s+adverse\s+events?|serious\s+adverse\s+events?\s+and\s+deaths?)$", re.I),
        re.compile(r"^fatal\s+(adverse\s+)?events?$", re.I),
        re.compile(r"^(cause|causes?)\s+of\s+death(\s+.*)?$", re.I),
    ],
    related=[
        re.compile(r"^(death|mortality|fatal[- ]event|survival|vital[- ]status)\s+"
                   r"(event|reporting|report|follow[- ]?up|notification|documentation|adjudication|assessment)s?$", re.I),
        re.compile(r"^(death|mortality|endpoint|event)\s+adjudication$", re.I),
        re.compile(r"^(vital\s+status|survival(\s+follow[- ]?up)?)$", re.I),
    ],
    # §12.4: dynamically extract ANY death-related content anywhere in the protocol.
    scatter_concept=re.compile(
        r"\bdeaths?\b|\bdied\b|\bfatal\b|\bfatalit|mortalit|deceased|cause\s+of\s+death|"
        r"results?\s+in\s+death|leading\s+to\s+death|fatal\s+outcome", re.I),
    # skip content that is NOT a study death: (a) SAE-SERIOUSNESS-CRITERIA / the definition of a
    # SERIOUS adverse event (belongs in §12.3, not Deaths) -- these list "led to death" as one
    # seriousness criterion and also mention life-threatening / risk of death, so the death
    # concept-match would otherwise pull the whole SAE definition into §12.4; (b) efficacy
    # mortality-ANALYSIS method lines; (c) efficacy COMPOSITE endpoints (MACE / non-fatal …);
    # (d) BACKGROUND disease-burden / epidemiology.
    scatter_exclude=re.compile(
        # (a) SAE seriousness-criteria / SAE definition context
        r"life[- ]?threatening|important\s+medical\s+event|serious\s+deterioration|"
        r"an\s+adverse\s+event\s+that|medical\s+or\s+surgical\s+intervention|"
        r"immediate\s+risk\s+of\s+death|congenital\s+(abnormalit|anomal)|birth\s+defect|"
        r"fo?etal\s+(distress|death)|persistent\s+or\s+significant\s+disabilit|"
        r"(in[- ]?patient|prolong\w*)\s+.{0,20}hospitali[sz]|seriousness\s+crit|"
        r"is\s+considered\s+(a\s+)?(serious|sae)|meets?\s+(the\s+)?serious(ness)?\s+crit|"
        # (b) efficacy mortality-analysis method lines
        r"time[- ]to[- ]event|hazard\s+ratio|kaplan|log[- ]rank|\bcox\b|proportional\s+hazard|"
        r"survival\s+(analysis|model|curve|function|probabilit)|"
        # (c) efficacy composite endpoints
        r"\bmace\b|composite\s+(endpoint|outcome)|non[- ]fatal|primary\s+(composite\s+)?endpoint|"
        # (d) background epidemiology / disease burden
        r"worldwide|globally|leading\s+cause\s+of\s+death|number\s+one\s+killer|epidemiolog|"
        r"morbidity\s+and\s+mortality|burden\s+of|prevalence|\bet\s+al\b|\bwho\s+report", re.I),
)

# CSR 12.1 EXTENT OF EXPOSURE -- treatment EXPOSURE (planned dose / regimen / duration / dose
# modification), per the CSR Section-12 rules doc. NOT concomitant medications (those are excluded
# from 12.1 by the rules and already live in CSR 9.4.7). Exposure duration = time from first to last
# administration of study drug; the actual exposure numbers come from the TLF (exposure_tlf_routing).
_EXPOSURE_SPEC = SubsectionSpec(
    key="exposure", csr_number="12.1",
    csr_title="Extent of Exposure",
    semantic_topic="TREATMENT_EXPOSURE",
    direct=[
        re.compile(r"^extent\s+of\s+exposure$", re.I),
        re.compile(r"^(study\s+)?(treatment|drug|intervention|product)\s+exposure$", re.I),
        re.compile(r"^exposure\s+to\s+(study\s+)?(treatment|drug|intervention|product)$", re.I),
        re.compile(r"^duration\s+of\s+(exposure|treatment|study\s+(drug|intervention|treatment)|dosing|therapy)$", re.I),
        re.compile(r"^(study\s+)?(treatment|drug|device|intervention|product)\s+administration$", re.I),
        re.compile(r"^administration\s+of\s+(the\s+)?(study\s+)?(treatment|drug|device|intervention|product)$", re.I),
        re.compile(r"^(dosage|dose)(\s+(and\s+)?(administration|regimen|schedule))?$", re.I),
        # a DEVICE / procedure study's exposure = the treatment procedure (fallback, lower priority)
        re.compile(r"^treatment\s+procedures?$", re.I),
    ],
    related=[
        re.compile(r"^(study\s+)?(treatment|drug|intervention|product)\s+compliance$", re.I),
        re.compile(r"^dose\s+(modification|interruption|reduction|adjustment|delay)s?$", re.I),
        re.compile(r"^(treatment|dose|dosing)\s+(interruption|modification|reduction)s?$", re.I),
        re.compile(r"^drug\s+accountab", re.I),
        re.compile(r"^discontinuation\s+of\s+(study\s+)?(treatment|intervention|drug|product)$", re.I),
    ],
    # INDIRECT (planned-exposure) matches scattered across the protocol -> bullets: duration/doses/
    # cumulative dose/compliance/dose-modification/discontinuation. Exposure duration = first-to-last
    # administration. STRICTLY excludes concomitant meds, PK (AUC/Cmax/Tmax), AEs/deaths, efficacy,
    # dose-SELECTION rationale, and general safety monitoring (vitals/ECG/labs) -- per the §12.1 rules
    # (treatment vocabulary != treatment exposure).
    scatter_concept=re.compile(
        r"extent\s+of\s+exposure|duration\s+of\s+(exposure|treatment|study\s+(drug|intervention|treatment)|dosing|therapy)|"
        r"treatment\s+duration|(number|total|cumulative)\s+(of\s+)?doses?|doses?\s+(administered|received|planned)|"
        r"dose\s+intensity|(planned|actual)\s+(dose|duration|exposure)|"
        r"dose\s+(modification|interruption|reduction|adjustment|delay|escalation|resumption)|"
        r"missed\s+doses?|drug\s+accountab|treatment\s+(compliance|adherence)|"
        r"discontinuation\s+of\s+(study\s+)?(treatment|intervention|drug|product)|"
        r"exposure\s+(to\s+study|duration|period)|first\s+(administration|dose).{0,40}last\s+(administration|dose)|"
        r"study\s+(drug|device|intervention|product)\s+(is|are|was|were|will\s+be)?\s*administered|"
        r"treatment\s+procedure|number\s+of\s+(subjects?|patients?|participants?)\s+(treated|exposed)|"
        r"administration\s+of\s+(the\s+)?(study\s+)?(treatment|drug|device|intervention|product)",
        re.I),
    scatter_exclude=re.compile(
        r"concomitant|prior\s+medication|pharmacokinet|\bpk\b|\bauc\b|\bcmax\b|\btmax\b|"
        r"adverse\s+event|\bsaes?\b|\bdeaths?\b|\bfatal|efficacy|\bresponse\b|endpoint|"
        r"dose\s+(selection|rationale|justification)|vital\s+sign|\becg\b|laborator", re.I),
)

SPECS = {
    "exposure": _EXPOSURE_SPEC,
    "ae": _AE_SPEC,
    "sae": _SAE_SPEC,
    "deaths": _DEATH_SPEC,
}


# ============================================================ CSR 12.5 Clinical Laboratory Evaluation
# The protocol's SAFETY-ASSESSMENT section (which lists the tests taken for patients). Its lead
# content -> CSR 12.5; ALL of its sub-headings -> CSR 12.5.1, renumbered 12.5.1.x. Chosen by direct
# heading match, MOST-SPECIFIC first. Section numbers are discovered, never hardcoded.
_LABS_DIRECT_PATS = [
    re.compile(r"^clinical\s+(safety\s+)?laboratory\s+(assessment|evaluation|test|sampling|parameter)s?$", re.I),
    re.compile(r"^laboratory\s+(assessment|evaluation|test|sampling|parameter|safety)s?$", re.I),
    re.compile(r"^safety\s+(assessment|variable|measure|parameter|evaluation|monitoring)s?$", re.I),
    re.compile(r"^assessment\s+of\s+safety(\s+and\s+tolerability)?$", re.I),
    re.compile(r"^safety\s*(and|/)\s*tolerability$", re.I),
    re.compile(r"^(safety|clinical)\s+assessments?\s+and\s+procedures?$", re.I),
    re.compile(r"^clinical\s+investigation\s+procedures?$", re.I),
    re.compile(r"^study\s+(assessments?|procedures?|evaluations?)$", re.I),
    re.compile(r"^data\s+collection\s+and\s+statistical\s+analysis$", re.I),
]
# Sub-headings that are NOT laboratory/safety-test content -> not lifted into 12.5.1 (they have
# their own CSR homes). Per the rules doc's "should NOT be extracted" for 12.5.
_LABS_SUB_SKIP = re.compile(
    r"^(randomi|blind|unblind|efficacy|pharmacokinet|pharmacodynam|\bpk\b|\bpd\b|statistical|"
    r"data\s+(collection|management|handling)|source\s+data|case\s+report\s+form|"
    r"follow[- ]?up\s+(for|of|procedures?)|withdrawal|discontinu|early\s+termination|replacement|"
    r"concomitant|prior\s+(and\s+concomitant\s+)?medication|informed\s+consent|"
    r"enrol|eligibilit|inclusion\s+criteria|exclusion\s+criteria|screening\s+procedure|"
    r"treatment\s+error|misuse|abuse|overdose|product\s+complaint|safety\s+reporting|"
    r"end\s+of\s+(study|trial|treatment)|schedule\s+of\s+(assessment|event|activit)|"
    r"sample\s+size|interim\s+analysis|(the\s+)?adverse\s+events?$|serious\s+adverse|"
    r"treatment\s+(assignment|allocation)|study\s+(design|drug\s+administration))", re.I)


def _child_num(num: str, root: str) -> bool:
    """True if `num` is a proper descendant of `root` (e.g. 8.2.1 under 8.2)."""
    return bool(num) and num != root and num.startswith(root + ".")


def _capture_section_full(result, i: int, root: str, strict: bool = False):
    """Capture a whole section from heading line `i` to the NEXT REAL SECTION, robust to long
    ENUMERATED LISTS inside it. `csr_builder._intro_capture` treats an enumerated item like
    "14. Known or suspected Pregnancy" as the start of section 14 and truncates -- so a chapter
    containing eligibility criteria (1..14+) is cut off. Here a boundary is a genuine heading:
    an ALL-CAPS chapter title ("14 ADVERSE EVENT & DEVICE DEFICIENCIES"), or a heading-like Title-
    Case sibling subsection ("14.1 Foo") -- never a sentence-case enumerated list item. Returns
    (text, root)."""
    import csr_builder as B
    lines, running = _heading_lines(result)
    root_lead = root.split(".")[0] if root else ""
    buf = [lines[i]]
    total = len(lines[i])
    for j in range(i + 1, len(lines)):
        lj = lines[j]
        s = lj.strip()
        if not s:
            buf.append(lj)
            continue
        if B._DQ_TOC.search(lj):
            continue
        num = B._dq_heading_num(s)
        title = B._DQ_NUMPFX.sub("", s).strip()
        stop = False
        if num and root and not (num == root or _child_num(num, root)):
            if "." in num:                                   # non-child multi-component -> sibling
                if len(s) < 90 and title[:1].isalpha() and not title.rstrip().endswith((".", ",", ";")):
                    stop = True
            elif title.isupper() and 3 < len(title) < 80:    # ALL-CAPS next chapter
                stop = True
            elif root_lead.isdigit():                        # heading-like Title-Case next chapter
                try:
                    nn = int(num)
                except ValueError:
                    nn = -1
                lower_ratio = (sum(c.islower() for c in title) / max(1, len(title)))
                if (int(root_lead) < nn <= int(root_lead) + 2 and len(s) < 70
                        and title[:1].isupper() and len(title.split()) <= 8
                        and lower_ratio < 0.55 and not title.rstrip().endswith((".", ",", ";"))):
                    stop = True                              # a real short heading, not a sentence
        elif s.isupper() and 4 < len(s) < 80 and len(s.split()) >= 2 and not num:
            stop = True                                      # unnumbered ALL-CAPS next chapter
        if stop:
            break
        buf.append(lj)
        total += len(lj)
        if total > 45000:
            break
    return B._clean_block("\n".join(buf), running, strict=strict), root


def _renumber_children(text: str, base: str, root: str) -> str:
    """Renumber ONLY the true child sub-headings of `root` (e.g. 8.2.1/8.2.6 under 8.2) sequentially
    under `base` (12.5.1.1, 12.5.1.2, ...). Enumerated list items ("1. ...", eligibility criteria)
    and stray ALL-CAPS/header noise are LEFT AS BODY TEXT — not mistaken for sub-headings. This keeps
    a broad procedures chapter from renumbering its criteria lists as 12.5.1.x."""
    import csr_builder as B
    lines = text.split("\n")
    counters: list = []
    out: list = []
    for ln in lines:
        s = ln.strip()
        num = B._dq_heading_num(s)
        if num and root and _child_num(num, root) and len(s) < 90:
            title = B._DQ_NUMPFX.sub("", s).strip()
            depth = max(1, num.count(".") - root.count("."))
            depth = min(depth, len(counters) + 1)
            if depth > len(counters):
                counters += [0] * (depth - len(counters))
            else:
                del counters[depth:]
            counters[depth - 1] += 1
            out.append(f"{base}." + ".".join(str(c) for c in counters) + " " + title)
        else:
            out.append(ln)
    return "\n".join(out)


def _strip_running_furniture(text: str) -> str:
    """Remove protocol running-header/footer furniture that the section capture pulls in at page
    boundaries — 'Protocol Amendment N: CODE [date]', 'Protocol Number: …', 'Page N of M',
    'CONFIDENTIAL', and a trailing sponsor banner ('<Name> B.V./Inc./GmbH/Ltd'). Generic (keyed on
    furniture shape, not a study name) so lifted sections show content, not provenance."""
    t = text or ""
    t = re.sub(r"(?i)\s*Protocol\s+Amendment\s+[\d.]+\s*:?\s*[\w\-]+"
               r"(?:\s+\d{1,2}\s+[A-Za-z]+\s+\d{4})?", " ", t)
    t = re.sub(r"(?i)\s*Protocol\s+(?:Number|No\.?)\s*:?\s*[\w\-/]+", " ", t)
    t = re.sub(r"(?i)\s*Page\s+\d+\s+of\s+\d+", " ", t)
    t = re.sub(r"(?i)\s*\bCONFIDENTIAL\b", " ", t)
    # a sponsor banner left dangling at a line/section end
    t = re.sub(r"(?m)\s*(?:[A-Z][A-Za-z&.\-]+\s+){0,4}"
               r"(?:B\.?\s?V\.?|Inc\.?|Ltd\.?|LLC|GmbH|Corporation|N\.?\s?V\.?)\s*(?=$)", " ", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def lift_section_blocks(result, pats, domain: str = "GENERIC", *,
                        bold_headings: bool = True, include_figures: bool = True,
                        max_table_pages: int = 16, strict: bool = False,
                        include_tables: bool = True) -> list:
    """GENERIC source-faithful lift of a WHOLE protocol section (first heading whose title matches
    `pats`) into a list of EvidenceBlock for `_evidence_html`: the section's lead + ALL nested
    sub-headings (rendered as BOLD titles, protocol numbers stripped so they never collide with the
    CSR's own fixed sub-numbers) + any TABLES and FIGURES on its pages (captions preserved by the
    content-stream lifter). Nothing is dropped or rewritten. Returns [] if the section is not found.
    Used for §9.1/§9.2 (Investigational Plan), §9.5.1 (Assessment of Efficacy/Safety) and §9.5.3
    (Statistics) — see csr_export."""
    import csr_builder as B
    import csr_assembly as A
    if not B._has_text_layer(result):
        return []
    hit = None
    for i, num, title in _find_matches(result, pats, claimed=set()):
        hit = (i, num, title)
        break
    if hit is None:
        return []
    i, num, title = hit
    root = num or ""
    # strict (USER Dec-22, §9.4.7/§9.4.8): keep body lines that merely mention the drug name that
    # also appears in the running header.
    win, _rt = _capture_section_full(result, i, root, strict=strict)
    if len(win.strip()) <= len(title) + 20:
        return []
    win = _reflow_wrapped(B._join_orphan_bullets(win), strict=strict)
    body = win.split("\n")
    if body:
        first = B._DQ_NUMPFX.sub("", body[0].strip()).strip()
        if first.lower() == title.lower():
            body = body[1:]
    # child numbered sub-headings -> bold '### title' (strip the protocol number); keep each heading
    # on its OWN block. Body is NOT routed through _stream_to_md (it already got _reflow_wrapped above,
    # and _stream_to_md would both MERGE a heading into the following paragraph and mis-tag stray
    # measurement lines like "10 days (+-5)" as headings).
    md_lines: list = []
    for ln in body:
        s = ln.strip()
        hn = B._dq_heading_num(s)
        if bold_headings and hn and root and _child_num(hn, root) and len(s) < 100:
            ht = B._DQ_NUMPFX.sub("", s).strip()
            if ht:
                md_lines += ["", "### " + ht, ""]
                continue
        md_lines.append(ln)
    prose_md = _strip_running_furniture(re.sub(r"\n{3,}", "\n\n", "\n".join(md_lines)).strip())
    # tables + figures on the section's pages (correct captions kept by _sap_content_stream)
    try:
        pat = re.compile(r"^" + re.escape(title) + r"$", re.I)
        span = B._intro_section_pages(result, root=root, pats=[pat], strong=True,
                                      allow_sub=("." in root))
        if span:
            s_pg, e_pg, _ = span
            tstream = _section_tables(result, s_pg, min(e_pg, s_pg + max_table_pages))
            figs = [p for (k, p) in tstream if k == "figure"] if include_figures else []
            tbls = [p for (k, p) in tstream if k == "table"] if include_tables else []
            if figs:
                prose_md = _place_figures(prose_md, figs)
            if tbls:
                tmd = A._stream_to_md([("table", t) for t in tbls])
                if tmd.strip():
                    prose_md = (prose_md + "\n\n" + tmd) if prose_md.strip() else tmd
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section12_evidence")
    prose_md = prose_md.strip()
    if not prose_md or not _body_is_substantive(prose_md):
        return []
    return [EvidenceBlock("DIRECT_HEADING_MATCH", "Protocol", root, title, domain,
                          prose_md, "MIXED_BLOCK")]


def build_labs(result) -> dict:
    """CSR 12.5 Clinical Laboratory Evaluation. Finds the protocol's SAFETY-ASSESSMENT / lab section
    (the one listing the tests taken for patients), then: its LEAD content -> 12.5; ALL of its
    sub-headings (renumbered 12.5.1.x) + any lab tables/figures on its pages -> 12.5.1. Off-topic
    sub-headings (randomisation, data-collection, concomitant, consent, efficacy/PK, ...) are
    dropped per the §12.5 rules. Returns {"12.5": [EvidenceBlock], "12.5.1": [EvidenceBlock]}."""
    import csr_builder as B
    import csr_assembly as A
    out = {"12.5": [], "12.5.1": []}
    if not B._has_text_layer(result):
        return out
    hit = None
    for i, num, title in _find_matches(result, _LABS_DIRECT_PATS, claimed=set()):
        hit = (i, num, title)
        break
    if hit is None:
        return out
    i, num, title = hit
    root = num or ""
    # robust capture (does NOT truncate at an enumerated list item like "14. Known ... Pregnancy")
    win, _rt = _capture_section_full(result, i, root)
    if not root:
        _l, _r = _heading_lines(result)
        _w2, root2, _ = B._intro_capture(_l, i, _r)
        root = root2 or ""
    if len(win.strip()) <= len(title) + 20:
        return out
    win = _reflow_wrapped(B._join_orphan_bullets(win))       # join hard-wrapped continuation lines
    body = win.split("\n")
    if body:
        first = B._DQ_NUMPFX.sub("", body[0].strip()).strip()
        if first == title:
            body = body[1:]

    # split into LEAD (before the first TRUE child sub-heading) and SUBSECTIONS; drop off-topic
    # child subtrees. A subsection begins only at a real NUMBERED child of root (root.X) -- so an
    # eligibility-criteria list or a stray ALL-CAPS line inside the lead does not start 12.5.1.
    numbered_root = bool(root and root[0].isdigit())
    lead: list = []
    subs: list = []
    in_subs = False
    skip_under = None
    for ln in body:
        s = ln.strip()
        hn = B._dq_heading_num(s)
        is_child_head = bool(hn and _child_num(hn, root)) if numbered_root else (
            _looks_heading(ln) and not hn)
        if is_child_head:
            child_title = B._DQ_NUMPFX.sub("", s).strip()
            if skip_under is not None and not (hn and hn.startswith(skip_under + ".")):
                skip_under = None                       # left the skipped subtree
            if _LABS_SUB_SKIP.match(child_title):
                skip_under = hn or child_title          # drop this off-topic subtree
            in_subs = True
        if in_subs:
            if skip_under is None:
                subs.append(ln)
        else:
            lead.append(ln)

    lead_md = A._stream_to_md([("text", l) for l in lead]) if any(l.strip() for l in lead) else ""
    if lead_md.strip() and _body_is_substantive(lead_md):
        out["12.5"].append(EvidenceBlock("DIRECT_HEADING_MATCH", "Protocol", root, title,
                                         "CLINICAL_LABORATORY", lead_md, "PARAGRAPH"))

    subs_text = "\n".join(subs)
    parts = []
    if subs_text.strip():
        subs_text = (_renumber_children(subs_text, "12.5.1", root) if numbered_root
                     else _renumber_under(subs_text, "12.5.1", []))
        parts.append(A._stream_to_md([("text", l) for l in subs_text.split("\n")]))
    # lab tables/figures on the section's pages (the "tests taken for patients" tables)
    try:
        pat = re.compile(r"^" + re.escape(title) + r"$", re.I)
        span = B._intro_section_pages(result, root=root, pats=[pat], strong=True,
                                      allow_sub=("." in root))
        if span:
            s_pg, e_pg, _ = span
            tstream = _section_tables(result, s_pg, min(e_pg, s_pg + 10))
            figs = [p for (k, p) in tstream if k == "figure"]
            tbls = [p for (k, p) in tstream if k == "table" and not _is_offtopic_safety_table(p)]
            body_md = "\n\n".join(parts)
            if figs:
                body_md = _place_figures(body_md, figs)
            if tbls:
                tmd = A._stream_to_md([("table", t) for t in tbls])
                if tmd.strip():
                    body_md = (body_md + "\n\n" + tmd) if body_md.strip() else tmd
            parts = [body_md] if body_md.strip() else parts
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section12_evidence")
    subs_md = "\n\n".join(p for p in parts if p.strip())
    if subs_md.strip() and _body_is_substantive(subs_md):
        out["12.5.1"].append(EvidenceBlock("DIRECT_HEADING_MATCH", "Protocol", root,
                                           title + " (sub-assessments)", "CLINICAL_LABORATORY",
                                           subs_md, "MIXED_BLOCK"))
    return out


# ==================================================== CSR 12.6 Vital Signs / Physical Findings
# The user's rule: §12.6 repeats the entire §12.5/§12.5.1 content AND adds §12.6-specific vital-sign /
# physical-examination / ECG / other-safety-observation content (direct headings + indirect mentions)
# plus the related tables. build_vitals returns the §12.6-SPECIFIC blocks; the export also reuses the
# §12.5 blocks under §12.6.
_VITALS_DIRECT_PATS = [
    re.compile(r"^vital\s+signs?$", re.I),
    re.compile(r"^physical\s+(examination|exam|finding)s?$", re.I),
    re.compile(r"^vital\s+signs?\s+and\s+physical\s+exam", re.I),
    re.compile(r"^(12[- ]?lead\s+)?electrocardiogram", re.I),
    re.compile(r"^other\s+safety\s+(assessment|observation|measure)s?$", re.I),
]
_VITALS_SCATTER = re.compile(
    r"vital\s+signs?|blood\s+pressure|\bheart\s+rate\b|pulse\s+rate|respiratory\s+rate|"
    r"body\s+temperature|\bspo2\b|oxygen\s+satur|physical\s+exam|physical\s+finding|"
    r"electrocardiog|\becg\b|\bqtc?\b|body\s+weight|\bbmi\b|\bfalls?\b|dizziness", re.I)
_VITALS_SCATTER_EXCLUDE = re.compile(
    r"adverse\s+event|\bsae\b|\bdeaths?\b|\bfatal|efficacy\s+endpoint|primary\s+endpoint|"
    r"hazard\s+ratio|time[- ]to[- ]event|"
    # Inclusion/exclusion CRITERIA and consent language mention vitals (age/weight eligibility,
    # pregnancy testing) but are eligibility RULES, not safety FINDINGS -- they must not leak into
    # §12.6. e.g. "For adolescent participants aged ≥12 to <18 years: body weight ≥40 kg. — 9. Female
    # participants of childbearing potential … pregnancy testing" was being pulled in as a vital sign.
    r"childbearing|pregnancy\s+test|contracept|informed\s+consent|written\s+consent|"
    r"must\s+agree|participants?\s+aged|body\s+weight\s*(?:≥|>)", re.I)


def build_vitals(result) -> list:
    """§12.6-SPECIFIC content: a dedicated Vital Signs / Physical Examination / ECG / Other-Safety
    section lifted whole (DIRECT), plus vital-sign / physical / ECG / safety-observation mentions
    scattered elsewhere as bullet points (indirect). The export renders these AFTER re-using the
    entire §12.5/§12.5.1 content under §12.6 (per the user's repetition rule)."""
    import csr_builder as B
    if not B._has_text_layer(result):
        return []
    blocks: list = []
    counters: list = []
    dnum = ""
    for i, num, title in _find_matches(result, _VITALS_DIRECT_PATS, claimed=set()):
        blk = _lift_block(result, i, num, title, match_type="DIRECT_HEADING_MATCH",
                          semantic_topic="VITAL_SIGNS", base="12.6", counters=counters)
        if blk is not None:
            blocks.append(blk)
            dnum = num if (num and num[0].isdigit()) else ""
            break
    sb = _scattered_bullets(result, _VITALS_SCATTER,
                            exclude_text=(blocks[0].markdown if blocks else ""),
                            exclude_re=_VITALS_SCATTER_EXCLUDE, exclude_num=dnum)
    if sb is not None:
        blocks.append(sb)
    return blocks


# ==================================================== CSR 12.2.3 Treatment-Related AE (protocol)
# The protocol's CAUSALITY / relationship-to-treatment framework -> §12.2.3 protocol content (the
# actual treatment-related AE RESULTS still come from the TLF). A dedicated Causal Relationship /
# Causality section is lifted whole; relationship/causality mentions elsewhere are added as bullets.
_TREAT_REL_DIRECT = [
    re.compile(r"^causal\s+relationship(\s+of\s+(an?\s+)?adverse\s+events?)?$", re.I),
    re.compile(r"^(causality|relatedness)(\s+assessment)?$", re.I),
    re.compile(r"^relationship\s+to\s+(the\s+)?(study\s+)?(treatment|drug|product|intervention)$", re.I),
    re.compile(r"^assessment\s+of\s+(causality|(the\s+)?relationship)", re.I),
    re.compile(r"^(treatment|drug)[- ]related\s+adverse\s+events?$", re.I),
]
_TREAT_REL_SCATTER = re.compile(
    r"treatment[- ]related|drug[- ]related|\bcausal(ity)?\b|relatedness|"
    r"relationship\s+to\s+(the\s+)?(study\s+)?(treatment|drug|product|intervention)|"
    r"(possibly|probably|definitely|not|un)\s*-?\s*related|attributable\s+to", re.I)
_TREAT_REL_EXCLUDE = re.compile(r"\bdeaths?\b|\bfatal|mortalit|time[- ]to[- ]event|hazard\s+ratio", re.I)


def build_treatment_related(result) -> list:
    """CSR §12.2.3 PROTOCOL content: the causality / relationship-to-study-treatment framework — a
    dedicated Causal Relationship / Causality section lifted whole (DIRECT), plus relationship /
    causality mentions scattered elsewhere as bullets. The actual treatment-related AE counts come
    from the TLF (ae_tlf_routing 'treatment_related')."""
    import csr_builder as B
    if not B._has_text_layer(result):
        return []
    blocks: list = []
    counters: list = []
    dnum = ""
    for i, num, title in _find_matches(result, _TREAT_REL_DIRECT, claimed=set()):
        blk = _lift_block(result, i, num, title, match_type="DIRECT_HEADING_MATCH",
                          semantic_topic="TREATMENT_RELATED_AE", base="12.2.3", counters=counters)
        if blk is not None:
            blocks.append(blk)
            dnum = num if (num and num[0].isdigit()) else ""
            break
    sb = _scattered_bullets(result, _TREAT_REL_SCATTER,
                            exclude_text=(blocks[0].markdown if blocks else ""),
                            exclude_re=_TREAT_REL_EXCLUDE, exclude_num=dnum)
    if sb is not None:
        blocks.append(sb)
    return blocks


# ==================================================== CSR 12.7 Safety Conclusions
_S12_DOMAIN = {"12.1": "extent of exposure (Section 12.1)",
               "12.2.1": "adverse events (Section 12.2)", "12.2.2": "adverse events (Section 12.2)",
               "12.2.3": "adverse events (Section 12.2)", "12.2.4": "adverse events (Section 12.2)",
               "12.3": "serious and other significant adverse events (Section 12.3)",
               "12.4": "deaths (Section 12.4)"}


def safety_conclusions_draft(study_ctx=None, s12_result: dict | None = None) -> str:
    """§12.7 register prose — evidence-gated, no build/meta narrative (csr_section_integrity)."""
    try:
        import csr_section_integrity as _si
        return _si.repair_safety_conclusions(study_ctx, s12_result)
    except Exception:
        return (
            "Overall safety conclusions [not available — to be written from validated results "
            "of Sections 12.1–12.6]."
        )
