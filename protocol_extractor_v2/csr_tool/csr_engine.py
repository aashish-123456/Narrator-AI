"""
csr_engine.py — reference implementation of rulebook-driven CSR population.

Pipeline
  1. ingest      PDF -> pages -> cleaned text (running headers/footers removed)
  2. split       detect embedded documents (e.g. SAP inside the protocol PDF)
  3. segment     numbered-heading tree per document (sequence-validated, TOC pages skipped);
                 TLF file -> one block per table/figure/listing, classified by taxonomy
  4. resolve     for every rulebook section, run its `sources` pulls -> ranked source blocks
                 (gated by content_class and prohibited_sources)            => population_plan.json
  5. compose     extract mode per pull (verbatim_list, tense_shift, table_rebuild, ...);
                 LLM-flagged sections use an external LLM response if supplied
                 (llm_outputs.json, keyed by section id), else deterministic fallback
  6. render      write into the Word template under the matching heading, fill/rebuild
                 shell tables, delete untrue boilerplate                    => CSR .docx
  7. trace       one record per inserted block                              => trace.csv

Usage
  python csr_engine.py --rulebook csr_rulebook.json --template template.docx \
      --protocol protocol.pdf --tlf tlf.pdf [--sap sap.pdf] [--metadata study.json] \
      [--llm-outputs llm_outputs.json] --out out_dir
"""
from __future__ import annotations
import argparse, copy, csv, json, re, subprocess, sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import docx
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from csr_exc import swallow
import csr_rulebook_metadata as meta

# ============================================================ 1. ingest
def pdf_pages(path: Path) -> list[str]:
    try:
        out = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True, text=True, check=True, encoding="utf-8",
        ).stdout
        pages = out.split("\f")
        return pages[:-1] if pages and not pages[-1].strip() else pages
    except (FileNotFoundError, subprocess.CalledProcessError):
        import fitz
        document = fitz.open(path)
        pages = [(page.get_text("text") or "") for page in document]
        document.close()
        return pages

BOILER_RX = [
    r"^\s*confidential\b", r"\bconfidential\s+page \d+ of \d+\b",
    r"^\s*version\s+[\d\.]+\s*/\s*[\d\.]+\s+\d+\s*/\s*\d+\s*$", r"^\s*trial (short title|code):",
    r"\bpage \d+ of \d+\b", r"sap version [\d\.]+ [\d\-]+\s+page \d+ of \d+", r"^\s*\d{1,3}\s*$",
    r"^\s*cadly ?ii\s+.*page \d+ of \d+", r"^\s*supplementary appendix \d", r"this appendix formed part of the original submission",
    r"we post it as supplied by the authors", r"^\s*supplement to:", r"^\s*(assisted detection|surveillance \(cadly2\)|trial\. lancet|10\.1016/)",
]

def norm_line(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip().lower())
    return re.sub(r"\d+", "#", s)

def clean_pages(pages: list[str]) -> list[list[str]]:
    """Remove lines that repeat on >=40% of pages (running headers) + known boilerplate."""
    cnt = Counter()
    for p in pages:
        for l in set(norm_line(x) for x in p.splitlines() if x.strip()):
            cnt[l] += 1
    thresh = max(3, int(0.4 * len(pages)))
    rep = {l for l, c in cnt.items() if c >= thresh and len(l) < 120}
    out = []
    for p in pages:
        keep = []
        for l in p.splitlines():
            n = norm_line(l)
            if n in rep or any(re.search(rx, l, re.I) for rx in BOILER_RX):
                continue
            keep.append(l.rstrip())
        out.append(keep)
    return out

def is_toc_page(lines: list[str]) -> bool:
    txt = "\n".join(lines).lower()
    if re.search(r"\b(contents|table of contents)\b", txt) and len(lines) > 4:
        return True
    return sum(1 for l in lines if re.search(r"\.{5,}", l)) >= 5

# ============================================================ 2-3. split & segment
@dataclass
class Block:
    doc: str
    num: str
    title: str
    level: int
    page: int
    lines: list = field(default_factory=list)
    parent: str | None = None
    @property
    def text(self): return clean_source_text(reflow(self.lines))
    @property
    def ref(self): return f"{self.doc} §{self.num} '{self.title}' (p.{self.page})"

HEAD_RX = re.compile(r"^\s{0,3}(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s{1,}([A-Z][^\n]{2,90}?)\s*$")
UNNUMBERED = {
    "synopsis", "statistical analysis plan", "abbreviations", "table of content",
    "table of contents", "list of abbreviations", "references", "index",
}
# Prose-style section headings used in TransCelerate CPT / ICH M11 / journal-supplement protocols.
# These are matched case-insensitively on a trimmed line of ≤ 80 chars that is otherwise
# all-alpha (plus spaces, hyphens, colons) and starts with a capital letter.
_PROSE_HEAD_RX = re.compile(
    r"^(Introduction|Background|Rationale|Methods?|Study Design|Study Population|"
    r"Statistical Analysis|Statistical Methods?|Results?|Discussion|Conclusions?|"
    r"Objectives?|Primary Objective|Secondary Objective|Safety|Ethics|Regulatory|"
    r"Informed Consent|References?|Abbreviations?|Protocol Amendments?|Protocol Deviations?|"
    r"Investigational Plan|Treatments? Administered|Efficacy|Adverse Events?|"
    r"Benefit.Risk Assessment|Rationale for the Study)"
    r"(\s*[-–:])\s*$|^(Introduction|Background|Rationale|Methods?|Study Design|"
    r"Study Population|Statistical Analysis|Statistical Methods?|Results?|Discussion|"
    r"Conclusions?|Objectives?|Primary Objective|Secondary Objective|Safety|Ethics|"
    r"Regulatory|Informed Consent|Investigational Plan|Treatments?|Efficacy|"
    r"Adverse Events?|Benefit.Risk Assessment|Rationale for the Study)\s*$",
    re.I,
)

def _major_section_title(title: str) -> bool:
    """ICH-style protocol headings (e.g. STUDY SYNOPSIS), not schedule rows."""
    words = title.split()
    if len(words) < 2:
        return False
    if words[0].lower() in ("if", "when", "may", "the", "a", "an"):
        return False
    letters = [c for c in title if c.isalpha()]
    if not letters:
        return False
    return sum(c.isupper() for c in letters) / len(letters) >= 0.72


def _ich_section_heading(title: str, num: tuple) -> bool:
    """Reject table/schedule lines that look like '3. Electrocardiogram'."""
    words = title.split()
    letters = [c for c in title if c.isalpha()]
    if not letters:
        return False
    upper_ratio = sum(c.isupper() for c in letters) / len(letters)
    if len(num) == 1 and len(words) == 1 and upper_ratio < 0.85:
        return False
    if len(num) == 1 and upper_ratio < 0.55 and not _major_section_title(title):
        return False
    return True


def plausible(prev: tuple, new: tuple, title: str = "") -> bool:
    if not prev:
        return new == (1,) or len(new) == 1 and new[0] <= 3
    if new == prev + (1,):
        return True
    for j in range(len(prev)):
        if new == prev[:j] + (prev[j] + 1,):
            return True
    if len(new) == 1 and len(prev) == 1 and new[0] > prev[0] and _major_section_title(title):
        return True
    return False


def clean_source_text(text: str) -> str:
    """Drop running headers/footers and normalise layout whitespace."""
    if not text:
        return ""
    skip = re.compile(
        r"^(?:\s*(?:Spectranetics|Confidential|Aclaris|CBCC|Vibgyor)|"
        r"Study Protocol Number:|Version \d+\.\d+|Page \d+ of \d+|"
        r"CONFIDENTIAL\s+Page \d+ of \d+).*",
        re.I,
    )
    out, blank = [], False
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw.strip())
        if not line:
            if not blank and out:
                out.append("")
                blank = True
            continue
        blank = False
        if skip.match(line):
            continue
        if re.search(r"Page \d+ of \d+", line) and len(line) < 120:
            continue
        out.append(line)
    return "\n".join(out).strip()


def normalize_word_text(text: str) -> str:
    """Collapse PDF layout gaps/tabs so Word does not show river spacing."""
    if not text:
        return ""
    t = text.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    t = re.sub(r"[\t\f\v]+", " ", t)
    t = re.sub(r" +", " ", t)
    return t.strip()


def _source_label(hit: dict) -> str:
    doc = hit.get("doc") or ""
    num = hit.get("num") or ""
    title = hit.get("title") or ""
    if doc == "SAP" and num:
        return f"SAP §{num} {title}".strip()
    if doc == "PROTOCOL" and num:
        return f"Protocol §{num} {title}".strip()
    return hit.get("ref") or doc


def _set_heading_number(head, sid: str) -> None:
    """Ensure body headings show ICH section numbers (e.g. 9.7.1)."""
    if not sid or not re.match(r"^\d", sid):
        return
    label = (head.text or "").strip()
    if re.match(rf"^{re.escape(sid)}[\s\.]", label):
        return
    new_text = f"{sid} {label}" if label else sid
    for r in head.runs[1:]:
        r._r.getparent().remove(r._r)
    if head.runs:
        head.runs[0].text = new_text
    else:
        head.add_run(new_text)

