"""Generic CSR Figure Explanation Engine.

For every figure extracted from the source documents (protocol + TLF), this:
  1. collects the figure image with its "Figure N" caption, source document and page,
  2. classifies the figure TYPE from its caption/context (no hardcoded study terms),
  3. generates an independent, figure-specific 1-2 paragraph explanation, grounded ONLY in
     the caption + surrounding text (never inventing numbers, endpoints, or conclusions),
     with a conservative deterministic fallback when the LLM is unavailable.

The result is a list of FigureItem, rendered under CSR §14 AFTER the tables by csr_export.

Nothing here is study-specific: figure numbers, captions, types and wording are all derived
from the source at run time. Mirrors the LLM plumbing used by csr_builder (the pre-patch
gateway via pip_bridge), so it works whatever provider is configured.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from csr_exc import swallow


def _figure_render_dpi() -> int:
    """DPI for vector re-renders (SoA uses 200; default matches for crisp CSR figures)."""
    try:
        n = int(os.environ.get("CSR_FIGURE_DPI", "200"))
    except ValueError:
        n = 200
    return max(144, min(n, 320))


def _normalize_figure_bytes(data: bytes) -> bytes:
    """Ensure Word-friendly PNG (preserve native embedded JPEG quality when possible)."""
    if not data:
        return b""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data
    try:
        from io import BytesIO

        from PIL import Image

        img = Image.open(BytesIO(data))
        img.load()
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        out = BytesIO()
        img.save(out, format="PNG", compress_level=3)
        return out.getvalue()
    except Exception:
        return data


def _trim_trailing_protocol_section(png: bytes) -> bytes:
    """On full-page figure SCANS, drop a following protocol subsection baked into the same
    raster (e.g. '6.1.1 Schedule of Events' under Figure 1). Vector pages with a text layer
    are cropped by heading logic instead; this handles the no-text-layer scan case."""
    if not png:
        return png
    if os.environ.get("CSR_FIGURE_TRIM_SECTION", "1").strip().lower() in (
            "0", "false", "no", "off"):
        return png
    try:
        from io import BytesIO

        import numpy as np
        from PIL import Image
    except Exception:
        return png
    try:
        im = Image.open(BytesIO(png))
        im.load()
        gray = np.asarray(im.convert("L"))
        h = int(gray.shape[0])
        if h < 400:
            return png
        row = (gray < 240).mean(axis=1)
        k = max(5, h // 300)
        smooth = np.convolve(row, np.ones(k, dtype=np.float64) / k, mode="same")
        # Only inspect the bottom band for protocol footer / "6.1.1 Schedule…" bleed.
        # Scanning from mid-page (0.48h) mis-detects horizontal whitespace inside trial-design
        # flowcharts and crops the figure in half.
        y0 = int(h * 0.72)
        gaps: list[tuple[int, int]] = []
        min_run = max(8, h // 120)
        in_white = False
        ws = 0
        for y in range(y0, h):
            if smooth[y] < 0.004:
                if not in_white:
                    ws = y
                    in_white = True
            elif in_white:
                if y - ws >= min_run:
                    gaps.append((ws, y))
                in_white = False
        for gs, ge in gaps:
            tail_end = min(ge + 90, h)
            tail = smooth[ge + 3:tail_end] if ge + 3 < tail_end else []
            if tail.size and float(tail.max()) > 0.018:
                crop_h = max(gs - 5, int(h * 0.82))
                if crop_h >= h - 12 or crop_h < int(h * 0.55):
                    continue
                out = BytesIO()
                im.crop((0, 0, im.width, crop_h)).save(out, format="PNG", compress_level=3)
                return out.getvalue()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures")
    return png


def _page_is_scanned_figure(pg, clip) -> bool:
    """True when the capture is essentially a full-page raster with little/no text layer."""
    try:
        import fitz

        r = pg.rect
        if clip.get_area() < 0.78 * (r.width * r.height):
            return False
        if len((pg.get_text("text") or "").strip()) >= 160:
            return False
        for im in pg.get_images(full=True):
            for rc in pg.get_image_rects(im[0]):
                if rc.get_area() >= 0.88 * r.get_area():
                    return True
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures")
    return len((pg.get_text("text") or "").strip()) < 80


@dataclass
class FigureItem:
    figure_id: str
    number: str = ""                 # CSR display number (Figure 1..N) when CSR_RENUMBER_FIGURES=1
    orig_number: str = ""            # source label (e.g. Protocol Figure 1, TLF Figure S2)
    title: str = ""                  # caption title (after the number), verbatim
    png: bytes = b""                 # the rendered figure image
    source_document: str = ""        # "Protocol" | "SAP" | TLF filename
    page: int = 0                    # 1-based source page
    figure_type: str = "OTHER"
    figure_class: str = ""           # PROTOCOL_EXPLANATORY | TLF_RESULT | OTHER  (#14/#32)
    surrounding: str = ""            # page text near the figure (evidence for the explanation)
    para1: str = ""                  # FULL explanation paragraph 1 (description) -> §14
    para2: str = ""                  # FULL explanation paragraph 2 (relevance / takeaway) -> §14
    short_explanation: str = ""      # one-sentence reference explanation -> §9.5 cross-reference
    layman: str = ""                 # plain-language, jargon-free explanation for a non-expert -> §14
    key_takeaway: str = ""
    confidence: float = 0.0
    review_status: str = "REVIEW_REQUIRED"
    # ---- canonical figure master-object fields (shared by §9.5 and §14; #34) ----
    variable: str = ""               # the efficacy/safety variable this figure supports (if mapped)
    protocol_context: str = ""       # the variable's PROTOCOL definition (clinical context / WHY)
    sap_context: str = ""            # the variable's SAP analysis (analytical context / HOW)
    domain: str = ""                 # EFFICACY | SAFETY | ""
    section_assignments: list = field(default_factory=lambda: ["14"])   # e.g. ["9.5","14"]
    related_tables: list = field(default_factory=list)                  # [table name] same endpoint
    ai_recommended: bool = True
    user_selected: bool = True
    user_removed: bool = False
    validation_status: str = "VALIDATED"   # VALIDATED | FIGURE_TABLE_CONFLICT | REVIEW_REQUIRED
    vision_read: bool = False              # True when the explanation was grounded on the image
    reasoning: dict = field(default_factory=dict)   # #11 internal structured figure-understanding
    word_target: str = ""                  # the length band applied (audit)
    footnote: str = ""                     # abbreviations / symbol footnotes below the figure (verbatim)

    @property
    def caption(self) -> str:
        n = f"Figure {self.number}" if self.number else "Figure"
        t = (self.title or "").strip()
        # Defensive: the title must never (a) repeat a 'Figure N:' prefix — which renders the
        # doubled "Figure 1: Figure 2: ..." caption — nor (b) be a running-header / page-footer
        # artifact captured by the caption scan ("Clinical Study Report", "Page 3 of 152").
        t = re.sub(r"^\s*(?:figure|fig\.?)\s*[IVXLC0-9]+[A-Za-z]?\s*[:.\-–—]\s*",
                   "", t, flags=re.I).strip(" .:-–—")
        if re.fullmatch(r"(?i)\s*(?:clinical study report|page\s+\d+(?:\s+of\s+\d+)?)\s*", t):
            t = ""
        return f"{n}: {t}" if t else n


def csr_figure_sort_key(fig) -> tuple:
    """Sort figures in CSR order (design → efficacy → safety, then CSR number)."""
    try:
        num = int(re.match(r"(\d+)", str(getattr(fig, "number", "") or "")).group(1))
    except Exception:
        num = 9999
    return (_FIG_CSR_ORDER.get(getattr(fig, "figure_type", ""), 9), num,
            getattr(fig, "page", 0) or 0)


def sort_figures_csr(figs) -> list:
    return sorted(figs or [], key=csr_figure_sort_key)


def figure_csr_label(fig) -> str:
    """Bold heading label: 'Figure N' or 'Figure N: title' using CSR number."""
    num = (getattr(fig, "number", "") or "").strip()
    title = (getattr(fig, "title", "") or "").strip()
    title = re.sub(r"^\s*(?:figure|fig\.?)\s*[IVXLC0-9]+[A-Za-z]?\s*[:.\-–—]\s*",
                   "", title, flags=re.I).strip(" .:-–—")
    base = f"Figure {num}" if num else "Figure"
    return f"{base}: {title}" if title else base


# ----------------------------------------------------------------- figure classification
# caption/context keyword -> figure type. Ordered specific-first; falls back to OTHER. NOT
# study-specific -- these are generic visualization/among clinical figure kinds.
_TYPE_PATTERNS: list[tuple[str, str]] = [
    # forest plot is checked BEFORE Kaplan-Meier: a "Forest Plot of <survival endpoint> by
    # Subgroups" is a forest plot, even though it names a time-to-event endpoint.
    (r"forest\s+plot|\bhazard\s+ratio\b\s+by|odds\s+ratio\s+by|by\s+subgroups?", "FOREST_PLOT"),
    (r"kaplan[- ]?meier|\bk-?m\b|time[- ]?to[- ]?event|survival|progression[- ]?free|"
     r"overall\s+survival|\bpfs\b|\bos\b|metastasis[- ]?free", "KAPLAN_MEIER"),
    (r"forest\s+plot|hazard\s+ratio|odds\s+ratio|subgroup", "FOREST_PLOT"),
    (r"consort|disposition|patient\s+flow|subject\s+flow|screening|enrol|randomi[sz]ed\s+to",
     "PATIENT_DISPOSITION"),
    (r"study\s+design|study\s+schema|schema|trial\s+design|treatment\s+flow|study\s+flow",
     "STUDY_DESIGN"),
    (r"schedule|time\s+and\s+events|visit\s+schedule|timeline|assessment\s+schedule",
     "VISIT_TIMELINE"),
    (r"mechanism\s+of\s+action|\bmoa\b|pathway|molecular", "MECHANISM_OF_ACTION"),
    (r"device|catheter|implant|apparatus|schematic|diagram\s+of", "DEVICE_DIAGRAM"),
    (r"kaplan|hazard", "SURVIVAL"),
    (r"forest", "FOREST_PLOT"),
    (r"concentration|pharmacokinet|\bpk\b|plasma\s+concentration|auc|cmax|exposure[- ]?response",
     "PK"),
    (r"pharmacodynam|\bpd\b|biomarker", "BIOMARKER"),
    (r"adverse\s+event|\bae\b|\bteae\b|safety", "SAFETY"),
    (r"laborator|h[ae]matolog|chemistr|urinalys", "LABORATORY"),
    (r"vital\s+sign|blood\s+pressure|heart\s+rate", "VITAL_SIGNS"),
    (r"\becg\b|electrocardiogram|\bqt", "ECG"),
    (r"waterfall|spider|swimmer|response\s+rate|tumou?r\s+response|best\s+response",
     "TREATMENT_RESPONSE"),
    (r"forest|mean\s+change|change\s+from\s+baseline|over\s+time|by\s+visit", "LINE_GRAPH"),
    (r"demograph|baseline\s+characteristic", "DEMOGRAPHIC"),
    (r"efficacy|endpoint|response", "EFFICACY"),
    (r"bar\s+chart|histogram|distribution", "BAR_CHART"),
]


def classify_figure(caption: str, surrounding: str = "") -> str:
    """Figure TYPE from caption + nearby text (specific-first). Dynamic -- no study terms."""
    blob = f"{caption}\n{surrounding[:600]}"
    for pat, typ in _TYPE_PATTERNS:
        if re.search(pat, blob, re.I):
            return typ
    return "OTHER"


# type -> the extra, figure-type-specific guidance the explanation should address (kept short so
# the model asks the right questions for THAT figure kind, per the spec's per-type question sets).
_TYPE_FOCUS = {
    "KAPLAN_MEIER": "the endpoint analysed, the time axis and event measure, the groups compared, "
                    "any censoring/median/CI shown, and the visible separation pattern",
    "FOREST_PLOT": "the effect measure, the comparisons/subgroups, the reference (no-effect) line, "
                   "the point estimates and confidence intervals, and which cross the line",
    "PATIENT_DISPOSITION": "the population entering, the stages, exclusions/discontinuations and "
                           "their reasons, and the population reaching each analysis stage (numbers "
                           "only if shown)",
    "STUDY_DESIGN": "the major study stages, the treatment/intervention, the assessments and "
                    "follow-up periods, and the overall sequence — narrative only; no commentary on "
                    "missing efficacy statistics",
    "VISIT_TIMELINE": "the starting point, the visits/timepoints, treatment periods, assessments at "
                      "each timepoint, and the total duration",
    "MECHANISM_OF_ACTION": "the intervention/drug/device, the components, the sequence of action, "
                           "the biological/technical target and the effect illustrated",
    "DEVICE_DIAGRAM": "the device/system, its components and their relationship, the operational "
                      "sequence, and the technical concept to understand",
    "PK": "the parameter and units, the population, the timepoints, and the concentration/exposure "
          "pattern shown",
    "SAFETY": "the safety parameter, population, groups/timepoints, any severity categories, and the "
              "distribution or trend shown",
    "LABORATORY": "the parameter and units, population, timepoints, baseline/reference ranges, and "
                  "the pattern of change shown",
    "EFFICACY": "the endpoint, population, groups, timepoints, axes/units, and the trend or "
                "difference visible (without inventing statistics)",
    "TREATMENT_RESPONSE": "the response measure, the population, and the pattern of response shown",
    "LINE_GRAPH": "the x-axis timepoints/visits and y-axis units, each treatment/group curve or "
                  "series, the numeric tick values you can read on the axes, and peak/trough "
                  "values or change-from-baseline at labelled timepoints",
    "BAR_CHART": "the category labels, the height of each bar and its unit, group comparisons, "
                 "error bars or n= annotations when shown, and the principal numeric differences",
    "HISTOGRAM": "the bins/ranges on the x-axis, frequencies or percentages on the y-axis, and "
                 "the distribution shape with any labelled counts",
}


# --------------------------------------------- complexity → length band + per-domain template
# Length is complexity-driven (the spec's table): a simple descriptive figure must NOT be padded to
# the same length as a Kaplan-Meier or multi-panel figure. Default is a 120-180-word, 2-paragraph
# CSR narrative length bands. Floor raised so every figure summary is a substantial ~10-15-line
# paragraph (≈130-200 words, matching the table-summary format / G13); genuinely complex or
# multi-panel figures may expand a little beyond that.
_LEN_SIMPLE = ("130-180 words", "130", "180")
_LEN_STD = ("140-190 words", "140", "190")
_LEN_COMPLEX = ("160-210 words", "160", "210")
_LEN_MULTI = ("180-240 words", "180", "240")

_SIMPLE_TYPES = {"BAR_CHART", "HISTOGRAM", "DEMOGRAPHIC", "PATIENT_DISPOSITION", "STUDY_DESIGN",
                 "DEVICE_DIAGRAM", "MECHANISM_OF_ACTION", "VISIT_TIMELINE", "PROCESS_FLOW",
                 "ANATOMICAL_DIAGRAM", "STUDY_FLOW"}
_COMPLEX_TYPES = {"KAPLAN_MEIER", "SURVIVAL", "FOREST_PLOT", "TREATMENT_RESPONSE", "PK"}

_MULTIPANEL_RE = re.compile(
    r"\bpanel(s)?\b|\bpanel\s+[a-e]\b|\((?:[a-e])\)\s|[a-e]\s*[).:]\s*(?:left|right|top|bottom)|"
    r"\b[a-e]\s*(?:–|-|to)\s*[a-e]\b|multi[- ]?panel", re.I)


def _is_multipanel(f: "FigureItem") -> bool:
    return bool(_MULTIPANEL_RE.search(f"{f.title} {f.surrounding[:300]}"))


def _length_band(f: "FigureItem") -> tuple[str, str, str]:
    """(label, min, max) words for this figure — complexity driven, per the spec's length table."""
    if _is_multipanel(f):
        return _LEN_MULTI
    if f.figure_type in _COMPLEX_TYPES:
        return _LEN_COMPLEX
    if f.figure_type in _SIMPLE_TYPES:
        return _LEN_SIMPLE
    return _LEN_STD


