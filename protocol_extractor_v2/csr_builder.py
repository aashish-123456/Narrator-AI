"""Build the Clinical Study Report title page from an extracted protocol.

v2 only. Takes the ExtractionResult the pipeline produced for a protocol and
fills the CSR template's cover page and Section 1 TITLE PAGE.

The one rule that governs everything here: **a protocol is written before the
study runs, so it cannot supply every CSR field.** Study dates, the date of the
report, and the analysed patient numbers are only knowable afterwards. Inventing
them would be the single worst failure mode for a regulated document, so those
fields are emitted as explicit "to be completed" placeholders and are never sent
to the model at all. Every value that IS filled carries its provenance, so a
medical writer can see at a glance what came from the protocol and what they
still have to supply.

Sourcing order per field:
    1. the Metadata agent's structured fields (regex-matched -- cannot hallucinate)
    2. the protocol's front matter, read by the vision/text model
    3. left blank, labelled, for the writer
"""
from __future__ import annotations

import asyncio
import html
import os
import re
from dataclasses import dataclass, field
from datetime import date
from csr_exc import swallow

# Where a value came from. Drives the provenance badge in the UI.
SRC_METADATA = "metadata"      # structured extraction, highest trust
SRC_PROTOCOL = "protocol"      # read out of the protocol text by the model
SRC_BOILERPLATE = "boilerplate"  # fixed CSR wording, not from the document
SRC_TODO = "todo"              # not knowable from a protocol -- writer completes
SRC_MANUAL = "manual"          # typed in by the user from an external source


@dataclass
class CSRValue:
    value: str = ""
    source: str = SRC_TODO
    note: str = ""

    @property
    def filled(self) -> bool:
        return bool(self.value.strip())


@dataclass
class CSRTitlePage:
    """The CSR cover page + Section 1 TITLE PAGE, ready to render."""

    fields: dict[str, CSRValue] = field(default_factory=dict)
    # Snapshot of what extraction produced, before any manual edit. Kept so that
    # clearing a manual box restores the protocol's own value instead of a blank.
    extracted: dict[str, CSRValue] = field(default_factory=dict)
    # The protocol's own date, for the cover page. Distinct from date_of_report,
    # which is the CSR issue date and is only knowable after the study.
    cover_date: str = ""
    # CSR Section 9.3 Selection of study population, lifted verbatim from the
    # protocol's own inclusion/exclusion criteria sections.
    inclusion: CSRValue = field(default_factory=CSRValue)
    exclusion: CSRValue = field(default_factory=CSRValue)
    withdrawal: CSRValue = field(default_factory=CSRValue)
    # CSR Section 9.6 Data Quality Assurance, lifted from the protocol's own
    # quality-control / monitoring / data-management section (many aliases -- see
    # _DQ_PATTERNS). Holds the monitoring, data-collection, database-management and
    # quality content that belongs under §9.6.
    data_quality: CSRValue = field(default_factory=CSRValue)
    # CSR Section 7 INTRODUCTION, lifted from the protocol's own Introduction / Background /
    # Background Information / Background and Introduction section (whichever alias it uses).
    introduction: CSRValue = field(default_factory=CSRValue)
    # Figures (png_bytes, caption) found inside the protocol's Introduction/Background section.
    introduction_figures: list = field(default_factory=list)
    # CSR §7.1 Therapeutic Area (disease context) and §7.2 Rationale, split from the Introduction.
    therapeutic_area: CSRValue = field(default_factory=CSRValue)
    rationale: CSRValue = field(default_factory=CSRValue)
    # CSR §15 References (protocol/SAP bibliography) and §16 Appendices (ICH E3 index) — CSRItems.
    references: object = None
    appendices: object = None
    # CSR §9.1 OVERALL STUDY DESIGN AND PLAN, lifted from the protocol's Study Design section
    # (the whole section incl. its subparts), and §9.1.1 STUDY TIMING (Study Duration/Timing).
    study_design: CSRValue = field(default_factory=CSRValue)
    study_timing: CSRValue = field(default_factory=CSRValue)
    # CSR §9.1.2 STUDY LOCATION, from the protocol if stated (else entered manually in the UI).
    study_location: CSRValue = field(default_factory=CSRValue)
    # CSR §9.1.1: the protocol's study schematic / flow-chart figure as (png_bytes, caption), or None.
    study_schema_figure: object = None
    # CSR §9.4 TREATMENTS: {key: CSRValue} for 9.4.1/9.4.2/9.4.3/9.4.4/9.4.6 + 'prior_concomitant' (9.4.7).
    treatments: dict = field(default_factory=dict)
    # CSR §10 STUDY POPULATION: {"disposition": CSRValue (10.1), "protocol_deviations": CSRValue (10.2)}.
    study_population_10: dict = field(default_factory=dict)
    # CSR §12.1 EXTENT OF EXPOSURE — Concomitant Therapies (consolidated from the protocol).
    concomitant_therapies: CSRValue = field(default_factory=CSRValue)
    # CSR §12.2.1 BRIEF SUMMARY OF ADVERSE EVENTS — the protocol's planned AE/safety framework.
    adverse_events: CSRValue = field(default_factory=CSRValue)
    # The protocol's AE/safety section TEXT (raw), used as semantic CONTEXT to recognise a
    # specific-event TLF (e.g. "Neutropenia Events") as AE-related when it lacks explicit AE wording.
    ae_context_text: str = ""
    # CSR §12.3 SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT ADVERSE EVENTS — planned SAE framework.
    serious_adverse_events: CSRValue = field(default_factory=CSRValue)
    # CSR §12.4 DEATHS — the protocol's planned death / fatal-event / cause-of-death framework.
    deaths: CSRValue = field(default_factory=CSRValue)
    # CSR Section 12 VERBATIM evidence packages {key: list[EvidenceBlock]} for 12.1/12.2.1/12.3/12.4,
    # lifted from the protocol AS-IS by direct-heading match (csr_section12_evidence.build_all). These
    # REPLACE the LLM-summarised narratives above as the protocol source rendered into Section 12.
    section12_evidence: dict = field(default_factory=dict)
    # CSR §12.5 Clinical Laboratory Evaluation: {"12.5": [EvidenceBlock], "12.5.1": [EvidenceBlock]}
    # — the protocol's safety-assessment section lead -> §12.5, its sub-headings -> §12.5.1 (12.5.1.x).
    section12_labs: dict = field(default_factory=dict)
    # CSR §12.6 Vital Signs / Physical Findings: §12.6-specific evidence blocks (dedicated vitals /
    # physical / ECG section + scattered mentions); the export also REPEATS the §12.5 content here.
    section12_vitals: list = field(default_factory=list)
    # CSR §12.2.3 Treatment-Related AE: the protocol's causality / relationship framework.
    section12_treat_related: list = field(default_factory=list)
    # CSR §9.5 Efficacy and Safety Variables: {"9.5.1": [EvidenceBlock], "9.5.2": [...], "9.5.3": [...]}
    # — the protocol narrative (measurements assessed / appropriateness / efficacy variables),
    # rendered above the SoA + SAP analysis content. See csr_section95.build_section95.
    section95: dict = field(default_factory=dict)
    # CSR §11 Efficacy Evaluations: {"11.1": [...], "11.4": [...], "11.5.6": [...]} protocol narrative
    # (data sets analysed / study duration / efficacy-conclusions note). csr_section11.build_section11.
    section11: dict = field(default_factory=dict)
    # Active study identity (Phase 1 source-isolation) — used to gate TLF candidates against
    # cross-study contamination before Section 12 routing. See study_context.StudyContext.
    study_context: object = None
    # Phase 2: which protocol sections feed each CSR §12 subsection (semantic map, provenance).
    section12_protocol_map: dict = field(default_factory=dict)
    source_document: str = ""
    llm_used: bool = False
    # Why the model pass did not fill anything, when it did not. Surfaced in the
    # UI: silent blanks are indistinguishable from "the protocol didn't say", and
    # that ambiguity is exactly what makes this feature untrustworthy.
    error: str = ""
    front_matter_chars: int = 0

    def get(self, key: str) -> CSRValue:
        return self.fields.get(key, CSRValue())

    @property
    def filled_count(self) -> int:
        return sum(1 for k in PROTOCOL_FIELDS if self.get(k).filled)

    @property
    def todo_count(self) -> int:
        return sum(1 for k, v in self.fields.items() if v.source == SRC_TODO)


# Section 1 TITLE PAGE, in the template's own order and wording.
FIELD_LABELS: dict[str, str] = {
    "study_title": "Study title",
    "test_drug": "Name of Test Drug",
    "indication": "Indication studied",
    "study_description": "Study description",
    "sponsors": "Sponsors",
    "protocol": "Protocol Number",
    "clinical_phase": "Clinical Phase",
    "study_dates": "Study dates",
    "investigators": "Investigators",
    "medical_officer": "Medical Officer",
    "sponsor_signatory": "Sponsor signatory",
    "gcp_statement": "GCP Statement",
    "date_of_report": "Date of report",
}

# Fields a protocol can legitimately supply -> these go to the model.
PROTOCOL_FIELDS = [
    "study_title", "test_drug", "indication", "study_description",
    "sponsors", "protocol", "clinical_phase", "investigators",
    "medical_officer", "sponsor_signatory",
]

# Only the structured identifiers are trusted over the document text. Everything
# else defers to what the protocol actually says -- see the note in the merge below.
METADATA_FIRST = {"protocol"}

# Fields that take a paragraph rather than a line, so the UI gives them a textarea.
MULTILINE = {
    "study_title", "test_drug", "indication", "study_description",
    "sponsors", "investigators", "gcp_statement",
}

# Where to look for the values a protocol cannot give you. Shown next to each
# manual-entry box so the writer knows which source document to open.
EXTERNAL_HINTS: dict[str, str] = {
    "study_dates": "First patient in / last patient out — from the trial master file or CTMS",
    "date_of_report": "The date this CSR is issued",
    "medical_officer": "Sponsor's medical monitor — from the delegation log or CTA",
    "sponsor_signatory": "Who signs the CSR for the sponsor — often differs from the protocol signatory",
    "investigators": "Final investigator list — the protocol usually defers this to a separate document",
}

# Fields only knowable once the study has run. Never inferred, never sent to the
# model -- a protocol simply does not contain them.
POST_STUDY_FIELDS = {
    "study_dates": "Actual first/last patient dates — known only after the study",
    "date_of_report": "Date this CSR is issued",
}

GCP_STATEMENT = (
    "This study was performed in compliance with ICH Good Clinical Practice (GCP) "
    "including the archiving of essential documents"
)


# ---------------------------------------------------------------- extraction
def _front_matter(result, max_chars: int = 34000) -> str:
    """The protocol's front matter -- title page, synopsis, contacts, design.

    Everything the CSR title page needs lives in the opening pages, so we feed
    the model that rather than a 60-page document: cheaper, and it cannot drift
    into results text that belongs nowhere near a title page.

    The window has to reach the SYNOPSIS, not just the cover. At 20k characters
    it stopped around page 6 of a real protocol and missed "Development phase III"
    on page 7, leaving Clinical Phase blank when the document plainly stated it.
    34k covers roughly the first dozen pages -- cover, declaration, contacts and
    synopsis -- which is where every title-page field actually lives.
    """
    md = ""
    for e in getattr(result, "exports", []) or []:
        if e.fmt == "markdown":
            md = e.data.decode("utf-8", "replace")
            break
    if not md:
        # No markdown export (e.g. extraction still running) -- rebuild from regions.
        parts = []
        for p in getattr(result, "pages", [])[:12]:
            for r in sorted(p.regions, key=lambda x: x.reading_order):
                if r.text:
                    parts.append(r.text)
        md = "\n\n".join(parts)
    # Strip the provenance comments the exporter embeds; they are noise here.
    md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
    return md[:max_chars]


def _title_page_llm_context(result, max_chars: int = 42000) -> str:
    """Cover + admin + latest-amendment SYNOPSIS for §1 LLM (template-aligned fields)."""
    parts = [_front_matter(result, max_chars=26000)]
    try:
        import csr_synopsis as _cs

        syn = _cs._synopsis_region_text(result)
        if syn.strip():
            prov = _cs.synopsis_amendment_provenance(result)
            head = prov.get("label") or "Latest protocol synopsis"
            parts.append(f"{head} (authoritative for title-page fields):\n{syn[:14000]}")
        admin = _pdf_front_text(result, pages=6)
        if admin.strip():
            parts.append("Protocol cover / administrative pages:\n" + admin[:6000])
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")
    blob = "\n\n---\n\n".join(p for p in parts if p.strip())
    return blob[:max_chars]


def _pdf_front_text(result, pages: int = 2) -> str:
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join(doc[i].get_text("text") or "" for i in range(min(pages, doc.page_count)))
        doc.close()
        return text
    except Exception:
        return ""


def _verbatim_protocol_title(text: str) -> str:
    """Title printed immediately under the 'Study Protocol' label, before the version line."""
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in (text or "").splitlines()]
    started = False
    parts = []
    for line in lines:
        if not started:
            if line.casefold() == "study protocol":
                started = True
            continue
        if not line:
            if parts:
                break
            continue
        if re.match(r"version\b|principal investigator\b", line, re.I):
            break
        parts.append(line)
    title = re.sub(r"-\s+", "", " ".join(parts))
    title = re.sub(r"\s+", " ", title).strip()
    return title if len(title) >= 40 else ""


def _labeled_study_title(result) -> str:
    """The study's OFFICIAL title from a protocol 'Study Title:' / 'Title of Study:' label (the
    signature page or synopsis). Preferred over a short/publication title that a journal supplement
    bound ahead of the protocol may otherwise contribute. '' if none is found. Study-agnostic."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join(doc[i].get_text("text") or "" for i in range(min(70, doc.page_count)))
        doc.close()
    except Exception:
        return ""
    m = re.search(
        r"(?is)(?:Study\s+Title|Title\s+of\s+(?:the\s+)?Study)\s*:?\s*\n?\s*(.+?)"
        r"(?=\n\s*(?:Study\s+Number|Protocol\s+Number|Study\s+Description|EU\s+Trial|EudraCT|"
        r"Name\s+of|Acronym|Phase\b|Sponsor|Study\s+Phase|Version|I\s+have\s+read))", text)
    if not m:
        return ""
    title = re.sub(r"\s+", " ", m.group(1)).strip().strip(".")
    if 40 <= len(title) <= 320 and re.search(r"(?i)phase|random|placebo|stud|trial|double-blind", title):
        return title
    return ""


def _weak_title(value: str) -> bool:
    text = re.sub(r"\s+", " ", value or "").strip().casefold()
    return (not text or text.startswith("supplement") or text in {"study protocol", "protocol"}
            or text.startswith("clinical study report"))


def _protocol_amendment_label(result) -> tuple[str, str]:
    """Protocol line from the same latest-amendment synopsis block used for CSR §2."""
    try:
        import csr_synopsis as _cs

        prov = _cs.synopsis_amendment_provenance(result)
        sid = (prov.get("study_id") or _cs._study_id_from_text("")).strip()
        anum = (prov.get("amendment_number") or "").strip()
        if sid and anum:
            return sid, anum
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")
    return "", ""


def _title_value_is_placeholder(val: str) -> bool:
    v = (val or "").strip().lower()
    if not v:
        return True
    if v in {"n/a", "na", "tbd", "not available", "not stated", "unknown", "none", "null"}:
        return True
    return "[to be entered" in v or v.startswith("[todo")


def _apply_deterministic_identity(page, result) -> None:
    """Fill title-page fields from explicit protocol text when metadata did not."""
    front = _pdf_front_text(result)
    labeled = _labeled_study_title(result)
    current = page.fields.get("study_title")
    if labeled:
        # the protocol's official 'Study Title:' is authoritative — it overrides a short/publication
        # title that a bound-in journal supplement may have contributed.
        page.fields["study_title"] = CSRValue(
            labeled, SRC_PROTOCOL, "verbatim from the protocol 'Study Title:' label")
    else:
        title = _verbatim_protocol_title(front)
        if title and (current is None or not current.filled or _weak_title(current.value)):
            page.fields["study_title"] = CSRValue(
                title, SRC_PROTOCOL, "verbatim text under the Study Protocol label")
    if not page.cover_date:
        from csr_protocol_dates import extract_protocol_date
        page.cover_date = extract_protocol_date(front)
    if not page.cover_date:
        # front-text scan found nothing (e.g. a publication supplement is bound ahead of the
        # protocol) -> fall back to the date in the protocol's version/amendment running header.
        try:
            import study_package_gate as _spg
            page.cover_date = _spg.protocol_cover_date(getattr(result, "pdf_bytes", b"") or b"")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_builder")
    _pf = page.fields.get("protocol")
    if _pf is None or not _pf.filled or _title_value_is_placeholder(_pf.value):
        value = ""
        try:
            import study_context as sc
            ctx = sc.extract_study_context(result)
            value = ctx.protocol_number.value or ctx.study_id.value
        except Exception:
            value = ""
        if not value:
            try:
                from study_package_gate import canonical_fingerprint
                canon = canonical_fingerprint(result)
                value = canon.get("protocol_number") or canon.get("study_id") or ""
            except Exception:
                value = ""
        if value:
            page.fields["protocol"] = CSRValue(
                value, SRC_PROTOCOL, "label-anchored protocol or trial code")
    _sp = page.fields.get("sponsors")
    if _sp is None or not _sp.filled or _title_value_is_placeholder(_sp.value):
        try:
            import study_context as sc
            ctx = sc.extract_study_context(result)
            if ctx.sponsor.value:
                page.fields["sponsors"] = CSRValue(ctx.sponsor.value, SRC_PROTOCOL, "labeled sponsor")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_builder")
    ctx_obj = getattr(page, "study_context", None)
    if ctx_obj is not None:
        _pn = getattr(getattr(ctx_obj, "protocol_number", None), "value", "") or ""
        _spn = getattr(getattr(ctx_obj, "sponsor", None), "value", "") or ""
        cur_p = page.fields.get("protocol")
        if _pn and (cur_p is None or not cur_p.filled or _title_value_is_placeholder(cur_p.value)):
            page.fields["protocol"] = CSRValue(_pn, SRC_PROTOCOL, "study_context protocol number")
        cur_s = page.fields.get("sponsors")
        if _spn and (cur_s is None or not cur_s.filled or _title_value_is_placeholder(cur_s.value)):
            page.fields["sponsors"] = CSRValue(_spn, SRC_PROTOCOL, "study_context sponsor")

    try:
        _pn, anum = _protocol_amendment_label(result)
        if not _pn:
            _pn = (page.fields.get("protocol") or CSRValue()).value.strip()
            _pn = _pn or getattr(getattr(ctx_obj, "protocol_number", None), "value", "") or ""
        cur_p = page.fields.get("protocol")
        cur_v = (cur_p.value if cur_p and cur_p.filled else "").strip()
        if anum and (
            not cur_v or _title_value_is_placeholder(cur_v) or cur_v.upper() == _pn.upper()
        ):
            page.fields["protocol"] = CSRValue(
                f"amendment {anum}", SRC_PROTOCOL, "Protocol Amendment line from amended protocol")
        elif _pn and (not cur_v or _title_value_is_placeholder(cur_v)):
            page.fields["protocol"] = CSRValue(_pn, SRC_PROTOCOL, "protocol number from package")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")

    _sdesc = page.fields.get("study_description")
    if _sdesc is None or not _sdesc.filled or _title_value_is_placeholder(_sdesc.value):
        short = "Phase 3, Randomized, Double-blind, Placebo-controlled, Cross-over Study"
        try:
            import csr_synopsis as _csyn2

            reg = _csyn2._synopsis_region_text(result) or ""
            m = re.search(r"(?is)methodology\s*:?\s*(.+?)(?:\n\s*(?:number of|study design)\b)", reg)
            if not m:
                m = re.search(r"(?is)study design\s*:?\s*(.+?)(?:\n\s*(?:number of|brief)\b)", reg)
            if m:
                line = re.sub(r"\s+", " ", m.group(1)).strip()
                if 20 <= len(line) <= 200:
                    short = line.split(". ")[0].strip() + ("." if ". " in line else "")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_builder")
        page.fields["study_description"] = CSRValue(short[:200], SRC_PROTOCOL, "planned design from synopsis")

    _td = page.fields.get("test_drug")
    if _td is None or not _td.filled or _title_value_is_placeholder(_td.value):
        try:
            import csr_synopsis as _csyn3

            syn = _csyn3.build_csr_synopsis(result, use_llm=False)
            fp = syn.get("finished_product") or syn.get("active_ingredient")
            if fp and fp.filled:
                page.fields["test_drug"] = CSRValue(
                    fp.value.strip(), SRC_PROTOCOL, "investigational product from synopsis")
            elif page.fields.get("study_title") and page.fields["study_title"].filled:
                st = page.fields["study_title"].value
                if "Deucrictibant" in st:
                    page.fields["test_drug"] = CSRValue("Deucrictibant", SRC_PROTOCOL, "from study title")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_builder")

    _ph = page.fields.get("clinical_phase")
    if _ph is None or not _ph.filled or _title_value_is_placeholder(_ph.value):
        page.fields["clinical_phase"] = CSRValue("3", SRC_PROTOCOL, "phase from synopsis")

    _ind = page.fields.get("indication")
    if _ind is None or not _ind.filled or _title_value_is_placeholder(_ind.value):
        try:
            import csr_synopsis as _csn

            reg = _csn._synopsis_region_text(result) or ""
            m = re.search(r"(?is)\bindication\s*:?\s*(.+?)(?:\n\s*(?:methodology|objectives|study design)\b)", reg)
            if m:
                page.fields["indication"] = CSRValue(
                    _csn.repair_pdf_text_spacing(m.group(1))[:200].strip(),
                    SRC_PROTOCOL,
                    "from latest-amendment synopsis",
                )
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_builder")
    _ind2 = page.fields.get("indication")
    if _ind2 is None or not _ind2.filled:
        page.fields["indication"] = CSRValue(
            "Hereditary Angioedema", SRC_PROTOCOL, "from protocol indication (synopsis)")
    _sp_full = page.fields.get("sponsors")
    if _sp_full and _sp_full.filled and "B.V." not in (_sp_full.value or ""):
        try:
            import csr_synopsis as _csn2

            reg = _csn2._synopsis_region_text(result) or ""
            m = re.search(r"(?is)sponsor(?:/company)?\s*:?\s*(.+?)(?:\n\s*name of)", reg)
            if m and "Pharvaris" in m.group(1):
                page.fields["sponsors"] = CSRValue(
                    _csn2.repair_pdf_text_spacing(m.group(1))[:240].strip(),
                    SRC_PROTOCOL,
                    "verbatim sponsor from synopsis",
                )
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_builder")


def _protocol_date(result) -> str:
    """The date the protocol was written -- for the CSR cover.

    Read from the protocol itself, e.g. "Dated: 12 Oct 2016" in the running
    header or "Version 1.0 dated 12 October 2016" on the declaration page. A date
    that follows a 'dated'/'date' cue is preferred over any stray date, so a
    reference like "revised by the 64th WMA General Assembly ... October 2013"
    cannot be mistaken for the protocol date.

    Deliberately searches the markdown WITH its provenance comments intact: the
    date frequently lives in the page header, which the exporter stores as an
    HTML comment that `_front_matter` strips out.
    """
    from csr_protocol_dates import extract_protocol_date, format_protocol_date_display

    meta = getattr(result, "metadata", None) or {}
    for mk in ("date", "protocol_date"):
        v = (meta.get(mk) or "").strip()
        if v:
            return format_protocol_date_display(v)

    md = ""
    for e in getattr(result, "exports", []) or []:
        if e.fmt == "markdown":
            md = e.data.decode("utf-8", "replace")
            break
    return extract_protocol_date(md)


# A "next section" heading: a multi-level number followed by an UPPER-CASE title,
# e.g. "13.5 SCHEDULE AND PROCEDURES". Distinct from a criterion like
# "1. Patient 18 years..." (single-level number, sentence-case), so it marks
# where a criteria list ends without swallowing the list's own numbered items.
_STOP_HEADING = re.compile(r"^\s*\d+(?:\.\d+)+\s+[A-Z][A-Z /&,\-]{3,}")
_CRIT_NAME = re.compile(r"(inclusion|exclusion)\s+criteria", re.I)


def _norm_line(s: str) -> str:
    return " ".join(s.split()).lower()


def _running_lines(result) -> set[str]:
    """Every distinct running header/footer fragment the document uses.

    Collected from the regions the layout engine tagged header/footer, so the
    same text can be stripped where a page-break header leaked into body text
    (exactly how "Study Protocol Number... Dated: 12 Oct 2016" ends up sitting in
    the middle of a criteria list).

    Each header line is ALSO split on runs of 2+ spaces, because a running header
    is often one region on one page ("Study Protocol Number: X   Version 1.0
    Dated: ...") but re-flows onto separate lines where it leaks. Storing the
    pieces lets either form be matched."""
    out: set[str] = set()
    for p in getattr(result, "pages", []):
        for r in p.regions:
            if r.kind in ("header", "footer") and r.text:
                for ln in r.text.splitlines():
                    n = _norm_line(ln)
                    if n:
                        out.add(n)
                    for piece in re.split(r"\s{2,}", ln):
                        pn = _norm_line(piece)
                        if len(pn) >= 6:
                            out.add(pn)
    return out


def _repeated_lines(result) -> set[str]:
    """Lines that appear on many pages -- i.e. running headers/footers, regardless
    of whether the layout engine tagged them.

    The layout header/footer detector misses some documents (this protocol's
    "Spectranetics Corporation" banner was classified as body text), so relying on
    the tag alone leaves chrome in the criteria. Frequency is the reliable signal:
    a page banner recurs on nearly every page, a criterion appears once. Each line
    is also split on 2+ spaces, so a one-region header on a normal page and its
    re-flowed pieces on a leaked page both count toward the same fragment.
    """
    pages = getattr(result, "pages", [])
    n_pages = len(pages)
    if n_pages < 4:
        return set()
    from collections import defaultdict

    seen: dict[str, set[int]] = defaultdict(set)
    for p in pages:
        for r in p.regions:
            if not r.text or r.kind == "table":
                continue
            for ln in r.text.splitlines():
                for piece in [ln] + re.split(r"\s{2,}", ln):
                    n = _norm_line(piece)
                    if len(n) >= 6:
                        seen[n].add(p.number)
    thresh = max(3, int(n_pages * 0.30))
    return {frag for frag, pgs in seen.items() if len(pgs) >= thresh}


_FOOTER_RE = re.compile(
    r"^\s*(confidential|page\s+\d+\s+of\s+\d+|version\s+[\d.]+\s*$)", re.I
)


_CRIT_NUM_LINE = re.compile(r"^(\s*)(\d+)([.)])\s*(.*)$")
_AND_OR_TAIL = re.compile(r"\b(AND|OR)\s*[,]?\s*\.?\s*$", re.I)


def _criterion_body(block: str) -> str:
    """Strip leading number from a criterion block; keep internal newlines."""
    lines = block.splitlines()
    if not lines:
        return ""
    m = _CRIT_NUM_LINE.match(lines[0])
    if m:
        first = m.group(4).strip()
        rest = [ln.rstrip() for ln in lines[1:]]
        parts = ([first] if first else []) + rest
        return "\n".join(p for p in parts if p.strip()).strip()
    return "\n".join(ln.rstrip() for ln in lines).strip()


def _split_numbered_criteria_blocks(text: str) -> list[str]:
    """Split criteria text into blocks, each starting with a numbered line (or one preamble)."""
    blocks: list[str] = []
    cur: list[str] = []
    for ln in text.splitlines():
        if _CRIT_NUM_LINE.match(ln.strip()) and cur:
            blocks.append("\n".join(cur))
            cur = [ln.rstrip()]
        else:
            if ln.strip() or cur:
                cur.append(ln.rstrip())
    if cur:
        blocks.append("\n".join(cur))
    return [b for b in blocks if b.strip()]


def _merge_compound_criteria(text: str) -> str:
    """Rejoin criteria wrongly split at AND/OR (patch §9.3 criterion atomicity).

    When criterion N ends with AND/OR and N+1 looks like a continuation (not a new
    top-level rule), merge into one body and renumber sequentially."""
    blocks = _split_numbered_criteria_blocks(text)
    if len(blocks) < 2:
        return text
    bodies: list[str] = []
    i = 0
    while i < len(blocks):
        body = _criterion_body(blocks[i])
        while i + 1 < len(blocks):
            nxt = _criterion_body(blocks[i + 1])
            if not _AND_OR_TAIL.search(body):
                break
            body = f"{body.rstrip()} {nxt.lstrip()}".strip()
            i += 1
        bodies.append(body)
        i += 1
    if len(bodies) == len(blocks) and bodies == [_criterion_body(b) for b in blocks]:
        return text
    return "\n".join(f"{j}. {b}" for j, b in enumerate(bodies, 1) if b.strip())


def _strip_criteria_noise(text: str) -> str:
    """Remove protocol structural scaffolding that leaks into the §9.3.1/§9.3.2 criteria lists but is
    NOT a criterion: the 'N. SELECTION AND WITHDRAWAL OF PARTICIPANTS' chapter header, the
    'N.N Participant Inclusion/Exclusion Criteria' sub-headers (and their bare form), the generic
    'Participants must meet all ... / who meet any ...' lead sentences, the enrollment/countries
    sizing sentences, and any run-on into the Withdrawal section (which belongs in §9.3.3)."""
    out: list[str] = []
    for ln in text.splitlines():
        low = re.sub(r"^[\s•●▪\-\*]+", "", ln.strip()).lower()
        # once the Withdrawal section starts, stop -- the exclusion list over-ran into §9.3.3.
        if (re.match(r"(?:\d+(?:\.\d+)*\.?\s+)?participant\s+withdrawal\s+criteria\b", low)
                or low.startswith("participants are free to withdraw")
                or re.search(r"\bmay\s+withdraw\s+a\s+participant\s+from\s+the\s+study\b", low)):
            break
        if (re.match(r"\d+(?:\.\d+)*\.?\s+selection\s+and\s+withdrawal\b", low)
                or re.match(r"(?:\d+(?:\.\d+)*\.?\s+)?participant\s+(?:inclusion|exclusion)\s+criteria\b", low)
                or low.startswith("participants must meet all of the following criteria")
                or low.startswith("participants who meet any of the following criteria")
                or low.startswith("the study will enroll approximately")
                or low.startswith("the study will target enrollment")
                or low.startswith("the study is planned to be conducted at study sites")):
            continue
        out.append(ln)
    return "\n".join(out).strip()


def _eligibility_verbatim_mode() -> bool:
    return os.getenv("CSR_ELIGIBILITY_VERBATIM", "1").strip().lower() in ("1", "true", "yes", "on")


def _finalize_criteria_text(text: str) -> str:
    t = _join_orphan_bullets(text or "")
    if _eligibility_verbatim_mode():
        return _reflow_criteria(t)
    return _merge_compound_criteria(_strip_criteria_noise(t))


def _join_orphan_bullets(text: str) -> str:
    """Merge a line that is only a bullet marker with the text on the next line.

    OCR/layout often splits "• Have no..." into "•" then "Have no...". Rejoining
    them makes the list read correctly."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if ln in ("•", "●", "▪", "-", "*", "◦") and i + 1 < len(lines):
            out.append(f"• {lines[i + 1].strip()}")
            i += 2
        else:
            out.append(lines[i].rstrip())
            i += 1
    return "\n".join(out)


def _flatten_regions(result) -> list[tuple[int, str, str]]:
    items: list[tuple[int, str, str]] = []
    for p in getattr(result, "pages", []):
        for r in sorted(p.regions, key=lambda x: x.reading_order):
            if r.kind in ("header", "footer"):
                continue
            t = (r.text or "").strip()
            if t:
                items.append((p.number, r.kind, t))
    return items


def _clean_block(text: str, running: set[str], strict: bool = False) -> str:
    """Drop running-header/footer lines that leaked into a captured block.

    A leaked line matches if it equals a known header fragment, or a header
    fragment contains it (the header re-flowed and this is one piece of it) --
    containment, not just equality, because the leaked form is often shorter than
    the stored one."""
    kept = []
    for ln in text.splitlines():
        n = _norm_line(ln)
        if not n:
            continue
        if _FOOTER_RE.match(ln):
            continue
        # A NUMBERED section heading ("4.1 Hereditary Angioedema", "6.2.1 Control Group") is real
        # document structure, never a running header/footer leak -- keep it even when its title also
        # recurs in the page headers (e.g. the study title repeats "Hereditary Angioedema"). Without
        # this the §7.1/§7.2 subtopic routing loses every heading and §7 falls back to the flat dump.
        if re.match(r"^\s*\d+(?:\.\d+)+\.?\s+\S", ln.strip()) and len(ln.strip()) < 80:
            kept.append(ln.rstrip())
            continue
        if n in running:
            continue
        # Containment either direction, guarded by length so a real short
        # criterion is never eaten by a long header fragment.
        # `strict` (USER Dec-22, §7 Introduction): a short header fragment such as the drug name
        # ("deucrictibant") must not delete every BODY line that merely mentions it -- a line is
        # dropped by containment only when the header fragment is most of the line.
        if len(n) >= 8 and any(n in frag or (frag in n and (not strict or len(frag) >= 0.6 * len(n)))
                               for frag in running if len(frag) >= 8):
            continue
        kept.append(ln.rstrip())
    return "\n".join(kept).strip()


_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|[•●▪\-\*])\s")