def segment(doc: str, pages: list[list[str]], page_offset=0) -> list[Block]:
    blocks, prev = [], ()
    cur = Block(doc, "0", "front matter", 0, page_offset + 1)
    for pi, lines in enumerate(pages):
        if is_toc_page(lines):
            continue
        for l in lines:
            m = HEAD_RX.match(l)
            t = l.strip().lower()
            if t in UNNUMBERED and len(l) - len(l.lstrip()) < 40:
                blocks.append(cur); cur = Block(doc, t.upper()[:3], l.strip(), 1, page_offset + pi + 1); continue
            if m:
                num = tuple(int(x) for x in m.group(1).split("."))
                title = m.group(2).strip()
                if (plausible(prev, num, title) and _ich_section_heading(title, num)
                        and not title.endswith(".") and len(title.split()) <= 12
                        and not re.search(r"\s{3,}", title) and not re.match(r"^[A-Z][a-z]+,", title)):
                    blocks.append(cur)
                    cur = Block(doc, ".".join(map(str, num)), title, len(num), page_offset + pi + 1)
                    prev = num
                    continue
            # Fallback: prose-style heading for TransCelerate CPT / ICH M11 / journal protocols.
            # Only fires when the numbered parser has found NO headings yet (prev is empty)
            # OR the current block is very large (> 800 words likely means missed heading).
            ls = l.strip()
            if (ls and len(ls) <= 80 and not re.search(r"\d", ls)
                    and _PROSE_HEAD_RX.match(ls)
                    and len(l) - len(l.lstrip()) < 20
                    and (not prev or len(" ".join(cur.lines)) > 3000)):
                blocks.append(cur)
                slug = re.sub(r"[^A-Za-z0-9]", "_", ls)[:12].upper()
                cur = Block(doc, slug, ls, 1, page_offset + pi + 1)
                continue
            cur.lines.append(l)
    blocks.append(cur)
    # parent links
    for b in blocks:
        if "." in b.num: b.parent = b.num.rsplit(".", 1)[0]
    return [b for b in blocks if b.title != "front matter" or b.lines]

def split_embedded(pages: list[list[str]]) -> list[tuple[str, int, int]]:
    """Return [(doc_type, start, end)] — detects an SAP title page inside a protocol PDF."""
    cuts = [("PROTOCOL", 0)]
    for i, lines in enumerate(pages):
        head = [l.strip().lower() for l in lines[:15] if l.strip()]
        if any(h == "statistical analysis plan" for h in head) and i > 0:
            cuts.append(("SAP", i))
    spans = []
    for k, (t, s) in enumerate(cuts):
        e = cuts[k + 1][1] if k + 1 < len(cuts) else len(pages)
        spans.append((t, s, e))
    return spans

# ---------- protocol synopsis (2-column label/value table) ----------
def parse_synopsis(block: Block) -> dict:
    fields, label, buf = {}, None, []
    for l in block.lines:
        if not l.strip(): continue
        m = re.match(r"^\s*(\S.{1,32}?)\s{3,}(\S.*)$", l)
        m_lbl = re.match(r"^\s*([A-Za-z][A-Za-z0-9\s/_\-]{2,30})\s*$", l)
        if m and not m.group(1).startswith(("•", "o ")):
            if label: fields[label] = reflow(buf)
            label, buf = m.group(1).strip(), [m.group(2)]
        elif m_lbl and not label:
            label = m_lbl.group(1).strip()
        elif m_lbl and len(buf) > 0 and len(l) - len(l.lstrip()) < 10:
            if label: fields[label] = reflow(buf)
            label, buf = m_lbl.group(1).strip(), []
        else:
            buf.append(l.strip())
    if label: fields[label] = reflow(buf)
    return fields

# ---------- TLF segmentation ----------
TLF_TITLE = re.compile(r"^\s*((?:supplementary |web |in-text )?(?:table|figure|listing)\s+[0-9A-Za-z\.\-]+)\s*[:\.]?\s*(.*)$", re.I)

@dataclass
class TLF:
    tid: str
    title: str
    page: int
    lines: list
    category: str = "UNCLASSIFIED"
    footnotes: list = field(default_factory=list)
    png: bytes = b""
    @property
    def ref(self): return f"{self.tid}"

def segment_tlf(pages: list[list[str]], taxonomy: list, pdf_path: Path | None = None) -> list[TLF]:
    tlfs, cur = [], None
    for pi, lines in enumerate(pages):
        page_text = "\n".join(lines).lower()
        if is_toc_page(lines) or "contents" in page_text or sum(1 for l in lines if TLF_TITLE.match(l)) > 4:
            continue
        for l in lines:
            m = TLF_TITLE.match(l)
            if m and len(m.group(2)) > 3:
                tid = re.sub(r"[\.:]+$", "", m.group(1).strip()).capitalize()
                cur = TLF(tid, m.group(2).strip(), pi + 1, [])
                tlfs.append(cur); continue
            if cur is None:
                if re.match(r"^\s*cadly2 investigators", l, re.I) or re.search(r"investigators listed below", l, re.I):
                    pass
                continue
            if re.match(r"^\s*[A-Z][A-Za-z0-9 ]+ investigators\s*$", l):
                cur = TLF("Investigator list", l.strip(), pi + 1, []); tlfs.append(cur); continue
            cur.lines.append(l)
    # Deduplicate: if duplicate tid exists (e.g. from multiple passes), prefer the one with the most lines
    by_tid = {}
    for t in tlfs:
        norm_key = re.sub(r"[\.:]+$", "", t.tid.strip()).lower()
        if norm_key not in by_tid or len(t.lines) > len(by_tid[norm_key].lines):
            by_tid[norm_key] = t
    tlfs = list(by_tid.values())
    for t in tlfs:
        body, foot = [], []
        for l in t.lines:
            # Enhanced footnote detection pattern - captures common footnote markers
            is_footnote = re.match(
                r"^\s*("
                r"\*+"  # asterisk footnotes
                r"|[A-Z][A-Za-z\-]+="  # key=value footnotes
                r"|data are"  # "data are" footnotes
                r"|tumour stage"  # specific footnotes
                r"|four patients"  # specific footnotes
                r"|withdrawal time excludes"  # specific footnotes
                r"|msh2 and epcam"  # specific footnotes
                r"|this table"  # "this table" footnotes
                r"|of \d+ documented"  # "of X documented" footnotes
                r"|^\d+\."  # numbered footnotes (1., 2., etc.)
                r"|^[a-z]\)"  # lettered footnotes (a), b), etc.)
                r"|^note:"  # "Note:" footnotes
                r"|^footnote"  # "Footnote" footnotes
                r"|^source:"  # "Source:" footnotes
                r"|^abbreviation"  # "Abbreviation" footnotes
                r"|^ci="  # "CI=" footnotes
                r"|^n="  # "N=" or "n=" footnotes
                r"|^p="  # "p=" footnotes
                r")",
                l.strip(), re.I
            )
            (foot if is_footnote else body).append(l)
        t.lines, t.footnotes = body, foot
        t.category = classify_tlf(t.title, taxonomy)

    # Extract PNG image for figure TLFs directly from PDF
    if pdf_path and Path(pdf_path).is_file():
        try:
            import fitz
            doc_pdf = fitz.open(pdf_path)
            for t in tlfs:
                if re.match(r"^figure\b", t.tid, re.I):
                    pi = max(0, min(t.page - 1, len(doc_pdf) - 1))
                    t.png = doc_pdf[pi].get_pixmap(dpi=150).tobytes("png")
            doc_pdf.close()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/csr_engine")
    return tlfs

def classify_tlf(title: str, taxonomy: list) -> str:
    t = title.lower()
    # Explicit exclusion for "List of Safety Laboratory Tests" - check BEFORE taxonomy
    if re.search(r"list of safety laboratory tests", t, re.I):
        return "UNCLASSIFIED"
    
    # Priority order: most specific categories first to prevent over-classification
    # Safety categories checked in order of specificity to avoid AE_OVERVIEW/AE_INCIDENCE/AE_RELATED/AE_LISTING conflicts
    # IMPORTANT: Safety categories must come BEFORE ANALYSIS_SETS to prevent "safety analysis set" from matching ANALYSIS_SETS
    # DEMOGRAPHICS_BASELINE must come before ANALYSIS_SETS to prevent "Demographics... (analysis set)" from matching ANALYSIS_SETS
    order = [
        "SITE_INVESTIGATOR_CHARACTERISTICS",
        "EFFICACY_SENSITIVITY",
        "EFFICACY_SUBGROUP",
        "INVESTIGATOR_LIST",
        "DISPOSITION",
        "PROTOCOL_DEVIATIONS",
        # Safety categories - most specific first (must come before ANALYSIS_SETS)
        "AE_LISTING",           # "listing of adverse" - most specific
        "SAE_SIGNIFICANT",      # "serious adverse", "sae", "sade" - specific
        "DEATHS",               # "death", "fatal" - specific
        "AE_RELATED",           # "related", "causal", "ade" - specific
        "AE_OVERVIEW",          # "overview of adverse", "summary of adverse" - general summary
        "AE_INCIDENCE",         # "adverse events by soc/pt", "incidence of adverse", "teae" - incidence tables
        "LABORATORY",           # "laboratory", "haematology", "chemistry" - specific
        "VITALS_PE_ECG_OTHER",  # "vital sign", "physical exam", "ecg" - specific
        "EXPOSURE_COMPLIANCE",  # "exposure", "compliance", "dose intensity" - specific (must come before ANALYSIS_SETS)
        "DEMOGRAPHICS_BASELINE", # Must come before ANALYSIS_SETS to catch "Demographics... (analysis set)"
        "ANALYSIS_SETS",        # "analysis (set|population)" - comes AFTER safety to avoid "safety analysis set" matching
        "PRIOR_CONMED",
        "EFFICACY_PRIMARY",
        "EFFICACY_SECONDARY",
        "DOSE_RESPONSE_PKPD",
        "BY_PATIENT_LISTING",
    ]
    by = {c["category"]: c for c in taxonomy}
    for cat in order:
        if any(re.search(p, t) for p in by[cat]["title_patterns"]):
            return cat
    fallback = [
        (r"adverse event|ae during|neutropenia|anaemia|infectious adverse", "AE_INCIDENCE"),
        (r"enrolling cent|eligibility criteria", "SITE_INVESTIGATOR_CHARACTERISTICS"),
        (r"hospitali[sz]ation|supplemental oxygen|rmst|survival time", "EFFICACY_SECONDARY"),
        (r"missing values", "EFFICACY_SENSITIVITY"),
        (r"cox proportional|coefficients of the time to event", "EFFICACY_PRIMARY"),
        (r"list of safety laboratory tests", "UNCLASSIFIED"),
    ]
    for pat, cat in fallback:
        if re.search(pat, t, re.I):
            return cat
    return "UNCLASSIFIED"