# domain-specific narrative template hints (efficacy §11 / safety §12 / time-to-event / multi-panel /
# generic). These steer the 2-paragraph structure to the right clinical questions for the figure.
def _template_hint(f: "FigureItem") -> str:
    if _is_multipanel(f):
        return ("MULTI-PANEL: name what EACH panel (A, B, C…) presents (population, endpoint, "
                "timeframe if they differ), then give the common cross-panel pattern; in paragraph 2 "
                "state the single most important panel/finding and whether the pattern is consistent "
                "across panels. Do not treat the figure as one undifferentiated object.")
    if f.figure_type in {"KAPLAN_MEIER", "SURVIVAL"}:
        return ("TIME-TO-EVENT (Kaplan-Meier): state the event analysed, population, groups and the "
                "follow-up period; x-axis = time since baseline/randomisation, y-axis = event-free "
                "survival / cumulative incidence. Say which curve sits higher/lower, WHERE the curves "
                "separate/converge/cross, and any median / HR / 95% CI / p-value / censoring ONLY if "
                "shown. Conclude on the time-to-event finding within the observed follow-up.")
    if f.figure_type == "FOREST_PLOT":
        return ("FOREST PLOT: state the effect measure and the no-effect reference line, the "
                "comparisons/subgroups, which point estimates sit which side of the line and which "
                "confidence intervals cross it — without inferring significance from position alone.")
    if (f.domain or "").upper() == "SAFETY" or f.figure_type in {
            "SAFETY", "LABORATORY", "VITAL_SIGNS", "ECG"}:
        return ("SAFETY (§12 framing): present the safety parameter/event in the population by group/"
                "time; give the principal pattern, between-group or over-time differences, peaks or "
                "notable events, and quantities ONLY where shown. Consider it against the Protocol/SAP "
                "safety assessments; never claim 'safe' merely because no signal is visible.")
    if (f.domain or "").upper() == "EFFICACY" or f.figure_type in {
            "EFFICACY", "TREATMENT_RESPONSE", "LINE_GRAPH", "BIOMARKER"}:
        return ("EFFICACY (§11 framing): present the efficacy endpoint in the analysis population "
                "across groups over time; x-axis = time/assessment, y-axis = endpoint/measure. Give "
                "the principal response/change/difference, the timepoint of the greatest difference, "
                "and any effect estimate/CI/p-value ONLY where shown; relate it to the prespecified "
                "SAP analysis of that endpoint; never claim superiority without a supporting analysis.")
    if f.figure_type in _SIMPLE_TYPES or getattr(f, "figure_class", "") == "PROTOCOL_EXPLANATORY":
        return ("STUDY DESIGN / EXPLANATORY SCHEMATIC: one paragraph only — state visits, periods, "
                "randomisation/crossover sequence, treatment arms, and follow-up as shown. Leave "
                "paragraph_2 empty. Do not discuss absent p-values, medians, or hazard ratios.")
    return ("GENERIC: what is shown, in whom, versus what, over what period, on what axes/units; then "
            "the main pattern, magnitude where shown, and the evidence-based meaning and conclusion.")


# ----------------------------------------------------------------- caption + image extraction
_CAP_RE = re.compile(r"(?im)^\s*Figure\s+([0-9]+(?:[.\-][0-9]+)*[A-Za-z]?|[A-Za-z]?\d+[A-Za-z]?)"
                     r"\s*[.:\-]?\s*(.*)$")


def _page_captions(text: str) -> list[tuple[str, str]]:
    """Every 'Figure N[: Title]' caption on a page, in order (number, title)."""
    caps = []
    for m in _CAP_RE.finditer(text or ""):
        num = m.group(1).strip()
        title = re.sub(r"\s+", " ", (m.group(2) or "")).strip(" .")
        # a caption title that ran onto a page number / dotted leader -> trim
        title = re.sub(r"\.{3,}.*$", "", title).strip()
        caps.append((num, title))
    return caps


_SEC_NUM_ONLY = re.compile(r"^\d+(?:\.\d+){1,3}\.?\s*$")
_SUBSEC_HEAD = re.compile(r"^\d+(?:\.\d+){2,}\s+\S")
_SCHED_HEAD = re.compile(
    r"(?i)^(?:table\s+\S+\s*[:.]?\s*)?schedule\s+of\s+"
    r"(?:events|assessments|activities|study\s+assessments)\b"
)
_HEADING_LINE = re.compile(r"^\d+(?:\.\d+){1,3}[.\s]\s*\S")


def _figure_page_vertical_bounds(pg, figure_num: str | None = None) -> tuple[float, float, float | None]:
    """(top, bottom, cap_y) in PDF points — stop above the next numbered subsection / SoE heading."""
    r = pg.rect
    top = r.y0 + 0.06 * r.height
    bottom = r.y1 - 0.075 * r.height
    cap_y: float | None = None
    heads_y: list[float] = []
    sched_y: list[float] = []
    capre = (
        re.compile(r"(?i)\bFigure\s+" + re.escape(figure_num) + r"\b")
        if figure_num
        else re.compile(r"(?i)\bFigure\s+\S+")
    )
    pending_num: str | None = None
    try:
        for b in (pg.get_text("dict") or {}).get("blocks", []):
            block_txt = " ".join(
                "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                for ln in b.get("lines", [])
            ).strip()
            by0 = b["bbox"][1] if b.get("bbox") else None
            if block_txt and by0 is not None and cap_y is not None and by0 > cap_y + 0.1 * r.height:
                if _SUBSEC_HEAD.match(block_txt) or (
                        _SCHED_HEAD.search(block_txt) and re.search(r"\d+\.\d+", block_txt)
                ):
                    sched_y.append(by0)
                    heads_y.append(by0)
            for ln in b.get("lines", []):
                txt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                if not txt:
                    continue
                y0 = ln["bbox"][1]
                if cap_y is None and capre.search(txt):
                    cap_y = y0
                if _SEC_NUM_ONLY.match(txt):
                    pending_num = txt
                    heads_y.append(y0)
                    continue
                if pending_num and _SCHED_HEAD.search(txt):
                    sched_y.append(y0)
                    pending_num = None
                    continue
                pending_num = None
                if _SCHED_HEAD.search(txt):
                    sched_y.append(y0)
                if _HEADING_LINE.match(txt) or _SUBSEC_HEAD.match(txt):
                    heads_y.append(y0)
        for y in sched_y:
            if top + 0.12 * r.height < y < bottom:
                bottom = min(bottom, y - 0.008 * r.height)
        if cap_y is not None:
            below = [y for y in heads_y if y > cap_y + 0.15 * r.height]
            if below:
                nb = min(below) - 0.008 * r.height
                if top + 0.2 * r.height < nb < bottom:
                    bottom = nb
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures")
    return top, bottom, cap_y


