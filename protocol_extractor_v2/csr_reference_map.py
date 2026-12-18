"""Reference-driven §11/§12 placement layer.

When a reference CSR document (e.g. ``CSR Demo_1.docx``) is provided via the
``CSR_REFERENCE_DOC`` environment variable, this module parses that document's
Section 11 (Efficacy) and Section 12 (Safety) structure into a *reference map*:
for each subsection it records the heading, the kind of content the reference
places there (a results table, a narrative summary, a cross-reference, or a
"Not Applicable"/negative statement), the table captions present, and whether a
figure belongs.

The map then drives placement for the study under build:

  * every input TLF/protocol table and figure is matched -- by NVIDIA LLM
    semantic matching, with a deterministic caption-similarity fallback -- to
    the reference subsection it best fits;
  * each subsection's narrative is written as a short summary in the style of
    the reference (results-first where a table exists);
  * CRITICALLY, a subsection the reference marks "Not Applicable" or states as a
    negative ("no deaths", "no SAEs") is *never* copied blindly. It is grounded
    against the study's own Protocol / SAP / TLF: the NA/negative wording stands
    only when the input genuinely has no related content; otherwise the
    subsection is flagged to be populated from what the input actually contains.

This module is import-safe with no heavy dependencies at import time
(``python-docx`` and the LLM bridge are imported lazily). It is a pure planning
layer: it decides *what goes where*, and ``csr_export`` consumes the plan.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

# ---------------------------------------------------------------------------
# Shapes a reference subsection can take
# ---------------------------------------------------------------------------
SHAPE_TABLE = "table"        # narrative summary + one or more result tables
SHAPE_CONTENT = "content"    # narrative content, no result table
SHAPE_CROSSREF = "crossref"  # points elsewhere (e.g. patient listings in §16)
SHAPE_NA = "na"              # "Not Applicable"
SHAPE_NEGATIVE = "negative"  # "there were no X" / "no X were reported"

# NA / negative / crossref detectors (reference wording is deliberately terse)
_NA_RE = re.compile(r"^\s*not\s+applicable\.?\s*$", re.I)
_CROSSREF_RE = re.compile(
    r"patient\s+data\s+listings|section\s*16|appendic|listings\s*\(section",
    re.I,
)
_NEGATIVE_RE = re.compile(
    r"\b(there\s+(were|was)\s+no|no\s+\w+\s+(were|was)\s+(found|reported|used|observed)"
    r"|there\s+are\s+no|no\s+concomitant|no\s+deaths|no\s+serious\s+adverse)\b",
    re.I,
)


@dataclass
class RefSubsection:
    number: str
    title: str
    shape: str
    table_captions: list[str] = field(default_factory=list)
    has_figure: bool = False
    sample_text: str = ""

    @property
    def top(self) -> str:
        return self.number.split(".")[0]

    @property
    def is_table_shaped(self) -> bool:
        return self.shape == SHAPE_TABLE or bool(self.table_captions)


@dataclass
class ReferenceMap:
    path: str
    subsections: dict[str, RefSubsection] = field(default_factory=dict)

    def ordered(self) -> list[RefSubsection]:
        def key(n: str):
            return [int(x) for x in n.split(".") if x.isdigit()]
        return [self.subsections[n] for n in sorted(self.subsections, key=key)]

    def table_shaped(self) -> list[RefSubsection]:
        return [s for s in self.ordered() if s.is_table_shaped]

    def get(self, number: str) -> Optional[RefSubsection]:
        return self.subsections.get(number)


@dataclass
class ReferencePlan:
    """Result of matching the study's inputs against the reference map."""
    ref: ReferenceMap
    table_homes: dict[str, list] = field(default_factory=dict)   # subsection -> [table items]
    figure_homes: dict[str, list] = field(default_factory=dict)  # subsection -> [figure items]
    # subsection -> (effective_shape, grounding_note)
    shape_overrides: dict[str, tuple[str, str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def tables_for(self, section: str) -> list:
        return self.table_homes.get(section, [])

    def figures_for(self, section: str) -> list:
        return self.figure_homes.get(section, [])

    def shape_for(self, section: str) -> Optional[tuple[str, str]]:
        return self.shape_overrides.get(section)


# ---------------------------------------------------------------------------
# Parsing the reference document
# ---------------------------------------------------------------------------
_HEAD_RE = re.compile(r"^\s*(1[12](?:\.\d+)*)\s+(.*)$")


def _iter_blocks(doc):
    """Yield paragraphs and tables in document order."""
    from docx.document import Document as _Doc
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    body = doc.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield "p", Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield "t", Table(child, doc)


def _classify_shape(text: str, n_tables: int) -> str:
    t = (text or "").strip()
    if n_tables > 0:
        return SHAPE_TABLE
    if _NA_RE.match(t):
        return SHAPE_NA
    if _CROSSREF_RE.search(t):
        return SHAPE_CROSSREF
    if _NEGATIVE_RE.search(t):
        return SHAPE_NEGATIVE
    return SHAPE_CONTENT


def load_reference_map(path: str) -> ReferenceMap:
    """Parse the reference CSR .docx into a §11/§12 reference map."""
    from docx import Document

    doc = Document(path)
    rmap = ReferenceMap(path=path)
    cur: Optional[str] = None
    in_region = False
    # accumulate per-subsection text + table captions
    acc_text: dict[str, list[str]] = {}
    acc_tbls: dict[str, int] = {}
    titles: dict[str, str] = {}
    captions: dict[str, list[str]] = {}
    figures: dict[str, bool] = {}
    order: list[str] = []

    def _ensure(num: str):
        if num not in acc_text:
            acc_text[num] = []
            acc_tbls[num] = 0
            captions[num] = []
            figures[num] = False
            order.append(num)

    for kind, blk in _iter_blocks(doc):
        if kind == "p":
            txt = blk.text.strip()
            if not txt:
                continue
            style = (blk.style.name or "") if blk.style is not None else ""
            m = _HEAD_RE.match(txt)
            if m and (style.startswith("Heading") or len(txt) < 120):
                num = m.group(1)
                top = num.split(".")[0]
                if top in ("11", "12"):
                    in_region = True
                    cur = num
                    _ensure(num)
                    titles[num] = m.group(2).strip()
                    continue
                # a heading outside 11/12 closes the region
                in_region = False
                cur = None
                continue
            if in_region and cur:
                low = txt.lower()
                # a caption line ("Table: ...", "Table S8. ...")
                if re.match(r"^\s*table\b", low) or re.match(r"^\s*figure\b", low):
                    captions[cur].append(txt)
                    if low.startswith("figure"):
                        figures[cur] = True
                if len(acc_text[cur]) < 4:
                    acc_text[cur].append(txt)
        else:  # table
            if in_region and cur:
                acc_tbls[cur] += 1

    for num in order:
        text_join = " ".join(acc_text.get(num, []))
        shape = _classify_shape(
            acc_text.get(num, [""])[0] if acc_text.get(num) else "",
            acc_tbls.get(num, 0),
        )
        rmap.subsections[num] = RefSubsection(
            number=num,
            title=titles.get(num, ""),
            shape=shape,
            table_captions=captions.get(num, []),
            has_figure=figures.get(num, False),
            sample_text=text_join[:600],
        )
    return rmap


# ---------------------------------------------------------------------------
# Item helpers (works with the CSR table/figure item objects)
# ---------------------------------------------------------------------------
def _item_text(item) -> str:
    parts = []
    for attr in ("formal_caption", "name", "caption", "summary", "description"):
        v = getattr(item, attr, None)
        if v:
            parts.append(str(v))
    return " ".join(parts).strip()


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower())


# Only true function words are removed; clinical nouns (deaths, attacks,
# demographics, sensitivity, exposure, ...) are kept so the deterministic
# fallback can still discriminate between subsections when the LLM is offline.
_STOP = set(
    "the a an of to and or for in on at by with without from into over per "
    "is are was were be been as that this these those at least one two".split()
)


def _tokens(s: str) -> set[str]:
    return {w for w in _norm(s).split() if w not in _STOP and len(w) > 2}


def _caption_similarity(item_text: str, captions: Iterable[str]) -> float:
    it = _tokens(item_text)
    best = 0.0
    for cap in captions:
        ct = _tokens(cap)
        if not ct or not it:
            continue
        j = len(it & ct) / max(1, len(it | ct))
        if j > best:
            best = j
    return best


# A table with no real caption ("Table", "Table 3", blank) is almost always a
# fragment (schedule-of-assessments rows, continuation pages) -- never a named
# result table the reference places in §11/§12.
_PLACEHOLDER_NAME_RE = re.compile(r"^\s*table\s*(s?\d+)?\s*[:.\-]?\s*$", re.I)

# Tables that belong to OTHER CSR sections (disposition/deviations -> §10,
# schedule of assessments -> §9, listings/appendices -> §14/§16) must not be
# pulled into §11/§12 even if a model over-eagerly assigns them.
_OFFTOPIC_NAME_RE = re.compile(
    r"schedule\s+of\s+assessment|protocol\s+deviation|important\s+deviation"
    r"|disposition|withdrawal|discontinuation|screen\s*fail"
    r"|list\s+of\s+abbreviation|table\s+of\s+contents"
    r"|participant\s+location|location\s+by\s+country|enrol|randomisation\s+scheme"
    r"|objectives?\s+and\s+endpoints",
    re.I,
)


def _item_name(item) -> str:
    # tables identify via name/formal_caption; figures via caption/title
    return (
        getattr(item, "name", "")
        or getattr(item, "formal_caption", "")
        or getattr(item, "caption", "")
        or getattr(item, "title", "")
        or ""
    ).strip()


_EFFICACY_SIG_RE = re.compile(
    r"efficacy|primary\s+endpoint|secondary\s+endpoint|"
    r"\bendpoints?\b|sensitivity\s+analys|symptom\s+relief|time\s+to\s+onset|"
    r"\bPGI-?[CS]\b|\bAMRA\b|response\s+rate|efficacy\s+outcome",
    re.I,
)
_SAFETY_SIG_RE = re.compile(
    r"adverse\s+event|\bAE['’s]*\b|\bTEAE\b|treatment[-\s]*emergent|"
    r"serious\s+adverse|\bSAE\b|\bdeath|mortalit|exposure|extent\s+of\s+exposure|"
    r"laborator|haematolog|hematolog|chemistry|urinalysis|vital\s+sign|"
    r"concomitant\s+medic|physical\s+exam|tolerab",
    re.I,
)


def _table_domain(item) -> str:
    """Classify a table/figure as 'efficacy' or 'safety' from its name/caption, for
    the §11-vs-§12 cross-guard (blueprint Rule 10: efficacy results must not sit in a
    safety subsection just because they came from a safety-related source). Returns
    'efficacy' or 'safety' ONLY when the signal is unambiguous (one domain's terms
    present, the other's absent); otherwise '' (neutral -> never re-homed)."""
    txt = _item_name(item)
    eff = bool(_EFFICACY_SIG_RE.search(txt))
    saf = bool(_SAFETY_SIG_RE.search(txt))
    if eff and not saf:
        return "efficacy"
    if saf and not eff:
        return "safety"
    return ""


def _is_placeable_table(item) -> bool:
    """A named result table that could legitimately sit in §11/§12."""
    name = _item_name(item)
    if not name or _PLACEHOLDER_NAME_RE.match(name):
        return False
    if _OFFTOPIC_NAME_RE.search(name):
        return False
    return True


def _reference_gate(item, sub: "RefSubsection", *, threshold: float = 0.08) -> bool:
    """Sanity-check one assignment against the reference subsection's own caption
    + heading text. Rejects an over-eager assignment whose table/figure shares no
    meaningful terms with what the reference actually places there."""
    gate_text = (sub.title or "") + " " + " ".join(sub.table_captions)
    return _caption_similarity(_item_text(item), [gate_text]) >= threshold


# ---------------------------------------------------------------------------
# LLM semantic matcher (NVIDIA via csr_llm_json), with deterministic fallback
# ---------------------------------------------------------------------------
def _llm_match(items: list, ref_subs: list[RefSubsection], *, kind: str) -> Optional[dict[int, str]]:
    """Return {item_index: subsection_number} from one NVIDIA JSON call, or None."""
    try:
        import csr_llm_json
    except Exception:
        return None
    if not items or not ref_subs:
        return None

    sub_lines = []
    for s in ref_subs:
        caps = "; ".join(s.table_captions) if s.table_captions else "(no reference table)"
        sub_lines.append(f'  "{s.number}" = {s.title} | reference content: {caps}')
    item_lines = []
    for i, it in enumerate(items):
        item_lines.append(f"  {i}: {_item_text(it)[:240]}")

    system = (
        "You are a clinical medical writer placing tables and figures into the "
        "correct subsection of a Clinical Study Report (ICH E3). You match by "
        "SEMANTIC meaning, against the KIND of content the reference places in "
        "each subsection. Be STRICT: most inputs do NOT belong in §11/§12 and "
        "must be left out. Reply ONLY with JSON."
    )
    prompt = (
        f"Target §11/§12 subsections (number = heading | what the reference puts there):\n"
        + "\n".join(sub_lines)
        + f"\n\nInput {kind}s to consider (index: caption/summary):\n"
        + "\n".join(item_lines)
        + "\n\nFor each input item decide the ONE subsection whose reference content "
        "it genuinely matches. Assign an item ONLY when it clearly presents the same "
        "kind of result the reference places there; otherwise use \"none\". Schedule-"
        "of-assessments, disposition, protocol-deviation, listing and appendix tables "
        "belong elsewhere -> \"none\". Do not force a match. "
        'Return JSON: {"assignments":[{"item":<index>,'
        '"subsection":"<number or none>","confidence":<0..1>}]}'
    )
    data, err = csr_llm_json.ask_json(system=system, prompt=prompt, max_tokens=1500)
    if not isinstance(data, dict):
        return None
    out: dict[int, str] = {}
    valid = {s.number for s in ref_subs}
    for a in data.get("assignments", []) or []:
        try:
            idx = int(a.get("item"))
        except Exception:
            continue
        sub = str(a.get("subsection", "")).strip()
        try:
            conf = float(a.get("confidence", 1.0))
        except Exception:
            conf = 1.0
        if sub in valid and conf >= 0.45 and 0 <= idx < len(items):
            out[idx] = sub
    return out or None


def _fallback_match(items: list, ref_subs: list[RefSubsection], *, threshold: float = 0.2) -> dict[int, str]:
    """Deterministic caption-similarity matcher used when the LLM is unavailable."""
    out: dict[int, str] = {}
    table_subs = [s for s in ref_subs if s.table_captions]
    for i, it in enumerate(items):
        text = _item_text(it)
        best_sub, best_score = None, 0.0
        for s in table_subs:
            score = _caption_similarity(text, s.table_captions)
            if score > best_score:
                best_sub, best_score = s.number, score
        if best_sub and best_score >= threshold:
            out[i] = best_sub
    return out


def _match_items(items: list, ref_subs: list[RefSubsection], *, kind: str, use_llm: bool) -> dict[int, str]:
    sub_by_num = {s.number: s for s in ref_subs}
    # Only named, on-topic items are eligible for §11/§12 placement. Everything
    # else (SoA fragments, disposition/deviation/listing tables) is left for the
    # rest of the pipeline to route to its own section.
    eligible = [i for i, it in enumerate(items) if _is_placeable_table(it)]
    if not eligible:
        return {}
    sub_items = [items[i] for i in eligible]

    result: dict[int, str] = {}
    if use_llm:
        llm = _llm_match(sub_items, ref_subs, kind=kind) or {}
        for local_i, sub in llm.items():
            s = sub_by_num.get(sub)
            # every LLM assignment is grounded against the reference caption/heading
            if s is not None and _reference_gate(sub_items[local_i], s):
                result[eligible[local_i]] = sub
    # deterministic backfill (caption-similarity, self-gated by its threshold)
    fb = _fallback_match(sub_items, ref_subs)
    for local_i, sub in fb.items():
        result.setdefault(eligible[local_i], sub)
    return result


# ---------------------------------------------------------------------------
# Grounding: never copy "Not Applicable" / negatives from the reference
# ---------------------------------------------------------------------------
# For each NA/negative-shaped reference subsection, the input corpus is searched
# for related signals. If related content is present, the NA/negative is NOT
# honoured -- the subsection is flagged to be populated from the input instead.
_GROUNDING_SIGNALS: dict[str, tuple[str, ...]] = {
    # §11 efficacy
    "11.3": ("compliance", "adherence", "drug accountability", "dosing compliance"),
    "11.5.2": ("interim analysis", "multiplicity", "statistical issue",
               "analysis population", "sensitivity analysis", "covariate"),
    "11.5.4": ("dose response", "dose-response", "drug concentration",
               "exposure response", "relationship to response", "pk/pd"),
    # §12 safety
    "12.2.2": ("treatment emergent", "treatment-emergent", "teae", "incidence of adverse",
               "adverse event", "incidence"),
    "12.2.3": ("related adverse", "treatment related", "treatment-related",
               "drug related", "causality", "related ae"),
    "12.3": ("serious adverse", "sae", "life-threatening", "hospitali"),
    "12.4": ("death", "died", "fatal", "mortality"),
    "12.6": ("vital sign", "physical exam", "physical finding", "ecg", "electrocardiogram"),
    "12.7": ("concomitant medication", "concomitant therap", "con med", "rescue medication"),
}


def _corpus_has(signal_terms: Iterable[str], corpus: str, tlf_captions: list[str]) -> Optional[str]:
    low = corpus.lower()
    cap_low = " ".join(tlf_captions).lower()
    for term in signal_terms:
        if term in low or term in cap_low:
            return term
    return None


def ground_na_negative(
    sub: RefSubsection,
    *,
    protocol_text: str = "",
    sap_text: str = "",
    tlf_captions: Optional[list[str]] = None,
) -> tuple[str, str]:
    """Decide the effective shape for an NA/negative reference subsection after
    checking the study's own Protocol/SAP/TLF.

    Returns (effective_shape, note). When related input content is found, the
    NA/negative is downgraded to SHAPE_CONTENT so the subsection is populated
    from the input rather than marked Not Applicable.
    """
    if sub.shape not in (SHAPE_NA, SHAPE_NEGATIVE):
        return sub.shape, ""
    terms = _GROUNDING_SIGNALS.get(sub.number)
    if not terms:
        return sub.shape, "no grounding signals configured; reference shape kept"
    corpus = f"{protocol_text}\n{sap_text}"
    hit = _corpus_has(terms, corpus, tlf_captions or [])
    if hit:
        return (
            SHAPE_CONTENT,
            f"reference marks {sub.number} '{sub.shape}', but input mentions "
            f"'{hit}' -- populating from Protocol/SAP/TLF instead of copying NA",
        )
    return sub.shape, (
        f"reference '{sub.shape}' confirmed: no related content for {sub.number} "
        "in Protocol/SAP/TLF"
    )


# ---------------------------------------------------------------------------
# Top-level: build the placement plan
# ---------------------------------------------------------------------------
def build_plan(
    ref: ReferenceMap,
    *,
    tables: Optional[list] = None,
    figures: Optional[list] = None,
    protocol_text: str = "",
    sap_text: str = "",
    tlf_captions: Optional[list] = None,
    use_llm: bool = True,
) -> ReferencePlan:
    plan = ReferencePlan(ref=ref)
    tables = list(tables or [])
    figures = list(figures or [])
    table_subs = ref.table_shaped()

    # 1. place tables
    if tables and table_subs:
        tmatch = _match_items(tables, table_subs, kind="table", use_llm=use_llm)
        for i, sub in tmatch.items():
            plan.table_homes.setdefault(sub, []).append(tables[i])
        plan.notes.append(f"placed {len(tmatch)}/{len(tables)} tables")

    # 1b. Blueprint Rule 10 cross-guard: efficacy results must NOT sit in a §12
    #     (safety) subsection, and safety results must NOT sit in a §11 (efficacy)
    #     subsection, merely because the reference marked that slot table-shaped or the
    #     table came from a safety-related source. Efficacy tables mis-routed into §12
    #     are RE-HOMED under §11.5.1 (Analysis of Efficacy); safety tables mis-routed
    #     into §11 are dropped (no single obvious safety home). Neutral tables (domain
    #     unknown, e.g. demographics) are never moved. Idempotent + dedup by identity.
    _EFF_HOME = "11.5.1"
    _eff_home_valid = any(s.number == _EFF_HOME for s in table_subs)

    def _already(home_list, it) -> bool:
        return any(x is it or _item_name(x) == _item_name(it) for x in home_list)

    for _sub in list(plan.table_homes.keys()):
        _top = _sub.split(".")[0]
        if _top not in ("11", "12"):
            continue
        _kept = []
        for _it in plan.table_homes[_sub]:
            _dom = _table_domain(_it)
            if _top == "12" and _dom == "efficacy":
                if _eff_home_valid:
                    _home = plan.table_homes.setdefault(_EFF_HOME, [])
                    if not _already(_home, _it):
                        _home.append(_it)
                    plan.notes.append(
                        f"rule10: moved efficacy table '{_item_name(_it)[:50]}' "
                        f"{_sub} -> {_EFF_HOME}"
                    )
                else:
                    plan.notes.append(
                        f"rule10: dropped efficacy table '{_item_name(_it)[:50]}' from {_sub}"
                    )
            elif _top == "11" and _dom == "safety":
                plan.notes.append(
                    f"rule10: dropped safety table '{_item_name(_it)[:50]}' from {_sub}"
                )
            else:
                _kept.append(_it)
        plan.table_homes[_sub] = _kept

    # 2. place figures (only into subsections that already host a table or are table-shaped)
    if figures and table_subs:
        fmatch = _match_items(figures, table_subs, kind="figure", use_llm=use_llm)
        for i, sub in fmatch.items():
            plan.figure_homes.setdefault(sub, []).append(figures[i])
        plan.notes.append(f"placed {len(fmatch)}/{len(figures)} figures")

    # 3. ground NA / negative subsections against the input
    caps = [str(c) for c in (tlf_captions or [])]
    for sub in ref.ordered():
        if sub.shape in (SHAPE_NA, SHAPE_NEGATIVE):
            shape, note = ground_na_negative(
                sub, protocol_text=protocol_text, sap_text=sap_text, tlf_captions=caps
            )
            plan.shape_overrides[sub.number] = (shape, note)
            if note:
                plan.notes.append(note)
    return plan


# ---------------------------------------------------------------------------
# Convenience: environment + one-shot
# ---------------------------------------------------------------------------
def reference_doc_path() -> str:
    return (os.environ.get("CSR_REFERENCE_DOC") or "").strip()


def is_enabled() -> bool:
    p = reference_doc_path()
    return bool(p) and os.path.exists(p)


_CACHE: dict[str, ReferenceMap] = {}


def get_reference_map() -> Optional[ReferenceMap]:
    """Load (and cache) the reference map named by CSR_REFERENCE_DOC, or None."""
    p = reference_doc_path()
    if not p or not os.path.exists(p):
        return None
    if p not in _CACHE:
        try:
            _CACHE[p] = load_reference_map(p)
        except Exception:
            return None
    return _CACHE[p]