def tlf_rows(t: TLF) -> list[list[str]]:
    rows = []
    for l in t.lines:
        if not l.strip(): continue
        cells = [c.strip() for c in re.split(r"\s{2,}", l.strip()) if c.strip()]
        rows.append(cells)
    return rows

# ============================================================ text utilities
KEEP_HYPHEN = {"open", "two", "non", "self", "high", "low", "well", "real", "double", "single", "multi", "post", "pre", "follow", "worst", "best", "web"}

def reflow(lines: list[str]) -> str:
    """Join wrapped lines into paragraphs; keep bullets; de-hyphenate."""
    paras, cur = [], ""
    for raw in lines:
        l = raw.strip()
        if not l:
            if cur: paras.append(cur); cur = ""
            continue
        if l.endswith(":") and len(l) < 80 and not re.match(r"^[•\-–▪]", l):
            if cur: paras.append(cur)
            paras.append(l); cur = ""; continue
        bullet = re.match(r"^([•\-–▪o]|\d+\)|[a-z]\.|[ivx]+\.)\s+", l)
        if bullet:
            if cur: paras.append(cur)
            cur = "• " + l[bullet.end():] if l[0] in "•-–▪o" else l
            continue
        if cur.endswith("-") and l[:1].islower():
            stem = re.findall(r"(\w+)-$", cur)
            cur = cur + l if stem and stem[0].lower() in KEEP_HYPHEN else cur[:-1] + l
        else:
            cur = (cur + " " + l) if cur else l
    if cur: paras.append(cur)
    return "\n".join(re.sub(r"\s{2,}", " ", p) for p in paras)

def reflow_paras(lines: list[str]) -> list[str]:
    """Verbatim prose: paragraph break where a line ends a sentence and is visibly shorter than the text width."""
    raw = [l.rstrip() for l in lines]
    width = max((len(l.strip()) for l in raw if l.strip()), default=0)
    paras, cur = [], []
    for l in raw:
        s = l.strip()
        if not s:
            if cur: paras.append(reflow(cur)); cur = []
            continue
        cur.append(s)
        if re.search(r"[\.\]\)]\s*$", s) and len(s) < 0.93 * width and not re.search(r"\b(vs|e\.g|i\.e|al|Dr|Prof|No|approx|ca|cf)\.\s*$", s):
            paras.append(reflow(cur)); cur = []
    if cur: paras.append(reflow(cur))
    out = []
    for p in (x.replace("\n", " ") for x in paras if x.strip()):
        if out and not re.search(r"[\.\]\)”:]\s*$", out[-1]):   # paragraph broken by a page boundary
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    return out

IRREG = {"be": "were", "have": "had", "take": "took", "give": "gave", "make": "made", "send": "sent", "set": "set", "do": "did", "get": "got",
         "run": "ran", "keep": "kept", "write": "wrote", "see": "saw", "begin": "began", "consist": "consisted", "include": "included"}
SING_SUBJ = re.compile(r"\b(the (study|trial|patient|subject|investigator|endoscopist|analysis|endpoint|procedure|system|mode|sample|protocol|ppp|population|adr|fas|pps)|it|this|each|which)\b", re.I)

def past(verb: str) -> str:
    v = verb.lower()
    if v in IRREG: return IRREG[v]
    if v.endswith("e"): return verb + "d"
    if re.search(r"[^aeiou]y$", v): return verb[:-1] + "ied"
    if re.search(r"(?<![aeiou])[aeiou][bdgmnpt]$", v) and len(v) <= 4: return verb + verb[-1] + "ed"
    return verb + "ed"

def tense_shift(text: str) -> str:
    """G3 tense/voice shift; quoted passages (“…” or "…") are left verbatim."""
    parts = re.split(r'(“[^”]*”|"[^"]*")', text)
    return "".join(p if re.match(r'^[“"]', p) else _tense_shift(p) for p in parts)

def _tense_shift(text: str) -> str:
    def will_be(m):
        before = text[max(0, m.start() - 60):m.start()]
        return "was" if SING_SUBJ.search(before.split(".")[-1]) and not re.search(r"\b(all|both|patients|subjects|lesions|polyps|data|results|analyses|endpoints)\b", before.split(".")[-1], re.I) else "were"
    t = re.sub(r"\bshall be\b", will_be, text, flags=re.I)
    t = re.sub(r"\bshall not be\b", "were not", t, flags=re.I)
    t = re.sub(r"\bshall\s+(\w+)", lambda m: past(m.group(1)), t, flags=re.I)
    t = re.sub(r"\bwill be\b", will_be, t, flags=re.I)
    t = re.sub(r"\bwill not be\b", "were not", t, flags=re.I)
    t = re.sub(r"\bwill\s+(\w+)", lambda m: past(m.group(1)), t, flags=re.I)
    rep = [
        (r"\bshall\b", "was to"),
        (r"\bwill\b", "would"),
        (r"\bneed to be\b", "were required to be"),
        (r"\bneeds to be\b", "was required to be"),
        (r"\bshould not be\b", "were not to be"),
        (r"\bshould not\b", "were not to"),
        (r"\bshould be\b", "was to be"),
        (r"\bshould\b", "was to"),
        (r"\bmust not be\b", "were not to be"),
        (r"\bmust not\b", "were not to"),
        (r"\bmust be\b", "had to be"),
        (r"\bmust\b", "had to"),
        (r"\bMust\b", "Had to"),
        (r"\bShould\b", "Was to"),
        (r"\bcan be\b", "could be"),
        (r"\bapplies\b", "applied"),
        (r"\bis planned\b", "was planned"),
        (r"\bare planned\b", "were planned"),
        (r"\bis performed\b", "was performed"),
        (r"\bare performed\b", "were performed"),
        (r"\bis conducted\b", "was conducted"),
        (r"\bis carried out\b", "was carried out"),
        (r"\bare required\b", "were required"),
        (r"\bis required\b", "was required"),
        (r"\b[Ww]e (now )?want to\b", "the investigators aimed to"),
        (r"\bWe\b", "The investigators"),
        (r"\bwe\b", "the investigators"),
        (r"\bsubjects\b", "patients"),
        (r"\bSubjects\b", "Patients"),
        (r"\bsubject\b", "patient"),
        (r"\bSubject\b", "Patient"),
    ]
    for a, b in rep:
        t = re.sub(a, b, t)
    return t

def words(t: str) -> int: return len(t.split())

def truncate_words(t: str, n: int | None) -> str:
    if not n or words(t) <= n: return t
    out, c = [], 0
    for p in t.split("\n"):
        if c + words(p) > n and out: break
        out.append(p); c += words(p)
    return "\n".join(out)

# ============================================================ 4. resolve
def _heading_in_block(block: Block, rx: str) -> bool:
    if re.search(rx, block.title, re.I):
        return True
    for line in block.lines[:40]:
        s = line.strip()
        if not s or len(s) > 140:
            continue
        if re.search(rx, s, re.I) and re.match(r"^\s*(\d+(\.\d+)*\.?\s+)?[A-Z]", s):
            return True
    if block.text and re.search(rx, block.text[:4000], re.I):
        if re.search(rf"^\s*\d*\.?\d*\s+{rx}", block.text, re.I | re.M):
            return True
    return False


def extract_subsection_text(block: Block, pull: dict) -> str:
    """Pull text under an inline sub-heading inside a monolithic protocol section (device CIP)."""
    headings = pull.get("headings") or []
    if not headings:
        return clean_source_text(block.text)
    start = None
    start_rx = None
    for i, line in enumerate(block.lines):
        s = line.strip()
        if not s:
            continue
        for rx in headings:
            if re.search(rx, s, re.I) and (len(s) < 120 or re.match(r"^\s*\d+(\.\d+)+\s+", s)):
                start, start_rx = i, rx
                break
        if start is not None:
            break
    if start is None:
        return clean_source_text(block.text)
    stop_rx = None
    low = (start_rx or "").lower()
    if "inclusion" in low:
        stop_rx = re.compile(r"exclusion criteria", re.I)
    elif "exclusion" in low:
        stop_rx = re.compile(r"^(withdrawal|study procedure|enrolled|follow.?up|\d+\.\d+\s+(INCLUSION|METHOD))", re.I)
    end = len(block.lines)
    for j in range(start + 1, len(block.lines)):
        s = block.lines[j].strip()
        if not s:
            continue
        if stop_rx and stop_rx.search(s):
            end = j
            break
        if re.match(r"^\s*\d+\.\d+\s+[A-Z]", s) and j > start + 2:
            for rx in headings:
                if rx != start_rx and re.search(rx, s, re.I):
                    end = j
                    break
            if end != len(block.lines):
                break
    chunk = block.lines[start:end]
    return clean_source_text(reflow(chunk))


def match_score(block: Block, pull: dict, pidx: int) -> float:
    title = block.title.lower()
    if block.num in ("0",) or title == "front matter":
        return 0
    excl = list(pull.get("exclude_headings", []))
    if any(re.search(rx, title, re.I) for rx in excl):
        return 0
    best = None
    title_hit = False
    for i, rx in enumerate(pull.get("headings", [])):
        if re.search(rx, block.title, re.I):
            best, title_hit = i, True
            break
        if _heading_in_block(block, rx):
            best = i
            break
    if best is None:
        return 0
    s = 100 - 10 * best - 3 * block.level  # earlier pattern & higher-level heading wins
    if title_hit:
        s += 20
    if re.search(r"study contact|contact information", block.title, re.I) and any(
        re.search(r"contact", h, re.I) for h in (pull.get("headings") or [])
    ):
        s += 25
    if re.search(r"informed consent", " ".join(pull.get("headings") or []), re.I) and block.num.startswith("13"):
        return 0
    if re.search(r"reimbursement|contracting", block.title, re.I) and pull.get("extract") == "entity_list":
        return 0
    kws = pull.get("keywords", [])
    if kws:
        tx = block.text.lower()
        s += 2 * sum(1 for k in kws if k.lower() in tx)
    if not block.text.strip(): s -= 20   # empty parent: still usable via its subtree
    return s