def _tight_figure_content_rect(pg, top: float, bottom: float, cap_y: float | None):
    """Union bbox of diagram + caption + footnotes within [top, bottom], excluding side margins."""
    import fitz

    r = pg.rect
    lx, rx = r.x0, r.x1
    try:
        bx0, by0, bx1, by1 = r.x1, bottom, r.x0, top
        found = False

        def _acc(rc):
            nonlocal bx0, by0, bx1, by1, found
            rc = fitz.Rect(rc)
            if rc.y1 <= top or rc.y0 >= bottom:
                return
            if rc.width >= 0.97 * r.width and rc.height >= 0.97 * r.height:
                return
            bx0 = min(bx0, max(rc.x0, r.x0))
            bx1 = max(bx1, min(rc.x1, r.x1))
            by0 = min(by0, max(rc.y0, top))
            by1 = max(by1, min(rc.y1, bottom))
            found = True

        for d in pg.get_drawings():
            if d.get("rect") is not None:
                _acc(d["rect"])
        for im in pg.get_images(full=True):
            for rc in pg.get_image_rects(im[0]):
                _acc(rc)
        for b in (pg.get_text("dict") or {}).get("blocks", []):
            block_txt = " ".join(
                "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                for ln in b.get("lines", [])
            ).strip()
            if block_txt and (_SUBSEC_HEAD.match(block_txt) or _SCHED_HEAD.search(block_txt)):
                if cap_y is not None and b["bbox"][1] > cap_y + 0.08 * r.height:
                    continue
            for ln in b.get("lines", []):
                _acc(ln["bbox"])
        if found and bx1 > bx0 and by1 > by0:
            pad = 0.012 * r.height
            return fitz.Rect(
                max(r.x0, bx0 - pad), max(r.y0, by0 - pad),
                min(r.x1, bx1 + pad), min(r.y1, by1 + pad),
            )
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures")
    return fitz.Rect(r.x0, top, r.x1, bottom)


def _crop_png_to_pdf_rect(png: bytes, pg, clip) -> bytes:
    """Crop a full-page embedded raster down to a PDF clip rectangle."""
    try:
        from io import BytesIO

        from PIL import Image

        pr = pg.rect
        im = Image.open(BytesIO(png))
        iw, ih = im.size

        def _px(x, w):
            return int(round((x - pr.x0) / max(pr.width, 1) * w))

        def _py(y, h):
            return int(round((y - pr.y0) / max(pr.height, 1) * h))

        x0, y0 = _px(clip.x0, iw), _py(clip.y0, ih)
        x1, y1 = _px(clip.x1, iw), _py(clip.y1, ih)
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(iw, x1), min(ih, y1)
        if x1 - x0 < 12 or y1 - y0 < 12:
            return png
        out = BytesIO()
        im.crop((x0, y0, x1, y1)).save(out, format="PNG", compress_level=3)
        return out.getvalue()
    except Exception:
        return png


def _png_aspect(png: bytes) -> float | None:
    """Width/height of a PNG, or None."""
    try:
        from io import BytesIO
        from PIL import Image

        w, h = Image.open(BytesIO(png)).size
        return (w / h) if h else None
    except Exception:
        return None


def _finalize_figure_png(pg, clip, png: bytes) -> bytes:
    """Post-capture polish: crop oversized embeds; trim baked-in subsection tail on scans."""
    if not png or pg is None or clip is None:
        return png
    try:
        import fitz

        pr = pg.rect
        # `_crop_png_to_pdf_rect` maps the clip into the PNG assuming the PNG spans the WHOLE PAGE
        # (a scanned full-page raster). A figure-sized embedded image (e.g. Protocol Figure S1,
        # a 1765x798 diagram placed in an 18%-of-page box) already IS the figure -- cropping it
        # with page-relative coordinates would slice out a thin, wrong strip (the classic
        # "half figure"). Only apply the crop when the PNG is plausibly a full-page raster, i.e.
        # its aspect ratio matches the page's; otherwise leave the correctly-sized figure as-is.
        if clip.get_area() < 0.96 * pr.get_area():
            page_ar = pr.width / max(1e-3, pr.height)
            png_ar = _png_aspect(png)
            if png_ar is not None and page_ar > 0 and 0.80 <= (png_ar / page_ar) <= 1.25:
                png = _crop_png_to_pdf_rect(png, pg, clip)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures")
    try:
        if _page_is_scanned_figure(pg, clip) and clip.get_area() >= 0.88 * pr.get_area():
            png = _trim_trailing_protocol_section(png)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures")
    return png


def _clip_to_png(
    pg, clip, *, doc=None, xref: int | None = None, finalize: bool = True,
) -> bytes | None:
    """Sharp figure capture: native embedded bytes when available, else high-DPI vector render."""
    png: bytes | None = None
    if xref is not None and doc is not None:
        try:
            img = doc.extract_image(xref)
            raw = (img or {}).get("image") or b""
            if len(raw) > 500:
                png = _normalize_figure_bytes(raw)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_figures")
    if png is None:
        try:
            import fitz

            dpi = _figure_render_dpi()
            mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
            pix = pg.get_pixmap(matrix=mat, clip=clip, alpha=False)
            png = pix.tobytes("png")
        except Exception:
            return None
    if finalize:
        png = _finalize_figure_png(pg, clip, png)
    return png


def _diagram_content_top_y(pg, cap_y, bottom_y):
    """Y coordinate where the main diagram raster/vector region begins (below caption text)."""
    import fitz

    r = pg.rect
    cap = cap_y or 0
    tops: list[float] = []
    try:
        for d in pg.get_drawings():
            dr = d.get("rect")
            if not dr:
                continue
            rc = fitz.Rect(dr)
            if rc.y0 <= cap + 12 or rc.y1 >= bottom_y:
                continue
            if rc.width < 0.15 * r.width or rc.height < 24:
                continue
            tops.append(rc.y0)
        for im in pg.get_images(full=True):
            for rc in pg.get_image_rects(im[0]):
                if rc.y0 <= cap + 12 or rc.y1 >= bottom_y:
                    continue
                if rc.width < 80 or rc.height < 60:
                    continue
                tops.append(rc.y0)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures")
    return min(tops) if tops else bottom_y


def _collect_figure_footnote_lines(pg, num, y_lo, y_hi, *, skip_caption: bool):
    lines: list[str] = []
    cap_re = re.compile(r"(?i)^Figure\s+" + re.escape(num) + r"\b")
    try:
        for b in (pg.get_text("dict") or {}).get("blocks", []):
            if b.get("type", 0) != 0:
                continue
            for ln in b.get("lines", []):
                y0 = ln["bbox"][1]
                if y0 < y_lo or y0 > y_hi:
                    continue
                txt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                if not txt or (skip_caption and cap_re.match(txt)):
                    continue
                if re.match(r"(?i)^Page\s+\d+\s+of\s+\d+", txt):
                    continue
                if _SCHED_HEAD.search(txt) or _SEC_NUM_ONLY.match(txt):
                    break
                if re.match(r"^\d+(?:\.\d+){1,3}[.\s]\s*\S", txt) and len(txt) < 80:
                    break
                lines.append(txt)
    except Exception:
        return ""
    return re.sub(r"\n{2,}", "\n", "\n".join(lines)).strip()


def _footnote_text_between_cap_and_diagram(pg, num, cap_y, diagram_y0):
    """Narrative / symbol footnotes immediately under the caption, above the diagram (common in supplements)."""
    if cap_y is None or diagram_y0 <= cap_y + 16:
        return ""
    return _collect_figure_footnote_lines(pg, num, cap_y + 10, diagram_y0 - 4, skip_caption=True)


def _footnote_text_below(pg, num, cap_y, bottom_y, diagram_y1):
    """Text between the diagram and the crop bottom (abbreviations, * footnotes) — also rendered."""
    y_lo = max(cap_y or 0, diagram_y1 - 2) + 8
    return _collect_figure_footnote_lines(pg, num, y_lo, bottom_y, skip_caption=True)


def _merge_figure_footnotes(pg, num, cap_y, bottom_y):
    diag_top = _diagram_content_top_y(pg, cap_y, bottom_y)
    parts = [
        _footnote_text_between_cap_and_diagram(pg, num, cap_y, diag_top),
        _footnote_text_below(pg, num, cap_y, bottom_y, diag_top),
    ]
    return "\n\n".join(p for p in parts if p).strip()


def _listed_figures_from_lof(doc, source_label: str = "Protocol") -> list:
    """Capture figures the normal raster/vector scan misses:
      (A) a VECTOR diagram drawn with Word shapes + labels (e.g. the protocol 'Figure 1 Study Design'
          schematic) — it carries NO embedded image, so `_figures_from_pdf` finds nothing; and
      (B) a full-page SCANNED figure (one raster, no text layer).
    Both are enumerated from the 'LIST OF FIGURES'. The diagram (A) is located by its own CAPTION in
    the body ('Figure N  <title>', not the dotted LoF line) on a page that has real drawing content,
    then rendered — so it does NOT need a 'Page N of M' footer (many protocols, incl. this one, use a
    bare page number, which broke the old offset path). Nothing study-specific."""
    import fitz
    out: list[FigureItem] = []
    listed: dict[str, str] = {}                 # figure number -> title, from every LoF
    offsets: list[int] = []
    lof_pages: set[int] = set()
    for pno in range(doc.page_count):
        t = doc[pno].get_text("text")
        if re.search(r"(?im)^\s*LIST OF FIGURES\s*$", t):
            lof_pages.add(pno)
            fo = re.search(r"Page\s+(\d+)\s+of\s+\d+", t)
            if fo:
                offsets.append(pno - int(fo.group(1)))
            for m in re.finditer(
                    r"(?im)^\s*Figure\s+(\d+[A-Za-z]?)[:.\s]+(.+?)\.{2,}\s*(\d+)\s*$", t):
                listed.setdefault(m.group(1).strip(), m.group(2).strip())
    if not listed:
        return out

    seen_nums: set[str] = set()
    seen_png: set[str] = set()

    def _emit(pg, num, title, pno):
        r = pg.rect
        top, bottom, cap_y = _figure_page_vertical_bounds(pg, figure_num=num)
        clip = _tight_figure_content_rect(pg, top, bottom, cap_y)
        png = _clip_to_png(pg, clip, doc=doc)
        if not png:
            return
        h = hashlib.md5(png[:4096]).hexdigest()
        if h in seen_png:
            return
        seen_png.add(h)
        seen_nums.add(num)
        fn = _merge_figure_footnotes(pg, num, cap_y, bottom)
        fid = "figlof_" + hashlib.md5(png[:4096] + str(pno).encode()).hexdigest()[:12]
        out.append(FigureItem(figure_id=fid, number=num, orig_number=num, title=title, png=png,
                              source_document=source_label, page=pno + 1,
                              surrounding=f"Figure {num}: {title}",
                              footnote=fn))

    # (A) CAPTION-BASED capture of a diagram/figure page (no footer needed). A page carrying a listed
    #     figure's own caption AND real diagram content (many vector drawings, or an image) is the
    #     figure; a page that merely mentions 'Figure 1' in prose has no drawings and is skipped.
    for pno in range(doc.page_count):
        if pno in lof_pages:
            continue
        raw = doc[pno].get_text("text") or ""
        flat = re.sub(r"\s+", " ", raw)
        for num, title in listed.items():
            if num in seen_nums:
                continue
            tnorm = re.sub(r"\s+", " ", title).strip()
            cap = re.compile(r"(?i)\bFigure\s+" + re.escape(num) +
                             r"\b[\s:.–—-]+" + re.escape(tnorm[:18]))
            if not cap.search(flat):
                continue
            try:
                draws = len(doc[pno].get_drawings())
                imgs = doc[pno].get_images(full=True)
            except Exception:
                draws, imgs = 0, []
            if draws < 12 and not imgs:          # prose mention, not a diagram/figure -> skip
                continue
            _emit(doc[pno], num, title, pno)
            break

    # (B) fallback: full-page SCANNED raster located via a 'Page N of M' offset (caption is inside the
    #     image, so (A) can't see it). Only when such a footer exists.
    if offsets:
        off = offsets[0]
        for pno in sorted(lof_pages):
            for m in re.finditer(
                    r"(?im)^\s*Figure\s+(\d+[A-Za-z]?)[:.\s]+(.+?)\.{2,}\s*(\d+)\s*$",
                    doc[pno].get_text("text")):
                num, title, printed = m.group(1).strip(), m.group(2).strip(), int(m.group(3))
                if num in seen_nums:
                    continue
                ab = printed + off
                if not (0 <= ab < doc.page_count):
                    continue
                pg = doc[ab]
                try:
                    full_img = any(
                        (rc.width * rc.height) >= 0.9 * (pg.rect.width * pg.rect.height)
                        for im in pg.get_images(full=True) for rc in pg.get_image_rects(im[0]))
                except Exception:
                    full_img = False
                if full_img and len((pg.get_text("text") or "").strip()) <= 80:
                    _emit(pg, num, title, ab)
    return out