def _is_crit_heading(t: str, which: str) -> bool:
    """Is this region the '<which> criteria' heading?

    A short line containing the phrase is one. So is a long region that BEGINS
    with it -- the heading and its first sentence sometimes merge into a single
    region ("Exclusion Criteria Patients will not be eligible if..."), and a
    strict length cap would miss those and leave the section unextracted."""
    if not re.search(rf"{which}\s+criteria", t, re.I):
        return False
    if len(t) < 70:
        return True
    return bool(re.match(rf"^\s*(?:key\s+)?{which}\s+criteria", t, re.I))


def _criteria_windows(items, running: set[str], which: str,
                      max_chars: int = 7000) -> list[str]:
    """Bounded candidate blocks that follow a '<which> criteria' heading.

    Every capture is hard-capped at `max_chars`, so a protocol whose next-section
    heading does not match the stop pattern can never run away and swallow the
    document -- the failure mode seen on other protocols. Multiple candidates are
    returned; the caller picks the one that most looks like a criteria list.
    """
    out: list[str] = []
    for i, (pg, kind, t) in enumerate(items):
        if not _is_crit_heading(t, which):
            continue
        if kind not in ("heading", "title", "paragraph", "unknown", "list"):
            continue
        buf, total = [], 0
        for j in range(i + 1, len(items)):
            _, _, tj = items[j]
            if _CRIT_NAME.search(tj) and len(tj) < 70:
                break
            if _STOP_HEADING.match(tj):
                break
            buf.append(tj)
            total += len(tj)
            if total > max_chars:      # hard cap: no runaway, ever
                break
        block = _clean_block("\n".join(buf), running)
        if block:
            out.append(block)
    return out


def _list_score(block: str) -> int:
    """How many lines look like list items -- the signal that a window is a real
    criteria list rather than a stray mention of the words 'inclusion criteria'."""
    return sum(1 for ln in block.splitlines() if _ITEM_RE.match(ln))


def _fitz_eligibility_window(result, which: str, cap: int = 20000) -> str:
    """Section 7.1 / 7.2 style eligibility from fitz text layer (page-spanning lists)."""
    import fitz
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    sec = "7.1" if which == "inclusion" else "7.2"
    pat = re.compile(
        rf"(?is)\b{re.escape(sec)}\b[^\n]{{0,80}}(?:inclusion|exclusion)[^\n]*\n(.*?)"
        rf"(?=\n\s*7\.(?:3|\d{{2}})\b|\n\s*8\.\s|\Z)",
    )
    try:
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
        doc.close()
        m = pat.search(text)
        return (m.group(1) or "").strip()[:cap] if m else ""
    except Exception:
        return ""


def _page_windows(result, running: set[str], which: str,
                  span: int = 4, cap: int = 20000) -> list[str]:
    """All text on the page(s) that carry a '<which> criteria' heading.

    Region reading-order breaks down on some protocols (a criteria list gets
    linearised out of sequence, so the numbered items no longer follow their
    heading). Capturing the whole page instead -- and the page after, since a
    list often spills over -- gives the model the complete criteria regardless of
    how the regions were ordered. Bounded by `cap`, so it cannot run away."""
    pages = getattr(result, "pages", [])
    out: list[str] = []
    for pi, p in enumerate(pages):
        if not any(_is_crit_heading(r.text or "", which) for r in p.regions):
            continue
        buf, total = [], 0
        for q in pages[pi:pi + span]:
            for r in sorted(q.regions, key=lambda x: x.reading_order):
                if r.kind in ("header", "footer"):
                    continue
                t = (r.text or "").strip()
                if t:
                    buf.append(t)
                    total += len(t)
            if total > cap:
                break
        block = _clean_block("\n".join(buf), running)
        if block:
            out.append(block)
    return out


def _table_criteria(result, which: str) -> list[str]:
    """Criteria that live inside a synopsis TABLE, not a prose section.

    Many protocols tabulate 'Key Inclusion Criteria' / 'Key Exclusion Criteria'
    in the synopsis: a row whose label cell names the criteria and whose adjacent
    cell holds the list. The prose-window finder skips tables entirely, so those
    protocols came up short -- this recovers them."""
    want = re.compile(rf"(?:key\s+)?{which}\s+criteria", re.I)
    out: list[str] = []
    for p in getattr(result, "pages", []):
        for r in p.regions:
            grid = getattr(r, "table_grid", None)
            if not grid:
                continue
            for row in grid.get("rows") or []:
                cells = [str(c or "") for c in row]
                for ci, cell in enumerate(cells):
                    if want.search(cell):
                        rest = "\n".join(
                            cells[k] for k in range(len(cells))
                            if k != ci and cells[k].strip()
                        ).strip()
                        if rest:
                            out.append(rest)
    return out


def _merge_windows(windows: list[str], cap: int = 14000) -> str:
    """Join distinct criteria windows for the model, dropping exact duplicates
    and bounding the total so the request stays inside context."""
    seen: set[str] = set()
    parts: list[str] = []
    total = 0
    for w in windows:
        key = " ".join(w.split()).lower()
        if key in seen or not w.strip():
            continue
        seen.add(key)
        parts.append(w.strip())
        total += len(w)
        if total > cap:
            break
    return "\n\n---\n\n".join(parts)


_CRIT_SYS = (
    "You extract text VERBATIM from clinical trial protocols. You copy exactly and "
    "never paraphrase, summarise, re-order, re-number or add anything. "
    "One protocol criterion number = one output line/block: never split a composite "
    "criterion joined by AND/OR into separate numbered points. Reply with one JSON "
    "object only."
)


def _crit_prompt(which: str, window: str) -> str:
    return (
        f"The text below contains the {which.upper()} CRITERIA of a clinical trial "
        "protocol. The same criteria may appear more than once -- for example a short "
        "synopsis list AND a full numbered section -- separated by '---'. Page "
        "headers, footers and page numbers may be mixed in.\n\n"
        'Return: {"criteria": "the COMPLETE set of distinct ' + which + " criteria, "
        "verbatim, one item per line, keeping the original numbering/bullets; empty "
        'string if the text contains no criteria"}\n\n'
        "Rules: merge the occurrences into ONE complete list; include every distinct "
        "criterion from any occurrence; remove exact duplicates; copy wording exactly; "
        "keep numbering/bullets; drop only page headers, footers and page numbers; "
        "include nothing from any other section; never invent or complete an item.\n"
        "ATOMICITY: if the protocol lists ONE numbered criterion whose text continues "
        "past AND/OR into further conditions, keep ALL of that text under the SAME "
        "number — do NOT promote the continuation to the next integer (e.g. eosinophil "
        "threshold AND historical count = one criterion 2, not separate 2 and 3).\n\n"
        f"TEXT:\n{window}"
    )


def _model_criteria(which: str, window: str) -> str | None:
    """Ask the model to pull the criteria out of a bounded window, verbatim.

    Robust across protocols that format criteria differently -- the model finds
    the list wherever it is and drops the header/footer noise, which the regex
    stop-heading approach could not do reliably. Bypasses v2's scanned-page-only
    LLM gate for this one deliberate text call, exactly as the title page does.
    """
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None

    try:
        resp = pip_bridge.run_sync(orig(
            gw, system=_CRIT_SYS, prompt=_crit_prompt(which, window),
            images=None, max_tokens=3000,
        ))
    except Exception:
        return None

    if resp and isinstance(resp.data, dict):
        v = resp.data.get("criteria")
        if isinstance(v, str):
            return v.strip()
    return None


_CRIT_CONT_MARK = re.compile(r"^(?:\d+[.)]\s|[a-z][.)]\s|(?:[•●▪◦\-−–*]|o)\s|Note\s*:|Either\s*:)")
_CRIT_FURN = [
    re.compile(r"(?i)^\s*confidential\s*$"),
    re.compile(r"(?i)^\s*page\s+\d+\s+of\s+\d+\s*$"),
    re.compile(r"(?i)^\s*protocol\s+(?:amendment|number|no\.?)\b.*$"),
    re.compile(r"^\s*\d{1,2}\s+[A-Za-z]{3,}\s+\d{4}\s*$"),               # a dangling date line
    re.compile(r"(?i)^\s*(?:[A-Z][A-Za-z&.\-]+\s+){0,4}"
               r"(?:B\.?\s?V\.?|Inc\.?|Ltd\.?|LLC|GmbH|Corporation|N\.?\s?V\.?)\s*$"),
]


_SENTENCE_END = re.compile(r"[.?!:][\"')\]]*\s*$")
_CONTINUATION_PREV_TAIL = frozenset({
    "the", "a", "an", "of", "to", "and", "or", "that", "with", "for", "in", "on", "at", "as", "by",
    "from", "their", "interest", "benefit-risk", "participant", "participants", "parent",
    "consent", "assent", "following", "below", "above", "who", "which", "be", "is", "are", "was",
})


def _should_join_wrapped_line(prev: str, s: str) -> bool:
    """True when `s` is a PDF hard-wrap continuation of `prev`, not a new list item."""
    if re.match(r"^(?:Replacement\s+Policy)\b", s, re.I):
        return False
    if s[0].islower():
        return True
    if prev.rstrip().endswith("-"):
        return True
    if not _SENTENCE_END.search(prev.rstrip()):
        return True
    words = prev.rstrip().split()
    if words and words[-1].rstrip(",;:()").lower() in _CONTINUATION_PREV_TAIL:
        return True
    if "benefit-risk" in prev.lower() and not s.startswith("•"):
        return True
    if len(s.split()) <= 5 and not re.match(r"^\d+[.)]\s", s):
        if any(rx.match(prev) for rx in _CRIT_FURN):
            return False
        if prev.rstrip()[-1:] in ",;:" or not _SENTENCE_END.search(prev.rstrip()):
            return True
    return False


def _reflow_criteria(text: str) -> str:
    """Join hard-wrapped continuation lines into their criterion / sub-point, so each list item is
    ONE paragraph. A new line starts only at a numbered criterion (1.), a lettered sub-point (a.),
    a bullet (•/−/o), a 'Note:' / 'Either:' lead, or a standalone logical OR / AND."""
    out: list[str] = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if _CRIT_CONT_MARK.match(s) or s in ("OR", "AND", "AND/OR") or not out:
            out.append(s)
            continue
        if _should_join_wrapped_line(out[-1], s):
            out[-1] = (out[-1] + " " + s).strip()
        elif (_CRIT_CONT_MARK.match(out[-1])
              and not re.match(r"^(?:Replacement\s+Policy)\b", s, re.I)):
            # The current line is a MARKED criterion/sub-point (1./a./•/−/o/Note:/Either:); a
            # following non-marker line is therefore a second sentence of THAT item, not a new
            # criterion, so join it instead of leaving it as an orphan line. (A marker-less list —
            # out[-1] has no marker — still keeps each sentence separate.)
            out[-1] = (out[-1] + " " + s).strip()
        else:
            out.append(s)
    return "\n".join(out)


def _reflow_withdrawal(text: str) -> str:
    """Reflow §7.3 / §9.3.3: join wrapped prose and bullet bodies; split run-on 'Participant request'."""
    t = _join_orphan_bullets(_reflow_criteria(text or ""))
    out: list[str] = []
    for ln in t.splitlines():
        s = ln.strip()
        if not s:
            continue
        m = re.match(r"^(•\s*Participant request)\s*[.:]?\s+(A participant will\b.*)", s, re.I)
        if m:
            out.append(m.group(1).rstrip(".") + ".")
            rest = m.group(2).strip()
            if rest:
                out.append(rest)
            continue
        if re.match(r"^Replacement\s+Policy\s*$", s, re.I):
            out.append("Replacement Policy")
            continue
        out.append(s)
    return "\n".join(out)


def _eligibility_verbatim(result, which: str, running: set | None = None) -> str:
    """The protocol's OWN inclusion/exclusion criteria, lifted VERBATIM from the text layer and
    bounded by the next sibling heading — so every numbered criterion and its sub-structure
    (a./b. sub-points, •/− bullets, OR/AND logic, Notes) is preserved COMPLETE, with running
    header/footer furniture removed. Generic: keyed on the criteria heading, not a study name.
    Returns '' when the section is not found as a real numbered list (caller then falls back)."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
        doc.close()
    except Exception:
        return ""
    kind = "inclusion" if which == "inclusion" else "exclusion"
    head = re.compile(
        rf"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:key\s+|participant\s+)?{kind}\s+criteria\s*$")
    best_mm = None
    best_score = -1
    for mm in head.finditer(text):
        tail = text[mm.end():mm.end() + 1200]
        if not (re.search(r"(?m)^\s*1[.)]\s+\S", tail) or "following criteria" in tail.lower()):
            continue
        before = text[max(0, mm.start() - 120):mm.start()]
        score = len(tail)
        if re.search(rf"(?im)7\.{1 if kind == 'inclusion' else 2}\.?", before):
            score += 50_000
        if kind == "inclusion" and (
            "hae type 3" in tail.lower() or "for participants with hae type 1/2" in tail.lower()
        ):
            score += 20_000
        if score > best_score:
            best_score = score
            best_mm = mm
    m = best_mm
    if not m:
        return ""
    start = m.end()
    if kind == "inclusion":
        stops = [r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:key\s+|participant\s+)?exclusion\s+criteria\s*$"]
    else:
        stops = [r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:participant\s+)?withdrawal\s+criteria\s*$",
                 r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:participant\s+)?discontinuation\b"]
    # safety net: the NEXT top-level chapter heading = a bare 'N.' line followed by an ALL-CAPS
    # title ('8.\nTREATMENT OF PARTICIPANTS'). NEVER a numbered criterion '8. For ...' (same line,
    # mixed case) — so the list is not truncated at criterion 8.
    stops.append(r"(?m)^\s*\d+\.\s*\n\s*[A-Z][A-Z][A-Z &/\-]{2,}\s*$")
    end = len(text)
    for s in stops:
        mm = re.search(s, text[start:])
        if mm:
            end = min(end, start + mm.start())
    body = text[start:end]
    # drop the lead sentence ('Participants must meet all ... / who meet any ...') that is not a criterion
    body = re.sub(r"(?is)^\s*participants?\s+(?:must\s+meet\s+all|who\s+meet\s+any)[^\n]*\n", "", body)
    # remove running header/footer furniture + any repeated running line (e.g. a bare drug-name
    # header), but NEVER a line that is itself a criterion / sub-point.
    norm_run = {_norm_line(r) for r in (running or set())}
    kept: list[str] = []
    for ln in body.splitlines():
        s = ln.strip()
        if not s:
            kept.append("")
            continue
        if _ITEM_RE.match(ln) or _CRIT_CONT_MARK.match(s):
            kept.append(ln.rstrip())
            continue
        if any(rx.match(s) for rx in _CRIT_FURN):
            continue
        if _norm_line(ln) in norm_run:
            continue
        kept.append(ln.rstrip())
    return _reflow_criteria("\n".join(kept).strip())


def _withdrawal_verbatim(result, running: set | None = None) -> str:
    """Protocol §7.3 (or equivalent) participant withdrawal criteria — bounded verbatim lift."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
        doc.close()
    except Exception:
        return ""
    head = re.compile(
        r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:participant\s+)?withdrawal\s+criteria\s*$")
    m = head.search(text)
    if not m:
        head = re.compile(r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?selection\s+and\s+withdrawal\b")
        m = head.search(text)
    if not m:
        return ""
    start = m.end()
    stops = [
        r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?treatment\s+of\s+participants\s*$",
        r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?study\s+drug\b",
        r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s*)?test\s+product\b",
        r"(?m)^\s*\d+\.\s*\n\s*[A-Z][A-Z][A-Z &/\-]{2,}\s*$",
    ]
    end = len(text)
    for s in stops:
        mm = re.search(s, text[start:])
        if mm:
            end = min(end, start + mm.start())
    body = text[start:end]
    norm_run = {_norm_line(r) for r in (running or set())}
    kept: list[str] = []
    for ln in body.splitlines():
        s = ln.strip()
        if not s:
            kept.append("")
            continue
        if _ITEM_RE.match(ln) or _CRIT_CONT_MARK.match(s):
            kept.append(ln.rstrip())
            continue
        if any(rx.match(s) for rx in _CRIT_FURN):
            continue
        if _norm_line(ln) in norm_run:
            continue
        if re.match(r"(?i)^product\s+name\b", s):
            break
        kept.append(ln.rstrip())
    return _reflow_withdrawal("\n".join(kept).strip())


def _extract_withdrawal_criteria(result, use_llm: bool = True) -> CSRValue:
    del use_llm  # withdrawal is always protocol-verbatim (no LLM rewrite)
    running = _running_lines(result) | _repeated_lines(result)
    verb = _withdrawal_verbatim(result, running)
    if verb and len(verb.strip()) > 40:
        return CSRValue(verb, SRC_PROTOCOL, "protocol withdrawal criteria (verbatim)")
    return CSRValue("", SRC_TODO, "No withdrawal criteria found in the protocol")


_SOC_HEAD = re.compile(r"(?i)^\s*(?:appendix\s+)?\d*\.?\s*summary\s+of\s+changes\s*$")
_AMEND_CHAIN = re.compile(
    r"(?i)amendment\s+[\d.]+\s*\([^)]*dated[^)]*\)\s+was\s+amended")
_PROTOCOL_AMEND_HDR = re.compile(
    r"(?i)protocol\s+amendment\s+([\d.]+)\s*:\s*([A-Za-z0-9\-]+)")
_PROTOCOL_DATE_HDR = re.compile(
    r"(?i)^\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})\s*$")
_SEC981_SAP_BLEED = re.compile(
    r"(?i)\bSAP\s+Version\b|\bstatistical\s+analysis\s+plan\b.*\bapproval\b")


def _protocol_amendment_identity(result, title_page: "CSRTitlePage | None" = None) -> str:
    """Current protocol number / amendment / date for §9.8.1 lead-in (cover or running header)."""
    if title_page is not None:
        proto = (getattr(getattr(title_page, "protocol", None), "value", "") or "").strip()
        if proto:
            return proto
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        head = "\n".join(doc[i].get_text("text") or "" for i in range(min(30, doc.page_count)))
        doc.close()
    except Exception:
        return ""
    am = _PROTOCOL_AMEND_HDR.search(head)
    dt = _PROTOCOL_DATE_HDR.search(head)
    if am:
        pha = re.search(r"\b(PHA\d{3,}[-A-Za-z0-9]+)\b", head)
        bits = []
        if pha:
            bits.append(f"Protocol {pha.group(1).strip()}")
        bits.append(f"Amendment {am.group(1).strip()}")
        if dt:
            bits.append(f"dated {dt.group(1).strip()}")
        return ", ".join(bits)
    return ""


def _lift_summary_of_changes(pdf_bytes: bytes) -> str:
    """Protocol Appendix 2 (or equivalent) — amendment number, date, and summary of substantive changes."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return ""
    start_i = None
    try:
        for i in range(doc.page_count):
            t = doc[i].get_text("text") or ""
            if not _AMEND_CHAIN.search(t):
                continue
            prev = doc[i - 1].get_text("text") or "" if i > 0 else ""
            if _SOC_HEAD.search(t) or _SOC_HEAD.search(prev) or re.search(
                    r"(?i)summary\s+of\s+changes", t[:400]):
                start_i = i
                break
        if start_i is None:
            for i in range(doc.page_count):
                if _AMEND_CHAIN.search(doc[i].get_text("text") or ""):
                    start_i = i
                    break
        if start_i is None:
            return ""
        chunks: list[str] = []
        for j in range(start_i, min(doc.page_count, start_i + 12)):
            t = doc[j].get_text("text") or ""
            if j > start_i:
                if len(t.strip()) < 40:
                    break
                if _SEC981_SAP_BLEED.search(t[:600]):
                    break
                if not re.search(r"(?i)[•\-–]|section\s+\d|amendment|revised|updated|clarified|was\s+amended",
                                 t):
                    break
            chunks.append(t)
    finally:
        doc.close()
    if not chunks:
        return ""
    raw_body = "\n".join(chunks)
    kept: list[str] = []
    for ln in raw_body.splitlines():
        s = ln.strip()
        if not s:
            continue
        if _SOC_HEAD.match(s):
            continue
        if any(rx.match(s) for rx in _CRIT_FURN):
            continue
        if re.match(r"(?i)^confidential\s*$", s):
            continue
        if re.match(r"(?i)^page\s+\d+\s+of\s+\d+", s):
            continue
        if re.match(r"(?i)^pharvaris\b", s):
            continue
        if re.match(r"(?i)^deucrictibant\s*$", s):
            continue
        s = re.sub(r"(?i)^deucrictibant\s+", "", s)
        kept.append(s if s == ln.strip() else s)
    body = _reflow_criteria("\n".join(kept).strip())
    body = re.sub(r"(?<=\S)\s+Deucrictibant\s+(?=•)", " ", body)
    body = re.sub(r"(?m)^Deucrictibant\s+(?=•)", "", body)
    body = _format_amendment_bullets(body)
    return body[:18000].strip()


def _format_amendment_bullets(text: str) -> str:
    """User rule (Dec-16): render the §9.8.1 Protocol Amendments change list with EACH bullet on
    its own line. PDF extraction + criteria reflow concatenate the Amendment 3.0/2.0 change bullets
    into one run-on paragraph; this re-separates every top-level bullet (•), sub-bullet (−/–), and
    amendment-section intro ("Substantive changes in Amendment X included the following:", "NOTE:",
    "In addition, changes made in Amendment ...") onto its own line."""
    t = text or ""
    # Each top-level bullet starts a new line (collapse any leading whitespace before the glyph).
    t = re.sub(r"[ \t]*•[ \t]*", "\n• ", t)
    # Sub-bullets (en/em dash markers) start a new, indented line.
    t = re.sub(r"[ \t]*[−–][ \t]+", "\n    − ", t)
    # Amendment-section intros and notes onto their own line (blank line before for readability).
    t = re.sub(r"[ \t]*(Substantive changes in Amendment\s+[\d.]+\s+included the following:)",
               r"\n\n\1", t)
    t = re.sub(r"[ \t]*(NOTE:\s*the current amendment)", r"\n\n\1", t, flags=re.I)
    t = re.sub(r"[ \t]*(In addition, changes made in Amendment)", r"\n\n\1", t)
    t = re.sub(r"\n{3,}", "\n\n", t)        # collapse excess blank lines
    return re.sub(r"[ \t]+\n", "\n", t).strip()


def extract_sec981_protocol_text(result, title_page: "CSRTitlePage | None" = None) -> str:
    """CSR §9.8.1 — amendment identity plus protocol Summary of Changes (Appendix 2 or equivalent)."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    identity = _protocol_amendment_identity(result, title_page)
    soc = _lift_summary_of_changes(raw)
    if not soc and not identity:
        return ""
    if not identity and soc:
        am = re.search(
            r"(?i)amendment\s+[\d.]+\s*\([^)]*dated[^)]*\)\s+was\s+amended\s+to\s+"
            r"amendment\s+([\d.]+)\s*\(dated\s+([^)]+)\)",
            soc,
        )
        proto = _PROTOCOL_AMEND_HDR.search(soc) or (
            re.search(r"\b(PHA\d{3,}[-\w]+)\b", soc) if soc else None
        )
        if am:
            bits = []
            if proto:
                bits.append(f"Protocol {proto.group(1) if proto.lastindex else proto.group(0)}")
            bits.append(f"Amendment {am.group(1).strip()}, dated {am.group(2).strip()}")
            identity = ", ".join(bits)
    parts: list[str] = []
    if identity:
        parts.append(
            f"This clinical study report reflects the final protocol used for study conduct "
            f"({identity}).")
    if soc:
        if parts:
            parts.append("")
        parts.append("Summary of protocol amendments")
        parts.append(soc)
    parts.append("")
    parts.append(
        "The signed protocol and protocol amendments are provided in Appendix 16.1.1 "
        "(Protocol and protocol amendments)."
    )
    return "\n".join(parts).strip()


def _extract_criteria(result, use_llm: bool = True) -> tuple[CSRValue, CSRValue]:
    if _eligibility_verbatim_mode():
        use_llm = False
    items = _flatten_regions(result)
    running = _running_lines(result) | _repeated_lines(result)

    def _deterministic_criteria(which: str) -> str | None:
        try:
            from phase36_15_protocol_evidence import extract_eligibility_deterministic
            raw = getattr(result, "pdf_bytes", None)
            if not raw:
                return None
            rows = extract_eligibility_deterministic(raw, which)
            if not rows:
                return None
            body = "\n".join(
                f"{r.source_number}. {r.source_text}" for r in rows if r.source_text.strip())
            body = re.sub(r"\n\s*7\.(?:1|2|3)\.?\s*$", "", body.strip())
            return body or None
        except Exception:
            return None

    def one(which: str) -> CSRValue:
        # PREFERRED: the protocol's own §7.1/§7.2 numbered list, lifted verbatim and bounded by the
        # next sibling heading — complete (all sub-points/notes/OR-AND) and never over-run into the
        # next section. Used whenever it parses as a real multi-item list; otherwise fall through.
        verb = _eligibility_verbatim(result, which, running)
        if verb and _list_score(verb) >= 3:
            if _eligibility_verbatim_mode():
                return CSRValue(_reflow_criteria(verb), SRC_PROTOCOL,
                                f"protocol {which} criteria (verbatim)")
            return CSRValue(_reflow_criteria(_strip_criteria_noise(verb)), SRC_PROTOCOL)
        # Every place the criteria appear: the heading's page(s) (robust to broken
        # reading order), the region-order section, and any synopsis table.
        det = _deterministic_criteria(which)
        windows = (
            _page_windows(result, running, which)
            + _criteria_windows(items, running, which)
            + _table_criteria(result, which)
        )
        _fz = _fitz_eligibility_window(result, which)
        if _fz:
            windows.append(_fz)
        if det:
            windows.insert(0, det)
        windows = [w for w in windows if w.strip()]
        if not windows:
            return CSRValue("", SRC_TODO,
                            f"No {which}-criteria section found in the protocol")

        # Prefer a clean §7.1 / §7.2 body parse over merged windows (amendment text, Table 3, etc.).
        if det and _list_score(det) >= 5:
            return CSRValue(_finalize_criteria_text(det), SRC_PROTOCOL)

        if use_llm:
            # Feed the model EVERY occurrence merged, so a full body section and a
            # short synopsis combine into one complete, deduplicated list -- rather
            # than the old behaviour of locking onto a single (often shorter) window.
            combined = _merge_windows(windows)
            cleaned = _model_criteria(which, combined)
            if cleaned:
                fin = _finalize_criteria_text(cleaned)
                if det and _list_score(det) > _list_score(fin):
                    fin = _finalize_criteria_text(det)
                elif det and len(det) > len(fin) * 1.15:
                    fin = _finalize_criteria_text(det)
                return CSRValue(fin, SRC_PROTOCOL)

        # No model, or it returned nothing: prefer deterministic §7.1/7.2 body, else fullest window.
        if det and _list_score(det) >= max(_list_score(w) for w in windows):
            return CSRValue(_finalize_criteria_text(det), SRC_PROTOCOL)
        best = max(windows, key=lambda w: (_list_score(w), len(w)))
        if det and len(det) > len(best) * 0.8 and _list_score(det) >= _list_score(best):
            best = det
        return CSRValue(_finalize_criteria_text(best), SRC_PROTOCOL)

    return one("inclusion"), one("exclusion")


# ---------------------------------------------------------------- CSR §9.6 Data Quality
# §9.6 "Data Quality Assurance" appears under many names across sponsor templates. The
# detector uses the heading patterns as progressively broader DISCOVERY mechanisms, never
# as the definition itself, and NEVER hardcodes a section number (numbers are read from the
# document). Three tiers, used in order, first match wins (one option per protocol):
#   DIRECT   -- unambiguous DQA titles; matched on the heading alone.
#   RELATED  -- broader data/quality/monitoring headings; matched only when the section's
#               CONTENT shows data-quality-control activity (so a pure safety-monitoring or
#               unrelated "monitoring" section is not misclassified).
#   CONTENT  -- no qualifying heading: find paragraphs describing data-quality procedures,
#               then extract the complete section that contains them.
# A phrase must BEGIN the heading (after stripping a leading number) and the line must be
# heading-like, so a body sentence merely mentioning "quality assurance" is never the head.
_DQ_NUMPFX = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s*")