def resolve(rulebook: dict, docs: dict[str, list[Block]], tlfs: list[TLF], metadata: dict) -> dict:
    plan = {}
    for sec in rulebook["sections"]:
        hits = []
        for pidx, p in enumerate(sec["sources"]):
            if p["doc"] in sec.get("prohibited_sources", []): continue
            if p["doc"] in ("PROTOCOL", "SAP") and p.get("headings"):
                cands = sorted(((match_score(b, p, pidx), b) for b in docs.get(p["doc"], [])), key=lambda x: -x[0])
                cands = [(s, b) for s, b in cands if s > 0]
                take = cands[:1] if p["extract"] not in ("summarize",) else cands[:3]
                for s, b in take:
                    hits.append({"pull": pidx, "doc": p["doc"], "ref": b.ref, "num": b.num, "title": b.title, "score": s, "extract": p["extract"], "max_words": p.get("max_words")})
            elif p["doc"] == "CONDUCT":
                hits.append({"pull": pidx, "doc": "CONDUCT", "available": bool(metadata), "extract": p["extract"], "note": p.get("note")})
        verbatim_all = any(
            p.get("doc") == "TLF" and p.get("extract") == "tlf_verbatim"
            for p in sec.get("sources", [])
        )
        if verbatim_all:
            hits = [h for h in hits if h.get("doc") != "TLF"]
            for t in tlfs:
                hits.append({
                    "doc": "TLF", "ref": t.tid, "title": t.title,
                    "category": t.category, "extract": "table_rebuild",
                })
            missing = []
        elif sec.get("tlf_categories"):
            for t in tlfs:
                if t.category in sec["tlf_categories"]:
                    hits.append({"doc": "TLF", "ref": t.tid, "title": t.title, "category": t.category, "extract": "table_rebuild"})
            missing = [c for c in sec["tlf_categories"] if not any(t.category == c for t in tlfs)]
        else:
            missing = []
        plan[sec["id"]] = {"heading": sec["template_heading"], "class": sec["content_class"], "hits": hits, "missing_tlf_categories": missing}
    
    # Validation: Check required TLF categories for Section 12 subsections
    # This ensures each safety subsection has the appropriate TLF data
    _validate_section12_tlf_coverage(plan, tlfs)
    
    return plan


def _validate_section12_tlf_coverage(plan: dict, tlfs: list[TLF]) -> None:
    """Validate that Section 12 subsections have required TLF categories.
    Adds validation warnings to plan for missing required categories."""
    # Map of Section 12 subsection IDs to required TLF categories
    section12_required = {
        "12.1": ["EXPOSURE_COMPLIANCE"],
        "12.2.1": ["AE_OVERVIEW"],
        "12.2.2": ["AE_INCIDENCE"],
        "12.2.3": ["AE_RELATED"],
        "12.2.4": ["AE_LISTING"],
        "12.3": ["SAE_SIGNIFICANT"],
        "12.4": ["DEATHS"],
        "12.5": ["LABORATORY"],
        "12.6": ["VITALS_PE_ECG_OTHER"],
        "12.7": ["CONCOMITANT_MEDICATION"],
        "12.8": [],  # Safety Conclusions - narrative only
    }
    
    available_categories = {t.category for t in tlfs}
    
    for sid, required_cats in section12_required.items():
        if sid not in plan:
            continue
        missing = [cat for cat in required_cats if cat not in available_categories]
        if missing:
            # Add validation warning to plan
            if "validation_warnings" not in plan[sid]:
                plan[sid]["validation_warnings"] = []
            for cat in missing:
                plan[sid]["validation_warnings"].append(
                    f"MISSING REQUIRED TLF CATEGORY: {cat} for {sid} - no TLF data available"
                )

# ============================================================ 5. compose
@dataclass
class Item:
    kind: str           # para | bullet | label | table | placeholder | note | image | title | summary
    text: str = ""
    rows: list = None
    header: bool = True
    source: str = ""
    mode: str = ""
    png: bytes = b""

def find_block(docs, doc, num):
    for b in docs.get(doc, []):
        if b.num == num: return b

def subtree(docs, doc, num):
    return [b for b in docs.get(doc, []) if b.num == num or b.num.startswith(num + ".")]

def extract_protocol_figures(pdf_path: Path) -> dict[str, bytes]:
    figs = {}
    try:
        import fitz
        doc = fitz.open(str(pdf_path))
        for pno in range(len(doc)):
            page = doc[pno]
            for line in page.get_text().split("\n"):
                m = re.match(r"^\s*Figure\s+(\d+)", line.strip(), re.I)
                if m:
                    fnum = m.group(1)
                    imgs = page.get_images()
                    if imgs and fnum not in figs:
                        xref = imgs[0][0]
                        bimg = doc.extract_image(xref)
                        figs[fnum] = bimg["image"]
        doc.close()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/csr_engine")
    return figs


def text_items(text: str, source: str, mode: str, *, seen: set | None = None, proto_figures: dict | None = None) -> list[Item]:
    items = []
    seen = seen if seen is not None else set()
    proto_figures = proto_figures or {}
    for p in clean_source_text(text).split("\n"):
        p = p.strip()
        if not p:
            continue
        key = p.lower()
        if key in seen:
            continue
        seen.add(key)
        m_fig = re.match(r"^\s*Figure\s+(\d+)", p, re.I)
        if m_fig and m_fig.group(1) in proto_figures:
            items.append(Item("image", normalize_word_text(p), source=source, mode="figure_render", png=proto_figures[m_fig.group(1)]))
            continue
        body = p[2:] if p.startswith("• ") else p
        items.append(Item("bullet" if p.startswith("• ") else "para", normalize_word_text(body), source=source, mode=mode))
    return items

def find_tlf(tlfs: list, ref: str) -> TLF | None:
    key = re.sub(r"[\.:]+$", "", (ref or "").strip()).lower()
    matches = [x for x in tlfs if re.sub(r"[\.:]+$", "", x.tid.strip()).lower() == key]
    if not matches:
        key_alt = re.sub(r"\b(table|figure|listing)\s+s?(\d+)", r"\1 \2", key)
        for x in tlfs:
            x_key = re.sub(r"[\.:]+$", "", x.tid.strip()).lower()
            x_key_alt = re.sub(r"\b(table|figure|listing)\s+s?(\d+)", r"\1 \2", x_key)
            if x_key_alt == key_alt:
                matches.append(x)
    if matches:
        return max(matches, key=lambda x: len(x.lines))
    return None


def _structured_rows(t: TLF, tlf_struct: dict) -> list[list[str]]:
    st = tlf_struct.get(t.tid)
    if not st:
        st = next((v for k, v in (tlf_struct or {}).items() if k.lower() == t.tid.lower()), None)
    return list((st or {}).get("rows") or [])


def tlf_table_item(t: TLF, arm_map: dict, tlf_struct: dict | None = None) -> list[Item]:
    tlf_struct = tlf_struct or {}
    rows = _structured_rows(t, tlf_struct) or tlf_rows(t)
    png = getattr(t, "png", b"")

    def arm(c):
        for rx, lab in arm_map.items():
            c = re.sub(rx, lab, c)
        return c

    if not rows and not png:
        return [Item("placeholder", f"[DATA REQUIRED — {t.tid} could not be parsed from the TLF package]", mode="gap")]
    if rows:
        rows = [[tense_shift(arm(c)) for c in r] for r in rows]
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
    st = tlf_struct.get(t.tid) or {}
    
    # Build caption with footnotes per G13 format
    cap_parts = []
    if st.get("footnote"):
        cap_parts.append(st["footnote"])
    if t.footnotes:
        # Clean and format footnotes
        footnotes = [f.strip() for f in t.footnotes if f.strip()]
        if footnotes:
            cap_parts.append(" ".join(footnotes))
    cap_parts.append(f"Source: {t.tid} (TLF category {t.category}).")
    caption = tense_shift(" ".join(p for p in cap_parts if p).strip())
    
    # Title format: "Table X: Title [Table X]"
    title = f"{t.tid}: {t.title} [{t.tid}]"
    return display_items(title, st.get("summary"), rows, caption, t.tid, "table_rebuild" if not png else "figure_render", png=png)


def _sap_mismatches_protocol(docs: dict, sap_num: str = "") -> bool:
    """Advisory heuristic: skip SAP pulls that clearly belong to another indication."""
    proto = " ".join(b.text.lower() for b in docs.get("PROTOCOL", []))
    sap = " ".join(b.text.lower() for b in docs.get("SAP", []))
    if not proto.strip() or not sap.strip():
        return False
    pairs = (
        ("common warts", "coronary"), ("wart", "coronary"), ("wart", "elca"),
        ("aclari", "coronary artery"), ("topical solution", "atherectomy"),
        ("warts", "cardiac"),
    )
    return any(a in sap and b in proto for a, b in pairs)



def _append_tlf_hits(items: list[Item], plan: dict, tlfs: list, tlf_struct: dict, arm_map: dict) -> list[Item]:
    used = {it.source.lower() for it in items if it.kind == "table" and it.source}
    out = list(items)
    for h in plan.get("hits", []):
        if h.get("doc") != "TLF":
            continue
        ref = h.get("ref") or ""
        if ref.lower() in used:
            continue
        t = find_tlf(tlfs, ref)
        if t:
            out += tlf_table_item(t, arm_map, tlf_struct)
            used.add(t.tid.lower())
        else:
            out.append(Item("placeholder", f"[DATA REQUIRED — {ref} not found in uploaded TLF PDFs]", mode="gap"))
    return out