def _rect_in_tables(r, tables, frac: float = 0.6) -> bool:
    """True if rect r is mostly (>frac) inside any detected table bbox — so a table's own image/
    gridlines are NOT mistaken for a figure."""
    for t in tables:
        try:
            if (r & t).get_area() >= frac * r.get_area():
                return True
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_figures")
    return False


def _vector_clusters(pg):
    """Bounding boxes of clustered vector drawings on a page (merged by proximity). Used to find
    vector-drawn charts (KM curves, forest/bar plots) that carry NO embedded raster image."""
    import fitz
    rects = []
    try:
        draws = pg.get_drawings()
    except Exception:
        return []
    for d in draws:
        r = d.get("rect")
        if r is None:
            continue
        r = fitz.Rect(r)
        if r.width < 24 or r.height < 24:                    # hairlines / ticks / tiny marks
            continue
        if r.width > 0.98 * pg.rect.width and r.height < 4:  # full-width rule
            continue
        rects.append(r)
    clusters = []
    for r in rects:
        placed = False
        for i, c in enumerate(clusters):
            if c.intersects(r + (-14, -14, 14, 14)):
                clusters[i] = c | r
                placed = True
                break
        if not placed:
            clusters.append(fitz.Rect(r))
    # second transitive merge pass
    merged = []
    for c in clusters:
        placed = False
        for i, m in enumerate(merged):
            if m.intersects(c + (-14, -14, 14, 14)):
                merged[i] = m | c
                placed = True
                break
        if not placed:
            merged.append(fitz.Rect(c))
    return merged


def _figures_from_pdf(pdf_bytes: bytes, source_label: str) -> list[FigureItem]:
    """Collect figures from ONE document — FORMAT-AGNOSTIC: scans EVERY page (not only pages with a
    literal 'Figure N' caption) and captures both (a) embedded RASTER images and (b) VECTOR-drawn
    chart regions (clustered drawings), skipping tiny logos, full-page scans, and anything that
    overlaps a detected TABLE (so tables/gridlines are never mis-read as figures). Figures are paired
    with page captions when present; an uncaptioned figure is still kept (number/title empty) and
    registered in §14. Page text is recorded as evidence."""
    out: list[FigureItem] = []
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return out
    for pno in range(doc.page_count):
        pg = doc[pno]
        text = pg.get_text("text")
        parea = pg.rect.width * pg.rect.height or 1.0
        try:
            tables = [fitz.Rect(t.bbox) for t in (pg.find_tables().tables or [])]
        except Exception:
            tables = []
        caps = _page_captions(text)
        cand = []     # (y0, rect)
        # (a) embedded raster images — keep xref for native-resolution extract
        img_xrefs: dict = {}
        try:
            for img in pg.get_images(full=True):
                xref = img[0]
                for rc in pg.get_image_rects(xref):
                    if (rc.width >= 110 and rc.height >= 90 and rc.get_area() < 0.95 * parea
                            and not _rect_in_tables(rc, tables)):
                        cand.append((rc.y0, rc))
                        img_xrefs[id(rc)] = xref
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_figures")
        # (b) vector-drawn chart regions: large, text-sparse, not a table
        for rc in _vector_clusters(pg):
            if (rc.width >= 140 and rc.height >= 110 and 0.06 * parea <= rc.get_area() < 0.92 * parea
                    and not _rect_in_tables(rc, tables)):
                dens = len((pg.get_textbox(rc) or "").strip()) / max(1.0, rc.get_area())
                if dens < 0.02:                              # a chart is text-sparse; a table is dense
                    cand.append((rc.y0, rc))
        if not cand:
            continue
        # dedupe overlapping candidate rects (keep the first/larger); cap per page
        cand.sort(key=lambda z: (-z[1].get_area()))
        kept = []
        for y, rc in cand:
            if any((rc & k).get_area() >= 0.6 * rc.get_area() for _ky, k in kept):
                continue
            kept.append((y, rc))
        kept.sort(key=lambda z: z[0])
        page_top, page_bottom, page_cap_y = _figure_page_vertical_bounds(
            pg, figure_num=caps[0][0] if caps else None)
        for i, (_y, rc) in enumerate(kept[:8]):
            xref = img_xrefs.get(id(rc))
            number, title = ("", "")
            if caps:
                number, title = caps[i] if i < len(caps) else caps[-1]
            band_top, band_bottom, cap_y = (
                _figure_page_vertical_bounds(pg, figure_num=number or None)
                if number
                else (page_top, page_bottom, page_cap_y)
            )
            import fitz

            clip = fitz.Rect(rc.x0, max(rc.y0, band_top), rc.x1, min(rc.y1, band_bottom))
            if clip.get_area() >= 0.72 * parea:
                clip = _tight_figure_content_rect(pg, band_top, band_bottom, cap_y)
            elif clip.height < 40:
                clip = fitz.Rect(rc.x0, band_top, rc.x1, band_bottom) & rc
            png = _clip_to_png(pg, clip, doc=doc, xref=xref)
            if not png:
                continue
            fn = ""
            if number or title:
                try:
                    fn = _merge_figure_footnotes(
                        pg, number or "1", cap_y or band_top, band_bottom)
                except Exception:
                    fn = ""
            fid = "fig_" + hashlib.md5(png[:4096] + str(pno).encode()).hexdigest()[:12]
            out.append(FigureItem(figure_id=fid, number=number, title=title, png=png,
                                  source_document=source_label, page=pno + 1,
                                  surrounding=re.sub(r"\s+", " ", text)[:1600],
                                  footnote=fn, orig_number=number))
    doc.close()
    return out


# figure types that are explanatory/background (study design, mechanism, device, definition,
# schedule) rather than an actual study RESULT.
_EXPLANATORY_TYPES = {"STUDY_DESIGN", "STUDY_FLOW", "MECHANISM_OF_ACTION", "DEVICE_DIAGRAM",
                      "ANATOMICAL_DIAGRAM", "VISIT_TIMELINE", "PROCESS_FLOW"}
_EXPLANATORY_CAP = re.compile(
    r"mode\s+of\s+action|mechanism|schematic|study\s+design|trial\s+design|"
    r"definition\s+and\s+classification|classification\s+of|flow\s+diagram|consort|"
    r"schedule\s+of|device\s+(diagram|overview|components)", re.I)


def _figure_class(f: FigureItem) -> str:
    """PROTOCOL_EXPLANATORY (device mechanism / study design / AE-definition / schedule — background,
    NOT a result) vs TLF_RESULT (an actual efficacy/safety result figure). Used so §14 keeps result
    figures distinct from explanatory ones (#14/#32)."""
    if f.figure_type in _EXPLANATORY_TYPES or _EXPLANATORY_CAP.search(f"{f.title} {f.surrounding[:200]}"):
        return "PROTOCOL_EXPLANATORY"
    if (f.source_document or "").upper().startswith(("TLF",)) or f.figure_type in {
            "KAPLAN_MEIER", "FOREST_PLOT", "SURVIVAL", "EFFICACY", "SAFETY", "LABORATORY",
            "VITAL_SIGNS", "ECG", "PK", "BIOMARKER", "TREATMENT_RESPONSE", "BAR_CHART",
            "LINE_GRAPH", "SCATTER_PLOT", "BOX_PLOT", "HISTOGRAM"}:
        return "TLF_RESULT"
    return "OTHER"


def collect_figures(protocol_result=None, tlf_results=None, sap_result=None,
                    study_ctx=None) -> list[FigureItem]:
    """Every figure from the protocol + SAP + all TLF documents, de-duplicated by image content.
    CROSS-STUDY CONTAMINATION BLOCKER: a figure whose caption/surrounding text carries an EXPLICIT
    foreign study/protocol id (identity mismatch) is REJECTED (never a keyword blacklist)."""
    docs = []
    if protocol_result is not None and getattr(protocol_result, "pdf_bytes", None):
        docs.append(("Protocol", protocol_result))
    if sap_result is not None and getattr(sap_result, "pdf_bytes", None):
        docs.append(("SAP", sap_result))
    for r in (tlf_results or []):
        if getattr(r, "pdf_bytes", None):
            docs.append((getattr(r, "filename", "TLF"), r))
    gate = None
    if study_ctx is not None and getattr(study_ctx, "known", False):
        try:
            import study_gate as _sg
            gate = _sg.accepted
        except Exception:
            gate = None
    seen: set = set()
    seen_nums: set[str] = set()
    figs: list[FigureItem] = []
    for label, res in docs:
        # Same LoF tight-crop path as protocol Figure 1 / supplementary S-figures (crisp, no margins).
        try:
            import fitz

            _doc = fitz.open(stream=res.pdf_bytes, filetype="pdf")
            for f in _listed_figures_from_lof(_doc, source_label=label):
                key = (label, (f.number or "").lower())
                if key in seen_nums:
                    continue
                h = hashlib.md5(f.png).hexdigest()
                if h in seen:
                    continue
                if _png_near_black(f.png):
                    continue
                if gate is not None and not gate(f"{f.caption}\n{f.surrounding}", study_ctx):
                    continue
                seen.add(h)
                seen_nums.add(key)
                f.figure_type = classify_figure(f.caption, f.surrounding)
                f.figure_class = _figure_class(f)
                figs.append(f)
            _doc.close()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_figures")
        for f in _figures_from_pdf(res.pdf_bytes, label):
            key = (label, (f.number or "").lower())
            if f.number and key in seen_nums:
                continue
            h = hashlib.md5(f.png).hexdigest()
            if h in seen:
                continue
            # reject a figure that belongs to another study (embedded wrong-study content)
            if gate is not None and not gate(f"{f.caption}\n{f.surrounding}", study_ctx):
                continue
            if _png_near_black(f.png):
                continue                  # drop a failed/black render (usually a mis-detected
                                          # vector region, not a real figure)
            seen.add(h)
            if f.number:
                seen_nums.add(key)
            f.figure_type = classify_figure(f.caption, f.surrounding)
            f.figure_class = _figure_class(f)
            figs.append(f)
    if protocol_result is not None and getattr(protocol_result, "pdf_bytes", None):
        # Fallback: vector study-design schematic (Figure 1) when LoF caption path missed it.
        try:
            import csr_builder as _cb
            # The protocol's FLAT full-page study-design schematic has a precise, verified crop
            # (_SCHEMA_PAGE_CROP: no running header, no trailing "6.1.1 Schedule of Events" line).
            # In a fresh tool build the extraction already collects that page as Protocol Figure 1
            # with a LOOSE crop that keeps "6.1.1 Schedule of Events / … Table 4", and the fallback
            # below was then skipped (Dec-18 regression). When the full-page schematic is detected,
            # swap its precise PNG into that existing Study-Design Figure 1 (same id/caption/
            # narrative -> no duplicate, nothing else touched).
            try:
                import fitz as _fz_sch
                _d_sch = _fz_sch.open(stream=protocol_result.pdf_bytes, filetype="pdf")
                try:
                    _fp_sch = _cb._full_page_study_schema(_d_sch)
                finally:
                    _d_sch.close()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_figures")
                _fp_sch = None
            if _fp_sch and _fp_sch[0]:
                for _f1 in figs:
                    _f1_txt = f"{getattr(_f1, 'title', '')} {getattr(_f1, 'caption', '')}".lower()
                    if ((_f1.number or "") == "1" and (_f1.source_document or "") == "Protocol"
                            and "study design" in _f1_txt):
                        _f1.png = _fp_sch[0]
                        break
            if not any((f.number or "") == "1" and (f.source_document or "") == "Protocol"
                       for f in figs):
                sch = _cb._study_schema_figure(protocol_result)
                if sch and sch[0]:
                    png, capline = sch
                    h = hashlib.md5(png[:4096]).hexdigest()
                    if h not in seen and not _png_near_black(png):
                        seen.add(h)
                        tit = re.sub(r"(?i)^Figure\s+\S+\s*[:.\-]?\s*", "", capline).strip()
                        fi = FigureItem(
                            figure_id="fig_schema_" + h[:12], number="1", title=tit or "Study Design",
                            png=png, source_document="Protocol",
                            surrounding=capline or "Figure 1: Study Design",
                        )
                        fi.figure_type = classify_figure(fi.caption, fi.surrounding)
                        fi.figure_class = _figure_class(fi)
                        figs.append(fi)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_figures")
    _renumber_figures_csr(figs)
    return figs