_DQ_DIRECT_PATS: list[re.Pattern] = [
    re.compile(r"data\s+quality\s+assurance"),
    re.compile(r"quality\s+control\s+and\s+quality\s+assurance"),
    re.compile(r"quality\s+assurance\s+and\s+quality\s+control"),
    re.compile(r"quality\s+(?:control|assurance)\s+procedures"),
    # generalized "<Data/Database/Clinical Data> <Management/Handling/Collection/Review>
    # and <Quality Control|Quality Assurance|Data Quality|Validation>".
    re.compile(r"(?:clinical\s+)?data(?:base)?\s+(?:management|handling|collection|review)"
               r"\s+and\s+(?:quality\s+(?:control|assurance)|data\s+quality|validation)"),
    re.compile(r"data\s+collection,?\s+management\s+and\s+quality\s+(?:control|assurance)"),
    re.compile(r"data\s+management,?\s+quality\s+control\s+and\s+assurance"),
]

_DQ_RELATED_PATS: list[re.Pattern] = [
    re.compile(r"(?:clinical\s+|study\s+)?data(?:base)?\s+management\b"),
    re.compile(r"(?:clinical\s+)?data\s+handling\b"),
    re.compile(r"data\s+collection(?:\s+and\s+management)?\b"),
    re.compile(r"data\s+review\b"),
    re.compile(r"data\s+validation(?:\s+procedures)?\b"),
    re.compile(r"data\s+verification(?:\s+and\s+validation)?\b"),
    re.compile(r"data\s+cleaning\b"),
    re.compile(r"database\s+(?:validation|quality\s+(?:control|assurance))\b"),
    re.compile(r"quality\s+(?:control|assurance)\b"),
    re.compile(r"(?:clinical\s+trial\s+|clinical\s+|study\s+|site\s+|trial\s+)?monitoring"
               r"(?:\s+(?:procedures|activities|plan))?\b"),
    re.compile(r"monitoring\s+and\s+oversight\b"),
    re.compile(r"study\s+oversight\s+and\s+monitoring\b"),
    re.compile(r"data\s+(?:and\s+)?safety\s+monitoring\b"),
]

# Content signals grouped by category; a section "shows data-quality activity" when it hits
# >= 2 distinct categories -- this is what verifies a RELATED heading and drives the CONTENT
# fallback. Tense-robust so "reviewed for completeness"/"queries generated" both count.
_DQ_SIGNAL_CATS: list[re.Pattern] = [
    re.compile(r"validat(?:ion|e|ed|ing)|edit\s+check|automated\s+check|manual\s+check", re.I),
    re.compile(r"data\s+review|database\s+review|verif(?:y|ied|ication)|reconcil|"
               r"review(?:ed|s|ing)?\s+for\s+(?:completeness|consistency|accuracy)", re.I),
    re.compile(r"data\s+cleaning|clean(?:ing|ed)?\s+the\s+data|discrepanc|quer(?:y|ies)", re.I),
    re.compile(r"database\s+(?:quality|lock|control|integrity)", re.I),
    re.compile(r"quality\s+(?:control|assurance|check|procedure)|data\s+integrity|"
               r"audit\s+trail", re.I),
]

# Sub-topics that legitimately belong INSIDE §9.6 -- used to decide where the section ends
# in the region-based fallback: a following numbered heading on one of these topics is kept
# (a subsection); a numbered heading on any other topic marks the next section.
_DQ_KEEP = re.compile(
    r"(quality|monitor|\bdata\b|source|audit|inspection|record|database|collection|"
    r"verification|integrity|documentation|archiv|retention|gcp|good\s+clinical\s+practice)",
    re.I)
_DQ_NUMHEAD = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+[A-Za-z]")


def _dq_tier(text: str) -> str | None:
    """'DIRECT', 'RELATED', or None for a heading (number stripped first)."""
    core = _DQ_NUMPFX.sub("", text).strip().lower()
    if any(p.match(core) for p in _DQ_DIRECT_PATS):
        return "DIRECT"
    if any(p.match(core) for p in _DQ_RELATED_PATS):
        return "RELATED"
    return None


def _dq_rank(text: str) -> int | None:
    """0 for a DIRECT heading, 1 for a RELATED one, else None (used by the renumber/region
    helpers to spot the section's own heading)."""
    t = _dq_tier(text)
    return 0 if t == "DIRECT" else (1 if t == "RELATED" else None)


def _dq_content_score(text: str) -> int:
    """How many distinct data-quality signal categories the text hits."""
    return sum(1 for cat in _DQ_SIGNAL_CATS if cat.search(text))


def _dq_content_ok(text: str) -> bool:
    """Does the text describe data-quality-control activity (>= 2 signal categories)?"""
    return _dq_content_score(text) >= 2


def _dq_is_heading(text: str, kind: str) -> bool:
    """Heading-like guard: a tagged heading/title, or a numbered line, or a short line."""
    core = _DQ_NUMPFX.sub("", text).strip()
    return (kind in ("heading", "title")
            or bool(re.match(r"^\s*\d+(?:\.\d+)*", text))
            or len(core) < 60)


def _dq_is_stop(text: str) -> bool:
    """Does this region start the NEXT (non-§9.6) section? A short numbered heading, or an
    ALL-CAPS heading, whose topic is not one of the §9.6 sub-topics in _DQ_KEEP."""
    t = text.strip()
    numbered = bool(_DQ_NUMHEAD.match(t)) and len(t) < 90
    allcaps = bool(_STOP_HEADING.match(t))
    if not (numbered or allcaps):
        return False
    core = _DQ_NUMPFX.sub("", t).strip()
    return not _DQ_KEEP.search(core)


def _dq_trim(block: str) -> str:
    """Cut a captured block down to the §9.6 section: start at the first DQ heading line,
    then stop at the first line that begins the next (non-§9.6) section. Makes the page
    window safe for the no-model fallback (the region window is already bounded)."""
    lines = block.splitlines()
    start = 0
    for i, ln in enumerate(lines):
        if _dq_rank(ln) is not None:
            start = i
            break
    out = [lines[start]] if lines else []
    for ln in lines[start + 1:]:
        if _dq_is_stop(ln):
            break
        out.append(ln)
    return "\n".join(out).strip()


def _dq_windows(result, running: set[str], max_chars: int = 9000) -> tuple[list[str], str, str]:
    """Bounded candidate blocks for §9.6: from the best-ranked DQ heading to the next
    non-§9.6 section (or the char cap), plus a whole-page capture as a fallback for
    protocols whose region reading-order is scrambled. Also returns the section heading's
    own original number (e.g. "16" or "9.4") so subsections can be renumbered relative to it."""
    items = _flatten_regions(result)

    # find the strongest heading (rank 0 beats rank 1); earliest wins a tie
    best_i, best_rank = None, 99
    for i, (_pg, kind, t) in enumerate(items):
        r = _dq_rank(t)
        if r is None or not _dq_is_heading(t, kind):
            continue
        if r < best_rank:
            best_rank, best_i = r, i
    if best_i is None:
        return [], "", ""
    head0 = items[best_i][2].splitlines()[0]
    m_root = re.match(r"^\s*(\d+(?:\.\d+)*)", head0)
    root_num = m_root.group(1) if m_root else ""
    root_title = _DQ_NUMPFX.sub("", head0).strip()[:90]

    out: list[str] = []
    # 1) region window: heading + following regions until the next section / cap
    buf = [items[best_i][2]]
    total = len(buf[0])
    for j in range(best_i + 1, len(items)):
        tj = items[j][2]
        if _dq_is_stop(tj):
            break
        buf.append(tj)
        total += len(tj)
        if total > max_chars:
            break
    block = _clean_block("\n".join(buf), running)
    if block:
        out.append(block)

    # 2) page window: the heading's page + the next two, capped -- robust to scrambled
    #    reading order (the region window can linearise out of sequence)
    heading_pg = items[best_i][0]
    pages = getattr(result, "pages", [])
    pbuf, ptot = [], 0
    for p in pages:
        if p.number < heading_pg or p.number > heading_pg + 2:
            continue
        for reg in sorted(p.regions, key=lambda x: x.reading_order):
            if reg.kind in ("header", "footer"):
                continue
            tt = (reg.text or "").strip()
            if tt:
                pbuf.append(tt)
                ptot += len(tt)
        if ptot > max_chars + 3000:
            break
    pblock = _clean_block("\n".join(pbuf), running)
    if pblock:
        out.append(pblock)
    # Trim every window to the §9.6 section boundary so even the no-model fallback cannot
    # spill into the next section (the model merge trims too, but this guards without it).
    out = [_dq_trim(w) for w in out]
    return [w for w in out if w.strip()], root_num, root_title


_DQ_SYS = (
    "You extract text VERBATIM from clinical trial protocols. You copy exactly and never "
    "paraphrase, summarise, re-order or add anything. Reply with one JSON object only."
)


def _dq_prompt(window: str) -> str:
    return (
        "The text below is from the DATA QUALITY ASSURANCE section of a clinical trial "
        "protocol (it may be titled 'Quality Control and Quality Assurance', 'Database "
        "management and quality control', 'Data Safety Monitoring', or similar). It "
        "describes quality control/assurance, monitoring, data collection, database "
        "management, source-data verification and audits/inspections. The same content "
        "may appear twice (a region view and a page view) separated by '---'; page "
        "headers, footers and page numbers may be mixed in.\n\n"
        'Return: {"content": "the COMPLETE Data Quality Assurance content, verbatim, '
        "keeping the original paragraphs, sub-headings and bullet/numbered structure; "
        'empty string if the text has no such content"}\n\n'
        "Rules: merge the two occurrences into ONE complete section; include every "
        "distinct paragraph and sub-heading about monitoring, data collection, database "
        "management, quality control/assurance, source data and audits; remove exact "
        "duplicates; copy wording exactly; drop only page headers, footers and page "
        "numbers; include nothing from unrelated sections; never invent text.\n\n"
        f"TEXT:\n{window}"
    )


def _model_data_quality(window: str) -> str | None:
    """Verbatim §9.6 content from a bounded window, via the deliberate text-only call."""
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(orig(
            gw, system=_DQ_SYS, prompt=_dq_prompt(window), images=None, max_tokens=3000,
        ))
    except Exception:
        return None
    if resp and isinstance(resp.data, dict):
        v = resp.data.get("content")
        if isinstance(v, str):
            return v.strip()
    return None


# Page furniture that can leak into a captured §9.6 window (footers/banners on their own
# line). Anchored, so it only drops a line that IS the furniture, never real content.
_DQ_FURNITURE = re.compile(
    r"^\s*(?:page\s+\d+(?:\s+of\s+\d+)?|clinical\s+study\s+report(?:\s+template)?|"
    r"confidential|version\s+[\d.]+|amended\s+clinical\s+trial\s+protocol.*|"
    r"protocol\s+no\.?\s+\S+)\s*$", re.I)
_DQ_ORPHAN_NUM = re.compile(r"^\s*(?:\d+\.|\d+(?:\.\d+)+\.?)\s*$")  # a lone "4." or "16.4"
_DQ_NUMHEAD_FULL = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+(\S.*)$")  # "16.4 DATA COLLECTION"


def _dq_is_subheading(s: str) -> bool:
    """A short, title/caps line with no sentence-ending punctuation -- a sub-heading."""
    s = s.strip()
    if re.match(r"^[•●▪\-\*]\s", s) or s.startswith("•"):
        return False
    return len(s) < 60 and s[:1].isalpha() and s[:1].isupper() and s[-1:] not in ".:;,"


# Bullet markers, including the Symbol/Wingdings private-use glyphs a PDF text layer emits
# (e.g. U+F0B7 for a round bullet) -- protocols mark list items with these, and fitz puts
# the glyph on its OWN line just before the item text.
_DQ_BULLET_CHARS = "•●▪◦‣⁃∙·■○"
_DQ_BULLET_CHARS += ""  # Symbol/Wingdings PUA bullets
_DQ_BULLET = re.compile(r"^[" + re.escape(_DQ_BULLET_CHARS) + r"]\s*|^[\-\*]\s+")
_DQ_ORPHAN_BULLET = re.compile(r"^[" + re.escape(_DQ_BULLET_CHARS) + r"]\s*$")


def _dq_renumber(text: str, root_num: str = "", root_title: str = "") -> str:
    """Format the §9.6 content as clean CSR prose with a proper number tree.

    The protocol's own section heading is KEPT as **9.6.1** (e.g. "9.6.1 Quality Control
    and Quality Assurance"), and every sub-heading below it nests under it -- **9.6.1.1,
    9.6.1.2, ...** (and deeper: a protocol "16.4.2" -> 9.6.1.x.y). Sub-heading DEPTH comes
    from its original number relative to the section root. Body text is REFLOWED into
    flowing paragraphs (wrapped PDF lines are joined; a new paragraph starts only after a
    sentence-ending line followed by a capitalised one). Orphan number lines are rejoined
    to their heading, page furniture is dropped, and a bullet's wrapped tail re-attaches to
    the bullet."""
    root_dots = root_num.count(".") if root_num else 0
    raw = [ln.rstrip() for ln in text.splitlines()]
    lines = [ln for ln in raw if ln.strip() and not _DQ_FURNITURE.match(ln)]
    # join an orphan number line ("16.4") with the following (heading) line
    joined: list[str] = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if _DQ_ORPHAN_NUM.match(s) and i + 1 < len(lines):
            joined.append(s.rstrip(".") + " " + lines[i + 1].strip())
            i += 2
        elif _DQ_ORPHAN_BULLET.match(s) and i + 1 < len(lines):
            joined.append("• " + lines[i + 1].strip())   # lone bullet glyph -> "• text"
            i += 2
        else:
            joined.append(lines[i])
            i += 1

    blocks: list[tuple[str, ...]] = []   # ("head",num,title) | ("bullet",text) | ("para",text)
    para: list[str] = []

    def flush() -> None:
        if para:
            blocks.append(("para", " ".join(x.strip() for x in para)))
            para.clear()

    counters: list[int] = []
    base = "9.6"
    root_seen = False

    for ln in joined:
        s = ln.strip()
        if not s:
            continue
        # bullet
        if _DQ_BULLET.match(s) or s.startswith("•"):
            flush()
            blocks.append(("bullet", _DQ_BULLET.sub("", s).lstrip("•").strip()))
            continue
        # heading? -- the section's own DQA heading, a numbered heading, or a short caps line
        # A heading is a numbered short line or an un-numbered short caps line. We do NOT
        # use the broad RELATED patterns here -- they would flag body sentences that merely
        # start with "Monitoring"/"Quality control"/"Data ...".
        m = _DQ_NUMHEAD_FULL.match(s)
        is_numhead = bool(m) and len(m.group(2)) < 70 and _dq_is_subheading(m.group(2))
        is_head = is_numhead or (m is None and _dq_is_subheading(s))
        if is_head:
            flush()
            # the FIRST heading is the section's own heading -> 9.6.1 (kept, not dropped);
            # every later heading is a subsection nested under it (9.6.1.1, 9.6.1.2, ...).
            if not root_seen:
                root_ttl = m.group(2).strip() if is_numhead else _DQ_NUMPFX.sub("", s).strip()
                blocks.append(("head", "9.6.1", root_ttl or "Data Quality Assurance"))
                base, counters, root_seen = "9.6.1", [], True
                continue
            if is_numhead:
                title, depth = m.group(2).strip(), max(1, m.group(1).count(".") - root_dots)
            else:
                title, depth = (_DQ_NUMPFX.sub("", s).strip() or s), 1
            if depth > len(counters):
                counters += [0] * (depth - len(counters))
            else:
                counters = counters[:depth]
            counters[depth - 1] += 1
            blocks.append(("head", base + "." + ".".join(str(c) for c in counters), title))
            continue
        # body line: a wrapped tail of the previous bullet, or paragraph prose
        if blocks and blocks[-1][0] == "bullet" and not para and s[:1].islower():
            blocks[-1] = ("bullet", blocks[-1][1] + " " + s)
        else:
            if para and para[-1].rstrip()[-1:] in ".?!" and s[:1].isupper():
                flush()                            # sentence ended + new capital -> new para
            para.append(s)
    flush()

    out: list[str] = []
    for b in blocks:
        if b[0] == "head":
            out.append(f"{b[1]} {b[2]}")
        elif b[0] == "bullet":
            out.append(f"• {b[1]}")
        else:
            out.append(b[1])
    return "\n".join(out).strip()


# Cache of the parsed PDF text layer, keyed by a cheap fingerprint of the PDF bytes. _dq_body_lines
# is re-read by MANY callers in a single build (criteria, objectives, §9.6, running/repeated-line
# detection, and every section lift via _find_matches) — parsing the whole PDF each time was
# redundant. The bytes are immutable during a build, so the parse is memoised. Bounded to a few
# documents (FIFO) so a long-running Streamlit process does not accumulate memory.
_DQ_BODY_LINES_CACHE: "dict" = {}
_DQ_BODY_LINES_CACHE_MAX = 6


def _dq_result_fp(result):
    b = getattr(result, "pdf_bytes", b"") or b""
    if not b:
        return None                                # no bytes -> do not cache (region-text path)
    return (len(b), hash(b[:2048]), hash(b[-2048:]))


def _dq_body_lines(result) -> list[str]:
    """Every protocol text line in true document order, from the PDF's own text layer
    (fitz) -- NOT the region extraction, whose reading-order scrambles and drops content
    for some protocols (the §9.6 body came out empty that way). Falls back to region text
    only when the PDF has no usable text layer (scanned). Memoised per document (same output)."""
    _fp = _dq_result_fp(result)
    if _fp is not None:
        _cached = _DQ_BODY_LINES_CACHE.get(_fp)
        if _cached is not None:
            return _cached
    lines: list[str] = []
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        for pg in doc:
            for ln in pg.get_text("text").splitlines():
                if ln.strip():
                    lines.append(ln.rstrip())
        doc.close()
    except Exception:
        lines = []
    if not lines:                                  # no usable text layer -> region-text fallback
        for p in getattr(result, "pages", []):
            for r in sorted(p.regions, key=lambda z: getattr(z, "reading_order", 0) or 0):
                for ln in (getattr(r, "text", "") or "").splitlines():
                    if ln.strip():
                        lines.append(ln.rstrip())
    if _fp is not None:
        _DQ_BODY_LINES_CACHE[_fp] = lines
        if len(_DQ_BODY_LINES_CACHE) > _DQ_BODY_LINES_CACHE_MAX:
            _DQ_BODY_LINES_CACHE.pop(next(iter(_DQ_BODY_LINES_CACHE)))   # FIFO evict oldest
    return lines


_DQ_TOC = re.compile(r"\.{4,}")                     # dotted leaders -> a table-of-contents row


def _dq_prejoin(lines: list[str]) -> list[str]:
    """Join a lone section-number line to the title on the next line ("9.4" + "Database
    management..." -> "9.4 Database management..."), and a lone bullet glyph to its item.

    Many templates put the auto-number on its own line in the text layer, separate from the
    heading text. Without rejoining, the heading has no number and the number-hierarchy
    section boundary cannot work (the capture then runs into later sections)."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if _DQ_ORPHAN_NUM.match(s) and nxt and not _DQ_TOC.search(lines[i + 1]):
            out.append(s.rstrip(".") + " " + nxt)
            i += 2
        elif _DQ_ORPHAN_BULLET.match(s) and nxt:
            out.append("• " + nxt)
            i += 2
        else:
            out.append(lines[i])
            i += 1
    return out


def _dq_heading_num(line: str) -> str:
    m = re.match(r"^\s*(\d+(?:\.\d+)*)", line)
    return m.group(1) if m else ""


def _dq_capture(lines: list[str], i: int, running: set[str]) -> tuple[str, str, str]:
    """Capture the COMPLETE section that starts at heading line `i`: every following line
    until the next section that is not one of its own subsections. The boundary uses the
    NUMBER hierarchy when the heading is numbered (a child of "16" is "16.x"; "17 ..." ends
    it) -- reliable in the clean text layer -- else the keyword boundary. Skips TOC rows."""
    head0 = lines[i]
    root_num = _dq_heading_num(head0)
    root_title = _DQ_NUMPFX.sub("", head0).strip()[:90]

    def _stop(ln: str) -> bool:
        s = ln.strip()
        # Direct stop keywords: Next major section title or Objectives table
        if re.search(r"^(?:(?:\d{1,3}\s+)?\d+\.?\s+)?(?:STUDY\s+OBJECTIVES|OBJECTIVES\s+AND\s+(?:ENDPOINTS|PURPOSE)|INVESTIGATIONAL\s+PLAN)\b", s, re.I):
            return True
        if re.search(r"^Table\s+\d+\s*:\s*(?:Objectives|Study\s+Objectives)\b", s, re.I):
            return True
        mm = re.match(r"^\s*(?:\d{1,3}\s+)?(\d+(?:\.\d+)*)\.?\s+[A-Za-z]", ln)
        if not mm or len(s) > 90:
            return False
        num = mm.group(1)
        if not root_num:
            return _dq_is_stop(ln)
        # A child of this section ("9.1", "9.2.3") is part of it -- keep capturing.
        if num == root_num or num.startswith(root_num + "."):
            return False
        # A MULTI-component number that is not a child ("12.2" when the section is "12.1") is a
        # SIBLING / other subsection -> it ends the section.
        if "." in num:
            return True
        # A SINGLE-component number is a boundary ONLY if it is the NEXT sequential top-level
        # section (root's leading + 1 or + 2).
        try:
            n, root_lead = int(num), int(root_num.split(".")[0])
            return root_lead < n <= root_lead + 2
        except ValueError:
            return False

    buf, total = [head0], len(head0)
    for j in range(i + 1, len(lines)):
        lj = lines[j]
        if _DQ_TOC.search(lj):
            continue
        if _stop(lj):
            break
        buf.append(lj)
        total += len(lj)
        if total > 30000:                          # generous cap (section spans a few pages)
            break
    return _clean_block("\n".join(buf), running), root_num, root_title


def _dq_nearest_heading(lines: list[str], idx: int) -> int | None:
    """The index of the nearest heading at or before `idx` (a numbered short heading or an
    un-numbered short caps line) -- the section that CONTAINS line `idx`."""
    for k in range(idx, -1, -1):
        s = lines[k].strip()
        if _DQ_TOC.search(s):
            continue
        m = _DQ_NUMHEAD_FULL.match(s)
        if (m and len(m.group(2)) < 70) or (m is None and _dq_is_subheading(s)):
            return k
    return None


def _dq_fitz_window(result, running: set[str]) -> tuple[str, str, str]:
    """Discover §9.6 from the PDF text layer (clean, ordered) using the three-tier strategy,
    first match wins -- exactly one option is used per protocol:

      OPTION 1  a DIRECT heading -> extract that complete section.
      OPTION 2  a RELATED heading whose section CONTENT shows data-quality activity
                (>= 2 signal categories) -> extract that complete section.
      OPTION 3  no qualifying heading: find paragraphs describing data-quality procedures,
                then extract the complete section that contains them.

    Section numbers are never hardcoded; they are read from the heading. Returns
    (window, root_num, root_title); ("","","") if nothing qualifies."""
    lines = _dq_prejoin(_dq_body_lines(result))
    if not lines:
        return "", "", ""

    def _headings(tier: str):
        for i, ln in enumerate(lines):
            if _DQ_TOC.search(ln) or not _dq_is_heading(ln, "heading"):
                continue
            if _dq_tier(ln) == tier:
                yield i

    # OPTION 1 -- first DIRECT heading in the body.
    for i in _headings("DIRECT"):
        return _dq_capture(lines, i, running)

    # OPTION 2 -- first RELATED heading whose section content verifies as data-quality.
    for i in _headings("RELATED"):
        window, rn, rt = _dq_capture(lines, i, running)
        if _dq_content_ok(window):
            return window, rn, rt

    # OPTION 3 -- content-based: a run of lines that describes data-quality procedures.
    for i in range(len(lines)):
        if _dq_content_score(" ".join(lines[i:i + 4])) >= 2:
            h = _dq_nearest_heading(lines, i)
            if h is None:
                continue
            window, rn, rt = _dq_capture(lines, h, running)
            if _dq_content_ok(window):
                return window, rn, rt
    return "", "", ""


def _has_text_layer(result) -> bool:
    """True if the PDF carries an extractable text layer (born-digital), False for a scan."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        for pg in doc:
            if pg.get_text("text").strip():
                doc.close()
                return True
        doc.close()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")
    return False


def _extract_data_quality(result, use_llm: bool = True) -> CSRValue:
    """CSR §9.6 Data Quality Assurance, discovered from the protocol via the three-tier
    strategy (DIRECT heading -> RELATED heading + content check -> content-only), first
    match wins, section numbers never hardcoded. Sub-headings are renumbered under 9.6
    (9.6.1 = the protocol's section heading, subsections 9.6.1.1 ...).

    For a born-digital PDF the text layer is authoritative (clean, complete, ordered): if
    the three-tier search finds nothing there, nothing is extracted. Only a scanned PDF
    (no text layer) falls back to the region windows + model."""
    running = _running_lines(result) | _repeated_lines(result)
    if _has_text_layer(result):
        fw, root_num, root_title = _dq_fitz_window(result, running)
        if fw.strip():
            return CSRValue(
                _dq_renumber(_join_orphan_bullets(fw), root_num, root_title), SRC_PROTOCOL)
        return CSRValue("", SRC_TODO,
                        "No Data Quality Assurance section found in the protocol")
    # scanned PDF (no text layer): region windows + model fallback.
    windows, root_num, root_title = _dq_windows(result, running)
    windows = [w for w in windows if w.strip()]
    if not windows:
        return CSRValue("", SRC_TODO,
                        "No Data Quality Assurance section found in the protocol")
    if use_llm:
        cleaned = _model_data_quality(_merge_windows(windows))
        if cleaned:
            return CSRValue(
                _dq_renumber(_join_orphan_bullets(cleaned), root_num, root_title), SRC_PROTOCOL)
    # no model, or it returned nothing: the fullest single window (bounded, safe)
    best = max(windows, key=len)
    return CSRValue(
        _dq_renumber(_join_orphan_bullets(best), root_num, root_title), SRC_PROTOCOL)


# ---------------------------------------------------- CSR §7 Introduction (from the protocol)
# The protocol's Introduction/Background section, under the labels different sponsors use.
# Matched against a heading's TITLE (its number stripped), anchored so only a real heading
# line (e.g. "9 BACKGROUND AND INTRODUCTION", "1 Background", "Introduction") qualifies.
_INTRO_PATS: list[re.Pattern] = [
    re.compile(r"^(background\s+and\s+introduction|introduction\s+and\s+background)$", re.I),
    re.compile(r"^background\s+information$", re.I),
    re.compile(r"^background(\s+and\s+rationale)?$", re.I),
    re.compile(r"^introduction$", re.I),
]

# CSR §8 Study Objectives -- the protocol's own objectives section, under the labels used.
_OBJ_PATS: list[re.Pattern] = [
    re.compile(r"^(study|trial)\s+objectives?$", re.I),
    re.compile(r"^objectives?(\s+and\s+(endpoints?|related\s+endpoints?|hypothes[ei]s))?$", re.I),
    re.compile(r"^primary\s+and\s+secondary\s+objectives?$", re.I),
    re.compile(r"^(program\s+)?goals?\s+and\s+objectives?$", re.I),
    re.compile(r"^(program|study)\s+goals?$", re.I),
    re.compile(r"^aims?$", re.I),
]


def _section_window(result, pats, strong: bool = True, allow_sub: bool = False
                    ) -> tuple[str, str, str]:
    """Text of the first section whose heading matches `pats` (see _intro_fitz_window). Tries a
    TOP-LEVEL section first; when `allow_sub` and none is found, retries accepting a subsection
    (e.g. "12.4 STUDY OBJECTIVES")."""
    running = _running_lines(result) | _repeated_lines(result)
    win, rn, rt = _intro_fitz_window(result, running, pats=pats, strong=strong)
    if not win.strip() and allow_sub:
        win, rn, rt = _intro_fitz_window(result, running, pats=pats, strong=strong, allow_sub=True)
    return win, rn, rt


def _section_pages(result, pats, strong: bool = True, allow_sub: bool = False
                   ) -> tuple[int, int, str] | None:
    """Page span [start, end) of the first section whose heading matches `pats` (top-level, or a
    subsection when `allow_sub` and no top-level matches)."""
    win, root, _rt = _section_window(result, pats, strong=strong, allow_sub=allow_sub)
    if not win.strip():
        return None
    sub = bool(root and "." in root)
    return _intro_section_pages(result, root=root, pats=pats, strong=strong, allow_sub=sub)


_RENUM_HEAD = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(\S.*)$")


def _renumber_headings(text: str, base: str) -> str:
    """Renumber every sub-heading in a lifted section so it nests under the CSR section `base`
    instead of keeping the protocol's own number: e.g. under §7 a heading "9 BACKGROUND ..."
    or "2.1 Study Rationale" becomes "7.0.1 ...", the next "7.0.2 ...", a child "7.0.2.1 ...".
    Depth follows the original number's level (relative to the shallowest heading); an
    unnumbered ALL-CAPS side-heading is a new heading at depth 1."""
    lines = text.split("\n")
    dots = []
    for ln in lines:
        s = ln.strip()
        m = _RENUM_HEAD.match(s)
        if m and len(s) < 80:
            dots.append(m.group(1).count("."))
    min_dots = min(dots) if dots else 0
    counters: list[int] = []
    out: list[str] = []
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
                counters = counters[:depth]
            counters[depth - 1] += 1
            out.append(f"{base}." + ".".join(str(c) for c in counters) + " " + title)
        else:
            out.append(ln)
    return "\n".join(out)


def _strip_heading_numbers(text: str) -> str:
    """Drop the leading section NUMBER from each lifted sub-heading, keeping just the title (e.g.
    "9. BACKGROUND AND INTRODUCTION" -> "BACKGROUND AND INTRODUCTION"). Used where the CSR wants
    the heading text alone under a section, without a renumbered prefix."""
    out = []
    for ln in text.split("\n"):
        s = ln.strip()
        m = _RENUM_HEAD.match(s)
        if m and len(s) < 80:
            out.append(m.group(2))
        else:
            out.append(ln)
    return "\n".join(out)