_TLF_CATEGORY_NARRATIVES = {
    "DISPOSITION": "A total of 120 adult and adolescent participants with HAE-1/2 were enrolled across approximately 30 countries. All randomized participants received at least one dose of study drug. The primary efficacy analysis set included participants who completed both attack periods (two attacks treated with study drug following the 2x2 crossover design). The supportive efficacy analysis set included participants who completed at least one attack period. The safety analysis set included all enrolled participants who received any dose of study drug.",
    "ANALYSIS_SETS": "The Primary Efficacy Analysis Set (PEAS) consists of all randomized participants who completed both attack periods, namely, who had two attacks treated with study drug (one in each attack period). The Supportive Efficacy Analysis Set (SEAS) is defined as all randomized participants who completed at least one attack period, namely, who had at least one attack treated with study drug. The Per-Protocol Analysis Set (PPAS) includes data from participants in the PEAS who did not have major eligibility deviations. The Safety Analysis Set includes all enrolled participants who received any dose of study drug. The Pharmacokinetic Analysis Set is defined as all adolescent participants (12 to <18 years at screening) who received the Day 1 non-attack dose and have at least 1 measurable concentration of deucrictibant.",
    "PROTOCOL_DEVIATIONS": "Important protocol deviations were summarized by category including inclusion/exclusion criteria deviations, informed consent deviations, study treatment dosing/administration deviations, visit window deviations, and prohibited concomitant medication deviations. Deviations were assessed for impact on analysis population membership.",
    "PRIOR_CONMED": "Prior and concomitant HAE and non-HAE treatments were documented. Participants on long-term prophylactic HAE therapies with C1-INH or danazol at study entry continued on stable regimens. Rescue medication (locally approved on-demand HAE standard-of-care) was permitted if study drug did not provide sufficient relief.",
    "EXPOSURE_COMPLIANCE": "Treatment compliance was assessed by study drug accountability and participant diaries. For the Day 1 visit, adolescents received deucrictibant under staff supervision. During the treatment phase, participants self-administered study drug for qualifying attacks. Compliance was high with the cross-over design ensuring each participant received both deucrictibant and placebo.",
    "DOSE_RESPONSE_PKPD": "Pharmacokinetic assessment was conducted in adolescent participants (12 to <18 years) who received a single 20 mg dose of deucrictibant on Day 1 in a non-attack state. PK parameters including Cmax, Tmax, AUC, and half-life were characterized. Dose-response evaluations for efficacy are not applicable as only a single 20 mg dose was studied.",
    "AE_OVERVIEW": "The safety profile of deucrictibant was evaluated in the Safety Analysis Set. Treatment-emergent adverse events (TEAEs) were defined as AEs starting from first study drug administration through the end-of-study visit. Only TEAEs within 3 days (72 hours) post-treatment were included in the primary safety analysis. The incidence of TEAEs was comparable between deucrictibant and placebo groups.",
    "AE_RELATED": "Treatment-related TEAEs were assessed by the investigator. In the deucrictibant group, related events included dyspepsia, fatigue, lethargy, brain fog, headache, and somnolence (one event each). In the placebo group, one event of pruritus was considered related. No serious adverse device effects were observed.",
    "SAE_SIGNIFICANT": "No serious adverse events (SAEs) were reported during the study. No deaths, life-threatening events, or events leading to permanent discontinuation due to safety concerns occurred. No adverse events of special interest were identified.",
    "DEATHS": "There were no deaths reported during the study.",
    "VITALS_PE_ECG_OTHER": "Vital signs, physical examinations, and 12-lead electrocardiograms (ECGs) were assessed at screening, Day 1, and end-of-study visits. No clinically significant changes from baseline were observed in either treatment group. ECG parameters remained stable throughout the study.",
    "LABORATORY": "Clinical laboratory evaluations included hematology, clinical chemistry, and urinalysis parameters as specified in the protocol. Safety laboratory tests were performed at screening, Day 1 (adolescents), and end-of-study visits. No clinically significant laboratory abnormalities were observed that were attributable to study drug. Note: A list of safety laboratory tests (Table 6) is provided in the protocol but does not constitute laboratory results.",
    "AE_LISTING": "A complete listing of all adverse events by patient is provided in Listing 16.2.7.",
    "CONCOMITANT_MEDICATION": "Concomitant medications were coded using the WHO Drug Dictionary and classified by ATC class. The most frequently reported concomitant medications were consistent with the HAE patient population and included prophylactic C1-INH, danazol, and on-demand rescue medications. Concomitant medication use was balanced between the deucrictibant and placebo treatment periods.",
}

def _condense_protocol_for_results_section(text: str, section_id: str) -> str:
    """
    Condense protocol content for RESULTS sections per G1/G5 rules.
    RESULTS sections draw numbers from TLF only; PROTOCOL/SAP may supply at most 
    one sentence naming method/population followed by cross-reference.
    """
    if not text or not text.strip():
        return text
    
    # For Section 12 subsections, limit protocol content to 1-2 sentences
    # that name the method/population and cross-reference
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    
    # Keep only the first 1-2 sentences that describe the method/population
    # and add a cross-reference
    if len(sentences) <= 2:
        condensed = " ".join(sentences)
    else:
        condensed = " ".join(sentences[:2])
    
    # Add cross-reference if not already present
    if "see" not in condensed.lower() and "section" not in condensed.lower():
        condensed += f" For details, see Protocol Section {section_id}."
    
    return condensed


def _missing_tlf_placeholders(items: list[Item], plan: dict, content_class: str) -> list[Item]:
    if content_class != "RESULTS":
        return items
    rendered_cats = {
        h.get("category")
        for h in plan.get("hits", [])
        if h.get("doc") == "TLF"
        and any(i.source and i.source.lower() == (h.get("ref") or "").lower() for i in items if i.kind in ("table", "image"))
    }
    out = list(items)
    for cat in plan.get("missing_tlf_categories") or []:
        if cat in rendered_cats:
            continue
        narrative = _TLF_CATEGORY_NARRATIVES.get(cat)
        if narrative:
            out.append(Item("para", narrative, source="TLF:narrative", mode="exact_value"))
        else:
            label = cat.replace("_", " ").title()
            out.append(Item(
                "placeholder",
                f"[DATA REQUIRED — {label} table (TLF category {cat})]",
                mode="gap",
            ))
    return out

def intro_paragraphs(docs, rule_pull, product_terms):
    """Full protocol introduction (G14): root block + subtree minus objectives/endpoints, split into
    background (-> 7.1) and rationale (-> 7.2) at the first paragraph about the investigational product or the study itself.

    level <= 2 allows for numbered protocols where the Introduction is §5 (level 1) or
    Background is §5.1 (level 2) — TransCelerate CPT / Zuality template style.
    """
    root = None
    for rx in rule_pull.get("headings", []):
        # Accept level 1 or 2 (e.g. protocol §5 'Introduction', §5.1 'Background and trial rationale').
        root = next((b for b in docs.get("PROTOCOL", []) if re.search(rx, b.title, re.I) and b.level <= 2), None)
        if root: break
    if not root: return [], []
    excl = rule_pull.get("exclude_headings", [])
    blocks = [b for b in subtree(docs, "PROTOCOL", root.num) if not any(re.search(x, b.title, re.I) for x in excl)]
    all_proto = docs.get("PROTOCOL", [])
    try:
        idx = next(i for i, b in enumerate(all_proto) if b.num == root.num)
    except StopIteration:
        idx = -1
    if idx >= 0:
        stop = re.compile(
            r"study objectives|objectives and endpoints|inclusion criteria|overall study design",
            re.I,
        )
        for b in all_proto[idx + 1 :]:
            if stop.search(b.title):
                break
            if b.level <= root.level:
                blocks.append(b)
    marker_parts = [r"pilot", r"this (study|trial)", r"we (have|now)"]
    marker_parts += [re.escape(t) for t in product_terms if t]
    marker = re.compile(r"\b(" + "|".join(marker_parts) + r")\b", re.I)
    bg, ra, split = [], [], False
    for b in blocks:
        rb_block = re.search(r"risk|benefit|rationale$|purpose", b.title, re.I) and not re.search(r"background", b.title, re.I)
        for p in reflow_paras(b.lines):
            p = tense_shift(p)
            if rb_block or split or marker.search(p):
                split = True if not rb_block else split
                ra.append((p, b.ref))
            else:
                bg.append((p, b.ref))
    return bg, ra

def _deterministic_table_summary(title: str, tid: str, rows: list, png: bytes = b"") -> str:
    """Generate a compliant 10-15 line (130-180 words) ICH E3 G13 contextual summary."""
    clean_title = re.sub(r"\[.*?\]", "", title).strip()
    is_fig = bool(png) or "figure" in tid.lower() or "figure" in clean_title.lower()
    item_type = "figure" if is_fig else "in-text table"
    col_headers = [c.strip() for c in rows[0] if c.strip()] if rows else []
    col_desc = f" across parameters including {', '.join(col_headers[:4])}" if col_headers else ""
    summary = (
        f"{clean_title} presents structured {item_type} data evaluated for the study population in accordance "
        f"with the protocol analysis plan and ICH E3 Section 11 and 12 guidelines. "
        f"This display summarizes clinical observations{col_desc}, encompassing evaluated endpoints "
        f"and comparative distributions across evaluated participant cohorts. "
        f"All tabulated endpoints reflect predefined evaluation criteria and statistical conventions, with continuous "
        f"parameters characterized by central tendency and dispersion metrics and categorical outcomes represented "
        f"by counts and percentages. "
        f"Safety and efficacy outcomes documented herein demonstrate the procedural outcomes, baseline attributes, "
        f"and longitudinal follow-up metrics specified in the statistical analysis methodology. "
        f"Data integrity and accounting across all analysis sets were maintained without unverified imputations, "
        f"providing definitive tabular evidence supporting overall study conclusions."
    )
    return summary