# CSR reading order for figure numbering: explanatory/design (→ §9.1) first, then efficacy (→ §11),
# then safety (→ §12); each group in page order. Lower number sorts earlier.
_FIG_CSR_ORDER = {
    "STUDY_DESIGN": 0, "STUDY_FLOW": 0, "MECHANISM_OF_ACTION": 0, "DEVICE_DIAGRAM": 0,
    "ANATOMICAL_DIAGRAM": 0, "PROCESS_FLOW": 0,
    "PATIENT_DISPOSITION": 1, "VISIT_TIMELINE": 1,
    "EFFICACY": 2, "KAPLAN_MEIER": 2, "FOREST_PLOT": 2, "TREATMENT_RESPONSE": 2,
    "BIOMARKER": 2, "PK": 2,
    "SAFETY": 3, "LABORATORY": 3, "VITAL_SIGNS": 3, "ECG": 3,
}


def _renumber_figures_csr(figs) -> None:
    """Order figures in CSR reading order and assign one CSR sequence Figure 1..N.

    Source numbers are preserved in ``orig_number``; ``number`` is the CSR label used in §9 and §14.
    Toggle with ``CSR_RENUMBER_FIGURES`` (default 1 in .env / launchers)."""
    import os as _os

    _seq = _os.environ.get("CSR_RENUMBER_FIGURES", "1").strip().lower() not in (
        "0", "false", "no", "off")
    ordered = sorted(figs, key=lambda f: (_FIG_CSR_ORDER.get(getattr(f, "figure_type", ""), 9),
                                          getattr(f, "page", 0) or 0))
    for i, f in enumerate(ordered, 1):
        try:
            if not (getattr(f, "orig_number", "") or "").strip():
                f.orig_number = (getattr(f, "number", "") or "").strip()
            if _seq:
                f.number = str(i)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_figures")
    if isinstance(figs, list):
        figs[:] = ordered


def _png_near_black(png) -> bool:
    """True when a figure PNG is (near-)uniformly black/dark — a failed region render (commonly a
    mis-detected vector cluster), not a real figure. Needs Pillow; False (keep) if uncheckable."""
    if not png:
        return False
    try:
        from PIL import Image, ImageStat
        import io as _io
        st = ImageStat.Stat(Image.open(_io.BytesIO(png)).convert("L"))
        return st.mean[0] < 60 and st.stddev[0] < 25
    except Exception:
        return False


# ----------------------------------------------------------------- explanation generation
# Two-stage contract (spec #11): the model FIRST answers a fixed clinical/statistical checklist into
# a structured "reasoning" object, THEN writes natural CSR prose from it. The checklist is answered
# INTERNALLY — the prose must read like a CSR narrative, never a questionnaire.
_FIG_CHECKLIST = (
    "First, INTERNALLY answer this fixed checklist from the image + caption + surrounding text + "
    "protocol/SAP context (leave a field empty/null when the source does not support it — never "
    "guess): (A) what the figure shows, why it is in the CSR, and which endpoint/parameter/event it "
    "displays; (B) the analysis population and N if reported, the treatment/comparison groups, and "
    "the time period/visit/follow-up window; (C) what the x-axis and y-axis represent and the unit/"
    "statistical measure (%, n, mean, median, change from baseline, hazard, cumulative incidence, "
    "score, concentration, …); (D) the main pattern (increase/decrease/stable/fluctuating), "
    "meaningful between-group differences, the timepoint(s) where they are most apparent, any peaks/"
    "declines/crossings/plateaus and any outliers; (E) the magnitude of the difference/change and any "
    "CI / p-value / hazard ratio / odds ratio shown, and what they indicate (or, if none, that only a "
    "descriptive reading is supported); (F) what the pattern means for the endpoint, whether it is "
    "consistent with the Protocol/SAP-defined objective, and any needed qualification; (G) the single "
    "most important finding, stated without overstating the evidence."
)

_FIG_RULES = (
    "HARD RULES — MUST: identify the figure's purpose, population, groups and timeframe when "
    "available; explain the axes/units when useful; describe the main trend; report values ONLY when "
    "shown; mention statistics ONLY when displayed; connect the finding to the relevant Protocol/SAP "
    "endpoint; end with a concise evidence-based conclusion; keep the study's own terminology and "
    "statistical meaning. MUST NOT: invent or eyeball numbers, p-values, confidence intervals or "
    "treatment differences; infer statistical significance from visual separation; infer clinical "
    "significance from statistical significance; claim superiority without a supporting analysis; "
    "claim safety merely because no signal is visible; claim 'no difference' because curves look "
    "similar; import content from another figure or an unrelated study; use Protocol planned values "
    "or SAP planned analyses as ACTUAL results; repeat the accompanying table or the caption; or "
    "repeat the same conclusion. Avoid filler ('provides valuable insights', 'clearly demonstrates', "
    "'it is important to note', 'highlights the effectiveness', 'very significant'). "
    "NUMBERS AND COMPARISON (user rule): whenever the figure or its caption DISPLAYS numbers — "
    "counts (n/N), percentages, means/medians, rates, times, scores, doses, hazard/odds ratios, CIs, "
    "p-values — quote the key values with the group/timepoint/stage each belongs to, say in plain "
    "words what each value represents, and explicitly COMPARE them (between treatment groups, "
    "timepoints or flow stages): which is higher/lower/faster/longer and by how much, using only "
    "the displayed values (a difference or proportion may be derived only by exact arithmetic on "
    "displayed numbers, e.g. '74 of 80 randomized participants (92.5%) completed both periods'). "
    "This applies equally to participant-flow / disposition diagrams that show counts. "
    "For study-design, trial-flow, visit-schedule, device, or mechanism schematics that display NO "
    "numeric results: describe the sequence in ONE paragraph and leave "
    "paragraph_2 empty — do NOT add a second paragraph stating that no medians, percentages, hazard "
    "ratios, or p-values appear, that the figure is 'not an outcome figure', or that conclusions are "
    "limited to design rather than treatment effect."
)

_FIG_CONTRACT = (
    _FIG_CHECKLIST + " "
    "THEN write the explanation as CSR prose in TWO paragraphs — paragraph 1 = what the figure shows "
    "(purpose, population, groups, timeframe, endpoint, axes/measure, overall pattern); paragraph 2 = "
    "what it means (main differences/trends, magnitude where shown, key timepoints, statistics where "
    "shown, clinical interpretation vs the prespecified endpoint, and one concise conclusion). "
    "Paragraph 2 MUST cite the specific numerical values displayed in the figure (with their groups/"
    "timepoints), describe what they show, and compare them against each other so the summary adds "
    "quantitative value beyond the image (see NUMBERS AND COMPARISON). "
    "SYNTHESISE the sources into natural prose — do NOT write 'the Protocol states', 'the SAP states' "
    "or 'the TLF shows', and do NOT print the checklist as questions/answers. Distinguish OBSERVATION "
    "from INTERPRETATION. " + _FIG_RULES + " "
    "Also give a ONE-sentence short reference explanation for where the figure is only cross-"
    "referenced, and a one-line key takeaway. "
    "AND a PLAIN-LANGUAGE explanation ('layman_explanation'): 2-4 short sentences a non-expert "
    "(a patient or layperson) can understand — NO jargon, NO statistical symbols or p-values; if a "
    "clinical term is unavoidable, explain it in everyday words. Say, in plain terms, what the "
    "picture is showing, what was being compared, and — connecting the study's own documents — what "
    "the study was trying to find out and what this picture suggests about it. Do not add numbers "
    "or claims beyond what the figure and the provided context support. "
    "Reply with ONE JSON object and nothing else, in this shape (fill reasoning from the checklist; "
    "empty string/null where unsupported): "
    '{"reasoning": {"population": "", "population_n": null, "treatment_groups": [], '
    '"timeframe": "", "endpoint": "", "x_axis": "", "y_axis": "", "unit": "", '
    '"statistical_measure": "", "main_pattern": "", "key_findings": [], '
    '"important_timepoints": [], "magnitude": [], "statistical_results": [], "outliers": [], '
    '"clinical_context": "", "consistent_with_endpoint": "", "limitations": []}, '
    '"paragraph_1": "...", "paragraph_2": "...", "short_explanation": "...", '
    '"layman_explanation": "...", "key_takeaway": "...", "confidence": 0.0}'
)

_FIG_SYSTEM = (
    "You are an experienced clinical study report writer adding a figure explanation to an ICH E3 "
    "Clinical Study Report, using the figure's caption, the surrounding text and the protocol/SAP "
    "context provided. " + _FIG_CONTRACT
)


_FIG_SYSTEM_VISION = (
    "You are an experienced clinical study report writer adding a figure explanation to an ICH E3 "
    "Clinical Study Report. The figure IMAGE is provided — READ it directly (axes and units, the "
    "curves/bars/points, the treatment groups and legend, any censoring marks, error bars, "
    "reference lines or annotations) and combine it with the caption, surrounding text and the "
    "protocol/SAP context provided. Report only values/patterns clearly readable in the image or "
    "stated in the text. " + _FIG_CONTRACT
)


def _downscale_png(png: bytes, max_side: int = 1100) -> bytes:
    """Downscale a figure PNG to a bounded JPEG so it fits the model's vision context."""
    from io import BytesIO
