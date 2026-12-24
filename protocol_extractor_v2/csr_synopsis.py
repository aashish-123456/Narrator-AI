"""Build the CSR Section 2 SYNOPSIS (ICH E3) from an extracted protocol.

Same governing rule as the title page (csr_builder): a protocol is written BEFORE
the study runs, so it cannot supply every synopsis cell. The design fields (title,
sponsor, active ingredient, phase, objectives, methodology, planned N, diagnosis /
inclusion, test product, duration, evaluation criteria, statistical methods) are read
straight out of the protocol's own Synopsis / cover / design sections. The results
fields (actual study dates, number analysed, publication, the final named
investigators, the finished-product name) are NOT knowable from a protocol -- they are
left as explicit manual-entry placeholders for the medical writer and are never guessed.

Extraction is deterministic and label-based (no model call): it walks the protocol's
front matter, recognises the ICH/section labels a protocol uses (with common synonyms),
and captures the text under each. A field a given protocol does not state is simply left
blank -- honest gaps, never invented values. Values are carried as csr_builder.CSRValue
so the provenance badge and the manual-override flow work exactly as they do for §1.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from csr_builder import CSRValue, SRC_PROTOCOL, SRC_TODO, SRC_MANUAL, SRC_METADATA
from csr_exc import swallow


# ----------------------------------------------------------------- field model
# key -> label shown in the UI / synopsis table. Order here is the ICH E3 order.
SYNOPSIS_FIELDS: dict[str, str] = {
    "sponsor": "Name of Sponsor",
    "finished_product": "Name of Finished Product",
    "active_ingredient": "Name of Active Ingredient(s)",
    "title": "Title of Study",
    "investigators": "Investigator(s)",
    "study_centres": "Study centre(s)",
    "publication": "Publication (reference)",
    "study_period_from": "Study period — From",
    "study_period_to": "Study period — To",
    "phase": "Phase of development",
    "objective_primary": "Objectives — Primary",
    "objective_secondary": "Objectives — Secondary",
    "methodology": "Methodology",
    "n_planned": "Number of patients — Planned",
    "n_analysed": "Number of patients — Analysed",
    "diagnosis_inclusion": "Diagnosis and main criteria for inclusion",
    "test_product": "Test product, dose and mode of administration",
    "duration_treatment": "Duration of treatment",
    "eval_primary": "Criteria for evaluation — Primary / Efficacy",
    "eval_secondary": "Criteria for evaluation — Secondary / Safety",
    "statistical_methods": "Statistical methods",
}

# Fields a protocol can legitimately supply -> filled by extraction.
AUTO_FIELDS = [
    "sponsor", "active_ingredient", "title", "study_centres", "phase",
    "objective_primary", "objective_secondary", "methodology", "n_planned",
    "diagnosis_inclusion", "test_product", "duration_treatment",
    "eval_primary", "eval_secondary", "statistical_methods",
]

# Fields only knowable once the study has run (or from an external document). Never
# inferred from a protocol -- the writer types them in.
MANUAL_FIELDS = [
    "finished_product", "investigators", "publication",
    "study_period_from", "study_period_to", "n_analysed",
]

# §2 Table 2 (SUMMARY – CONCLUSIONS) — supply before Word export / CLI build.
TABLE2_BUILD_OVERRIDE_KEYS = (
    "efficacy",
    "safety",
    "conclusion",
    "report_date",
    "results_line",
)
TABLE2_BUILD_HINTS: dict[str, str] = {
    "efficacy": "Observed EFFICACY RESULTS only (endpoint definitions stay in the Study Endpoints "
                "row). Else “[to be entered]”.",
    "safety": "Observed SAFETY RESULTS only. Else “[to be entered]”.",
    "conclusion": "Replaces “[to be entered]” in Conclusion.",
    "report_date": "Replaces “[to be entered — report finalization date]”.",
    "results_line": "Alias for Efficacy Results (used only if the Efficacy Results box is empty).",
}

# Shown next to each manual box so the writer knows where to source it.
EXTERNAL_HINTS: dict[str, str] = {
    "finished_product": "Commercial/finished-product name — usually N/A at protocol stage",
    "investigators": "Final investigator list — from the trial master file (the protocol defers this)",
    "publication": "Publication reference — after results are published (often N/A)",
    "study_period_from": "First patient enrolled (first-subject-in) — from CTMS / trial master file",
    "study_period_to": "Last patient last visit (last-subject-out) — from CTMS / trial master file",
    "n_analysed": "Number of patients analysed — from the results / TLF",
}

# Fields that take a paragraph -> the UI gives them a textarea.
MULTILINE = {
    "title", "active_ingredient", "objective_primary", "objective_secondary",
    "methodology", "diagnosis_inclusion", "test_product", "duration_treatment",
    "eval_primary", "eval_secondary", "statistical_methods", "investigators",
}

# How the synopsis TABLE groups the fields into ICH rows (label, [field keys], sublabels).
SYNOPSIS_ROWS = [
    ("Name of Sponsor", [("sponsor", "")]),
    ("Name of Finished Product", [("finished_product", "")]),
    ("Name of Active Ingredient(s)", [("active_ingredient", "")]),
    ("Title of Study", [("title", "")]),
    ("Investigator(s)", [("investigators", "")]),
    ("Study centre(s)", [("study_centres", "")]),
    ("Publication (reference)", [("publication", "")]),
    ("Study period", [("study_period_from", "From:"), ("study_period_to", "To:")]),
    ("Phase of development", [("phase", "")]),
    ("Objectives", [("objective_primary", "Primary:"), ("objective_secondary", "Secondary:")]),
    ("Methodology", [("methodology", "")]),
    ("Number of patients", [("n_planned", "Planned:"), ("n_analysed", "Analysed:")]),
    ("Diagnosis and main criteria for inclusion", [("diagnosis_inclusion", "")]),
    ("Test product, dose and mode of administration", [("test_product", "")]),
    ("Duration of treatment", [("duration_treatment", "")]),
    ("Criteria for evaluation", [("eval_primary", "Primary / Efficacy:"),
                                 ("eval_secondary", "Secondary / Safety:")]),
    ("Statistical methods", [("statistical_methods", "")]),
]


@dataclass
class CSRSynopsis:
    """CSR Section 2 SYNOPSIS, ready to render/edit."""
    fields: dict[str, CSRValue] = field(default_factory=dict)
    extracted: dict[str, CSRValue] = field(default_factory=dict)   # pre-edit snapshot
    source_document: str = ""
    amendment: dict = field(default_factory=dict)   # STEP 6: {is_amendment, number, version, date}
    verbatim_region: str = ""   # raw protocol SYNOPSIS section text — source for the verbatim §2 table
    verbatim_table1_region: str = ""   # admin + objectives + post-endpoint synopsis fields (excl. Study Endpoints block)
    verbatim_table2_region: str = ""   # Study Endpoints block from latest-amendment synopsis (Phase 38.1)
    synopsis_amendment_label: str = ""   # e.g. "Protocol Amendment 4.1 (17 January 2025)" — §2 table provenance
    build_overrides: dict[str, str] = field(default_factory=dict)  # Table 2 + pre-build writer input

    def get(self, key: str) -> CSRValue:
        return self.fields.get(key, CSRValue())

    @property
    def filled_count(self) -> int:
        return sum(1 for k in AUTO_FIELDS if self.get(k).filled)


# ----------------------------------------------------------------- extraction
_SYN_HEADING = re.compile(
    r"^\s*(?:\d+\.?\s+)?(?:(?:protocol|study)\s+)?synopsis\s*:?\s*$"   # SYNOPSIS / STUDY SYNOPSIS
    r"|^\s*(?:\d+\.?\s+)?(?:protocol|study)\s+summary\s*:?\s*$", re.I)  # PROTOCOL/STUDY SUMMARY:


def _norm_line(s: str) -> str:
    return " ".join(s.split()).lower()


def _furniture(page_texts: list[str]) -> set[str]:
    """Normalised running header/footer lines -- those repeating on a LARGE FRACTION of pages
    (the sponsor banner, the 'Protocol Number ...' / version line, 'CONFIDENTIAL'). Dropped so
    a field captured across a page break doesn't swallow the header between the pages. The
    fraction threshold matters: a true running header is on ~every page, whereas the study
    TITLE may legitimately repeat on 2-3 pages (cover, synopsis) and must NOT be stripped."""
    from collections import Counter
    cnt: Counter = Counter()
    for pt in page_texts:
        for s in {_norm_line(l) for l in pt.splitlines() if l.strip()}:
            cnt[s] += 1
    n = max(1, len(page_texts))
    thresh = max(4, int(round(0.34 * n)))            # on ~a third of pages -> running furniture
    return {s for s, c in cnt.items() if c >= thresh and 0 < len(s) < 90}


def _front_text(result, pages: int = 45) -> str:
    """The protocol's front matter (cover + declaration + synopsis + design) from the PDF
    text layer -- every synopsis field lives here. Read with fitz so it works even before a
    markdown export exists. Running headers/footers are stripped (page furniture bleeds into
    fields captured across a page break). If a standalone 'SYNOPSIS' heading is found, that
    section is placed FIRST so its labels win over any amendment-history / change-log pages
    that precede it in a large protocol. Falls back to a markdown export if fitz is missing."""
    page_texts: list[str] = []
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        page_texts = [doc[p].get_text("text") for p in range(min(pages, doc.page_count))]
        doc.close()
    except Exception:
        for e in getattr(result, "exports", []) or []:
            if e.fmt == "markdown":
                page_texts = [e.data.decode("utf-8", "replace")]
                break
    if not any(pt.strip() for pt in page_texts):
        return ""
    furniture = _furniture(page_texts)
    kept: list[str] = []
    for pt in page_texts:
        for ln in pt.splitlines():
            s = ln.strip()
            if not s:
                kept.append("")
            # keep a repeating line that is actually a boundary (e.g. "Protocol Version 3: ..."
            # in the cover block) -- it must still stop a field's capture.
            elif _META_BOUNDARY.match(s) or _STOP_LABELS.match(s):
                kept.append(s)
            elif _norm_line(s) in furniture or re.fullmatch(r"\d{1,4}", s) \
                    or re.fullmatch(r"page\s+\d+(\s+of\s+\d+)?", s, re.I):
                continue                                 # running header / footer / page no.
            else:
                kept.append(s)
    txt = "\n".join(kept)
    lines = txt.splitlines()
    for i, ln in enumerate(lines):
        if _SYN_HEADING.match(ln.strip()):
            region = "\n".join(lines[i:i + 420])         # the synopsis section, ~a few pages
            return region + "\n\n" + txt                 # synopsis first -> its labels win
    return txt


def _amendment_sort_key(num: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", num or "0")
    return tuple(int(p) for p in parts) if parts else (0,)


def _study_id_from_text(txt: str) -> str:
    m = re.search(r"\b(PHA\d{6}-C\d{3})\b", txt or "")
    return m.group(1) if m else ""


def _amendment_date_near(chunk_head: str) -> str:
    dm = re.search(
        r"(?is)\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})\b",
        chunk_head or "",
    )
    return dm.group(1).strip() if dm else ""


def _pick_latest_amendment_synopsis_block(txt: str, study_id: str = "") -> tuple[int, dict] | None:
    """Start offset of the newest amendment block that contains SYNOPSIS + Study Endpoints."""
    study_id = (study_id or _study_id_from_text(txt)).strip()
    if study_id:
        pat = re.compile(rf"(?is)Protocol\s+Amendment\s+(\d+(?:\.\d+)?)\s*:\s*{re.escape(study_id)}")
    else:
        pat = re.compile(r"(?is)Protocol\s+Amendment\s+(\d+(?:\.\d+)?)\s*:\s*([A-Z0-9-]+)")
    candidates: list[tuple[tuple[int, ...], int, str, str, str]] = []
    for m in pat.finditer(txt):
        anum = m.group(1)
        sid = study_id or (m.group(2) if m.lastindex and m.lastindex >= 2 else "")
        start = m.start()
        chunk = txt[start : start + 35000]
        if not re.search(r"(?is)(?:\d+\.?\s*)?SYNOPSIS\b", chunk[:3000]):
            continue
        if not re.search(r"(?is)\bStudy\s+Endpoints\s*:", chunk):
            continue
        adate = _amendment_date_near(chunk[:1200])
        candidates.append((_amendment_sort_key(anum), start, anum, adate, sid))
    if not candidates:
        return None
    candidates.sort(key=lambda row: row[0], reverse=True)
    _, win_start, anum, adate, sid = candidates[0]
    label = f"Protocol Amendment {anum}"
    if adate:
        label += f" ({adate})"
    meta = {
        "is_amendment": True,
        "amendment_number": anum,
        "amendment_date": adate,
        "study_id": sid,
        "label": label,
        "number": anum,
        "date": adate,
    }
    return win_start, meta


def _amendment_synopsis_search_window(txt: str, study_id: str = "") -> tuple[int, int, dict] | None:
    """Return (window_start, window_end, provenance) for the latest amended-protocol synopsis."""
    picked = _pick_latest_amendment_synopsis_block(txt, study_id)
    if picked is None:
        return None
    win_start, meta = picked
    win_end = min(len(txt), win_start + 120000)
    tail = txt[win_start:win_end]
    m_toc = re.search(r"(?is)\n\s*2\.\s*TABLE OF CONTENTS\b", tail[800:])
    if m_toc:
        win_end = win_start + 800 + m_toc.start()
    meta["window_start"] = win_start
    meta["window_end"] = win_end
    return win_start, win_end, meta


def synopsis_amendment_provenance(result) -> dict:
    """Provenance for the amendment synopsis used in CSR §2 (set during _synopsis_region_text)."""
    prov = getattr(result, "_csr_synopsis_provenance", None)
    if isinstance(prov, dict) and prov.get("amendment_number"):
        return prov
    _synopsis_region_text(result)
    return getattr(result, "_csr_synopsis_provenance", {}) or {}


def _synopsis_heading_match(txt: str, start: int, end: int):
    """Find the last SYNOPSIS heading inside [start, end)."""
    chunk = txt[start:end]
    m0 = None
    for pat in (
        r"(?im)^\s*(?:\d+\.?\s*)?study\s+synopsis\s*:?\s*$",
        r"(?im)^\s*(?:\d+\.?\s*)?protocol\s+synopsis\s*:?\s*$",
        r"(?im)^\s*(?:\d+\.?\s*)?synopsis\s*:?\s*$",
    ):
        hits = list(re.finditer(pat, chunk))
        if hits:
            m0 = hits[-1]
            break
    if not m0:
        return None
    return start + m0.start()


def _synopsis_region_end(tail: str, abs_start: int) -> int:
    """End of ICH synopsis region (before TOC / main body), not full protocol chapter 4+."""
    for pat in (
        r"(?is)\n\s*2\.\s*TABLE OF CONTENTS\b",
        r"(?is)\bThe SAP will be signed off prior to database lock\b",
    ):
        end_m = re.search(pat, tail[80:])
        if end_m:
            if "TABLE OF CONTENTS" in pat:
                return abs_start + 80 + end_m.start()
            return abs_start + 80 + end_m.end()
    end_m = re.search(r"(?is)\n\s*(?:\d+\.?\s*)?2\.\s*INTRODUCTION\b", tail[120:])
    if not end_m:
        end_m = re.search(r"(?is)\n\s*(?:\d+\.?\s*)?TABLE OF CONTENTS\b", tail[120:])
    if end_m:
        return abs_start + 120 + end_m.start()
    return abs_start + min(28000, len(tail))


def split_protocol_synopsis_tables(region: str) -> tuple[str, str, str]:
    """Split Amendment 4.1 synopsis into CSR Table 1 (fields + narrative tail) and Table 2 (Study Endpoints).

    Returns (table1_region, table2_endpoints_region, remainder_unused).
    """
    if not (region or "").strip():
        return "", "", ""
    reg = repair_pdf_text_spacing(region)
    m_ep = re.search(r"(?is)\bStudy\s+Endpoints\s*:?\s*", reg)
    if not m_ep:
        return reg.strip(), "", ""
    t1_head = reg[: m_ep.start()].strip()
    ep_start = m_ep.start()
    m_sd = re.search(r"(?is)\bStudy\s+Design\s*:?\s*", reg[ep_start + 20 :])
    if m_sd:
        ep_end = ep_start + 20 + m_sd.start()
    else:
        ep_end = ep_start + min(8000, len(reg) - ep_start)
    t2 = reg[ep_start:ep_end].strip()
    tail = reg[ep_end:].strip()
    m_sap = re.search(r"(?is)\bThe SAP will be signed off prior to database lock\b.{0,400}", tail)
    if m_sap:
        tail = tail[: m_sap.end()].strip()
    else:
        m_toc = re.search(r"(?is)\n\s*2\.\s*TABLE OF CONTENTS\b", tail)
        if m_toc:
            tail = tail[: m_toc.start()].strip()
    t1_full = f"{t1_head}\n\n{tail}".strip() if tail else t1_head
    return t1_full, t2, tail


_SYN_OCR_CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "csr_tool",
                                   "_synopsis_ocr_cache.json")
_SYN_OCR_SYSTEM = (
    "You transcribe a scanned clinical-protocol page EXACTLY. Copy the running body text word for word "
    "(no paraphrase, no corrections, no additions), keep each paragraph separate with one blank line "
    "between paragraphs, and keep bullet points as lines starting with '\u2022 '. Leave out the page "
    "header and footer (drug name, sponsor, protocol number/amendment, date, 'Confidential', 'Page x of "
    "y'). If the page shows a diagram, schematic or figure, STOP before it: do not output its heading "
    "(e.g. 'Study Design Schematic:', 'Adults:', 'Adolescents:') or any of its box labels. "
    "Reply with one JSON object only: {\"text\": \"...\"}. Use an empty string if the page has no "
    "running text.")


def _ocr_synopsis_page(png: bytes) -> str:
    """USER (Dec-23): a synopsis page that is a SCANNED IMAGE (no text layer) -- e.g. the second page of
    the Study Design cell -- is transcribed by the vision model so the synopsis is not cut short.
    Cached on disk by image hash. Returns '' when no vision model is available."""
    import hashlib as _hl
    import json as _js
    key = _hl.sha256(png).hexdigest()
    cache = {}
    try:
        if os.path.exists(_SYN_OCR_CACHE_PATH):
            with open(_SYN_OCR_CACHE_PATH, encoding="utf-8") as fh:
                cache = _js.load(fh)
    except Exception:
        cache = {}
    if key in cache:
        return cache[key]
    text = ""
    # TEMPORARY (USER Dec-23): the figure-only override provider (CSR_FIGURE_VISION_*, e.g. OpenRouter)
    # is also used for this scanned-page transcription, while NVIDIA image screening is down.
    try:
        import csr_figures as _cf_ov
        _ov = _cf_ov._figure_vision_override(_SYN_OCR_SYSTEM, "Transcribe this protocol synopsis page.",
                                             png, required=("text",))
        if _ov and str(_ov.get("text") or "").strip():
            text = str(_ov.get("text")).strip()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis ocr override")
    if not text:
        try:
            import pip_bridge
            gw = pip_bridge.vision_json_gateway()
            call = (getattr(pip_bridge, "vision_json_with_fallback", None)
                or getattr(pip_bridge, "_REAL_JSON", None) or getattr(pip_bridge, "_ORIG_JSON", None))
            if call is None:
                return ""
            resp = pip_bridge.run_sync(call(gw, system=_SYN_OCR_SYSTEM,
                                            prompt="Transcribe this protocol synopsis page.",
                                            images=[png], max_tokens=3000))
            if resp is not None and isinstance(getattr(resp, "data", None), dict):
                text = str(resp.data.get("text") or "").strip()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis ocr")
            return ""
    if text:
        try:
            cache[key] = text
            os.makedirs(os.path.dirname(_SYN_OCR_CACHE_PATH), exist_ok=True)
            with open(_SYN_OCR_CACHE_PATH, "w", encoding="utf-8") as fh:
                _js.dump(cache, fh, ensure_ascii=False)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis ocr cache")
    return text


def find_tessdata() -> str | None:
    """Locate Tesseract's language data on Windows (laptop) or Linux (Docker deployment). Returns the
    tessdata folder, '' when tesseract is on PATH with its default data, or None when unavailable."""
    import glob
    import shutil
    env = os.environ.get("TESSDATA_PREFIX", "").strip()
    if env and os.path.isdir(env):
        return env
    for cand in (r"C:\Program Files\Tesseract-OCR\tessdata", r"C:\Program Files (x86)\Tesseract-OCR\tessdata",
                 *sorted(glob.glob("/usr/share/tesseract-ocr/*/tessdata"), reverse=True),
                 "/usr/share/tessdata", "/usr/local/share/tessdata"):
        if os.path.isdir(cand) and os.path.exists(os.path.join(cand, "eng.traineddata")):
            return cand
    return "" if shutil.which("tesseract") else None


def _tesseract_synopsis_page(page) -> str:
    """Local OCR fallback (Tesseract via PyMuPDF) for a scanned synopsis page when the vision model is
    unavailable. Page header/footer lines are dropped and the text stops at a diagram heading
    ('... Schematic:'), mirroring the vision instructions."""
    try:
        tessdata = find_tessdata()
        if tessdata is None:
            return ""
        # OpenCV clean-up of the page image, then Tesseract; one Tesseract block = one paragraph
        # (blank lines between paragraphs). Falls back to OCR of the raw page if that fails.
        raw = ""
        try:
            import ocr_preprocess as _op
            raw = _op.ocr_image(_op.preprocess_for_ocr(page.get_pixmap(dpi=200).tobytes("png")),
                                tessdata, blocks=True)
        except Exception:
            raw = ""
        if not raw.strip():
            tp = page.get_textpage_ocr(language="eng", dpi=300, full=True,
                                       **({"tessdata": tessdata} if tessdata else {}))
            raw = "\n\n".join((b[4] or "").strip() for b in page.get_text("blocks", textpage=tp)
                               if (b[4] or "").strip())
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis tesseract")
        return ""
    out = []
    for ln in raw.splitlines():
        st = ln.strip()
        if re.search(r"(?i)schematic\s*:?$", st):
            break
        if (not st or re.match(r"(?i)^(confidential|page\s+\d+(\s+of\s+\d+)?)$", st)
                or re.match(r"(?i)^protocol\s+(amendment|version)\b", st)
                or re.match(r"(?i)^\d{1,2}\s+(january|february|march|april|may|june|july|august|"
                            r"september|october|november|december)\s+\d{4}$", st)
                or re.search(r"(?i)\b(b\.v\.|inc\.|gmbh|ltd\.?)\s*$", st)
                or re.fullmatch(r"[A-Z][a-z]+", st) and len(out) == 0):
            if not st and out and out[-1] != "":
                out.append("")
            continue
        out.append(st)
    return "\n".join(out).strip()


def _ocr_continuation_only(text: str) -> str:
    """Keep only the OCR text that CONTINUES the open synopsis cell: stop at the first stand-alone label
    line ('Adolescents:', 'Inclusion Criteria:', 'Study Design Schematic:')."""
    out = []
    for ln in (text or "").splitlines():
        if re.match(r"^\s*[A-Z][^:\n]{1,60}:\s*$", ln):
            break
        out.append(ln)
    return "\n".join(out).strip()


def _snap_ocr_to_text_layer(ocr: str, pages_txt: list, skip: set) -> str:
    """Replace OCR'd text with the protocol's OWN text-layer wording of the same passage (OCR misreads
    symbols: ±->+, ≥->>, 5L->SL). The passage is located by its first and last 40 letters/digits
    (symbols/spacing ignored) in the text-layer pages; page header/footer lines are removed. Returns ''
    when no exact match is found (unverified OCR text is not used)."""
    o_norm = re.sub(r"[^a-z0-9]", "", (ocr or "").lower())
    if len(o_norm) < 60:
        return ""
    from collections import Counter as _C
    n_pages = max(1, len(pages_txt))
    freq = _C()
    for t in pages_txt:
        freq.update({" ".join(l.split()).lower() for l in t.splitlines() if l.strip()})
    running = {k for k, c in freq.items() if c >= max(3, int(n_pages * 0.3))}
    for pi, t in enumerate(pages_txt):
        if pi in skip:
            continue
        # this page + the next (a passage may continue over a page break)
        block = "\n".join(l for l in (t + "\n" + (pages_txt[pi + 1] if pi + 1 < len(pages_txt) else "")).splitlines()
                          if " ".join(l.split()).lower() not in running
                          and not re.fullmatch(r"\s*(page\s+\d+(\s+of\s+\d+)?|\d{1,3})\s*", l, re.I))
        idx = [k for k, ch in enumerate(block) if ch.isalnum()]
        b_norm = "".join(block[k].lower() for k in idx)
        a = b_norm.find(o_norm[:40])
        if a < 0:
            continue
        z = b_norm.find(o_norm[-40:], a)
        if z < 0:
            continue
        z_end = z + 40
        if abs((z_end - a) - len(o_norm)) > max(15, int(len(o_norm) * 0.05)):
            continue
        return block[idx[a]: idx[z_end - 1] + 1].strip()
    return ""


_OCR_CONFUSIONS = {("+", "\u00b1"), (">", "\u2265"), ("<", "\u2264"), ("S", "5"), ("s", "5"),
                   ("O", "0"), ("l", "1"), ("I", "1")}


def _repair_ocr_symbols(ocr: str, reference: str, pages_txt: list) -> str:
    """Correct ONLY known OCR character confusions (+/±, >/≥, </≤, S/5, O/0, l/1) in Tesseract text by
    aligning it word-by-word with a text-layer copy of the same passage; every other word stays as
    OCR'd (the synopsis keeps its own wording). Line structure is preserved (paragraphs re-flow
    later). Words split by OCR ('Euro Qol') are re-joined when the joined form occurs in the protocol
    text layer and the split form does not; a line-end hyphen ('double-' / 'blinded') is re-joined."""
    import difflib as _dl
    layer = "\n".join(pages_txt)
    vocab = set(re.findall(r"[A-Za-z][A-Za-z0-9]*", layer))
    flat = re.sub(r"\s+", " ", layer)
    toks = re.findall(r"\S+|\n", ocr or "")
    # re-join line-end hyphenation and OCR-split words (newline markers between them are dropped)
    out_t, k = [], 0
    while k < len(toks):
        t = toks[k]
        nxt = k + 1
        while nxt < len(toks) and toks[nxt] == "\n":
            nxt += 1
        if t != "\n" and nxt < len(toks):
            n2 = toks[nxt]
            if t.endswith("-") and len(t) > 2 and n2[:1].islower():
                out_t.append(t + n2); k = nxt + 1; continue
            _wa, _wb = re.sub(r"[^A-Za-z0-9]", "", t), re.sub(r"[^A-Za-z0-9]", "", n2)
            if (_wa and _wb and (_wa + _wb) in vocab and (t + " " + n2) not in flat
                    and t[:1].isupper() and t[-1:].isalpha() and n2[:1].isalpha()):
                out_t.append(t + n2); k = nxt + 1; continue
        out_t.append(t); k += 1
    toks = out_t
    words = [t for t in toks if t != "\n"]
    r_tok = (reference or "").split()
    core = lambda t: re.sub(r"[^A-Za-z0-9\u00b1\u2264\u2265+<>]", "", t)
    fixed = list(words)
    if r_tok:
        sm = _dl.SequenceMatcher(None, [core(t) for t in words], [core(t) for t in r_tok], autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op != "replace":
                continue
            for oi in range(i1, i2):
                for rj in range(j1, j2):
                    a, b = core(words[oi]), core(r_tok[rj])
                    if len(a) != len(b) or a == b:
                        continue
                    diffs = [(x, y) for x, y in zip(a, b) if x != y]
                    if diffs and all((x, y) in _OCR_CONFUSIONS for x, y in diffs):
                        it = iter(b)
                        fixed[oi] = "".join((next(it) if (ch.isalnum() or ch in "+<>\u00b1\u2264\u2265") else ch)
                                            for ch in words[oi])
                        break
    res, wi = [], 0
    for t in toks:
        if t == "\n":
            res.append("\n")
        else:
            res.append(fixed[wi]); wi += 1
    return re.sub(r"[ ]*\n[ ]*", "\n", " ".join(res)).strip()


def _synopsis_region_text(result) -> str:
    """Protocol STUDY SYNOPSIS table only (ICH §2 source), not body chapters or supplement."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    _pages_txt: list = []
    _scanned: list = []
    try:
        import fitz

        doc = fitz.open(stream=raw, filetype="pdf")
        for i in range(doc.page_count):
            t_i = doc[i].get_text("text") or ""
            _pages_txt.append(t_i)
            if len(t_i.strip()) < 20 and doc[i].get_images():
                _scanned.append(i)
        txt = "\n".join(_pages_txt)
        _doc_keep = doc
    except Exception:
        return ""
    if not txt.strip():
        return ""
    study_id = ""
    try:
        import study_context as sc

        ctx = sc.extract_study_context(result)
        study_id = (getattr(getattr(ctx, "study_id", None), "value", "") or "").strip()
    except Exception:
        study_id = ""
    if not study_id:
        study_id = _study_id_from_text(txt)
    try:
        setattr(result, "_csr_synopsis_provenance", {})
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis")
    start = None
    win = _amendment_synopsis_search_window(txt, study_id)
    if win is not None:
        w0, w1, meta = win
        start = _synopsis_heading_match(txt, w0, w1)
        try:
            setattr(result, "_csr_synopsis_provenance", meta)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis")
    if start is None:
        m0 = None
        for pat in (
            r"(?im)^\s*(?:\d+\.?\s*)?study\s+synopsis\s*:?\s*$",
            r"(?im)^\s*(?:\d+\.?\s*)?protocol\s+synopsis\s*:?\s*$",
            r"(?im)^\s*(?:\d+\.?\s*)?synopsis\s*:?\s*$",
        ):
            hits = list(re.finditer(pat, txt))
            if hits:
                m0 = hits[-1]
                break
        if not m0:
            return ""
        start = m0.start()
    tail = txt[start:]
    end = _synopsis_region_end(tail, start)
    region = txt[start:end]
    # USER (Dec-23): splice in the transcription of SCANNED (image-only) pages that fall inside the
    # synopsis, at their own position, so content on such a page is not lost.
    try:
        if _scanned and os.environ.get("CSR_SYNOPSIS_OCR", "1").strip().lower() not in ("0", "false", "no", "off"):
            offs, o = [], 0
            for t_i in _pages_txt:
                offs.append(o)
                o += len(t_i) + 1
            inserts = []
            for i in _scanned:
                if start <= offs[i] <= end:
                    png = _doc_keep[i].get_pixmap(dpi=150).tobytes("png")
                    _vis = _ocr_continuation_only(_ocr_synopsis_page(png))
                    if _vis:
                        ocr = _vis                                    # vision read (exact symbols)
                    else:
                        _tes = _ocr_continuation_only(_tesseract_synopsis_page(_doc_keep[i]))
                        ocr = ""
                        if _tes:
                            # fix OCR symbol confusions against the protocol's own text-layer copy of
                            # the passage (whole block, else blank-line paragraphs); unmatched text is
                            # not used.
                            _ref = _snap_ocr_to_text_layer(_tes, _pages_txt, set(_scanned))
                            if _ref:
                                ocr = _repair_ocr_symbols(_tes, _ref, _pages_txt)
                            else:
                                _fixed = []
                                for _pp in [x for x in re.split(r"\n\s*\n", _tes) if x.strip()]:
                                    _r2 = _snap_ocr_to_text_layer(_pp, _pages_txt, set(_scanned))
                                    if _r2:
                                        _fixed.append(_repair_ocr_symbols(_pp, _r2, _pages_txt))
                                ocr = "\n\n".join(_fixed)
                    if ocr:
                        inserts.append((offs[i] - start, ocr))
            for pos, ocr in sorted(inserts, reverse=True):
                region = region[:pos] + "\n" + ocr + "\n" + region[pos:]
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis scanned pages")
    try:
        _doc_keep.close()
    except Exception:
        pass
    lines = []
    for ln in region.splitlines():
        s = ln.strip()
        if re.fullmatch(r"(?i)\d{1,3}\s*/\s*\d{1,3}", s):
            continue
        if re.fullmatch(r"(?i)page\s+\d+(\s+of\s+\d+)?", s):
            continue
        lines.append(ln)
    return "\n".join(lines)