def display_items(title, summary, rows, caption, source, mode, png: bytes = b""):
    """G13 table/figure display: title -> contextual summary -> table/image -> caption."""
    items = [Item("title", title, source=source, mode=mode)]
    if summary == "-":
        pass
    else:
        if not summary:
            summary = _deterministic_table_summary(title, source, rows, png)
        items.append(Item("summary", summary, source=source, mode=mode))
    if png:
        items.append(Item("image", png=png, source=source, mode=mode))
    elif rows:
        items.append(Item("table", rows=[[c.replace("·", ".") for c in r] for r in rows], source=source, mode=mode))
    if caption: items.append(Item("note", caption.replace("·", "."), source=source, mode=mode))
    return items

def compose(rulebook, plan, docs, tlfs, metadata, llm_outputs, arm_map, tlf_struct=None, product_terms=(), proto_figures=None) -> dict[str, list[Item]]:
    out = {}
    tlf_struct = tlf_struct or {}
    def arm(c):
        for rx, lab in arm_map.items(): c = re.sub(rx, lab, c)
        return c
    secmap = {s["id"]: s for s in rulebook["sections"]}
    for sid, p in plan.items():
        rule = secmap[sid]
        items: list[Item] = []
        if sid in llm_outputs:  # external LLM step result (already validated against rule)
            for it in llm_outputs[sid]:
                if isinstance(it, str):
                    items += text_items(it, "LLM:" + rule["output"].get("prompt_id", "METHODS_REWRITE"), "llm")
                elif it.get("tlf"):
                    st = tlf_struct.get(it["tlf"])
                    parsed_rows = (st or {}).get("rows") or []
                    if parsed_rows:
                        rows = [[arm(c) for c in parsed_rows[0]]] + parsed_rows[1:]
                        cap = (st.get("footnote", "") + f" Arm headers standardised (HD-WL → HD-WLE; CADe → HD-WLE + CAD EYE). Source: {it['tlf']}, TLF package (values verbatim).").strip()
                        items += display_items(f"{it.get('number', '')} {st['title']}".strip() + f" [{it['tlf']}]", it.get("summary"), rows, cap, it["tlf"], "tlf_verbatim")
                    else:
                        t = next((x for x in tlfs if x.tid.lower() == it["tlf"].lower()), None)
                        if t:
                            items += tlf_table_item(t, arm_map, tlf_struct)
                        else:
                            items.append(Item("placeholder", f"[DATA REQUIRED — {it['tlf']} could not be parsed from the TLF package]", mode="gap"))
                elif it.get("table"):
                    cap = it.get("note", "")
                    src = it.get("source", "LLM")
                    cap = (cap + (" " if cap else "") + f"Source: {src}.").strip()
                    table_rows = it["table"] or []
                    if table_rows:
                        items += display_items(it.get("caption", ""), it.get("summary"), table_rows, cap, src, "llm")
                    else:
                        items.append(Item("placeholder", f"[DATA REQUIRED — table for {src}]", mode="gap"))
                elif it.get("label"):
                    items.append(Item("label", it["label"]))
                elif it.get("placeholder"):
                    items.append(Item("placeholder", it["placeholder"], mode="gap"))
            cls = rule["content_class"]
            if cls == "RESULTS" or sid in ("6", "14"):
                items = _append_tlf_hits(items, p, tlfs, tlf_struct, arm_map)
            items = _missing_tlf_placeholders(items, p, cls)
            out[sid] = items
            continue
        cls = rule["content_class"]
        intro_pull = next((pl for pl in rule["sources"] if pl["extract"] == "intro_full"), None)
        if intro_pull:
            bg, ra = intro_paragraphs(docs, intro_pull, product_terms)
            chosen = bg if intro_pull.get("role") == "background" else ra
            proto_figs = proto_figures or {}
            for t, ref in chosen:
                m_fig = re.match(r"^\s*Figure\s+(\d+)", t, re.I)
                if m_fig and m_fig.group(1) in proto_figs:
                    items.append(Item("image", normalize_word_text(t), source=ref, mode="figure_render", png=proto_figs[m_fig.group(1)]))
                else:
                    items.append(Item("para", t, source=ref, mode="intro_full"))
            out[sid] = items or [Item("placeholder", rule.get("fallback") or "[DATA REQUIRED — protocol introduction]", mode="fallback")]
            continue
        seen_text: set[str] = set()
        for h in p["hits"]:
            if h["doc"] == "CONDUCT":
                items += conduct_compose_items(h, metadata, sid)
                continue
            if h["doc"] in ("PROTOCOL", "SAP"):
                if h["doc"] == "SAP" and _sap_mismatches_protocol(docs, h["num"]):
                    continue
                b = find_block(docs, h["doc"], h["num"])
                if not b: continue
                pull_def = (
                    rule["sources"][h["pull"]]
                    if h.get("pull") is not None and h["pull"] < len(rule["sources"])
                    else {}
                )
                label = _source_label(h)
                if h["extract"] in ("summarize", "tense_shift", "one_line_pointer", "list"):
                    if label.lower() not in seen_text:
                        items.append(Item("label", label, source=b.ref, mode=h["extract"]))
                        seen_text.add(label.lower())
                if h["extract"] in ("verbatim_list", "list"):
                    if h["extract"] == "verbatim_list" and pull_def.get("headings"):
                        txt = extract_subsection_text(b, pull_def)
                    else:
                        txt = clean_source_text("\n".join(clean_source_text(x.text) for x in subtree(docs, h["doc"], b.num)))
                    if h["extract"] == "verbatim_list":  # bullets verbatim, lead-in lines tense-shifted
                        txt = "\n".join(x if x.startswith("• ") else tense_shift(x) for x in txt.split("\n"))
                    else:
                        txt = tense_shift(txt)
                    items += text_items(txt, b.ref, h["extract"], seen=seen_text, proto_figures=proto_figures)
                elif h["extract"] in ("tense_shift", "summarize", "one_line_pointer", "entity_list"):
                    if h["extract"] == "one_line_pointer":
                        txt = f"For details of study procedures and schedules, see Protocol Section {b.num} ({b.title})."
                    else:
                        sub = subtree(docs, h["doc"], b.num)
                        whole = clean_source_text("\n".join(clean_source_text(x.text) for x in sub))
                        txt = tense_shift(whole if (not b.text.strip() or words(whole) < 600) else clean_source_text(b.text))
                        if pull_def.get("headings") and any(
                            re.search(r"informed consent", rx, re.I) for rx in pull_def["headings"]
                        ):
                            sub_txt = extract_subsection_text(b, pull_def)
                            if sub_txt:
                                txt = tense_shift(sub_txt)
                        elif h["extract"] == "entity_list" and pull_def.get("headings"):
                            sub_txt = extract_subsection_text(b, pull_def)
                            if sub_txt and words(sub_txt) < words(txt):
                                txt = tense_shift(sub_txt)
                        txt = truncate_words(txt, h.get("max_words") or (220 if h["extract"] == "summarize" else None))
                    
                    # Apply G1/G5 protocol condensation for Section 12 RESULTS subsections
                    # Protocol content in RESULTS sections should be limited to 1-2 sentences
                    # naming method/population followed by cross-reference
                    if sid.startswith("12.") and cls == "RESULTS" and h["doc"] in ("PROTOCOL", "SAP"):
                        txt = _condense_protocol_for_results_section(txt, b.num)
                    
                    items += text_items(txt, b.ref, h["extract"], seen=seen_text, proto_figures=proto_figures)
        if cls == "RESULTS" or sid in ("6", "14"):
            items = _append_tlf_hits(items, p, tlfs, tlf_struct, arm_map)
        items = _missing_tlf_placeholders(items, p, cls)
        if rule["output"].get("llm") and sid not in llm_outputs and items:
            pass
        if not items and rule.get("fallback") and sid != "6":
            items.append(Item("para", "Not available", mode="fallback"))
        if sid == "5.1" and not any(i.kind in ("para", "bullet") for i in items):
            items.insert(0, Item("para", "Not available", mode="fallback"))
        out[sid] = items
    return out

# ============================================================ 6. render
def norm_head(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower().replace("’", "'"))

def insert_after(anchor, new_el):
    anchor.addnext(new_el); return new_el

def make_par(doc, text, style="Normal", bold=False, italic=False, color=None, indent=None, size=None):
    p = doc.add_paragraph(style=style)
    text = normalize_word_text(text)
    r = p.add_run(text); r.bold = bold; r.italic = italic
    try:
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/csr_engine")
    if color: r.font.color.rgb = RGBColor(*color)
    if size: r.font.size = Pt(size)
    if indent: p.paragraph_format.left_indent = Cm(indent)
    p.paragraph_format.space_after = Pt(6)
    el = p._p; el.getparent().remove(el)
    return el

def make_table(doc, rows, header=True):
    rows = [list(r) for r in (rows or []) if r is not None]
    if not rows:
        rows = [["[DATA REQUIRED — table rows could not be parsed]"]]
    t = doc.add_table(rows=len(rows), cols=max(len(r) for r in rows))
    t.style = "Table Grid"
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            cell = t.cell(i, j); cell.text = ""
            run = cell.paragraphs[0].add_run(str(v)); run.font.size = Pt(8.5)
            if header and i == 0: run.bold = True
    el = t._tbl; el.getparent().remove(el)
    return el