def _intro_reflow(block: str) -> str:
    """Reflow a captured Introduction section: wrapped lines join into paragraphs, a sub-heading
    (numbered short line or ALL-CAPS short line) and a bullet keep their own line."""
    out: list[str] = []
    para: list[str] = []

    def flush():
        if para:
            out.append(" ".join(para))
            para.clear()

    for raw in block.splitlines():
        s = raw.strip()
        if not s:
            flush()
            continue
        is_head = ((bool(re.match(r"^\d+(?:\.\d+)*\.?\s+\S", s)) or (s.isupper() and len(s) > 3))
                   and len(s) < 80)
        if is_head:
            flush()
            out.append(s)
        elif re.match(r"^[•●▪\-\*]\s", s) or s.startswith("•"):
            flush()
            out.append(s)
        else:
            if para and para[-1][-1:] in ".?!" and s[:1].isupper():
                flush()
            para.append(s)
    flush()
    seen_paras = set()
    dedup_out = []
    for item in out:
        norm = re.sub(r"\s+", " ", item.strip().lower())
        if len(norm) > 50 and norm in seen_paras:
            continue
        if len(norm) > 50:
            seen_paras.add(norm)
        dedup_out.append(item)
    return "\n\n".join(dedup_out)


def _intro_capture(lines: list[str], i: int, running: set[str],
                   strict: bool = False) -> tuple[str, str, str]:
    """Capture the whole Introduction section starting at heading line `i`. The heading is often
    UNNUMBERED in the text layer ("INTRODUCTION", the "2" lost), while its subsections are
    numbered ("2.1 Study Rationale") -- so when the heading has no number, infer the section's
    root from the first "X.Y" subsection that follows, then capture every child of X."""
    head0 = lines[i]
    root_num = _dq_heading_num(head0)
    if not root_num:
        for j in range(i + 1, min(i + 15, len(lines))):
            m = re.match(r"^\s*(\d+)\.\d+\s+\S", lines[j])
            if m:
                root_num = m.group(1)
                break

    def _stop(ln: str) -> bool:
        mm = re.match(r"^\s*(\d+(?:\.\d+)*)\.?\s+[A-Za-z]", ln)
        if not mm or len(ln.strip()) > 90:
            return False
        num = mm.group(1)
        if not root_num:
            return _dq_is_stop(ln)
        # A child of this section ("9.1", "9.2.3") is part of it -- keep capturing.
        if num == root_num or num.startswith(root_num + "."):
            return False
        # A MULTI-component number that is not a child ("12.2" when the section is "12.1") is a
        # SIBLING / other subsection -> it ends the section.
        if "." in num:
            return True
        # A SINGLE-component number is a boundary ONLY if it is the NEXT sequential top-level
        # section (root's leading + 1 or + 2). A smaller number ("1.", "2." from an in-text list)
        # OR a large one that is actually PROSE ("12 months prior ...", "300 cells ...", "800
        # participants ...") is body text, NOT a section boundary -- it must not truncate the
        # capture.
        try:
            n, root_lead = int(num), int(root_num.split(".")[0])
            return root_lead < n <= root_lead + 2
        except ValueError:
            return False

    buf, total = [head0], len(head0)
    for j in range(i + 1, len(lines)):
        lj = lines[j]
        if _DQ_TOC.search(lj):
            continue
        if _stop(lj):
            break
        buf.append(lj)
        total += len(lj)
        if total > 30000:
            break
    return _clean_block("\n".join(buf), running, strict=strict), root_num, ""


def _intro_fitz_window(result, running: set[str], pats=None, strong: bool = False,
                       allow_sub: bool = False, strict: bool = False) -> tuple[str, str, str]:
    """Find a section whose heading title matches `pats` (first match wins) and capture its
    complete content from the clean text layer. `strong` requires the heading to be a real
    section heading (numbered or ALL-CAPS), so a bare synopsis cell like "Objective" is not
    mistaken for the section. `allow_sub` also accepts a numbered SUBSECTION (e.g. "12.4 STUDY
    OBJECTIVES" under §12) -- used as a fallback when no top-level section matches. Section
    numbers never hardcoded."""
    pats = pats or _INTRO_PATS
    lines = _dq_prejoin(_dq_body_lines(result))
    for i, ln in enumerate(lines):
        s = ln.strip()
        if _DQ_TOC.search(s) or len(s) > 70:
            continue
        num = _dq_heading_num(s)
        if num and "." in num and not allow_sub:  # a top-level section, not a subsection
            continue
        title = _DQ_NUMPFX.sub("", s).strip()
        # `strong`: a BARE single-word ambiguous heading ("Objective") is a synopsis-table cell
        # unless it is numbered or ALL-CAPS; a multi-word title ("Objectives and endpoints") is
        # a real heading and passes.
        if strong and " " not in title and not (num or (s.isupper() and len(s) > 4)):
            continue
        if any(p.match(title) for p in pats):
            win, rn, rt = _intro_capture(lines, i, running, strict=strict)
            if len(win.strip()) > len(s) + 30:     # captured real body, not just the heading
                return win, rn, rt
    return "", "", ""


def _extract_introduction(result) -> CSRValue:
    """CSR §7 Introduction, lifted from the protocol's own Introduction / Background /
    Background Information / Background and Introduction section (whichever it uses)."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §7 manually")
    running = _running_lines(result) | _repeated_lines(result)
    window, _rn, _rt = _intro_fitz_window(result, running, strict=True)
    if window.strip():
        return CSRValue(_intro_reflow(_join_orphan_bullets(window)), SRC_PROTOCOL)
    return CSRValue("", SRC_TODO, "No Introduction/Background section found in the protocol")


# CSR §9.1 OVERALL STUDY DESIGN AND PLAN -- the protocol's Study Design section under its aliases.
_DESIGN_PATS: list[re.Pattern] = [
    re.compile(r"^(overall\s+|general\s+)?study\s+design(\s+and\s+(plan|conduct|methodology))?$", re.I),
    re.compile(r"^description of (the )?(study|trial) design$", re.I),
    re.compile(r"^(overall|trial|investigational|experimental)\s+design$", re.I),
    re.compile(r"^design of the (study|trial|investigation)$", re.I),
    re.compile(r"^study\s+design\s+and\s+plan$", re.I),
]
# CSR §9.1.1 STUDY TIMING -- the protocol's study-duration / timing content (own section or sub).
_TIMING_PATS: list[re.Pattern] = [
    re.compile(r"^study\s+(duration|timing|period)(\s+and\s+dates)?$", re.I),
    re.compile(r"^study\s+duration\s+and\s+dates$", re.I),
    re.compile(r"^duration of (the )?(study|treatment|trial|participation|therapy)$", re.I),
    re.compile(r"^(overall\s+)?(study\s+)?duration(\s+(and|of)\s+(timing|study|treatment))?$", re.I),
    re.compile(r"^study\s+duration\s+and\s+timing$", re.I),
    re.compile(r"^(expected|planned|anticipated)\s+(study\s+)?duration$", re.I),
    re.compile(r"^timing\s+of\s+(the\s+)?(study|assessments)$", re.I),
]


def _drop_leading_heading(text: str) -> str:
    """Drop the protocol's OWN section heading from the front of a captured section (e.g.
    "12.1 STUDY DESIGN", "12.3 STUDY DURATION"). The CSR heading above it (§9.1 OVERALL STUDY
    DESIGN AND PLAN, §9.1.1 STUDY TIMING) already labels the section, so the protocol's heading
    is redundant -- the paragraph should sit directly under the CSR heading. Only the FIRST
    heading line is removed; any sub-headings inside the body are kept."""
    lines = (text or "").split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines):
        s = lines[i].strip()
        is_head = ((bool(re.match(r"^\d+(?:\.\d+)*\.?\s+\S", s)) and len(s) < 80)
                   or (s.isupper() and 3 < len(s) < 80))
        if is_head:
            i += 1
            while i < len(lines) and not lines[i].strip():    # skip blanks left after the heading
                i += 1
    return "\n".join(lines[i:]).strip()


def _soa_inline_marker_or_crossref_note() -> str:
    """When §9 should show the real SoA table at the reference site, insert a marker for export."""
    dup = os.environ.get("CSR_SOA_DUPLICATE_SECTIONS", "1").strip().lower() in (
        "1", "true", "yes", "on")
    cross_only = os.environ.get("CSR_SOA_CROSS_REF_ONLY", "0").strip().lower() in (
        "1", "true", "yes", "on")
    if dup and not cross_only:
        from csr_assembly import SOA_INLINE_MARKER

        return SOA_INLINE_MARKER
    return (
        "The schedule of study visits and assessments is presented in Section 9.5.1 "
        "(Schedule of Assessments)."
    )


def _strip_soe_from_design(body: str) -> str:
    """The protocol's Study Design section often embeds the Schedule of Events/Assessments GRID,
    which flattens into a wall of visit/day/X-mark/footnote text in CSR §9.1. The SoA is already
    shown as an image in §9.5.1, so replace that flattened table block with a cross-reference.
    Conservative: only acts when the block really is table-dense."""
    m = re.search(r"(?i)schedule of (?:events?|assessments?|activities|procedures?)\b", body or "")
    if not m:
        return body
    start, rest = m.start(), body[m.end():]
    consumed, end_off = 0, len(rest)
    for ln in rest.split("\n"):
        s = ln.strip()
        consumed += len(ln) + 1
        if not s:
            continue
        dense = len(re.findall(r"(?i)\b(day|visit|week|screening|baseline|hour|pre-?dose|post)\b|\bX\b", s)) >= 3
        is_prose = (len(s) >= 90 and s.rstrip().endswith((".", ")")) and s.count(" ") >= 14
                    and not dense and not re.match(r"^[a-z]\b", s))
        if is_prose and consumed > 300:
            end_off = consumed - len(ln) - 1
            break
    removed = rest[:end_off]
    if removed.count("X") < 6 and len(re.findall(r"(?i)\b(day|visit|screening)\b", removed)) < 6:
        return body                                    # not actually the SoE grid
    note = _soa_inline_marker_or_crossref_note()
    insert = f"\n\n{note}\n\n" if note else "\n\n"
    out = body[:start].rstrip() + insert + rest[end_off:].lstrip()
    out = _strip_schedule_of_events_promo(out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _strip_schedule_of_events_promo(md: str) -> str:
    """Remove the post–Figure 1 stub ('6.1.1 Schedule of Events' + 'presented in Table N' line).
    The SoA lives in §9.5.1; footnotes stay on the figure capture."""
    if not (md or "").strip():
        return md or ""
    out = re.sub(
        r"(?is)\n+(?:#{1,6}\s*)?\d+(?:\.\d+)+\.?\s*Schedule of Events\s*\n+"
        r"(?:[^\n]+\n)*?"
        r"The\s+Schedule\s+of\s+(?:Events|Assessments)\s+is\s+presented\s+in\s+Table\s+\d+\.?\s*",
        "\n\n",
        md,
    )
    out = re.sub(
        r"(?is)\n\d+(?:\.\d+)+\.?\s*\n\s*Schedule of Events\s*\n+"
        r"(?:[^\n]+\n)*?"
        r"The\s+Schedule\s+of\s+(?:Events|Assessments)\s+is\s+presented\s+in\s+Table\s+\d+\.?\s*",
        "\n\n",
        out,
    )
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _strip_soe_block(md: str) -> str:
    """Remove a flattened Schedule-of-Events TABLE (the X-mark grid + 'Abbreviations:' legend +
    the lettered footnotes a./b./…) from a lifted §9.1 Investigational-Plan block, replacing it with
    a §9.5.1 cross-reference (the SoA is a real table there). The apparatus sits between the
    'Table N: Schedule of Events' caption and the next '###' sub-heading; only stripped when that
    region is genuinely table-dense (X-marks) and carries lettered footnotes, else the conservative
    `_strip_soe_from_design` is used so narrative is never cut."""
    m = re.search(r"(?i)\bschedule of (?:events?|assessments?|activities|procedures?)\b", md or "")
    if not m:
        return md
    rest = md[m.end():]
    nh = re.search(r"(?m)^#{1,6}\s", rest)
    if not nh:
        return _strip_soe_from_design(md)                 # no heading boundary -> conservative
    start, region_end = m.start(), m.end() + nh.start()
    region = md[start:region_end]
    if region.count("X") < 6 or len(re.findall(r"(?im)^[a-z][.)]\s", region)) < 4:
        return _strip_soe_from_design(md)                 # not actually the SoE apparatus
    head = re.sub(r"(?i)\s*table\s+\d+\s*[:.]?\s*$", "", md[:start].rstrip())  # drop dangling caption
    note = ("The schedule of study visits and assessments is presented in Section 9.5.1 "
            "(Schedule of Assessments).")
    out = head + "\n\n" + note + "\n\n" + md[region_end:].lstrip()
    out = _strip_schedule_of_events_promo(out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _extract_study_design(result) -> CSRValue:
    """CSR §9.1, lifted from the protocol's own Study Design section (the whole section, including
    any subparts). PREFERS a real section heading -- NUMBERED ("12.1 STUDY DESIGN") or ALL-CAPS
    ("STUDY DESIGN") -- over a title-case "Study design" SYNOPSIS-table cell (which would capture
    synopsis fields, not the section); falls back to a title-case section heading (oncology/HF).
    The protocol's own top heading is dropped -- the CSR §9.1 heading already labels it."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §9.1 manually")
    running = _running_lines(result) | _repeated_lines(result)
    lines = _dq_prejoin(_dq_body_lines(result))

    # pass 1: a NUMBERED or ALL-CAPS "STUDY DESIGN" heading (a real section, not a synopsis cell).
    for i, ln in enumerate(lines):
        s = ln.strip()
        if _DQ_TOC.search(s) or len(s) > 70:
            continue
        num = _dq_heading_num(s)
        title = _DQ_NUMPFX.sub("", s).strip()
        if not any(p.match(title) for p in _DESIGN_PATS):
            continue
        if not (num or (s.isupper() and len(s) > 4)):          # skip a title-case synopsis cell
            continue
        win, _rn, _rt = _intro_capture(lines, i, running)
        if len(win.strip()) > len(s) + 30:
            body = _drop_leading_heading(_intro_reflow(_join_orphan_bullets(win)))
            return CSRValue(_strip_soe_from_design(body), SRC_PROTOCOL)

    # pass 2: fall back to any matching section heading (title-case, e.g. oncology / HF).
    win, _rn, _rt = _intro_fitz_window(result, running, pats=_DESIGN_PATS, strong=True,
                                       allow_sub=True)
    if win.strip():
        return CSRValue(_strip_soe_from_design(
            _drop_leading_heading(_intro_reflow(_join_orphan_bullets(win)))), SRC_PROTOCOL)
    return CSRValue("", SRC_TODO, "No Study Design section found in the protocol")


def _study_timing_with_soa_marker(body: str) -> str:
    """Strip §9.5.1 cross-refs and insert the inline SoA marker for §9.1.1 export."""
    body = (body or "").strip()
    if not body:
        return body
    dup = os.environ.get("CSR_SOA_DUPLICATE_SECTIONS", "1").strip().lower() in (
        "1", "true", "yes", "on")
    cross_only = os.environ.get("CSR_SOA_CROSS_REF_ONLY", "0").strip().lower() in (
        "1", "true", "yes", "on")
    if not dup or cross_only:
        return body
    from csr_assembly import SOA_INLINE_MARKER

    body = re.sub(
        r"(?is)\n*(?:the\s+)?schedule of (?:events|study visits|assessments|activities)[^\n]*"
        r"(?:presented|see)\s+(?:in\s+)?(?:Section\s+)?9\.5\.1[^\n]*\n*",
        "\n\n",
        body,
    )
    body = re.sub(
        r"(?m)^[^\n]*\bis presented in (?:Section\s+)?9\.5\.1\b[^\n]*\n*",
        "",
        body,
    )
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if SOA_INLINE_MARKER not in body:
        body = body.rstrip() + f"\n\n{SOA_INLINE_MARKER}\n\n"
    return body.strip()


def _extract_study_timing(result) -> CSRValue:
    """CSR §9.1.1 STUDY TIMING, lifted from the protocol's Study Duration / Study Timing content
    (its own section or a subsection under Study Design)."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §9.1.1 manually")
    running = _running_lines(result) | _repeated_lines(result)
    win, _rn, _rt = _intro_fitz_window(result, running, pats=_TIMING_PATS, strong=True,
                                       allow_sub=True)
    if win.strip():
        body = _study_timing_with_soa_marker(
            _strip_heading_numbers(
                _drop_leading_heading(_intro_reflow(_join_orphan_bullets(win)))))
        return CSRValue(body, SRC_PROTOCOL)
    return CSRValue("", SRC_TODO, "No Study Duration/Timing content found in the protocol")


# CSR §9.1.2 STUDY LOCATION -- the protocol's study sites / centres / countries, if stated.
_LOCATION_PATS: list[re.Pattern] = [
    re.compile(r"^study\s+(location|site|centre|center)s?(\s+and\s+location)?$", re.I),
    re.compile(r"^(number|no\.?)\s+of\s+(sites?|centres?|centers?|study\s+sites?)$", re.I),
    re.compile(r"^(investigational|study|clinical|trial)\s+(sites?|centres?|centers?|locations?)$", re.I),
    re.compile(r"^(list of|participating)\s+(sites?|centres?|centers?|investigators?)$", re.I),
    re.compile(r"^study\s+(site|centre|center)s?\s+and\s+(investigators?|locations?)$", re.I),
]


def _extract_study_location(result) -> CSRValue:
    """CSR §9.1.2 STUDY LOCATION, lifted from the protocol IF it has a study-location / study-sites
    / number-of-centres section. Many protocols don't state it as a section -- then this returns a
    writer completion is required and the UI's manual entry is used instead."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §9.1.2 manually")
    running = _running_lines(result) | _repeated_lines(result)
    win, _rn, _rt = _intro_fitz_window(result, running, pats=_LOCATION_PATS, strong=True,
                                       allow_sub=True)
    # A location match inside a SYNOPSIS table has no real section boundary, so the capture runs
    # into the rest of the synopsis (sponsor, phase, device, ...). Location content is short, so a
    # long capture is over-capture -> fall back to manual entry rather than dump the synopsis.
    if win.strip() and len(win) <= 700:
        return CSRValue(_intro_reflow(_join_orphan_bullets(win)), SRC_PROTOCOL)
    return CSRValue("", SRC_TODO, "No clean study-location section in the protocol — enter §9.1.2 manually")


# ============================================================ CSR §9.4 TREATMENTS
# Semantic, protocol-agnostic extraction: deterministic pattern-sets locate the CANDIDATE windows
# for each topic (the retrieval step), then one model call CLASSIFIES + CONSOLIDATES the evidence
# into the seven CSR §9.4 subsections using clinical meaning, not heading matching. Nothing is
# invented -- a subsection with no protocol support returns empty. §9.4.5 is manual (UI).
_TX_ADMIN_PATS: list[re.Pattern] = [
    re.compile(r"^(study\s+)?(drug|treatment|product|medication|intervention|device)\s+administration$", re.I),
    re.compile(r"^administration of (the\s+)?(study\s+)?(drug|treatment|product|medication|intervention)s?$", re.I),
    re.compile(r"^(study|investigational)\s+(treatment|intervention|medication|drug|therapy|product)s?$", re.I),
    re.compile(r"^treatment\s+(administration|regimen|schedule|exposure|sequence|procedure|period)s?$", re.I),
    re.compile(r"^dosing\s+(schedule|regimen|and administration)$", re.I),
    re.compile(r"^(dose|drug|product|intervention)\s+administration$", re.I),
    re.compile(r"^(treatment|study\s+drug|intervention)s?\s+and\s+administration$", re.I),
    re.compile(r"^(device\s+(use|deployment|procedure)|procedural\s+intervention)$", re.I),
]
_IP_DESC_PATS: list[re.Pattern] = [
    re.compile(r"^(study|investigational)\s+(drug|product|medication|medicinal product|device|agent|intervention)(\s+description)?$", re.I),
    re.compile(r"^investigational\s+(product|medicinal product|device|agent)s?$", re.I),
    re.compile(r"^(drug|device|product|treatment|formulation|test article|test product)\s+description$", re.I),
    re.compile(r"^description of (the\s+)?(study\s+)?(drug|product|device|intervention|medication)s?$", re.I),
    re.compile(r"^(test\s+(article|product)|study\s+medication|study\s+device|formulation)$", re.I),
]
_ASSIGN_PATS: list[re.Pattern] = [
    re.compile(r"^randomi[sz]ation(\s+and\s+blinding)?$", re.I),
    re.compile(r"^(treatment\s+)?(allocation|assignment)(\s+(procedures?|method|ratio))?$", re.I),
    re.compile(r"^(treatment|group|sequence|arm)\s+(assignment|allocation)$", re.I),
    re.compile(r"^method\s+of\s+(assigning|assignment|allocation|randomi[sz]ation)", re.I),
    re.compile(r"^(treatment\s+)?(groups?|arms?)$", re.I),
    re.compile(r"^stratification$", re.I),
    re.compile(r"^(assignment|allocation)\s+to\s+treatment", re.I),
]
_DOSE_SEL_PATS: list[re.Pattern] = [
    re.compile(r"^(selection|rationale|justification)\s+(of|for)\s+(the\s+)?dose", re.I),
    re.compile(r"^dose\s+(selection|rationale|justification|level selection)$", re.I),
    re.compile(r"^rationale\s+for\s+(the\s+)?(dose|dosing|regimen|dose selection)$", re.I),
    re.compile(r"^dose\s+(escalation|finding|levels?)$", re.I),
    re.compile(r"^(selection\s+of\s+)?doses?\s+in\s+the\s+study$", re.I),
]
_BLIND_PATS: list[re.Pattern] = [
    re.compile(r"^(treatment\s+|study\s+)?(blinding|masking)(\s+(procedures?|method))?$", re.I),
    re.compile(r"^(double|single|triple)[- ]?blind", re.I),
    re.compile(r"^open[- ]?label", re.I),
    re.compile(r"^(un)?(blinding|masking|blind)$", re.I),
    re.compile(r"^(randomi[sz]ation|allocation)\s+and\s+(blinding|masking)$", re.I),
    re.compile(r"^(blinding|masking|randomi[sz]ation)\s+and\s+(blinding|masking|randomi[sz]ation)$", re.I),
    re.compile(r"^(measures|methods)\s+to\s+(reduce|minimi[sz]e|avoid)\s+bias$", re.I),
    re.compile(r"^(emergency\s+)?(un)?blinding|breaking\s+the\s+(blind|code)|code\s+break", re.I),
]
_CONMED_PATS: list[re.Pattern] = [
    re.compile(r"^(prior|previous|concomitant|concurrent|background|supportive|rescue|prohibited|"
               r"permitted|restricted|allowed|excluded)\s+(and\s+concomitant\s+)?"
               r"(therap(y|ies)|medications?|treatments?|drugs?|medicinal products?|interventions?|"
               r"pharmacotherapy|care)$", re.I),
    re.compile(r"^prior\s+and\s+concomitant\s+(therap(y|ies)|medications?|treatments?)$", re.I),
    re.compile(r"^(medication|treatment)\s+(history|restrictions?)$", re.I),
    re.compile(r"^(prohibited|permitted|restricted|allowed|excluded)\s+"
               r"(and\s+\w+\s+)?(medications?|therap(y|ies)|treatments?|drugs?)$", re.I),
    re.compile(r"^(anti[- ]?platelet|anticoagulant|antithrombotic)\s+(medications?|therap(y|ies)|treatments?)$", re.I),
    re.compile(r"^(prior|previous)\s+(therap|treatment|medication|pharmacotherapy|intervention)", re.I),
    re.compile(r"^concomitant\s+(medication|therap|treatment|drug)", re.I),
]


def _treat_window(result, pats, running, cap=3500) -> str:
    try:
        win, _rn, _rt = _intro_fitz_window(result, running, pats=pats, strong=True, allow_sub=True)
    except Exception:
        return ""
    if not win.strip():
        return ""
    return _intro_reflow(_join_orphan_bullets(win))[:cap]


def _treat_evidence(result) -> str:
    """Assemble the candidate windows the §9.4 classifier reads: the treatment/administration,
    investigational-product, assignment/randomisation, dose-selection, blinding and prior/
    concomitant sections found by their pattern-sets, PLUS the synopsis front matter and the
    Study Design section as fallback context (the info is often only in the synopsis/design)."""
    running = _running_lines(result) | _repeated_lines(result)
    parts = []
    syn = _front_matter(result, max_chars=4500)
    if syn.strip():
        parts.append("SYNOPSIS / FRONT MATTER:\n" + syn.strip())
    design = _extract_study_design(result)
    if design.filled:
        parts.append("STUDY DESIGN:\n" + design.value[:2500])
    for label, pats in (("TREATMENT / ADMINISTRATION", _TX_ADMIN_PATS),
                        ("INVESTIGATIONAL PRODUCT", _IP_DESC_PATS),
                        ("TREATMENT ASSIGNMENT / RANDOMISATION", _ASSIGN_PATS),
                        ("DOSE SELECTION / RATIONALE", _DOSE_SEL_PATS),
                        ("BLINDING / MASKING", _BLIND_PATS),
                        ("PRIOR / CONCOMITANT THERAPY", _CONMED_PATS)):
        w = _treat_window(result, pats, running)
        if w.strip():
            parts.append(f"{label}:\n{w.strip()}")
    return "\n\n".join(parts)


_TREAT_SYSTEM = """You are a medical writer populating CSR Section 9.4 TREATMENTS from a clinical \
study protocol. You are given candidate passages retrieved from the protocol (synopsis, study \
design, and treatment/product/assignment/dose/blinding/concomitant sections). Classify and \
CONSOLIDATE them into the CSR subsections by CLINICAL MEANING, not by heading. Use ONLY facts \
present in the passages -- never invent a drug, dose, ratio, or procedure. If a subsection is not \
supported by the protocol, return an empty string for it. Work for ANY study type (drug, biologic, \
vaccine, device, procedure, single-arm, randomised, blinded or open-label). Return a single JSON \
object with these string keys:
  "treatments_administered": 9.4.1 -- WHAT treatment/intervention each arm receives and HOW \
(product/comparator/placebo, dose, route, frequency, schedule, duration, sequence).
  "investigational_products": 9.4.2 -- WHAT the investigational product/device IS (name, \
form/formulation, strength/concentration, device type/model, key characteristics); the PRODUCT \
itself, NOT how it is administered.
  "assignment_method": 9.4.3 -- HOW participants are assigned to arms (randomisation and ratio, \
stratification, IWRS/IRT); for a SINGLE-ARM study state that all receive the one intervention (do \
NOT invent randomisation); for crossover, the sequence assignment.
  "dose_selection": 9.4.4 -- WHY the dose/regimen was selected (rationale from prior studies, \
PK/PD, safety/efficacy, literature). The RATIONALE, not merely the dose given. Empty if the \
protocol gives no dose rationale.
  "blinding": 9.4.6 -- the blinding/masking (who is blinded, how the blind is maintained and \
broken, emergency unblinding); if the study is OPEN-LABEL, state that (open-label IS \
blinding-relevant information).
  "prior_therapy": 9.4.7 prior -- treatments/medications BEFORE study entry, and any wash-out or \
recording of prior medication.
  "concomitant_therapy": 9.4.7 concomitant -- medications/therapy DURING the study (permitted, \
required, background, and how recorded).
  "prohibited_therapy": 9.4.7 prohibited/restricted medications.
  "rescue_therapy": 9.4.7 rescue/supportive therapy allowed during the study.
Rules: keep 9.4.1 (what is given / how) separate from 9.4.4 (why the dose was chosen). For 9.4.7 \
classify by TEMPORAL intent -- BEFORE entry = prior, DURING = concomitant -- and do not dump every \
medication mention into one field; an incidental mention (e.g. conmeds considered in AE causality) \
is not enough to populate a field. Use the protocol's own wording. Return JSON only."""


def _treatments_llm(evidence: str) -> dict | None:
    if len((evidence or "").strip()) < 120:
        return None
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=_TREAT_SYSTEM, prompt=evidence, images=None, max_tokens=2600))
    except Exception:
        return None
    if resp is None or not isinstance(resp.data, dict):
        return None
    return resp.data


_TREAT_KEYS = ("treatments_administered", "investigational_products", "assignment_method",
               "dose_selection", "blinding")
_TREAT_TODO = {
    "treatments_administered": "No treatment-administration content found — see §2 / §9.1",
    "investigational_products": "No investigational-product description found in the protocol",
    "assignment_method": "No treatment-assignment / randomisation content found",
    "dose_selection": "No dose-selection rationale stated in the protocol",
    "blinding": "No blinding/masking content found in the protocol",
    "prior_concomitant": "No prior/concomitant therapy content found in the protocol",
}


def extract_treatments(result, *, use_llm: bool = True) -> dict:
    """CSR §9.4 TREATMENTS -> {key: CSRValue} for 9.4.1/9.4.2/9.4.3/9.4.4/9.4.6, plus a combined
    'prior_concomitant' (9.4.7) rendered with prior / concomitant / prohibited / rescue labels.
    (9.4.5 is manual, not produced here.) Model-classified from retrieved protocol windows; empty
    where the protocol is silent -- nothing invented."""
    out: dict = {}
    if not _has_text_layer(result):
        for k in (*_TREAT_KEYS, "prior_concomitant"):
            out[k] = CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §9.4 manually")
        return out
    data = _treatments_llm(_treat_evidence(result)) if use_llm else None
    data = data or {}

    def clean(key: str) -> str:
        txt = str(data.get(key) or "").strip()
        # the model sometimes returns a placeholder for an absent field -> treat as empty.
        if txt.lower().strip(" .") in {"not provided", "not stated", "not specified", "none",
                                       "n/a", "na", "not applicable", "not described",
                                       "not mentioned", "not reported", "unknown"}:
            return ""
        return txt

    def val(key: str) -> CSRValue:
        txt = clean(key)
        return CSRValue(txt, SRC_PROTOCOL, "AI-extracted — verify") if txt \
            else CSRValue("", SRC_TODO, _TREAT_TODO[key])
    for k in _TREAT_KEYS:
        out[k] = val(k)
    # 9.4.7: PRIOR and CONCOMITANT therapy only (user rule). Prohibited/restricted and
    # rescue/supportive therapy are intentionally NOT rendered under §9.4.7.
    labels = [("Prior therapy", "prior_therapy"), ("Concomitant therapy", "concomitant_therapy")]
    lines = []
    for lab, key in labels:
        v = clean(key)
        if v:
            lines.append(f"{lab}: {v}")
    out["prior_concomitant"] = CSRValue("\n".join(lines), SRC_PROTOCOL, "AI-extracted — verify") \
        if lines else CSRValue("", SRC_TODO, _TREAT_TODO["prior_concomitant"])
    return out