def repair_pdf_text_spacing(s: str) -> str:
    """Re-insert spaces PDF text layers drop between words (e.g. DeucrictibantSoft, placeboon)."""
    if not s:
        return s
    if "\n" in s:
        return "\n".join(repair_pdf_text_spacing(ln) if (ln or "").strip() else ln
                         for ln in s.splitlines())

    def _one(line: str) -> str:
        if re.search(r"[A-Z]{2,}\d{2,}", line):        # study IDs: PHA022121-C306
            line = re.sub(r"([a-z])([A-Z])", r"\1 \2", line)
        else:
            line = re.sub(r"([a-z])([A-Z])", r"\1 \2", line)
            line = re.sub(r"([a-z])(\d)", r"\1 \2", line)
        line = re.sub(r"([a-z])(Primary|Secondary|Exploratory)\b", r"\1 \2", line)
        return re.sub(r"  +", " ", line).strip()

    return _one(s)


def extract_synopsis_summary_from_protocol(region: str) -> tuple[str, str]:
    """Planned efficacy / safety text for CSR §2 second table — verbatim from protocol synopsis."""
    if not (region or "").strip():
        return "", ""
    reg = region
    m_saf = re.search(r"(?is)\bSafety\s+Endpoints?\b", reg)
    m_pk = re.search(r"(?is)\bPharmacokinetic\s+Endpoints?\b", reg)
    m_stat = re.search(
        r"(?is)\b(?:Statistical\s+Methods?|Number\s+of\s+(?:Subjects|Patients|Participants)|"
        r"Methodology|Diagnosis|Inclusion)\b",
        reg)
    stop = lambda m: m.start() if m else len(reg)
    eff_end = min(stop(m_saf), stop(m_stat))
    m_pri = re.search(r"(?is)\b(?:Study\s+Endpoints?|Primary\s+Efficacy\s+Endpoint)\b", reg)
    eff = reg[m_pri.start():eff_end].strip() if m_pri else ""
    if m_saf:
        saf_end = min(stop(m_pk), stop(m_stat))
        saf = reg[m_saf.start():saf_end].strip()
    else:
        saf = ""
    return repair_pdf_text_spacing(eff), repair_pdf_text_spacing(saf)