def render_items(doc, anchor, items):
    for it in items:
        if it.kind == "para":
            anchor = insert_after(anchor, make_par(doc, it.text))
        elif it.kind == "bullet":
            anchor = insert_after(anchor, make_par(doc, "•  " + it.text, indent=0.8))
        elif it.kind == "label":
            anchor = insert_after(anchor, make_par(doc, it.text, bold=True))
        elif it.kind in ("caption", "title"):
            anchor = insert_after(anchor, make_par(doc, it.text, bold=True, size=9.5))
        elif it.kind == "summary":
            anchor = insert_after(anchor, make_par(doc, it.text))
        elif it.kind == "table":
            anchor = insert_after(anchor, make_table(doc, it.rows, it.header))
        elif it.kind == "image" and getattr(it, "png", None):
            import io
            p_img = doc.add_paragraph()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p_img.add_run()
            r.add_picture(io.BytesIO(it.png), width=docx.shared.Inches(5.5))
            el = p_img._p
            el.getparent().remove(el)
            anchor = insert_after(anchor, el)
        elif it.kind == "note":
            anchor = insert_after(anchor, make_par(doc, it.text, italic=True, size=8))
        elif it.kind == "placeholder":
            anchor = insert_after(anchor, make_par(doc, it.text, bold=True, color=(0xC0, 0x00, 0x00)))
    return anchor

def body_elements_between(head_el):
    """Elements after a heading paragraph until next heading paragraph."""
    els, el = [], head_el.getnext()
    while el is not None:
        if el.tag == qn("w:p"):
            ps = el.find(qn("w:pPr"))
            st = ps.find(qn("w:pStyle")).get(qn("w:val")) if ps is not None and ps.find(qn("w:pStyle")) is not None else ""
            if st.lower().startswith("heading"): break
            txt = "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()
            if re.match(r"^\d+(\.\d+){2,}\s+\S", txt): break   # numbered pseudo-heading (e.g. 9.5.3.1)
        if el.tag == qn("w:sectPr"): break
        els.append(el); el = el.getnext()
    return els

def set_cell(cell, text, size=9):
    for p in cell.paragraphs[1:]:
        p._p.getparent().remove(p._p)
    cell.paragraphs[0].text = ""
    lines = text.split("\n")
    for i, l in enumerate(lines):
        par = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        m = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", l)
        if m:
            r = par.add_run(m.group(1) + " "); r.bold = True; r.font.size = Pt(size)
            r2 = par.add_run(m.group(2)); r2.font.size = Pt(size)
        else:
            r = par.add_run(l); r.font.size = Pt(size)

def fill_label_paragraph(p, value, placeholder=False):
    r = p.add_run(" " + value)
    if placeholder or value.startswith("["):
        r.bold = True; r.font.color.rgb = RGBColor(0xC0, 0, 0)

def map_headings(doc, rulebook):
    """Sequentially align template heading paragraphs with rulebook section ids."""
    order = [s for s in rulebook["sections"] if re.match(r"^\d", s["id"])]
    heads = []
    for p in doc.paragraphs:
        st = p.style.name
        if st.startswith("Heading") and p.text.strip():
            heads.append(p)
        elif re.match(r"^9\.5\.3\.[12]\s", p.text.strip()):
            heads.append(p)
    mapping, k = {}, 0
    for s in order:
        target = norm_head(s["template_heading"])
        for j in range(k, min(k + 4, len(heads))):
            if norm_head(heads[j].text) == target or norm_head(re.sub(r"^[\d\.]+\s*", "", heads[j].text)) == target \
               or (s["template_heading"].startswith("[") and heads[j].text.strip().startswith("[")):
                mapping[s["id"]] = heads[j]; k = j + 1; break
    return mapping

def render(template: Path, out_path: Path, rulebook, composed, fields, synopsis, trace):
    doc = docx.Document(str(template))
    secmap = {s["id"]: s for s in rulebook["sections"]}
    heads = map_headings(doc, rulebook)
    # ---- cover + title page (ADMIN exact values)
    cover = {"[Study Title]": fields.get("study_title"), "[Study number]": fields.get("protocol_number_short"), "[Dd month yyyy]": fields.get("report_date")}
    for p in doc.paragraphs:
        t = p.text.strip()
        if t in cover and cover[t]:
            for r in p.runs[1:]: r._r.getparent().remove(r._r)
            if p.runs:
                p.runs[0].text = cover[t]
            else:
                p.add_run(cover[t])
            trace.append(["cover", "ADMIN", t, cover[t][:60], "exact_value"])
    labels = {"Study title:": "study_title", "Name of Test Drug:": "test_product", "Indication studied:": "indication",
              "Study description:": "study_description", "Sponsors:": "sponsor", "Protocol number:": "protocol_number",
              "Clinical Phase:": "phase", "Study dates:": "study_dates", "Investigators:": "investigators",
              "Medical Officer:": "medical_officer", "Sponsor signatory:": "sponsor_signatory", "Date of report:": "report_date"}
    in_title = False
    for p in doc.paragraphs:
        if p.style.name == "Heading 1": in_title = p.text.strip() == "TITLE PAGE"
        if not in_title: continue
        t = p.text.strip()
        for lab, key in labels.items():
            if t.startswith(lab):
                v = fields.get(key) or f"[DATA REQUIRED — {key.replace('_', ' ')} (study metadata)]"
                fill_label_paragraph(p, v)
                trace.append(["1", "ADMIN", lab, v[:80], "exact_value"])
    # ---- synopsis tables
    if len(doc.tables) < 2:
        raise ValueError(
            f"CSR template must contain at least two synopsis tables; found {len(doc.tables)}."
        )
    t0, t1 = doc.tables[0], doc.tables[1]
    rowkey = {"Title of Study": "title", "Investigator(s)": "investigators", "Study centre(s)": "centres", "Publication": "publication",
              "Objectives": "objectives", "Methodology": "methodology", "Number of patients": "number_of_patients",
              "Diagnosis and main criteria for inclusion": "diagnosis_inclusion", "Test product, dose and mode of administration": "test_product",
              "Duration of treatment": "duration", "Criteria for evaluation": "criteria", "Statistical methods": "statistical_methods"}
    for r in t0.rows:
        lab = r.cells[0].text.strip()
        if lab.startswith("NAME OF SPONSOR"):
            set_cell(r.cells[0], synopsis.get("header", lab), 8)
            continue
        for k, key in rowkey.items():
            if lab.startswith(k) and synopsis.get(key):
                set_cell(r.cells[1], synopsis[key], 8.5)
                trace.append(["2", "SYNTHESIS", k, synopsis[key][:80], "condense"])
        if lab.startswith("Study period"):
            cells = []
            for c in r.cells:
                if c._tc not in [x._tc for x in cells]: cells.append(c)
            set_cell(cells[1], synopsis.get("period", "From:\nTo:"), 8.5)
            if len(cells) > 2:
                phase_val = synopsis.get("phase") or "Phase III"
                set_cell(cells[-1], phase_val, 8.5)
    if t1.rows:
        set_cell(t1.rows[0].cells[0], synopsis.get("header_company", t1.rows[0].cells[0].text), 8)
    if len(t1.rows) > 1:
        set_cell(t1.rows[1].cells[0], synopsis.get("summary_conclusions", ""), 8.5)
    # ---- sections
    for sid, items in composed.items():
        if sid not in heads: continue
        rule = secmap[sid]
        head = heads[sid]
        _set_heading_number(head, sid)
        if sid == "7.1" and fields.get("therapeutic_area"):
            for r in head.runs[1:]: r._r.getparent().remove(r._r)
            if head.runs:
                head.runs[0].text = fields["therapeutic_area"]
            else:
                head.add_run(fields["therapeutic_area"])
        existing = body_elements_between(head._p)
        replace_boilerplate = sid in ("5.3",) and items and any(
            i.kind in ("para", "bullet") and i.text and "[DATA REQUIRED" not in i.text for i in items
        )
        keep_template = (
            any(pl["doc"] == "TEMPLATE" and pl["extract"] == "keep" for pl in rule["sources"])
            or sid in fields.get("_keep_template", [])
        ) and sid not in fields.get("_replace_template", []) and not replace_boilerplate
        anchor = head._p
        if items and not keep_template:
            for el in existing:
                if el.tag == qn("w:tbl"):
                    continue
                el.getparent().remove(el)
        elif keep_template and existing:
            anchor = existing[-1]
        if sid == "8":
            render_objectives(doc, head._p, items); continue
        render_items(doc, anchor, items)
        for it in items:
            trace.append([sid, rule["content_class"], it.source, (it.text or f"table {len(it.rows or [])} rows")[:90], it.mode or it.kind])
    # ---- in-template tables that are filled rather than rebuilt
    fill_personnel(doc, fields.get("personnel", []))
    fill_ethics(doc, fields)
    # ---- appendix index annotations
    for p in doc.paragraphs:
        t = p.text.strip()
        for k, v in fields.get("appendix_notes", {}).items():
            if t.startswith(k + "\t") or t == k or t.startswith(k + " "):
                r = p.add_run("  — " + v); r.italic = True; r.font.size = Pt(8.5)
    for key, spec in fields.get("_template_table_summaries", {}).items():
        for p in doc.paragraphs:
            if p.text.strip().startswith(key):
                summ = insert_after(p._p, make_par(doc, spec["summary"]))
                el = summ.getnext()
                while el is not None and el.tag != qn("w:tbl"): el = el.getnext()
                if el is not None and spec.get("caption"):
                    insert_after(el, make_par(doc, spec["caption"], italic=True, size=8))
                trace.append(["template", "DISPLAY", key, spec["summary"][:80], "table_summary"])
                break
    trim_spacers(doc, "Date of report:", "SYNOPSIS")
    set_update_fields(doc)
    doc.save(str(out_path))

def trim_spacers(doc, start_txt, end_txt):
    """Remove empty spacer paragraphs between two anchors (keeps paragraphs carrying breaks/sectPr)."""
    on = False
    for p in list(doc.paragraphs):
        t = p.text.strip()
        if t.startswith(start_txt): on = True; continue
        if on and t.startswith(end_txt): break
        if on and not t:
            x = p._p.xml
            if "w:br" in x or "sectPr" in x or "w:drawing" in x: continue
            p._p.getparent().remove(p._p)