def _vision_max_side() -> int:
    try:
        # 1800 (was 1280): figure plots carry small printed labels (forest-plot CIs, data-point
        # values) that are unreadable once downscaled to 1280; 1800 keeps typical figures near native
        # resolution so the model can transcribe them, still capped at 2048 to bound vision context.
        return max(800, min(int(os.environ.get("CSR_FIGURE_VISION_MAX_SIDE", "1800")), 2048))
    except ValueError:
        return 1280


def _downscale_png(png: bytes, max_side: int | None = None) -> bytes:
    """Downscale for the LLM vision call only — Word export keeps the full-resolution ``fig.png``."""
    from io import BytesIO

    from PIL import Image

    if max_side is None:
        max_side = _vision_max_side()
    try:
        qual = max(75, min(int(os.environ.get("CSR_FIGURE_VISION_JPEG_QUALITY", "90")), 95))
    except ValueError:
        qual = 90
    img = Image.open(BytesIO(png)); img.load(); img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > max_side:
        s = max_side / max(w, h)
        img = img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    buf = BytesIO(); img.save(buf, format="JPEG", quality=qual, optimize=True)
    return buf.getvalue()   # (was missing: every figure vision call was sent WITHOUT its image)


def _prompt(fig: FigureItem, section: str, vision: bool = False) -> str:
    focus = _TYPE_FOCUS.get(fig.figure_type, "the subject, major elements and the relationship shown")
    band_label, band_min, band_max = _length_band(fig)
    fig.word_target = band_label
    tmpl = _template_hint(fig)
    head = ("The figure IMAGE is attached — read it directly.\n" if vision else "")
    # Protocol (clinical WHY) + SAP (analytical HOW) context for the figure's mapped variable, so
    # paragraph 1 synthesises all three sources instead of only the caption/surrounding text.
    ctx = ""
    if fig.protocol_context:
        ctx += (f"\nPROTOCOL CONTEXT (why this endpoint matters / how it is defined — use for "
                f"clinical context, do NOT quote verbatim):\n{fig.protocol_context[:600]}\n")
    if fig.sap_context:
        ctx += (f"\nSAP CONTEXT (how the variable is analysed / population — use for analytical "
                f"context):\n{fig.sap_context[:400]}\n")
    return (
        f"{head}CSR SECTION: {section} (Tables, Figures and Graphs)\n"
        f"FIGURE NUMBER: {fig.number or '(unnumbered)'}\n"
        f"FIGURE CAPTION/TITLE: {fig.title or '(no caption text)'}\n"
        f"FIGURE TYPE (detected): {fig.figure_type}\n"
        + (f"MAPPED STUDY VARIABLE: {fig.variable}\n" if fig.variable else "")
        + f"FOR THIS FIGURE TYPE, address where supported: {focus}.\n"
        + f"NARRATIVE TEMPLATE — {tmpl}\n"
        + f"TARGET LENGTH: {band_label} total, across the two paragraphs (this figure's complexity "
        f"band). Do NOT pad a simple figure to this maximum; use the shorter end when the figure is "
        f"simple, and only approach {band_max} words when the figure genuinely requires it.\n"
        + ctx
        + f"\nSURROUNDING SOURCE TEXT (the figure's own evidence — do not exceed it):\n"
        f"{fig.surrounding[:1200]}\n\n"
        + (
            f"FIGURE FOOTNOTES / ABBREVIATIONS (verbatim below the figure in source — use to "
            f"interpret symbols, censoring, and definitions; do not repeat this block verbatim "
            f"in the narrative; it is printed after the figure in the CSR):\n"
            f"{fig.footnote.strip()[:3000]}\n\n"
            if (fig.footnote or "").strip()
            else ""
        )
        + "Answer the checklist internally, then write the two-paragraph explanation as the specified "
        "JSON (with the filled reasoning object). Paragraph 1 = what the figure shows (purpose, "
        "population, groups, timeframe, endpoint, axes/measure, overall pattern); paragraph 2 = what "
        "it means (differences/trends, magnitude and statistics where shown, interpretation vs the "
        "prespecified endpoint, one conclusion). "
        "CRITICAL — when the figure prints numeric data labels (percentages such as 92.8%, counts "
        "such as 77/83, p-values, risk ratios, confidence intervals, means), you MUST transcribe the "
        "key values EXACTLY as shown and compare the groups using them. Never write that values, "
        "differences or significance are 'not provided' / 'not shown' when they are visibly printed "
        "on the figure — read them off the image. "
        "Synthesise naturally — never write 'the Protocol/SAP/TLF states', and never print the checklist."
    )


def _ocr_figure_text(png: bytes) -> str:
    """USER (Dec-24): read the labels and values PRINTED on a figure image with Tesseract OCR (free,
    no API, no daily limit; installed in the Docker images). Returns '' when OCR is unavailable."""
    try:
        import csr_synopsis as _cs
        import ocr_preprocess as _op
        tessdata = _cs.find_tessdata()
        if tessdata is None and not _op.find_tesseract_binary():
            return ""
        # OpenCV clean-up + Tesseract "sparse text" mode (measured best for charts / forest plots);
        # falls back to PyMuPDF's built-in OCR call when the tesseract program is not on the system.
        clean = _op.preprocess_for_ocr(png)
        txt = _op.tesseract_cli(clean, psm=11) or _op.ocr_image(clean, tessdata)
        # publication decimals use a middle dot ("1·30"), which OCR reads as a hyphen ("1-30",
        # "1-05-1-54"): restore the decimal point for digit + separator + exactly two digits.
        txt = re.sub(r"(?<![\d.])(\d{1,3})[-\u00b7\u2022\u2219](\d{2})(?!\d)", r"\1.\2", txt)
        return re.sub(r"[ \t]+", " ", txt).strip()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_figures ocr")
        return ""


def _drop_unsupported_numbers(text: str, allowed: str) -> str:
    """Remove every sentence that quotes a number not present in `allowed` (the figure's OCR text +
    caption + source text). Decimal commas/middle dots are treated alike. Protects a figure summary
    written without viewing the image from invented values."""
    if not (text or "").strip():
        return text or ""
    norm = lambda v: v.replace("\u00b7", ".").replace(",", ".")
    ok = {norm(v) for v in re.findall(r"\d+(?:[.,\u00b7]\d+)?", allowed or "")}
    keep = []
    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", text):
        nums = [norm(v) for v in re.findall(r"\d+(?:[.,\u00b7]\d+)?", sent)]
        if all(n in ok for n in nums):
            keep.append(sent)
    return " ".join(keep).strip()


def _fallback(fig: FigureItem) -> tuple[str, str, str]:
    """Conservative, source-grounded explanation when the model is unavailable or unusable -- no
    invented content; the figure is flagged for review."""
    subj = fig.title or "the reported study measurements"
    p1 = (f"This figure presents a graphical summary of {subj.lower()}. It displays the elements "
          "shown in the source figure across the assessment or analysis dimensions depicted.")
    p2 = ("The figure provides visual context for the corresponding results in the study report. "
          "Additional source context may be required to provide a more specific interpretation of "
          "the displayed pattern.")
    return p1, p2, subj

    ctx = (fig.protocol_context or "").strip()
    if ctx:
        p1 += (
            " In the protocol, this visualization relates to the study design and assessments as "
            f"follows: {ctx[:420].rstrip()}."
        )
    sur = (fig.surrounding or "").strip()
    if sur and len(sur) > 80 and not ctx:
        p1 += f" Source context: {sur[:320].rstrip()}."
    p2 = ("The figure provides visual context for the corresponding results in the study report and "
          "should be read together with the protocol-defined endpoints and analysis populations "
          "described in the related tables.")
    if (fig.footnote or "").strip():
        p2 += " Symbol and abbreviation meanings are defined in the figure footnotes below."
    return p1, p2, subj


def attach_protocol_context_for_figures(
    figs,
    protocol_result=None,
    *,
    study_design: str = "",
    objectives_md: str = "",
) -> None:
    """Attach protocol clinical context so figure explanations cite study relevance, not only pixels."""
    design = (study_design or "").strip()
    if not design and protocol_result is not None:
        try:
            import csr_builder as _cb

            dv = _cb._extract_study_design(protocol_result)
            design = (getattr(dv, "value", "") or "").strip()
        except Exception:
            design = ""
    obj = (objectives_md or "").strip()[:1200]
    for f in figs or []:
        if getattr(f, "protocol_context", ""):
            continue
        ft = (f.figure_type or "").upper()
        blob = f"{f.title} {f.surrounding}".lower()
        if ft in {
            "STUDY_DESIGN", "STUDY_FLOW", "VISIT_TIMELINE", "PATIENT_DISPOSITION", "DEVICE_DIAGRAM",
            "PROCESS_FLOW", "MECHANISM_OF_ACTION",
        }:
            f.protocol_context = (design or (f.surrounding or "")[:600])[:800]
        elif ft in {"EFFICACY", "KAPLAN_MEIER", "FOREST_PLOT", "TREATMENT_RESPONSE", "BIOMARKER"}:
            f.protocol_context = obj or (f.surrounding or "")[:600]
        elif re.search(r"design|schema|flow|schedule|visit|crossover|randomi", blob):
            f.protocol_context = (design or (f.surrounding or "")[:500])[:800]
        elif re.search(r"efficacy|endpoint|pgi|amra|attack|hae", blob):
            f.protocol_context = (obj or (f.surrounding or "")[:500])[:800]