# Cover/running metadata that must END a captured field (so a title does not swallow the
# "Protocol Version 3 ..." line beneath it, etc.).
_META_BOUNDARY = re.compile(
    r"^(?:protocol[:\s]+(?:number|version|no\.?|title)|version\s+\d|amendment\b|confidential\b|"
    r"page\s+\d|dated?\b|clinicaltrials\.gov|short\s+title|medical\s+monitor|"
    r"sponsor'?s?\s+medical|ind\s+number|eudract)\b", re.I)

# Section labels that END a captured field but are not synopsis fields themselves (so
# inclusion stops at exclusion, and a field never runs into the declaration/TOC/references).
_STOP_LABELS = re.compile(
    r"^(?:exclusion criteria|investigator'?s?\s+agreement|table of contents|list of\b|"
    r"references?\b|appendix\b|bibliography\b|signature|informed consent\b|ethic|approval\b)",
    re.I)


_TOC_LEADER = re.compile(r"\.{4,}|…")               # dotted table-of-contents leaders
_NUM_HEADING = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+[A-Z][A-Z /&,\-]{3,}$")
_ALLCAPS = re.compile(r"^[A-Z][A-Z0-9 /&,\-:()]{4,}$")

# A synopsis/design LABEL and the field it fills. COLON labels match "<label> ...:" at the
# start of a line (any words allowed up to the colon); HEADING labels are a whole short line.
# Order matters -- more specific labels first (study SITES before number of PATIENTS).
_COLON_LABELS = [
    ("title", r"(?:protocol title|title of (?:the )?study|study title|official title)"),
    ("finished_product", r"(?:name of finished product|finished product)"),
    ("active_ingredient", r"(?:name of active ingredient|active ingredient|study drug description|"
                          r"drug substance|description of (?:study )?(?:drug|treatment))"),
    ("study_centres", r"(?:number of (?:study )?(?:sites|centres|centers)|study (?:sites|centres|centers)|"
                      r"study centre\(s\)|number of centres|no\.?\s+of\s+(?:sites|centres|centers))"),
    ("n_planned", r"(?:number of (?:patients|subjects|participants)|planned (?:sample size|enrol\w*|"
                  r"number)|sample size|target enrol\w*)"),
    ("phase", r"(?:phase of development|development phase|study phase|clinical (?:trial )?phase|"
              r"trial phase)"),
    ("objective_all", r"(?:study objectives|objectives?)"),
    ("objective_primary", r"(?:primary objectives?)"),
    ("objective_secondary", r"(?:secondary objectives?)"),
    ("methodology", r"(?:study design|trial design|methodology|overall design)"),
    ("diagnosis_inclusion", r"(?:diagnosis and main criteria for inclusion|main criteria for inclusion|"
                            r"inclusion criteria|key inclusion criteria|eligibility criteria)"),
    ("test_product", r"(?:test product,? dose(?:,? and mode of administration)?|study drug administration|"
                     r"dosage and administration|dose and mode of administration|study medication|"
                     r"investigational (?:medicinal )?product|test product|study treatment|"
                     r"intervention groups?(?: and (?:duration|treatment))?|study intervention|"
                     r"treatment groups and duration)"),
    ("duration_treatment", r"(?:duration of treatment|treatment duration|treatment period)"),
    ("eval_all", r"(?:criteria for evaluation|outcome measures?|endpoints?)"),
    ("eval_primary", r"(?:primary (?:efficacy )?(?:endpoint|outcome|variable)s?)"),
    ("eval_secondary", r"(?:secondary (?:endpoint|outcome|variable)s?)"),
    ("statistical_methods", r"(?:statistical methods?|statistical analys[ei]s|statistical considerations?|"
                            r"data analysis|analysis of data)"),
    ("study_period_from", r"(?:study period|study duration)"),
    ("publication", r"(?:publication)"),
    ("investigators", r"(?:investigators?|principal investigator|coordinating investigator)"),
    ("sponsor", r"(?:name of sponsor|sponsor|funded by)"),
    ("phase", r"(?:phase)"),
]
# HEADING labels (a whole line, no colon needed) -> field / context.
_HEADING_LABELS = [
    ("objective_primary", r"primary objectives?(?:\(s\))?", None),
    ("objective_secondary", r"secondary objectives?(?:\(s\))?", None),
    ("objective_all", r"(?:study objectives|objectives(?:\s+and\s+(?:related\s+)?endpoints)?)", "objectives"),
    ("methodology", r"(?:study design|trial design|methodology)", None),
    ("study_centres", r"(?:no\.?\s+of\s+(?:centers|centres|sites)|number of (?:study )?(?:sites|centres|centers))", None),
    ("n_planned", r"(?:sample size)", None),
    ("duration_treatment", r"(?:duration of treatment|follow[- ]?up)", None),
    ("test_product", r"(?:study drug administration|dosage and administration|study treatment|"
                     r"study procedure|investigational (?:therapy|drug|product|medicinal product))", None),
    ("eval_primary", r"(?:efficacy (?:assessments?|endpoints?|variables?))", None),
    ("eval_secondary", r"(?:safety (?:assessments?|endpoints?|variables?))", None),
    ("eval_all", r"(?:criteria for evaluation|study endpoints)", "eval"),
    ("statistical_methods", r"(?:statistical (?:methods?|analysis|considerations?)|data analysis|"
                            r"analysis of data)", None),
    ("diagnosis_inclusion", r"(?:inclusion criteria)", None),
    ("title", r"title", None),
]
# bare Primary/Secondary/Efficacy/Safety resolve by the surrounding context.
_CTX_BARE = {
    "primary": {"objectives": "objective_primary", "eval": "eval_primary"},
    "secondary": {"objectives": "objective_secondary", "eval": "eval_secondary"},
    "efficacy": {None: "eval_primary", "objectives": "eval_primary", "eval": "eval_primary"},
    "safety": {None: "eval_secondary", "objectives": "eval_secondary", "eval": "eval_secondary"},
}
_SETS_CTX = {"objective_all": "objectives", "eval_all": "eval"}


def _strip_lead(line: str) -> str:
    s = line.strip().lstrip("•·◦‣∙*-–—").strip()
    return re.sub(r"^\d+[.)]\s*", "", s)                 # drop "2." / "3)" numbering


def _match_label(line: str, ctx: str | None):
    """Return (field_key, new_ctx, inline_value) if `line` is a synopsis label, else Nones."""
    s = _strip_lead(line)
    if not s or _TOC_LEADER.search(s):
        return None, None, None
    low = s.lower()
    # bare Primary/Secondary/Efficacy/Safety (context-resolved). Must be a lone sub-heading
    # ("Primary") or carry a colon ("Efficacy: ...") -- so a body sentence that merely begins
    # with "Safety will be ..." is NOT mistaken for a label.
    m = re.match(r"^(primary|secondary|efficacy|safety)\s*(?::\s*(.*))?$", low)
    if m and m.group(1) in _CTX_BARE and (m.group(2) is not None or len(s) <= 20):
        key = _CTX_BARE[m.group(1)].get(ctx) or _CTX_BARE[m.group(1)].get(None)
        if key:
            return key, None, s[len(s) - len(m.group(2)):].strip() if m.group(2) else ""
    # COLON labels: "<label> ... :" at line start
    for key, core in _COLON_LABELS:
        m = re.match(r"^(?:" + core + r")[A-Za-z ()/,\-]*?\s*:\s*(.*)$", low)
        if m:
            val = s[len(s) - len(m.group(1)):].strip() if m.group(1) else ""
            return key, _SETS_CTX.get(key), val
    # HEADING labels: the whole (short) line is the label, no colon
    if len(s) <= 48:
        for key, core, setctx in _HEADING_LABELS:
            if re.match(r"^(?:" + core + r")\s*[:.]?\s*$", low):
                return key, setctx, ""
    return None, None, None


def _is_boundary(line: str) -> bool:
    s = _strip_lead(line)
    if _TOC_LEADER.search(s):
        return False
    return bool(_NUM_HEADING.match(s) or _META_BOUNDARY.match(s) or _STOP_LABELS.match(s)
                or (_ALLCAPS.match(s) and len(s) <= 60))


# A capture that is really amendment/change-log text, a table header, or a cross-reference --
# NOT a synopsis value. Rejected so the field falls back to empty (honest) and is entered by
# hand, rather than showing a confidently wrong value in a regulated document.
_NARRATIVE = {"objective_primary", "objective_secondary", "methodology", "eval_primary",
              "eval_secondary", "test_product", "diagnosis_inclusion", "active_ingredient",
              "statistical_methods"}
_AMEND_RE = re.compile(
    r"\b(?:was|were|has been|have been|is being)\s+(?:added|updated|revised|amended|changed|"
    r"removed|deleted|clarified|modified|corrected)|the following\s+(?:change|amendment|update)|"
    r"section\s+\d+(?:\.\d+)*\s*[–—-]|"
    # amendment change-log TABLE cues (STEP 6: never fill a field from the summary-of-changes log)
    r"description\s+of\s+change|brief\s+rationale|summary\s+of\s+changes?|section\s*#\s*and\s*name|"
    r"amendment\s+history|rationale\s+for\s+(?:the\s+)?(?:change|amendment)", re.I)

# Amendment IDENTITY (STEP 6): the amendment number/version and its date, recorded for the Protocol-
# number field and §9.8. Study-agnostic; matches "Amendment 6", "Protocol Amendment 3", "Amendment
# No. 2", "(amended) Version 02", with an optional nearby date.
_AMENDMENT_ID_RE = re.compile(
    r"(?:protocol\s+)?amendment\s+(?:no\.?\s*|number\s*|#\s*)?(\d+[A-Za-z]?)", re.I)
_AMEND_DATE_RE = re.compile(
    r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})", re.I)
_HEADERISH = {"objective", "objectives", "endpoint", "endpoints", "objective endpoint",
              "objectives endpoints", "assessments", "outcome", "outcomes", "variable",
              "primary", "secondary", "efficacy", "safety", "criteria"}


def _reject(key: str, body: str) -> bool:
    """True if this captured value looks wrong (a table header, a cross-reference, amendment
    change-log text, a glossary definition, or a sentence fragment) and should be dropped so
    the field is filled by hand instead -- a confidently wrong value is worse than a blank."""
    low = " ".join(body.split()).lower()
    if not low:
        return True
    if low in _HEADERISH or re.match(r"^table\s+\d", low):
        return True
    if _AMEND_RE.search(body):
        return True
    # a glossary/definition entry ("Includes any ...", "Refers to ...", "... is defined as")
    if re.match(r"^(includes?\b|refers?\s+to\b|means\b|the term\b|is\s+defined\s+as\b)", low):
        return True
    # a leading label/conjunction fragment ("and Key Secondary Objective ...", "or ...")
    if re.match(r"^(and|or|including|e\.g\.|i\.e\.)\b", low):
        return True
    # table footnotes or footnote definitions ("0 0 a is the number of ...", "*Primary efficacy analysis set ...")
    if re.search(r"\b[a-z]\s+is\s+the\s+number\s+of|\*primary\s+efficacy|\*safety\s+analysis", low):
        return True
    if re.match(r"^\s*(?:\d+\s+){1,4}[a-z]\s+is\s+the\b", low):
        return True
    if key in _NARRATIVE and len(body.strip()) < 22:      # too short to be a real narrative
        return True
    if key == "n_planned" and _bad_planned_n(body):        # a patient count, not a section number
        return True
    return False


def _bad_planned_n(v: str) -> bool:
    """A planned-N value is unusable if it has no number, if it is / contains a dotted SECTION number
    (e.g. '12.8.1', '34 11.2.4' where 11.2.4 is a cross-reference), or if it carries no count context
    (a plausible 2+ digit number or 'approximately N … subjects/patients/participants')."""
    s = " ".join((v or "").split())
    if not re.search(r"\d", s):
        return True
    if re.search(r"\b\d+\.\d+", s):                        # dotted section number present
        return True
    if not re.search(r"\b\d{2,}\b|approximate|subjects?|patients?|participants?|enrol", s, re.I):
        return True
    return False


def _clean_phase(v: str) -> str:
    """Normalise a phase capture to just the phase (e.g. 'IIIA Short Title: ...' -> 'Phase IIIA',
    'Phase 3' stays 'Phase 3')."""
    v = v.split("\n")[0].strip()
    m = re.match(r"(?:phase\s+)?(0|[1-4]|i{1,3}|iv)\s*[ab]?\b", v, re.I)
    if m:
        tok = re.sub(r"^phase\s+", "", m.group(0), flags=re.I).upper().strip()
        return "Phase " + tok
    return v[:40].strip()


def _reflow(lines: list[str], cap: int = 1400) -> str:
    """Join a captured field body: wrapped lines merge into flowing text, bullet items stay on
    their own line. Trimmed to a sane cap so one field can't swallow pages of runaway text."""
    out: list[str] = []
    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        bullet = bool(re.match(r"^([•·◦‣∙*]|\d+[.)]|[-–—])\s+\S", s))
        s = _strip_lead(s) if bullet else s
        if bullet or not out:
            out.append(s)
        elif out[-1][-1:] in ".:;!?" and s[:1].isupper():
            out.append(s)
        elif out[-1][-1:] == "-" and out[-1][-2:-1].isalpha():
            out[-1] = out[-1] + s                    # word hyphenated across a line break
        else:
            out[-1] = out[-1] + " " + s
    text = "\n".join(out).strip()
    text = re.sub(r"(?:\.{4,}|…|·{2,})\s*\d*", " ", text)  # drop TOC/footnote dot leaders
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?<=\.)\s+\d{1,2}\.?\s*$", "", text)   # drop a trailing stray section no.
    if len(text) > cap:
        text = text[:cap].rsplit(" ", 1)[0] + " …"
    return text