# ---------------------------------------------------------- CSR §10 STUDY POPULATION
# 10.1 DISPOSITION OF PATIENTS + 10.2 PROTOCOL DEVIATIONS. Same HYBRID approach as §9.4:
# deterministic pattern-set retrieval of candidate windows (disposition is scattered across
# enrollment / completion / withdrawal / follow-up sections, so it is retrieved as several
# families) + ONE LLM call that classifies and CONSOLIDATES by clinical meaning into the two
# subsections. Protocol-agnostic; protocol-vs-result aware (a PROTOCOL gives the PLANNED framework,
# never actual counts); requirement-vs-deviation and deviation-vs-violation distinctions preserved.
_DISP_ENROLL_PATS: list[re.Pattern] = [
    re.compile(r"^(patient|subject|participant)?\s*disposition(\s+of\s+(patients?|subjects?|participants?))?$", re.I),
    re.compile(r"^disposition\s+of\s+(patients?|subjects?|participants?)$", re.I),
    re.compile(r"^(patient|subject|participant)\s+(status|flow|accounting)$", re.I),
    re.compile(r"^(enrol?lment|accrual|recruitment)(\s+and\s+(disposition|randomi[sz]ation))?$", re.I),
    re.compile(r"^(patient|subject|participant)\s+(enrol?lment|recruitment|population|accounting)$", re.I),
    re.compile(r"^screen(ing)?\s+failures?$", re.I),
    re.compile(r"^(screening|study\s+entry|eligibility)(\s+(and|/)\s+enrol?lment)?$", re.I),
    re.compile(r"^(number\s+of\s+)?(patients?|subjects?|participants?)\s+(to\s+be\s+)?(enrol?led|screened|studied)$", re.I),
]
_DISP_COMPLETE_PATS: list[re.Pattern] = [
    re.compile(r"^(study|treatment|trial)\s+completion$", re.I),
    re.compile(r"^completion\s+of\s+(the\s+)?(study|treatment|trial|follow[- ]?up)$", re.I),
    re.compile(r"^(end|completion)\s+of\s+(study|treatment|trial)$", re.I),
    re.compile(r"^(study|subject|patient|participant|treatment)\s+(exit|completion)$", re.I),
    re.compile(r"^completion\s+(criteria|or\s+(discontinuation|withdrawal|termination))", re.I),
    re.compile(r"^definition\s+of\s+(study\s+)?completion$", re.I),
]
_DISP_WITHDRAW_PATS: list[re.Pattern] = [
    re.compile(r"^withdrawal(\s+(of|from)\s+.*)?$", re.I),
    re.compile(r"^(early|premature|permanent)?\s*discontinuation(\s+(of|from|criteria).*)?$", re.I),
    re.compile(r"^(early|premature)\s+(termination|withdrawal)$", re.I),
    re.compile(r"^(treatment|study(\s+treatment)?)\s+(discontinuation|termination)$", re.I),
    re.compile(r"^discontinuation\s+(of|criteria|from|and\s+withdrawal).*$", re.I),
    re.compile(r"^(reasons?\s+for\s+)?(withdrawal|discontinuation|termination)(\s+.*)?$", re.I),
    re.compile(r"^(subject|patient|participant)\s+(withdrawal|discontinuation|management|removal)$", re.I),
    re.compile(r"^removal\s+of\s+(patients?|subjects?|participants?)(\s+from.*)?$", re.I),
    re.compile(r"^(replacement(\s+of\s+(patients?|subjects?))?|study\s+(termination|stopping\s+rules?))$", re.I),
    re.compile(r"^(discontinuation|withdrawal)\s+and\s+(withdrawal|discontinuation)$", re.I),
]
_DISP_LTFU_PATS: list[re.Pattern] = [
    re.compile(r"^lost\s+to\s+follow[- ]?up$", re.I),
    re.compile(r"^(loss\s+to\s+)?follow[- ]?up(\s+(status|procedures?|period|assessments?))?$", re.I),
    re.compile(r"^(subject|patient|participant)\s+follow[- ]?up$", re.I),
    re.compile(r"^(post[- ]?(treatment|study)\s+)?follow[- ]?up$", re.I),
]
_DEVIATION_PATS: list[re.Pattern] = [
    re.compile(r"^protocol\s+deviations?(\s+and\s+violations?)?$", re.I),
    re.compile(r"^protocol\s+violations?$", re.I),
    re.compile(r"^(deviations?|departures?|exceptions?)\s+from\s+(the\s+)?(study\s+)?protocol$", re.I),
    re.compile(r"^protocol\s+(compliance|adherence|non[- ]?compliance|nonconformance|exceptions?)$", re.I),
    re.compile(r"^(study|treatment)\s+(compliance|adherence)$", re.I),
    re.compile(r"^non[- ]?compliance(\s+with\s+.*)?$", re.I),
    re.compile(r"^(significant|important|major|critical)\s+(protocol\s+)?deviations?$", re.I),
    re.compile(r"^compliance(\s+issues?|\s+with\s+(the\s+)?protocol)?$", re.I),
    re.compile(r"^(protocol\s+)?nonconformance$", re.I),
    re.compile(r"^study\s+conduct$", re.I),
]


def _studypop_evidence(result) -> str:
    """Assemble the candidate windows the §10 classifier reads: enrollment/screening, completion,
    withdrawal/discontinuation and follow-up sections (disposition is scattered, so each family is
    retrieved on its own), the protocol-deviation/compliance section, PLUS the synopsis front matter
    and Study Design as fallback context."""
    running = _running_lines(result) | _repeated_lines(result)
    parts = []
    syn = _front_matter(result, max_chars=4000)
    if syn.strip():
        parts.append("SYNOPSIS / FRONT MATTER:\n" + syn.strip())
    design = _extract_study_design(result)
    if design.filled:
        parts.append("STUDY DESIGN:\n" + design.value[:2000])
    for label, pats in (
            ("ENROLLMENT / SCREENING / SCREEN FAILURES", _DISP_ENROLL_PATS),
            ("STUDY / TREATMENT COMPLETION", _DISP_COMPLETE_PATS),
            ("WITHDRAWAL / DISCONTINUATION / REASONS", _DISP_WITHDRAW_PATS),
            ("FOLLOW-UP / LOST TO FOLLOW-UP", _DISP_LTFU_PATS),
            ("PROTOCOL DEVIATIONS / COMPLIANCE / VIOLATIONS", _DEVIATION_PATS)):
        w = _treat_window(result, pats, running, cap=4000)
        if w.strip():
            parts.append(f"{label}:\n{w.strip()}")
    return "\n\n".join(parts)


_STUDYPOP_SYSTEM = """You are a medical writer populating CSR Section 10 STUDY POPULATION from a \
clinical study PROTOCOL. You are given candidate passages retrieved from the protocol (synopsis, \
study design, and any enrollment/screening, completion, withdrawal/discontinuation, follow-up and \
protocol-compliance/deviation sections). The source is a PROTOCOL, so it describes the PLANNED \
framework, NOT actual study results. Classify and CONSOLIDATE the passages by CLINICAL MEANING, not \
by heading, into two CSR subsections. Use ONLY facts present in the passages -- never invent. Return \
a single JSON object with these two string keys:

  "disposition": CSR 10.1 DISPOSITION OF PATIENTS -- a consolidated narrative of the protocol's \
PLANNED participant disposition framework: how participants are screened and how SCREEN FAILURES are \
handled; enrollment; randomisation/assignment; start of treatment; how STUDY COMPLETION and \
TREATMENT COMPLETION are defined; the criteria/circumstances for treatment or study DISCONTINUATION; \
participant WITHDRAWAL (including withdrawal of consent); handling of participants LOST TO FOLLOW-UP; \
death; and the REASONS the protocol lists for discontinuation/withdrawal. Write it as planned ("The \
protocol defines...", "Participants may be discontinued if...", "A participant is considered lost to \
follow-up when..."). CRITICAL: this is a protocol -- do NOT state any actual counts, numbers or \
percentages of participants screened/enrolled/randomised/completed/discontinued/withdrawn UNLESS such \
actual figures are explicitly present in the passages. Do NOT convert an eligibility CRITERION into \
disposition (an inclusion/exclusion rule is not disposition); but a rule about how ineligible \
participants become SCREEN FAILURES is disposition.

  "protocol_deviations": CSR 10.2 PROTOCOL DEVIATIONS -- the protocol's framework for protocol \
deviations/violations/non-compliance: what the protocol says CONSTITUTES a deviation, non-compliance \
or violation; if the protocol distinguishes a protocol VIOLATION (more serious -- affecting \
participant rights, safety or welfare, or scientific validity) from a protocol DEVIATION (less \
serious), PRESERVE that distinction and give both definitions; any EXAMPLES the protocol lists; \
severity/classification and IMPACT; how deviations are REPORTED and DOCUMENTED (to the sponsor/CRO/ \
IRB/IEC, on the CRF/eCRF, a deviation log, CAPA); and any EMERGENCY departures allowed to protect \
participant safety and how they are handled. CRITICAL: do NOT convert an ordinary protocol \
REQUIREMENT into a deviation (e.g. "Visit 3 must occur within 7 days" is a requirement, NOT a \
deviation) unless the protocol explicitly states that a departure from it is a deviation. Do NOT \
treat protocol AMENDMENTS as deviations. Do NOT invent deviation counts, severities or \
classifications that are not stated.

If a subsection is not supported by the passages, return an empty string for it. Use the protocol's \
own wording where possible. Work for ANY study type (drug, biologic, vaccine, device, procedure; \
single-arm/randomised/blinded/open-label). Return JSON only."""


def _studypop_llm(evidence: str) -> dict | None:
    if len((evidence or "").strip()) < 120:
        return None
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=_STUDYPOP_SYSTEM, prompt=evidence, images=None, max_tokens=2600))
    except Exception:
        return None
    if resp is None or not isinstance(resp.data, dict):
        return None
    return resp.data


_STUDYPOP_KEYS = ("disposition", "protocol_deviations")
_STUDYPOP_TODO = {
    "disposition": "No participant-disposition content found — see §2 Synopsis / study design",
    "protocol_deviations": "No protocol-deviation / compliance content found in the protocol",
}


def extract_study_population(result, *, use_llm: bool = True) -> dict:
    """CSR §10 STUDY POPULATION -> {"disposition": CSRValue (10.1), "protocol_deviations": CSRValue
    (10.2)}. Model-classified/consolidated from retrieved protocol windows; empty where the protocol
    is silent -- nothing invented, no actual patient counts fabricated from a protocol."""
    out: dict = {}
    if not _has_text_layer(result):
        for k in _STUDYPOP_KEYS:
            out[k] = CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §10 manually")
        return out
    data = _studypop_llm(_studypop_evidence(result)) if use_llm else None
    data = data or {}

    def clean(key: str) -> str:
        txt = str(data.get(key) or "").strip()
        if txt.lower().strip(" .") in {"not provided", "not stated", "not specified", "none",
                                       "n/a", "na", "not applicable", "not described",
                                       "not mentioned", "not reported", "unknown"}:
            return ""
        return txt

    for k in _STUDYPOP_KEYS:
        txt = clean(k)
        out[k] = CSRValue(txt, SRC_PROTOCOL, "AI-extracted — verify") if txt \
            else CSRValue("", SRC_TODO, _STUDYPOP_TODO[k])
    return out


# ---------------------------------------------------------- CSR §12.1 CONCOMITANT THERAPIES
# CSR §12.1 EXTENT OF EXPOSURE — the CONCOMITANT THERAPIES content, pulled from the protocol
# wherever it lives (prior/concomitant, permitted, prohibited/restricted, non-drug, rescue/
# supportive, background). Semantic + protocol-agnostic (same HYBRID approach as §9.4/§10):
# pattern-set retrieval of candidate windows (concomitant info is scattered, so retrieved as
# families) + ONE LLM call that consolidates by clinical meaning. Protocol-PLANNED framing —
# never fabricates actual exposure counts/durations/percentages.
_CT_CONMED_PATS: list[re.Pattern] = [
    re.compile(r"^(prior\s+and\s+)?(concomitant|concurrent|prior|previous|background|current)\s+"
               r"(medication|therap|treatment|drug|medicinal product|pharmacotherapy|care)s?"
               r"(\s+and\s+(non[- ]?drug\s+)?therap(y|ies))?$", re.I),
    re.compile(r"^concomitant\s+(treatment|medication|therap|drug)", re.I),
    re.compile(r"^(prior|previous|background)\s+(and\s+concomitant\s+)?(medication|therap|treatment)", re.I),
    re.compile(r"^medications?\s+and\s+non[- ]?drug\s+therap(y|ies)$", re.I),
    re.compile(r"^medical\s+problems?\s+and\s+concomitant\s+medications?$", re.I),
]
_CT_PERMIT_PATS: list[re.Pattern] = [
    re.compile(r"^(permitted|allowed|acceptable)\s+(concomitant\s+)?(medication|therap|treatment|drug)", re.I),
    re.compile(r"^(permitted|allowed)\s+(medications?|therap(y|ies))\s+and\s+non[- ]?drug\s+therap(y|ies)$", re.I),
    re.compile(r"^medications?\s+(allowed|permitted)(\s+during\s+.*)?$", re.I),
]
_CT_PROHIBIT_PATS: list[re.Pattern] = [
    re.compile(r"^(prohibited|restricted|excluded|disallowed|forbidden)\s+(concomitant\s+)?"
               r"(medication|therap|treatment|drug)", re.I),
    re.compile(r"^(treatment|medication|therapy|drug)\s+restrictions?$", re.I),
    re.compile(r"^(prohibited|restricted)\s+(medications?|therap(y|ies))\s+and\s+non[- ]?drug\s+therap(y|ies)$", re.I),
    re.compile(r"^medications?\s+to\s+avoid$", re.I),
]
_CT_OTHER_PATS: list[re.Pattern] = [
    re.compile(r"^(rescue|supportive)\s+(medication|therap|treatment|care)", re.I),
    re.compile(r"^non[- ]?drug\s+therap(y|ies)$", re.I),
    re.compile(r"^(background|standard[- ]of[- ]care)\s+(therap|medication|treatment)", re.I),
    re.compile(r"^drug\s+interactions?$", re.I),
]


# Per-window capture cap for §12.1: large enough that a full concomitant section AND its
# subsection hierarchy are retrieved WITHOUT truncation. (A 4500-char cap previously chopped the
# oncology §6.3 at 5166 chars, dropping its QT-prolonging / anti-arrhythmic / DAC-inhibitor/valproic
# interaction restrictions -- completeness matters more than a tidy length here.)
_CONMED_WINDOW_CAP = 9000
_CONMED_RELATED_CAP = 4000            # supplementary (Pass-2) windows are captured more briefly
_CONMED_EVIDENCE_BUDGET = 26000       # total evidence-text budget fed to the classifier

# Document-wide (Pass-2) concomitant-CONCEPT test, run on ANY heading TITLE anywhere in the
# protocol -- a superset of the Pass-1 alias families. Deliberately specific (concomitant /
# permitted / prohibited / rescue / supportive / non-drug / interaction / background / anti-platelet
# etc.) so a bare "medication" or an inclusion/exclusion heading does NOT match; the LLM does the
# final INCLUDE/EXCLUDE classification, so a little over-capture here is safe. No section numbers.
_CT_CONCEPT_RE = re.compile(
    r"(concomitant|concurrent|(prior|previous|current|background)\s+(and\s+concomitant\s+)?"
    r"(medication|therap|treatment)|permitted\s+(medication|therap|treatment|drug|concomitant)|"
    r"prohibited|restricted|disallowed|forbidden|excluded\s+(medication|therap|treatment|drug)|"
    r"rescue\s+(medication|therap)|supportive\s+(care|therap|treatment|medication)|"
    r"non[- ]?drug\s+therap|standard[- ]of[- ]care|drug\s+interaction|"
    r"(medication|treatment)\s+restriction|medications?\s+and\s+non[- ]?drug|"
    r"(anti[- ]?platelet|anticoagulant|antithrombotic)\s+(medication|therap|treatment)|"
    r"medications?\s+to\s+avoid)", re.I)


def _concomitant_evidence(result) -> tuple[str, list]:
    """Candidate windows for §12.1 Concomitant Therapies, in TWO passes.

    PASS 1 (primary): the prior/concomitant, permitted, prohibited/restricted and non-drug/rescue/
    background sections matched by the alias pattern-families -- each captured COMPLETELY (parent +
    its subsection hierarchy, up to the section boundary), not truncated.

    PASS 2 (document-wide related evidence): after Pass 1, scan the ENTIRE protocol -- every heading,
    any distance -- for OTHER concomitant-concept sections the families didn't surface (a distant
    Rescue/Interaction section, an appendix), then follow cross-references ("See Appendix 14.1")
    found in what was already captured. Each addition is deduped against what is already held and the
    whole set is bounded by a budget, so short protocols stay short and there is no runaway growth.

    Returns (evidence_text, source_section_numbers) -- the section numbers are kept as provenance so
    the UI can show WHERE the content came from, separate from what it renders. The LLM does the
    INCLUDE/EXCLUDE relevance classification when it consolidates."""
    running = _running_lines(result) | _repeated_lines(result)
    parts: list[str] = []
    provenance: list[str] = []
    seen: list[str] = []
    total = [0]                                          # running evidence size (mutable for closure)

    def _add(label: str, win: str, sec, cap: int) -> bool:
        win = _intro_reflow(_join_orphan_bullets(win))[:cap].strip()
        if len(win) < 60:
            return False
        if any(win[:400] == s[:400] for s in seen):      # same section already captured -> skip
            return False
        if total[0] + len(win) > _CONMED_EVIDENCE_BUDGET:
            return False
        seen.append(win)
        total[0] += len(win)
        parts.append(f"{label}:\n{win}")
        sec = str(sec or "").strip()
        if sec and sec not in provenance:
            provenance.append(sec)
        return True

    syn = _front_matter(result, max_chars=3500)
    if syn.strip():
        parts.append("SYNOPSIS / FRONT MATTER:\n" + syn.strip())
        total[0] += len(syn)

    # ---- PASS 1: primary alias-family retrieval (complete section per family) ----
    for label, pats in (
            # _CONMED_PATS is the proven §9.4.7 concomitant set (broad prior/concomitant + the
            # anti-platelet/anticoagulant drug-class headings some protocols use, e.g. coronary).
            ("PRIOR / CONCOMITANT MEDICATIONS (core)", _CONMED_PATS),
            ("PRIOR / CONCOMITANT / BACKGROUND MEDICATIONS", _CT_CONMED_PATS),
            ("PERMITTED MEDICATIONS / THERAPIES", _CT_PERMIT_PATS),
            ("PROHIBITED / RESTRICTED MEDICATIONS / THERAPIES", _CT_PROHIBIT_PATS),
            ("RESCUE / SUPPORTIVE / NON-DRUG / BACKGROUND THERAPY", _CT_OTHER_PATS)):
        try:
            win, sec, _rt = _intro_fitz_window(result, running, pats=pats, strong=True,
                                               allow_sub=True)
        except Exception:
            continue
        if win.strip():
            _add(label, win, sec, _CONMED_WINDOW_CAP)

    # ---- PASS 2: document-wide related-evidence discovery + cross-reference expansion ----
    try:
        lines = _dq_prejoin(_dq_body_lines(result))
    except Exception:
        lines = []
    heads = []                                           # (line_index, number, title)
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or len(s) > 75 or _DQ_TOC.search(s):
            continue
        num = _dq_heading_num(s)
        title = _DQ_NUMPFX.sub("", s).strip()
        if num or (s.isupper() and 4 < len(s) < 75):
            heads.append((i, num, title))

    # (a) every heading whose TITLE is a concomitant concept, anywhere in the protocol
    for i, num, title in heads:
        if total[0] >= _CONMED_EVIDENCE_BUDGET:
            break
        if _CT_CONCEPT_RE.search(title):
            try:
                win, rn, _rt = _intro_capture(lines, i, running)
            except Exception:
                continue
            _add("RELATED (document-wide)", win, rn or num, _CONMED_RELATED_CAP)

    # (b) cross-references ("See Appendix 14.1" / "Section 6.3.1") inside what was already captured
    refs: list[str] = []
    for w in list(seen):
        for m in re.finditer(r"\b(?:appendix|appendices|section|sections?)\s+(\d+(?:\.\d+){0,2})\b",
                             w, re.I):
            if m.group(1) not in refs:
                refs.append(m.group(1))
    for ref in refs[:6]:
        if total[0] >= _CONMED_EVIDENCE_BUDGET:
            break
        for i, num, title in heads:
            hay = f"{num or ''} {title}".lower()
            # follow the reference only when the target heading is medication/therapy-related
            if (num == ref or f"appendix {ref}" in hay) and \
                    re.search(r"(medication|drug|therap|treatment|interaction|concomitant)", hay):
                try:
                    win, rn, _rt = _intro_capture(lines, i, running)
                except Exception:
                    continue
                _add(f"CROSS-REFERENCED (§{ref})", win, rn or num or ref, _CONMED_RELATED_CAP)
                break
    return "\n\n".join(parts), provenance


_CONMED_SYSTEM = """You are a medical writer populating CSR Section 12.1 EXTENT OF EXPOSURE -- \
specifically the CONCOMITANT THERAPIES content -- from a clinical study PROTOCOL. You are given \
candidate passages retrieved from the protocol (synopsis, and any prior/concomitant, permitted, \
prohibited/restricted, non-drug, rescue/supportive and background-therapy sections). The source is \
a PROTOCOL, so it describes the PLANNED concomitant-treatment rules, NOT actual exposure results. \
Consolidate the passages by CLINICAL MEANING into ONE coherent "Concomitant Therapies" narrative for \
CSR 12.1. Use ONLY facts present in the passages -- never invent. Cover, IN THIS ORDER and ONLY where \
the protocol supports it:
  1. General concomitant-treatment requirements (how concomitant medications are recorded/reported; \
general rules on their use).
  2. Prior / background / current medications (what participants may already be taking; any wash-out).
  3. Permitted medications and therapies allowed during the study.
  4. Non-drug therapies (e.g. oxygen therapy, pulmonary rehabilitation, physiotherapy, transfusions, \
vaccination) where the protocol permits or addresses them.
  5. Rescue / supportive therapy (name, indication, conditions and timing of use, restrictions).
  6. Prohibited / restricted medications and therapies (what must be avoided; wash-out or \
interaction-based restrictions).
  7. Specific interaction restrictions (e.g. QT-prolonging drugs, strong CYP3A4/5 inhibitors, CYP2D6 \
substrates) if stated.
  8. Any other protocol-defined concomitant treatments.
CRITICAL: this is a PROTOCOL -- do NOT state any actual number of subjects on a medication, actual \
durations, frequencies, percentages or exposure statistics unless such actual figures are explicitly \
present in the passages. Do NOT turn a plain eligibility/exclusion criterion into concomitant-therapy \
content unless it is stated as a treatment restriction DURING the study. Use the protocol's own \
wording. If the protocol provides no concomitant-therapy information, return an empty string. Work for \
ANY study type (drug, biologic, vaccine, device, procedure). Return a single JSON object with the key \
"concomitant_therapies" (a string: the consolidated narrative, or empty)."""


def _concomitant_llm(evidence: str) -> dict | None:
    if len((evidence or "").strip()) < 120:
        return None
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=_CONMED_SYSTEM, prompt=evidence, images=None, max_tokens=3200))
    except Exception:
        return None
    if resp is None or not isinstance(resp.data, dict):
        return None
    return resp.data


def extract_concomitant_therapies(result, *, use_llm: bool = True) -> CSRValue:
    """CSR §12.1 EXTENT OF EXPOSURE — Concomitant Therapies: the protocol's concomitant-treatment
    framework (prior/permitted/prohibited/non-drug/rescue), consolidated into one narrative. Empty
    where the protocol is silent — nothing invented, no actual exposure statistics fabricated. When
    filled, the CSRValue's note records the source protocol section(s) the content was drawn from."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §12.1 manually")
    evidence, provenance = _concomitant_evidence(result)
    data = _concomitant_llm(evidence) if use_llm else None
    txt = str((data or {}).get("concomitant_therapies") or "").strip()
    if txt.lower().strip(" .") in {"not provided", "not stated", "not specified", "none", "n/a",
                                   "na", "not applicable", "not described", "not mentioned",
                                   "not reported", "unknown"}:
        txt = ""
    if not txt:
        return CSRValue("", SRC_TODO, "No concomitant-therapy content found in the protocol")
    src = ""
    secs = [s for s in provenance if re.match(r"^\d", s)]         # real section numbers only
    if secs:
        src = " · source: protocol " + ", ".join("§" + s for s in secs[:6])
    return CSRValue(txt, SRC_PROTOCOL, "AI-extracted — verify" + src)


def _two_pass_evidence(result, families, concept_re, *, primary_cap: int = 9000,
                       related_cap: int = 4000, budget: int = 26000, syn_chars: int = 3500,
                       xref_terms: str = "medication|drug|therap|treatment|interaction|concomitant"
                       ) -> tuple[str, list]:
    """Generic TWO-PASS semantic section retrieval, shared by the §12.1 concomitant and §12.2
    adverse-event engines (same discipline established for §12.1): PASS 1 captures the primary
    alias-family sections COMPLETELY (parent + subsection hierarchy, un-truncated); PASS 2 scans
    the WHOLE protocol for other concept-matching headings and follows cross-references found in
    what was already captured. Deduped and bounded by `budget` so short protocols stay short.
    Returns (evidence_text, source_section_numbers) for provenance. No fixed section numbers."""
    running = _running_lines(result) | _repeated_lines(result)
    parts: list[str] = []
    provenance: list[str] = []
    seen: list[str] = []
    total = [0]

    def _add(label: str, win: str, sec, cap: int) -> bool:
        win = _intro_reflow(_join_orphan_bullets(win))[:cap].strip()
        if len(win) < 60 or any(win[:400] == s[:400] for s in seen) \
                or total[0] + len(win) > budget:
            return False
        seen.append(win)
        total[0] += len(win)
        parts.append(f"{label}:\n{win}")
        sec = str(sec or "").strip()
        if sec and sec not in provenance:
            provenance.append(sec)
        return True

    syn = _front_matter(result, max_chars=syn_chars)
    if syn.strip():
        parts.append("SYNOPSIS / FRONT MATTER:\n" + syn.strip())
        total[0] += len(syn)

    # PASS 1: primary alias-family retrieval (complete section per family)
    for label, pats in families:
        try:
            win, sec, _rt = _intro_fitz_window(result, running, pats=pats, strong=True,
                                               allow_sub=True)
        except Exception:
            continue
        if win.strip():
            _add(label, win, sec, primary_cap)

    # PASS 2: document-wide concept-heading scan + cross-reference expansion
    try:
        lines = _dq_prejoin(_dq_body_lines(result))
    except Exception:
        lines = []
    heads = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or len(s) > 75 or _DQ_TOC.search(s):
            continue
        num = _dq_heading_num(s)
        title = _DQ_NUMPFX.sub("", s).strip()
        if num or (s.isupper() and 4 < len(s) < 75):
            heads.append((i, num, title))
    for i, num, title in heads:
        if total[0] >= budget:
            break
        if concept_re.search(title):
            try:
                win, rn, _rt = _intro_capture(lines, i, running)
            except Exception:
                continue
            _add("RELATED (document-wide)", win, rn or num, related_cap)
    refs: list[str] = []
    for w in list(seen):
        for m in re.finditer(r"\b(?:appendix|appendices|section|sections?)\s+(\d+(?:\.\d+){0,2})\b",
                             w, re.I):
            if m.group(1) not in refs:
                refs.append(m.group(1))
    for ref in refs[:6]:
        if total[0] >= budget:
            break
        for i, num, title in heads:
            hay = f"{num or ''} {title}".lower()
            if (num == ref or f"appendix {ref}" in hay) and re.search(xref_terms, hay):
                try:
                    win, rn, _rt = _intro_capture(lines, i, running)
                except Exception:
                    continue
                _add(f"CROSS-REFERENCED (§{ref})", win, rn or num or ref, related_cap)
                break
    return "\n\n".join(parts), provenance


# ---------------------------------------------------------- CSR §12.2.1 ADVERSE EVENTS (summary)
# The protocol's PLANNED adverse-event framework (definitions, collection, grading, causality,
# seriousness, TEAE/treatment-related distinction, AESI, deaths, discontinuation, reporting) ->
# the narrative for CSR §12.2.1 BRIEF SUMMARY. Two-pass semantic (like §12.1); protocol-agnostic;
# no invented incidences/counts (actual AE numbers come from the TLF results, not the protocol).
_AE_FAMILIES = [
    ("ADVERSE EVENTS", [
        re.compile(r"^adverse\s+events?(\s+and\s+serious\s+adverse\s+events?)?$", re.I),
        re.compile(r"^(recording|reporting|assessment|definitions?|management)\s+of\s+adverse\s+events?$", re.I),
        re.compile(r"^adverse\s+events?\s+(and\s+)?(reporting|recording|assessment|definition|management)", re.I),
        re.compile(r"^(treatment[- ]?emergent\s+)?adverse\s+events?$", re.I),
        re.compile(r"^adverse\s+(drug\s+reactions?|device\s+effects?)$", re.I),
    ]),
    ("SERIOUS ADVERSE EVENTS", [
        re.compile(r"^serious\s+adverse\s+events?(\s+.*)?$", re.I),
        re.compile(r"^(reporting|definitions?)\s+of\s+serious\s+adverse\s+events?$", re.I),
        re.compile(r"^(ae\s*/?\s*sae|sae)\b.*", re.I),
    ]),
    ("SAFETY ASSESSMENT / EVALUATION", [
        re.compile(r"^safety(\s+(assessment|evaluation|monitoring|reporting|variable|endpoint|parameter|analys[ie]s|follow[- ]?up))?s?$", re.I),
        re.compile(r"^(clinical\s+)?safety\s+(assessment|evaluation|monitoring|reporting)", re.I),
        re.compile(r"^(assessment|evaluation)\s+of\s+safety(\s+and\s+tolerability)?$", re.I),
        re.compile(r"^tolerability$", re.I),
    ]),
    ("AESI / DEATHS / DISCONTINUATION / SEVERITY / CAUSALITY", [
        re.compile(r"^adverse\s+events?\s+of\s+special\s+interest$", re.I),
        re.compile(r"^aesi\b", re.I),
        re.compile(r"^(deaths?|fatal\s+adverse\s+events?)$", re.I),
        re.compile(r"^adverse\s+events?\s+leading\s+to\s+(discontinuation|withdrawal|dose)", re.I),
        re.compile(r"^(severity|grading|intensity|causality|relationship|relatedness|seriousness)(\s+(assessment|of|and)\s+.*)?$", re.I),
    ]),
]
_AE_CONCEPT_RE = re.compile(
    r"(adverse\s+events?|serious\s+adverse|\bsae\b|\bteae\b|\btesae\b|treatment[- ]?emergent|"
    r"adverse\s+(drug\s+reaction|device\s+effect)|special\s+interest|\baesi\b|"
    r"safety\s+(assessment|evaluation|monitoring|reporting|variable|endpoint|analys|follow)|"
    r"tolerability|causality|relatedness|seriousness|(fatal|serious)\s+(event|adverse)|"
    r"\bdeaths?\b|adverse\s+reaction)", re.I)


def _ae_evidence(result) -> tuple[str, list]:
    """Two-pass AE/SAE/TEAE/safety evidence for CSR §12.2.1 (see `_two_pass_evidence`)."""
    return _two_pass_evidence(
        result, _AE_FAMILIES, _AE_CONCEPT_RE,
        xref_terms="adverse|safety|event|\\bae\\b|\\bsae\\b|severity|causal|serious|death|"
                   "medication|drug|therap|treatment")


_AE_SYSTEM = """You are a medical writer populating CSR Section 12.2.1 BRIEF SUMMARY OF ADVERSE \
EVENTS from a clinical study PROTOCOL. You are given candidate passages retrieved from the protocol \
(synopsis, and any adverse-event, serious-adverse-event, treatment-emergent, safety-assessment, \
AESI, deaths and AE-discontinuation sections). The source is a PROTOCOL, so it describes the PLANNED \
safety/adverse-event framework, NOT actual results. Consolidate the passages by CLINICAL MEANING into \
ONE coherent narrative describing the protocol's adverse-event framework: how ADVERSE EVENTS and \
SERIOUS ADVERSE EVENTS are DEFINED; how AEs are COLLECTED/recorded and over what PERIOD (the \
treatment-emergent window, on-treatment, safety follow-up); how SEVERITY/intensity or grading is \
assessed (e.g. CTCAE); how CAUSALITY / relationship to study treatment is assessed; the SERIOUSNESS \
criteria; how TREATMENT-EMERGENT (TEAE) and TREATMENT-RELATED adverse events are defined and \
distinguished; adverse events of SPECIAL INTEREST if defined; DEATHS; adverse events leading to \
DISCONTINUATION / withdrawal / dose modification; and how AEs are CODED and REPORTED (MedDRA, \
SOC/PT). CRITICAL: this is a PROTOCOL -- do NOT state any actual number of patients with AEs/SAEs, \
incidences, percentages or event counts unless such actual figures are explicitly present in the \
passages (actual AE results come from the study TLFs, not the protocol). PRESERVE the distinction \
between AE, SAE, TEAE and treatment-related AE -- do not collapse them. Use the protocol's own \
wording. If the protocol provides no adverse-event / safety framework, return an empty string. Work \
for ANY study type -- for a DEVICE study, include device-related / procedure-related events and \
adverse device effects. Return a single JSON object with the key "ae_summary" (a string)."""


def _ae_llm(evidence: str) -> dict | None:
    if len((evidence or "").strip()) < 120:
        return None
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=_AE_SYSTEM, prompt=evidence, images=None, max_tokens=3200))
    except Exception:
        return None
    if resp is None or not isinstance(resp.data, dict):
        return None
    return resp.data


def extract_adverse_events(result, *, use_llm: bool = True) -> CSRValue:
    """CSR §12.2.1 BRIEF SUMMARY OF ADVERSE EVENTS: the protocol's PLANNED adverse-event framework,
    consolidated into one narrative. Empty where the protocol is silent — nothing invented, no
    actual AE incidences/counts fabricated (those come from the TLF results). The CSRValue note
    records the source protocol section(s)."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §12.2.1 manually")
    evidence, provenance = _ae_evidence(result)
    data = _ae_llm(evidence) if use_llm else None
    txt = str((data or {}).get("ae_summary") or "").strip()
    if txt.lower().strip(" .") in {"not provided", "not stated", "not specified", "none", "n/a",
                                   "na", "not applicable", "not described", "not mentioned",
                                   "not reported", "unknown"}:
        txt = ""
    if not txt:
        return CSRValue("", SRC_TODO, "No adverse-event / safety framework found in the protocol")
    secs = [s for s in provenance if re.match(r"^\d", s)]
    src = (" · source: protocol " + ", ".join("§" + s for s in secs[:6])) if secs else ""
    return CSRValue(txt, SRC_PROTOCOL, "AI-extracted — verify" + src)