def explain_figure(
    fig: FigureItem,
    section: str = "14",
    *,
    use_vision: bool = True,
    force_fresh: bool = False,
    repair_vision: bool = False,
) -> FigureItem:
    """Generate the figure's own explanation. When `use_vision` and an image is present, the figure
    is READ by the model directly (via the pre-patch gateway, bypassing the scanned-page-only gate);
    it falls back to a text-only pass, then to conservative wording (REVIEW_REQUIRED). Grounded on
    the image + caption + surrounding text; never invents values.

    `force_fresh=True` (used by the reviewer's Regenerate button) appends a unique nonce to the
    prompt so the shared response cache is bypassed and the model is genuinely re-run even when the
    inputs are unchanged."""
    data = None
    used_vision = False
    # CSR_FIGURE_FORCE_FRESH=1: bypass the shared JSON response cache so each figure is RE-READ by
    # vision instead of reusing a stale (possibly text-only/descriptive) cached explanation. Needed
    # because a warm rebuild otherwise serves prior figure narratives that never read the plot and
    # therefore omit the printed statistics (percentages, hazard ratios, CIs) the prompt requires.
    if not force_fresh and os.environ.get("CSR_FIGURE_FORCE_FRESH", "").strip().lower() in (
            "1", "true", "yes", "on"):
        force_fresh = True
    nonce = ("\n<!-- regenerate:%s -->" % os.urandom(6).hex()) if force_fresh else ""
    try:
        import pip_bridge
        gw = pip_bridge.vision_json_gateway(repair=repair_vision)
        orig = getattr(pip_bridge, "_ORIG_JSON", None)
        # The figure vision pass must use the GENUINE gateway.json (_REAL_JSON), NOT _ORIG_JSON.
        # _ORIG_JSON routes through the marker-gated gateway, which only forwards an image to the
        # model when the system prompt carries the table/OCR marker; a figure prompt has neither, so
        # the gate silently DROPS the image and the model answers "without the image" (no statistics).
        # _REAL_JSON (captured pre-patch) delivers the image, so the model actually reads the plot.
        # vision_json_with_fallback = the genuine gateway.json (NVIDIA first) + the free Google Gemini
        # vision fallback when an NVIDIA image request fails (USER Dec-24).
        vision_call = (getattr(pip_bridge, "vision_json_with_fallback", None)
                       or getattr(pip_bridge, "_REAL_JSON", None) or orig)
        # 1) vision pass: read the figure image directly when one is present
        if use_vision and getattr(fig, "png", None) and vision_call is not None:
            try:
                imgs = [_downscale_png(fig.png)]
                resp = pip_bridge.run_sync(
                    vision_call(gw, system=_FIG_SYSTEM_VISION,
                         prompt=_prompt(fig, section, vision=True) + nonce,
                         images=imgs, max_tokens=1200))
                if resp is not None and isinstance(resp.data, dict) and \
                        (resp.data.get("paragraph_1") or resp.data.get("paragraph_2")):
                    data = resp.data
                    used_vision = True
                # USER (Dec-24): an INCOMPLETE NVIDIA reply (a paragraph missing) is unusable -> ask
                # the free vision fallback models for a complete explanation; keep NVIDIA's partial
                # reply only if no fallback model gives a complete one.
                _complete = lambda r: (isinstance(getattr(r, "data", None), dict)
                                       and str(r.data.get("paragraph_1") or "").strip()
                                       and str(r.data.get("paragraph_2") or "").strip())
                if not (data and str(data.get("paragraph_1") or "").strip()
                        and str(data.get("paragraph_2") or "").strip()) \
                        and hasattr(pip_bridge, "vision_json_fallback_only"):
                    _fbr = pip_bridge.run_sync(pip_bridge.vision_json_fallback_only(
                        system=_FIG_SYSTEM_VISION, prompt=_prompt(fig, section, vision=True) + nonce,
                        images=imgs, max_tokens=2000, accept=_complete))
                    if _fbr is not None:
                        data = _fbr.data
                        used_vision = True
            except Exception:
                data = data if data else None
        # 2) text-only pass (no image, or vision unavailable/empty). USER (Dec-24): the figure image
        #    is first OCR'd (Tesseract -- free, unlimited, works in the Docker deployment) so the text
        #    model sees the values PRINTED on the figure; numbers it was not given are removed below.
        _ocr = ""
        if data is None and getattr(fig, "png", None):
            _ocr = _ocr_figure_text(fig.png)
            fig._ocr_text = _ocr
        if data is None and orig is not None:
            _p = _prompt(fig, section)
            if _ocr:
                _p += ("\n\nTEXT READ FROM THE FIGURE IMAGE BY OCR (the figure itself could not be "
                       "viewed). Use it ONLY to name what the figure shows (endpoints, groups, subgroups, "
                       "axes). OCR mixes up which value belongs to which row, so do NOT quote any number "
                       "from it -- quote numbers only if they appear in the source text above:\n"
                       + _ocr[:4000])
            else:
                _p += ("\n\nThe figure image could not be read. Do NOT state any numeric value that "
                       "does not appear in the source text above.")
            resp = pip_bridge.run_sync(
                orig(gw, system=_FIG_SYSTEM, prompt=_p + nonce, images=None, max_tokens=1100))
            if resp is not None and isinstance(resp.data, dict):
                data = resp.data
    except Exception:
        data = None

    if data:
        fig.para1 = str(data.get("paragraph_1", "") or "").strip()
        fig.para2 = str(data.get("paragraph_2", "") or "").strip()
        if not used_vision:
            # USER (Dec-24): written WITHOUT viewing the figure -> keep only numbers present in the
            # caption / source text (OCR numbers are NOT trusted: rows get mixed up); flag for review.
            _allowed = " ".join([fig.title or "",
                                 fig.caption if hasattr(fig, "caption") else "", fig.surrounding or "",
                                 getattr(fig, "footnote", "") or ""])
            fig.para1 = _drop_unsupported_numbers(fig.para1, _allowed)
            fig.para2 = _drop_unsupported_numbers(fig.para2, _allowed)
            fig._needs_number_review = True
        fig.short_explanation = str(data.get("short_explanation", "") or "").strip()
        fig.layman = str(data.get("layman_explanation", "") or "").strip()
        fig.key_takeaway = str(data.get("key_takeaway", "") or "").strip()
        # #11 structured figure-understanding object: keep what the model derived, plus the
        # deterministic identity we already hold (so the audit object is self-contained).
        rz = data.get("reasoning")
        if isinstance(rz, dict):
            rz = {k: v for k, v in rz.items() if v not in (None, "", [], {})}
            rz.update({"figure_id": fig.figure_id, "figure_number": fig.number,
                       "title": fig.title, "figure_type": fig.figure_type,
                       "section": section, "source_document": fig.source_document})
            if fig.related_tables:
                rz.setdefault("supporting_tlf", list(fig.related_tables))
            fig.reasoning = rz
        try:
            fig.confidence = float(data.get("confidence", 0.0) or 0.0)
        except Exception:
            fig.confidence = 0.0
        if fig.para1 or fig.para2:
            # Senior-medical-writer QA of the (drafted) figure explanation against the figure's own
            # caption/title/context -- grounded, cached, no-op when disabled.
            try:
                import csr_claude_review as _rev
                if _rev.enabled():
                    _src = f"Figure {getattr(fig,'number','')}: {fig.title}\n{(fig.surrounding or '')[:1500]}"
                    _draft = (fig.para1 + ("\n\n" + fig.para2 if fig.para2 else "")).strip()
                    _fixed = _rev.review_against("figure", f"explanation of Figure {getattr(fig,'number','')}",
                                                 _draft, _src)
                    if _fixed and _fixed != _draft:
                        _ps = re.split(r"\n\s*\n", _fixed, 1)
                        fig.para1 = _ps[0].strip()
                        fig.para2 = (_ps[1].strip() if len(_ps) > 1 else "")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_figures")
            if not fig.short_explanation:                      # derive from the first sentence
                fig.short_explanation = re.split(r"(?<=[.!?])\s+", fig.para1, 1)[0] if fig.para1 \
                    else ""
            fig.vision_read = used_vision
            fig.review_status = "REVIEW_REQUIRED" if fig.confidence < 0.6 else "GENERATED"
            if getattr(fig, "_needs_number_review", False):
                fig.review_status = "REVIEW_REQUIRED"     # written without viewing the image
            return fig
    # fallback
    fig.para1, fig.para2, fig.key_takeaway = _fallback(fig)
    _scrub_figure_meta_disclaimers(fig)
    fig.short_explanation = re.split(r"(?<=[.!?])\s+", fig.para1, 1)[0] if fig.para1 else ""
    subj = (fig.title or "the study measurements").strip().rstrip(".")
    fig.layman = (f"This picture is a chart from the study showing {subj.lower()}. A fuller plain-"
                  "language explanation needs the source context, which was not available here.")
    fig.confidence = 0.0
    fig.review_status = "REVIEW_REQUIRED"
    return fig


_META_FIG_P2 = re.compile(
    r"(?is)\b(?:no numeric|not an outcome figure|not a[n]?\s+outcome|"
    r"no medians?|hazard ratios?.*reportable|p-values? are (?:not )?reportable|"
    r"rather than a treatment effect|sole conclusion is the sequence|"
    r"descriptive reading is supported|statistics are not (?:shown|displayed|reportable))\b"
)


def _scrub_figure_meta_disclaimers(fig) -> None:
    """Drop boilerplate 'no efficacy numbers' second paragraphs from design/flow figure summaries."""
    ft = (getattr(fig, "figure_type", "") or "").upper()
    fcls = (getattr(fig, "figure_class", "") or "").upper()
    designish = ft in _SIMPLE_TYPES or fcls == "PROTOCOL_EXPLANATORY"
    p2 = (getattr(fig, "para2", "") or "").strip()
    if not p2:
        return
    if designish or _META_FIG_P2.search(p2):
        low = p2.lower()
        if (_META_FIG_P2.search(p2) or
                ("no numeric" in low and ("reportable" in low or "outcome figure" in low))):
            setattr(fig, "para2", "")
            return
        sentences = re.split(r"(?<=[.!?])\s+", p2)
        kept = [s for s in sentences if s.strip() and not _META_FIG_P2.search(s)]
        setattr(fig, "para2", " ".join(kept).strip())


def figure_explanation_text(fig) -> str:
    """Joined §14 figure narrative (paragraph 1 + 2) for export and capture."""
    _scrub_figure_meta_disclaimers(fig)
    p1 = (getattr(fig, "para1", None) or "").strip()
    p2 = (getattr(fig, "para2", None) or "").strip()
    if p1 and p2:
        return f"{p1}\n\n{p2}"
    return p1 or p2 or (getattr(fig, "short_explanation", None) or "").strip()


def explain_figures_missing(
    figs, section: str = "14", *, max_workers: int = 4, on_done=None, repair_vision: bool = True
):
    """Re-run vision explanation only for figures that still lack paragraph text."""
    need = [f for f in (figs or []) if not figure_explanation_text(f)]
    if not need:
        return figs
    workers = max(1, min(int(max_workers), len(need)))
    done = 0

    def _one(f):
        return explain_figure(f, section, repair_vision=repair_vision)

    if workers == 1:
        for f in need:
            try:
                _one(f)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_figures")
            done += 1
            if on_done:
                on_done(done, len(need))
        return figs
    from concurrent.futures import ThreadPoolExecutor, as_completed

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_one, f): f for f in need}
        for fut in as_completed(futs):
            try:
                fut.result()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_figures")
            done += 1
            if on_done:
                on_done(done, len(need))
    return figs


