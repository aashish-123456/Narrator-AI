"""Deterministic CSR section repairs at build/export time (study-agnostic).

Applies structural fixes from CSR_SECTION_REPAIR_PROMPT.md without a separate LLM pass:
scrub shredded SoA/table OCR, meta/build narrative, foreign-document lifts, §5.1/§5.2
deduplication, §7 export de-duplication, §8 objectives formatting, §9.6 prose, gated SAP
inserts, and §12.7 register prose.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from csr_exc import swallow

# --- shared scrub patterns (no study-specific terms) ---
_RE_SHREDDED = re.compile(
    r"Informed Consent\s+[Xx]\s*\|"
    r"|Reconsent\s+[xX]\s*\|"
    r"|Genetic sample\s+Informed Consent"
    r"|^\s*\|?\s*V\d+\s*\|"
    r"|^\s*\|\s*Screening\s*\|"
    r"|^\s*\|\s*X\s*\|\s*\|",
    re.I,
)
_RE_PIPE_SOUP = re.compile(r"^\s*\|\s*[Xx]?\s*\|\s*\|\s*\|")
_RE_TRUNC = re.compile(r"\.\*\*?\s*$|Globa\.\*\*")
_RE_INTERNAL_ID = re.compile(r"\btlf_\d+[_\w]*\b", re.I)
_RE_META = re.compile(
    r"^(?:This subsection evaluates|Status:\s*(?:REVIEW_REQUIRED|NO_VALID_SOURCE)|"
    r"\[Draft safety-conclusions framing|\[Safety conclusions — REVIEW REQUIRED)",
    re.I,
)
_RE_TEMPLATE_GUIDANCE = re.compile(
    r"How if any dropouts were handled|why they dropped out", re.I
)
_RE_DEVICE_BLOCK = re.compile(
    r"\b(?:medical device deficienc|ADE\b|SADE\b|device deficiency)\b", re.I
)
_RE_OBJ_SOUP = re.compile(
    r"^Objective\s+Endpoint\s+Primary|^Primary\s*•\s*Objective\s*Endpoint", re.I
)
_RE_DUP_INTRO = re.compile(r"^INTRODUCTION\s*$", re.I)
_RE_RAW_BG = re.compile(r"^(Background|Study Rationale)\s*$", re.I)

_RE_52_STANDARDS = re.compile(
    r"\b(Declaration of Helsinki|ICH|GCP|Good Clinical Practice|ethical principles|CIOMS)\b",
    re.I,
)
_RE_52_EXCLUDE = re.compile(
    r"\b(submitted to an IRB|submitted to an IEC|IEC/IRB approval before|"
    r"protocol amendments will require|annual status|investigator.*responsible|"
    r"safety notifications to the)\b",
    re.I,
)

_NOT_AVAILABLE_TLF = "[not available — pending matched TLF outputs]"


@dataclass
class StudyAnchor:
    study_ctx: Any = None
    sap_trusted: bool = True
    tlf_trusted: bool = True


def anchor_from_page(page, *, pkg_assessment=None, sap_doc=None) -> StudyAnchor:
    ctx = getattr(page, "study_context", None) if page is not None else None
    sap_trusted, tlf_trusted = True, True
    # Explicit override: populate the CSR with EVERY supplied document regardless of study match.
    # Turns off the cross-study integrity scrub (foreign SAP kept in §9.7.1, foreign TLF kept in
    # §14/§12, no paragraph gating). Off by default; the user sets it to force a mixed package in.
    import os as _os
    if _os.environ.get("CSR_ALLOW_FOREIGN_POPULATION", "0").strip().lower() in ("1", "true", "yes", "on"):
        # study_ctx=None also disables scrub_text's paragraph gating, so no foreign paragraph is dropped.
        return StudyAnchor(study_ctx=None, sap_trusted=True, tlf_trusted=True)
    if pkg_assessment is not None:
        st = getattr(pkg_assessment, "package_status", "") or ""
        if st not in ("VALID", ""):
            sap_trusted = False
            tlf_trusted = False
        for fp in getattr(pkg_assessment, "documents", []) or []:
            role = (getattr(fp, "source_type", "") or "").upper()
            status = getattr(fp, "identity_status", "") or ""
            if role == "SAP" and status == "FOREIGN":
                sap_trusted = False
            if role == "TLF" and status == "FOREIGN":
                tlf_trusted = False
    elif sap_doc is not None and ctx is not None:
        try:
            import study_gate as sg
            text = getattr(sap_doc, "pdf_bytes", b"")[:8000].decode("utf-8", "ignore")
            if not sg.accepted(text, ctx):
                sap_trusted = False
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section_integrity")
    return StudyAnchor(study_ctx=ctx, sap_trusted=sap_trusted, tlf_trusted=tlf_trusted)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.;!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def _norm_sent(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def scrub_text(text: str, anchor: StudyAnchor | None = None, *, gate_paragraphs: bool = True) -> str:
    if not text:
        return ""
    lines: list[str] = []
    for raw in text.splitlines():
        ln = raw.rstrip()
        s = ln.strip()
        if not s:
            lines.append("")
            continue
        if _RE_SHREDDED.search(ln) or _RE_PIPE_SOUP.match(ln):
            continue
        if _RE_TRUNC.search(s) or _RE_INTERNAL_ID.search(s):
            continue
        if _RE_META.match(s) or _RE_TEMPLATE_GUIDANCE.search(s):
            continue
        if _RE_OBJ_SOUP.match(s):
            continue
        lines.append(ln)
    out = "\n".join(lines)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    if gate_paragraphs and anchor and anchor.study_ctx is not None:
        try:
            import study_gate as sg
            paras: list[str] = []
            for para in re.split(r"\n\s*\n", out):
                p = para.strip()
                if p and sg.accepted(p, anchor.study_ctx):
                    paras.append(p)
            if paras:
                out = "\n\n".join(paras)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section_integrity")
    return out


def dedupe_sec5_bodies(body51: str, body52: str) -> tuple[str, str]:
    b51 = scrub_text(body51 or "")
    b52 = scrub_text(body52 or "")
    seen = {_norm_sent(x) for x in _sentences(b51)}
    kept52: list[str] = []
    for para in re.split(r"\n\s*\n", b52):
        p = para.strip()
        if not p:
            continue
        sents = _sentences(p)
        new_sents: list[str] = []
        for s in sents:
            if _RE_52_EXCLUDE.search(s):
                continue
            if _norm_sent(s) in seen:
                continue
            if _RE_52_STANDARDS.search(s) or len(new_sents) < 4:
                new_sents.append(s)
                seen.add(_norm_sent(s))
        if new_sents:
            kept52.append(" ".join(new_sents))
    out52 = "\n\n".join(kept52[:2]).strip()
    if not out52 and b52:
        for para in re.split(r"\n\s*\n", b52):
            if _RE_52_STANDARDS.search(para):
                out52 = para.strip()
                break
    return b51, out52


def repair_sec5_subs(subs: list[dict] | None) -> list[dict]:
    if not subs:
        return subs or []
    out: list[dict] = []
    for node in subs:
        n = dict(node)
        n["body"] = scrub_text(n.get("body") or "")
        n["children"] = repair_sec5_subs(n.get("children") or [])
        out.append(n)
    if len(out) >= 2:
        t0 = (out[0].get("title") or "").lower()
        t1 = (out[1].get("title") or "").lower()
        if "ethics committee" in t0 or "independent" in t0:
            if "ethical conduct" in t1:
                raw52 = out[1].get("body", "")
                b51, b52 = dedupe_sec5_bodies(out[0].get("body", ""), raw52)
                out[0]["body"] = b51
                if b52.strip():
                    out[1]["body"] = b52
                elif raw52.strip():
                    # Dedupe removed overlap only — keep standards sentences from the source.
                    std = [
                        p.strip()
                        for p in re.split(r"\n\s*\n", raw52)
                        if _RE_52_STANDARDS.search(p) and not _RE_52_EXCLUDE.search(p)
                    ]
                    out[1]["body"] = "\n\n".join(std[:2]).strip() or scrub_text(raw52)
    _PLANNED_CONSENT = re.compile(r"(?i)\b(will be|shall be|is planned to|are planned to|prior to)\b")
    _PLANNED_BANNER = (
        "[PLANNED — protocol requirement; ethics approval dates and signed consent forms must be "
        "confirmed from study records.]\n\n"
    )
    for node in out:
        title = (node.get("title") or "").lower()
        if "consent" in title or "patient information" in title:
            body = scrub_text(node.get("body") or "")
            if body and _PLANNED_CONSENT.search(body) and not body.startswith("[PLANNED"):
                body = _PLANNED_BANNER + body
            node["body"] = body
    return out


# --- §7 / §7.1 / §7.2 mixed-introduction classification (study-agnostic) ---
_NUMPFX = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+")
_INTRO_TOP = re.compile(
    r"^(background\s+and\s+introduction|introduction\s+and\s+background|background\s+information|"
    r"background(\s+and\s+rationale)?|introduction)$",
    re.I,
)
_TAREA_HEAD = re.compile(
    r"^(overview of disease|overview of (the )?(disease|condition|indication)|disease\s+"
    r"(background|overview|pathogenesis)|background(\s+information)?|summary|epidemiology"
    r"|medical\s+background|clinical\s+background|unmet\s+(medical\s+)?need|current\s+treatment|"
    r"therapeutic\s+area)", re.I,
)
_RATIONALE_HEAD = re.compile(
    r"^(study\s+rationale|rationale(\s+(for|of)\s+(the\s+)?stud\w+)?|purpose(\s+of\s+the\s+study)?"
    r"|study\s+(justification|purpose)|introduction\s+to\s+investigational|scientific\s+rationale"
    r"|justification|hypothes[ie]s|investigational\s+(product|medicine))", re.I,
)
# In-prose boundary (no sub-heading): the first sentence about THIS study / the investigational
# product / the rationale / benefit-risk marks the start of §7.2. Everything before stays §7.1.
_RATIONALE_CUE = re.compile(
    r"\b(this\s+(?:present\s+|current\s+)?(?:study|trial|investigation|clinical\s+investigation)|"
    r"the\s+(?:present|current)\s+(?:study|trial)|in\s+this\s+(?:study|trial)|"
    r"investigational\s+(?:product|device|medicinal\s+product|medicine|agent)|"
    r"was\s+(?:designed|conducted|performed|undertaken)\s+to|"
    r"we\s+(?:conducted|performed|designed|hypothes|sought|aimed|evaluated)|"
    r"rationale\s+for|benefit[-\s]?risk|risk[-\s]?benefit|"
    r"the\s+(?:aim|purpose|objective)\s+of\s+(?:this|the)\s+(?:study|trial|investigation)|"
    # the intervention / prior-evidence boundary: once the text turns from the DISEASE to the
    # INTERVENTION (its mechanism, prior clinical experience, or indication) it is §7.2 rationale.
    r"as\s+opposed\s+to|conventional\b|theoretical\s+potential|might\s+have|may\s+(?:have|offer|reduce|improve)|"
    r"potential\s+(?:to|benefit|advantage|of)|"
    r"has\s+been\s+(?:used|shown|demonstrated|successful|reported|associated)|"
    r"(?:was|were)\s+successfully\s+used|in\s+the\s+\w+\s+(?:study|trial|registry)|"
    r"prior\s+(?:stud\w+|experience|data|evidence|clinical)|previous\s+stud\w+|"
    r"(?:is|are|was|were)\s+indicated\s+for|intended\s+(?:use|purpose))", re.I,
)

_TAREA_SCORE = re.compile(
    r"\b(epidemiolog|prevalence|incidence|mortality|morbidity|burden of disease|pathophysiolog|"
    r"progressive|is a chronic|is characterized|leading cause|standard of care|guidelines|"
    r"current (?:treatment|therapy|management)|treatment (?:landscape|options)|unmet (?:medical )?need|"
    r"disease (?:severity|progression)|natural history|signs and symptoms|"
    r"patients (?:with|who have) (?!been (?:enrolled|randomized)))\b",
    re.I,
)
_RATIONALE_SCORE = re.compile(
    r"\b(this study|the present study|current study|study (?:is designed|was designed)|"
    r"rationale for|rationale of|justification for|scientific basis|"
    r"investigational (?:product|medicinal|drug|compound)|mechanism of action|"
    r"monoclonal|receptor antagonist|inhibits|prior (?:study|studies|trial|data|phase)|"
    r"previous (?:study|trial|data|phase)|clinical development (?:program|of)|"
    r"therefore,? (?:this|the)|accordingly,? (?:this|the)|"
    r"build(?:s)? on|extend(?:s)? (?:the|prior)|evaluate (?:the )?(?:efficacy|safety|effect)|"
    r"randomi[sz]ed|placebo[- ]controlled|knowledge gap|refined population)\b",
    re.I,
)
_OBJECTIVE_SCORE = re.compile(
    r"\b(primary objective|secondary objective|co-primary|primary endpoint|secondary endpoint|"
    r"the objective of this study is|endpoints?(?:\s+are|\s+include))\b",
    re.I,
)
_PRODUCT_SCORE = re.compile(
    r"\b(placebo|double-blind|subcutaneous|intravenous|dose of|mg(?:/| per|\s))\b",
    re.I,
)


def _heading_title(line: str) -> str:
    return _NUMPFX.sub("", line.strip()).strip()


def _is_subheading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 85:
        return False
    return bool(re.match(r"^\d+(?:\.\d+)*\.?\s+\S", s)) or (s.isupper() and len(s) > 3)


def _score_text(text: str) -> tuple[int, int, int]:
    """(therapeutic_area, rationale, objective) keyword scores."""
    t = text or ""
    return (
        len(_TAREA_SCORE.findall(t)),
        len(_RATIONALE_SCORE.findall(t)),
        len(_OBJECTIVE_SCORE.findall(t)),
    )


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.;!?])\s+(?=[A-Z(0-9])", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def _classify_sentence(sent: str, mode: str | None) -> str:
    """Return bucket: tarea | rationale | intro | drop."""
    if _OBJECTIVE_SCORE.search(sent):
        return "drop"
    st, sr, _ = _score_text(sent)
    sr += len(_PRODUCT_SCORE.findall(sent))
    if mode == "tarea":
        return "tarea"
    if mode == "rationale":
        return "rationale"
    if st > sr and st > 0:
        return "tarea"
    if sr > st and sr > 0:
        return "rationale"
    if st == sr == 0:
        return "intro"
    return "tarea" if st >= sr else "rationale"


def split_mixed_introduction(intro_text: str) -> tuple[str, str, str]:
    """Split mixed Introduction/Background into (§7 intro-only, §7.1 therapeutic area, §7.2 rationale).

    Uses sub-headings when present; otherwise scores paragraphs and sentences. Objective/endpoint
    statements are omitted (they belong in §8)."""
    tarea: list[str] = []
    rationale: list[str] = []
    intro: list[str] = []
    mode: str | None = None          # set by an explicit sub-heading (authoritative)
    flow: str = "tarea"              # CONTIGUOUS default home (G14): disease/background -> §7.1,
    #                                  flips to rationale (§7.2) at the first IP/rationale cue and
    #                                  stays there, so no background text is lost to the §7 lead.
    skipped_top = False
    para: list[str] = []

    def flush_para():
        nonlocal para, mode, flow
        if not para:
            return
        block = " ".join(x.strip() for x in para if x.strip())
        para = []
        if not block:
            return
        st, sr, obj = _score_text(block)
        if obj and st == sr == 0:
            return
        if mode in ("tarea", "rationale"):
            (tarea if mode == "tarea" else rationale).append(block)
            return
        # no sub-heading: contiguous split at SENTENCE granularity. Sentences stay in §7.1
        # (therapeutic area / disease) until the first that signals the intervention / rationale /
        # prior-evidence / benefit-risk; from there on every sentence is §7.2 (sticky).
        for sent in _sentences(block):
            st_s, sr_s, obj_s = _score_text(sent)
            if obj_s and st_s == sr_s == 0:      # an objective/endpoint sentence belongs in §8
                continue
            if flow == "tarea" and (_RATIONALE_CUE.search(sent) or sr_s > st_s):
                flow = "rationale"
            (tarea if flow == "tarea" else rationale).append(sent)

    for raw in (intro_text or "").splitlines():
        s = raw.strip()
        if not s:
            flush_para()
            continue
        title = _heading_title(s)
        if not skipped_top and _INTRO_TOP.match(title):
            skipped_top = True
            continue
        if _RE_DUP_INTRO.match(s) or _RE_RAW_BG.match(s):
            continue
        if _is_subheading(s):
            flush_para()
            if _RATIONALE_HEAD.match(title):
                mode = "rationale"
            elif _TAREA_HEAD.match(title):
                mode = "tarea"
            continue
        para.append(s)
    flush_para()

    def join(parts: list[str]) -> str:
        if not parts:
            return ""
        out: list[str] = []
        for p in parts:
            p = p.strip()
            if not p:
                continue
            if out and out[-1].endswith((",", ";")):
                out[-1] = out[-1].rstrip(",;") + " " + p
            else:
                out.append(p)
        text = "\n\n".join(out)
        return scrub_text(text, gate_paragraphs=False)

    ta = join(tarea)
    rat = join(rationale)
    intro_t = join(intro)
    # Drop sentences duplicated across §7.1 and §7.2 (keep first home).
    if ta and rat:
        seen = {_norm_sent(x) for x in _sentences(ta)}
        rat_s = [s for s in _sentences(rat) if _norm_sent(s) not in seen]
        rat = join(rat_s)
    return intro_t, ta, rat


def _compose_71(existing: str, classified_ta: str) -> str:
    bullets = [ln for ln in (existing or "").splitlines() if ln.strip().startswith("- ")]
    body = (classified_ta or "").strip()
    if not existing or not bullets:
        return body or scrub_text(existing or "", gate_paragraphs=False)
    if body and body not in existing:
        return "\n".join(bullets + [""] + [body]).strip()
    return scrub_text(existing, gate_paragraphs=False)


def _compose_72(existing: str, classified_rat: str) -> str:
    body = (classified_rat or "").strip()
    if not (existing or "").strip():
        return body
    if not body:
        return scrub_text(existing, gate_paragraphs=False)
    _, sr, _ = _score_text(existing)
    _, sr2, _ = _score_text(body)
    if sr2 >= sr:
        return body
    extra = [s for s in _sentences(body) if _classify_sentence(s, None) == "rationale"]
    if extra:
        return body + "\n\n" + scrub_text(existing, gate_paragraphs=False)
    return scrub_text(existing, gate_paragraphs=False)


def purify_introduction_fields(page, raw_intro: str) -> None:
    """Assign §7 / §7.1 / §7.2 from mixed protocol Introduction text."""
    if page is None or not (raw_intro or "").strip():
        return
    from csr_builder import CSRValue, SRC_PROTOCOL, _strip_heading_numbers

    intro_only, ta, rat = split_mixed_introduction(raw_intro)
    ta = _strip_heading_numbers(ta)
    rat = _strip_heading_numbers(rat)
    intro_only = _strip_heading_numbers(intro_only)

    cur_ta = getattr(page, "therapeutic_area", None)
    cur_rat = getattr(page, "rationale", None)
    if ta.strip():
        merged = _compose_71(cur_ta.value if cur_ta and cur_ta.filled else "", ta)
        page.therapeutic_area = CSRValue(
            merged, cur_ta.source if cur_ta else SRC_PROTOCOL,
            (cur_ta.note if cur_ta else "") or "Therapeutic-area content classified from Introduction",
        )
    elif cur_ta is None or not cur_ta.filled:
        page.therapeutic_area = CSRValue("", SRC_PROTOCOL, "No therapeutic-area content identified")

    if rat.strip():
        merged = _compose_72(cur_rat.value if cur_rat and cur_rat.filled else "", rat)
        page.rationale = CSRValue(
            merged, cur_rat.source if cur_rat else SRC_PROTOCOL,
            (cur_rat.note if cur_rat else "") or "Study rationale classified from Introduction",
        )
    elif cur_rat is None or not cur_rat.filled:
        page.rationale = CSRValue("", SRC_PROTOCOL, "No study-rationale content identified")

    page.introduction = CSRValue(
        intro_only,
        page.introduction.source if getattr(page, "introduction", None) else SRC_PROTOCOL,
        "Introduction framing only; disease and rationale text is under §7.1 and §7.2",
    )


def repair_intro_value(text: str) -> str:
    lines: list[str] = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if _RE_DUP_INTRO.match(s) or _RE_RAW_BG.match(s):
            continue
        lines.append(raw.rstrip())
    return scrub_text("\n".join(lines))


def repair_csr_value(value, anchor: StudyAnchor | None = None, *, gate_paragraphs: bool = True):
    if value is None:
        return value
    try:
        from csr_builder import CSRValue
    except Exception:
        CSRValue = None  # type: ignore
    v = getattr(value, "value", "") or ""
    cleaned = scrub_text(v, anchor, gate_paragraphs=gate_paragraphs)
    if CSRValue is not None and hasattr(value, "source"):
        note = getattr(value, "note", "")
        return CSRValue(cleaned, value.source, note)
    return cleaned


def repair_data_quality(text: str) -> str:
    text = scrub_text(text or "")
    if not text:
        return ""
    lines: list[str] = []
    for ln in text.splitlines():
        s = ln.strip()
        if re.match(r"^9\.6\.1(?:\.\d+)*\s+\S", s):
            continue
        if re.match(r"^9\.6\.1\s*$", s):
            continue
        lines.append(ln.rstrip())
    bullets: list[str] = []
    paras: list[str] = []

    def flush_bullets():
        nonlocal bullets
        if bullets:
            paras.append(" ".join(bullets))
            bullets = []

    for ln in lines:
        s = ln.strip()
        if not s:
            flush_bullets()
            continue
        if re.match(r"^[•●▪\-\*]\s", s) or s.startswith("•"):
            bullets.append(re.sub(r"^[•●▪\-\*]\s*", "", s))
        else:
            flush_bullets()
            paras.append(s)
    flush_bullets()
    return "\n\n".join(paras).strip()


def _parse_objectives_table(md: str) -> str | None:
    """Convert a simple or multi-tier Objective|Endpoint markdown table to labeled lists."""
    rows: list[list[str]] = []
    for ln in md.splitlines():
        if "|" not in ln or re.match(r"^\s*\|?\s*[-:]+\s*\|", ln):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 2:
            rows.append(cells)
    if len(rows) < 2:
        return None
    header = [c.lower() for c in rows[0]]
    if not any("objective" in c for c in header):
        return None
    obj_i = next((i for i, c in enumerate(header) if "objective" in c), 0)
    end_i = next((i for i, c in enumerate(header) if "endpoint" in c), 1)

    def _clean_cell(s: str) -> str:
        s = re.sub(r"^[•●▪\-\*]\s*", "", s.strip())
        s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
        return re.sub(r"\s+", " ", s).strip()

    def _split_endpoints(text: str) -> list[str]:
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
        parts = re.split(r"(?:\n|\s*•\s*|\s+(?=\d+[\.)]\s+))", text)
        cleaned = []
        for p in parts:
            c = _clean_cell(p)
            if c and not re.match(r"^(?:primary|secondary|exploratory|endpoints?)\s*$", c, re.I):
                cleaned.append(c)
        return cleaned

    tier = "primary"
    prim_objs: list[str] = []
    prim_ends: list[str] = []
    sec_objs: list[str] = []
    sec_ends: list[str] = []
    expl_objs: list[str] = []
    expl_ends: list[str] = []

    seen_objs = set()
    seen_ends = set()

    for row in rows[1:]:
        if obj_i >= len(row):
            continue
        obj = row[obj_i].strip()
        end = row[end_i].strip() if end_i < len(row) else ""
        if not obj and not end:
            continue
        low_obj = obj.lower()

        # Check for bare tier header indicators in the objective column
        if re.match(r"^\s*primary(?:\s*objectives?)?\s*:?\s*$", obj, re.I):
            tier = "primary"
            continue
        elif re.match(r"^\s*secondary(?:\s*\([^)]*\))?(?:\s*[\u2013\-][^\n]*)?(?:\s*objectives?)?\s*:?\s*$", obj, re.I):
            tier = "secondary"
            continue
        elif re.match(r"^\s*exploratory(?:\s*objectives?)?\s*:?\s*$", obj, re.I):
            tier = "exploratory"
            continue

        row_tier = tier
        if re.match(r"^(?:Objective\s+)?primary\b", low_obj):
            row_tier = "primary"
        elif re.match(r"^(?:Objective\s+)?secondary\b", low_obj):
            row_tier = "secondary"
        elif re.match(r"^(?:Objective\s+)?exploratory\b", low_obj):
            row_tier = "exploratory"

        if obj:
            clean_o = re.sub(r"^(?:Objective\s+)?(?:primary|secondary|exploratory)?\s*objectives?\s*:?\s*", "", obj, flags=re.I)
            clean_o = _clean_cell(clean_o)
            norm_o = re.sub(r"\W+", " ", clean_o.lower()).strip()
            if clean_o and norm_o not in seen_objs and not re.match(r"^(?:primary|secondary|exploratory|objectives?)\s*$", clean_o, re.I):
                seen_objs.add(norm_o)
                if row_tier == "primary":
                    prim_objs.append(clean_o)
                elif row_tier == "secondary":
                    sec_objs.append(clean_o)
                else:
                    expl_objs.append(clean_o)

        if end:
            for it in _split_endpoints(end):
                clean_e = re.sub(r"^(?:primary|secondary|exploratory)?\s*endpoints?\s*:?\s*", "", it, flags=re.I)
                clean_e = _clean_cell(clean_e)
                norm_e = re.sub(r"\W+", " ", clean_e.lower()).strip()
                if clean_e and norm_e not in seen_ends and not re.match(r"^(?:primary|secondary|exploratory|endpoints?)\s*$", clean_e, re.I):
                    seen_ends.add(norm_e)
                    if row_tier == "primary":
                        prim_ends.append(clean_e)
                    elif row_tier == "secondary":
                        sec_ends.append(clean_e)
                    else:
                        expl_ends.append(clean_e)

    blocks: list[str] = []
    if prim_objs:
        blocks.append("Primary Objective:")
        for po in prim_objs:
            blocks.append(po)
    if prim_ends:
        blocks.append("")
        blocks.append("Primary Endpoint:")
        for pe in prim_ends:
            blocks.append(f"- {pe}" if not pe.startswith("-") else pe)
    if sec_objs:
        blocks.append("")
        blocks.append("Secondary Objectives:")
        for i, so in enumerate(sec_objs, 1):
            if re.match(r"^\d+[\.)]\s*", so):
                blocks.append(so)
            else:
                blocks.append(f"{i}. {so}")
    if sec_ends:
        blocks.append("")
        blocks.append("Secondary Endpoints:")
        for i, se in enumerate(sec_ends, 1):
            if re.match(r"^\d+[\.)]\s*", se) or se.startswith("-"):
                blocks.append(se)
            else:
                blocks.append(f"{i}. {se}")
    if expl_objs:
        blocks.append("")
        blocks.append("Exploratory Objectives:")
        for i, eo in enumerate(expl_objs, 1):
            blocks.append(f"{i}. {eo}")
    if expl_ends:
        blocks.append("")
        blocks.append("Exploratory Endpoints:")
        for i, ee in enumerate(expl_ends, 1):
            blocks.append(f"{i}. {ee}")

    return "\n".join(blocks).strip() if blocks else None


def _strip_latex_artifacts(text: str) -> str:
    """Remove PDF/OCR LaTeX fragments so §8 objectives render as plain CSR prose."""
    if not text:
        return ""
    s = text
    s = re.sub(r"\\\((.+?)\\\)", r"\1", s)
    s = re.sub(r"\\\[(.+?)\\\]", r"\1", s, flags=re.S)
    s = re.sub(r"\\(?:textbf|textit|emph|mathrm)\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\$\$([^$]+)\$\$", r"\1", s)
    s = re.sub(r"\$([^$]+)\$", r"\1", s)
    s = re.sub(r"\\[a-zA-Z]+\b", " ", s)
    return re.sub(r"[ \t]{2,}", " ", s)


def repair_objectives_md(md: str, anchor: StudyAnchor | None = None) -> str:
    converted = _parse_objectives_table(md or "")
    if converted:
        base = _strip_latex_artifacts(scrub_text(converted, anchor))
        try:
            import csr_hierarchical_mapper as _hm
            return _hm.structure_objectives_markdown(base)
        except Exception:
            return base
    md = _strip_latex_artifacts(scrub_text(md or "", anchor))
    converted = _parse_objectives_table(md)
    if converted:
        base = _strip_latex_artifacts(converted)
        try:
            import csr_hierarchical_mapper as _hm
            return _hm.structure_objectives_markdown(base)
        except Exception:
            return base
    lines: list[str] = []
    for ln in md.splitlines():
        s = ln.strip()
        if _RE_OBJ_SOUP.match(s):
            continue
        if re.match(r"^\|?\s*Objective\s*\|\s*Endpoint", s, re.I):
            continue
        s_clean = re.sub(r"(?i)\bObjective\s+Primary\s+Objective:?\s*", "Primary Objective: ", ln)
        s_clean = re.sub(r"(?i)\bPrimary\s+Objective\s+Objective:?\s*", "Primary Objective: ", s_clean)
        s_clean = re.sub(r"(?i)\bObjective\s+Secondary\s+Objectives?:?\s*", "Secondary Objectives: ", s_clean)
        lines.append(s_clean)
    return _strip_latex_artifacts("\n".join(lines).strip())


def extract_protocol_statistical(result) -> tuple[str, str]:
    """(§9.7.1 methods prose, §9.7.2 sample size prose) from protocol text layer."""
    try:
        import csr_builder as B
        if not B._has_text_layer(result):
            return "", ""
        running = B._running_lines(result) | B._repeated_lines(result)
        win, _, _ = B._section_window(
            result,
            [re.compile(r"^statistical\s+(?:considerations|methods|analysis)", re.I)],
            strong=False,
            allow_sub=True,
        )
        if not win.strip():
            import fitz
            doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
            chunks: list[str] = []
            for pg in doc:
                chunks.append(pg.get_text("text"))
            doc.close()
            text = "\n".join(chunks)
            m = re.search(
                r"9\.?\s*STATISTICAL\s+CONSIDERATIONS\b(.*?)(?=\n\s*10\.?\s+\S|\Z)",
                text,
                re.I | re.S,
            )
            win = m.group(1).strip() if m else ""
        else:
            win = B._clean_block(win, running)
        if not win:
            return "", ""
        win = scrub_text(win)
        ss = ""
        m = re.search(
            r"(sample\s+size|power\s+calculation|number\s+of\s+(?:patients|subjects|participants))"
            r".*?(?=\n\s*\d+(?:\.\d+)*\.?\s+[A-Z]|\Z)",
            win,
            re.I | re.S,
        )
        if m:
            ss = re.sub(r"\s+", " ", m.group(0)).strip()[:3500]
        methods = win
        if ss and ss in methods:
            methods = methods.replace(ss, "").strip()
        return methods[:12000], ss[:4000]
    except Exception:
        return "", ""


def protocol_statistical_csr_item(result, section: str, title: str, body: str):
    if not (body or "").strip():
        return None
    try:
        from csr_assembly import CSRItem
    except Exception:
        return None
    md = scrub_text(body)
    return CSRItem(
        f"proto_stat_{section.replace('.', '_')}",
        "protocol",
        section,
        title,
        title,
        md,
    )


def filter_sap_items(items, anchor: StudyAnchor | None):
    if not items:
        return []
    if anchor and anchor.sap_trusted:
        out = []
        for it in items:
            md = scrub_text(getattr(it, "markdown", "") or "", anchor)
            if md:
                it.markdown = md  # type: ignore[attr-defined]
                out.append(it)
        return out
    return []


def repair_safety_conclusions(study_ctx=None, s12_result: dict | None = None) -> str:
    ip = "study intervention"
    try:
        v = getattr(getattr(study_ctx, "investigational_product", None), "value", "")
        if v:
            ip = v
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section_integrity")
    subs = (s12_result or {}).get("subsections", {}) or {}
    have = any(
        (subs.get(k) or {}).get("status") == "EXTRACTED" and (subs.get(k) or {}).get("results")
        for k in ("12.1", "12.2.2", "12.3", "12.4")
    )
    overview = (
        f"The safety of {ip} was evaluated across the domains presented in Sections 12.1–12.6: "
        "extent of exposure (Section 12.1); adverse events (Section 12.2), including their "
        "incidence and relationship to treatment; serious and other significant adverse events "
        "(Section 12.3); deaths (Section 12.4); clinical laboratory evaluation (Section 12.5); and "
        "vital signs, physical findings and other observations related to safety (Section 12.6). "
        "Adverse events were collected, graded for intensity and assessed for causality to the "
        "investigational product and/or study procedure in accordance with the protocol's safety "
        "framework."
    )
    if not have:
        # Do NOT embed a bracketed "[not available …]" placeholder here: a downstream scrub strips
        # "[…]" spans, which previously left a dangling "… these outputs were , so …". State it inline.
        tail = (
            "Quantitative safety results are derived from the validated tables, listings and "
            "figures; based on the source documents provided for this report these validated "
            "outputs are pending, so the overall safety conclusion is to be finalised from the "
            "complete validated results of Sections 12.1–12.6."
        )
        return f"{overview}\n\n{tail}"
    tail = (
        "Validated results for the available safety domains are summarised in Sections 12.1–12.6. "
        "The overall safety conclusion is to be finalised by the sponsor's medical reviewer on the "
        "basis of these results."
    )
    return f"{overview}\n\n{tail}"


def repair_section12_narrative(text: str) -> str:
    text = scrub_text(text or "")
    if not text:
        return ""
    out: list[str] = []
    skip = False
    for ln in text.splitlines():
        if _RE_DEVICE_BLOCK.search(ln):
            skip = True
            continue
        if skip and re.match(r"^\s*\d+(?:\.\d+)*", ln.strip()):
            skip = False
        if skip:
            continue
        out.append(ln)
    return "\n".join(out).strip()


def apply_page_integrity(page, result=None, anchor: StudyAnchor | None = None,
                         raw_intro: str | None = None) -> None:
    if page is None:
        return
    # Run the per-page integrity repairs ONCE per page. This is invoked both at BUILD
    # (csr_builder.build_csr_title_page) and again at EXPORT (normalize_export_payload). Re-running
    # the SAME repairs on §3 inclusion/exclusion, §7 therapeutic-area/rationale/introduction and §9.6
    # data-quality double-corrects them and has been seen to WIPE the §7 lead (the special-case
    # _already_full guard below was the symptom-level patch for exactly that). One idempotency marker
    # collapses the two passes into one: whichever call reaches the page first does the repairs, any
    # later call is a no-op -- so each section is corrected exactly once regardless of build/export
    # path. Set CSR_FORCE_PAGE_INTEGRITY=1 to force a re-run (debugging only).
    import os as _os
    if getattr(page, "_integrity_applied", False) and not _os.environ.get("CSR_FORCE_PAGE_INTEGRITY"):
        return
    if anchor is None:
        anchor = anchor_from_page(page)
    if (raw_intro or "").strip():
        try:
            # build_csr_title_page already classifies §7.1/§7.2 and may set a full §7 lead — do not
            # re-purify and wipe the lead on the second integrity pass (export + end-of-build).
            _intro_v = (getattr(getattr(page, "introduction", None), "value", "") or "").strip()
            _already_full = len(_intro_v) > 600
            if not _already_full:
                purify_introduction_fields(page, raw_intro)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section_integrity")
    page.inclusion = repair_csr_value(page.inclusion, anchor, gate_paragraphs=False)
    page.exclusion = repair_csr_value(page.exclusion, anchor, gate_paragraphs=False)
    if getattr(page, "data_quality", None) is not None and page.data_quality.filled:
        from csr_builder import CSRValue
        dq = repair_data_quality(page.data_quality.value)
        page.data_quality = CSRValue(dq, page.data_quality.source, page.data_quality.note)
    for attr in ("therapeutic_area", "rationale", "introduction"):
        cv = getattr(page, attr, None)
        if cv is not None and getattr(cv, "filled", False):
            cleaned = repair_intro_value(cv.value)
            setattr(page, attr, repair_csr_value(
                type(cv)(cleaned, cv.source, cv.note), anchor))
    try:            # mark done so the export-time pass is a no-op (see idempotency note above)
        page._integrity_applied = True
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section_integrity")


def normalize_export_payload(
    *,
    page,
    result,
    synopsis=None,
    sec5_subs=None,
    sec5=None,
    sec6_subs=None,
    sec6=None,
    objectives=None,
    sec981=None,
    sec912=None,
    sap_doc=None,
    sap_951=None,
    contexts=None,
    section_bundles=None,
    pkg_assessment=None,
):
    """Return a dict of sanitized export inputs (same keys when unchanged)."""
    anchor = anchor_from_page(page, pkg_assessment=pkg_assessment, sap_doc=sap_doc)
    out: dict[str, Any] = {}

    if sec5_subs is not None:
        out["sec5_subs"] = repair_sec5_subs(sec5_subs)
    if sec5:
        out["sec5"] = scrub_text(sec5, anchor)
    if sec6_subs is not None:
        out["sec6_subs"] = [
            {**n, "body": scrub_text(n.get("body") or "", anchor)} for n in sec6_subs
        ]
    if sec6:
        out["sec6"] = scrub_text(sec6, anchor)
    if not (sec981 or "").strip() and result is not None:
        try:
            from csr_builder import extract_sec981_protocol_text
            sec981 = extract_sec981_protocol_text(result, title_page=page)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section_integrity")
    if sec981:
        out["sec981"] = scrub_text(sec981, anchor)
    if sec912:
        out["sec912"] = scrub_text(sec912, anchor)

    if objectives is not None and getattr(objectives, "markdown", ""):
        objectives.markdown = repair_objectives_md(objectives.markdown, anchor)
        try:
            import csr_hierarchical_mapper as _hm
            objectives.markdown = _hm.merge_synopsis_objectives_markdown(
                objectives.markdown, synopsis)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section_integrity")

    if page is not None:
        _raw = getattr(page, "introduction_source", "") or ""
        apply_page_integrity(page, result, anchor, raw_intro=_raw or None)

    from csr_hierarchical_mapper import synopsis_statistical_methods_text
    syn_971 = synopsis_statistical_methods_text(page, synopsis)
    proto_971, proto_972 = extract_protocol_statistical(result) if result else ("", "")
    concise_971 = syn_971 or proto_971
    if concise_971 and proto_971 and len(proto_971) > len(concise_971) * 2:
        concise_971 = syn_971 or proto_971[:4000]

    if not anchor.sap_trusted:
        out["sap_951"] = filter_sap_items(sap_951, anchor)
        out["sap_doc"] = None
        out["protocol_stat_971"] = concise_971
        out["protocol_stat_972"] = proto_972
    else:
        out["sap_951"] = filter_sap_items(sap_951, anchor)
        out["protocol_stat_971"] = concise_971
        out["protocol_stat_972"] = proto_972

    if contexts:
        out["contexts"] = {
            k: type(v)(repair_section12_narrative(getattr(v, "text", "") or ""),
                       getattr(v, "source", ""), getattr(v, "note", ""))
            if hasattr(v, "text") else scrub_text(str(v), anchor)
            for k, v in contexts.items()
        }

    out["anchor"] = anchor
    # §7 lead paragraph vs §7.1/§7.2: normally the lead is skipped once 7.1/7.2 carry the split, to
    # avoid showing the introduction twice. BUT the split often leaves the BULK of the background in
    # the lead (intro_only) while §7.1 holds only a short slice — skipping the lead then drops most
    # of the introduction. In FULL-introduction mode the three are disjoint partitions of the whole
    # introduction, so render ALL of them (lead + 7.1 + 7.2) and never skip the lead.
    import os as _os
    _full_intro = _os.environ.get("CSR_FULL_INTRODUCTION", "1").strip().lower() not in (
        "0", "false", "no", "off")
    out["skip_full_intro"] = bool(
        (not _full_intro)
        and page is not None
        and (
            (getattr(page, "therapeutic_area", None) and page.therapeutic_area.filled)
            or (getattr(page, "rationale", None) and page.rationale.filled)
        )
    )
    return out