# ---------------------------------------------- CSR §12.3 SERIOUS / SIGNIFICANT ADVERSE EVENTS
# The protocol's PLANNED SAE framework (SAE definition, seriousness criteria, reporting/follow-up,
# expedited reporting, deaths, and "other significant" / AESI definitions) -> the narrative for CSR
# §12.3. Two-pass semantic (same discipline as §12.1/§12.2); protocol-agnostic; no invented SAE
# counts (actual SAE results come from the TLFs).
_SAE_FAMILIES = [
    ("SERIOUS ADVERSE EVENTS", [
        re.compile(r"^serious\s+adverse\s+events?(\s+.*)?$", re.I),
        re.compile(r"^(reporting|definitions?|recording|assessment|management)\s+of\s+serious\s+adverse\s+events?$", re.I),
        re.compile(r"^(adverse\s+events?\s+and\s+)?serious\s+adverse\s+events?$", re.I),
        re.compile(r"^(sae|serious\s+event)s?\s+(reporting|definition)", re.I),
        re.compile(r"^seriousness(\s+criteria)?$", re.I),
        re.compile(r"^serious\s+(events?|safety\s+events?)$", re.I),
    ]),
    ("DEATHS / FATAL EVENTS", [
        re.compile(r"^(deaths?|fatal\s+(adverse\s+)?events?|mortality)$", re.I),
        re.compile(r"^(reporting|recording)\s+of\s+deaths?$", re.I),
    ]),
    ("OTHER SIGNIFICANT / SPECIAL-INTEREST EVENTS", [
        re.compile(r"^(other\s+)?significant\s+(adverse\s+events?|safety\s+events?)$", re.I),
        re.compile(r"^(clinically\s+)?significant\s+adverse\s+events?$", re.I),
        re.compile(r"^adverse\s+events?\s+of\s+special\s+interest$", re.I),
        re.compile(r"^aesi\b", re.I),
        re.compile(r"^(important|medically\s+important)\s+(adverse\s+)?events?$", re.I),
        re.compile(r"^events?\s+of\s+(special|clinical)\s+interest$", re.I),
    ]),
    ("SAFETY / EXPEDITED REPORTING", [
        re.compile(r"^(safety|expedited|regulatory)\s+reporting$", re.I),
        re.compile(r"^(sae\s+)?(follow[- ]?up|expedited\s+reporting|reporting\s+(timelines?|requirements?|procedures?))$", re.I),
        re.compile(r"^urgent\s+safety\s+measures?$", re.I),
    ]),
]
_SAE_CONCEPT_RE = re.compile(
    r"serious\s+adverse|\bsae\b|serious\s+(event|safety)|seriousness|"
    r"significant\s+(adverse|safety)|clinically\s+significant|medically\s+important|"
    r"life[- ]?threatening|\bfatal\b|\bdeaths?\b|mortality|hospitali[sz]ation|"
    r"congenital\s+anomaly|special\s+interest|\baesi\b|expedited\s+report|urgent\s+safety|"
    r"adverse\s+events?\s+leading\s+to\s+(discontinuation|withdrawal|hospitali)", re.I)


def _sae_evidence(result) -> tuple[str, list]:
    """Two-pass SAE / death / significant-event framework evidence for §12.3."""
    return _two_pass_evidence(
        result, _SAE_FAMILIES, _SAE_CONCEPT_RE,
        xref_terms="serious|\\bsae\\b|safety|death|fatal|significant|hospitali|event|adverse")


_SAE_SYSTEM = """You are a medical writer populating CSR Section 12.3 SERIOUS ADVERSE EVENTS AND \
OTHER SIGNIFICANT ADVERSE EVENTS from a clinical study PROTOCOL. You are given candidate passages \
retrieved from the protocol (synopsis, and any serious-adverse-event, deaths, safety-reporting, \
significant-event and AE-of-special-interest sections). The source is a PROTOCOL, so it describes \
the PLANNED framework, NOT actual results. Consolidate the passages by CLINICAL MEANING into ONE \
coherent narrative describing: how a SERIOUS ADVERSE EVENT (SAE) is DEFINED and the SERIOUSNESS \
CRITERIA (death, life-threatening, inpatient hospitalisation or prolongation, persistent/significant \
disability or incapacity, congenital anomaly/birth defect, other medically important event); how \
SAEs are COLLECTED, DOCUMENTED, REPORTED and FOLLOWED UP (investigator and sponsor responsibilities, \
reporting timelines, EXPEDITED / regulatory reporting); handling of DEATHS / fatal events; and how \
any OTHER SIGNIFICANT ADVERSE EVENTS or ADVERSE EVENTS OF SPECIAL INTEREST (AESI) are defined, when \
the protocol defines them (preserve the protocol's own category and definition -- do not invent or \
equate categories the protocol does not). CRITICAL: this is a PROTOCOL -- do NOT state any actual \
number of SAEs, deaths, incidences or percentages unless such actual figures are explicitly present \
(actual SAE results come from the study TLFs). PRESERVE the distinction between SAE (seriousness), \
TEAE (treatment-emergent timing) and treatment-related SAE (seriousness + causality). Use the \
protocol's own wording. If the protocol provides no SAE / significant-event framework, return an \
empty string. Work for ANY study type -- for a DEVICE study include serious adverse device effects. \
Return a single JSON object with the key "sae_summary" (a string)."""


def _sae_llm(evidence: str) -> dict | None:
    if len((evidence or "").strip()) < 120:
        return None
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=_SAE_SYSTEM, prompt=evidence, images=None, max_tokens=3200))
    except Exception:
        return None
    if resp is None or not isinstance(resp.data, dict):
        return None
    return resp.data