def explain_figures(figs, section: str = "14", *, max_workers: int = 4, on_done=None):
    """Explain every figure CONCURRENTLY and return the (same, in-place-mutated) list in order.

    Runs up to `max_workers` figures at once on a thread pool, without
    changing any individual result (`explain_figure` is called exactly as the serial path
    does). `on_done(completed, total)` is invoked after each figure finishes, for progress.
    One figure failing never aborts the batch."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    figs = list(figs or [])
    total = len(figs)
    if total == 0:
        return figs
    workers = max(1, min(int(max_workers), total))
    done = 0
    if workers == 1:                                  # preserve the simple serial path for N=1
        for f in figs:
            try:
                explain_figure(f, section)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_figures")
            done += 1
            if on_done:
                on_done(done, total)
        return figs
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(explain_figure, f, section): f for f in figs}
        for fut in as_completed(futs):
            try:
                fut.result()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_figures")
            done += 1
            if on_done:
                on_done(done, total)
    return figs


# ----------------------------------------------------------------- figure↔table cross-validation
_POP_RE = re.compile(
    r"\b(intention[- ]to[- ]treat|\bitt\b|full\s+analysis\s+set|\bfas\b|per[- ]protocol|\bpp\b|"
    r"safety\s+(set|population)|efficacy\s+(set|population)|m?itt|randomi[sz]ed\s+set)\b", re.I)


def _pop_token(text: str) -> str:
    m = _POP_RE.search(text or "")
    if not m:
        return ""
    t = m.group(0).lower()
    if "itt" in t or "intention" in t or "fas" in t or "full analysis" in t:
        return "ITT/FAS"
    if "per-protocol" in t or "per protocol" in t or t == "pp":
        return "PP"
    if "safety" in t:
        return "SAFETY"
    return t.upper()


def figure_blob(f) -> str:
    """Searchable text for routing a figure to a CSR section."""
    parts = [
        getattr(f, "title", "") or "",
        getattr(f, "caption", "") or "",
        (getattr(f, "surrounding", "") or "")[:2000],
        " ".join(getattr(f, "related_tables", None) or []),
    ]
    return "\n".join(p for p in parts if p).strip()


def _s12_figure_eligible(f) -> bool:
    if getattr(f, "user_removed", False):
        return False
    if getattr(f, "figure_class", "") == "PROTOCOL_EXPLANATORY":
        return False
    blob = figure_blob(f)
    dom = (getattr(f, "domain", "") or "").upper()
    ft = (getattr(f, "figure_type", "") or "").upper()
    if dom == "EFFICACY" or ft in {"EFFICACY", "BIOMARKER"}:
        if not re.search(
            r"adverse|safety|\bae\b|\bsae\b|death|fatal|laborator|vital|\becg\b|exposure|compliance",
            blob, re.I):
            return False
    return bool(blob)


def _infer_single_s12_section(f, blob: str) -> str | None:
    """Pick at most one §12 subsection from caption/type (specific-before-generic)."""
    dom = (getattr(f, "domain", "") or "").upper()
    ft = (getattr(f, "figure_type", "") or "").upper()
    if dom == "EFFICACY" and ft in {"EFFICACY", "BIOMARKER", "KAPLAN_MEIER", "FOREST_PLOT"}:
        if not re.search(
            r"death|fatal|mortalit|adverse|\bae\b|\bsae\b|laborator|vital|\becg\b|exposure", blob, re.I):
            return None
    if dom not in ("SAFETY", "EFFICACY", "") and ft not in {
        "SAFETY", "LABORATORY", "VITAL_SIGNS", "ECG", "KAPLAN_MEIER", "SURVIVAL", "OTHER",
        "LINE_GRAPH", "BAR_CHART",
    }:
        return None
    if re.search(r"exposure|compliance|duration\s+of\s+treatment", blob, re.I):
        return "12.1"
    if re.search(r"listing|by\s+patient|subject[- ]?level|line\s+listing", blob, re.I):
        return "12.2.4"
    if re.search(r"treatment[- ]?related|drug[- ]?related|causality", blob, re.I):
        return "12.2.3"
    if re.search(r"serious\s+adverse|\bsae(s)?\b", blob, re.I):
        return "12.3"
    if re.search(r"\bdeath(s)?\b|\bfatal|mortalit|cause\s+of\s+death", blob, re.I):
        return "12.4"
    if re.search(
        r"summary\s+of\s+(adverse|treatment[- ]?emergent|safety)|overall\s+summary.*adverse|"
        r"overview\s+of\s+adverse|brief\s+summary.*adverse",
        blob, re.I,
    ):
        return "12.2.1"
    if ft == "VITAL_SIGNS" or ft == "ECG" or re.search(
        r"vital\s+sign|\becg\b|electrocardiog|physical\s+exam|blood\s+pressure|heart\s+rate",
        blob, re.I,
    ):
        return "12.6"
    if ft == "LABORATORY" or re.search(
        r"laborator|h[ae]matolog|chemistr|shift\s+table|biochem", blob, re.I,
    ):
        if re.search(r"summary|shift|abnormal|clinically\s+meaningful|overview", blob, re.I):
            return "12.5"
        return "12.5.1"
    if re.search(r"\bincidence\b|\bfrequenc|\bteae\b", blob, re.I):
        return "12.2.2"
    if re.search(r"adverse|safety", blob, re.I):
        return "12.2.2"
    return None


def _tlf_by_related_name(tname: str, tlf_items):
    tn = re.sub(r"\s+", " ", (tname or "").lower()).strip()
    if not tn:
        return None
    for it in tlf_items or []:
        nm = re.sub(r"\s+", " ", (getattr(it, "name", "") or "").lower()).strip()
        if nm == tn or tn in nm or nm in tn:
            return it
    return None


def section_for_related_table(tname: str, tlf_items, table_sections: dict) -> str | None:
    """§12 subsection that hosts the TLF table named in a figure's `related_tables`."""
    table_sections = dict(table_sections or {})
    key_by_name = {
        re.sub(r"\s+", " ", (getattr(it, "name", "") or "").lower()).strip(): (
            getattr(it, "key", None) or getattr(it, "name", None) or id(it))
        for it in (tlf_items or [])
    }
    tn = re.sub(r"\s+", " ", (tname or "").lower()).strip()
    if not tn:
        return None
    tk = key_by_name.get(tn)
    for key in (tname, tn, tk):
        if key is None:
            continue
        sec = table_sections.get(key)
        if sec:
            return sec
    for name_norm, tid in key_by_name.items():
        if not name_norm:
            continue
        if tn == name_norm or tn in name_norm or name_norm in tn:
            sec = table_sections.get(tid) or table_sections.get(name_norm)
            if sec:
                return sec
    return None


def figure_belongs_in_section(
    f,
    section: str,
    *,
    tlf_items=None,
    table_sections=None,
) -> bool:
    """True when this figure genuinely matches the §12 subsection (same gates as related tables)."""
    import section12_contracts as s12

    if not _s12_figure_eligible(f):
        return False
    term = s12._S12_RULE_NAME_TERMS.get(section)
    if not term:
        return False
    blob = figure_blob(f)
    ft = (getattr(f, "figure_type", "") or "").upper()
    table_sections = dict(table_sections or {})

    for tname in getattr(f, "related_tables", None) or []:
        if section_for_related_table(tname, tlf_items, table_sections) != section:
            continue
        tbl = _tlf_by_related_name(tname, tlf_items)
        if tbl is None:
            return True
        v = s12.validate_table_for_section(tbl, section)
        if v.accepted:
            return True

    if section == "12.6" and (
        ft in ("VITAL_SIGNS", "ECG")
        or re.search(
            r"vital\s+sign|\becg\b|electrocardiog|physical\s+exam|blood\s+pressure", blob, re.I)
    ):
        return True
    if section in ("12.5", "12.5.1") and ft == "LABORATORY":
        if section == "12.5":
            return bool(re.search(
                r"summary|shift|abnormal|clinically\s+meaningful|laborator", blob, re.I))
        return True

    if not term.search(blob):
        return False

    if section == "12.2.4":
        return bool(re.search(r"listing|by\s+patient|subject[- ]?level|line\s+listing", blob, re.I))
    if section == "12.2.3":
        return bool(re.search(
            r"treatment[- ]?related|drug[- ]?related|causality|related\s+adverse", blob, re.I))
    if section == "12.3":
        return bool(re.search(r"serious\s+adverse|\bsae(s)?\b|significant\s+adverse", blob, re.I))
    if section == "12.4":
        return bool(re.search(r"\bdeath(s)?\b|\bfatal|mortalit|cause\s+of\s+death", blob, re.I))
    if section == "12.1":
        return bool(re.search(
            r"exposure|compliance|duration\s+of\s+(exposure|treatment)|dose(?:s)?\s+administered",
            blob, re.I))
    if section == "12.2.1":
        return bool(re.search(
            r"summary|overview|brief|overall.*adverse|subjects\s+with\s+.*adverse", blob, re.I))
    if section == "12.2.2":
        if re.search(r"listing|by\s+patient|subject[- ]?level", blob, re.I):
            return False
        return bool(re.search(r"\bincidence\b|\bfrequenc|\bteae\b|adverse\s+event", blob, re.I))
    if section == "12.5":
        return bool(
            ft == "LABORATORY"
            or re.search(
                r"laborator|shift|abnormal|clinically\s+meaningful|summary.*laborator",
                blob, re.I))
    if section == "12.5.1":
        if ft == "VITAL_SIGNS" or ft == "ECG":
            return False
        return bool(ft == "LABORATORY" or re.search(
            r"laborator|h[ae]matolog|chemistr|parameter|shift\s+table", blob, re.I))
    if section == "12.6":
        return bool(ft in ("VITAL_SIGNS", "ECG") or re.search(
            r"vital\s+sign|\becg\b|electrocardiog|physical\s+exam|blood\s+pressure", blob, re.I))
    return True


def safety_figure_routing(
    figures,
    tlf_items=None,
    *,
    table_sections: dict | None = None,
) -> dict[str, list]:
    """Route TLF safety figures to §12 subsections (same rule terms as section12_contracts tables).

    `table_sections` maps TLF table key/name -> CSR subsection (e.g. the table's display home); figures
    linked via `related_tables` co-route with their table."""
    import section12_contracts as s12

    routes: dict[str, list] = {k: [] for k in s12._S12_RULE_NAME_TERMS}
    table_sections = dict(table_sections or {})

    seen_per_sec: dict[str, set] = {k: set() for k in routes}

    def _place(f, sec: str) -> bool:
        if sec not in routes:
            return False
        if not figure_belongs_in_section(
                f, sec, tlf_items=tlf_items, table_sections=table_sections):
            return False
        fid = id(f)
        if fid in seen_per_sec[sec]:
            return False
        routes[sec].append(f)
        seen_per_sec[sec].add(fid)
        return True

    for f in figures or []:
        if not _s12_figure_eligible(f):
            continue
        blob = figure_blob(f)
        anchored = False
        for tname in getattr(f, "related_tables", None) or []:
            sec = section_for_related_table(tname, tlf_items, table_sections)
            if _place(f, sec):
                anchored = True
        for assign in getattr(f, "section_assignments", None) or []:
            s = str(assign).strip()
            if not re.match(r"12(?:\.\d+)*$", s):
                continue
            if _place(f, s):
                anchored = True
        if anchored:
            continue
        home = _infer_single_s12_section(f, blob)
        if home:
            _place(f, home)
    return routes


def cross_validate(figures, tlf_items=None) -> None:
    """(#26) For each figure, link the TLF TABLE(s) that report the same endpoint (shared salient
    terms) and flag FIGURE_TABLE_CONFLICT when the figure and a matched table state DIFFERENT
    analysis populations for the same endpoint. Conservative: no population token on either side =>
    no conflict (never a false alarm)."""
    tlf_items = tlf_items or []
    for f in figures or []:
        terms = _fig_terms(f)
        if not terms:
            continue
        fig_pop = _pop_token(f"{f.title} {f.surrounding[:200]}")
        conflict = False
        for it in tlf_items:
            name = getattr(it, "name", "") or ""
            nl = name.lower()
            hits = sum(1 for t in terms if t in nl)
            if hits >= 2 or (terms[0] and len(terms[0]) >= 6 and terms[0] in nl):
                if name not in f.related_tables:
                    f.related_tables.append(name)
                tbl_pop = _pop_token(name)
                if fig_pop and tbl_pop and fig_pop != tbl_pop:
                    conflict = True
        if conflict and f.validation_status == "VALIDATED":
            f.validation_status = "FIGURE_TABLE_CONFLICT"


def _fig_terms(f) -> list[str]:
    """Distinctive terms of a figure (from its title), for matching to a variable / table title."""
    low = (f.title or "").lower()
    phrase = re.sub(r"\s*\([^)]*\)\s*$", "", low).strip(" .:-")
    terms = [phrase] if 4 <= len(phrase) <= 60 else []
    for w in re.findall(r"[a-z][a-z\-]{3,}", low):
        if w not in {"plot", "figure", "graph", "chart", "over", "time", "study", "group",
                     "groups", "analysis", "summary", "treatment", "versus", "with", "and",
                     "the", "for", "by"} and w not in terms:
            terms.append(w)
    return terms[:6]


def build_figures(protocol_result=None, tlf_results=None, sap_result=None, study_ctx=None, *,
                  section: str = "14", progress=None) -> list[FigureItem]:
    """Collect every figure and generate each one's explanation. `progress(frac, text)` optional."""
    figs = collect_figures(protocol_result, tlf_results, sap_result, study_ctx)
    n = len(figs) or 1
    for j, f in enumerate(figs):
        explain_figure(f, section)
        if progress:
            progress((j + 1) / n, f"Explaining figure {j + 1} of {len(figs)}…")
    return figs