def _premerge(lines: list[str]) -> list[str]:
    """Join a two-line split label into one, e.g. a table cell that stacks 'Secondary' over
    'Objective(s)' -> 'Secondary Objective(s)', so it is recognised as one label (and the lone
    'Objectives' second line isn't mistaken for a generic objectives heading)."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if re.fullmatch(r"(?i)(primary|secondary|efficacy|safety)", s) and \
                re.match(r"(?i)^(objectives?(?:\(s\))?|endpoints?(?:\(s\))?)\b", nxt):
            out.append(s + " " + nxt)
            i += 2
            continue
        out.append(lines[i])
        i += 1
    return out


def _parse_segments(text: str) -> dict[str, str]:
    """Walk the front matter and capture the body under each recognised label. First
    non-empty capture per field wins (the synopsis/cover comes before the body chapters)."""
    found: dict[str, str] = {}
    cur_key: str | None = None
    cur_body: list[str] = []
    ctx: str | None = None
    _lines = _premerge(text.splitlines())

    def commit():
        if cur_key and cur_key not in ("objective_all", "eval_all"):
            body = _reflow(cur_body)
            if body and cur_key not in found:
                found[cur_key] = body
        elif cur_key in ("objective_all", "eval_all"):
            # a bare "Objectives:"/"Criteria for evaluation:" block with text but no
            # Primary/Secondary split -> use it as the primary cell. A headerish body
            # ("Objective Endpoint" from a two-column table) is dropped so the real
            # Primary/Secondary value captured next is not blocked.
            body = _reflow(cur_body)
            tgt = "objective_primary" if cur_key == "objective_all" else "eval_primary"
            if body and tgt not in found and not _reject(tgt, body):
                found[tgt] = body

    for line in _lines:
        key, newctx, inline = _match_label(line, ctx)
        if key:
            commit()
            cur_key = key
            cur_body = [inline] if inline else []
            if newctx:
                ctx = newctx
            continue
        if _is_boundary(line):
            commit()
            cur_key = None
            cur_body = []
            continue
        if cur_key is not None:
            # a label that spans lines ("Primary Objective(s)" / "and  Key Secondary" / "Objective"):
            # while the value is still empty, a short continuation of the LABEL (starts with
            # and/or/&/key, or is a bare Objective(s)/Endpoint(s) word) is skipped so it doesn't
            # pollute the cell.
            ls = line.strip()
            if not any(b.strip() for b in cur_body) and len(ls) <= 40 and \
                    re.match(r"^(and|or|&|key)\b|^(objectives?|endpoints?|assessments?)"
                             r"(?:\(s\))?\s*$", ls, re.I):
                continue
            cur_body.append(line)
    commit()
    return found


# CSR §2 synopsis field  <-  CSR §1 Title Page field. Several synopsis cells are the same
# facts the Title-Page builder already reads (with its model pass), so an empty synopsis cell
# is back-filled from the Title Page -- this rescues the fields a table-layout synopsis hides
# from the label scan (title, sponsor, phase, drug, design).
_TITLE_FILL = {
    "title": "study_title",
    "sponsor": "sponsors",
    "phase": "clinical_phase",
    "active_ingredient": "test_drug",
    "methodology": "study_description",
    "investigators": "investigators",
}


# One-line description of each field for the model fallback prompt.
_SYN_MODEL_DESC = {
    "title": "the full study title, verbatim",
    "sponsor": "the sponsor organisation name",
    "active_ingredient": "the active ingredient(s) / drug substance name",
    "study_centres": "the number and/or location of study centres or sites",
    "phase": "the development phase, e.g. Phase III",
    "objective_primary": "the primary objective(s), verbatim",
    "objective_secondary": "the secondary objective(s), verbatim",
    "methodology": "a concise description of the study design / methodology",
    "n_planned": "the planned number of patients/subjects (with a number)",
    "diagnosis_inclusion": "the diagnosis and main criteria for inclusion",
    "test_product": "the test product, dose and mode of administration",
    "duration_treatment": "the duration of treatment",
    "eval_primary": "the primary efficacy criteria / endpoints for evaluation",
    "eval_secondary": "the secondary / safety criteria / endpoints for evaluation",
    "statistical_methods": "the statistical methods / analysis",
}
_SYN_SYSTEM = (
    "You are a medical writer building Section 2 SYNOPSIS of an ICH E3 Clinical Study Report "
    "from the study protocol. The synopsis details may live under a 'Synopsis' or 'Protocol "
    "Summary' heading, or be spread across the protocol's design sections. Extract only what "
    "the protocol actually states, verbatim where possible. If the protocol does not state a "
    "field, return null for it. Never infer, never guess, never use outside knowledge. Reply "
    "with one JSON object and nothing else."
)
_AI_NOTE = "AI-extracted — verify"        # legacy marker (still detected in field_status)


def _provenance_note(field: str, *, source: str = "Protocol") -> str:
    """Flag hygiene: state what to verify and against which source (population-engine patch)."""
    hints = {
        "eval_primary": "primary efficacy endpoints/variables — verify against Protocol §3 and SAP",
        "eval_secondary": "secondary/safety evaluation criteria — verify against Protocol §3/§8 and SAP",
        "diagnosis_inclusion": "eligibility drivers — verify against Protocol §5.1 inclusion criteria",
        "statistical_methods": "analysis methods — verify against SAP (SAP wins over protocol)",
        "duration_treatment": "base vs extension duration — verify against Protocol §4 and amendment",
        "active_ingredient": "INN/substance name only — verify against Protocol title page",
        "test_product": "dose and route — verify against Protocol §6",
    }
    detail = hints.get(field, f"{field} — verify against final protocol amendment")
    return f"† summarized from {source}; {detail}"
# How many AUTO cells must still be empty before the model fallback runs -- a well-parsed
# protocol (all the standard ICH ones on disk fill >= 9/15) never triggers it, so there is no
# extra latency there; only a genuinely unfamiliar layout (<= 8/15 recovered) falls back.
_SYN_LLM_MIN_MISSING = 1


def _syn_prompt(front: str, missing: list[str]) -> str:
    keys = "\n".join(f'  "{k}": "{_SYN_MODEL_DESC[k]}",' for k in missing if k in _SYN_MODEL_DESC)
    return (
        "From the protocol text below, fill these CSR synopsis fields.\n\n"
        "Return JSON with exactly these keys (null where the protocol is silent):\n{\n"
        + keys.rstrip(",") + "\n}\n\n"
        "Rules:\n- Copy wording from the protocol; do not paraphrase objectives or criteria.\n"
        "- Do NOT supply actual study dates, the number analysed, or a publication — those are "
        "post-study.\n- Return null for any field the protocol does not state.\n\n"
        f"PROTOCOL TEXT:\n{front[:30000]}"
    )


def _ask_model_synopsis(result, missing: list[str]) -> dict | None:
    """Fill synopsis fields the deterministic scan missed (GENERIC §1–§2 population prompt)."""
    import csr_llm_json

    front = _front_text(result)
    if not front.strip():
        return None
    system = csr_llm_json.sections_1_2_system(
        "This call is for Section 2 (Synopsis) field extraction only."
    )
    data, _err = csr_llm_json.ask_json(
        system=system,
        prompt=_syn_prompt(front, missing),
        max_tokens=2200,
        retries=2,
    )
    return data


# ================================================================= dynamic field enrichment
# A second, field-specific pass (master prompt: "ask what the field REQUIRES and find it
# ANYWHERE in the study documents", across Protocol + SAP). It augments the deterministic
# label scan: it (a) detects drug-vs-device modality so the product/ingredient cells are
# correct, (b) pulls EVERY investigator and the country-grouped sites, (c) separates PLANNED
# patient numbers, (d) reads the study period from FPFV/LPLV, and (e) uses the SAP for the
# statistical-methods cell. Deterministic where it can be; one LLM call for the narrative
# fields. Study-independent — no hard-coded headings, names or study terms.


def _doc_full_text(result, max_pages: int = 90) -> str:
    """The document's text layer (more than the front matter — investigators/sites and the
    sample-size rationale can sit deep in the body)."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        out = "\n".join(doc[p].get_text("text") for p in range(min(max_pages, doc.page_count)))
        doc.close()
        return out
    except Exception:
        for e in getattr(result, "exports", []) or []:
            if getattr(e, "fmt", "") == "markdown":
                return e.data.decode("utf-8", "replace")
    return ""


_DEVICE_SIG = re.compile(
    r"investigational device|medical device|\bdevice\b|CE[- ]mark|materiovigilance|"
    r"ISO\s*14155|instructions? for use|device deficienc|adverse device effect|\bsoftware\b|"
    r"endoscop|catheter|implant|wearable|instrument|apparatus", re.I)
_DRUG_SIG = re.compile(
    r"investigational medicinal product|\bIMP\b|active (?:ingredient|substance|pharmaceutical)|"
    r"\bdose\b|\bdosing\b|\bmg\b|\btablet|capsule|infusion|oral administration|"
    r"pharmacokinet|pharmacodynam|drug substance|study drug", re.I)


def _detect_modality(text: str) -> str:
    """'device' | 'drug' | '' — which product kind the study investigates (so the Finished
    Product / Active Ingredient cells are filled correctly)."""
    d = len(_DEVICE_SIG.findall(text or ""))
    g = len(_DRUG_SIG.findall(text or ""))
    if d >= 3 and d > g:
        return "device"
    if g >= 3 and g > d:
        return "drug"
    return ""


_TRADE_NAME = re.compile(
    r"(?:technology|device|product|system|software)\s+(?:known|named|called|branded)\s+"
    r"(?:as\s+)?[\"'“”]?([A-Z][A-Za-z0-9][A-Za-z0-9 \-]{1,22}?)[\"'“”]?[\s.,(]"
    r"|trade\s*name[:\s]+[\"'“”]?([A-Z][A-Za-z0-9][A-Za-z0-9 \-]{1,22})", re.I)


def _device_trade_name(text: str) -> str:
    for m in _TRADE_NAME.finditer(text or ""):
        name = (m.group(1) or m.group(2) or "").strip(" .,'\"“”")
        # a real product/trade name, not a generic word
        if name and name.lower() not in ("the", "a", "an") and any(c.isupper() for c in name):
            return name
    return ""


# investigator name with an academic/medical title (the master prompt's title-pattern idea)
_INV_RE = re.compile(
    r"\b((?:Prof\.?\s+)?(?:PD\s+)?Dr\.?\s*(?:med\.?\s*)?"
    r"[A-ZÀ-Ý][A-Za-zÀ-ÿ'’\.\-]+(?:\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ'’\.\-]+){1,3})")
_INV_STOP = re.compile(
    r"university|hospital|klinik|institut|department|center|centre|zentrum|medicine|"
    r"gmbh|str\.|straße|campus|avenue|road|faculty|clinic|research", re.I)


_INV_TRAIL = re.compile(r"^(?:MD|PhD|Gastroenterology|Hepatology|Department|Dept|Klinik\w*|"
                        r"Medizinische|Medical|Universit\w*|Hospital|Centro|Institut\w*|Clinic\w*|"
                        r"Endoscopy|Internal|Center|Centre|Interdiszip\w*|and|und|&|der|für)$", re.I)


def _extract_investigators(text: str, cap: int = 30) -> list[str]:
    """Every investigator named with a Prof./Dr./PD title (not an institution)."""
    out, seen = [], set()
    for m in _INV_RE.finditer(text or ""):
        name = " ".join(m.group(1).split())
        if _INV_STOP.search(name):                          # the whole capture is an institution
            continue
        # trim trailing department/credential tokens that leaked past the surname
        toks = name.split()
        while len(toks) > 2 and _INV_TRAIL.match(toks[-1]):
            toks.pop()
        name = " ".join(toks)
        tail = name.split()[-1]
        if len(tail) < 3 or not tail[0].isupper():
            continue
        key = re.sub(r"\b(prof|pd|dr|med)\.?\b", "", name, flags=re.I)
        key = re.sub(r"\s+", " ", key).strip().lower()
        if len(key) < 4 or key in seen:
            continue
        seen.add(key)
        out.append(name)
        if len(out) >= cap:
            break
    return out


_PLANNED_N = re.compile(
    r"(\d{2,5})\s+(?:subjects?|patients?|participants?)\s+(?:need to be|will be|are to be|to be|"
    r"must be|shall be)\s+(?:enrolled|randomi[sz]ed|recruited|included)"
    r"|(?:enrol|randomi[sz]e|recruit)\w*\s+(?:a\s+total\s+of\s+)?(\d{2,5})\s+"
    r"(?:subjects?|patients?|participants?)"
    r"|sample size[^\d]{0,40}?(\d{2,5})\s*(?:subjects?|patients?|participants?)", re.I)


def _extract_planned_n(text: str) -> str:
    m = _PLANNED_N.search(text or "")
    if not m:
        return ""
    n = next((g for g in m.groups() if g), "")
    # also capture an evaluable target if stated nearby ("to obtain 724 evaluable")
    ev = re.search(r"(?:obtain|yield|achieve)\s+(\d{2,5})\s+evaluable", text or "", re.I)
    return f"{n} planned" + (f" ({ev.group(1)} evaluable)" if ev else "")


_DATE_TOK = r"([A-Z][a-z]{2,8}\s+\d{4}|\d{1,2}[\-/. ][A-Za-z]{3,9}[\-/. ]\d{2,4}|\d{4}[\-/]\d{2}[\-/]\d{2})"
_FPFV = re.compile(r"(?:FPFV|first\s+(?:patient|subject)\s+(?:first\s+)?(?:visit|in)|"
                   r"start\s+date|study\s+start)[^\n:]{0,30}[:)]\s*" + _DATE_TOK, re.I)
_LPLV = re.compile(r"(?:LPLV|last\s+(?:patient|subject)\s+(?:last\s+)?(?:visit|out)|"
                   r"(?:planned\s+)?end\s+date|end\s+of\s+(?:trial|study))[^\n:]{0,30}[:)]\s*"
                   + _DATE_TOK, re.I)


def _extract_study_period(text: str) -> tuple[str, str]:
    f = _FPFV.search(text or "")
    t = _LPLV.search(text or "")
    return ((f.group(1).strip() if f else ""), (t.group(1).strip() if t else ""))


_PUB_POLICY = re.compile(r"\b(?:publication\s+policy|results?\s+(?:shall|will|are to)\s+be\s+"
                         r"published|intend\w*\s+to\s+publish|will\s+be\s+submitted\s+for\s+"
                         r"publication)\b", re.I)
_PUB_CITATION = re.compile(r"\b(?:19|20)\d\d\b.{0,40}(?:doi|pmid|vol\.?|\bpp?\.)\b"
                           r"|\bdoi:\s*10\.\d{4}|\bPMID:\s*\d+", re.I)


# ---- comprehensive LLM enrichment for the complex / narrative fields --------------------
_ENRICH_SYS = (
    "You are a medical writer filling the ICH E3 Section-2 SYNOPSIS of a Clinical Study Report "
    "from the uploaded PROTOCOL and SAP. Apply the gating test: if the content could have been "
    "written before the study started, it is methodology and MUST be populated (objectives, "
    "criteria for evaluation, statistical methods, planned duration) — never leave those null when "
    "the protocol or SAP states them. Results-only fields (analysed N, actual study dates) must "
    "be null. Planned sample size never substitutes for analysed N. Reply with ONE JSON object only."
)


def _enrich_prompt(proto: str, sap: str, modality: str) -> str:
    return (
        "Fill these synopsis fields as JSON (null where unstated):\n"
        '{\n'
        '  "finished_product": "the investigational product/device TRADE or PRODUCT name '
        '(for a device, the trade name, e.g. not the manufacturer and not the model number)",\n'
        '  "active_ingredient": "the active ingredient/substance for a DRUG study; for a MEDICAL '
        'DEVICE study return exactly \\"Not applicable (medical device)\\"",\n'
        '  "study_centres": "the number of participating centres/sites AND the countries '
        '(e.g. \\"5 sites in India\\" or \\"9 centres in 5 European countries\\"); if individual '
        'sites with investigators/institutions/cities are listed, add them grouped by country, one '
        'per line. State the count+country when given. If the protocol does NOT enumerate the sites '
        '(e.g. a global multicentre trial whose site list is held in a separate document), state '
        'what IS present (e.g. \\"Global multicentre study; individual site list provided as a '
        'separate document.\\") and do NOT insert a bracketed \\"[to be entered]\\" placeholder",\n'
        '  "investigators": "LIST the coordinating / principal investigator name(s) stated in the '
        'protocol (name + affiliation, one per line) EXACTLY as written; do NOT add a cross-reference '
        'to an appendix or another section. If the protocol states the investigator list is provided '
        'in a separate document, return exactly \\"Provided as a separate document.\\"",\n'
        '  "study_period_from": "the PLANNED study start / first-patient-in date if stated, else '
        'null (never an actual/result date)",\n'
        '  "study_period_to": "the PLANNED study end / last-patient-out date if stated; if only an '
        'overall DURATION is given (e.g. \\"up to 12 months\\"), return that duration, else null",\n'
        '  "methodology": "a concise integrated methodology paragraph synthesised from the trial '
        'design AND the trial procedures (design, population, allocation, intervention/procedure, '
        'assessments, follow-up) — do not paste whole sections",\n'
        '  "statistical_methods": "a concise statistical-analysis summary, PREFERRING the SAP when '
        'present (analysis populations, primary-endpoint method/model, key secondary analyses, '
        'missing-data handling, significance level, software) — synthesise, do not copy the SAP",\n'
        '  "objective_primary": "the primary objective, verbatim",\n'
        '  "objective_secondary": "all secondary objectives, verbatim",\n'
        '  "test_product": "the test product, dose and mode of administration (for a device, the '
        'application/use; do NOT invent a drug dose for a device)",\n'
        '  "duration_treatment": "planned TREATMENT duration: state BASE duration and any EXTENSION '
        'separately (e.g. 52 weeks, extendable up to 104 weeks per amendment) — never describe only '
        'the extension as the duration",\n'
        '  "eval_primary": "primary efficacy endpoints/variables for evaluation — definitions from '
        'Protocol objectives/endpoints (verbatim labels); populate from protocol even when SAP is '
        'from another study or absent",\n'
        '  "eval_secondary": "secondary and safety evaluation criteria/endpoints — protocol order",\n'
        '  "diagnosis_inclusion": "concise eligibility DRIVERS (diagnosis + key inclusion criteria) '
        '— NOT the preamble sentence alone; do not substitute see SRM for actual criteria",\n'
        '  "publication": "an actual publication CITATION if one exists; a mere publication POLICY '
        'statement is NOT a citation — return null in that case"\n'
        '}\n\n'
        "Rules:\n"
        "- active_ingredient: substance/INN name ONLY — no dose or route (those belong in test_product).\n"
        "- objective_primary / objective_secondary: verbatim from protocol; do not merge endpoint lines "
        "into objective sentences without labels.\n"
        "- statistical_methods: prefer SAP when it matches the study; else protocol §9.\n\n"
        f"STUDY MODALITY (detected): {modality or 'unknown'}\n\n"
        f"PROTOCOL:\n{proto[:28000]}\n\n"
        f"SAP:\n{(sap or '(no SAP uploaded)')[:14000]}"
    )