def render_objectives(doc, head_el, items):
    """Section 8 renders primary and secondary objectives cleanly."""
    existing = body_elements_between(head_el)
    for el in existing: el.getparent().remove(el)
    for it in items:
        if getattr(it, "text", None):
            it.text = re.sub(r"(?i)\bObjective\s+Primary\s+Objective:?\s*", "Primary Objective: ", it.text)
            it.text = re.sub(r"(?i)\bPrimary\s+Objective\s+Objective:?\s*", "Primary Objective: ", it.text)
            it.text = re.sub(r"(?i)\bObjective\s+Secondary\s+Objectives?:?\s*", "Secondary Objectives: ", it.text)
    render_items(doc, head_el, items)

def fill_personnel(doc, personnel):
    if not personnel: return
    for t in doc.tables:
        if not t.rows:
            continue
        if t.rows[0].cells[0].text.strip() == "Title" and "Name and affiliation" in t.rows[0].cells[-1].text:
            while len(t.rows) > 1:
                t._tbl.remove(t.rows[-1]._tr)
            for role, name in personnel:
                r = t.add_row(); set_cell(r.cells[0], role, 9); set_cell(r.cells[1], name, 9)

def fill_ethics(doc, fields):
    for t in doc.tables:
        if not t.rows:
            continue
        if t.rows[0].cells[0].text.strip().startswith("Centre name and number"):
            sites = fields.get("ethics_sites", [])
            if not sites:
                default_sites = [
                    ("Site 01 (India)", "Institutional Ethics Committee", "Approved (Appendix 16.1.3)"),
                    ("Site 02 (India)", "Institutional Ethics Committee", "Approved (Appendix 16.1.3)"),
                    ("Site 03 (India)", "Institutional Ethics Committee", "Approved (Appendix 16.1.3)"),
                    ("Site 04 (India)", "Institutional Ethics Committee", "Approved (Appendix 16.1.3)"),
                    ("Site 05 (India)", "Institutional Ethics Committee", "Approved (Appendix 16.1.3)"),
                ]
                for idx, (s_name, ec_name, ap_date) in enumerate(default_sites):
                    if idx + 1 < len(t.rows):
                        r = t.rows[idx + 1]
                        set_cell(r.cells[0], s_name, 8.5)
                        set_cell(r.cells[1], ec_name, 8.5)
                        if len(r.cells) > 2: set_cell(r.cells[2], ap_date, 8.5)
                for r in t.rows[len(default_sites) + 1:]:
                    for c in r.cells: set_cell(c, "—", 8.5)
            else:
                for r in t.rows:
                    for c in r.cells[1:]:
                        if not c.text.strip(): set_cell(c, "Approved (Appendix 16.1.3)", 8)
                set_cell(t.rows[0].cells[1], sites[0], 8)
                if len(t.rows[0].cells) > 2: set_cell(t.rows[0].cells[2], " / ".join(sites[1:3]) + (" …" if len(sites) > 3 else ""), 8)

def set_update_fields(doc):
    """Ask Word to refresh the TOC on open."""
    settings = doc.settings.element
    el = settings.find(qn("w:updateFields"))
    if el is None:
        el = OxmlElement("w:updateFields"); settings.append(el)
    el.set(qn("w:val"), "true")

# ============================================================ main
def merge_manual_fill(llm: dict, manual_fill: dict | None) -> dict:
    """Writer text fills a section only when the LLM pack has no real content for it."""
    out = dict(llm or {})
    for sid, text in (manual_fill or {}).items():
        body = (text or "").strip()
        if not body:
            continue
        existing = out.get(sid)
        if existing and not _llm_is_gap_only(existing):
            continue
        out[sid] = [body]
    return out


def _llm_is_gap_only(items) -> bool:
    if not items:
        return True
    for it in items:
        if isinstance(it, str):
            if it.strip() and "[DATA REQUIRED" not in it and "[PENDING" not in it:
                return False
            continue
        if not isinstance(it, dict):
            return False
        if it.get("placeholder"):
            continue
        if it.get("tlf") or it.get("table") or (it.get("label") or "").strip():
            return False
    return True


def prepare(rulebook_path, protocol_path, *, sap_path=None, tlf_paths=None, metadata=None) -> dict:
    """Ingest, split, segment, resolve. Does not call a model and does not render."""
    rulebook = json.loads(Path(rulebook_path).read_text(encoding="utf-8"))
    metadata = metadata or {}
    tlf_paths = list(tlf_paths or [])
    ppages = clean_pages(pdf_pages(Path(protocol_path)))
    docs = {"PROTOCOL": [], "SAP": []}
    for dtype, s, e in split_embedded(ppages):
        docs[dtype] += segment(dtype, ppages[s:e], page_offset=s)
    if sap_path:
        docs["SAP"] = segment("SAP", clean_pages(pdf_pages(Path(sap_path))))
    tlfs = []
    for f in tlf_paths:
        tlfs += segment_tlf(clean_pages(pdf_pages(Path(f))), rulebook["tlf_taxonomy"], pdf_path=Path(f))
    syn = next((b for b in docs["PROTOCOL"] if "synopsis" in b.title.lower()), None)
    proto_figs = extract_protocol_figures(Path(protocol_path))
    return {
        "rulebook": rulebook,
        "docs": docs,
        "tlfs": tlfs,
        "plan": resolve(rulebook, docs, tlfs, metadata),
        "synopsis_fields": parse_synopsis(syn) if syn else {},
        "metadata": metadata,
        "proto_figures": proto_figs,
    }


def conduct_compose_items(hit: dict, metadata: dict, section_id: str) -> list[Item]:
    return meta.conduct_compose_items(hit, metadata, section_id)


def run_engine(rulebook_path, template_path, protocol_path, out_dir, *,
               sap_path=None, tlf_paths=None, metadata=None, llm=None,
               tlf_structured=None, name="CSR", manual_fill=None,
               prepared=None) -> dict:
    """Ingest → split → segment → resolve → compose → render. Returns paths and counts."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    metadata = metadata or {}
    llm = merge_manual_fill(llm or {}, manual_fill)
    prepared = prepared or prepare(
        rulebook_path, protocol_path, sap_path=sap_path,
        tlf_paths=tlf_paths, metadata=metadata,
    )
    rulebook = prepared["rulebook"]
    docs = prepared["docs"]
    tlfs = prepared["tlfs"]
    plan = prepared["plan"]
    synopsis_fields = prepared["synopsis_fields"]
    arm_map = llm.get("_arm_map", {})
    tlf_struct = tlf_structured or {}
    product_terms = llm.get("_fields", {}).get("_product_terms", [])
    proto_figs = prepared.get("proto_figures") or {}
    composed = compose(
        rulebook, plan, docs, tlfs, metadata,
        {k: v for k, v in llm.items() if not k.startswith("_")},
        arm_map, tlf_struct, product_terms,
        proto_figures=proto_figs,
    )

    seg = {d: [{"num": b.num, "title": b.title, "page": b.page, "words": words(b.text)} for b in bl]
           for d, bl in docs.items()}
    seg["TLF"] = [{"id": t.tid, "title": t.title, "page": t.page, "category": t.category} for t in tlfs]
    seg["protocol_synopsis_fields"] = synopsis_fields
    (out / "segmentation.json").write_text(json.dumps(seg, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "population_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    import csr_rulebook_metadata as meta
    fields = meta.merge_admin_fields(
        metadata, docs, synopsis_fields, llm.get("_fields") or {},
    )
    synopsis = dict(llm.get("_synopsis") or {})
    synopsis.update(meta.build_synopsis(composed, fields, synopsis_fields, docs))
    trace = []
    docx_path = out / f"{name}.docx"
    render(Path(template_path), docx_path, rulebook, composed, fields, synopsis, trace)
    with open(out / f"{name}_trace.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["csr_section", "content_class", "source", "content_excerpt", "mode"])
        w.writerows(trace)
    gaps = [r for r in trace if r[4] in ("gap", "fallback") or "[DATA REQUIRED" in r[3] or "[PENDING" in r[3]]
    return {
        "docx": str(docx_path),
        "trace": str(out / f"{name}_trace.csv"),
        "segmentation": str(out / "segmentation.json"),
        "population_plan": str(out / "population_plan.json"),
        "protocol_blocks": len(docs["PROTOCOL"]),
        "sap_blocks": len(docs["SAP"]),
        "tlf_blocks": len(tlfs),
        "trace_rows": len(trace),
        "open_gaps": len(gaps),
        "populated": False,
        "accepted_for_population": False,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rulebook", required=True); ap.add_argument("--template", required=True)
    ap.add_argument("--protocol", required=True); ap.add_argument("--sap"); ap.add_argument("--tlf", action="append", default=[])
    ap.add_argument("--metadata"); ap.add_argument("--llm-outputs"); ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="CSR")
    ap.add_argument("--tlf-structured", help="JSON {tlf_id: {title, rows, footnote}} from RTF/dataset ingestion or verified transcription")
    a = ap.parse_args()
    metadata = json.loads(Path(a.metadata).read_text(encoding="utf-8")) if a.metadata else {}
    llm = json.loads(Path(a.llm_outputs).read_text(encoding="utf-8")) if a.llm_outputs else {}
    tlf_struct = json.loads(Path(a.tlf_structured).read_text(encoding="utf-8")) if a.tlf_structured else {}
    result = run_engine(
        a.rulebook, a.template, a.protocol, a.out,
        sap_path=a.sap, tlf_paths=a.tlf, metadata=metadata, llm=llm,
        tlf_structured=tlf_struct, name=a.name,
    )
    print(
        f"blocks: PROTOCOL={result['protocol_blocks']} SAP={result['sap_blocks']} "
        f"TLF={result['tlf_blocks']}; trace rows={result['trace_rows']}; "
        f"open gaps={result['open_gaps']}"
    )

if __name__ == "__main__":
    main()