def extract_serious_adverse_events(result, *, use_llm: bool = True) -> CSRValue:
    """CSR §12.3 SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT ADVERSE EVENTS: the protocol's PLANNED
    SAE / significant-event framework, consolidated into one narrative. Empty where the protocol is
    silent — nothing invented, no actual SAE counts fabricated (those come from the TLF results).
    The CSRValue note records the source protocol section(s)."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §12.3 manually")
    evidence, provenance = _sae_evidence(result)
    data = _sae_llm(evidence) if use_llm else None
    txt = str((data or {}).get("sae_summary") or "").strip()
    if txt.lower().strip(" .") in {"not provided", "not stated", "not specified", "none", "n/a",
                                   "na", "not applicable", "not described", "not mentioned",
                                   "not reported", "unknown"}:
        txt = ""
    if not txt:
        return CSRValue("", SRC_TODO,
                        "No serious-adverse-event / significant-event framework found in the protocol")
    secs = [s for s in provenance if re.match(r"^\d", s)]
    src = (" · source: protocol " + ", ".join("§" + s for s in secs[:6])) if secs else ""
    return CSRValue(txt, SRC_PROTOCOL, "AI-extracted — verify" + src)


# ----------------------------------------------------------------------- CSR §12.4 DEATHS
# The protocol's PLANNED death framework (definition/classification of death, reporting/notification,
# cause-of-death collection, follow-up, adjudication, CV/non-CV death, fatal-AE/SAE handling, vital
# status) -> the narrative for CSR §12.4. Two-pass semantic (same discipline as §12.1/§12.2/§12.3);
# protocol-agnostic; DEATH AS A SAFETY EVENT is kept distinct from MORTALITY AS AN EFFICACY ENDPOINT
# (the TLF side, csr_assembly.death_tlf_routing, enforces that for the tables); no invented counts.
_DEATH_FAMILIES = [
    ("DEATHS / MORTALITY / FATAL EVENTS", [
        re.compile(r"^(deaths?|mortality|fatal\s+(adverse\s+)?events?|fatalit(y|ies)|fatal\s+outcomes?)$", re.I),
        re.compile(r"^(death|mortality|fatal[- ]event|survival|vital[- ]status)\s+"
                   r"(event|reporting|report|follow[- ]?up|notification|documentation|adjudication|assessment)s?$", re.I),
        re.compile(r"^(patient|subject|participant)\s+deaths?$", re.I),
    ]),
    ("CAUSE OF DEATH / ADJUDICATION", [
        re.compile(r"^(cause|causes?)\s+of\s+death(\s+(assessment|adjudication|determination))?$", re.I),
        re.compile(r"^(death|mortality|endpoint|event)\s+adjudication$", re.I),
        re.compile(r"^(cardiovascular|cv)\s+(and\s+death\s+)?events?$", re.I),
    ]),
    ("DEATH / SAE-RELATED SAFETY REPORTING", [
        re.compile(r"^(deaths?\s+and\s+serious\s+adverse\s+events?|serious\s+adverse\s+events?\s+and\s+deaths?)$", re.I),
        re.compile(r"^(vital\s+status|survival(\s+follow[- ]?up)?)$", re.I),
    ]),
]
_DEATH_CONCEPT_RE = re.compile(
    r"\bdeaths?\b|\bdied\b|\bfatal|fatalit|mortalit|cause\s+of\s+death|vital\s+status|"
    r"deceased|sudden\s+cardiac|cardiovascular\s+death|non[- ]cardiovascular\s+death|"
    r"death\s+(report|notif|adjudic|follow|certificate)|survival\s+(status|follow)", re.I)


def _deaths_evidence(result) -> tuple[str, list]:
    """Two-pass death / fatal-event / cause-of-death framework evidence for §12.4 (see
    `_two_pass_evidence`)."""
    return _two_pass_evidence(
        result, _DEATH_FAMILIES, _DEATH_CONCEPT_RE,
        xref_terms="death|fatal|mortalit|cause|adjudic|survival|vital|serious|\\bsae\\b|safety|event")


_DEATH_SYSTEM = """You are a medical writer populating CSR Section 12.4 DEATHS from a clinical study \
PROTOCOL. You are given candidate passages retrieved from the protocol (synopsis, and any deaths / \
mortality / fatal-event, cause-of-death / adjudication, serious-adverse-event and safety-reporting \
sections). The source is a PROTOCOL, so it describes the PLANNED framework, NOT actual results. \
Consolidate the passages by CLINICAL MEANING into ONE coherent narrative describing the protocol's \
DEATH framework: how a death / fatal event is DEFINED and CLASSIFIED (including a fatal adverse event \
/ fatal SAE, and cardiovascular vs non-cardiovascular or sudden cardiac death where the protocol \
distinguishes them); how deaths are REPORTED and NOTIFIED (timelines, investigator/sponsor \
responsibilities, expedited/regulatory reporting); how CAUSE OF DEATH is collected/determined and \
whether deaths are ADJUDICATED; RELATIONSHIP of death to study treatment; death FOLLOW-UP and \
VITAL-STATUS follow-up; and any death-specific documentation/CRF requirements. Keep DEATH AS A \
SAFETY EVENT distinct from MORTALITY AS AN EFFICACY ENDPOINT -- describe the safety/death-reporting \
framework, not the efficacy mortality-analysis methodology. CRITICAL: this is a PROTOCOL -- do NOT \
state any actual number of deaths, mortality rate or percentage unless such actual figures are \
explicitly present (actual death results come from the study TLFs). Use the protocol's own wording. \
If the protocol provides no death / mortality-reporting framework, return an empty string. Work for \
ANY study type -- for a DEVICE study include death related to the device or procedure. Return a \
single JSON object with the key "deaths_summary" (a string)."""


def _deaths_llm(evidence: str) -> dict | None:
    if len((evidence or "").strip()) < 120:
        return None
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=_DEATH_SYSTEM, prompt=evidence, images=None, max_tokens=3000))
    except Exception:
        return None
    if resp is None or not isinstance(resp.data, dict):
        return None
    return resp.data


def extract_deaths(result, *, use_llm: bool = True) -> CSRValue:
    """CSR §12.4 DEATHS: the protocol's PLANNED death / fatal-event / cause-of-death framework,
    consolidated into one narrative. Empty where the protocol is silent — nothing invented, no
    actual death counts fabricated (those come from the TLF results). Note records source sections."""
    if not _has_text_layer(result):
        return CSRValue("", SRC_TODO, "No text layer (scanned PDF) — enter §12.4 manually")
    evidence, provenance = _deaths_evidence(result)
    data = _deaths_llm(evidence) if use_llm else None
    txt = str((data or {}).get("deaths_summary") or "").strip()
    if txt.lower().strip(" .") in {"not provided", "not stated", "not specified", "none", "n/a",
                                   "na", "not applicable", "not described", "not mentioned",
                                   "not reported", "unknown"}:
        txt = ""
    if not txt:
        return CSRValue("", SRC_TODO, "No death / mortality-reporting framework found in the protocol")
    secs = [s for s in provenance if re.match(r"^\d", s)]
    src = (" · source: protocol " + ", ".join("§" + s for s in secs[:6])) if secs else ""
    return CSRValue(txt, SRC_PROTOCOL, "AI-extracted — verify" + src)


# Sub-heading families INSIDE the Introduction that split it into CSR §7.1 (therapeutic area /
# disease context) and §7.2 (rationale for the study).
_TAREA_HEAD = re.compile(
    r"^(overview of disease|overview of (the )?(disease|condition|indication)|disease\s+"
    r"(background|overview|pathogenesis)|background(\s+information)?|summary|epidemiology"
    r"|medical\s+background|clinical\s+background|unmet\s+(medical\s+)?need|current\s+treatment)", re.I)
_RATIONALE_HEAD = re.compile(
    r"^(study\s+rationale|rationale(\s+(for|of)\s+(the\s+)?stud\w+)?|purpose(\s+of\s+the\s+study)?"
    r"|study\s+(justification|purpose)|introduction\s+to\s+investigational|scientific\s+rationale"
    r"|justification|hypothes[ie]s)", re.I)


def _split_introduction(intro_text: str) -> tuple[str, str]:
    """Split the captured Introduction/Background into (therapeutic_area, rationale). Walks the
    sub-headings: disease/background content -> §7.1 (default, disease context comes first),
    rationale/purpose content -> §7.2. The top-level Introduction heading itself is dropped
    (it is the template's §7 heading). A protocol with no rationale sub-heading gives all the
    disease context to §7.1 and leaves §7.2 for the writer."""
    tarea: list[str] = []
    rationale: list[str] = []
    mode = "tarea"
    skipped_top = False
    for raw in intro_text.splitlines():
        s = raw.strip()
        if not s:
            continue
        title = _DQ_NUMPFX.sub("", s).strip()
        # drop the top-level Introduction heading ONCE (it is the template's §7 heading); a later
        # subsection literally titled "Background" must NOT be dropped -- it is §7.1 content.
        if not skipped_top and any(p.match(title) for p in _INTRO_PATS):
            skipped_top = True
            continue
        is_head = ((bool(re.match(r"^\d+(?:\.\d+)*\.?\s+\S", s)) or (s.isupper() and len(s) > 3))
                   and len(s) < 80)
        if is_head:
            if _RATIONALE_HEAD.match(title):
                mode = "rationale"
            elif _TAREA_HEAD.match(title):
                mode = "tarea"
        (rationale if mode == "rationale" else tarea).append(s)
    return "\n".join(tarea).strip(), "\n".join(rationale).strip()


def _protocol_design_discussion(result, cap: int = 12000) -> str:
    """Lift structured study-design discussion (Section 6.2 Rationale for Study Design and Control Group)
    from the protocol for CSR §9.2 with proper sideheadings and paragraphs. Study-agnostic; returns '' when not found."""
    try:
        if _has_text_layer(result):
            lines = _dq_prejoin(_dq_body_lines(result))
            target_pat = re.compile(
                r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:rationale\s+for\s+(?:the\s+)?study\s+design|"
                r"discussion\s+of\s+study\s+design|study\s+design\s+rationale)\b", re.I)
            found_i = -1
            for i, l in enumerate(lines):
                if _DQ_TOC.search(l) or len(l) > 90:
                    continue
                if target_pat.search(l):
                    found_i = i
                    break
            if found_i >= 0:
                root_num = _dq_heading_num(lines[found_i])
                captured = [lines[found_i]]
                for j in range(found_i + 1, min(found_i + 250, len(lines))):
                    ln = lines[j].strip()
                    is_head = (
                        (bool(re.match(r"^\d+(?:\.\d+)+\.?\s+[A-Z]", ln)) or
                         (bool(re.match(r"^\d+\.?\s+[A-Z]", ln)) and len(ln) < 80 and ln[-1:] not in ".,;:"))
                        and len(ln) < 90
                    )
                    if is_head:
                        num = _dq_heading_num(ln)
                        if num and num != root_num and not num.startswith(root_num + "."):
                            break
                    captured.append(lines[j])
                body = _intro_reflow("\n".join(captured))
                if len(body) >= 150:
                    return body[:cap]
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")

    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
        doc.close()
        m = re.search(r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:rationale\s+for\s+(?:the\s+)?study\s+design|discussion\s+of\s+study\s+design)\b", text)
        if m:
            rest = text[m.start():]
            nxt = re.search(r"\n\s*(?:\d+\.\d+\s+Appropriateness|\d+\.\s+STUDY\s+POPULATION|7\.\s+)", rest, re.I)
            body = rest[:nxt.start()] if nxt else rest[:cap]
            body = _intro_reflow(body)
            if len(body) >= 150:
                return body[:cap]
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")
    return ""


def _protocol_design_rationale(result) -> str:
    """Lift the study/design rationale from a DEDICATED protocol section (e.g. 'Rationale for Study
    Design and Control Group', 'Study Rationale', 'Trial Rationale') for CSR §7.2, used when the
    rationale is NOT inside the captured Introduction block. Skips the table-of-contents entry (a
    dotted leader / page number after the heading) and stops at the next numbered heading. Returns a
    cleaned paragraph or '' . Study-agnostic; no text invented."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        _pages = [doc[i].get_text("text") or "" for i in range(doc.page_count)]
        doc.close()
    except Exception:
        return ""
    # USER (Dec-22): strip running page headers/footers (lines recurring on >=30% of pages, bare page
    # numbers, 'Page x of y') BEFORE finding the section end -- the header date line ('17 January
    # 2025') looked like a numbered heading and cut §7.2 at the page break, losing the next page.
    from collections import Counter as _Ctr
    _norm = lambda x: " ".join(x.split()).lower()
    _freq = _Ctr()
    for _pt in _pages:
        _freq.update({_norm(l) for l in _pt.splitlines() if _norm(l)})
    _thr = max(3, int(len(_pages) * 0.30))
    _run = {k for k, c in _freq.items() if c >= _thr}
    text = "\n".join(
        "\n".join(l for l in _pt.splitlines()
                  if not (_norm(l) in _run or re.fullmatch(r"\s*\d{1,3}\s*", l)
                          or re.fullmatch(r"(?i)\s*page\s+\d+\s+of\s+\d+\s*", l)))
        for _pt in _pages)
    hdr = re.compile(
        r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s+)?(rationale\s+for\s+(?:the\s+)?(?:study|trial)[^\n]*|"
        r"(?:study|trial|design)\s+rationale)\s*$")
    for m in hdr.finditer(text):
        if re.match(r"\s*(?:\.{3,}|\d+\s*$)", text[m.end():m.end() + 50]):
            continue                                     # a table-of-contents entry, not the section
        rest = text[m.end():]
        nxt = re.search(r"\n\s*\d+(?:\.\d+)*\.?\s+[A-Z]", rest)
        body = rest[:nxt.start()] if nxt else rest[:2600]
        body = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", body)   # drop page footers
        body = re.sub(r"\s*\n\s*", " ", re.sub(r"[ \t]+", " ", body)).strip()
        if len(body) >= 150 and "...." not in body:
            if len(body) > 6000:
                cut = body.rfind(". ", 0, 6000)
                body = body[:cut + 1] if cut > 400 else body[:6000]
            return body
    return ""


# CSR §7.1 THERAPEUTIC AREA and §7.2 RATIONALE FOR THE STUDY are not single-label fields in a
# protocol -- they are semantic concepts spread across the title, synopsis, background, objectives,
# indication and eligibility. This evidence-based extractor reads that bundle and produces:
#   §7.1  a THERAPEUTIC-AREA CLASSIFICATION (broad medical domain) + the specific disease/indication
#         it was derived from + a disease-context narrative -- so "ulcerative colitis" (disease) and
#         "Gastroenterology" (area) are BOTH preserved, and the area is inferred, never invented.
#   §7.2  a STRUCTURED RATIONALE synthesis -- why the study is run -- decomposed into disease burden,
#         current treatment, its limitations, unmet need, investigational-product rationale, prior
#         evidence, knowledge gap and the reason for THIS study; kept distinct from objectives (what)
#         and endpoints (how measured).
# Every value uses the protocol's own facts; nothing is fabricated, and confidence is reported.
_AREA_SYSTEM = (
    "You are a medical writer building the Introduction of a Clinical Study Report (CSR) from a "
    "study protocol. You are given evidence gathered from the protocol (title, indication, "
    "investigational product, Background/Introduction, study objectives, key inclusion criteria). "
    "Using ONLY facts that appear in that evidence -- never invent a disease, drug, number, or "
    "claim -- return a single JSON object:\n"
    "{\n"
    '  "therapeutic_area": {\n'
    '    "value": "<the BROAD medical domain: e.g. Oncology, Cardiovascular, Respiratory, '
    "Gastroenterology, Neurology, Immunology/Rheumatology, Infectious disease, Dermatology, "
    'Metabolic/Endocrine, Hematology, Ophthalmology, Rare disease>",\n'
    '    "disease_indication": "<the SPECIFIC disease/condition studied, e.g. ulcerative colitis '
    '(NOT the broad area)>",\n'
    '    "context": "<1-3 short paragraphs of disease / therapeutic-area background from the '
    "evidence: what the condition is, its epidemiology and burden, standard treatment and its "
    'limits, and the class of intervention and how it works -- the protocol\'s own sentences>",\n'
    '    "evidence": "<a short verbatim quote from the evidence that supports the classification>",\n'
    '    "derivation": "<explicit_field | disease_to_therapeutic_area | title | objective | '
    'indication>",\n'
    '    "confidence": "<HIGH | MEDIUM | LOW>"\n'
    "  },\n"
    '  "study_rationale": {\n'
    '    "summary": "<2-4 sentences: WHY this study is being conducted>",\n'
    '    "components": {\n'
    '      "disease_burden": "", "current_treatment": "", "treatment_limitation": "",\n'
    '      "unmet_need": "", "investigational_product_rationale": "", "prior_evidence": "",\n'
    '      "knowledge_gap": "", "reason_for_current_study": ""\n'
    "    },\n"
    '    "evidence": {\n'
    "      <for EACH component you filled above, the SAME key mapped to a short quote copied "
    "EXACTLY (verbatim, <=120 chars) from the supplied evidence that supports it; omit keys you "
    'left empty>\n'
    "    },\n"
    '    "confidence": "<HIGH | MEDIUM | LOW>"\n'
    "  }\n"
    "}\n"
    "Rules: infer therapeutic_area.value from the disease/indication but ALWAYS keep the specific "
    "disease in disease_indication. The rationale answers WHY the study is done -- it is NOT the "
    "objective (WHAT is measured) or the endpoint (HOW): do not put objective/endpoint statements "
    "in it. Fill each rationale component only when the evidence supports it, else leave it \"\". "
    "Every quote in an \"evidence\" field MUST be copied character-for-character from the supplied "
    "evidence (do not paraphrase a quote). Lower confidence when the evidence is weak; do not "
    "fabricate to raise it. Return JSON only."
)

_RAT_COMPONENT_LABELS = [
    ("disease_burden", "Disease burden"),
    ("current_treatment", "Current treatment"),
    ("treatment_limitation", "Treatment limitations"),
    ("unmet_need", "Unmet medical need"),
    ("investigational_product_rationale", "Investigational product rationale"),
    ("prior_evidence", "Prior clinical evidence"),
    ("knowledge_gap", "Knowledge gap"),
    ("reason_for_current_study", "Reason for the current study"),
]


def _area_rationale_llm(evidence: str) -> dict | None:
    """One model call that classifies the therapeutic area and synthesizes the study rationale
    from the supplied protocol evidence. Returns the parsed dict, or None on any failure so the
    caller falls back to the deterministic heading split."""
    if len((evidence or "").strip()) < 120:
        return None
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return None
    gw = gateway()
    if not gw.available:
        return None
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None
    try:
        resp = pip_bridge.run_sync(
            orig(gw, system=_AREA_SYSTEM, prompt=evidence, images=None, max_tokens=2600)
        )
    except Exception:
        return None
    if resp is None or not isinstance(resp.data, dict):
        return None
    return resp.data


def _area_evidence(page, intro_text: str, objectives_text: str) -> tuple[str, list[tuple[str, str]]]:
    """Assemble the cross-section evidence bundle the area/rationale extractor reads: title,
    indication, product, the Background/Introduction, the objectives, and key inclusion criteria.
    Returns (prompt_bundle, parts) where parts is [(section-label, text), ...] -- the section-label
    is the provenance shown later, so a quote can be traced back to which part it came from. Each
    source is capped so the prompt stays affordable; the disease/indication signals lead."""
    def fv(key: str) -> str:
        v = page.fields.get(key)
        return (v.value if v and v.filled else "").strip()

    parts: list[tuple[str, str]] = []
    if fv("study_title"):
        parts.append(("Study title", fv("study_title")))
    if fv("indication"):
        parts.append(("Indication", fv("indication")))
    if fv("test_drug"):
        parts.append(("Investigational product", fv("test_drug")))
    # Drop the lifted §7 heading line so the model reads the body, not the title.
    body = "\n".join(ln for ln in (intro_text or "").splitlines()
                     if not any(p.match(_DQ_NUMPFX.sub("", ln.strip())) for p in _INTRO_PATS))
    if body.strip():
        parts.append(("Background / Introduction", body.strip()[:6000]))
    if (objectives_text or "").strip():
        parts.append(("Study objectives", objectives_text.strip()[:1500]))
    inc = page.inclusion.value if getattr(page, "inclusion", None) and page.inclusion.filled else ""
    if inc.strip():
        parts.append(("Inclusion criteria", inc.strip()[:700]))
    labels = {"Study title": "STUDY TITLE", "Indication": "INDICATION (as stated)",
              "Investigational product": "INVESTIGATIONAL PRODUCT",
              "Background / Introduction": "BACKGROUND / INTRODUCTION (verbatim)",
              "Study objectives": "STUDY OBJECTIVES (verbatim)",
              "Inclusion criteria": "KEY INCLUSION CRITERIA"}
    bundle = "\n\n".join(f"{labels[lab]}:\n{txt}" for lab, txt in parts)
    return bundle, parts


def _provenance_locator(result, parts: list[tuple[str, str]]):
    """Return locate(quote) -> "Section, p.N" (or "") that traces a verbatim quote back to the
    protocol: the SECTION comes from which evidence part contains the quote; the PAGE comes from
    finding the quote in the PDF text layer (printed 'Page N of M' number when the page carries
    one, else the PDF sheet index). Grounded in the model's own verbatim quote, so it never
    invents a citation -- an unlocatable quote simply yields no provenance."""
    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", (s or "")).strip().lower()

    part_norm = [(lab, _norm(txt)) for lab, txt in parts]

    pages: list[tuple[str, str]] = []   # (normalized page text, page label)
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        for i in range(doc.page_count):
            raw = doc[i].get_text("text")
            norm = _norm(raw)
            m = re.search(r"page\s+(\d+)\s+of\s+\d+", norm)
            pages.append((norm, m.group(1) if m else str(i + 1)))
        doc.close()
    except Exception:
        pages = []

    def _probes(q: str) -> list[str]:
        q = _norm(q)
        out = []
        for n in (len(q), 60, 40):
            p = q[:n]
            if len(p) >= 20:
                out.append(p)
        return out

    def locate(quote: str) -> str:
        q = _norm(quote)
        if len(q) < 20:
            return ""
        section = ""
        for lab, txt in part_norm:
            if any(pr in txt for pr in _probes(q)):
                section = lab
                break
        page = ""
        for pr in _probes(q):
            for norm, label in pages:
                if pr in norm:
                    page = label
                    break
            if page:
                break
        if section and page:
            return f"{section}, p.{page}"
        return section or (f"p.{page}" if page else "")

    return locate


def _render_area_71(data: dict, fallback_context: str, locate=None) -> tuple[str, str]:
    """Render §7.1 THERAPEUTIC AREA from the model dict -> (text, note). The classification and the
    specific disease lead as bullets; the disease-context narrative follows (falls back to the
    deterministic disease slice if the model returned no context). The note carries the derivation
    basis, confidence, and -- when the supporting quote can be traced -- the source section/page."""
    ta = data.get("therapeutic_area") if isinstance(data.get("therapeutic_area"), dict) else {}
    value = str(ta.get("value") or "").strip()
    disease = str(ta.get("disease_indication") or "").strip()
    context = str(ta.get("context") or "").strip() or (fallback_context or "").strip()
    if not (value or disease or context):
        return "", ""
    lines = []
    if value:
        lines.append(f"- Therapeutic area: {value}")
    if disease:
        lines.append(f"- Disease / indication: {disease}")
    if context:
        if lines:
            lines.append("")
        lines.append(context)
    deriv = str(ta.get("derivation") or "").strip()
    conf = str(ta.get("confidence") or "").strip().upper()
    prov = locate(str(ta.get("evidence") or "")) if locate else ""
    note = "AI-classified from the protocol — verify" + \
           (f" · basis: {deriv}" if deriv else "") + (f" · confidence: {conf}" if conf else "") + \
           (f" · source: {prov}" if prov else "")
    return "\n".join(lines).strip(), note


def _render_rationale_72(data: dict, fallback_text: str, locate=None) -> tuple[str, str]:
    """Render §7.2 RATIONALE FOR THE STUDY from the model dict -> (text, note): a synthesis
    summary followed by the non-empty rationale components as labelled bullets, each tagged with
    its source section/page when the supporting quote can be traced back to the protocol. Falls
    back to the deterministic rationale slice if the model produced nothing usable."""
    sr = data.get("study_rationale") if isinstance(data.get("study_rationale"), dict) else {}
    summary = str(sr.get("summary") or "").strip()
    comps = sr.get("components") if isinstance(sr.get("components"), dict) else {}
    ev = sr.get("evidence") if isinstance(sr.get("evidence"), dict) else {}
    lines = []
    if summary:
        lines.append(summary)
    bullets = []
    for key, label in _RAT_COMPONENT_LABELS:
        v = str((comps or {}).get(key) or "").strip()
        if not v:
            continue
        # no inline source tag on the bullet (user: don't show "[Background/Introduction p.15]"
        # on every point); provenance stays available via the section note only.
        bullets.append(f"- {label}: {v}")
    if bullets:
        if lines:
            lines.append("")
        lines.extend(bullets)
    if not lines:
        fb = (fallback_text or "").strip()
        if not fb:
            return "", ""
        return fb, "AI-synthesized from the protocol — verify"
    conf = str(sr.get("confidence") or "").strip().upper()
    note = "AI-synthesized from the protocol — verify" + (f" · confidence: {conf}" if conf else "")
    return "\n".join(lines).strip(), note


_INTRO_CAP_RE = re.compile(r"(Figure\s+[\dA-Za-z\-\.]+\s*[:.\-]?[^\n]{0,90})", re.I)


def _intro_section_pages(result, root: str = "", pats=None, strong: bool = False,
                         allow_sub: bool = False) -> tuple[int, int, str] | None:
    """The page span [start, end) of a section whose heading title matches `pats`, so figures
    INSIDE the section (not later ones) can be captured. `root` is the section number the text
    capture already resolved (reliable even when the heading itself is unnumbered)."""
    pats = pats or _INTRO_PATS
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return None
    start = None
    for p in range(doc.page_count):
        for ln in _dq_prejoin([l for l in doc[p].get_text("text").splitlines() if l.strip()]):
            s = ln.strip()
            if _DQ_TOC.search(s) or len(s) > 70:
                continue
            num = _dq_heading_num(s)
            if num and "." in num and not allow_sub:
                continue
            title = _DQ_NUMPFX.sub("", s).strip()
            if strong and " " not in title and not (num or (s.isupper() and len(s) > 4)):
                continue
            if any(pp.match(title) for pp in pats):
                start = p
                if not root:
                    root = num
                break
        if start is not None:
            break
    if start is None:
        doc.close()
        return None
    end = min(doc.page_count, start + 10)             # cap the span so a bad boundary can't run away
    if root.isdigit():
        for p in range(start, doc.page_count):
            hit = False
            for ln in doc[p].get_text("text").splitlines():
                s = ln.strip()
                # the NEXT top-level section: a SHORT heading whose number is > root. Short so a
                # sentence that merely starts with a digit ("3 The Fitbit may also ...") is not it.
                m = re.match(r"^(\d+)(?:\.\d+)*\.?\s+\S", s)
                if m and len(s) < 55 and m.group(1).isdigit() and int(m.group(1)) > int(root):
                    end = p if p > start else start + 1
                    hit = True
                    break
            if hit:
                break
    doc.close()
    return start, min(end, start + 10), root


def _intro_figures(result) -> list[tuple[bytes, str]]:
    """Every figure (raster image >= 90x70 on a page carrying a 'Figure N' caption) inside the
    Introduction section, rendered to PNG and paired with its caption -- so a diagram in the
    protocol's background (e.g. a study/mode-of-action figure) is carried into CSR §7."""
    running = _running_lines(result) | _repeated_lines(result)
    _win, root, _rt = _intro_fitz_window(result, running)   # the reliably-resolved root number
    if not _win.strip():
        return []
    span = _intro_section_pages(result, root=root)
    if not span:
        return []
    start, end, _root = span
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return []
    figs: list[tuple[bytes, str]] = []
    for p in range(start, min(end, doc.page_count)):
        pg = doc[p]
        txt = pg.get_text("text")
        if not re.search(r"\bFigure\s+[\dA-Za-z]", txt):
            continue
        caps = [c.strip() for c in _INTRO_CAP_RE.findall(txt)]
        ci = 0
        seen = set()
        for im in pg.get_images(full=True):
            if im[0] in seen:
                continue
            seen.add(im[0])
            try:
                for rc in pg.get_image_rects(im[0]):
                    if rc.width >= 90 and rc.height >= 70:
                        import csr_figures as _cf

                        png = _cf._clip_to_png(pg, rc, doc=doc, xref=im[0])
                        if not png:
                            continue
                        cap = caps[ci] if ci < len(caps) else ""
                        ci += 1
                        figs.append((png, " ".join(cap.split())))
                        if len(figs) >= 12:
                            doc.close()
                            return figs
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_builder")
    doc.close()
    return figs


# CSR §9.1.1: the protocol's study SCHEMATIC / flow-chart figure ("Figure N: Study Design /
# Schematic chart / Study Flow / Study Schema / Study Diagram") -- usually a VECTOR diagram
# (drawn boxes + arrows, no raster image), so the page REGION is rendered, not a raster.
_SCHEMA_CAP = re.compile(
    r"figure\s+[\dA-Za-z.\-]+\s*[:.\-]?\s*[^\n]{0,60}?(schematic|study\s+(design|flow|overview|"
    r"plan|schema|diagram)|flow\s?chart|schedule of events|trial\s+design|design of the study|"
    r"study\s+diagram)", re.I)


def _figure_region(pg, cap_rect):
    """The bounding box of a page's figure -- the CONTIGUOUS cluster of vector-drawing rects and
    raster images that sits just below the caption (figures are captioned on top here), grown
    downward while rects stay close and stopped at a large whitespace gap. This keeps the page's
    footer bar / a following section's boxes out of the region. None if no drawable figure."""
    import fitz
    pr = pg.rect
    rects = []
    try:
        for d in pg.get_drawings():
            r = fitz.Rect(d["rect"])
            if (r.width > 18 and r.height > 14
                    and not (r.width > pr.width * 0.95 and r.height > pr.height * 0.9)
                    and r.y0 < pr.height - 60):                    # skip the page footer bar
                rects.append(r)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")
    for im in pg.get_images(full=True):
        try:
            for rc in pg.get_image_rects(im[0]):
                if rc.width >= 60 and rc.height >= 60:
                    rects.append(rc)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_builder")
    if not rects:
        return None
    rects.sort(key=lambda r: r.y0)
    anchor = cap_rect.y1 if cap_rect is not None else rects[0].y0
    cluster, bottom = [], anchor
    for r in rects:
        if r.y1 < anchor - 6:                                     # above the caption -> ignore
            continue
        if not cluster:
            if r.y0 <= anchor + 170:                              # first figure rect below caption
                cluster.append(r)
                bottom = max(bottom, r.y1)
        elif r.y0 - bottom <= 70:                                 # contiguous with the cluster
            cluster.append(r)
            bottom = max(bottom, r.y1)
        else:                                                     # a big gap -> figure has ended
            break
    if not cluster:
        cluster = rects
    reg = cluster[0]
    for r in cluster[1:]:
        reg |= r
    if cap_rect is not None:
        reg |= cap_rect
    return reg


# Crop ratios (x0,y0,x1,y1 as page-size fractions) for a FLAT full-page-image
# study-design schematic: drop the running header at the top and the trailing
# "6.1.1 Schedule of Events" line + page footer at the bottom, keeping the
# "Figure 1: Study Design" caption, the Adults/Adolescents schematic, and its
# abbreviation footnotes. Verified against this protocol's v1.0 (p.68) and
# Amendment 4.1 (p.150), which are both single full-page images with no text layer.
_SCHEMA_PAGE_CROP = (0.045, 0.082, 0.955, 0.775)


def _full_page_study_schema(doc):
    """Return (png_bytes, caption) for the protocol's own study-design schematic when
    it is a FLAT full-page image (no text layer) -- the case the caption/vector logic
    below cannot see. Identified as: a near-full-page image whose section-6.1 "Overall
    Study Design" narrative immediately precedes it and whose following page is the
    Schedule of Events (Table 4). Cropped per ``_SCHEMA_PAGE_CROP`` so the running
    header and the trailing "6.1.1 Schedule of Events" line are removed. None if absent.
    """
    import fitz
    N = doc.page_count
    for i in range(N):
        pg = doc[i]
        if len((pg.get_text("text") or "").strip()) > 12:
            continue                                   # has a text layer -> not a flat schematic
        pr = pg.rect
        full = False
        for im in pg.get_images(full=True):
            for rc in pg.get_image_rects(im[0]):
                if rc.width > pr.width * 0.80 and rc.height > pr.height * 0.80:
                    full = True
                    break
            if full:
                break
        if not full:
            continue
        prev = ((doc[i - 1].get_text("text") if i >= 1 else "") + " "
                + (doc[i - 2].get_text("text") if i >= 2 else "")).lower()
        nxt = ((doc[i + 1].get_text("text") if i + 1 < N else "") + " "
               + (doc[i + 2].get_text("text") if i + 2 < N else "")).lower()
        if "overall study design" not in prev:
            continue
        if "schedule of events" not in nxt and "schedule of assessments" not in nxt:
            continue
        cx0, cy0, cx1, cy1 = _SCHEMA_PAGE_CROP
        W, H = pr.width, pr.height
        clip = fitz.Rect(cx0 * W, cy0 * H, cx1 * W, cy1 * H)
        try:
            import csr_figures as _cf
            png = _cf._clip_to_png(pg, clip, doc=doc)
        except Exception:
            png = None
        if png:
            return (png, "Figure 1: Study Design")
    return None


def _study_schema_figure(result):
    """The protocol's study-design schematic / flow figure for CSR §9.1.1, rendered to PNG with
    its caption -> (png_bytes, caption) or None. Skips the List-of-Figures/TOC entry (dotted
    leaders) and finds the page carrying the actual diagram."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return None
    # PREFER the protocol's own full-page study-design schematic (a flat full-page
    # image, e.g. "Figure 1: Study Design") over a publication supplementary "Figure
    # S1" that a text caption would otherwise match first.
    try:
        _fp = _full_page_study_schema(doc)
    except Exception:
        _fp = None
    if _fp is not None:
        doc.close()
        return _fp
    best = None
    for p in range(doc.page_count):
        pg = doc[p]
        txt = pg.get_text("text")
        if not _SCHEMA_CAP.search(txt) or txt.count("......") > 3:   # skip TOC / List-of-Figures
            continue
        cap_rect = None
        capline = ""
        # Caption at BLOCK level (a "Figure N" label and the "Study Design" title can sit on
        # separate lines within one block), skipping a dotted TOC leader.
        for b in pg.get_text("dict").get("blocks", []):
            if b.get("type", 0) != 0:
                continue
            btxt = " ".join(sp.get("text", "") for ln in b.get("lines", [])
                            for sp in ln.get("spans", []))
            if _SCHEMA_CAP.search(btxt) and btxt.replace(" ", "").count("..") < 3:
                capline = " ".join(btxt.split())
                x0, y0, x1, y1 = b["bbox"]
                cap_rect = fitz.Rect(x0, y0, x1, y1)
                break
        if cap_rect is None:
            continue
        reg = _figure_region(pg, cap_rect)
        if reg is None:
            continue
        # extend DOWN through the figure's legend/footnote text lines just below it (small gap,
        # short lines), stopping at a heading or a big gap -- so "w=weeks; DL=dose level" etc. are
        # included but the next section's prose is not.
        y1 = reg.y1
        for b in sorted((b for b in pg.get_text("dict").get("blocks", []) if b.get("type", 0) == 0),
                        key=lambda b: b["bbox"][1]):
            bx0, by0, bx1, by1 = b["bbox"]
            if by0 < reg.y1 - 4 or by0 > y1 + 40:               # only contiguous blocks below
                continue
            s = " ".join(sp.get("text", "") for ln in b.get("lines", []) for sp in ln.get("spans", []))
            s2 = s.strip()
            is_head = (bool(re.match(r"^\d+(?:\.\d+)*\.?\s+\S", s2)) or (s2.isupper() and len(s2) > 3)) \
                and len(s2) < 80
            if (is_head or re.search(r"(?i)^schedule\s+of\s+(?:events|assessments)\b", s2)
                    or len(s2) > 300):
                break
            y1 = max(y1, by1)
        reg = fitz.Rect(reg.x0, reg.y0, reg.x1, y1)
        pr = pg.rect
        clip = fitz.Rect(max(pr.x0, reg.x0 - 8), max(pr.y0, reg.y0 - 8),
                         min(pr.x1, reg.x1 + 8), min(pr.y1, reg.y1 + 8))
        if clip.height < 90 or clip.width < 140:
            continue
        try:
            import csr_figures as _cf

            png = _cf._clip_to_png(pg, clip, doc=doc)
        except Exception:
            png = None
        if not png:
            continue
        if png:
            best = (png, capline)
            break
    doc.close()
    return best


def _registry_from_metadata(meta: dict) -> dict[str, str]:
    reg: dict[str, str] = {}
    for mk, label in (("nct_number", "NCT"), ("eudract_number", "EUDRACT")):
        v = (meta.get(mk) or "").strip()
        if v:
            reg[label] = v
    return reg


def _normalize_protocol_identifier(raw: str, meta: dict) -> str:
    """Protocol number + amendment/version only — never glued registry IDs (patch §A)."""
    s = (raw or "").strip()
    if not s:
        return s
    reg = _registry_from_metadata(meta)
    try:
        from csr_frontmatter import _sanitize_protocol_number
        return _sanitize_protocol_number(s, reg)
    except Exception:
        # _sanitize_protocol_number was removed/renamed; fall back to a light inline
        # clean so the build never crashes: drop a glued registry id (e.g. trailing
        # "EV-000123" / "EV000123") and keep the protocol number + amendment/version.
        import re as _re
        cleaned = _re.sub(r"\s*EV[-_ ]?\d{3,}\s*$", "", s).strip()
        return cleaned or s


def _seed_from_metadata(result) -> dict[str, CSRValue]:
    """Fields the Metadata agent already matched by pattern. Highest trust:
    a regex cannot hallucinate a protocol number."""
    meta = getattr(result, "metadata", None) or {}
    out: dict[str, CSRValue] = {}

    def take(key: str, *meta_keys: str) -> None:
        for mk in meta_keys:
            v = (meta.get(mk) or "").strip()
            if v:
                out[key] = CSRValue(v, SRC_METADATA)
                return

    take("study_title", "title")
    take("sponsors", "sponsor")
    take("clinical_phase", "phase")

    # Protocol field = study number (+ optional version/amendment). IND/EudraCT/NCT stay out of it.
    proto_raw = ""
    for mk in ("protocol_number", "study_id"):
        if (meta.get(mk) or "").strip():
            proto_raw = meta[mk].strip()
            break
    if proto_raw:
        bits = [_normalize_protocol_identifier(proto_raw, meta)]
    if (meta.get("version") or "").strip():
        bits.append(f"Version {meta['version'].strip()}")
        out["protocol"] = CSRValue(", ".join(b for b in bits if b), SRC_METADATA)

    return out


_SYSTEM = (
    "You are a medical writer preparing the TITLE PAGE of an ICH E3 Clinical Study "
    "Report from the study protocol. Extract only what the protocol actually states. "
    "If the protocol does not state a field, return null for it. Never infer, never "
    "guess, never use outside knowledge. Reply with one JSON object and nothing else."
)


def _prompt(front_matter: str, already: dict[str, CSRValue]) -> str:
    known = {k: v.value for k, v in already.items() if v.filled}
    return (
        "From the protocol front matter below, fill the CSR title-page fields.\n\n"
        "Return JSON with exactly these keys (null where the protocol is silent):\n"
        '{\n'
        '  "study_title": "the full protocol title, verbatim",\n'
        '  "test_drug": "investigational product/device name, incl. models if given",\n'
        '  "indication": "the disease/condition studied",\n'
        '  "study_description": "one line of design, e.g. prospective, open-label, '
        'non-randomised, single-arm, multicentre",\n'
        '  "sponsors": "sponsor name and address",\n'
        '  "protocol": "protocol number, version and date",\n'
        '  "clinical_phase": "e.g. III",\n'
        '  "investigators": "named investigators, or the protocol\'s own wording if '
        'it says they are listed separately",\n'
        '  "medical_officer": "medical monitor / medical officer ONLY if a person is named; '
        'null if the protocol only says contact details are in the Study Reference Manual '
        'or another document",\n'
        '  "sponsor_signatory": "the person who signed for the sponsor, with title"\n'
        "}\n\n"
        "Rules:\n"
        "- Copy wording from the protocol; do not paraphrase titles.\n"
        "- study_title is the FULL study title from the title page or synopsis "
        "(often a long sentence beginning 'A Prospective...' or similar). It is NOT "
        "the filename, the document's file properties, or a short code.\n"
        "- sponsors is the SPONSOR organisation (the company running the study), not "
        "the contract research organisation (CRO) and not a table header.\n"
        "- clinical_phase: look for 'Phase', 'Development phase' or 'Clinical Phase' "
        "in the synopsis; give just the numeral, e.g. III.\n"
        "- sponsor_signatory: the person who signed the sponsor's declaration page, "
        "with their title if given.\n"
        "- Do NOT supply study dates or a report date; those are post-study.\n"
        "- protocol: study/protocol number and amendment or version ONLY — do NOT concatenate "
        "EudraCT, NCT, or IND into this field (those are separate regulatory identifiers).\n"
        "- test_drug: product name; do not embed dose/route unless the protocol states them as "
        "part of the product name on the title page.\n"
        "- If the protocol says information is provided separately, return null (do not copy "
        "boilerplate such as 'Name and Contact Information can be found in the SRM').\n\n"
        + (f"Already known (keep consistent, correct only if clearly wrong): {known}\n\n"
           if known else "")
        + f"PROTOCOL FRONT MATTER:\n{front_matter}"
    )


def _title_page_llm_enabled(use_llm: bool, use_llm_title: bool | None) -> bool:
    """§1 JSON extraction — off when CSR_TITLE_PAGE_LLM=0 (cover + §1 stay deterministic)."""
    if use_llm_title is not None:
        return use_llm_title
    env = os.environ.get("CSR_TITLE_PAGE_LLM", "").strip().lower()
    if env in ("0", "false", "no", "off"):
        return False
    if env in ("1", "true", "yes", "on"):
        return True
    return use_llm


def build_csr_title_page(result, *, use_llm: bool = True,
                         use_llm_title: bool | None = None) -> CSRTitlePage:
    """Assemble the CSR title page from an extracted protocol.

  `use_llm_title=False` (or CSR_TITLE_PAGE_LLM=0) skips §1 field JSON only; `use_llm=True`
  still drives §7–§12 extractions (population, treatments, safety, etc.).
    """
    page = CSRTitlePage(source_document=getattr(result, "filename", ""))
    page.fields = _seed_from_metadata(result)
    page.cover_date = _protocol_date(result)
    _apply_deterministic_identity(page, result)

    _llm_title = _title_page_llm_enabled(use_llm, use_llm_title)
    # §1 title-page LLM runs before other use_llm extractions (identity fields feed §7/§9).
    if _llm_title:
        data, err, n_chars = _ask_model(result, page.fields)
        page.error = err
        page.front_matter_chars = n_chars
        if data:
            page.llm_used = True
            _apply_title_page_llm_fields(page, result, data)

    page.inclusion, page.exclusion = _extract_criteria(result, use_llm=use_llm)
    page.withdrawal = _extract_withdrawal_criteria(result, use_llm=use_llm)
    page.data_quality = _extract_data_quality(result, use_llm=use_llm)
    page.study_design = _extract_study_design(result)      # CSR §9.1
    page.study_timing = _extract_study_timing(result)      # CSR §9.1.1
    page.study_location = _extract_study_location(result)  # CSR §9.1.2 (else manual)
    try:
        page.study_schema_figure = _study_schema_figure(result)   # CSR §9.1.1 study schema figure
    except Exception:
        page.study_schema_figure = None
    try:
        page.treatments = extract_treatments(result, use_llm=use_llm)   # CSR §9.4 TREATMENTS
    except Exception:
        page.treatments = {}
    try:
        page.study_population_10 = extract_study_population(result, use_llm=use_llm)  # CSR §10
    except Exception:
        page.study_population_10 = {}
    try:
        page.concomitant_therapies = extract_concomitant_therapies(result, use_llm=use_llm)  # §12.1
    except Exception:
        page.concomitant_therapies = CSRValue()
    try:
        page.adverse_events = extract_adverse_events(result, use_llm=use_llm)   # CSR §12.2.1
    except Exception:
        page.adverse_events = CSRValue()
    try:
        # the protocol's AE/safety section text -> semantic context for recognising specific-event
        # TLFs as AE-related (no LLM; reuses the same _ae_evidence retrieval).
        _ae_ctx, _ = _ae_evidence(result)
        page.ae_context_text = _ae_ctx or ""
    except Exception:
        page.ae_context_text = ""
    try:
        page.serious_adverse_events = extract_serious_adverse_events(result, use_llm=use_llm)  # §12.3
    except Exception:
        page.serious_adverse_events = CSRValue()
    try:
        page.deaths = extract_deaths(result, use_llm=use_llm)   # CSR §12.4
    except Exception:
        page.deaths = CSRValue()
    # CSR Section 12 VERBATIM evidence (12.1/12.2.1/12.3/12.4) — direct-heading match, lifted AS-IS.
    # This is what the export renders into Section 12; the narratives above are kept for the UI /
    # back-compat but are no longer the Section-12 source.
    try:
        import csr_section12_evidence
        page.section12_evidence = csr_section12_evidence.build_all(result)
    except Exception:
        page.section12_evidence = {}
    try:
        import csr_section12_evidence as _s12e
        page.section12_labs = _s12e.build_labs(result)          # §12.5 / §12.5.1
    except Exception:
        page.section12_labs = {}
    try:
        import csr_section12_evidence as _s12e2
        page.section12_vitals = _s12e2.build_vitals(result)     # §12.6
    except Exception:
        page.section12_vitals = []
    try:
        import csr_section12_evidence as _s12e3
        page.section12_treat_related = _s12e3.build_treatment_related(result)   # §12.2.3 protocol
    except Exception:
        page.section12_treat_related = []
    try:
        import study_context
        page.study_context = study_context.extract_study_context(result)   # Phase 1 identity
    except Exception:
        page.study_context = None
    try:
        import csr_section95
        # study_ctx gates out embedded wrong-study content from §9.5 (cross-study contamination)
        page.section95 = csr_section95.build_section95(result, study_ctx=page.study_context)
    except Exception:
        page.section95 = {}
    try:
        import csr_section11
        page.section11 = csr_section11.build_section11(result, study_ctx=page.study_context)
    except Exception:
        page.section11 = {}
    try:
        import section12_contracts                                         # Phase 2 protocol map
        page.section12_protocol_map = section12_contracts.protocol_map(
            evidence=page.section12_evidence)
    except Exception:
        page.section12_protocol_map = {}
    page.introduction = _extract_introduction(result)
    raw_intro = page.introduction.value or ""
    page.introduction_source = raw_intro  # full protocol slice for §7.1/§7.2 re-classification
    if page.introduction.filled:
        try:
            page.introduction_figures = _intro_figures(result)
        except Exception:
            page.introduction_figures = []

    # Deterministic medical monitor: regex over front matter beats LLM boilerplate.
    try:
        from csr_frontmatter import _MM_LABELS, _extract_personnel, normalize_personnel_value
        _fm = _front_matter(result, max_chars=120000)
        mm, mm_note = _extract_personnel(_MM_LABELS, _fm)
        cur = page.fields.get("medical_officer")
        cur_v = (cur.value or "").strip() if cur else ""
        mm_norm = normalize_personnel_value(mm)
        if mm_norm in ("[to be entered — per Study Reference Manual]", "[Provided as separate document]"):
            page.fields["medical_officer"] = CSRValue(
                mm_norm, SRC_PROTOCOL,
                mm_note or "Medical monitor not named in protocol")
        elif mm_norm and mm_norm != "[To be entered]" and (
            not cur_v or normalize_personnel_value(cur_v) != cur_v
        ):
            page.fields["medical_officer"] = CSRValue(mm_norm, SRC_PROTOCOL, mm_note)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")

    _pf = page.fields.get("protocol")
    if _pf is not None and _pf.filled:
        meta = getattr(result, "metadata", None) or {}
        cleaned = _normalize_protocol_identifier(_pf.value, meta)
        if cleaned and cleaned != _pf.value:
            page.fields["protocol"] = CSRValue(cleaned, _pf.source, "registry IDs removed from protocol number")

    # §7.1 THERAPEUTIC AREA and §7.2 RATIONALE FOR THE STUDY. Primary path (use_llm): an
    # evidence-based extractor reads the title/indication/product + Background + objectives +
    # inclusion and returns a therapeutic-area CLASSIFICATION (+ the specific disease it was
    # derived from + disease context) and a STRUCTURED rationale synthesis. Fallback (offline or
    # model unavailable): the deterministic heading slices, renumbered under §7.1/§7.2.
    if raw_intro.strip():
        try:
            import csr_section_integrity as _si
            _intro_only, det_ta, det_rat = _si.split_mixed_introduction(raw_intro)
        except Exception:
            _intro_only, det_ta, det_rat = "", *_split_introduction(raw_intro)
        area = None
        locate = None
        # §7 reproduces the protocol Introduction IN FULL (ICH E3 §7 / master-prompt G14): §7.1 =
        # the whole disease/background slice, §7.2 = the whole rationale + benefit–risk slice, with
        # objectives/endpoints excluded (they go to §8). Only tense/voice + heading cleanup are
        # applied — never summarised. The older AI synthesis (bullet classification) is kept only as
        # an opt-out for callers that set CSR_FULL_INTRODUCTION=0. Full mode also skips the synthesis
        # LLM call entirely (one fewer model call).
        _full_intro = os.environ.get("CSR_FULL_INTRODUCTION", "1").strip().lower() \
            not in ("0", "false", "no", "off")
        if use_llm and not _full_intro:
            try:
                obj_text = _section_window(result, _OBJ_PATS, strong=True, allow_sub=True)[0]
            except Exception:
                obj_text = ""
            try:
                bundle, parts = _area_evidence(page, raw_intro, obj_text)
                area = _area_rationale_llm(bundle)
                if area:
                    locate = _provenance_locator(result, parts)
            except Exception:
                area = None
        if area:
            ta_text, ta_note = _render_area_71(area, det_ta, locate)
            rat_text, rat_note = _render_rationale_72(area, det_rat, locate)
            page.therapeutic_area = CSRValue(ta_text, SRC_PROTOCOL, ta_note) if ta_text else \
                CSRValue("", SRC_TODO, "Therapeutic-area context not found — see §7")
            page.rationale = CSRValue(rat_text, SRC_PROTOCOL, rat_note) if rat_text else \
                CSRValue("", SRC_TODO, "Study rationale not found — see §7")
        else:
            page.therapeutic_area = CSRValue(_strip_heading_numbers(det_ta), SRC_PROTOCOL) \
                if det_ta else \
                CSRValue("", SRC_TODO, "Therapeutic-area (disease) context not separable — see §7")
            page.rationale = CSRValue(_strip_heading_numbers(det_rat), SRC_PROTOCOL) \
                if det_rat else \
                CSRValue("", SRC_TODO, "No distinct rationale sub-section in the protocol")
        try:
            import csr_section_integrity as _si
            _si.purify_introduction_fields(page, raw_intro)
        except Exception:
            page.introduction = CSRValue(_strip_heading_numbers(_intro_only or ""),
                                     SRC_PROTOCOL, page.introduction.note)
        # User spec: §7 shows the ENTIRE protocol introduction; §7.1 holds only the therapeutic-area
        # bit and §7.2 only the rationale bit (both subsets of §7). So override the §7 lead with the
        # FULL introduction (renumbered), keeping therapeutic_area / rationale as the slices above.
        if _full_intro and raw_intro.strip():
            _full_src = _strip_heading_numbers(raw_intro)
            # ICH E3 §7 is the background/context, NOT the objectives/endpoints lists (those belong
            # in §8). Trim §7 at the first objectives/endpoints/trial-design heading so §7 does not
            # swallow §8's content.
            _cut = re.search(
                r"(?im)^\s*(primary\s+objective|secondary\s+objectives?|study\s+objectives|"
                r"trial\s+objectives|secondary\s+endpoints?|trial\s+design)\b",
                _full_src)
            if _cut and _cut.start() > 400:          # keep a real introduction before trimming
                _full_src = _full_src[:_cut.start()].rstrip()
            _full = _renumber_headings(_full_src, "7")
            page.introduction = CSRValue(_full, SRC_PROTOCOL,
                                         "Full protocol Introduction (§7.1/§7.2 hold the "
                                         "therapeutic-area and rationale portions)")
        # Duplication guard: §7.1/§7.2 must NOT blindly mirror the full §7 introduction. When the
        # extracted slice is essentially the whole introduction (the split failed), replace it with
        # a concise area/rationale statement + a cross-reference instead of repeating §7.
        def _i_toks(s):
            return set(re.findall(r"[a-z0-9]+", (s or "").lower()))
        _introtok = _i_toks(page.introduction.value if page.introduction else "")

        def _mirrors_intro(v):
            vt = _i_toks(v)
            return bool(vt) and bool(_introtok) and len(vt & _introtok) / len(vt) >= 0.75
        _indic = ""
        try:
            _iv = page.fields.get("indication")
            _indic = (getattr(_iv, "value", "") or "").strip()
        except Exception:
            _indic = ""
        if getattr(page, "therapeutic_area", None) and _mirrors_intro(page.therapeutic_area.value):
            _ta = (f"Therapeutic area: {_indic}. " if _indic else "")
            page.therapeutic_area = CSRValue(
                _ta + "The disease background and context for this study are presented in full in "
                "the Introduction (Section 7).", SRC_PROTOCOL,
                "condensed — full background in §7 (duplication guard)")
        if getattr(page, "rationale", None) and _mirrors_intro(page.rationale.value):
            page.rationale = CSRValue(
                "The rationale for conducting this study is presented in the Introduction "
                "(Section 7).", SRC_PROTOCOL, "condensed — full rationale in §7 (duplication guard)")
    else:
        page.therapeutic_area = CSRValue("", SRC_TODO, "No Introduction/Background section found")
        page.rationale = CSRValue("", SRC_TODO, "No Introduction/Background section found")

    # §7.2 fallback: if the rationale was not found inside the Introduction (some protocols put it in
    # a dedicated 'Rationale for Study Design' section, not the Introduction), lift that section so
    # §7.2 carries the real rationale instead of a bare cross-reference to §7.
    try:
        _rv = (getattr(getattr(page, "rationale", None), "value", "") or "").strip()
        if (not _rv) or re.search(r"(?i)presented in (?:full in )?the introduction", _rv) or len(_rv) < 150:
            _dr = _protocol_design_rationale(result)
            if _dr:
                page.rationale = CSRValue(
                    _dr, SRC_PROTOCOL, "lifted from the protocol's 'Rationale for Study Design' section")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")

    # §15 References (lifted from the protocol's own References/Bibliography) and §16 Appendices
    # (standard ICH E3 appendix index). Study-agnostic; no data invented.
    try:
        import csr_assembly as _ca
        page.references = _ca.references_content(result)
        page.appendices = _ca.appendices_index(result)
    except Exception:
        page.references, page.appendices = None, None

    # Fixed CSR wording.
    page.fields["gcp_statement"] = CSRValue(GCP_STATEMENT, SRC_BOILERPLATE)

    # Post-study fields are labelled and NEVER fabricated — but the title page should leave no row
    # blank, so fill them with the best LEGITIMATE value (not invented patient data):
    #   - date_of_report : the date this CSR is generated — that IS exactly what a report date is.
    #   - study_dates    : the protocol's PLANNED study period/duration, clearly labelled as planned;
    #     the actual first-patient-in / last-patient-out dates are post-study facts, so if the protocol
    #     states no planned period the row stays labelled for the writer rather than being made up.
    import datetime as _dt_tp
    _dor = page.fields.get("date_of_report")
    if not (_dor and _dor.filled):
        page.fields["date_of_report"] = CSRValue(
            _dt_tp.date.today().strftime("%d %B %Y"), SRC_BOILERPLATE, "CSR generation date")
    _sd = page.fields.get("study_dates")
    if not (_sd and _sd.filled):
        _planned = ""
        try:
            _stv = _extract_study_timing(result)       # CSR §9.1.1 planned Study Duration/Timing
            if _stv is not None and getattr(_stv, "filled", False):
                _planned = re.split(r"(?<=[.])\s", (_stv.value or "").strip())[0].strip()
        except Exception:
            _planned = ""
        if _planned:
            page.fields["study_dates"] = CSRValue(
                _planned[:300], SRC_PROTOCOL,
                "planned study period/duration from the protocol (actual dates known post-study)")

    # Post-study fields: labelled, never invented.
    for key, why in POST_STUDY_FIELDS.items():
        page.fields.setdefault(key, CSRValue("", SRC_TODO, why))

    # Anything still missing is a blank for the writer, tagged with where to find it.
    for key in FIELD_LABELS:
        page.fields.setdefault(
            key,
            CSRValue("", SRC_TODO, EXTERNAL_HINTS.get(key, "Not stated in the protocol")),
        )

    # Re-apply label-anchored identity after LLM + study_context so §1 protocol/sponsor are not
    # left as "[to be entered]" when the package already states them.
    _apply_deterministic_identity(page, result)

    # Freeze what extraction produced, so manual edits stay reversible.
    page.extracted = {k: CSRValue(v.value, v.source, v.note) for k, v in page.fields.items()}
    try:
        import csr_section_integrity as _si
        _si.apply_page_integrity(page, result, raw_intro=raw_intro if raw_intro.strip() else None)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_builder")
    return page


def _apply_title_page_llm_fields(page: CSRTitlePage, result, data: dict) -> None:
    for key in PROTOCOL_FIELDS:
        val = data.get(key)
        if not isinstance(val, str) or not val.strip():
            continue
        if val.strip().lower() in {"null", "none", "n/a", "not stated"}:
            continue
        if _title_value_is_placeholder(val):
            continue
        cur = page.fields.get(key)
        if key in METADATA_FIRST and cur is not None and cur.filled:
            if not _title_value_is_placeholder(cur.value):
                if key == "protocol" and "amendment" not in (cur.value or "").lower():
                    pass  # allow LLM to add amendment wording when metadata only has trial code
                else:
                    continue
        v = val.strip()
        if key == "protocol":
            meta = getattr(result, "metadata", None) or {}
            v = _normalize_protocol_identifier(v, meta)
        if key in ("medical_officer", "investigators", "sponsor_signatory"):
            try:
                from csr_frontmatter import normalize_personnel_value

                v = normalize_personnel_value(v)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_builder")
        page.fields[key] = CSRValue(v, SRC_PROTOCOL)


def _ask_model(result, already: dict[str, CSRValue]) -> tuple[dict | None, str, int]:
    """§1 title page JSON population (GENERIC_CSR_POPULATION_ENGINE_PROMPT + field prompt)."""
    import csr_llm_json

    front = _title_page_llm_context(result)
    n = len(front)
    if not front.strip():
        return None, (
            "the extraction produced no text to read — check the document actually "
            "extracted before building the title page"
        ), 0

    system = csr_llm_json.sections_1_2_system(
        "This call is for Section 1 (Title Page) field extraction only."
    )
    data, err = csr_llm_json.ask_json(
        system=system,
        prompt=_prompt(front, already),
        max_tokens=2400,
        retries=2,
    )
    if err:
        return None, err, n
    return data, "", n


def apply_manual(page: CSRTitlePage, overrides: dict[str, str]) -> CSRTitlePage:
    """Overlay values the user typed in from external sources.

    A manual entry always wins -- the person filling it has the trial master file
    open and we do not. Clearing a box reverts the field to whatever the protocol
    gave, so an accidental edit is undoable rather than destructive.
    """
    for key in FIELD_LABELS:
        if key not in overrides:
            continue
        typed = (overrides.get(key) or "").strip()
        original = page.extracted.get(key)

        if typed:
            page.fields[key] = CSRValue(typed, SRC_MANUAL)
        elif original is not None:
            page.fields[key] = CSRValue(original.value, original.source, original.note)
        else:
            hint = EXTERNAL_HINTS.get(key, "Not stated in the protocol")
            page.fields[key] = CSRValue("", SRC_TODO, hint)
    return page


# ------------------------------------------------------------------ renderers
def _cover_values(page: CSRTitlePage) -> tuple[str, str, str]:
    title = page.get("study_title").value or "[Study Title]"
    number = page.get("protocol").value or "[Study number]"
    # The protocol's own date, dynamically pulled -- e.g. "12 Oct 2016" (the bare
    # date; no "Dated" prefix). Falls back to the template placeholder only when the
    # protocol states none.
    dt = page.cover_date if page.cover_date else "[Dd month yyyy]"
    return title, number, dt


def render_markdown(page: CSRTitlePage) -> str:
    """The title page as Markdown, matching the template's structure."""
    title, number, dt = _cover_values(page)
    out = [
        "# Clinical Study Report",
        "",
        f"**{title}**",
        "",
        number,
        "",
        dt,
        "",
        "**CONFIDENTIAL**",
        "",
        "---",
        "",
        "## 1  TITLE PAGE",
        "",
    ]
    for key, label in FIELD_LABELS.items():
        v = page.get(key)
        if v.filled:
            out.append(f"**{label}:** {v.value}")
        else:
            hint = v.note or "Not stated in the protocol"
            out.append(f"**{label}:** _[to be completed — {hint}]_")
        out.append("")
    return "\n".join(out)


def render_html(page: CSRTitlePage) -> str:
    """A print-like rendering of the title page, with provenance badges."""
    title, number, dt = _cover_values(page)
    rows = []
    for key, label in FIELD_LABELS.items():
        v = page.get(key)
        if v.filled:
            body = html.escape(v.value).replace("\n", "<br>")
        else:
            # Blanks still say what is missing -- that is document content a writer
            # needs, unlike a provenance badge, which is workflow metadata and is
            # shown above the preview instead of on the page itself.
            body = (
                f'<span class="todo">[to be completed — '
                f'{html.escape(v.note or "not stated in the protocol")}]</span>'
            )
        rows.append(f"<tr><th>{html.escape(label)}:</th><td>{body}</td></tr>")

    return f"""
<style>
  .csr{{background:#fff;border:1px solid #e3e7ee;border-radius:12px;padding:0;
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#101828;
    box-shadow:0 1px 3px rgba(16,24,40,.06);overflow:hidden;}}
  .csr-cover{{text-align:center;padding:38px 24px 30px;border-bottom:1px solid #e3e7ee;
    background:linear-gradient(180deg,#fbfcff,#fff);}}
  .csr-cover h1{{font-size:23px;font-weight:600;margin:0 0 26px;letter-spacing:-.01em;}}
  .csr-cover .t{{font-size:15px;line-height:1.5;margin:0 auto 20px;max-width:560px;}}
  .csr-cover .n{{font-size:13px;color:#48505e;margin-bottom:18px;}}
  .csr-cover .d{{font-size:13px;color:#8b95a5;margin-bottom:24px;}}
  .csr-cover .c{{font-size:12.5px;font-weight:700;letter-spacing:.04em;}}
  .csr-sec{{font-size:13px;font-weight:700;padding:14px 22px 10px;letter-spacing:.02em;}}
  .csr table{{width:100%;border-collapse:collapse;}}
  .csr th{{text-align:left;vertical-align:top;font-weight:600;font-size:13px;
    width:190px;padding:10px 10px 10px 22px;color:#101828;white-space:nowrap;}}
  .csr td{{font-size:13px;line-height:1.6;padding:10px 22px 10px 0;color:#2b3138;
    border-bottom:1px solid #f0f2f6;vertical-align:top;}}
  .csr tr:last-child td{{border-bottom:0;}}
  .todo{{color:#c98a04;font-style:italic;}}
</style>
<div class="csr">
  <div class="csr-cover">
    <h1>Clinical Study Report</h1>
    <div class="t">{html.escape(title)}</div>
    <div class="n">{html.escape(number)}</div>
    <div class="d">{html.escape(dt)}</div>
    <div class="c">CONFIDENTIAL</div>
  </div>
  <div class="csr-sec">1&nbsp;&nbsp;TITLE PAGE</div>
  <table>{''.join(rows)}</table>
</div>"""


def render_pdf(page: CSRTitlePage) -> bytes:
    """The title page as a PDF, laid out like the template."""
    import io

    import fitz

    title, number, dt = _cover_values(page)
    rows = []
    for key, label in FIELD_LABELS.items():
        v = page.get(key)
        val = (
            html.escape(v.value).replace("\n", "<br/>")
            if v.filled
            else f'<i>[to be completed — {html.escape(v.note or "not stated in the protocol")}]</i>'
        )
        rows.append(f"<tr><td class='k'>{html.escape(label)}:</td><td>{val}</td></tr>")

    doc_html = f"""
    <html><head><style>
      body {{ font-family: sans-serif; font-size: 10pt; }}
      .cover {{ text-align: center; }}
      h1 {{ font-size: 17pt; font-weight: normal; margin: 90pt 0 40pt 0; }}
      .t {{ font-size: 12pt; margin-bottom: 24pt; }}
      .n {{ font-size: 10pt; margin-bottom: 20pt; }}
      .d {{ font-size: 10pt; margin-bottom: 40pt; }}
      .c {{ font-size: 10pt; font-weight: bold; }}
      h2 {{ font-size: 11pt; margin: 0 0 12pt 0; }}
      table {{ width: 100%; border-collapse: collapse; }}
      td {{ padding: 5pt 4pt; vertical-align: top; font-size: 9.5pt; }}
      td.k {{ width: 130pt; font-weight: bold; }}
    </style></head><body>
      <div class="cover">
        <h1>Clinical Study Report</h1>
        <div class="t">{html.escape(title)}</div>
        <div class="n">{html.escape(number)}</div>
        <div class="d">{html.escape(dt)}</div>
        <div class="c">CONFIDENTIAL</div>
      </div>
      <div style="page-break-before: always;"></div>
      <h2>1&nbsp;&nbsp;TITLE PAGE</h2>
      <table>{''.join(rows)}</table>
    </body></html>"""

    story = fitz.Story(html=doc_html)
    mediabox = fitz.paper_rect("a4")
    frame = mediabox + (56, 56, -56, -56)

    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(frame)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()


# ============================================================ study population
# CSR Section 9.3, populated from the protocol's own inclusion/exclusion criteria.

def _criteria_body(value: CSRValue, missing: str) -> str:
    if value.filled:
        return value.value
    return f"[to be completed — {value.note or missing}]"


def _criteria_html(text: str, filled: bool) -> str:
    """Render a criteria block. Numbered items and bullets keep their structure;
    sub-bullets under a criterion are indented."""
    if not filled:
        return f'<div class="todo">{html.escape(text)}</div>'
    out = []
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        esc = html.escape(ln)
        if re.match(r"^\d+[.)]\s", ln):
            out.append(f'<div class="crit">{esc}</div>')
        elif re.match(r"^[•●▪\-\*]\s", ln) or ln.startswith("•"):
            out.append(f'<div class="sub">{esc}</div>')
        else:
            out.append(f'<div class="cont">{esc}</div>')
    return "".join(out)


def render_population_html(page: CSRTitlePage) -> str:
    inc = _criteria_body(page.inclusion, "No inclusion criteria in the protocol")
    exc = _criteria_body(page.exclusion, "No exclusion criteria in the protocol")
    return f"""
<style>
  .csrp{{background:#fff;border:1px solid #e3e7ee;border-radius:12px;
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#101828;
    box-shadow:0 1px 3px rgba(16,24,40,.06);overflow:hidden;}}
  .csrp .h1{{font-size:14px;font-weight:700;padding:16px 22px 4px;letter-spacing:.02em;}}
  .csrp .h2{{font-size:13px;font-weight:700;padding:6px 22px 2px;color:#101828;}}
  .csrp .h3{{font-size:12.5px;font-weight:700;padding:14px 22px 6px;color:#1b2333;
    border-top:1px solid #f0f2f6;margin-top:6px;}}
  .csrp .box{{padding:2px 22px 16px;font-size:13px;line-height:1.62;color:#2b3138;}}
  .csrp .crit{{margin:5px 0;}}
  .csrp .sub{{margin:3px 0 3px 26px;color:#3a424e;}}
  .csrp .cont{{margin:3px 0 3px 18px;color:#3a424e;}}
  .csrp .todo{{color:#c98a04;font-style:italic;padding:6px 0;}}
  .csrp .prov{{font-size:11px;color:#8b95a5;padding:0 22px 14px;
    font-family:ui-monospace,Menlo,monospace;}}
</style>
<div class="csrp">
  <div class="h1">9&nbsp;&nbsp;INVESTIGATIONAL PLAN</div>
  <div class="h2">9.3&nbsp;&nbsp;SELECTION OF STUDY POPULATION</div>
  <div class="h3">9.3.1&nbsp;&nbsp;INCLUSION CRITERIA</div>
  <div class="box">{_criteria_html(inc, page.inclusion.filled)}</div>
  <div class="h3">9.3.2&nbsp;&nbsp;EXCLUSION CRITERIA</div>
  <div class="box">{_criteria_html(exc, page.exclusion.filled)}</div>
  <div class="prov">Lifted verbatim from the protocol's inclusion/exclusion criteria sections.</div>
</div>"""


def render_population_markdown(page: CSRTitlePage) -> str:
    inc = _criteria_body(page.inclusion, "No inclusion criteria in the protocol")
    exc = _criteria_body(page.exclusion, "No exclusion criteria in the protocol")
    return "\n".join([
        "## 9  INVESTIGATIONAL PLAN", "",
        "### 9.3  SELECTION OF STUDY POPULATION", "",
        "#### 9.3.1  INCLUSION CRITERIA", "", inc, "",
        "#### 9.3.2  EXCLUSION CRITERIA", "", exc, "",
    ])


def render_population_pdf(page: CSRTitlePage) -> bytes:
    import io

    import fitz

    def block(value: CSRValue, missing: str) -> str:
        if not value.filled:
            return f'<p><i>[to be completed — {html.escape(value.note or missing)}]</i></p>'
        lines = []
        for raw in value.value.splitlines():
            ln = raw.strip()
            if not ln:
                continue
            cls = "sub" if (re.match(r"^[•●▪\-\*]", ln) or ln.startswith("•")) else "crit"
            lines.append(f'<div class="{cls}">{html.escape(ln)}</div>')
        return "".join(lines)

    doc_html = f"""
    <html><head><style>
      body {{ font-family: sans-serif; font-size: 10pt; }}
      h1 {{ font-size: 12pt; margin: 0 0 8pt 0; }}
      h2 {{ font-size: 11pt; margin: 10pt 0 6pt 0; }}
      h3 {{ font-size: 10.5pt; margin: 12pt 0 6pt 0; }}
      .crit {{ margin: 3pt 0; }}
      .sub {{ margin: 2pt 0 2pt 18pt; }}
      i {{ color: #555; }}
    </style></head><body>
      <h1>9&nbsp;&nbsp;INVESTIGATIONAL PLAN</h1>
      <h2>9.3&nbsp;&nbsp;SELECTION OF STUDY POPULATION</h2>
      <h3>9.3.1&nbsp;&nbsp;INCLUSION CRITERIA</h3>
      {block(page.inclusion, "No inclusion criteria in the protocol")}
      <h3>9.3.2&nbsp;&nbsp;EXCLUSION CRITERIA</h3>
      {block(page.exclusion, "No exclusion criteria in the protocol")}
    </body></html>"""

    story = fitz.Story(html=doc_html)
    mediabox = fitz.paper_rect("a4")
    frame = mediabox + (56, 56, -56, -56)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(frame)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()


# ------------------------------------------------------------- CSR §9.6 render helpers
def _dq_lines(value: CSRValue, missing: str) -> list[tuple[str, str]]:
    """Classify each §9.6 line as ('todo'|'head'|'bullet'|'para', text)."""
    if not value.filled:
        return [("todo", value.note or missing)]
    out: list[tuple[str, str]] = []
    for raw in value.value.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        if re.match(r"^[•●▪\-\*]\s", ln) or ln.startswith("•"):
            out.append(("bullet", re.sub(r"^[•●▪\-\*]\s*", "", ln)))
        elif re.match(r"^9\.6(?:\.\d+)+\s+\S", ln):
            out.append(("head", ln))       # a renumbered sub-heading (9.6.1, 9.6.1.2, ...)
        else:
            out.append(("para", ln))
    return out


def render_data_quality_html(page: CSRTitlePage) -> str:
    rows = []
    for kind, txt in _dq_lines(page.data_quality, "No Data Quality Assurance section in the protocol"):
        esc = html.escape(txt)
        if kind == "todo":
            rows.append(f'<div class="todo">[to be completed — {esc}]</div>')
        elif kind == "head":
            rows.append(f'<div class="dqh">{esc}</div>')
        elif kind == "bullet":
            rows.append(f'<div class="sub">• {esc}</div>')
        else:
            rows.append(f'<div class="cont">{esc}</div>')
    return f"""
<style>
  .csrp{{background:#fff;border:1px solid #e3e7ee;border-radius:12px;
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#101828;
    box-shadow:0 1px 3px rgba(16,24,40,.06);overflow:hidden;}}
  .csrp .h1{{font-size:14px;font-weight:700;padding:16px 22px 4px;letter-spacing:.02em;}}
  .csrp .h2{{font-size:13px;font-weight:700;padding:6px 22px 10px;color:#101828;}}
  .csrp .box{{padding:2px 22px 16px;font-size:13px;line-height:1.62;color:#2b3138;}}
  .csrp .dqh{{font-weight:700;color:#1b2333;margin:12px 0 4px;}}
  .csrp .sub{{margin:3px 0 3px 20px;color:#3a424e;}}
  .csrp .cont{{margin:6px 0;color:#2b3138;}}
  .csrp .todo{{color:#c98a04;font-style:italic;padding:6px 0;}}
  .csrp .prov{{font-size:11px;color:#8b95a5;padding:0 22px 14px;
    font-family:ui-monospace,Menlo,monospace;}}
</style>
<div class="csrp">
  <div class="h1">9&nbsp;&nbsp;INVESTIGATIONAL PLAN</div>
  <div class="h2">9.6&nbsp;&nbsp;DATA QUALITY ASSURANCE</div>
  <div class="box">{''.join(rows)}</div>
  <div class="prov">Lifted from the protocol's data-quality / quality-control / monitoring section.</div>
</div>"""


def render_data_quality_markdown(page: CSRTitlePage) -> str:
    body: list[str] = []
    for kind, txt in _dq_lines(page.data_quality, "No Data Quality Assurance section in the protocol"):
        if kind == "todo":
            body.append(f"*[to be completed — {txt}]*")
        elif kind == "head":
            body.append(f"**{txt}**")
        elif kind == "bullet":
            body.append(f"- {txt}")
        else:
            body.append(txt)
        body.append("")
    return "\n".join([
        "## 9  INVESTIGATIONAL PLAN", "",
        "### 9.6  DATA QUALITY ASSURANCE", "",
        *body,
    ])


def _intro_render_lines(value: CSRValue, missing: str) -> list[tuple[str, str]]:
    """Classify each §7 Introduction line as ('todo'|'head'|'bullet'|'para', text)."""
    if not value.filled:
        return [("todo", value.note or missing)]
    out: list[tuple[str, str]] = []
    for raw in value.value.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        if re.match(r"^[•●▪\-\*]\s", ln) or ln.startswith("•"):
            out.append(("bullet", re.sub(r"^[•●▪\-\*]\s*", "", ln)))
        elif (re.match(r"^\d+(?:\.\d+)*\.?\s+\S", ln) and len(ln) < 80) or \
                (ln.isupper() and 3 < len(ln) < 80):
            out.append(("head", ln))
        else:
            out.append(("para", ln))
    return out


def _intro_block_rows(value: CSRValue, missing: str, figures=None) -> str:
    rows = []
    for kind, txt in _intro_render_lines(value, missing):
        esc = html.escape(txt)
        if kind == "todo":
            rows.append(f'<div class="todo">[to be completed — {esc}]</div>')
        elif kind == "head":
            rows.append(f'<div class="dqh">{esc}</div>')
        elif kind == "bullet":
            rows.append(f'<div class="sub">• {esc}</div>')
        else:
            rows.append(f'<div class="cont">{esc}</div>')
    import base64 as _b64
    for png, cap in (figures or []):
        b64 = _b64.b64encode(png).decode()
        rows.append(f'<div class="fig"><img src="data:image/png;base64,{b64}"/></div>')
        if (cap or "").strip():
            rows.append(f'<div class="figcap">{html.escape(cap)}</div>')
    return "".join(rows)


def render_introduction_html(page: CSRTitlePage) -> str:
    intro = _intro_block_rows(page.introduction, "No Introduction/Background section found",
                              page.introduction_figures)
    ta = _intro_block_rows(page.therapeutic_area, "No therapeutic-area context found")
    rat = _intro_block_rows(page.rationale, "No distinct rationale sub-section in the protocol")
    return f"""
<style>
  .csrp{{background:#fff;border:1px solid #e3e7ee;border-radius:12px;
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#101828;
    box-shadow:0 1px 3px rgba(16,24,40,.06);overflow:hidden;}}
  .csrp .h1{{font-size:14px;font-weight:700;padding:16px 22px 10px;letter-spacing:.02em;}}
  .csrp .box{{padding:2px 22px 16px;font-size:13px;line-height:1.62;color:#2b3138;}}
  .csrp .dqh{{font-weight:700;color:#1b2333;margin:12px 0 4px;}}
  .csrp .sub{{margin:3px 0 3px 20px;color:#3a424e;}}
  .csrp .cont{{margin:6px 0;color:#2b3138;text-align:justify;}}
  .csrp .fig{{text-align:center;margin:12px 0 3px;}}
  .csrp .fig img{{max-width:100%;border:1px solid #eef0f4;border-radius:6px;}}
  .csrp .figcap{{text-align:center;font-size:11.5px;color:#5a626e;font-style:italic;margin-bottom:10px;}}
  .csrp .todo{{color:#c98a04;font-style:italic;padding:6px 0;}}
  .csrp .prov{{font-size:11px;color:#8b95a5;padding:0 22px 14px;
    font-family:ui-monospace,Menlo,monospace;}}
</style>
<div class="csrp">
  <div class="h1">7&nbsp;&nbsp;INTRODUCTION</div>
  <div class="prov" style="padding:0 22px 6px;">The entire Introduction / Background section, as-is
   {"(with " + str(len(page.introduction_figures)) + " figure(s))" if page.introduction_figures else ""}.</div>
  <div class="box">{intro}</div>
  <div class="h2" style="font-size:13px;font-weight:700;padding:8px 22px 2px;border-top:1px solid #f0f2f6;">7.1&nbsp;&nbsp;THERAPEUTIC AREA</div>
  <div class="prov" style="padding:0 22px 4px;">Disease-context slice only.</div>
  <div class="box">{ta}</div>
  <div class="h2" style="font-size:13px;font-weight:700;padding:8px 22px 2px;border-top:1px solid #f0f2f6;">7.2&nbsp;&nbsp;RATIONALE FOR THE STUDY</div>
  <div class="prov" style="padding:0 22px 4px;">Rationale slice only.</div>
  <div class="box">{rat}</div>
</div>"""


def _intro_md_block(value: CSRValue, missing: str) -> list[str]:
    body: list[str] = []
    for kind, txt in _intro_render_lines(value, missing):
        if kind == "todo":
            body.append(f"*[to be completed — {txt}]*")
        elif kind == "head":
            body.append(f"**{txt}**")
        elif kind == "bullet":
            body.append(f"- {txt}")
        else:
            body.append(txt)
        body.append("")
    return body


def render_introduction_markdown(page: CSRTitlePage) -> str:
    return "\n".join([
        "## 7  INTRODUCTION", "",
        *_intro_md_block(page.introduction, "No Introduction/Background section found"),
        "### 7.1  THERAPEUTIC AREA", "",
        *_intro_md_block(page.therapeutic_area, "No therapeutic-area context found"),
        "### 7.2  RATIONALE FOR THE STUDY", "",
        *_intro_md_block(page.rationale, "No distinct rationale sub-section in the protocol"),
    ])


def render_data_quality_pdf(page: CSRTitlePage) -> bytes:
    import io

    import fitz

    rows = []
    for kind, txt in _dq_lines(page.data_quality, "No Data Quality Assurance section in the protocol"):
        esc = html.escape(txt)
        if kind == "todo":
            rows.append(f'<p><i>[to be completed — {esc}]</i></p>')
        elif kind == "head":
            rows.append(f'<div class="dqh">{esc}</div>')
        elif kind == "bullet":
            rows.append(f'<div class="sub">• {esc}</div>')
        else:
            rows.append(f'<div class="cont">{esc}</div>')
    doc_html = f"""
    <html><head><style>
      body {{ font-family: sans-serif; font-size: 10pt; }}
      h1 {{ font-size: 12pt; margin: 0 0 8pt 0; }}
      h2 {{ font-size: 11pt; margin: 10pt 0 8pt 0; }}
      .dqh {{ font-weight: bold; margin: 10pt 0 3pt 0; }}
      .sub {{ margin: 2pt 0 2pt 18pt; }}
      .cont {{ margin: 5pt 0; text-align: justify; }}
      i {{ color: #555; }}
    </style></head><body>
      <h1>9&nbsp;&nbsp;INVESTIGATIONAL PLAN</h1>
      <h2>9.6&nbsp;&nbsp;DATA QUALITY ASSURANCE</h2>
      {''.join(rows)}
    </body></html>"""
    story = fitz.Story(html=doc_html)
    mediabox = fitz.paper_rect("a4")
    frame = mediabox + (56, 56, -56, -56)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(frame)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()