def _enrich_llm(proto: str, sap: str, modality: str) -> dict | None:
    import csr_llm_json

    system = csr_llm_json.sections_1_2_system(
        "This call enriches Section 2 (Synopsis) narrative and methodology fields."
    )
    data, _err = csr_llm_json.ask_json(
        system=system,
        prompt=_enrich_prompt(proto, sap, modality),
        max_tokens=2400,
        retries=2,
    )
    return data


def _set(syn: CSRSynopsis, key: str, value: str, note: str) -> None:
    v = " ".join((value or "").split()) if "\n" not in (value or "") else (value or "").strip()
    if not v:
        return
    cv = CSRValue(v, SRC_PROTOCOL, note)
    syn.fields[key] = cv
    syn.extracted[key] = CSRValue(cv.value, cv.source, cv.note)


_NULLISH = {"", "null", "none", "n/a", "na", "not stated", "not applicable", "not specified",
            "unknown", "not available", "not found"}


def _sap_matches_protocol(protocol_result, sap_result) -> bool:
    """False when SAP is a different study — do not use its text for synopsis enrichment."""
    if sap_result is None or protocol_result is None:
        return False
    if getattr(sap_result, "document_id", None) == getattr(protocol_result, "document_id", None):
        return True
    try:
        import study_package_gate as spg
        import study_context as sc

        canon = spg.canonical_fingerprint(protocol_result)
        fp = spg.classify_document(
            canon, sap_result, source_type="SAP",
            document_id=getattr(sap_result, "document_id", "sap"),
            filename=getattr(sap_result, "filename", "sap.pdf"),
        )
        return fp.identity_status in (spg.MATCH, spg.ACCEPTED_FOR_PACKAGE)
    except Exception:
        return False


def enrich_synopsis(syn: CSRSynopsis, protocol_result, sap_result=None,
                    use_llm: bool = True) -> CSRSynopsis:
    """Field-specific semantic enrichment over Protocol + SAP (master prompt). Fills the cells the
    label scan cannot (all investigators, country-grouped centres, device product/ingredient,
    planned N, study period) and strengthens the narrative cells (methodology, statistical
    methods) — every value source-grounded, flagged for review."""
    ptext = _doc_full_text(protocol_result)
    stext = ""
    if sap_result is not None and _sap_matches_protocol(protocol_result, sap_result):
        stext = _doc_full_text(sap_result)
    if not ptext.strip():
        return syn
    modality = _detect_modality(ptext)

    # ---- deterministic hard fields ------------------------------------------------------
    # device modality: Active Ingredient is Not Applicable; never leave a device name there.
    if modality == "device":
        _set(syn, "active_ingredient", "Not applicable (medical device)", "device study")
        if not syn.get("finished_product").filled:
            tn = _device_trade_name(ptext)
            if tn:
                _set(syn, "finished_product", tn, "device trade name (verify)")
    # phase (STEP 3/14): a device / pilot / feasibility / observational study legitimately has NO
    # development phase — write an explicit "Not applicable" rather than leaving it blank. Never
    # infer a phase from design. Only when the label/semantic scan found none.
    # A device study has no development phase: force "Not applicable" and OVERRIDE a stray
    # SEMANTIC "Phase X" match (e.g. "phase 1 of the program"). A phase from a real label
    # (FOUND_DIRECT / FOUND_FROM_TITLE_PAGE — i.e. the protocol itself states a regulatory phase)
    # is authoritative and kept.
    _ph_status = field_status(syn, "phase")
    if modality == "device":
        if (not syn.get("phase").filled) or _ph_status == "FOUND_SEMANTIC":
            _set(syn, "phase", "Not applicable (medical device)", "device study")
    elif not syn.get("phase").filled:
        if re.search(r"\b(pilot|feasibilit\w*|exploratory|observational|registry|"
                     r"quality[- ]improvement|program(?:me)?)\b", ptext[:5000], re.I):
            _set(syn, "phase", "Not applicable (pilot/feasibility study)",
                 "non-phased study (pilot/feasibility/observational)")
    # all investigators (the label scan keeps only the first / PI)
    invs = _extract_investigators(ptext)
    if len(invs) >= 1:
        cur = syn.get("investigators").value
        if not cur or len(invs) > (cur.count(";") + 1):
            _set(syn, "investigators", "; ".join(invs), f"{len(invs)} investigator(s) (verify)")
    elif not syn.get("investigators").filled and re.search(
            r"(participating\s+)?investigators?\b[\s\S]{0,90}\b(provided|available|listed|given|"
            r"found)\b[\s\S]{0,45}\bseparate\s+(document|file|list|appendix|manual)", ptext, re.I):
        # the protocol itself states the investigator list is kept in a separate document -> say so
        # (an honest, informative placeholder instead of a blank "[to be entered]").
        _set(syn, "investigators", "Provided as a separate document.",
             "protocol defers the investigator list to a separate document")
    # planned N (keep PLANNED separate from analysed)
    pn = _extract_planned_n(ptext)
    if pn and not re.search(r"\d", syn.get("n_planned").value):
        _set(syn, "n_planned", pn, "planned (from sample-size rationale)")
    # study period from FPFV / LPLV (planned dates, flagged)
    f, t = _extract_study_period(ptext)
    if f and not syn.get("study_period_from").filled:
        _set(syn, "study_period_from", f, "planned FPFV (verify vs trial records)")
    if t and not syn.get("study_period_to").filled:
        _set(syn, "study_period_to", t, "planned LPLV (verify vs trial records)")
    # publication: a policy is not a citation
    if not syn.get("publication").filled:
        if _PUB_CITATION.search(ptext):
            pass                                            # a real citation -> let LLM extract
        elif _PUB_POLICY.search(ptext):
            _set(syn, "publication", "Not available in the source documents "
                 "(a publication policy is stated, but no citation).", "publication policy only")

    # ---- LLM enrichment for the narrative / complex cells --------------------------------
    if use_llm:
        data = _enrich_llm(ptext, stext, modality) or {}
        # narrative cells where the LLM synthesis is authoritative (the label scan captures these
        # poorly — e.g. a flattened schedule table for Duration) -> the LLM value overrides.
        _PREFER_LLM = {"study_centres", "methodology", "statistical_methods", "duration_treatment",
                       "test_product", "eval_primary", "eval_secondary", "diagnosis_inclusion"}
        for key in ("study_centres", "methodology", "statistical_methods", "test_product",
                    "duration_treatment", "finished_product", "active_ingredient",
                    "objective_primary", "objective_secondary", "publication",
                    "eval_primary", "eval_secondary", "diagnosis_inclusion",
                    # LLM-fetched identity/planning cells (fill only when the deterministic pass
                    # left them empty): investigators + planned study period.
                    "investigators", "study_period_from", "study_period_to"):
            raw = data.get(key)
            if not isinstance(raw, str):
                continue
            val = raw.strip()
            if val.lower() in _NULLISH:
                continue
            if key == "statistical_methods" and _statistical_methods_is_supplement_leak(val):
                continue
            # keep the deterministic device-ingredient verdict (Not applicable) authoritative
            if key == "active_ingredient" and modality == "device":
                continue
            cur = syn.get(key)
            # a value is a PLACEHOLDER when empty or carrying "[to be entered]" / "not stated" /
            # the deterministic "separate investigator list" stub.
            _ph = re.compile(r"\[\s*to be entered|\bto be entered\b|\[\s*not\b|not stated|"
                             r"separate investigator list", re.I)
            _cur_is_ph = (not cur.filled) or bool(_ph.search(cur.value or ""))
            _llm_is_ph = bool(_ph.search(val))
            # keep a REAL deterministic value unless this is a narrative cell the LLM owns; but a
            # placeholder current value may always be replaced by the LLM.
            if cur.filled and not _cur_is_ph and key not in _PREFER_LLM:
                continue
            # never let a placeholder LLM value overwrite a REAL (non-placeholder) current value.
            if cur.filled and not _cur_is_ph and _llm_is_ph:
                continue
            src = "SAP" if key == "statistical_methods" and stext.strip() else "Protocol"
            _set(syn, key, val, _provenance_note(key, source=src))
            if key == "active_ingredient" and modality != "device":
                # Strip dose/route accidentally placed in the ingredient cell.
                val2 = re.sub(r"\s+\d+\s*mg\b.*$", "", val, flags=re.I).strip()
                if val2 and val2 != val:
                    _set(syn, key, val2, _provenance_note(key))
    return syn


# ----------------------------------------------------------------- semantic fallback (deterministic)
# When the standard label scan does not recognize a field's label, find the field's content by its
# SEMANTIC heading/concept cues instead (format-agnostic). Pure deterministic — no model call. Study-
# agnostic clinical vocabulary; never TLF results. An unmatched label => try semantics, not "N/A".
_SEM_CUES = {
    "sponsor": r"\bsponsor(?:ed by)?\b|study conducted by|research sponsor",
    "study_centres": r"\bstudy\s+(?:centre|center|site)s?\b|participating\s+(?:centre|center|site|institution)s?|clinical sites|trial sites|multicent|number of (?:centre|center|site)s?",
    "objective_primary": r"\bobjective(?:s)?\b|purpose of (?:the|this) (?:study|trial)|aim(?:s)? of (?:the|this) (?:study|trial)|primary aim|study objective",
    "objective_secondary": r"secondary objective(?:s)?|secondary aim(?:s)?",
    "methodology": r"\b(?:study|trial|overall)\s+design\b|methodolog|design and plan|study schema",
    "diagnosis_inclusion": r"\bindication\b|disease under (?:study|investigation)|study population|target population|inclusion criteria|eligibilit|patient selection|main criteria for inclusion",
    "test_product": r"investigational\s+(?:product|device|medicinal product|agent)|study\s+(?:treatment|drug|device|intervention|medication)|test\s+(?:product|treatment)",
    "duration_treatment": r"duration of (?:treatment|therapy|intervention)|treatment\s+(?:duration|period)|treatment exposure period|intervention duration",
    "eval_primary": r"primary\s+(?:endpoint|outcome|efficacy endpoint|evaluation|variable|target variable)",
    "eval_secondary": r"secondary\s+(?:endpoint|outcome|evaluation|variable|target variable)",
    "statistical_methods": r"statistical\s+(?:method|analys[ei]s|consideration|analysis plan)|sample[- ]?size (?:determination|calculation)|analysis population",
    "n_planned": r"\bsample size\b|number of (?:subjects|patients|participants)\b|planned (?:enrol|sample)|approximately\s+\d+\s+(?:subjects|patients|participants|cases)",
    "phase": r"\bphase\s+(?:0|i{1,3}v?|[1-4])(?:\s*/\s*(?:i{1,3}v?|[1-4]))?\b",
}
_SEM_NOTE = "semantic protocol section (no standard label)"


def _all_text(result, pages: int = 80) -> str:
    out = []
    for pg in (getattr(result, "pages", []) or [])[:pages]:
        for r in sorted(getattr(pg, "regions", []) or [], key=lambda x: getattr(x, "reading_order", 0) or 0):
            t = (getattr(r, "text", "") or getattr(r, "description", "") or "").strip()
            if t:
                out.append(t)
    return "\n".join(out)


def _sections(text: str):
    """Split protocol text into (heading, body) sections on heading-like lines (numbered or short
    Title/UPPER lines). Heuristic + format-agnostic."""
    lines = [ln.rstrip() for ln in (text or "").splitlines()]
    hpat = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?[A-Z][A-Za-z0-9][A-Za-z0-9 ,/()&'\-]{1,70}$")
    secs, cur_h, cur_b = [], "", []
    for ln in lines:
        s = ln.strip()
        is_head = bool(s) and len(s.split()) <= 12 and not s.endswith((".", ":", ";")) and hpat.match(s) is not None
        if is_head:
            if cur_h or cur_b:
                secs.append((cur_h, "\n".join(cur_b).strip()))
            cur_h, cur_b = s, []
        else:
            cur_b.append(ln)
    if cur_h or cur_b:
        secs.append((cur_h, "\n".join(cur_b).strip()))
    return secs


def _semantic_fill(syn: CSRSynopsis, result) -> None:
    """Fill empty AUTO fields from the protocol's semantic sections when the label scan missed them.
    Deterministic, provenance-noted (_SEM_NOTE). Never overwrites a label-scan value; never fills
    MANUAL fields; never fabricates (leaves empty if no section matches)."""
    text = _all_text(result)
    if not text:
        return
    secs = _sections(text)
    # section-heading based fields
    for key in AUTO_FIELDS:
        if key in ("phase", "sponsor", "active_ingredient", "title"):
            continue
        if syn.get(key).filled or key not in _SEM_CUES:
            continue
        cue = re.compile(_SEM_CUES[key], re.I)
        for head, body in secs:
            if head and cue.search(head) and body and not _reject(key, body):
                if key == "statistical_methods" and re.match(
                        r"(?i)^statistical\s+analyses?\s*$", (head or "").strip()):
                    continue
                if key == "statistical_methods" and _statistical_methods_is_supplement_leak(body):
                    continue
                val = _reflow(body.splitlines(), cap=900)
                if val and len(val) >= 3:
                    syn.fields[key] = CSRValue(val, SRC_PROTOCOL, _SEM_NOTE)
                    syn.extracted[key] = CSRValue(val, SRC_PROTOCOL, _SEM_NOTE)
                    break
    # phase: sentence-level
    if not syn.get("phase").filled:
        m = re.search(r"\bphase\s+(0|i{1,3}v?|[1-4])(?:\s*/\s*(i{1,3}v?|[1-4]))?\b", text, re.I)
        if m:
            val = _clean_phase(m.group(0))
            if val:
                syn.fields["phase"] = CSRValue(val, SRC_PROTOCOL, _SEM_NOTE)
                syn.extracted["phase"] = CSRValue(val, SRC_PROTOCOL, _SEM_NOTE)
    # sponsor: scan the first ~2500 chars for a sponsor statement, take the entity
    if not syn.get("sponsor").filled:
        head = text[:2500]
        for ln in head.splitlines():
            s = ln.strip()
            m = re.search(r"(?:study\s+)?sponsor(?:ed by|\s+name)?\s*[:\-]?\s*(.+)$", s, re.I)
            if m and m.group(1).strip() and len(m.group(1).strip()) > 2 and not re.search(r"\b(cro|investigator|site)\b", m.group(1), re.I):
                val = m.group(1).strip()[:120]
                syn.fields["sponsor"] = CSRValue(val, SRC_PROTOCOL, _SEM_NOTE)
                syn.extracted["sponsor"] = CSRValue(val, SRC_PROTOCOL, _SEM_NOTE)
                break


def sponsor_evidence(result) -> dict:
    """Separate a labeled legal sponsor from a financing unit or an unnamed sponsor role."""
    legal, financing, roles = [], [], []
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return {"legal_sponsor": [], "financing_units": [], "role_mentions": []}
    for i, page in enumerate(doc):
        flat = re.sub(r"\s+", " ", page.get_text("text") or "")
        for match in re.finditer(
                r"(?:legal sponsor|name of sponsor|sponsor name)\s*[:#]\s*([^.]{3,120})",
                flat, re.I):
            legal.append({"page": i + 1, "value": match.group(1).strip(" .")})
        for match in re.finditer(r"financially sponsored by\s+([^.]{3,160})", flat, re.I):
            financing.append({"page": i + 1, "unit": re.sub(r"\s+", " ", match.group(1)).strip()})
        if re.search(r"\bthe sponsor is responsible\b", flat, re.I):
            roles.append({"page": i + 1, "role": "sponsor obligations; no sponsor name in the sentence"})
    doc.close()
    return {"legal_sponsor": legal, "financing_units": financing, "role_mentions": roles[:8]}


def apply_sponsor_resolution(syn, result) -> dict:
    """Fill a legal sponsor only from a sponsor-name label. A financing department stays unresolved."""
    decision = sponsor_evidence(result)
    current = syn.get("sponsor")
    if decision["legal_sponsor"]:
        value = decision["legal_sponsor"][0]["value"]
        syn.fields["sponsor"] = CSRValue(value, SRC_PROTOCOL, "labeled legal sponsor")
        return decision
    if not decision["financing_units"]:
        return decision
    unit = decision["financing_units"][0]
    note = (current.note or "")
    looks_like_unit = "department" in (current.value or "").lower() or "LEGAL_SPONSOR_UNRESOLVED" in note
    if current.filled and current.value.strip() and not looks_like_unit and "financial" not in current.value.lower():
        return decision
    statement = (
        "Legal sponsor not identified in the protocol. "
        f"Page {unit['page']} states that the study is financially sponsored by {unit['unit']}. "
        "That statement identifies a financing unit, not a legal sponsor. Review required."
    )
    syn.fields["sponsor"] = CSRValue(statement, SRC_PROTOCOL, "LEGAL_SPONSOR_UNRESOLVED")
    return decision


def field_status(syn: CSRSynopsis, key: str) -> str:
    """Per-field state (spec §2): distinguish not-found from not-available from manual-required."""
    cv = syn.get(key)
    if key in MANUAL_FIELDS:
        return "FOUND_MANUAL" if cv.filled else "MANUAL_REQUIRED"
    if not cv.filled:
        return "NOT_AVAILABLE"
    raw_note = (cv.note or "")
    note = raw_note.lower()
    if "title page" in note:
        return "FOUND_FROM_TITLE_PAGE"
    if "semantic" in note:
        return "FOUND_SEMANTIC"
    if raw_note.startswith("†") or _AI_NOTE.lower() in note or "model" in note or "ai-" in note:
        return "FOUND_SEMANTIC"
    return "FOUND_DIRECT"


def extraction_log(syn: CSRSynopsis) -> list[dict]:
    """Mandatory per-field EXTRACTION LOG (front-matter spec STEP 7.6): for every Synopsis field —
    its state, the source it came from, the rule/provenance that filled it, and (when empty) the
    reason it is a placeholder. Makes the extraction auditable and distinguishes
    not-found vs not-available vs manual/results-input-required."""
    rows = []
    for k, label in SYNOPSIS_FIELDS.items():
        cv = syn.get(k)
        status = field_status(syn, k)
        filled = bool((cv.value or "").strip())
        note = (cv.note or "").strip()
        if status == "FOUND_DIRECT":
            rule = note or "standard label scan"
        elif status == "FOUND_SEMANTIC":
            rule = note or "semantic section match"
        elif status == "FOUND_FROM_TITLE_PAGE":
            rule = "back-filled from Title Page (§1)"
        else:
            rule = ""
        if filled:
            placeholder_reason = ""
        elif status == "MANUAL_REQUIRED":
            placeholder_reason = note or EXTERNAL_HINTS.get(k, "results/conduct input — not in the protocol")
        else:  # NOT_AVAILABLE
            placeholder_reason = "field genuinely absent from the protocol (no label or semantic match)"
        rows.append({"field_id": k, "label": label, "status": status, "source": cv.source,
                     "value_present": filled, "value_preview": (cv.value or "")[:80],
                     "rule": rule, "placeholder_reason": placeholder_reason})
    return rows


_VERSION_RE = re.compile(r"\bversion\s+(?:no\.?\s*|number\s*)?([0-9]+(?:\.[0-9]+)?[A-Za-z]?)\b", re.I)
# a version token that is really a template/calendar date: "version 19-Nov-2015" (num then -Mon- / -digits)
_VERSION_IS_DATE = re.compile(r"\s*[-/]\s*(?:\d|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", re.I)


def _protocol_version(text: str) -> str:
    """The PROTOCOL's version number, ignoring 'Template version 19-Nov-2015' (a date, not a
    protocol version) and other 'template version ...' labels. Returns the first real match, '' if
    none."""
    for m in _VERSION_RE.finditer(text):
        pre = text[max(0, m.start() - 12): m.start()].lower()
        if "template" in pre:                          # 'Template version ...' -> not the protocol version
            continue
        if _VERSION_IS_DATE.match(text[m.end(): m.end() + 6]):   # '19-Nov-2015' / '19-01-...' -> a date
            continue
        return m.group(1)
    return ""


def detect_amendment(result) -> dict:
    """STEP 6: is this an AMENDED protocol, and which amendment? Returns {is_amendment, number,
    version, date, label}. The CSR documents the study as conducted under the FINAL amendment, so
    the amendment id goes with the Protocol number and the amendment list to §9.8. Does not diff the
    original vs amended text; it records the amendment identity and the change-log is excluded from
    field capture by `_reject`."""
    # scan the whole front matter (cover + synopsis + early body); the amendment id often sits on the
    # cover page which _front_text may order AFTER the synopsis, so do not restrict to the first chars.
    text = (_front_text(result) if result is not None else "")[:40000]
    try:
        text = text + "\n" + _all_text(result, pages=3)[:6000]   # ensure the real cover page is included
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis")
    out = {"is_amendment": False, "number": "", "version": "", "date": "", "label": ""}
    if not text:
        return out
    matches = list(_AMENDMENT_ID_RE.finditer(text))
    ver = _protocol_version(text)
    if not matches and not re.search(r"\bamend(?:ment|ed)\b", text, re.I):
        if ver:
            out["version"] = ver
        return out
    out["is_amendment"] = bool(matches) or bool(re.search(r"\bamend(?:ment|ed)\b", text, re.I))
    if matches:
        # the CSR documents the FINAL amendment -> take the HIGHEST amendment number, not the first
        def _num(mt):
            mm = re.match(r"\d+", mt.group(1))
            return int(mm.group(0)) if mm else -1
        best = max(matches, key=_num)
        out["number"] = best.group(1)
        window = text[max(0, best.start() - 40): best.end() + 80]
        d = _AMEND_DATE_RE.search(window) or _AMEND_DATE_RE.search(text)
        if d:
            out["date"] = d.group(1)
    if ver:
        out["version"] = ver
    out["label"] = (f"Amendment {out['number']}" if out["number"] else "Amended protocol") \
        + (f" ({out['date']})" if out["date"] else "") \
        + (f", Version {out['version']}" if out["version"] else "")
    return out


_INCLUSION_PREAMBLE_ONLY = re.compile(
    r"^(?:patients?\s+)?(?:are\s+)?eligible\s+only\s+if\s+all\b|"
    r"^subject\s+is\s+eligible\s+only\s+if\s+all\b",
    re.I)


def _protocol_markdown(result, max_chars: int = 400000) -> str:
    for e in getattr(result, "exports", []) or []:
        if getattr(e, "fmt", "") == "markdown":
            md = e.data.decode("utf-8", "replace")
            md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
            return md[:max_chars]
    return ""


_SUPPLEMENT_STAT_RE = re.compile(
    r"(?i)gehan['’]s\s+generali[sz]ed\s+wilcoxon"
)
_SYNOPSIS_STAT_MARKERS = re.compile(
    r"(?i)\bPEAS\b|Primary\s+Efficacy\s+Analysis\s+Set|Supportive\s+Efficacy\s+Analysis\s+Set|"
    r"\bSEAS\b|Kaplan-Meier|Safety\s+Analysis\s+Set|Composite\s+variable\s+strategy"
)


def _statistical_methods_is_supplement_leak(text: str) -> bool:
    """Supplement 'Statistical analyses' appendix text is not the protocol synopsis cell."""
    t = (text or "").strip()
    if not t:
        return False
    if _SYNOPSIS_STAT_MARKERS.search(t):
        return False
    if _SUPPLEMENT_STAT_RE.search(t):
        return True
    if re.search(r"(?i)supplementary\s+(?:material|appendix)", t[:250]):
        return True
    return False


def _extract_synopsis_statistical_methods(result) -> str:
    """Best protocol synopsis 'Statistical Methods:' paragraph (ICH §2 row), not supplement appendix."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    try:
        import fitz

        doc = fitz.open(stream=raw, filetype="pdf")
        txt = "\n".join((doc[i].get_text("text") or "") for i in range(doc.page_count))
        doc.close()
    except Exception:
        return ""
    candidates: list[tuple[int, int, str]] = []
    pat = re.compile(
        r"(?is)\bStatistical\s+Methods\s*:?\s*(.+?)(?=\n\s*(?:Sample\s+Size|"
        r"Determination\s+of\s+Sample|Interim\s+Analys|Ethics|Study\s+Duration|"
        r"Number\s+of\s+(?:Subjects|Participants)|\d+\.\s+[A-Z]{3,})|\Z)",
    )
    for m in pat.finditer(txt):
        if re.search(r"(?i)FOR PLANNED ANALYSES|\.{5,}", m.group(0)[:120]):
            continue
        body = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", m.group(1))
        body = re.sub(r"\s+", " ", body).strip()
        if len(body) < 120:
            continue
        score = len(_SYNOPSIS_STAT_MARKERS.findall(body))
        if re.search(r"(?i)^The general information of study participants", body):
            score += 8
        if re.search(r"(?i)summarized based on\s+all randomized", body):
            score += 4
        if re.search(r"(?i)Composite variable strategy", body):
            score += 2
        if re.search(r"(?i)^FOR PLANNED ANALYSES|^\d+\.\d+\s+General Principles", body):
            score -= 20
        if _statistical_methods_is_supplement_leak(body):
            score -= 5
        candidates.append((score, len(body), body))
    if not candidates:
        return ""
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    score, _ln, best = candidates[0]
    if score < 1:
        return ""
    if len(best) > 2200:
        cut = best.rfind(". ", 0, 2200)
        best = best[: cut + 1] if cut > 400 else best[:2200]
    return best


_NON_SYNOPSIS_NOTES = re.compile(
    r"(?i)synopsis table|label scan|protocol synopsis|from Title Page"
)


def _field_from_non_synopsis(cv: CSRValue | None) -> bool:
    if cv is None or not (cv.value or "").strip():
        return False
    note = cv.note or ""
    if note == _SEM_NOTE:
        return True
    if re.search(r"(?i)from Protocol §[0-9]|§3 objectives|semantic protocol", note):
        return True
    if _statistical_methods_is_supplement_leak(cv.value):
        return True
    return not _NON_SYNOPSIS_NOTES.search(note)


def _reconcile_synopsis_table_fields(syn: CSRSynopsis, result) -> None:
    """Re-anchor §2 cells to the protocol SYNOPSIS table (ICH), not body/supplement/SAP."""
    region = _synopsis_region_text(result)
    if region:
        found = _parse_segments(region)
        for key, val in found.items():
            if key not in SYNOPSIS_FIELDS or not (val or "").strip() or _reject(key, val):
                continue
            cv = syn.get(key)
            if cv is not None and cv.source == SRC_MANUAL:
                continue
            cur = (cv.value or "").strip() if cv else ""
            if key == "phase":
                val = _clean_phase(val)
            if not cur or _field_from_non_synopsis(cv):
                _set(syn, key, val, "from protocol synopsis table")
    _reconcile_statistical_methods(syn, result)


def _reconcile_statistical_methods(syn: CSRSynopsis, result) -> None:
    """Ensure §2 statistical methods = protocol synopsis (PEAS/KM/ICE), not supplement appendix."""
    cv = syn.fields.get("statistical_methods")
    if cv is not None and cv.source == SRC_MANUAL and (cv.value or "").strip():
        return
    cur = (cv.value or "").strip() if cv else ""
    canonical = _extract_synopsis_statistical_methods(result)
    if not canonical:
        return
    replace = (
        not cur
        or _statistical_methods_is_supplement_leak(cur)
        or (_SYNOPSIS_STAT_MARKERS.search(canonical) and not _SYNOPSIS_STAT_MARKERS.search(cur))
    )
    if replace:
        _set(syn, "statistical_methods", canonical, "from protocol synopsis Statistical Methods")


def _fill_eval_from_endpoints_section(syn: CSRSynopsis, protocol_result) -> None:
    """Populate eval_primary / eval_secondary from Protocol §3 / synopsis table."""
    if syn.get("eval_primary").filled and syn.get("eval_secondary").filled:
        return
    md = _protocol_markdown(protocol_result)
    if md:
        syn_m = re.search(
            r"(?:1\.1\.?\s*)?Synopsis(.*?)(?:1\.2\.?\s*Schema|2\.?\s*INTRODUCTION\b)",
            md, re.I | re.S)
        if syn_m:
            block = syn_m.group(1)[:25000]
            for label, key in (("Primary", "eval_primary"), ("Secondary", "eval_secondary"),
                               ("Efficacy", "eval_primary"), ("Safety", "eval_secondary")):
                if syn.get(key).filled:
                    continue
                row = re.search(
                    rf"{label}[^\n]{{0,40}}(?:Endpoint|Objective|Variable)[s]?\s*[:\-]?\s*([^\n]{{20,800}})",
                    block, re.I)
                if row:
                    _set(syn, key, row.group(1).strip(), "from Protocol synopsis table")
    text = _doc_full_text(protocol_result, max_pages=70)
    if not text.strip() and not md:
        return
    if not text.strip():
        text = md
    m = re.search(
        r"(?:3\.?\s*)?OBJECTIVES\s+AND\s+ENDPOINTS\b(.*?)(?=\n\s*4\.?\s*STUDY\s+DESIGN\b|\Z)",
        text, re.I | re.S)
    if not m:
        m = re.search(r"Primary\s+(?:Objective|Endpoint)(.*?)(?=4\.?\s*STUDY\s+DESIGN|\Z)", text, re.I | re.S)
        block = m.group(0) if m else ""
    else:
        block = m.group(1)
    block = block[:18000]
    if not block.strip():
        return

    def _slice(label: str) -> str:
        pat = re.compile(
            rf"{label}\s*(?:Endpoint|Objective|Variable)s?\s*[:\-]?\s*(.*?)"
            rf"(?=(?:Secondary|Primary|Exploratory|Other)\s+(?:Endpoint|Objective|Variable)s?\s*[:\-]|$)",
            re.I | re.S)
        sm = pat.search(block)
        if sm:
            return _reflow(sm.group(1).splitlines(), cap=2500)
        return ""

    if not syn.get("eval_primary").filled:
        prim = _slice("Primary") or _slice("Co-Primary")
        if prim:
            _set(syn, "eval_primary", prim, "from Protocol §3 objectives/endpoints")
    if not syn.get("eval_secondary").filled:
        sec = _slice("Secondary") or _slice("Key secondary")
        if sec:
            _set(syn, "eval_secondary", sec, "from Protocol §3 objectives/endpoints")
    if not syn.get("statistical_methods").filled:
        sm = re.search(
            r"9\.?\s*STATISTICAL\s+CONSIDERATIONS\b(.*?)(?=\n\s*10\.?\s*SUPPORTING|\Z)",
            text, re.I | re.S)
        if not sm and md:
            sm = re.search(
                r"#+\s*9\.?\s*STATISTICAL\s+CONSIDERATIONS\b(.*?)(?=#+\s*10\.|\Z)",
                md, re.I | re.S)
        if sm:
            stats = _reflow(sm.group(1).splitlines(), cap=2000)
            if stats and len(stats) > 80:
                _set(syn, "statistical_methods", stats, "from Protocol §9 (summarized)")

    # Derive eval endpoints from objective text when objectives embed endpoint lines (common GSK layout).
    if not syn.get("eval_primary").filled:
        op = (syn.get("objective_primary").value or "")
        m = re.search(r"(Annualized rate of moderate/severe exacerbations[^\n.]*)", op, re.I)
        if m:
            _set(syn, "eval_primary", m.group(1).strip(), "primary endpoint from Protocol objectives")
    if not syn.get("eval_secondary").filled:
        combined = (syn.get("objective_secondary").value or "") + "\n" + (syn.get("objective_primary").value or "")
        sec_lines = []
        for ln in combined.splitlines():
            s = ln.strip()
            if re.match(r"(Time to first|Proportion of|Annualized rate of exacerbations requiring)", s, re.I):
                sec_lines.append(s)
        if sec_lines:
            _set(syn, "eval_secondary", "\n".join(sec_lines[:8]), "secondary endpoints from Protocol objectives")


def _summarize_inclusion_for_synopsis(text: str, cap: int = 1200) -> str:
    """Eligibility drivers for the synopsis row — not preamble-only (patch §B)."""
    lines: list[str] = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s or (_INCLUSION_PREAMBLE_ONLY.match(s) and len(s) < 200):
            continue
        if re.match(r"^[\d\[\(•\-\u2022]", s) or re.search(r"\b(?:years?|mmHg|FEV|COPD|eosinophil|HbA1c)\b", s, re.I):
            lines.append(s)
        elif len(s) > 45 and not re.search(r"\bSRM\b|see\s+(?:the\s+)?(?:SRM|appendix)\b", s, re.I):
            lines.append(s)
        if sum(len(x) for x in lines) > cap:
            break
    body = "\n".join(lines[:12]).strip()
    return body[:cap] if body else ""


def _backfill_diagnosis_inclusion(syn: CSRSynopsis, title_page) -> None:
    inc_val = (syn.get("diagnosis_inclusion").value or "").strip()
    preamble_only = inc_val and _INCLUSION_PREAMBLE_ONLY.match(inc_val) and len(inc_val) < 220
    if inc_val and not preamble_only:
        return
    crit = getattr(title_page, "inclusion", None)
    if crit is None or not crit.filled:
        return
    summary = _summarize_inclusion_for_synopsis(crit.value)
    if summary:
        _set(syn, "diagnosis_inclusion", summary, "from Protocol §5.1 inclusion criteria (summarized)")


def _fix_duration_treatment(syn: CSRSynopsis) -> None:
    """Base + extension must both appear when the protocol defines both (negative example fix)."""
    cv = syn.get("duration_treatment")
    v = (cv.value or "").strip()
    if not v:
        return
    if re.search(r"\bbeyond\s+\d+\s*weeks\b", v, re.I) and not re.search(
            r"\b(?:52|first)\s*weeks\b|\bup to\s+\d+\s*weeks\b.*\bextend", v, re.I):
        # Likely extension-only wording — flag, do not invent base duration.
        if "verify" not in (cv.note or "").lower():
            syn.fields["duration_treatment"] = CSRValue(
                v, cv.source, _provenance_note("duration_treatment") + " (may be missing base duration)")


def self_audit(syn: CSRSynopsis, title_page=None) -> list[str]:
    """Front-matter self-audit (spec STEP 7 + patch §D): conduct-data gating, identity vs §1,
    synopsis field classes, and inclusion summary quality. Returns issue strings ([] = clean)."""
    issues = []
    # (7.4) results fields must NOT be filled from protocol text — they are manual/TLF only. (Study
    # period is exempt: a PLANNED start/end/duration from the protocol is reported, labelled planned.)
    for k in ("n_analysed", "publication"):
        cv = syn.get(k)
        if cv.filled and cv.source in (SRC_PROTOCOL, SRC_METADATA):
            issues.append(f"CONDUCT_FROM_PROTOCOL:{k} (results/conduct value must be manual/TLF, not protocol)")
    # study period is allowed from the protocol only when clearly labelled planned
    for k in ("study_period_from", "study_period_to"):
        cv = syn.get(k)
        if cv.filled and cv.source in (SRC_PROTOCOL, SRC_METADATA) and "planned" not in (cv.note or "").lower():
            issues.append(f"STUDY_PERIOD_NOT_LABELLED_PLANNED:{k} (protocol study dates must be marked planned)")
    # objectives should be present for a real protocol (soft check)
    if not syn.get("objective_primary").filled:
        issues.append("OBJECTIVE_PRIMARY_MISSING (no primary objective extracted)")
    # (7.1) identity consistency vs Title Page §1, when supplied
    if title_page is not None:
        def _tp(k):
            try:
                v = title_page.get(k)
                return (getattr(v, "value", "") or "").strip()
            except Exception:
                return ""
        for syn_key, tp_key, name in (("sponsor", "sponsor", "sponsor"),
                                      ("title", "title", "study title")):
            sv = (syn.get(syn_key).value or "").strip()
            tv = _tp(tp_key)
            if sv and tv and sv[:40].lower() not in tv.lower() and tv[:40].lower() not in sv.lower():
                issues.append(f"IDENTITY_MISMATCH:{name} (Synopsis vs Title Page differ)")
        pn = (_tp("protocol") or "").strip()
        if pn and re.search(r"\b(?:NCT|EudraCT|EUDRA|IND\s|\d{4}-\d{6}-\d{2})", pn, re.I):
            issues.append(f"IDENTIFIERS: protocol number may embed registry IDs: '{pn}'")
    # (11) methodology must not be empty placeholders; eval criteria never gated
    for key in ("eval_primary", "eval_secondary", "statistical_methods", "methodology",
                "diagnosis_inclusion"):
        cv = syn.get(key)
        v = (cv.value or "").strip()
        if not v or v.lower().startswith("[to be entered"):
            issues.append(f"SYNOPSIS_CLASS: methodology field '{key}' is gated or empty")
    pn_pl = (syn.get("n_planned").value or "").strip()
    pn_an = (syn.get("n_analysed").value or "").strip()
    if pn_pl and pn_an and pn_pl == pn_an:
        issues.append("SYNOPSIS_CLASS: planned and analysed patient numbers must differ")
    # (12) inclusion preamble-only
    inc = (syn.get("diagnosis_inclusion").value or "").strip()
    if inc and _INCLUSION_PREAMBLE_ONLY.match(inc) and len(inc) < 160:
        issues.append("INCLUSION_SUMMARY: contains preamble only, not eligibility drivers")
    return issues


def render_extraction_log(syn: CSRSynopsis) -> str:
    """Human-readable markdown of extraction_log (for the review/QA output the spec requires)."""
    rows = extraction_log(syn)
    out = []
    amd = syn.amendment or {}
    if amd.get("is_amendment"):
        out.append(f"_Amendment detected: **{amd.get('label') or ('Amendment ' + amd.get('number',''))}** "
                   f"— study documented as conducted under this amendment; amendment list → §9.8._\n")
    out += ["| Field | Status | Source | Rule / provenance | Placeholder reason |",
            "|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['label']} | {r['status']} | {r['source']} | "
                   f"{r['rule'] or '—'} | {r['placeholder_reason'] or '—'} |")
    return "\n".join(out)


# CSR §2 Table 1 is rendered verbatim from the protocol region; these cells may be LLM-enriched
# for Table 2 / export fallbacks without rewriting Table 1 HTML.
_TABLE2_LLM_FIELD_KEYS = frozenset({
    "eval_primary", "eval_secondary", "objective_primary", "objective_secondary",
    "statistical_methods", "methodology", "n_planned", "study_centres",
    "diagnosis_inclusion", "test_product", "duration_treatment", "active_ingredient",
    "finished_product", "investigators", "study_period_from", "study_period_to",
    "title", "sponsor", "phase",
})


def _synopsis_table2_llm_enabled() -> bool:
    return os.environ.get("CSR_SYNOPSIS_TABLE2_LLM", "1").strip().lower() in (
        "1", "true", "yes", "on")


def build_csr_synopsis(result, title_page=None, sap_result=None,
                       use_llm: bool = True, verbatim: bool | None = None) -> CSRSynopsis:
    """Extract every protocol-derivable synopsis field; leave results fields for manual entry.
    If a built Title Page (§1) is passed, its cleanly-read values back-fill any synopsis cell
    the label scan left empty (same facts, different section). A field-specific semantic
    enrichment pass over the Protocol + SAP then fills the dynamic cells the label scan cannot
    (all investigators, country-grouped centres, device product/ingredient, planned N, study
    period) and strengthens methodology / statistical methods. Model-filled cells are flagged."""
    # VERBATIM mode (user rule): reproduce the protocol's own synopsis table — take each row's value
    # straight from the label-scan of the protocol SYNOPSIS section, and SKIP the LLM / semantic
    # RECONSTRUCTION that rewrites or synthesises values (methodology synthesis, model fallback,
    # grouped centres, etc.). The deterministic cleaning guards (phase, sponsor-furniture strip,
    # diagnosis sanity) still run — they remove capture artifacts, they do not rewrite real content.
    if verbatim is None:
        verbatim = os.environ.get("CSR_SYNOPSIS_VERBATIM", "1").strip().lower() in (
            "1", "true", "yes", "on")
    _table2_llm = _synopsis_table2_llm_enabled() and use_llm
    _enrich_ok = (not verbatim) or _table2_llm
    syn = CSRSynopsis(source_document=getattr(result, "filename", "") or "")
    try:
        syn.amendment = detect_amendment(result)        # STEP 6: record amendment identity
    except Exception:
        syn.amendment = {}
    # Primary source: the protocol's own SYNOPSIS table (ICH §2). Cover/front matter only
    # back-fills cells the synopsis table does not repeat (title, sponsor, phase).
    syn_text = _synopsis_region_text(result)
    syn.verbatim_region = syn_text or ""   # raw protocol synopsis for the verbatim §2 table
    prov = synopsis_amendment_provenance(result)
    if prov.get("amendment_number"):
        syn.synopsis_amendment_label = prov.get("label") or f"Protocol Amendment {prov['amendment_number']}"
        syn.amendment = {
            **(syn.amendment or {}),
            "is_amendment": True,
            "number": prov.get("amendment_number", ""),
            "date": prov.get("amendment_date", ""),
            "version": prov.get("amendment_number", ""),
            "label": syn.synopsis_amendment_label,
        }
    t1, t2, _ = split_protocol_synopsis_tables(syn.verbatim_region)
    syn.verbatim_table1_region = t1
    syn.verbatim_table2_region = t2
    found = _parse_segments(syn_text) if syn_text else {}
    # Bind `text` UNCONDITIONALLY: it is read later (phase re-derivation ~L1808). When the synopsis
    # table parses fully, the `else` branch runs and left `text` unbound -> UnboundLocalError.
    text = _front_text(result, pages=80)
    if not found or sum(1 for v in found.values() if (v or "").strip()) < 4:
        for k, v in (_parse_segments(text) if text else {}).items():
            if v and not (found.get(k) or "").strip():
                found[k] = v
    else:
        cover = _parse_segments(_front_text(result, pages=12) or "")
        for k in ("title", "sponsor", "phase", "active_ingredient", "finished_product"):
            if cover.get(k) and not (found.get(k) or "").strip():
                found[k] = cover[k]

    for key in SYNOPSIS_FIELDS:
        val = found.get(key, "")
        if key == "phase" and val:
            val = _clean_phase(val)
        if key in AUTO_FIELDS and val and not _reject(key, val):
            cv = CSRValue(val, SRC_PROTOCOL, "from protocol synopsis table")
        else:
            cv = CSRValue("", SRC_TODO, EXTERNAL_HINTS.get(key, "Not stated in the protocol"))
        syn.fields[key] = cv
        syn.extracted[key] = CSRValue(cv.value, cv.source, cv.note)

    if title_page is not None:
        # trust only the Title Page's model-read / user-typed values (its regex-metadata guesses
        # for title/sponsor can be a page header or a filename); phase is a safe token from any.
        for syn_key, tp_key in _TITLE_FILL.items():
            if syn.get(syn_key).filled:
                continue
            tv = title_page.get(tp_key)
            src_ok = tv.source in (SRC_PROTOCOL, SRC_MANUAL) or \
                (syn_key == "phase" and tv.source == SRC_METADATA)
            if not tv.value.strip() or not src_ok:
                continue
            val = _clean_phase(tv.value) if syn_key == "phase" else " ".join(tv.value.split())
            cv = CSRValue(val, SRC_PROTOCOL, "from Title Page (§1)")
            syn.fields[syn_key] = cv
            syn.extracted[syn_key] = CSRValue(cv.value, cv.source, cv.note)

    # Model fallback: only when the deterministic + cross-fill path left the synopsis sparse
    # (an unfamiliar layout). Fills just the still-empty AUTO cells, each flagged for review.
    # Excludes the cells the Protocol+SAP enrichment below owns, so its richer values aren't
    # downgraded (e.g. its "764 planned (724 evaluable)" N, or its synthesised methodology).
    _ENRICH_OWNED = {"methodology", "n_planned", "statistical_methods", "test_product",
                     "duration_treatment", "objective_primary", "objective_secondary",
                     "active_ingredient", "study_centres"}
    missing = [k for k in AUTO_FIELDS if not syn.get(k).filled and k not in _ENRICH_OWNED]
    if use_llm and _enrich_ok and len(missing) >= _SYN_LLM_MIN_MISSING:
        data = _ask_model_synopsis(result, missing)
        if data:
            for key in missing:
                raw = data.get(key)
                if not isinstance(raw, str):
                    continue
                val = " ".join(raw.split())
                if not val or val.lower() in ("null", "none", "n/a", "not stated",
                                              "not applicable", "not specified"):
                    continue
                if key == "phase":
                    val = _clean_phase(val)
                cv = CSRValue(val, SRC_PROTOCOL, _AI_NOTE)
                syn.fields[key] = cv
                syn.extracted[key] = CSRValue(cv.value, cv.source, cv.note)

    # VERBATIM: snapshot the values the protocol synopsis stated EXACTLY (label-scan + Title-Page),
    # then let the semantic/enrichment passes run for COMPLETENESS (they fill the cells the scan
    # missed — active ingredient, planned N, diagnosis, test product, duration), and finally RESTORE
    # the snapshot so a captured cell keeps the protocol's own words instead of a synthesised rewrite.
    _verb_snap: dict[str, CSRValue] = {}
    if verbatim:
        for _k in SYNOPSIS_FIELDS:
            _c = syn.fields.get(_k)
            if _c and (_c.value or "").strip():
                _verb_snap[_k] = CSRValue(_c.value, _c.source, _c.note)

    # Verbatim Table 1 export uses the protocol region; enrichment may still run for Table 2 cells.
    if _enrich_ok:
        try:
            _semantic_fill(syn, result)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis")
        try:
            enrich_synopsis(syn, result, sap_result=sap_result, use_llm=use_llm)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis")

    if verbatim and _verb_snap:
        for _k, _c in _verb_snap.items():
            if _table2_llm and _k in _TABLE2_LLM_FIELD_KEYS:
                continue
            syn.fields[_k] = _c
            syn.extracted[_k] = CSRValue(_c.value, _c.source, _c.note)
    try:
        apply_sponsor_resolution(syn, result)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis")

    if title_page is not None and _enrich_ok:
        try:
            _backfill_diagnosis_inclusion(syn, title_page)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis")
    try:
        _fix_duration_treatment(syn)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis")
    if _enrich_ok:
        try:
            _fill_eval_from_endpoints_section(syn, result)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis")

    # CONDUCT/RESULTS GATING (spec STEP 5/7.4): n_analysed and publication are knowable only once the
    # study has run -- never populate them from Protocol text; revert a protocol/metadata value to the
    # manual placeholder. A user-typed (SRC_MANUAL) value is preserved.
    for _k in ("n_analysed", "publication"):
        _cv = syn.fields.get(_k)
        if _cv is not None and _cv.filled and _cv.source not in (SRC_MANUAL,):
            _ph = CSRValue("", SRC_TODO, EXTERNAL_HINTS.get(_k, "results/conduct — enter from TLF/trial records"))
            syn.fields[_k] = _ph
            syn.extracted[_k] = CSRValue(_ph.value, _ph.source, _ph.note)
    # study period: the ACTUAL dates come from the trial records, but a PLANNED start/end/duration
    # stated in the protocol IS reported, explicitly labelled "(planned)" (rulebook §1 study dates).
    for _k in ("study_period_from", "study_period_to"):
        _cv = syn.fields.get(_k)
        if _cv is not None and _cv.filled and _cv.source not in (SRC_MANUAL,):
            _note = (_cv.note or "").strip()
            if "planned" not in _note.lower():
                _note = (_note + " · planned (verify vs trial records)").strip(" ·")
            syn.fields[_k] = CSRValue(_cv.value, _cv.source, _note)
            syn.extracted[_k] = CSRValue(_cv.value, _cv.source, _note)
    # planned-N sanity: a section number / cross-reference is not a patient count — blank it rather
    # than show junk (better a placeholder than a confidently-wrong value).
    _pn = syn.fields.get("n_planned")
    if _pn is not None and _pn.filled and _pn.source not in (SRC_MANUAL,) and _bad_planned_n(_pn.value):
        syn.fields["n_planned"] = CSRValue("", SRC_TODO, "planned sample size not clearly stated")
        syn.extracted["n_planned"] = CSRValue("", SRC_TODO, "planned sample size not clearly stated")

    # sponsor trim: the label scan can run the sponsor cell into the NEXT label+value
    # ("Pharvaris Netherlands B.V. (Leiden, The Netherlands) Name of Investigational Product: ...").
    # Cut the value at the first following field label so the sponsor cell holds only the sponsor.
    _cv = syn.fields.get("sponsor")
    if _cv is not None and _cv.filled and _cv.source not in (SRC_MANUAL,):
        _v = re.split(r"(?i)\bName\s+of\s+(?:Investigational\s+Product|Active\s+Ingredient|Test|"
                      r"Finished\s+Product)\b|\bPhase\s*:|\bProtocol\s+Number\b|\bIndication\b|"
                      r"\bTitle\s+of\s+Study\b", (_cv.value or ""))[0].strip(" :;,.")
        if _v and _v != (_cv.value or "").strip():
            syn.fields["sponsor"] = CSRValue(_v, _cv.source, _cv.note)
            syn.extracted["sponsor"] = CSRValue(_v, _cv.source, _cv.note)

    # phase guard: the capture can grab the NEXT label ("Country:") when the phase value sits in a
    # separate table column. If the phase value is empty or label-like, re-derive it from the front
    # text ("Phase: 3" / "Phase 3").
    _cv = syn.fields.get("phase")
    _pv = (_cv.value or "").strip() if _cv is not None else ""
    _bad_phase = (not _pv or ":" in _pv
                  or bool(re.match(r"(?i)^(country|phase|indication|sponsor|objective)\b", _pv))
                  or not re.search(r"(?i)\d|\bI{1,3}V?\b|\bIV\b", _pv))
    if _bad_phase and _cv is not None and _cv.source not in (SRC_MANUAL,):
        _ph = ""
        # (a) title-page phase cell, if the title page carries one
        try:
            _tp = getattr(title_page, "phase", None) or getattr(title_page, "clinical_phase", None)
            _tpv = (_tp.value if hasattr(_tp, "value") else _tp) or ""
            _mm = re.search(r"(?i)((?:[1-4]|I{1,3}V?|IV)[ab]?)", str(_tpv))
            if _mm:
                _ph = _clean_phase("Phase " + _mm.group(1))
        except Exception:
            _ph = ""
        # (b) protocol text: "Clinical Phase 3", "a phase 3", "Phase of development: 3"
        if not _ph:
            _m = re.search(r"(?i)\b(?:clinical\s+phase|phase\s*(?:of\s+development)?|a\s+phase)\s*"
                           r"[:\-]?\s*((?:[1-4]|I{1,3}V?|IV)[ab]?)\b", text or "")
            if _m:
                _ph = _clean_phase("Phase " + _m.group(1))
        # (c) never leave the stray "Country:" / label bleed as the phase value
        if _ph:
            syn.fields["phase"] = CSRValue(_ph, SRC_PROTOCOL, "re-derived from protocol")
            syn.extracted["phase"] = CSRValue(_ph, SRC_PROTOCOL, "re-derived from protocol")
        else:
            syn.fields["phase"] = CSRValue("Not available", SRC_TODO,
                                           "development phase not clearly stated in the protocol")
            syn.extracted["phase"] = CSRValue("Not available", SRC_TODO,
                                              "development phase not clearly stated in the protocol")

    # ------------------------------------------------------------------ sponsor furniture strip
    # The sponsor running-header/footer ("<Sponsor> B.V.", "<drug> <Sponsor> B.V.") gets captured
    # mid-value in long cells (Methodology / Criteria for evaluation). Remove it from every NON-sponsor
    # field. Dynamic: built from the detected sponsor + active ingredient, never a hard-coded name.
    _spon_cell = syn.fields.get("sponsor")
    _spon_v = (_spon_cell.value or "").strip() if _spon_cell else ""
    _drug_cell = syn.fields.get("active_ingredient")
    _drug_v = (_drug_cell.value or "").strip() if _drug_cell else ""
    _furn = []
    if _spon_v:
        _bare = re.sub(r"\s*\([^)]*\)\s*$", "", _spon_v).strip()          # drop "(Leiden, …)" tail
        _furn = [_spon_v]
        if _bare and _bare != _spon_v:
            _furn.append(_bare)
        if _drug_v:
            _furn.append(f"{_drug_v} {_bare or _spon_v}")
        _furn = sorted(set(_furn), key=len, reverse=True)                  # longest first
    # running header/footer furniture that the label-scan can capture mid-value (verbatim mode)
    _furn_res = [
        re.compile(r"\s*Protocol\s+Amendment\s+[\d.]+\s*:?\s*[\w\-]+"
                   r"(?:\s+\d{1,2}\s+[A-Za-z]+\s+\d{4})?\s*", re.I),
        re.compile(r"\s*Protocol\s+(?:Number|No\.?)\s*:?\s*[\w\-/]+\s*", re.I),
        re.compile(r"\s*Page\s+\d+\s+of\s+\d+\s*", re.I),
        re.compile(r"\s*\bCONFIDENTIAL\b\s*", re.I),
    ]
    if _furn or _furn_res:
        for _k, _cell in list(syn.fields.items()):
            if _k == "sponsor" or _cell is None or not (_cell.value or "").strip():
                continue
            _v = _cell.value
            for _fs in _furn:
                _v = re.sub(r"\s*" + re.escape(_fs) + r"\s*", " ", _v, flags=re.I)
            for _rx in _furn_res:
                _v = _rx.sub(" ", _v)
            _v = re.sub(r"[ \t]{2,}", " ", _v).strip()
            if _v != _cell.value:
                syn.fields[_k] = CSRValue(_v, _cell.source, _cell.note)
                syn.extracted[_k] = syn.fields[_k]

    # ------------------------------------------------------------- diagnosis/inclusion sanity + redrive
    # The label scan can grab a deviation/demographics TABLE ("4 (5·9) 5 (7·6) 9 (6·7)") for this cell.
    # If the value has no real diagnosis words, re-derive the "main criteria for inclusion" sentence from
    # the protocol text, else blank it (better empty + a pointer than confidently-wrong numbers).
    # Verbatim §2: keep synopsis-table text only — no body-chapter redrive.
    _dc = syn.fields.get("diagnosis_inclusion")
    if not verbatim and _dc is not None and _dc.source not in (SRC_MANUAL,):
        _dv = (_dc.value or "").strip()
        _words = len(re.findall(r"[A-Za-z]{3,}", _dv))
        # fire when EMPTY (verbatim scan missed it) OR when the value is table-number garbage
        _bad_diag = (not _dv or _words < 3 or bool(re.match(r"^[\d\s().,%·\-/]+$", _dv))
                     or not re.search(r"(?i)diagnos|participant|patient|subject|aged?|history|"
                                      r"criteria|angioedema|disease|confirmed|eligible", _dv))
        if _bad_diag:
            _new = ""
            try:
                import fitz
                _d = fitz.open(stream=result.pdf_bytes, filetype="pdf")
                _t = "\n".join((_d[i].get_text("text") or "") for i in range(min(60, _d.page_count)))
                _d.close()
                _t = re.sub(r"[ \t]+", " ", _t)
                _m = re.search(r"(?is)main\s+criteria\s+for\s+inclusion\s*:?\s*(.{40,600}?)"
                               r"(?=\s*(?:Test\s+product|Duration\s+of\s+treatment|Criteria\s+for\s+"
                               r"evaluation|Number\s+of\s+(?:patients|subjects)|Statistical\s+methods)\b)",
                               _t)
                if _m:
                    _new = re.sub(r"\s+", " ", _m.group(1)).strip()
            except Exception:
                _new = ""
            if _new and len(re.findall(r"[A-Za-z]{3,}", _new)) >= 5 and not re.match(r"^[\d\s().,%·\-/]+$", _new):
                syn.fields["diagnosis_inclusion"] = CSRValue(
                    _new, SRC_PROTOCOL, "re-derived from protocol main inclusion criteria")
            else:
                syn.fields["diagnosis_inclusion"] = CSRValue(
                    "", SRC_TODO, "main inclusion criteria not cleanly extracted — see Section 9.3.1")
            syn.extracted["diagnosis_inclusion"] = syn.fields["diagnosis_inclusion"]

    # study-centres trim: the label scan captures the centre-COUNT statement ("Total 05 sites in
    # India.") but can run on into following compliance/assessment prose. Keep only the leading
    # sentences that are actually about the centres/sites/countries.
    _cv = syn.fields.get("study_centres")
    if _cv is not None and _cv.filled and _cv.source not in (SRC_MANUAL,):
        _sents = re.split(r"(?<=[.])\s+", (_cv.value or "").strip())
        _keep = []
        for _s in _sents:
            if re.search(r"\b(site|centre|center|countr|hospital|institution|india|"
                         r"europe|america|asia|africa|germany|usa|uk)\b", _s, re.I) and not re.search(
                    r"complianc|non-?complianc|assess|investigation\s+plan|ongoing\s+basis|"
                    r"in\s+case\s+of|monitor|audit|deviation", _s, re.I):
                _keep.append(_s.strip())
            else:
                break
        _trim = " ".join(_keep).strip()
        if _trim and _trim != (_cv.value or "").strip():
            syn.fields["study_centres"] = CSRValue(_trim, _cv.source, _cv.note)
            syn.extracted["study_centres"] = CSRValue(_trim, _cv.source, _cv.note)

    # study-centres placeholder strip: when the protocol does not enumerate individual sites (large
    # global trials keep the site list in a separate document), the LLM appends a "[to be entered]"
    # clause. Per the "list what is present, never a placeholder punt" rule, drop that clause and
    # keep the real centre statement; note the deferral plainly instead of leaving "[to be entered]".
    _cv = syn.fields.get("study_centres")
    if _cv is not None and _cv.filled and _cv.source not in (SRC_MANUAL,):
        _v = (_cv.value or "").strip()
        # remove any trailing/standalone clause that carries a bracketed "[to be entered]" placeholder
        _v2 = re.sub(r"[;,.]?\s*[^;,.]*\[?\s*to be entered\s*\]?[^;,.]*", "", _v, flags=re.I).strip()
        _v2 = re.sub(r"\s{2,}", " ", _v2).strip(" ;,.")
        if _v2 and _v2 != _v:
            if not re.search(r"separate\s+document|separately", _v2, re.I):
                _v2 = _v2.rstrip(". ") + "; individual site list provided as a separate document."
            syn.fields["study_centres"] = CSRValue(_v2, _cv.source, _cv.note)
            syn.extracted["study_centres"] = CSRValue(_v2, _cv.source, _cv.note)

    # Full site roster belongs in §9.1.2 — verbatim §2 keeps only what the synopsis table states.
    if not verbatim:
        try:
            import csr_assembly as _ca

            _full = _ca.study_centres_text_for_synopsis(result)
            if _full:
                _cv = CSRValue(
                    _full,
                    SRC_PROTOCOL,
                    "full site roster table (verify site names and enrolment counts)",
                )
                syn.fields["study_centres"] = _cv
                syn.extracted["study_centres"] = CSRValue(_cv.value, _cv.source, _cv.note)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_synopsis")
    try:
        _reconcile_synopsis_table_fields(syn, result)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_synopsis")
    return syn


def apply_synopsis_manual(syn: CSRSynopsis, overrides: dict[str, str]) -> CSRSynopsis:
    """Overlay values the writer typed in. A manual entry always wins; clearing a box reverts
    the field to whatever the protocol gave (or its TODO placeholder)."""
    for key in SYNOPSIS_FIELDS:
        if key not in overrides:
            continue
        typed = (overrides.get(key) or "").strip()
        original = syn.extracted.get(key)
        if typed:
            syn.fields[key] = CSRValue(typed, SRC_MANUAL)
        elif original is not None:
            syn.fields[key] = CSRValue(original.value, original.source, original.note)
        else:
            syn.fields[key] = CSRValue("", SRC_TODO, EXTERNAL_HINTS.get(key, ""))
    return syn


def _canonical_table2_override_key(key: str) -> str:
    k = re.sub(r"[^a-z0-9]+", "_", (key or "").lower()).strip("_")
    aliases = {
        "efficacy_results": "efficacy",
        "safety_results": "safety",
        "date_of_the_report": "report_date",
        "report_date": "report_date",
        "results": "results_line",
    }
    return aliases.get(k, k)


def normalize_synopsis_overrides(raw: dict | None) -> dict[str, dict[str, str]]:
    """``{fields: {synopsis field key: text}, table2: {efficacy|safety|conclusion|...}}``."""
    if not raw:
        return {"fields": {}, "table2": {}}
    if "fields" in raw or "table2" in raw:
        fields = {str(k): str(v) for k, v in (raw.get("fields") or {}).items() if (v or "").strip()}
        table2 = {
            _canonical_table2_override_key(str(k)): str(v).strip()
            for k, v in (raw.get("table2") or {}).items()
            if (v or "").strip()
        }
        return {"fields": fields, "table2": table2}
    fields: dict[str, str] = {}
    table2: dict[str, str] = {}
    for key, val in raw.items():
        s = (val or "").strip() if isinstance(val, str) else ""
        if not s:
            continue
        if key in SYNOPSIS_FIELDS:
            fields[key] = s
            continue
        key_s = str(key)
        if key_s.startswith("table2_"):
            key_s = key_s[7:]
        t2 = _canonical_table2_override_key(key_s)
        if t2 in TABLE2_BUILD_OVERRIDE_KEYS or str(key).startswith("table2_"):
            table2[t2] = s
    return {"fields": fields, "table2": table2}


def synopsis_override_search_paths() -> list:
    import os
    from pathlib import Path

    paths: list[Path] = []
    env = (os.environ.get("CSR_SYNOPSIS_OVERRIDES") or "").strip()
    if env:
        paths.append(Path(env))
    root = Path(__file__).resolve().parent
    paths.append(root.parent / "phase38_1" / "csr_synopsis_overrides.json")
    paths.append(root / "csr_synopsis_overrides.json")
    return paths


def load_synopsis_overrides() -> dict[str, dict[str, str]]:
    """Load pre-build writer input from ``CSR_SYNOPSIS_OVERRIDES`` or ``csr_synopsis_overrides.json``."""
    import json

    for path in synopsis_override_search_paths():
        try:
            if not path.is_file():
                continue
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            norm = normalize_synopsis_overrides(data)
            if norm["fields"] or norm["table2"]:
                return norm
        except Exception:
            continue
    return {"fields": {}, "table2": {}}


def apply_synopsis_overrides(syn: CSRSynopsis, raw: dict | None) -> CSRSynopsis:
    """Apply JSON / UI overrides before Word export (manual ICH fields + Table 2 placeholders)."""
    norm = normalize_synopsis_overrides(raw or {})
    if norm["fields"]:
        syn = apply_synopsis_manual(syn, norm["fields"])
    if norm["table2"]:
        bo = dict(syn.build_overrides or {})
        bo.update(norm["table2"])
        syn.build_overrides = bo
    return syn


# ----------------------------------------------------------------- rendering
def _cell_value(syn: CSRSynopsis, parts) -> str:
    """The rendered value for one ICH row (may combine sub-fields, e.g. Primary/Secondary)."""
    pieces = []
    multi = len(parts) > 1
    for key, sub in parts:
        v = syn.get(key).value.strip()
        if not v and not multi:
            return ""
        if sub:
            pieces.append((sub, v))
        else:
            pieces.append(("", v))
    return pieces  # list of (sublabel, value)


def synopsis_markdown(syn: CSRSynopsis) -> str:
    """The synopsis as a Markdown two-column table (for the on-screen preview). A cell filled
    by the model fallback carries a † so the writer reviews it once."""
    rows = ["| Field | Detail |", "| --- | --- |"]
    ai_any = False
    for label, parts in SYNOPSIS_ROWS:
        seg = []
        for key, sub in parts:
            v = syn.get(key).value.strip()
            n = syn.get(key).note or ""
            mark = " †" if (v and (n == _AI_NOTE or n.startswith("†"))) else ""
            if mark:
                ai_any = True
            shown = (v + mark) if v else "_[to be entered]_"
            seg.append(f"**{sub}** {shown}" if sub else shown)
        detail = "<br>".join(seg).replace("\n", "<br>")
        rows.append(f"| {label} | {detail} |")
    if ai_any:
        rows.append("")
        rows.append("† Model-assisted or summarized — see cell provenance; verify against final amendment / SAP.")
    return "\n".join(rows)


def _esc_html(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace("\n", "<br>"))


def synopsis_html_preview(syn: CSRSynopsis) -> str:
    """The synopsis as a fixed-layout HTML table for the on-screen preview. Cells WRAP (a long
    study title is shown in full, not truncated/cut off by a wide markdown table that scrolls)."""
    lab = ("width:27%;border:1px solid #d0d3da;padding:6px 9px;vertical-align:top;"
           "font-weight:600;background:#f4f6fb;word-break:break-word;")
    val = ("border:1px solid #d0d3da;padding:6px 9px;vertical-align:top;"
           "word-break:break-word;white-space:normal;overflow-wrap:anywhere;")
    body, ai_any = "", False
    for label, parts in SYNOPSIS_ROWS:
        segs = []
        for key, sub in parts:
            v = syn.get(key).value.strip()
            mark = ""
            n = syn.get(key).note or ""
            if v and (n == _AI_NOTE or n.startswith("†")):
                mark = " <sup>&#8224;</sup>"
                ai_any = True
            shown = (_esc_html(v) + mark) if v else \
                "<span style='color:#9aa0ac;'>[to be entered]</span>"
            segs.append((f"<b>{_esc_html(sub)}</b> " + shown) if sub else shown)
        body += (f"<tr><td style='{lab}'>{_esc_html(label)}</td>"
                 f"<td style='{val}'>{'<br>'.join(segs)}</td></tr>")
    foot = ("<div style='font-size:12px;color:#6b7280;margin-top:6px;'>&#8224; AI-extracted "
            "from the protocol (unfamiliar layout) — verify before finalizing.</div>"
            if ai_any else "")
    return (f"<table style='width:100%;border-collapse:collapse;table-layout:fixed;"
            f"font-size:13px;line-height:1.4;'><tbody>{body}</tbody></table>{foot}")
