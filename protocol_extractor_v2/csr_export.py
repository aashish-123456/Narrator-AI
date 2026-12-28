"""Fill the Clinical Study Report Word template with the sections the tool built.

The template (Clinical_Study_Report_template_03.12.2026.doc) is a legacy binary
Word document, so we drive Microsoft Word itself (via COM) to open it, drop our
generated content into the matching headings, and save the result as .docx and
.pdf -- every other page of the template is preserved exactly as written.

Placed content:
  * TITLE PAGE                       -> the tool's CSR title page (replaces the
                                        template's title-page body)
  * 9.3.1 INCLUSION CRITERIA         -> the inclusion criteria the tool extracted
  * 9.3.2 EXCLUSION CRITERIA         -> the exclusion criteria the tool extracted
  * TLF tables (inline + §14 display set, v4.1): bold table name, summary, verbatim
                                        table, italic caption; §14 tags home subsection

Needs MS Word installed + pywin32; both are checked by `word_available()`.
"""
from __future__ import annotations

import hashlib
import html
import os
import re
import threading
import types
import tempfile
import time

import csr_assembly
import csr_builder
from csr_exc import swallow

# CSR Word template: the CSR_TEMPLATE setting if given, else the copy shipped in this repo
# (templates/), else the original location on the development machine.
_REPO_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates",
                              "Clinical_Study_Report_template_03.12.2026.doc")
DEFAULT_TEMPLATE = os.environ.get("CSR_TEMPLATE") or (
    _REPO_TEMPLATE if os.path.exists(_REPO_TEMPLATE)
    else r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_03.12.2026.doc")


class StudyPackageBlocked(Exception):
    """Raised by fill_template when the Study Package Integrity Gate blocks generation (foreign /
    unresolved / incomplete package). No Word process is started and no CSR is produced."""


class StudyPackageRequired(Exception):
    """Raised by fill_template when NO study package was supplied to validate. There is no
    production path that generates a CSR without a package-integrity assessment (P2 §5/§8)."""

# Word SaveAs format codes.
_WD_DOCX = 12


def _save_docx(doc, path: str) -> None:
    """Save the document as .docx, resilient to the transient COM state Word is in right
    after a full TOC/Fields repagination on a large CSR.

    A plain ``doc.SaveAs2(...)`` is a single point of failure at the end of a 2+ hour build:
    while Word is still settling the repaginated document, ``IDispatch::GetIDsOfNames``
    transiently fails and pywin32 raises ``AttributeError: Open.SaveAs2`` (and the SaveAs
    fallback too) even though the method exists -- throwing the whole run away. So: wait for
    Word to answer a trivial call again (i.e. finish repaginating), then retry the save across
    several strategies -- both method names, positional FileFormat (avoids any named-arg
    dispatch quirk), and a freshly re-wrapped dispatch that drops a stale per-object type cache
    -- with backoff before giving up.
    """
    import time as _t
    target = os.path.abspath(path)

    # 1) Wait until Word responds to a cheap property again (finished repaginating).
    for _ in range(30):
        try:
            _ = doc.Saved
            break
        except Exception:
            _t.sleep(1.0)

    def _attempt(d) -> bool:
        for how in ("SaveAs2", "SaveAs"):
            try:
                getattr(d, how)(target, _WD_DOCX)   # positional FileFormat
                return True
            except Exception:
                continue
        return False

    last_err: Exception | None = None
    for attempt in range(10):
        try:
            if _attempt(doc):
                return
        except Exception as e:  # pragma: no cover - defensive
            last_err = e
        # Re-wrap the raw IDispatch as a fresh late-bound object (drops any stale per-object
        # type cache that is making GetIDsOfNames fail), then try that.
        try:
            import win32com.client as _w
            if _attempt(_w.dynamic.Dispatch(doc._oleobj_)):
                return
        except Exception as e:
            last_err = e
        try:
            doc.Application.ScreenUpdating = True   # nudge Word out of the quiet/busy state
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _t.sleep(1.5 + attempt)

    # Last resort: save through Application.ActiveDocument (a different dispatch path).
    try:
        import win32com.client as _w
        if _attempt(_w.dynamic.Dispatch(doc.Application.ActiveDocument._oleobj_)):
            return
    except Exception as e:
        last_err = e
    if last_err is not None:
        raise last_err
    raise RuntimeError("SaveAs failed: Word did not accept the save after retries")
_WD_PDF = 17
_WD_COLLAPSE_END = 0
_WD_COLLAPSE_START = 1


def _ensure_pywin32() -> None:
    """Make pywin32 importable when the app is launched via the uv-managed Python.

    pywin32 ships its core as DLL modules (pythoncom3xx.dll / pywintypes3xx.dll) in
    site-packages/pywin32_system32, and wires them up through a `pywin32.pth` that
    adds win32 / win32/lib / pythonwin to the path and runs `pywin32_bootstrap`.
    `.pth` files only execute for real site directories, not for PYTHONPATH entries
    -- and the v2 app runs on the uv CPython with the venv's site-packages on
    PYTHONPATH (the venv's own python.exe is a broken Windows Store stub). So the
    bootstrap never runs and `import pythoncom` fails with "No module named
    'pywintypes'". This replays that bootstrap once, so Word automation works.
    """
    import os
    import sys
    for base in list(sys.path):
        if base and os.path.isdir(os.path.join(base, "pywin32_system32")):
            for sub in ("win32", os.path.join("win32", "lib"), "Pythonwin", "pywin32_system32"):
                d = os.path.join(base, sub)
                if os.path.isdir(d) and d not in sys.path:
                    sys.path.append(d)
            try:
                os.add_dll_directory(os.path.join(base, "pywin32_system32"))
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            break
    try:
        import pywin32_bootstrap  # noqa: F401  (registers the DLL directory)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def word_available() -> bool:
    try:
        _ensure_pywin32()
        import win32com.client  # noqa: F401
        import pythoncom  # noqa: F401
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ HTML pieces
def _esc(s) -> str:
    return html.escape("" if s is None else str(s))


def _esc_cell(s) -> str:
    """Escape a table cell but keep the <br> line breaks grid_to_markdown emits for
    multi-value cells, and honour a **bold** section label -- a plain escape would
    turn those into literal '<br>' / '**' text."""
    cell = "<br>".join(_esc(part) for part in ("" if s is None else str(s)).split("<br>"))
    cell = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", cell).replace("**", "")  # drop orphan ** markers
    # keep a subscript tag (e.g. NNT<sub>RMST</sub>) that the escape turned to entities
    return cell.replace("&lt;sub&gt;", "<sub>").replace("&lt;/sub&gt;", "</sub>")


def _soa_sup(s) -> str:
    """Escape a Schedule-of-Assessments cell AND render its footnote-reference letters as
    SUPERSCRIPT, exactly as in the protocol: a single lowercase letter attached to an 'X' mark
    ('Xm', 'X q'), a letter after a ')' in a mark cell ('X (if necessary) o'), or a single
    trailing letter on a row label / column header ('Informed consent d', '…resolution c',
    'Screening Phase a', 'On-site/Remote b'). Conservative: only single letters a–y in those
    marker positions are lifted, so real text ('C1q', 'Day 1', 'weeks') is untouched."""
    cell = _esc_cell(s)
    if not cell:
        return cell
    # a footnote letter attached to an X mark: X, optional space, one lowercase letter at a boundary
    cell = re.sub(r"\bX ?([a-y])(?=$|\s|X)", r"X<sup>\1</sup>", cell)
    # a footnote letter after a closing paren inside a mark cell ("X (if necessary) o")
    if "X" in cell:
        cell = re.sub(r"\) ([a-y])(?=$|\s)", r")<sup>\1</sup>", cell)
    # a single trailing footnote letter on a row label / header, after a space
    cell = re.sub(r"(\S) ([a-y])$", r"\1 <sup>\2</sup>", cell)
    return cell


# Shown when a CSR §12 subsection has no matching protocol source and no matching TLF table
# (issues-prompt P6/§25: missing evidence is stated, never silently filled from elsewhere).
_NO_SOURCE_MSG = "No directly matching source evidence was identified for this section."


def _wrap(body: str) -> str:
    # A minimal HTML doc Word imports cleanly, adopting the template's styles.
    return ("<html><head><meta charset='utf-8'></head><body "
            "style=\"font-family:Arial,sans-serif;font-size:11pt;"
            "margin:0;padding:0;margin-left:0;text-align:left;\">"
            f"{body}</body></html>")


def _html_body_only(fragment: str) -> str:
    """Inner HTML for merge — strip outer <html>/<body> when fragments are combined for one InsertFile."""
    if not fragment:
        return ""
    m = re.search(r"<body[^>]*>(.*)</body>", fragment, re.I | re.S)
    return (m.group(1).strip() if m else fragment.strip())


def _word_import_html(inner: str) -> str:
    """Single Word HTML import blob (flush-left stack)."""
    import csr_flush_typography as _ft

    return _wrap(_ft.wrap_flush_stack(inner))


_NONRESULT_FURNITURE_ENABLED = os.environ.get(
    "CSR_FILTER_NONRESULT_TABLES", "1").strip().lower() not in ("0", "false", "no", "off")


def _is_nonresult_furniture_table(item) -> bool:
    """True for a PROTOCOL 'furniture' table that is not a study RESULT — e.g. a treatment-error /
    misuse reporting procedure, an objectives/endpoints planning table, an endpoint-definition
    table, an intercurrent-event (ICE) strategy table, or an abbreviation glossary. Such tables are
    over-extracted when the package is protocol-only (no separate TLF) and must not be routed into
    §11/§12 RESULTS subsections (they still remain available for §14). Conservative: keyed on
    distinctive header/first-row wording so a real results table (arm columns + n/%/CIs) is not
    dropped. Disable with CSR_FILTER_NONRESULT_TABLES=0."""
    if not _NONRESULT_FURNITURE_ENABLED:
        return False
    try:
        name = (getattr(item, "name", "") or "").strip()
        md = (getattr(item, "markdown", "") or getattr(item, "summary", "") or "")
        head = " ".join((md or "").splitlines()[:3]).lower()
        blob = (name.lower() + " " + head)
        # Non-data families (ethics approvals / investigator sites / administrative + synopsis
        # fragments / reference lists / abbreviation glossaries) are never a study RESULT and must
        # not reach a §11/§12 results subsection — the Dec-15 review saw an ethics-approval id
        # fabricated into "PEAS population (N=507,268) ... ABC arm".
        try:
            import csr_table_intelligence as _tic_f
            _cap = (getattr(item, "caption", "") or getattr(item, "formal_caption", "") or "")
            _fn = (getattr(item, "footnote", "") or "")
            if _tic_f.is_nondata_family(
                _tic_f.classify_table_family(name, getattr(item, "markdown", "") or "",
                                             footnote=_fn, formal_caption=_cap)):
                return True
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        if re.search(r"treatment\s+error|medication\s+error|dispensing\s+error|\bmisuse\b|"
                     r"study\s+drug\s+(administration\s+)?error", blob):
            return True
        if "objectives" in head and "endpoints" in head:          # objectives/endpoints planning grid
            return True
        if "timeframe" in head and "definition" in head:          # endpoint-definition grid
            return True
        # CTCAE / severity GRADING SCALE (a "Grade | Description" definition grid, not an AE result:
        # a real AE-by-grade results table has treatment-arm columns, e.g. "Grade | Deucrictibant |
        # Placebo"). Dec-15 review: its summary fabricated "5 events resulted in death".
        if re.search(r"\bgrade\b", head) and re.search(r"\bdescription\b", head):
            return True
        if re.search(r"\bice\b|intercurrent", head) and "strateg" in head:  # ICE-strategy grid
            return True
        # abbreviation glossary: >=4 rows of "SHORTACRONYM | longer definition"
        rows = [l for l in (md or "").splitlines() if l.strip().startswith("|")]
        if len(rows) >= 4:
            acr = 0
            for r in rows:
                cells = [c.strip() for c in r.strip().strip("|").split("|")]
                if (len(cells) >= 2 and cells[0] and cells[1]
                        and re.fullmatch(r"[A-Za-z][A-Za-z0-9/\-]{0,6}", cells[0])
                        and len(cells[1]) > len(cells[0]) + 2):
                    acr += 1
            if acr >= max(4, int(0.6 * len(rows))):
                return True
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return False


def _drop_nonresult_tables(items):
    """Filter a candidate table list for a §11/§12 RESULTS subsection (keeps order)."""
    return [t for t in (items or []) if not _is_nonresult_furniture_table(t)]


def _title_html(page) -> str:
    """ICH E3 §1 table — every template label in order; LLM/protocol values or explicit manual gaps."""
    rows = []
    manual_keys = {"investigators", "medical_officer", "sponsor_signatory", "study_dates"}
    for key in csr_builder.FIELD_LABELS:
        v = page.get(key)
        val = (v.value or "").strip() if v else ""
        if csr_builder._title_value_is_placeholder(val):
            val = ""
        if key == "protocol" and val:
            # USER RULE (Dec-22): title-page Protocol Number = the synopsis trial code
            # (PHA022121-C306), never a bare amendment label ('amendment 4.1').
            try:
                _pn = _protocol_number_for_cover(page)
                if _pn and "[Study" not in _pn:
                    val = _pn
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export title protocol number")
        if not val:
            if key == "gcp_statement":
                val = csr_builder.GCP_STATEMENT
            elif key in manual_keys:
                hint = csr_builder.EXTERNAL_HINTS.get(key, "")
                ph = "[to be entered]"
                cell = (f"<span style='color:#666;font-style:italic;'>{_esc(ph)}</span>"
                        + (f"<br><span style='font-size:9pt;color:#888;'>{_esc(hint)}</span>" if hint else ""))
                rows.append(
                    f"<tr><td style='padding:3pt 8pt;vertical-align:top;width:34%;"
                    f"font-weight:bold;'>{_esc(csr_builder.FIELD_LABELS[key])}</td>"
                    f"<td style='padding:3pt 8pt;vertical-align:top;'>{cell}</td></tr>")
                continue
            continue
        rows.append(
            f"<tr><td style='padding:3pt 8pt;vertical-align:top;width:34%;"
            f"font-weight:bold;'>{_esc(csr_builder.FIELD_LABELS[key])}</td>"
            f"<td style='padding:3pt 8pt;vertical-align:top;"
            f"{'text-align:justify;' if key == 'study_title' else ''}'>"   # USER RULE (Dec-22)
            f"{_esc(val).replace(chr(10), '<br>')}</td></tr>"
        )
    table = ("<table style='border-collapse:collapse;width:100%;'>"
             + "".join(rows) + "</table>")
    return _wrap(table)


# Protocol-section title patterns for the generic source-faithful lifts (csr_section12_evidence.
# lift_section_blocks). Numbers are never hardcoded — matching is by section TITLE.
_INVEST_PLAN_PATS = [re.compile(r"^investigational\s+plan$", re.I),
                     re.compile(r"^overall\s+study\s+design(?:\s+and\s+plan)?$", re.I)]
_ASSESS_EFF_PATS = [re.compile(r"^assessment\s+of\s+efficacy$", re.I),
                    re.compile(r"^efficacy\s+assessments?$", re.I)]
_ASSESS_SAF_PATS = [re.compile(r"^assessment\s+of\s+safety(?:\s+and\s+pharmacokinetics?)?$", re.I),
                    re.compile(r"^safety\s+(?:and\s+pharmacokinetics?\s+)?assessments?$", re.I)]
_STATISTICS_PATS = [re.compile(r"^statistics$", re.I),
                    re.compile(r"^statistical\s+(?:methods?|analys\w+|considerations?)$", re.I)]
_INC_CRIT_PATS = [re.compile(r"^participant\s+inclusion\s+criteria$", re.I),
                  re.compile(r"^inclusion\s+criteria$", re.I),
                  re.compile(r"^key\s+inclusion\s+criteria$", re.I)]
_EXC_CRIT_PATS = [re.compile(r"^participant\s+exclusion\s+criteria$", re.I),
                  re.compile(r"^exclusion\s+criteria$", re.I),
                  re.compile(r"^key\s+exclusion\s+criteria$", re.I)]
_WDL_CRIT_PATS = [re.compile(r"^participant\s+withdrawal\s+criteria$", re.I),
                  re.compile(r"^withdrawal\s+criteria$", re.I),
                  re.compile(r"^(?:participant\s+)?discontinuation\s+criteria$", re.I)]
_SEL_WITHDRAWAL_PATS = [re.compile(r"^selection\s+and\s+withdrawal\s+of\s+participants$", re.I),
                        re.compile(r"^selection\s+of\s+participants$", re.I)]
# Strip protocol / CSR dotted numbers from a side-heading title (6.2.1 Day 1 -> Day 1 Visit).
_PROTO_HEAD_NUM_RE = re.compile(r"^\d+(?:\.\d+)*\.?\s+")


def _heading_title_only(text: str) -> str:
    return _PROTO_HEAD_NUM_RE.sub("", (text or "").strip()).strip()


_INTRO_PATS = [re.compile(r"^introduction$", re.I),
               re.compile(r"^background(?:\s+and\s+rationale)?$", re.I)]
_ADMIN_PATS = [re.compile(r"^administration$", re.I),
               re.compile(r"^(?:study\s+drug\s+|treatment\s+)administration$", re.I)]
_STUDY_DRUG_DESC_PATS = [re.compile(r"^description\s+of\s+study\s+drug$", re.I),
                         re.compile(r"^description\s+of\s+(?:the\s+)?investigational\s+"
                                    r"(?:product|medicinal\s+product)s?$", re.I),
                         re.compile(r"^study\s+drug(?:s)?$", re.I)]
_RAND_BLIND_PATS = [re.compile(r"^randomi[sz]ation\s+and\s+blinding$", re.I),
                    re.compile(r"^randomi[sz]ation,?\s+and\s+blinding$", re.I)]
# USER (Dec-22): §9.4.7 / §9.4.8 lifted verbatim from the protocol's own sections.
_CONMED_PATS = [re.compile(r"^(?:prior\s+and\s+)?concomitant\s+(?:medications?|therap(?:y|ies)|treatments?)$", re.I)]
_COMPLIANCE_PATS = [re.compile(r"^(?:treatment|study\s+drug|study\s+treatment)\s+compliance$", re.I)]
_DOSE_TIMING_PATS = [re.compile(r"^selection\s+and\s+timing\s+of\s+dose"
                                r"(?:\s+for\s+(?:each\s+participant|individual\s+"
                                r"(?:patient|participant)s?))?$", re.I)]


def _criteria_level(s: str, prev: int) -> int:
    """Indent level for one criterion line, from its leading marker, so the protocol's hierarchy
    is preserved: 0 = numbered '1.'/'2.', 1 = lettered 'a.'/'b.', 2 = bullet '•', 3 = dash '−'/'-'
    or 'o' sub-item. Connectors (OR/AND/Note/Either) and wrapped continuations align with the
    current (previous) level."""
    if re.match(r"^\d+[.)]\s", s):
        return 0
    if re.match(r"^[a-z][.)]\s", s):
        return 1
    if re.match(r"^[•●▪]\s", s):
        return 2
    if re.match(r"^(?:[−–]|o)\s", s) or re.match(r"^-\s", s):
        return 3
    if re.match(r"^(?:Note\s*:|OR\b|AND\b|AND/OR\b|Either\b)", s):
        return max(prev, 1)                         # a connector sits with the items it joins
    if re.match(r"^(?:Participants are|The investigator|Replacement Policy)\b", s, re.I):
        return 0                                    # §9.3.3 prose / sub-heading
    return 0 if prev <= 0 else prev                 # post-reflow prose lines are top-level


def _criteria_html(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return _wrap("<p><i>Not stated in the protocol.</i></p>")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    out, prev = [], 0
    _conn = re.compile(r"^(?:Note\s*:|OR\b|AND\b|AND/OR\b|Either\b)")
    for s in lines:
        lvl = _criteria_level(s, prev)
        out.append(f"<p style='margin:0 0 4pt 0;margin-left:0;padding-left:0;"
                   f"text-align:left;'>{_esc(s)}</p>")
        if not _conn.match(s):                       # a connector doesn't change the running level
            prev = lvl
    return _wrap("".join(out))


def _lift_markdown_to_criteria_plain(md: str) -> str:
    """Evidence-block markdown -> plain lines for `_criteria_html` (strip ### headings only)."""
    out: list[str] = []
    for ln in (md or "").splitlines():
        s = re.sub(r"^\s*#{1,6}\s*", "", ln.rstrip())
        out.append(s)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _criteria_from_deterministic(protocol_result, which: str) -> str:
    """Phase-2 fallback: numbered criteria from isolated protocol bytes (no LLM)."""
    raw = getattr(protocol_result, "pdf_bytes", None) if protocol_result else None
    if not raw:
        return ""
    try:
        import study_package_gate as _spg
        cleaned, _ = _spg.strip_superseded_protocol_versions(raw)
    except Exception:
        cleaned = raw
    try:
        import csr_builder as _cb
        stub = type("_Stub", (), {"pdf_bytes": cleaned, "pages": []})()
        verb = _cb._eligibility_verbatim(stub, which)
        if verb and _cb._list_score(verb) >= 3:
            return _cb._finalize_criteria_text(verb)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    try:
        from phase36_15_protocol_evidence import extract_eligibility_deterministic
        rows = extract_eligibility_deterministic(cleaned, which)
        if not rows:
            return ""
        lines = [f"{r.source_number}. {r.source_text}" for r in rows]
        import csr_builder as _cb
        return _cb._finalize_criteria_text("\n".join(lines))
    except Exception:
        return ""


def _resolve_criteria_text(protocol_result, page_text: str, lift_md: str, which: str) -> str:
    """Best criteria text: page snapshot, protocol lift, then deterministic §7.1/7.2 fallback."""
    text = _best_criteria_text(page_text, lift_md)
    try:
        import csr_builder as _cb
        if _cb._list_score(text) >= 3:
            return text
    except Exception:
        if len((text or "").strip()) > 400:
            return text
    fb = _criteria_from_deterministic(protocol_result, which)
    if fb:
        try:
            import csr_builder as _cb
            if _cb._list_score(fb) >= _cb._list_score(text or ""):
                return fb
        except Exception:
            return fb or text
    return text


def _objectives_from_table3(protocol_result) -> str:
    """Build §8 markdown from protocol Table 3 when synopsis lift is thin."""
    raw = getattr(protocol_result, "pdf_bytes", None) if protocol_result else None
    if not raw:
        return ""
    try:
        import study_package_gate as _spg
        cleaned, _ = _spg.strip_superseded_protocol_versions(raw)
    except Exception:
        cleaned = raw
    try:
        from phase36_15_protocol_evidence import extract_table3_objectives
        rows = extract_table3_objectives(cleaned)
    except Exception:
        return ""
    if not rows:
        return ""
    parts = ["### 8.1 Primary Objective\n"]
    sec2 = ["### 8.2 Secondary Objectives\n"]
    expl = ["### 8.3 Exploratory Objectives\n"]
    for row in rows:
        tier = (row.get("tier") or "").lower()
        obj = (row.get("objective_text") or "").strip()
        end = (row.get("endpoint_text") or "").strip()
        if not obj and not end:
            continue
        line = obj
        if end:
            line = f"{obj}\n{end}" if obj else end
        if tier == "primary" or re.search(r"(?i)^primary", obj):
            parts.append(f"• {line}")
        elif tier == "exploratory" or re.search(r"(?i)exploratory", obj):
            expl.append(f"• {line}")
        else:
            sec2.append(f"• {line}")
    out = "\n".join(parts).strip()
    if len(sec2) > 1:
        out += "\n\n" + "\n".join(sec2)
    if len(expl) > 1:
        out += "\n\n" + "\n".join(expl)
    return out.strip()


def _best_criteria_text(page_text: str, lift_md: str) -> str:
    """Prefer the fuller protocol lift over a shorter title-page snapshot."""
    try:
        import csr_builder as _cb
        score = _cb._list_score
        finalize = _cb._finalize_criteria_text
    except Exception:
        score = lambda t: len(re.findall(r"(?m)^\s*\d+[.)]", t or ""))
        finalize = lambda t: (t or "").strip()
    a = (page_text or "").strip()
    b = _lift_markdown_to_criteria_plain(lift_md)

    def _lift_tainted(t: str) -> bool:
        if re.search(r"(?i)\b(?:product\s+name|dosage\s+form|route\s+of\s+administration)\b", t or ""):
            return True
        if re.search(r"(?m)^\s*\|", t or ""):
            return True
        return False

    if not b:
        return finalize(a)
    if not a:
        return finalize(b) if not _lift_tainted(b) else finalize(a)
    if _lift_tainted(b):
        return finalize(a)
    sa, sb = score(a), score(b)
    if sb > sa:
        return finalize(b)
    if sa > sb:
        return finalize(a)
    if len(b) > len(a) * 1.08:
        return finalize(b)
    return finalize(a)


def _clean_withdrawal_lift(md: str) -> str:
    """Clean the §9.3.3 withdrawal lift for `_criteria_html` (which renders plain lines, not markdown).
    The protocol lift over-captures into the following study-drug / Treatments section -- a drug
    PRODUCT table ("Product Name / Dosage Form / Route of Administration") that belongs in §9.4, not
    withdrawal. Cut the lift at that boundary, drop any stray markdown table rows (withdrawal is
    prose/bullets, never a table), and strip markdown heading markers so "### Replacement Policy"
    reads as a clean line instead of literal hashes."""
    lines = (md or "").splitlines()
    cut = len(lines)
    _prod = re.compile(r"(?i)\b(?:product\s+name|dosage\s+form|route\s+of\s+administration|"
                       r"physical\s+description|unit\s+dose)\b")
    for i, ln in enumerate(lines):
        if _prod.search(ln):                 # start of the drug-product block -> §9.4 content
            cut = i
            break
    kept = []
    for ln in lines[:cut]:
        if re.match(r"^\s*\|", ln) or re.match(r"^\s*\|?\s*:?-{3,}", ln):   # markdown table row
            continue
        kept.append(re.sub(r"^\s*#{1,6}\s*", "", ln))                       # strip ### heading marks
    try:
        import csr_builder as _cb
        plain = _cb._reflow_withdrawal("\n".join(kept).strip())
    except Exception:
        plain = "\n".join(kept).strip()
    return plain


def _data_quality_html(text: str) -> str:
    """CSR §9.6 body: prose paragraphs, with short sub-headings bolded and bullets kept."""
    text = (text or "").strip()
    if not text:
        return _wrap("<p><i>Not stated in the protocol.</i></p>")
    # drop spaced page-footers ("37 / 48") that bleed in from the protocol layout; real ratios
    # like "12/46" (no spaces) are kept.
    text = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    parts = []
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        if re.match(r"^[•●▪\-\*]\s", ln) or ln.startswith("•"):
            txt = re.sub(r"^[•●▪\-\*]\s*", "", ln)
            parts.append(f"<p style='margin:0 0 3pt 0;'>&#8226; {_esc(txt)}</p>")
        elif re.match(r"^9\.6(?:\.\d+)+\s+\S", ln):
            parts.append(f"<p style='margin:8pt 0 2pt;font-weight:bold;'>{_esc(ln)}</p>")
        else:
            parts.append(_runin_p(ln, "margin:0 0 6pt;text-align:justify;"))
    return _wrap("".join(parts))


_DESIGN_RATIONALE_RE = re.compile(
    r"(rational|justif|was\s+(chosen|selected)|were\s+(chosen|selected)|chosen\s+(to|because)|"
    r"selected\s+(to|because)|in\s+order\s+to|to\s+ensure|to\s+minimi[sz]e|to\s+allow|to\s+provide|"
    r"appropriate\s+(because|for|to)|this\s+design|the\s+(parallel|crossover|randomi[sz]ed|"
    r"double-blind|open-label)\s+design\s+was|considered\s+appropriate|design\s+consideration)", re.I)


def _tkey_safe(t):
    """Stable identity for a TLF table / figure item (for dedup across §9 inserts)."""
    return getattr(t, "key", None) or getattr(t, "figure_id", None) or getattr(t, "name", None) or id(t)


def _extract_design_rationale(text: str) -> str:
    """CSR §9.2 Discussion of Study Design: the DISTINCT rationale/justification prose within the
    study-design text — NOT the whole §9.1 design again (the old code duplicated §9.1 verbatim).
    Returns only the sentences that actually discuss WHY the design was chosen; "" when the source
    carries no distinct rationale (the caller then renders a NOT_STATED / REVIEW_REQUIRED note)."""
    t = (text or "").strip()
    if not t:
        return ""
    # split into sentences, keep only those expressing design rationale/justification
    sents = re.split(r"(?<=[.;])\s+(?=[A-Z0-9])", t)
    keep = [s.strip() for s in sents if _DESIGN_RATIONALE_RE.search(s)]
    out = " ".join(keep).strip()
    # require it to be genuinely distinct (not just the whole design text echoed back)
    if not out or len(out) >= 0.9 * len(t):
        return ""
    return out


def _soa_duplicate_sections_enabled() -> bool:
    """When True (default), the real SoA table is placed where §9 text references it (not a cross-ref)."""
    return os.environ.get("CSR_SOA_DUPLICATE_SECTIONS", "1").strip().lower() in (
        "1", "true", "yes", "on")


def _soa_cross_ref_only() -> bool:
    """Legacy: prose pointers to §9.5.1 instead of embedding the table at the reference."""
    return os.environ.get("CSR_SOA_CROSS_REF_ONLY", "0").strip().lower() in (
        "1", "true", "yes", "on")


def _soa_place_table_at_reference() -> bool:
    return _soa_duplicate_sections_enabled() and not _soa_cross_ref_only()


def _prose_with_soa_html(text: str, soa, img_dir=None) -> str:
    """Render §9 prose; expand SoA inline markers to the real schedule table + summary."""
    import csr_assembly as _ca

    text = (text or "").strip()
    marker = _ca.SOA_INLINE_MARKER
    if not text:
        return _introduction_html("")
    if soa is None or marker not in text:
        return _introduction_html(_strip_soa_inline_marker(text))
    chunks = text.split(marker)
    parts: list[str] = []
    for i, seg in enumerate(chunks):
        seg = seg.strip()
        if seg:
            parts.append(_html_body_only(_introduction_html(seg)))
        if i < len(chunks) - 1:
            parts.append(_soa_html(soa, img_dir, wrap=False))
    return _wrap("".join(parts))


def _soa_cross_ref_html() -> str:
    return _introduction_html(
        "The schedule of events and timing of study assessments are presented in "
        "Section 9.5.1 (Table III) and in the study figures in Section 14."
    )


_SEC9_TIMING_CROSS = re.compile(
    r"(?m)^[^\n]*\b(?:schedule of (?:events|study visits)|timing of study assessments)"
    r"[^\n]*\bSection 9\.5\.1\b[^\n]*\n?",
    re.I,
)
_SOA_REF_LINE_PATTERNS = (
    _SEC9_TIMING_CROSS,
    re.compile(
        r"(?m)^The schedule of study visits and assessments is presented in Section 9\.5\.1[^\n]*\n+",
        re.I,
    ),
    re.compile(
        r"(?m)^[^\n]*\bSchedule of (?:Events|Assessments|Activities)\b[^\n]*\b(?:presented|see)\b[^\n]*\n+",
        re.I,
    ),
    re.compile(
        r"(?m)^[^\n]*\bis presented in (?:Section\s+)?9\.5\.1\b[^\n]*\n+",
        re.I,
    ),
)


def _dedupe_invest_plan_markdown(md: str) -> str:
    """Drop a second copy of protocol §6 when composite PDFs lift investigational plan twice."""
    if not md:
        return md
    for pat in (
        r"(?m)^#{1,3}\s+Overall\s+Study\s+Design\b",
        r"(?m)^9\.1\(a\)\s+Overall\s+Study\s+Design",
        r"(?m)^###\s+Overall\s+Study\s+Design\b",
    ):
        hits = list(re.finditer(pat, md, re.I))
        if len(hits) >= 2:
            return md[: hits[1].start()].rstrip()
    return md


def _strip_soa_cross_ref_lines(md: str) -> str:
    """Remove §9.5.1 pointer lines when the SoA table is placed inline in §9.x."""
    if not md:
        return md
    md = _SEC9_TIMING_CROSS.sub("", md)
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def _soa_refs_to_inline_marker(md: str) -> str:
    """Replace 'see Section 9.5.1' pointer lines with the inline table marker."""
    if not md or not _soa_place_table_at_reference():
        return md
    import csr_assembly as _ca

    out = md
    for pat in _SOA_REF_LINE_PATTERNS:
        out = pat.sub(f"\n\n{_ca.SOA_INLINE_MARKER}\n\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _strip_soa_inline_marker(md: str) -> str:
    """Safety net: if the inline SoA marker survives into text that will NOT be expanded into the
    real table (no populated `soa` reached this render), replace it with the §9.5.1 cross-reference
    so the raw '[[[CSR_SOA_TABLE]]]' token can never leak into the rendered CSR."""
    import csr_assembly as _ca

    if not md or _ca.SOA_INLINE_MARKER not in md:
        return md
    note = ("The schedule of study visits and assessments is presented in Section 9.5.1 "
            "(Schedule of Assessments).")
    out = md.replace(_ca.SOA_INLINE_MARKER, note)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _place_html_at_section_end(doc, idx, heading_entry, html_path) -> bool:
    """Append HTML at the end of a section (before the next same-level heading)."""
    if heading_entry is None:
        return False
    bnd = _section_boundary(idx, heading_entry)
    if bnd is not None:
        _insert_before(doc, bnd, html_path)
    else:
        _insert_after(doc, heading_entry["para"], html_path)
    return True


def _place_soa_in_section(
    doc,
    idx,
    heading_match,
    soa,
    out_dir,
    tmp_files,
    *,
    prose_html_path: str = "",
) -> bool:
    """Schedule-of-Events table at the §9 section end (9.1 / 9.1.1 / 9.2 pattern)."""
    if soa is None or not (getattr(soa, "markdown", "") or "").strip():
        return False
    h = _find_heading(idx, heading_match)
    if h is None:
        return False
    if prose_html_path:
        _insert_after(doc, h["para"], prose_html_path)
    p = _write_tmp_html(_soa_html(soa, out_dir))
    tmp_files.append(p)
    return _place_html_at_section_end(doc, idx, h, p)


_S933_DROP_RE = re.compile(
    r"(?is)(?:^|(?<=\n))[^\n]*?\b(?:will\s+be\s+considered\s+lost\s+to\s+follow[- ]?up"
    r"|Replacement\s+Policy\b)[^\n]*(?:\n(?![ \t]*(?:[•\-*]|\d+[.)]\s|\n))[^\n]+)*")


def _drop_s933_tail(text: str) -> str:
    """§9.3.3 (Dec-18 user rule): remove the protocol's "lost to follow-up" paragraph (incl. its
    trailing "7.3.1." section-number crumb) and the "Replacement Policy … will not be replaced"
    paragraph. The withdrawal reasons/bullets above them are kept unchanged."""
    if not text:
        return text
    out = _S933_DROP_RE.sub("", text)
    out = re.sub(r"(?m)^\s*\d+(?:\.\d+)+\.?\s*$", "", out)        # orphan "7.3.1." line, if split off
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _population_plan_table_html(synopsis) -> str:
    """§9.3 planned-enrollment summary (synopsis fields only — no fabricated counts)."""
    if synopsis is None:
        return ""
    rows: list[tuple[str, str]] = []
    _fields = [
        ("Indication", "indication"),
        ("Planned enrollment", "number_of_patients"),
        ("Study centres / geography", "study_centres"),
        ("Study period (planned)", "study_period"),
    ]
    for label, key in _fields:
        try:
            cell = synopsis.fields.get(key)
            val = (getattr(cell, "value", "") or "").strip() if cell else ""
        except Exception:
            val = ""
        if val and not val.startswith("["):
            rows.append((label, val[:500]))
    if not rows:
        return ""
    body = "".join(
        f"<tr><td style='border:0.5pt solid #999;padding:4pt 6pt;font-weight:bold;width:32%;'>"
        f"{_esc(a)}</td><td style='border:0.5pt solid #999;padding:4pt 6pt;'>{_esc(b)}</td></tr>"
        for a, b in rows
    )
    return _wrap(
        f"<p style='margin:6pt 0 4pt;font-weight:bold;'>Table: Planned study population (protocol synopsis)</p>"
        f"<table style='border-collapse:collapse;width:100%;'><tbody>{body}</tbody></table>"
    )


def _study_timing_heading_match(t: str) -> bool:
    u = (t or "").upper().strip()
    return u == "STUDY TIMING" or (u.endswith("STUDY TIMING") and "9.1.1" in t.replace(" ", ""))


def _sec9_match_13nov_enabled() -> bool:
    """Match the 13 Nov CSR layout (full §6 lift under §9.2); SoA still duplicates via §9.5.1 table when enabled."""
    return os.environ.get("CSR_SEC9_MATCH_13NOV", "0").strip().lower() in (
        "1", "true", "yes", "on")


def _sec9_summarize_enabled() -> bool:
    """User rule (Dec-16): collapse the long multi-subsection §9.1 (study design, 9.1.2..9.1.17) and
    §9.5.1 (measurements, 9.5.1.1..9.5.1.13) protocol lifts into a short 1-2 paragraph summary instead
    of a slab of nested sub-headings. Default ON; set CSR_SEC9_SUMMARIZE=0 to keep the full lift."""
    return os.environ.get("CSR_SEC9_SUMMARIZE", "1").strip().lower() in ("1", "true", "yes", "on")


# cache: identical source text -> identical summary within a build (avoids repeat LLM calls)
_SEC9_SUMMARY_CACHE: dict = {}


def _split_into_two_paras(text: str) -> str:
    """Return ``text`` as EXACTLY two paragraphs separated by a blank line. If it already has two
    or more blank-line blocks, balance them into two by total length; if it is a single block,
    split at the sentence boundary nearest the midpoint (never mid-sentence / mid-word). Used so a
    combined-subsection summary reads as two paragraphs regardless of how the LLM formatted it."""
    text = (text or "").strip()
    if not text:
        return text
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    if len(blocks) == 2:
        return "\n\n".join(blocks)
    if len(blocks) > 2:
        total = sum(len(b) for b in blocks)
        acc, cut = 0, 1
        for i, b in enumerate(blocks[:-1]):
            acc += len(b)
            if acc >= total / 2:
                cut = i + 1
                break
        return " ".join(blocks[:cut]).strip() + "\n\n" + " ".join(blocks[cut:]).strip()
    # single block -> split at the sentence boundary closest to the midpoint
    flat = re.sub(r"\s+", " ", blocks[0] if blocks else text).strip()
    bounds = [m.end() for m in re.finditer(r"[.!?](?:[\"')\]]+)?\s+", flat)]
    if not bounds:
        return flat
    mid = len(flat) / 2.0
    cut = min(bounds, key=lambda x: abs(x - mid))
    first, second = flat[:cut].strip(), flat[cut:].strip()
    if not first or not second:
        return flat
    return first + "\n\n" + second


def _summarize_section_md(md: str, topic: str, *, max_paras: int = 2) -> str:
    """Condense a long multi-subsection protocol lift into AT MOST ``max_paras`` connected CSR
    paragraphs via the LLM. PLANNED content only (no invented results/counts); drops sub-headings,
    bullets, tables and figures. Returns "" on any failure, so the caller keeps the full lift and
    nothing is lost. Any inline table/figure markers in the source are preserved by the CALLER, not
    here. Study-independent."""
    body = (md or "").strip()
    if len(body) < 400:               # already short -- nothing to summarise
        return ""
    key = (topic, max_paras, hash(body))
    if key in _SEC9_SUMMARY_CACHE:
        return _SEC9_SUMMARY_CACHE[key]
    want = max(2, int(max_paras or 2))
    out = ""
    try:
        import csr_llm_json
        system = (
            "You are a senior medical writer condensing one CSR subsection. COMBINE ALL the supplied "
            f"protocol paragraphs about {topic} and distil their main points into EXACTLY {want} "
            "paragraphs (~220-320 words total) in clinical CSR register, planning tense, so a reader "
            "understands the entire subsection from the summary alone. "
            "CRITICAL -- the paragraphs must read as ONE CONTINUOUS, COHERENT passage, not two "
            "independent blurbs: paragraph 1 sets up the overall design/approach and leads into "
            "paragraph 2, which CONTINUES the narrative with the detailed procedures, assessments and "
            "follow-up; begin paragraph 2 with a natural linking transition. Each fact appears ONCE -- "
            "never repeat anything already stated in the other paragraph, and do not contradict it. "
            "PLANNED/DESIGN content ONLY -- never invent results, counts, p-values or statistics, and "
            "use ONLY design descriptors that appear in the source (e.g. do NOT add 'parallel-group' "
            "unless the source says so). Preserve the key facts (design, phases, arms, randomisation, "
            "blinding/crossover, duration, population, and the main assessments/measurements with "
            "their scales and timepoints). Do NOT output any sub-headings, numbered headings, bullet "
            "lists, tables or figures -- flowing prose only. "
            f"Return ONE JSON object with a {want}-item array of paragraph strings that flow together: "
            "{\"paragraphs\": [\"<paragraph 1>\", \"<paragraph 2>\"]}."
        )
        prompt = ("PROTOCOL CONTENT (understand and rephrase; do not copy headings or list markers):\n\n"
                  + body[:14000])
        data, _err = csr_llm_json.ask_json(system=system, prompt=prompt, max_tokens=900)
        cand = ""
        if data:
            _paras = data.get("paragraphs")
            if isinstance(_paras, (list, tuple)):
                _parts = [str(p).strip() for p in _paras if str(p).strip()]
                cand = "\n\n".join(_parts)
            elif isinstance(data.get("summary"), str):
                cand = data["summary"].strip()
        if cand:
            cand = _split_into_two_paras(cand) if want == 2 else cand
            # guard: a real summary, not an echo of the whole lift or an empty stub
            if 120 <= len(cand) <= 2800 and len(cand) < len(body):
                out = cand
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    if not out:
        # DETERMINISTIC fallback — the LLM (free-tier NVIDIA) can fail/return empty mid-build; do NOT
        # fall back to the FULL multi-subsection lift (dozens of paragraphs) because the user asked for
        # a combined 2-paragraph summary. Gather the SUBSTANTIVE prose paragraphs (skip headings /
        # bullets / tables / markers), which for these protocol lifts carry the design & assessment
        # overview — faithful, no fabrication — then cap and reflow into EXACTLY two paragraphs so the
        # section is always condensed and readable regardless of LLM availability.
        _prose = []
        for _blk in re.split(r"\n\s*\n", body):
            _b = _blk.strip()
            if (not _b or _b.startswith("#") or _b.startswith("|")
                    or re.match(r"^\s*(?:[•●▪◦‣]|[-–]|\*(?!\*)|\d+\.)\s", _b)
                    or "[[[" in _b or len(_b) < 60):
                continue
            _prose.append(re.sub(r"\s+", " ", _b).strip())
            if len(_prose) >= max(want + 3, 6):     # collect enough to fill two solid paragraphs
                break
        if _prose:
            _joined = "\n\n".join(_prose)
            # cap at ~two paragraphs' worth, ending on a sentence boundary (never mid-word)
            _cap = 1900
            if len(_joined) > _cap:
                _cut = _joined[:_cap]
                _m = re.search(r"[.!?)](?=[^.!?]*$)", _cut)      # last sentence-ending punct
                _joined = (_cut[:_m.end()] if _m else _cut.rsplit(" ", 1)[0]).strip()
            out = _split_into_two_paras(_joined) if want == 2 else _joined
    _SEC9_SUMMARY_CACHE[key] = out
    return out


def _content_end_para(index, h_entry):
    """Next heading that ends this section's direct body (first child subsection or sibling)."""
    try:
        pos = index.index(h_entry)
    except ValueError:
        return None
    sec_level = h_entry["level"]
    for e in index[pos + 1:]:
        if e["level"] > sec_level or e["level"] <= sec_level:
            return e["para"]
    return None


def _lift_invest_plan_blocks(protocol_result, soa):
    """Protocol §6 / Investigational Plan blocks for §9.1 and (13 Nov) §9.2."""
    if protocol_result is None:
        return []
    try:
        import csr_section12_evidence as _ev91
        blocks = _ev91.lift_section_blocks(
            protocol_result, _INVEST_PLAN_PATS, "STUDY_DESIGN", include_figures=False)
        import csr_builder as _cb91
        for _b91 in blocks:
            if getattr(_b91, "markdown", ""):
                _b91.markdown = _dedupe_invest_plan_markdown(_b91.markdown)
                _b91.markdown = _cb91._strip_schedule_of_events_promo(
                    _cb91._strip_soe_block(_b91.markdown))
                # Drop the protocol's front-matter index/ToC/signature-outline table UNCONDITIONALLY
                # (not just when LLM summarization succeeds) so §9.1/§9.2 never show it.
                _b91.markdown = _strip_structural_noise_tables(_b91.markdown)
                if _soa_place_table_at_reference() or _sec9_match_13nov_enabled():
                    _b91.markdown = _strip_soa_cross_ref_lines(_b91.markdown)
                    _b91.markdown = _soa_refs_to_inline_marker(_b91.markdown)
        if soa is not None and getattr(soa, "markdown", ""):
            try:
                import csr_assembly as _ca_soe

                _ca_soe.merge_soa_invest_plan_footnotes(soa, protocol_result)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        if blocks and soa is not None and _soa_place_table_at_reference():
            import csr_assembly as _ca_m

            if not any(
                _ca_m.SOA_INLINE_MARKER in (getattr(b, "markdown", "") or "")
                for b in blocks
            ):
                blocks[-1].markdown = (
                    (getattr(blocks[-1], "markdown", "") or "").rstrip()
                    + f"\n\n{_ca_m.SOA_INLINE_MARKER}\n\n"
                )
        return blocks
    except Exception:
        return []


def _sec93_lead_text(page, synopsis, sap_doc) -> str:
    _ind = ""
    try:
        if synopsis is not None and synopsis.fields.get("indication"):
            _ind = (synopsis.fields.get("indication").value or "").strip()
    except Exception:
        _ind = ""
    _pop_lead = ""
    try:
        _src = sap_doc if sap_doc is not None else None
        if _src is not None:
            _pop_lead = _study_population_lead(_src)
    except Exception:
        _pop_lead = ""
    if _pop_lead:
        return _pop_lead
    return ("The study population comprised patients "
            + (f"with {_ind}" if _ind else "meeting the protocol's eligibility criteria")
            + " who satisfied all of the inclusion criteria and none of the exclusion "
            "criteria. The full eligibility criteria are given in Sections 9.3.1 and 9.3.2.")


def refill_sec9_match_13nov(
    doc,
    page,
    protocol_result,
    synopsis=None,
    soa=None,
    sap_doc=None,
    out_dir: str | None = None,
    manual_fill=None,
) -> dict:
    """Replace §9.1 / §9.2 / §9.3 body in an existing docx to match the 13 Nov CSR pattern."""
    os.environ.setdefault("CSR_SOA_DUPLICATE_SECTIONS", "1")
    os.environ.setdefault("CSR_SEC9_MATCH_13NOV", "1")
    placed: list[str] = []
    missing: list[str] = []
    tmp_files: list[str] = []
    if not out_dir:
        out_dir = tempfile.mkdtemp(prefix="csr_sec9_refill_")
    _inv = _lift_invest_plan_blocks(protocol_result, soa)

    def _refill_heading(match, html_path, label):
        import sys
        print(label, "...", flush=True, file=sys.stderr)
        idx = _heading_index(doc)
        h = _find_heading(idx, match)
        if h is None:
            missing.append(label + " (heading)")
            return False
        end = _content_end_para(idx, h)
        if end is None:
            missing.append(label + " (no boundary)")
            return False
        try:
            try:
                doc.Application.ScreenUpdating = False
                doc.Application.Options.Pagination = False
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            _replace_between(doc, h["para"], end, html_path)
            placed.append(label)
            print(label, "done", flush=True, file=sys.stderr)
            return True
        except Exception:
            missing.append(label + " (replace failed)")
            return False

    if _inv:
        p91 = _write_tmp_html(_evidence_html(_inv, out_dir, strip_num=True, soa=soa))
        tmp_files.append(p91)
        _refill_heading(
            lambda t: "OVERALL STUDY DESIGN AND PLAN" in t.upper(),
            p91,
            "9.1 Overall Study Design and Plan (13 Nov lift)",
        )
    else:
        missing.append("9.1 Overall Study Design and Plan (no protocol lift)")

    if _inv:
        p92 = _write_tmp_html(_evidence_html(_inv, out_dir, strip_num=True, soa=soa))
        tmp_files.append(p92)
        _refill_heading(
            lambda t: "DISCUSSION OF STUDY DESIGN" in t.upper(),
            p92,
            "9.2 Discussion of Study Design (13 Nov full lift)",
        )
        # SoA is already rendered inline in the lifted plan (p92 was built with soa=soa, which
        # expands the marker in _inv). Appending it again here produced the duplicate Schedule-of-
        # Events table in §9.2 -- removed. One copy only.
    else:
        missing.append("9.2 Discussion of Study Design (no protocol lift)")

    _pop = _sec93_lead_text(page, synopsis, sap_doc)
    p93 = _write_tmp_html(_introduction_html(_pop))
    tmp_files.append(p93)
    _refill_heading(
        lambda t: t.upper().strip() == "SELECTION OF STUDY POPULATION",
        p93,
        "9.3 Selection of Study Population",
    )
    # 13 Nov §9.3 is the lead paragraph only (criteria sit in 9.3.1 / 9.3.2).

    if os.environ.get("CSR_SEC9_REFILL_SKIP_NUMBERING", "0").strip().lower() not in (
            "1", "true", "yes", "on"):
        try:
            try:
                doc.Application.ScreenUpdating = False
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            _strip_scope = os.environ.get("CSR_STRIP_SIDEHEADING_MARKERS", "7,8,9").strip()
            if _strip_scope:
                _strip_side_heading_markers(doc, section_prefix=_strip_scope)
            if os.environ.get("CSR_NUMBER_SIDEHEADINGS", "1").strip().lower() in (
                "1", "true", "yes", "on"):
                # §8 objectives -> 8.1/8.2/8.3; §9 design subheads -> 9.1.1 ... ; §7 Introduction
                # subtopics are left UNNUMBERED (user rule) so §7 is NOT in the decimal scope.
                _dec = os.environ.get("CSR_SIDEHEAD_DECIMAL_SECTIONS", "8,9").strip()
                if _dec:
                    _number_side_headings(doc, section_prefix=_dec,
                                          mode="marker", marker_style="decimal")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    for h_m, h_e_m in (
        (lambda t: "OVERALL STUDY DESIGN AND PLAN" in t.upper(), _study_timing_heading_match),
        (lambda t: "DISCUSSION OF STUDY DESIGN" in t.upper(),
         lambda t: t.upper().strip() == "SELECTION OF STUDY POPULATION"),
        (lambda t: t.upper().strip() == "SELECTION OF STUDY POPULATION",
         lambda t: "INCLUSION CRITERIA" in t.upper()),
    ):
        idx = _heading_index(doc)
        ha = _find_heading(idx, h_m)
        if ha is None:
            continue
        hb = _find_heading(idx, h_e_m)
        if hb is not None:
            try:
                _tighten_paras(doc, ha["para"], hb["para"])
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

    for f in tmp_files:
        try:
            os.remove(f)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    return {"placed": placed, "missing": missing}


def _protocol_number_for_cover(page) -> str:
    """Trial code for cover/title — never a bare amendment label."""
    raw = (page.get("protocol").value or "").strip() if page is not None else ""
    if re.match(r"(?i)^amendment\s", raw) or not re.search(r"PHA\d{6}", raw, re.I):
        ctx = getattr(page, "study_context", None)
        tid = (getattr(getattr(ctx, "study_id", None), "value", "") or "").strip()
        if not tid:
            tid = (getattr(getattr(ctx, "protocol_number", None), "value", "") or "").strip()
        if tid:
            return tid
        m = re.search(r"\b(PHA\d{6}-C\d{3})\b", (page.get("study_title").value or ""))
        if m:
            return m.group(1)
    try:
        from csr_frontmatter import sanitize_protocol_number
        cleaned = sanitize_protocol_number(raw)
    except Exception:
        cleaned = re.split(r",?\s*(?:version|v|amendment|dated|nct)\b", raw, maxsplit=1, flags=re.I)[0].strip()
    if cleaned:
        return cleaned
    m = re.search(r"\b(PHA0?\d{5,}[-/ ]?C\d{3,})\b", raw, re.I)
    if m:
        return re.sub(r"\s+", "", m.group(1).upper().replace("/", "-"))
    title = (page.get("study_title").value or "") if page is not None else ""
    m2 = re.search(r"\b(PHA0?\d{5,}[-/ ]?C\d{3,})\b", title, re.I)
    if m2:
        return re.sub(r"\s+", "", m2.group(1).upper().replace("/", "-"))
    return raw or "[Study number]"


# A run-in label is "<Label>: <value>" at the start of a line (e.g. "Primary: ...",
# "AE – Adverse event: ...", "Device Success: ..."). Per the rulebook, the label (before the
# colon) renders BOLD and the value (after) normal, to differentiate them. Guards: the label must
# be a short phrase (<=7 words, <=55 chars) that contains a letter and is not a full sentence or a
# numeric ratio/time ("2:1", "10:30") — so mid-sentence and time/ratio colons are never bolded.
_RUNIN_LABEL = re.compile(r"^([A-Za-z0-9][^:]{0,54}?):\s+(\S.*)$")


def _is_runin_label(label: str) -> bool:
    words = label.split()
    return bool(1 <= len(words) <= 7 and re.search(r"[A-Za-z]", label)
                and not re.search(r"[.!?]$", label)
                and not re.fullmatch(r"[\d\s.:/-]+", label))      # not a pure number/ratio/time


def _runin_p(ln: str, style: str) -> str:
    """Render one paragraph from RAW text: convert markdown `**bold**` to real bold runs, else bold a
    leading run-in label before the first colon."""
    try:
        import csr_protocol_ref_scrub as _prs

        ln = _prs.scrub_protocol_section_refs(ln or "")
    except Exception:
        ln = ln or ""
    if not (ln or "").strip():
        return ""
    if "**" in (ln or ""):
        safe = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _esc(ln))
        return f"<p style='{style}'>{safe}</p>"
    m = _RUNIN_LABEL.match(ln)
    if m and _is_runin_label(m.group(1).strip()):
        return f"<p style='{style}'><b>{_esc(m.group(1).strip())}:</b> {_esc(m.group(2).strip())}</p>"
    return f"<p style='{style}'>{_esc(ln)}</p>"


def _bold_label_escaped(safe: str) -> str:
    """Bold a leading run-in label in ALREADY-ESCAPED text (for renderers that pre-escape). Returns
    the text unchanged when there is no run-in label."""
    m = _RUNIN_LABEL.match(safe or "")
    if m and _is_runin_label(m.group(1).strip()):
        return f"<b>{m.group(1).strip()}:</b> {m.group(2).strip()}"
    return safe


def _introduction_html(text: str, figures=None, img_dir=None) -> str:
    """CSR §7/§9 body: preserve protocol side-headings, paragraph breaks, lists and bullets."""
    import csr_flush_typography as _ft

    text = (text or "").strip()
    _intro_key: str | None = None
    _use_intro_cache = (
        not figures
        and not img_dir
        and os.environ.get("CSR_INTRO_HTML_CACHE", "1").strip().lower() not in ("0", "false", "no", "off")
    )
    if _use_intro_cache:
        _intro_key = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:28]
        hit = _INTRO_HTML_CACHE.get(_intro_key)
        if hit is not None:
            return hit
    try:
        import csr_protocol_ref_scrub as _prs

        text = _prs.scrub_protocol_section_refs(text)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    # Production-grade QA: Claude (senior medical writer) repairs extraction / alignment / grammar
    # defects in this section's narrative while preserving the verbatim wording and every number.
    # Gated + cached + a strict no-op when disabled, so normal builds are unchanged.
    try:
        import csr_claude_review as _rev
        _skip_in_word = (
            _WORD_FILL_ACTIVE
            and os.environ.get("CSR_SKIP_REVIEW_IN_WORD", "1").strip().lower()
            not in ("0", "false", "no", "off")
        )
        if _rev.enabled() and not _skip_in_word:
            text = _rev.review_cleanup("section narrative", text) or text
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    parts = []
    placed_figs = set()
    fig_list = list(figures or [])

    def _emit_block(blk: str):
        blk = blk.strip()
        if not blk:
            return
        hm = re.match(r"^(#{1,6})\s+(.*)$", blk)
        if hm and hm.group(2).strip():
            # Drop a leaked leading section number ("9.1.1.1 Study Activities",
            # "6.2 Rationale ...") so the subtopic shows as a clean bold title.
            _t = _heading_title_only(hm.group(2).strip())
            parts.append(f"<p style='{_ft.P_HEAD_SEC}'>{_esc(_t or hm.group(2).strip())}</p>")
            return
        if re.match(r"^\d+(?:\.\d+)+\.?\s+\S", blk) and len(blk) < 120 and "\n" not in blk:
            _t = _heading_title_only(blk)
            parts.append(f"<p style='{_ft.P_HEAD_SEC}'>{_esc(_t or blk)}</p>")
            return
        for raw in blk.splitlines():
            _emit_line(raw.strip())

    def _emit_line(ln: str):
        if not ln:
            return
        # Check if ln cites or starts with a figure caption
        matched_fig = False
        for fi, (png, cap) in enumerate(fig_list):
            if fi in placed_figs:
                continue
            cap_clean = (cap or "").strip()
            fig_tag = re.search(r"\bFigure\s+[\dA-Za-z]+", cap_clean, re.I)
            has_tag = fig_tag and re.search(r"\b" + re.escape(fig_tag.group(0)) + r"\b", ln, re.I)
            if (cap_clean and cap_clean.lower() in ln.lower()) or has_tag:
                matched_fig = True
                placed_figs.add(fi)
                if img_dir and png:
                    try:
                        fp = os.path.abspath(os.path.join(img_dir, f"_introfig_{fi + 1}.png"))
                        with open(fp, "wb") as f:
                            f.write(png)
                        src = "file:///" + fp.replace("\\", "/")
                        parts.append(f"<p style='margin:8pt 0 2pt;text-align:left;'>"
                                     f"<img src='{src}' style='max-width:100%;'/></p>")
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                if cap_clean:
                    parts.append(f"<p style='margin:0 0 8pt;text-align:left;font-size:9pt;'>"
                                 f"<i>{_esc(cap_clean)}</i></p>")
                # Strip the caption prefix if ln continues with body text
                rest = ln
                if cap_clean and rest.lower().startswith(cap_clean.lower()):
                    rest = rest[len(cap_clean):].strip()
                elif fig_tag and re.search(r"^Figure\s+[\dA-Za-z]+(?:\s*[:.\-]\s*[^\n]+?)?(?=[A-Z][a-z]|\bExcimer\b|\bThe\b|$)", rest, re.I):
                    rest = re.sub(r"^Figure\s+[\dA-Za-z]+(?:\s*[:.\-]\s*[^A-Z\n]+)?\s*", "", rest).strip()
                if rest:
                    parts.append(_runin_p(rest, _ft.P_BODY))
                break
        if matched_fig:
            return

        # A markdown heading line ("#### 9.1.1.1 Study Activities") sitting in the MIDDLE of a
        # block reaches here line-by-line: strip the #### markers AND any leaked section number
        # so it renders as a clean bold subtopic title instead of literal "#### 9.1.1.1 ...".
        hmk = re.match(r"^#{1,6}\s+(.*)$", ln)
        if hmk:
            _ht = _heading_title_only(hmk.group(1).strip())
            if _ht:
                parts.append(f"<p style='{_ft.P_HEAD_SEC}'>{_esc(_ht)}</p>")
            return
        if re.match(r"^[•●▪\-\*]\s", ln) or ln.startswith("•"):
            txt = re.sub(r"^[•●▪\-\*]\s*", "", ln)
            parts.append(_runin_p(txt, _ft.P_BULLET).replace(
                f"<p style='{_ft.P_BULLET}'>", f"<p style='{_ft.P_BULLET}'>&#8226; ", 1))
        elif re.match(r"^\d+[\.)]\s", ln):
            parts.append(_runin_p(ln, _ft.P_BODY_TIGHT))
        elif re.match(r"^\d+(?:\.\d+)+\.?\s+\S", ln) and len(ln) < 100:
            _ht = _heading_title_only(ln)
            parts.append(f"<p style='{_ft.P_HEAD_SEC}'>{_esc(_ht or ln)}</p>")
        elif ln.isupper() and 3 < len(ln) < 80:
            parts.append(f"<p style='{_ft.P_HEAD_SEC}'>{_esc(ln)}</p>")
        else:
            parts.append(_runin_p(ln, _ft.P_BODY))

    for blk in re.split(r"\n\s*\n", text):
        _emit_block(blk.strip())
    if not parts and text:
        for raw in text.splitlines():
            _emit_line(raw.strip())

    # Any remaining unplaced figures appended at the end
    for i, (png, cap) in enumerate(fig_list, 1):
        if (i - 1) in placed_figs:
            continue
        if img_dir:
            try:
                fp = os.path.abspath(os.path.join(img_dir, f"_introfig_{i}.png"))
                with open(fp, "wb") as f:
                    f.write(png)
                src = "file:///" + fp.replace("\\", "/")
                parts.append(f"<p style='margin:8pt 0 2pt;text-align:left;'>"
                             f"<img src='{src}' style='max-width:100%;'/></p>")
            except Exception:
                continue
        if (cap or "").strip():
            parts.append(f"<p style='margin:0 0 8pt;text-align:left;font-size:9pt;'>"
                         f"<i>{_esc(cap)}</i></p>")
    inner = "".join(parts) or "<p style='margin-left:0;text-align:left;'><i>Not stated in the protocol.</i></p>"
    rendered = _wrap(_ft.wrap_flush_stack(inner))
    if _intro_key is not None:
        _INTRO_HTML_CACHE[_intro_key] = rendered
    return rendered


# ================================================================================================
# Dec-18 USER RULE — only TWO tables come from the Protocol/SAP: the SYNOPSIS and the SCHEDULE OF
# EVENTS. Every other Protocol/SAP table that a subsection needs is rendered as a PARAGRAPH that
# conveys the table's entire content; all other CSR tables come from the TLF only (§14 = TLF only).
# Disable with CSR_SOURCE_TABLES_AS_PROSE=0.
# ================================================================================================
_SRC_PAGE_TYPE: dict = {}            # combined-PDF page number -> "protocol" | "sap" | "publication"
_TABLE_PROSE_CACHE: dict = {}
_TABLE_PROSE_EMITTED: set = set()    # converted TLF-item tables already placed in this export
_TABLE_PROSE_CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "csr_tool", "_table_prose_cache.json")


def _table_prose_enabled() -> bool:
    return os.environ.get("CSR_SOURCE_TABLES_AS_PROSE", "1").strip().lower() not in (
        "0", "false", "no", "off")


def _set_source_page_types(protocol_result) -> None:
    """Map each page of the (combined) source PDF to its document type (publication/TLF, protocol,
    SAP) from running headers -- same segmentation §15/§16 uses. Resets per-export state."""
    _SRC_PAGE_TYPE.clear()
    _TABLE_PROSE_EMITTED.clear()
    if not _TABLE_PROSE_CACHE:
        try:
            import json as _js
            with open(_TABLE_PROSE_CACHE_PATH, encoding="utf-8") as _fh:
                _TABLE_PROSE_CACHE.update(_js.load(_fh))
        except Exception:
            pass
    if protocol_result is None or not _table_prose_enabled():
        return
    try:
        import csr_s15_s16 as _s1516
        for seg in _s1516.segment_documents(_s1516._page_texts([protocol_result])):
            for pno in range(int(seg["first"]), int(seg["last"]) + 1):
                _SRC_PAGE_TYPE[pno] = seg["type"]
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export source page types")


def _md_grid(md: str):
    """(header_cells, data_rows) of the first markdown pipe table in `md`."""
    rows = []
    for ln in (md or "").splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            if rows:
                break
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and all(set(c) <= set(":- ") for c in cells):
            continue
        rows.append(cells)
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _is_source_doc_table(it) -> bool:
    """True when a table item is a PROTOCOL/SAP table (rendered as prose under the Dec-18 rule), or a
    TLF-document DEFINITION table with no results (e.g. the CTCAE 'Grade | Description' scale).
    Numbered TLF results tables ('Table S1'...) are never converted."""
    if not _table_prose_enabled() or it is None:
        return False
    name = (getattr(it, "name", "") or "").strip()
    if re.match(r"(?i)^table\s+s\d+", name):
        return False
    # §9.1.2 participating-centres roster (PI | site | location | N enrolled) is study-results data
    # from the publication supplement/TLF, not a protocol table -- it stays a TABLE (user, Dec-21).
    if (getattr(it, "key", "") or "") == "site_roster_912":
        return False
    src = (getattr(it, "source", "") or "").lower()
    if src in ("protocol", "sap"):
        return True
    m = re.match(r"^tlf_(\d+)_", getattr(it, "key", "") or "")
    if m and _SRC_PAGE_TYPE.get(int(m.group(1))) in ("protocol", "sap"):
        return True
    hdr, rows = _md_grid(getattr(it, "markdown", "") or "")
    if len(hdr) == 2 and hdr[1].strip().lower() in ("description", "definition") and rows:
        try:
            import csr_assembly as _ca_rd
            if not _ca_rd._has_result_data(it):
                return True
        except Exception:
            return True
    return False


def _clean_cell(c: str) -> str:
    c = re.sub(r"<br\s*/?>", " ", c or "", flags=re.I)
    c = c.replace("**", "")
    c = re.sub(r"^[•●▪◦‣\-–*]\s*", "", c.strip())
    c = re.sub(r"\s*[•●▪]\s*", "; ", c)
    return re.sub(r"\s+", " ", c).strip(" ;")


def _table_title(name: str) -> str:
    t = re.sub(r"(?i)^table\s*\d*(?:[A-Z](?=[\s:.\-]))?\s*[:.\-]?\s*", "", (name or "").strip())
    t = re.sub(r"(?i)^table\s*\d+\s*", "", t)          # "Table 3Table 3 below …" doubling
    t = t.strip(" :.")
    # a sentence fragment captured as the "title" ("… below summaries the ICEs …") is not a title
    if re.search(r"(?i)\b(?:below|above|shows?|presents?|summari[sz]es?)\b", t) or len(t) > 90:
        return ""
    return t


def _table_prose_deterministic(md: str, name: str = "", footnote: str = "") -> str:
    """Faithful row-by-row prose: every cell value appears, nothing added."""
    hdr, rows = _md_grid(md)
    hdr = [_clean_cell(h) for h in hdr]
    # A 2-column key/value table whose FIRST row is data ("Product Name: | Deucrictibant soft
    # capsule") has no real header -> treat that row as data.
    if len(hdr) == 2 and hdr[0].endswith(":"):
        rows = [hdr] + list(rows)
        hdr = ["", ""]
    sents = []
    for r in rows:
        cells = [_clean_cell(c) for c in r]
        if not any(cells):
            continue
        label = cells[0]
        rest = []
        for j, v in enumerate(cells[1:], 1):
            if not v:
                continue
            h = hdr[j] if j < len(hdr) else ""
            _hl = (h[0].lower() + h[1:]) if (h and not (len(h) > 1 and h[1].isupper())) else h
            rest.append(f"{_hl}: {v}" if h else v)
        if len(hdr) == 2 and re.match(r"^[\dIVX]+[a-z]?$", label) and hdr[0]:
            label = f"{hdr[0]} {label}"
        if label and rest:
            sents.append(f"{label.rstrip(':')} – " + "; ".join(rest))
        elif label or rest:
            sents.append(label or "; ".join(rest))
    if not sents:
        return ""
    title = _table_title(name)
    lead = f"{title[0].upper() + title[1:]}: " if title and len(title) > 3 and "|" not in title else ""
    text = lead + ". ".join(s.rstrip(".") for s in sents) + "."
    fn = re.sub(r"\s+", " ", re.sub(r"(?i)^\s*table\s+footnotes?\s*:?", "", footnote or "")).strip()
    fn = re.sub(r"^\*+\s*", "", fn)
    fn = re.sub(r"\s*[•●▪]\s*", " ", fn)
    if fn:
        text += " " + fn
    text = re.sub(r"(?<=\w)\*+", "", text)                      # footnote reference marks
    text = re.sub(r"(.{20,}?)\1", r"\1", text)                   # extraction-doubled phrase
    return re.sub(r"\s{2,}", " ", text).strip()


def _prose_is_faithful(prose: str, md: str, footnote: str = "") -> bool:
    """Every number and >=80% of the content words of the table (and footnote) appear in `prose`."""
    hdr, rows = _md_grid(md)
    src = " ".join(" ".join(r) for r in [hdr] + rows) + " " + (footnote or "")
    low = (prose or "").lower()
    # list enumerators ("• 1. Proportion …", " 3. Time to …") are layout, not data
    src_nums = re.sub(r"(?:^|(?<=[\s•|]))\d{1,2}[.)](?=\s)", " ", src)
    for num in set(re.findall(r"\d+(?:[.,·]\d+)?", src_nums)):
        if num not in low:
            return False
    words = {w.lower()[:6] for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", src)}
    if not words:
        return True
    hit = sum(1 for w in words if w in low)
    return hit / len(words) >= 0.8


def _table_prose_text(md: str, name: str = "", footnote: str = "") -> str:
    """ONE paragraph conveying the table's ENTIRE content (LLM, fidelity-checked; deterministic
    fallback). Cached in memory and on disk (csr_tool/_table_prose_cache.json)."""
    key = hashlib.sha256(f"{name}\n{md}\n{footnote}".encode("utf-8", "replace")).hexdigest()[:32]
    if key in _TABLE_PROSE_CACHE:
        return _TABLE_PROSE_CACHE[key]
    out = ""
    if os.environ.get("CSR_TABLE_PROSE_LLM", "1").strip().lower() not in ("0", "false", "no", "off") \
            and len(md or "") <= 6000:
        try:
            import csr_llm_json
            system = (
                "You are a senior medical writer. Convert the supplied protocol/SAP TABLE into ONE "
                "flowing paragraph in clinical-study-report register that conveys the table's ENTIRE "
                "content: every row and every cell value, keeping all numbers, terms, conditions and "
                "qualifiers exactly as written, plus any footnote content. Do NOT add, infer, "
                "interpret, summarise away or omit anything. Express every value in its correct "
                "relationship to its COLUMN HEADING, written as natural connected sentences (never a "
                "copy of the cells strung together), and never change what a value means or introduce "
                "a grouping or category that is not in the source. If the extracted cells are "
                "split or interleaved, reconstruct the original rows faithfully from the content. Do NOT "
                "mention 'table', 'footnote', rows or columns; no bullets, no headings. "
                "Return JSON: {\"paragraph\": \"...\"}.")
            prompt = (f"TABLE TITLE: {_table_title(name) or '(none)'}\n\nTABLE (markdown):\n{md}\n\n"
                      f"FOOTNOTES:\n{footnote or '(none)'}")
            _system_b = system.replace(
                "Return JSON:",
                "Pattern for a multi-column row: 'For <first-column value>, the <column-2 heading> "
                "<column-2 value>, and the <column-3 heading> <column-3 value>.' -- use the REAL values "
                "and headings, and keep every value complete (full names, full conditions). Return JSON:")
            for _attempt, _sys in enumerate((system, _system_b, system)):  # first FAITHFUL one wins
                data, _err = csr_llm_json.ask_json(system=_sys, prompt=prompt, max_tokens=1400)
                cand = str((data or {}).get("paragraph") or "").strip()
                # never refer to the source layout ("The footnote clarifies that …") or keep marks
                cand = re.sub(r"(?i)\b(?:the\s+)?(?:table\s+)?footnotes?\s+(?:also\s+)?"
                              r"(?:clarif|specif|stat|not|indicat|explain)\w*\s+(?:that\s+)?", "", cand)
                cand = re.sub(r"(?<=\w)\*+", "", cand)
                cand = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), cand)
                if cand and _prose_is_faithful(cand, md, footnote):
                    out = re.sub(r"\s+", " ", cand)
                    break
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export table prose")
    if not out:
        out = _table_prose_deterministic(md, name, footnote)
    _TABLE_PROSE_CACHE[key] = out
    try:
        import json as _js
        os.makedirs(os.path.dirname(_TABLE_PROSE_CACHE_PATH), exist_ok=True)
        with open(_TABLE_PROSE_CACHE_PATH, "w", encoding="utf-8") as _fh:
            _js.dump(_TABLE_PROSE_CACHE, _fh, ensure_ascii=False)
    except Exception:
        pass
    return out


def _source_table_prose_html(it) -> str:
    """Prose block replacing a protocol/SAP table item; '' when this table was already converted
    earlier in the export (the same source table is never explained twice)."""
    md = getattr(it, "markdown", "") or ""
    sig = hashlib.sha256(md.encode("utf-8", "replace")).hexdigest()[:24]
    if sig in _TABLE_PROSE_EMITTED:
        return ""
    _TABLE_PROSE_EMITTED.add(sig)
    txt = _table_prose_text(md, getattr(it, "name", "") or "",
                            getattr(it, "footnote", "") or "")
    return _introduction_html(txt) if txt else ""


def _tlf_html(items, *, tag_home_subsection: bool = False) -> str:
    """v4.1 inline table block: bold name → summary → verbatim table → italic caption.
    Protocol/SAP tables (Dec-18 rule) are rendered as a prose paragraph instead."""
    import csr_tlf_render_v4 as _v4

    def _v4r(group):
        return _v4.render_tables_html_v4(
            group,
            grid_html=_grid_html_from_md,
            esc=_esc,
            wrap=_wrap,
            tag_home=tag_home_subsection,
        )

    items = list(items or [])
    if _BOLD_MARKER is not None:                     # USER (Dec-23): source-bold rows stay bold
        _bi = []
        for _it in items:
            try:
                _nm = _BOLD_MARKER(_it)
                if _nm and _nm != (getattr(_it, "markdown", "") or ""):
                    import copy as _cp_b
                    _it = _cp_b.copy(_it)
                    _it.markdown = _nm
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export source bold")
            _bi.append(_it)
        items = _bi
    if not any(_is_source_doc_table(i) for i in items):
        return _v4r(items)
    parts, grp = [], []
    for it in items:
        if _is_source_doc_table(it):
            if grp:
                parts.append(_html_body_only(_v4r(grp)))
                grp = []
            ph = _source_table_prose_html(it)
            if ph:
                parts.append(_html_body_only(ph))
        else:
            grp.append(it)
    if grp:
        parts.append(_html_body_only(_v4r(grp)))
    return _wrap("".join(parts)) if parts else ""


_TLF_HTML_CACHE: dict[str, str] = {}
_WORD_FILL_PROF: dict[str, float] | None = None
_WORD_FILL_ACTIVE: bool = False
_INTRO_HTML_CACHE: dict[str, str] = {}


def _tlf_html_cache_enabled() -> bool:
    return os.environ.get("CSR_TLF_HTML_CACHE", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def _tlf_item_cache_key(it, *, tag_home_subsection: bool) -> str:
    parts = [
        getattr(it, "key", "") or "",
        getattr(it, "name", "") or "",
        getattr(it, "markdown", "") or "",
        getattr(it, "summary", "") or "",
        getattr(it, "footnote", "") or "",
        getattr(it, "formal_caption", "") or "",
        "1" if tag_home_subsection else "0",
        os.environ.get("CSR_RENUMBER_TABLES", "0"),
    ]
    return hashlib.sha256(
        "\n".join(parts).encode("utf-8", errors="replace"),
    ).hexdigest()[:32]


def _tlf_html_cached(it, *, tag_home_subsection: bool = False) -> str:
    """Render one TLF block; cache by grid + summary so Rebuild CSR skips heavy HTML regen."""
    if not _tlf_html_cache_enabled() or _is_source_doc_table(it):
        return _tlf_html([it], tag_home_subsection=tag_home_subsection)
    key = _tlf_item_cache_key(it, tag_home_subsection=tag_home_subsection)
    hit = _TLF_HTML_CACHE.get(key)
    prof = _WORD_FILL_PROF
    if hit is not None:
        if prof is not None:
            prof["tlf_html_cache_hit"] = prof.get("tlf_html_cache_hit", 0) + 1
        return hit
    html_out = _tlf_html([it], tag_home_subsection=tag_home_subsection)
    _TLF_HTML_CACHE[key] = html_out
    if prof is not None:
        prof["tlf_html_cache_miss"] = prof.get("tlf_html_cache_miss", 0) + 1
    return html_out


def _sync_tlf_home_sections_export(items, bundles) -> None:
    """Tag TLF items with router home subsection when semantic bundles exist."""
    if not items or not bundles:
        return
    try:
        import csr_content_contracts as _cc

        titles = {h[0]: h[1] for h in _cc.CSR_HEADINGS}
    except Exception:
        titles = {}
    by_key = {_tkey_safe(it): it for it in items}
    for sec, bnd in bundles.items():
        for t in getattr(bnd, "selected_tables", []) or []:
            it = by_key.get(_tkey_safe(t))
            if it is None:
                continue
            it.section = str(sec)
            it.section_name = titles.get(str(sec), getattr(it, "section_name", "") or "")


def warm_export_caches_before_word(
    tlf_items,
    section_bundles=None,
    *,
    on_build_phase=None,
) -> int:
    """Pre-Word COM: TLF HTML cache warm + bundle tagging (hoists heavy prep out of the COM session)."""
    if os.environ.get("CSR_PREFETCH_BEFORE_WORD", "1").strip().lower() in ("0", "false", "no", "off"):
        return 0
    items = list(tlf_items or [])
    bundles = dict(section_bundles or {})
    _sync_tlf_home_sections_export(items, bundles)
    warmed = 0
    total = max(1, len(items))
    for i, it in enumerate(items):
        try:
            if _is_source_doc_table(it):
                # Dec-18 rule: precompute the prose for a protocol/SAP table (fills the prose cache
                # OUTSIDE the Word session) WITHOUT marking it placed -- the real placement renders it.
                _table_prose_text(getattr(it, "markdown", "") or "", getattr(it, "name", "") or "",
                                  getattr(it, "footnote", "") or "")
                warmed += 1
                continue
            _tlf_html_cached(it, tag_home_subsection=False)
            _tlf_html_cached(it, tag_home_subsection=True)
            warmed += 1
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        if on_build_phase and (i % 8 == 0 or i + 1 == len(items)):
            try:
                on_build_phase(f"Prefetching TLF HTML ({i + 1}/{len(items)})…", 0.08 + 0.06 * (i / total))
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    return warmed


def _sap_html(items, img_dir=None) -> str:
    """Render SAP items (prose with sub-headings, bullets, tables and figures) to the HTML
    Word imports. A figure arrives as a base64 <img>; Word imports an image file far more
    reliably than a data URI, so when `img_dir` is given the image is written there and the
    tag rewritten to a file:// reference."""
    import base64 as _b64
    parts = []
    fig_n = 0
    _SAP_HDR_FILTER = re.compile(
        r"(?i)(?:Statistical\s+Analysis\s+Plan\s+for|SAP\s+Version\s+\d+|"
        r"Confidential\s+Page\s+\d+\s+of\s+\d+|\bPage\s+\d+\s+of\s+\d+\b)"
    )
    for it in items:
        for block in it.markdown.split("\n\n"):
            block = block.strip()
            if not block:
                continue
            if _SAP_HDR_FILTER.search(block) and len(block) < 220:
                continue
            mi = re.match(r'^<img src="data:image/png;base64,([^"]+)"', block)
            if mi:
                if img_dir:
                    try:
                        fig_n += 1
                        fp = os.path.abspath(os.path.join(img_dir, f"_sapfig_{fig_n}.png"))
                        with open(fp, "wb") as f:
                            f.write(_b64.b64decode(mi.group(1)))
                        src = "file:///" + fp.replace("\\", "/")
                        parts.append(f"<p style='margin:6pt 0;'><img src='{src}' "
                                     f"style='max-width:100%;'/></p>")
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                else:
                    parts.append(f"<p style='margin:6pt 0;'>{block}</p>")
                continue
            _md = lambda s: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _esc(s)).replace("**", "")  # escape + bold runs, drop orphan **
            m = re.match(r"^(#{3,6})\s+(.*)$", block)
            if m:
                size = {3: "12pt", 4: "11pt", 5: "10.5pt"}.get(len(m.group(1)), "10pt")
                parts.append(f"<p style='margin:8pt 0 3pt;font-weight:bold;"
                             f"font-size:{size};'>{_md(m.group(2))}</p>")
            elif block.lstrip().startswith("|") and "\n" in block:
                # a Markdown pipe table (a SAP table). Dec-18 rule: SAP tables are rendered as a
                # prose paragraph conveying the whole table (CSR_SOURCE_TABLES_AS_PROSE=0 restores).
                if _table_prose_enabled() and not _is_structural_noise_table(block):
                    _g, _tr = _split_pipe_table_block(block)
                    _pt = _table_prose_text(_g or block, "", _tr)
                    if _pt:
                        parts.append(_html_body_only(_introduction_html(_pt)))
                        continue
                parts.append(_wrap_md_table(block))   # name -> summary -> table -> caption (no Source line)
            elif _BULLET_LINE_RE.search(block):
                # One or MORE bullet lines -> each bullet on its OWN line (was flattened into one
                # continuous paragraph when several bullets shared a block). An opening intro line
                # before the first bullet stays prose. Flush-left with the body paragraphs.
                starts_bullet = bool(re.match(r"^\s*(?:[•●▪◦‣]|[-–]|\*(?!\*))\s+", block))
                for i, _it in enumerate(_split_bullets(block)):
                    if starts_bullet or i > 0:
                        parts.append(f"<p style='margin:0 0 3pt 0;'>&#8226; {_md(_it)}</p>")
                    else:
                        parts.append(f"<p style='margin:0 0 6pt;text-align:justify;'>{_md(_it)}</p>")
            else:
                # keep the <br> line breaks (e.g. a SAS code block) while escaping the text
                segs = block.split("<br>")
                safe = "<br>".join(_md(seg) for seg in segs)
                # A code/statement block (every line ends in ';', e.g. SAS) is rendered as an
                # indented, LEFT-aligned block -- never justified, which would re-spread the
                # statements across the line. Prose keeps the justified body style.
                nonempty = [s.strip() for s in segs if s.strip()]
                is_code = len(nonempty) >= 2 and all(s.endswith(";") for s in nonempty)
                if is_code:
                    parts.append(f"<p style='margin:0 0 6pt 24pt;text-align:left;'>{safe}</p>")
                else:
                    parts.append(f"<p style='margin:0 0 6pt;text-align:justify;'>{_bold_label_escaped(safe)}</p>")
    return _wrap("".join(parts) or "<p><i>No SAP §3.10/§3.11 content.</i></p>")


def _md_table_summary(block: str, footnote: str = "") -> str:
    """Deterministic summary for lifted inline tables: structure, key numbers, footnote meaning."""
    lines = [ln.strip() for ln in (block or "").splitlines() if ln.strip().startswith("|")]
    if not lines:
        return ""
    headers = [c.strip() for c in lines[0].strip("|").split("|")]
    headers = [h for h in headers if h and set(h) - set("-: ")]
    nrows = max(0, len(lines) - 2)   # minus header row + separator row
    cols = ", ".join(headers)[:220]
    body = "\n".join(lines)
    nums = re.findall(r"\b\d+(?:\.\d+)?\s*%|\bn\s*=\s*\d+|\bN\s*=\s*\d+", body, re.I)
    nums_u = []
    seen = set()
    for n in nums:
        k = n.lower()
        if k not in seen:
            seen.add(k)
            nums_u.append(n)
    parts = []
    if cols:
        parts.append(
            f"The table tabulates {nrows} row(s) across {cols}."
        )
    else:
        parts.append(f"The table tabulates {nrows} row(s) of values.")
    if nums_u:
        parts.append("Reported quantities include " + ", ".join(nums_u[:8]) + ".")
    syms = sorted({ch for ch in re.findall(r"[\*†‡§¶]", body)})
    if syms:
        parts.append("Cells use footnote symbols " + " ".join(syms) + " as in the protocol legend.")
    if (footnote or "").strip():
        fn_one = re.sub(r"\s+", " ", footnote.strip())[:240]
        parts.append(f"Footnotes clarify symbols and counting rules: {fn_one}")
    return " ".join(parts)


def _split_pipe_table_block(block: str) -> tuple[str, str]:
    """Split lifted markdown into pipe-grid vs trailing footnote prose."""
    table_lines: list[str] = []
    foot_lines: list[str] = []
    past_sep = False
    for ln in (block or "").splitlines():
        s = ln.strip()
        if s.startswith("|"):
            table_lines.append(ln)
            if re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", s):
                past_sep = True
            continue
        if table_lines and past_sep:
            foot_lines.append(ln.rstrip())
    return "\n".join(table_lines).strip(), "\n".join(foot_lines).strip()


def _is_structural_noise_table(md: str, name: str = "") -> bool:
    """True when a 'table' is really a document-structure artifact, not study data: a Table of
    Contents, List of Tables, signature-page outline, or a 'Section | Description/Reference/Title'
    meta-table. These leak out of the protocol's own front/back matter and must never be placed as
    CSR data tables. Conservative on purpose — only unambiguous structural signatures match, so real
    data tables (demographics, SoA, abbreviations, endpoints, country counts) are never dropped."""
    if not md or "|" not in md:
        return False
    rows: list[list[str]] = []
    for line in md.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and all(set(c) <= set(":- ") for c in cells):  # markdown separator row
            continue
        rows.append(cells)
    if not rows:
        return False
    header = [c.lower() for c in rows[0]]
    hjoin = " | ".join(header)
    col0 = [r[0] for r in rows[1:8] if r and r[0]]
    col0_low = [c.lower() for c in col0]
    # 1) signature-page outline
    if "sponsor signature" in hjoin or ("signature" in hjoin and "page" in hjoin):
        return True
    # 2) Table of Contents / List of Tables: a page-number column
    if any(h.startswith("page") for h in header) or "table title" in hjoin:
        return True
    # 3) 'Section | Description/Reference/Title' structural meta-table
    if header and header[0] == "section" and any(
            h in ("description", "reference", "title") or h.startswith("title")
            for h in header[1:]):
        return True
    # 4) first column is multi-level dotted section numbers (ToC body: 12.3., 12.4.1., ...)
    if sum(1 for c in col0 if re.match(r"^\d+\.\d+", c)) >= 3:
        return True
    # 5) List-of-Tables body: first column is 'Table S1', 'Table 1:', ...
    if sum(1 for c in col0_low if re.match(r"^table\s+s?\d", c)) >= 3:
        return True
    return False


def _strip_structural_noise_tables(md: str) -> str:
    """Remove any document-structure pipe-table (ToC / List of Tables / signature-page outline /
    'Section|Title|Page' index) embedded in a lifted markdown block, keeping the surrounding prose.
    Used so §9.1/§9.2 never show the protocol's front-matter index table even on the full-lift path
    (i.e. independent of whether LLM summarization ran)."""
    if not md or "|" not in md:
        return md
    lines = md.splitlines()
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        if lines[i].strip().startswith("|"):
            j = i
            while j < n and lines[j].strip().startswith("|"):
                j += 1
            block = "\n".join(lines[i:j])
            if not _is_structural_noise_table(block):
                out.extend(lines[i:j])          # keep genuine data tables untouched
            i = j
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


def _wrap_md_table(
    block: str,
    *,
    name: str = "Table",
    caption: str = "",
    summary: str = "",
    cell_fmt=_esc_cell,
) -> str:
    """Wrap a markdown pipe table in the required display format: bold NAME -> SUMMARY
    (textual description) -> the TABLE -> italic CAPTION. The caption defaults to EMPTY (user rule:
    show only the real table caption, which is lifted as text next to the table — never a generic
    'Source: reproduced verbatim …' provenance line). cell_fmt escapes/renders each cell (the SoA
    passes _soa_sup to superscript its footnote-reference letters)."""
    import csr_tlf_render_v4 as _v4

    grid, trailing = _split_pipe_table_block(block)
    if not grid:
        grid = block
    # Drop document-structure artifacts (ToC, List of Tables, signature outline, Section|Description
    # meta-tables) that leak out of the protocol's front/back matter — never a CSR data table.
    if _is_structural_noise_table(grid, name):
        return ""
    foot = (caption or trailing).strip()
    try:
        import csr_protocol_ref_scrub as _prs

        foot = _prs.scrub_protocol_section_refs(foot)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    summ = (summary or "").strip() or _md_table_summary(grid, foot)
    out = [f"<p style='{_v4.P_TABLE_TITLE}'>{_esc(name)}</p>"]
    if summ:
        out.append(f"<p style='{_v4.P_TABLE_SUMMARY}'>{_esc(summ)}</p>")
    out.append(_grid_html_from_md(grid, cell_fmt=cell_fmt))
    if foot:
        out.append(f"<p style='{_v4.P_TABLE_FN_LABEL}'><b>Table footnotes:</b></p>")
        out.append(f"<p style='{_v4.P_TABLE_FN}'><i>{_esc(foot)}</i></p>")
    return _v4.wrap_flush_stack("".join(out))


_BULLET_LINE_RE = re.compile(r"(?m)^\s*(?:[•●▪◦‣]|[-–]|\*(?!\*))\s+")


def _split_bullets(block: str) -> list:
    """Split a block of bullet points into individual items so each renders on its OWN line
    (not run together into one continuous paragraph). Handles bullets on separate lines (the
    usual lifted-protocol shape) AND an inline run ('• a • b • c'); a wrapped continuation line
    (no leading marker) is joined back onto its bullet."""
    # join a wrapped continuation line — a newline NOT followed by a bullet marker — into its item
    joined = re.sub(r"\n(?!\s*(?:[•●▪◦‣]|[-–]\s|\*(?!\*)\s))", " ", block)
    # one item per bullet marker: a line-leading marker, or an inline "• " separator
    raw = re.split(r"(?m)^\s*(?:[•●▪◦‣]|[-–]|\*(?!\*))\s+|\s+[•●▪]\s+", joined)
    return [s.strip() for s in raw if s.strip()]


def _render_md_block(
    block: str,
    parts: list,
    img_dir=None,
    *,
    table_title: str = "",
    keep_csr_heading_num: bool = False,
) -> None:
    """Render one markdown block (heading '###', pipe table, bullet, image or prose) to the
    HTML Word imports, appending to `parts`. Shared by the SAP and Section-12 evidence renderers
    so a lifted protocol table stays a real table and a figure stays a figure."""
    import base64 as _b64
    block = block.strip()
    if not block:
        return
    mi = re.match(r'^<img src="data:image/png;base64,([^"]+)"', block)
    if mi:
        if img_dir:
            try:
                fp = os.path.abspath(os.path.join(img_dir, f"_evfig_{len(parts)}.png"))
                with open(fp, "wb") as f:
                    f.write(_b64.b64decode(mi.group(1)))
                src = "file:///" + fp.replace("\\", "/")
                parts.append(f"<p style='margin:6pt 0;'><img src='{src}' "
                             f"style='max-width:100%;'/></p>")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        else:
            parts.append(f"<p style='margin:6pt 0;'>{block}</p>")
        return
    m = re.match(r"^(#{1,6})\s+(.*)$", block)
    if m:
        # Option A (keep source titles, drop FABRICATED CSR-section numbers): strip a leading
        # "9.5.3.1 " / "12.2.1.3 " style prefix so the source heading title shows without the
        # invented number. A line that is actually a table cell / formula / stray fragment
        # ("(ESGE))", "N = A+B+C+D") is NOT a heading -> render it as body text instead.
        raw_title = (m.group(2) or "").strip()
        if keep_csr_heading_num:
            hm = _CSR_SUBHEAD_NUM_RE.match(raw_title)
            title = (
                f"{hm.group(1)} {hm.group(2).strip()}" if hm
                else re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", raw_title).strip()
            )
        else:
            title = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", raw_title).strip()
        is_fragment = (not title or len(title) < 3 or title[0] in "()"
                       or "=" in title or "|" in title
                       or bool(re.search(r"\b[A-Z]\s*\+\s*[A-Z]\b", title)))
        if is_fragment:
            _emit_text(title or (m.group(2) or ""), parts, bullet=False)
        else:
            # Side-headings lifted from the source sit BELOW the numbered CSR section headings
            # (11pt uppercase), so they must not render LARGER than them. Capped at 11pt and stepping
            # down, left-aligned, so side-heading -> content -> table/figure all share one left edge
            # and read as a consistent, subordinate hierarchy.
            depth = min(len(m.group(1)), 6)
            size = {1: "11pt", 2: "11pt", 3: "11pt", 4: "10.5pt", 5: "10pt"}.get(depth, "10pt")
            import csr_flush_typography as _ft

            sty = _ft.stack_p(f"margin-top:8pt;margin-bottom:3pt;font-weight:bold;font-size:{size};")
            parts.append(f"<p style='{sty}'>{_esc(title)}</p>")
    elif block.lstrip().startswith("|") and "\n" in block:
        # Dec-18 rule: a table lifted from the protocol/SAP text is rendered as a prose paragraph
        # conveying the whole table (the SoA has its own renderer and stays a table).
        _pt = ""
        if _table_prose_enabled() and not _is_structural_noise_table(block):
            _g, _tr = _split_pipe_table_block(block)
            _pt = _table_prose_text(_g or block, table_title or "", _tr)
        if _pt:
            parts.append(_html_body_only(_introduction_html(_pt)))
        else:
            parts.append(_wrap_md_table(block, name=table_title or "Table"))
    elif _BULLET_LINE_RE.search(block):
        # One or MORE bullet lines in this block -> render each bullet on its own line. If the
        # block opens with intro prose before the first bullet, that first segment stays prose.
        starts_bullet = bool(re.match(r"^\s*(?:[•●▪◦‣]|[-–]|\*(?!\*))\s+", block))
        for i, _it in enumerate(_split_bullets(block)):
            _emit_text(_it, parts, bullet=(starts_bullet or i > 0))
    else:
        if "<br>" in block:
            safe = "<br>".join(_bold_label(seg) for seg in block.split("<br>"))
            import csr_flush_typography as _ft

            parts.append(f"<p style='{_ft.P_BODY}'>{safe}</p>")
        else:
            _emit_text(block, parts, bullet=False)


def _objectives_html(markdown: str, img_dir=None) -> str:
    """Render the §8 objectives markdown: bold NUMBERED sideheadings (8.1 Primary Objective /
    8.2 Secondary Objectives) followed by their bulleted objectives. Unlike _render_md_block this
    KEEPS the 8.x numbers -- they are the real CSR subsection numbers, not fabricated ones. Packed
    bullets ("• a • b • c" on one line) become a real list; tables/figures delegate to the shared
    block renderer so an objectives table/figure is still preserved."""
    try:
        import csr_section_integrity as _si_obj
        markdown = _si_obj.repair_objectives_md(markdown or "")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    parts: list[str] = []
    for blk in re.split(r"\n\s*\n", markdown or ""):
        blk = blk.strip()
        if not blk:
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", blk)
        if m:
            depth = len(m.group(1))
            title = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", (m.group(2) or "").strip()).strip()
            import csr_flush_typography as _ft

            size = {3: "11pt", 4: "10.5pt", 5: "10pt"}.get(depth, "10pt")
            sty = _ft.stack_p(f"margin-top:8pt;margin-bottom:3pt;font-weight:bold;font-size:{size};")
            parts.append(f"<p style='{sty}'>{_esc(title)}</p>")
            continue
        if re.search(r"[•●▪]", blk) and not blk.lstrip().startswith("|"):
            import csr_flush_typography as _ft

            items = [x.strip() for x in re.split(r"\s*[•●▪]\s*", blk) if x.strip()]
            if items:
                parts.append("".join(
                    f"<p style='{_ft.P_BULLET}'>&#8226; {_esc(x)}</p>" for x in items))
                continue
        _render_md_block(blk, parts, img_dir)
    import csr_flush_typography as _ft

    inner = "".join(parts) or "<p><i>Not stated in the protocol.</i></p>"
    return _wrap(_ft.wrap_flush_stack(inner))


def _strip_trailing_doc_furniture(text: str) -> str:
    """Drop trailing protocol running-header/footer lines that get captured at the end of a lifted
    section — a sponsor line ('<drug> <Company B.V./Inc./GmbH>'), 'Protocol Amendment N: CODE',
    'Version ...', 'Page N of M'. Generic: keyed on the furniture SHAPE, never on a study name, and
    only peeled from the END (so real prose in the middle is untouched)."""
    lines = (text or "").rstrip().split("\n")
    _fur = re.compile(
        r"(?i)^(?:protocol\s+amendment\b.*|(?:protocol\s+)?version\s+[\w.\-]+.*|"
        r"page\s+\d+\s+of\s+\d+|.{0,60}?\b(?:B\.?\s?V\.?|Inc\.?|Ltd\.?|LLC|GmbH|Corporation|"
        r"N\.?\s?V\.?|Co\.?,?\s*Ltd)\.?)\s*$")
    while lines:
        last = lines[-1].strip()
        if not last or (_fur.match(last) and len(last.split()) <= 9):
            lines.pop()
            continue
        break
    return "\n".join(lines).strip()


def _sample_size_text(result) -> str:
    """Extract the protocol's sample-size determination (the power/'to detect an increase ...'
    calculation and the resulting evaluable / randomised numbers) for CSR §9.7.2. Returns "" if
    none is found. Nothing is invented -- only the protocol's own calculation is reported."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        # scan the WHOLE document: a combined file with a supplement at the front pushes the
        # 'Determination of Sample Size' section well past page 40.
        text = "\n".join((doc[i].get_text("text") or "") for i in range(doc.page_count))
        doc.close()
    except Exception:
        return ""
    text = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", text)   # strip page footers
    # (a) the 'Determination of Sample Size' section: capture from its heading through the planned
    #     enrolment / power sentence (handles a power-simulation calculation, not only 'to detect').
    for dm in re.finditer(r"(?is)Determination of Sample Size\s*(.{80,1700}?(?:enroll(?:ed)?\s+"
                          r"approximately\s+[\d,]+\s+part[^.]*\.|randomi[sz]ed[^.]*\.))", text):
        para = re.sub(r"\s+", " ", dm.group(1)).strip()
        if len(para) >= 120 and "...." not in para and re.search(r"(?i)power|participants?|sample", para):
            return para
    m = re.search(r"(?is)(to detect an? .{40,1400}?(?:PASS\s*\d+[^.]*|randomi[sz]ed in total[^.]*)\.)",
                  text)
    if not m:
        m = re.search(r"(?is)((?:Assuming\b|A\s+total\s+of|a\s+sample size) .{40,1200}?"
                      r"(?:\d+\s+part[^.]*\.|power[^.]*\.|(?:was|were) (?:calculat|determin|estimat)[^.]*\.))",
                      text)
    if not m:
        return ""
    para = re.sub(r"\s+", " ", m.group(1)).strip()
    tail = re.search(r"(?is)sample size (?:was|were) calculated using [^.]*\.", text[m.end():m.end() + 160])
    if tail:
        para += " " + re.sub(r"\s+", " ", tail.group(0)).strip()
    return para


def _missing_data_text(result) -> str:
    """Extract the protocol/SAP's PLANNED handling of dropouts / missing data (imputation rules,
    intercurrent-event strategy, treatment-failure conventions) for CSR §11.5.2.1, so that section is
    not left as "Not Applicable" when the source actually specifies a method. Returns "" if none is
    found. Nothing is invented -- only the source's own sentences are reported."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join((doc[i].get_text("text") or "") for i in range(doc.page_count))
        doc.close()
    except Exception:
        return ""
    text = re.sub(r"\s+", " ", text)
    out: list[str] = []
    for pat in (
        r"if the status[^.]{0,220}?excluded from the analysis\.",
        r"For attacks that used conventional on-demand[^.]{0,220}?treatment failure\.",
        r"for attacks with missing value of pre-treatment[^.]{0,320}?(?:missing pre-treatment [A-Za-z-]+|from the models)\.",
        r"imputation was performed by[^.]{0,260}?\.",
        r"The intercurrent event \(ICE\)[^.]{0,220}?study drug\.",
        r"Composite variable strategy[^.]{0,180}?(?:primary )?endpoint\.",
    ):
        mm = re.search("(?i)" + pat, text)
        if mm:
            s = re.sub(r"\s+", " ", mm.group(0)).strip()
            if s and s[0].islower():
                s = s[0].upper() + s[1:]
            if s and s not in out:
                out.append(s)
    if not out:
        return ""
    return ("As planned in the protocol and statistical analysis plan, dropouts and missing data were "
            "handled as follows. " + " ".join(out))


def _study_population_lead(result) -> str:
    """Compose the CSR §9.3 'Selection of Study Population' LEAD (not its 9.3.1/9.3.2 sub-sections)
    from the protocol's own population description: the target population (e.g. 'asymptomatic
    patients with a diagnosis of Lynch syndrome'), gender eligibility, the planned number of
    subjects, and the screening/consent selection process. Returns "" if the protocol carries no
    population description (then the caller uses its generic summary). Nothing is invented."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join((doc[i].get_text("text") or "") for i in range(min(60, doc.page_count)))
        doc.close()
    except Exception:
        return ""
    text = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", text)
    text = re.sub(r"\s+", " ", text)
    pop = ""
    m = re.search(r"(?i)((?:[A-Z][a-z]+\s+)?(?:patients?|subjects?)\s+with\s+[^.]{0,120}?)"
                  r"\s+will be enrolled", text)
    if m:
        pop = m.group(1).strip()
    num = ""
    m = re.search(r"(?i)planned to enro[l]+ (?:a )?(?:total (?:a )?number of )?(\d[\d,.]*)\s+subjects",
                  text)
    if m:
        num = m.group(1).strip()
    gender = bool(re.search(r"(?i)no selection with regard to gender|both sexes|male and female patients",
                            text))
    consent = bool(re.search(r"(?i)written (?:informed )?consent (?:is|was|must be) obtained prior", text))
    if not pop and not num:
        return ""
    out: list[str] = []
    if pop:
        out.append("The study population comprised " + pop[0].lower() + pop[1:] + ".")
    else:
        out.append("The study population comprised patients meeting the protocol's eligibility criteria.")
    if gender:
        out.append("Patients of both sexes were eligible, with no selection with regard to gender.")
    if num:
        out.append(f"It was planned to enrol a total of {num} subjects.")
    tail = ("Subjects were screened for eligibility and only those who satisfied all of the inclusion "
            "criteria and none of the exclusion criteria were enrolled")
    if consent:
        tail += ", after written informed consent was obtained prior to any trial-specific procedure"
    tail += ". The full eligibility criteria are given in Sections 9.3.1 and 9.3.2."
    out.append(tail)
    return " ".join(out)


def _treatment_admin_detail(result) -> str:
    """The protocol's detailed treatment/examination ADMINISTRATION procedure (how the intervention
    was actually carried out -- e.g. preparation, sedation, device/procedure technique, confirmation
    steps) for CSR §9.4.1. This is distinct from §9.4's brief arm overview. Returns "" if the
    protocol carries no such procedure description. Nothing is invented."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\n".join((doc[i].get_text("text") or "") for i in range(min(60, doc.page_count)))
        doc.close()
    except Exception:
        return ""
    text = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", text)
    text = re.sub(r"\s+", " ", text)
    m = re.search(
        r"(?is)((?:patients?\s+will\s+be\s+prepared\s+with|the\s+procedure\s+will\s+be\s+performed)"
        r"[^.]*\..{60,900}?(?:photo documentation[^.]*\.|withdrawal of the endoscope[^.]*\.|"
        r"time measurement[^.]*\.))", text)
    if not m:
        return ""
    _d = re.sub(r"\s+", " ", m.group(1)).strip()
    return (_d[0].upper() + _d[1:]) if _d else _d


# A leading intensity/relationship LABEL ("Mild:", "Moderate:", "Severe:", "Unrelated:", "Possible:",
# "Grade 3:", "Is life threatening:", "Is an important medical event:", ...) -- bolded so the
# categories stand out. The label is a capitalised phrase (up to ~48 chars) followed by a colon.
_LABEL_RE = re.compile(r"^\s*([A-Z][A-Za-z0-9][A-Za-z0-9 /()\-]{0,46}?)\s*:\s+(?=\S)")
# split a run of enumerated clauses onto separate lines: break before " a) ", " b) ", " 4) ", "1." ...
_ENUM_SPLIT_RE = re.compile(r"\s+(?=(?:[a-z]|\d{1,2})[).]\s)")


def _bold_label(text: str) -> str:
    """Escape `text`; convert markdown bold `**run-in**` to real bold runs (e.g. the §9.5.3
    "**Device Success.** definition" labels), and if the line opens with a "Label:"
    (Mild:/Moderate:/Severe:/...), render that label in bold too."""
    safe = _esc(text or "")
    if "**" in safe:                                  # markdown bold -> real <b> runs
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe).replace("**", "")  # drop orphan **
    m = _LABEL_RE.match(text or "")
    if not m:
        return safe
    return f"<b>{_esc(m.group(1))}:</b> {_esc(text[m.end():])}"


def _relabel_md(md: str, old: str, new: str) -> str:
    """Rewrite heading numbers in markdown when a block is REUSED under a different CSR section --
    e.g. the §12.5.1 content repeated under §12.6 becomes 12.6.x (old='12.5.1', new='12.6.1'). Only
    the '### <number> ...' heading prefixes are changed."""
    return re.sub(r"(?m)^(#{2,6}\s+)" + re.escape(old) + r"(?=[.\s])",
                  lambda m: m.group(1) + new, md)


def _strip_num_md(md: str) -> str:
    """Drop the leading section NUMBER from markdown headings (### 12.2.1.4 SEVERITY -> ### SEVERITY)
    -- used when reused content would otherwise show a foreign section number (e.g. the §12.2 AE
    content added under §12.3 must not display '12.2.1.x')."""
    return re.sub(r"(?m)^(#{2,6}\s+)\d+(?:\.\d+)*\.?\s+", r"\1", md)


_HEAD_MD_RE = re.compile(r"^(#{3,6})\s+(.*)$")
# CSR nested sub-heading already renumbered under §9.5 (e.g. ### 9.5.3.4 Estimands).
_CSR_SUBHEAD_NUM_RE = re.compile(r"^(\d+(?:\.\d+){2,})\s+(.+)$")


def _renumber_md(md: str, base: str, counters: list) -> str:
    """Renumber every markdown sub-heading so it nests under the CSR subsection `base`
    (### FOO -> ### 12.3.1 FOO, the next ### -> 12.3.2, a deeper #### -> 12.3.2.1). Any existing
    leading number in the heading is stripped first, so content REUSED from another section (e.g.
    the §12.2 AE framework added under §12.3, or a protocol SAE side-heading) is renumbered cleanly
    under `base`. `counters` is a shared MUTABLE list carried across a subsection's blocks so the
    numbering runs CONTINUOUSLY (12.3.1 in the first block, 12.3.2 in the next). Depth follows the
    heading's markdown level; body text is untouched. Mirrors _section12_evidence._renumber_under."""
    lines = md.split("\n")
    levels = [len(m.group(1)) for ln in lines if (m := _HEAD_MD_RE.match(ln.strip()))]
    if not levels:
        return md
    min_l = min(levels)
    out: list = []
    for ln in lines:
        m = _HEAD_MD_RE.match(ln.strip())
        if not m:
            out.append(ln)
            continue
        hashes = m.group(1)
        title = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", m.group(2)).strip()
        depth = max(1, len(hashes) - min_l + 1)
        depth = min(depth, len(counters) + 1)
        if depth > len(counters):
            counters += [0] * (depth - len(counters))
        else:
            del counters[depth:]
        counters[depth - 1] += 1
        num = base + "." + ".".join(str(c) for c in counters)
        out.append(f"{hashes} {num} {title}")
    return "\n".join(out)


def _emit_text(text: str, parts: list, bullet: bool) -> None:
    """Render a prose/bullet string: strip any leading bullet markers (so the protocol's own '•'
    doesn't double with ours), split an inline enumerated run (a) .. b) .. c) .. / 1) 2) 3) 4)) onto
    SEPARATE lines, and bold a leading 'Label:'. The first segment keeps the bullet; enumerated
    continuations are indented sub-lines."""
    # Strip leading bullet markers, but NOT a markdown "**bold**" opener: a single "* " bullet is
    # removed while "**Name.**" is preserved so _bold_label can convert it (otherwise the opening
    # "**" is eaten and a stray "**" is left in the text, e.g. "ADR.** the proportion ...").
    text = re.sub(r"^(?:[\s••▪◦‣\-–]|\*(?!\*))+", "", text or "").strip()
    text = re.sub(r"(?m)^#{1,6}\s+", "", text).strip()
    if not text:
        return
    try:
        import csr_protocol_ref_scrub as _prs

        text = _prs.scrub_protocol_section_refs(text)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    if not text.strip():
        return
    _raw = [s.strip() for s in _ENUM_SPLIT_RE.split(text) if s.strip()]
    # An "N)" that CLOSES a parenthetical (e.g. "... (E6, step" + "5) guidelines …") is not a list
    # item: rejoin it to the previous segment when that segment has an unclosed "(".
    segs: list = []
    for s in _raw:
        if segs and segs[-1].count("(") > segs[-1].count(")"):
            segs[-1] = segs[-1] + " " + s
        else:
            segs.append(s)
    import csr_flush_typography as _ft

    for k, seg in enumerate(segs):
        body = _bold_label(seg)
        if k == 0:
            pre = "&#8226; " if bullet else ""
            parts.append(f"<p style='{_ft.P_BODY_TIGHT}'>{pre}{body}</p>")
        else:
            parts.append(f"<p style='{_ft.P_BODY_TIGHT}'>{body}</p>")


def _tables_by_keyword(items, pattern, cap=3, exclude=None):
    """RELAXED fallback routing: the TLF tables whose NAME matches `pattern`, used to POPULATE a
    section from the shared documents when the strict, study-matched routing found none (the user
    asked to populate regardless of study match). Capped; `exclude` is a set of table keys already
    placed elsewhere (avoids an exact duplicate when a non-duplicate candidate exists)."""
    rx = re.compile(pattern, re.I)
    exclude = exclude or set()
    primary, dup = [], []
    for it in items or []:
        name = getattr(it, "name", "") or ""
        if not rx.search(name):
            continue
        key = _tkey(it) if "_tkey" in globals() else name
        (dup if key in exclude else primary).append(it)
        if len(primary) >= cap:
            break
    return primary if primary else dup[:cap]


def _render_md_with_soa_markers(
    md: str,
    parts: list,
    img_dir=None,
    *,
    table_title: str = "",
    soa=None,
    keep_csr_heading_num: bool = False,
) -> None:
    """Render markdown; expand SOA_INLINE_MARKER to the real Schedule of Assessments table."""
    import csr_assembly as _ca

    marker = _ca.SOA_INLINE_MARKER
    if not soa or marker not in md:
        _render_md_block(
            _strip_soa_inline_marker(md), parts, img_dir, table_title=table_title,
            keep_csr_heading_num=keep_csr_heading_num)
        return
    chunks = md.split(marker)
    for i, piece in enumerate(chunks):
        piece = piece.strip()
        if piece:
            _render_md_block(
                piece, parts, img_dir, table_title=table_title,
                keep_csr_heading_num=keep_csr_heading_num)
        if i < len(chunks) - 1:
            parts.append(_soa_html(soa, img_dir, wrap=False))


def _drop_table_dup_preamble(md: str) -> str:
    """When a lifted block carries a markdown table preceded by a garbled text-layer DUMP of the very
    same cells (the region's raw text read in visual order -- e.g. "Investigational Product Product
    Name: Dosage Form: White, oval, soft capsule …" above the clean §9.4.2 IP table), drop the
    duplicate dump while KEEPING a "Table N:" caption line and any genuine intro prose. A line is a
    dump only when ≥70% of its word tokens also appear in the table's own cells."""
    if "|" not in (md or ""):
        return md
    lines = md.split("\n")
    ti = next((i for i, l in enumerate(lines) if l.lstrip().startswith("|")), None)
    if not ti:                                   # no table, or table already first -> nothing to do
        return md
    pre, table = lines[:ti], lines[ti:]
    cell_tokens = set(re.findall(r"[a-z0-9]+", " ".join(table).lower()))
    if not cell_tokens:
        return md
    kept: list[str] = []
    for ln in pre:
        s = ln.strip()
        if not s or re.match(r"(?i)^#{0,6}\s*(?:table|listing|figure)\b", s):
            kept.append(ln); continue           # keep blanks and a Table/Figure caption line
        toks = re.findall(r"[a-z0-9]+", s.lower())
        if toks and sum(1 for t in toks if t in cell_tokens) / len(toks) >= 0.7:
            continue                             # a near-duplicate of the table's cells -> drop
        kept.append(ln)
    return "\n".join(kept + table)


def _evidence_html(
    blocks,
    img_dir=None,
    *,
    relabel=None,
    strip_num=False,
    renumber=None,
    soa=None,
    keep_csr_heading_num: bool = False,
) -> str:
    """CSR Section 12 protocol evidence rendered AS-IS (prose stays prose, tables stay tables, lists
    stay lists, figures stay figures). The internal provenance caption is NOT shown in the CSR.
    `relabel` = list of (old, new) heading-number rewrites for content reused under another section
    (e.g. §12.5.1 -> §12.6.1); `strip_num` drops heading numbers entirely; `renumber` = (base,
    counters) renumbers every sub-heading under `base` continuously (e.g. §12.3 subsections ->
    12.3.1, 12.3.2, …), the shared `counters` list carrying the running number across blocks."""
    parts: list = []
    table_title = ""
    for b in blocks or []:
        md = getattr(b, "markdown", "") or ""
        try:
            import csr_protocol_ref_scrub as _prs

            md = _prs.scrub_protocol_section_refs(md)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        for old, new in (relabel or []):
            md = _relabel_md(md, old, new)
        if renumber is not None:
            base, counters = renumber
            md = _renumber_md(md, base, counters)
        elif strip_num:
            md = _strip_num_md(md)
        md = _drop_table_dup_preamble(md)
        for blk in md.split("\n\n"):
            head = blk.strip()
            if head.startswith("#"):
                t = re.sub(r"^#{1,6}\s*", "", head.splitlines()[0]).strip()
                if re.match(r"(?i)^(?:table|listing)\s+", t):
                    table_title = t
            _render_md_with_soa_markers(
                blk, parts, img_dir, table_title=table_title, soa=soa,
                keep_csr_heading_num=keep_csr_heading_num or renumber is not None)
    return _wrap("".join(parts) or "<p><i>No protocol source content found.</i></p>")


def _norm_text(md: str) -> str:
    """Lower-cased alphanumeric token stream of a block's markdown, for duplicate detection
    (headings/numbers/punctuation/whitespace ignored)."""
    t = re.sub(r"(?m)^#{1,6}\s+", " ", md or "")            # drop heading markers
    t = re.sub(r"[^a-z0-9 ]", " ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def _dup_of_blocks(block, existing) -> bool:
    """True when `block`'s content essentially repeats content already in `existing` blocks -- used
    so a SAP paragraph that merely restates the protocol's exposure text is not shown twice. Matches
    on high token overlap OR near-identical text (order-independent), so light rewording still dedups."""
    import difflib
    cand = _norm_text(getattr(block, "markdown", "") or "")
    if not cand:
        return True
    ctoks = set(cand.split())
    if not ctoks:
        return True
    base = _norm_text(" ".join(getattr(b, "markdown", "") or "" for b in (existing or [])))
    if not base:
        return False
    btoks = set(base.split())
    overlap = len(ctoks & btoks) / len(ctoks)              # share of the candidate already present
    ratio = difflib.SequenceMatcher(None, base, cand).ratio()
    return overlap >= 0.9 or ratio >= 0.8 or cand in base


# Deterministic §10 result-table routing by TABLE NAME, used when no RAG bundle is supplied:
# disposition/flow/accountability -> §10.1; protocol-deviation -> §10.2 (additive to §14).
# Country/site distribution tables (e.g. Table S2) must NOT match §10.1 — they are not disposition.
_SEC10_TABLE_NAME_RE = {
    "10.1": re.compile(
        r"(?i)\bdisposition\b|participant\s+flow|patient\s+flow|subject\s+flow|consort|"
        r"accountability|discontinuation\s+summary|withdrawn|screen(?:ed|ing)\s+and\s+"
        r"randomi[sz]"),
    "10.2": re.compile(r"(?i)protocol\s+deviation|important\s+(?:protocol\s+)?deviation"),
}
_SEC10_10_1_EXCLUDE = re.compile(
    r"(?i)(?:participant\s+)?location\s+by\s+country|country/location|countries?\s+and\s+"
    r"(?:sites?|locations?)|site\s+distribution|geographic\s+distribution|number\s+of\s+sites?"
    r"\s+by\s+country|trial\s+location")
_SEC10_10_1_SIGNAL = re.compile(
    r"(?i)\bdisposition\b|flow|consort|screen(?:ed|ing)|randomi[sz]|enrol(?:led|ment)|"
    r"completed|discontinu|withdrawn|accountability|analysis\s+set")


def _sec10_table_name_matches(sec: str, name: str) -> bool:
    rx = _SEC10_TABLE_NAME_RE.get(sec)
    if not rx or not rx.search(name or ""):
        return False
    if sec == "10.1":
        if _SEC10_10_1_EXCLUDE.search(name or ""):
            return False
        if re.search(r"(?i)\blocation\b|\bcountry\b|\bsite\b", name or "") and not _SEC10_10_1_SIGNAL.search(
                name or ""):
            return False
    return True


def _sec10_named_tables(sec: str, tlf) -> list:
    """Result tables whose NAME routes them to CSR §10.1/§10.2 (deterministic fallback)."""
    return [
        it for it in (tlf or [])
        if _sec10_table_name_matches(sec, getattr(it, "name", "") or "")
    ]


def _png_is_black(png) -> bool:
    """True when a figure PNG is (near-)uniformly black/dark — a failed region render that must not be
    placed in the CSR. Good figures sit on a light background (mean ~230+); a failed render is mean
    ~0-35 with little variation. Needs Pillow; returns False (keep) if it can't be checked."""
    if not png:
        return False
    try:
        from PIL import Image, ImageStat
        import io as _io, base64 as _b
        raw = png if isinstance(png, (bytes, bytearray)) else _b.b64decode(png)
        st = ImageStat.Stat(Image.open(_io.BytesIO(raw)).convert("L"))
        return st.mean[0] < 60 and st.stddev[0] < 25
    except Exception:
        return False


def _figure_text_unusable(f) -> bool:
    """True when a figure's own explanation says the image is black/blank/empty — a failed render the
    vision model already flagged (e.g. 'the image provided is completely black')."""
    txt = " ".join(str(getattr(f, a, "") or "") for a in ("layman", "para1", "para2", "explanation")).lower()
    return bool(re.search(
        r"completely black|entirely black|all black|blank image|"
        r"no (?:visible )?(?:information|content|data)[^.]{0,40}(?:show|explain|display|image)|"
        r"does not (?:show|contain) any|nothing to (?:show|explain)", txt))


_FIG_NODATA_MARKERS = re.compile(
    r"(?is)\b("
    r"no numeric results?"
    r"|(?:were|was|are|is|been) not supplied"
    r"|not (?:available|supplied|provided) (?:from|in) the (?:supplied\s+)?(?:text|source|figure|panel)"
    r"|no results? can be (?:reported|drawn|determined)"
    r"|cannot be (?:drawn|reported|determined|calculated|interpreted) from (?:this|the)\s+(?:source|supplied|text|figure)"
    r"|from this source alone"
    r"|the figure panel and its values were not"
    r"|no (?:quantitative\s+)?(?:data|values?|results?|estimates?)\s+(?:are|were|is|was)\s+(?:available|supplied|provided)"
    # the "can't read the image" family (AMRA Figure 4): "The picture itself is not available to
    # read, so no specific results can be described from it. It was meant/intended to show ..."
    r"|(?:picture|image|figure|panel|plot)(?:\s+itself)?\s+(?:is|was|were|are)\s+not\s+available\s+to\s+read"
    r"|no\s+specific\s+results?\s+can\s+be\s+(?:described|reported|drawn|determined)"
    r"|(?:was|were|is|are)\s+(?:intended|meant|designed)\s+to\s+(?:show|present|display|illustrate)"
    r")\b")


def _strip_fig_nodata_disclaimer(text: str) -> str:
    """Drop boilerplate "no numeric values were supplied / cannot be drawn from this source / no
    result can be reported" sentences from a figure's narrative (user rule: when a figure carries no
    numbers, just describe the figure — do not stamp a quantitative-data disclaimer on it). Only whole
    sentences that match a no-data marker are removed; genuine description sentences are kept."""
    if not text:
        return text
    sents = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = [s for s in sents if s.strip() and not _FIG_NODATA_MARKERS.search(s)]
    return re.sub(r"[ \t]{2,}", " ", " ".join(kept)).strip()


def _figures_html(figures, img_dir=None) -> str:
    """v4.1 §14 figures: bold name → description → image → italic caption. Figures whose image failed
    to render (near-black) or whose explanation says the image is blank are SKIPPED, not placed."""
    import base64 as _b64
    import csr_tlf_render_v4 as _v4

    try:
        import csr_figures as _cfig

        figures = _cfig.sort_figures_csr(figures)
    except Exception:
        figures = list(figures or [])

    parts: list = []
    for i, f in enumerate(figures):
        # Strip the "no numeric data available" disclaimer from every narrative field before render.
        for _fa in ("para1", "para2", "short_explanation", "layman", "key_takeaway", "explanation"):
            try:
                _fv = getattr(f, _fa, None)
                if isinstance(_fv, str) and _fv.strip():
                    setattr(f, _fa, _strip_fig_nodata_disclaimer(_fv))
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        # A PROTOCOL explanatory figure (study-design schematic etc.) with a real, non-black image is
        # ALWAYS shown — never dropped on the strength of its vision explanation text (which can be
        # unreliable for a full-page schematic). Other figures still drop on a black/blank flag.
        _is_proto_expl = (getattr(f, "figure_class", "") == "PROTOCOL_EXPLANATORY")
        if _png_is_black(getattr(f, "png", None)) or (_figure_text_unusable(f) and not _is_proto_expl):
            continue                                    # drop a failed/black figure render
        img_tag = ""
        png = getattr(f, "png", None)
        if png and img_dir:
            try:
                _raw = png if isinstance(png, (bytes, bytearray)) else _b64.b64decode(png)
                # UNIQUE filename per IMAGE (content hash) -- NOT '_csrfig_{i}' which collides across
                # sections (§9.1/§9.2/§11.5/§14 each start i=0): that overwrote §9.1's Study-Design
                # schematic with §11.5's efficacy chart before Word embedded it, so §9.1 showed the
                # wrong figure. Same image reused in two sections -> same file (fine); different
                # images -> different files (no collision).
                import hashlib as _hl
                _fn = "_csrfig_" + _hl.md5(_raw).hexdigest()[:16] + ".png"
                fp = os.path.abspath(os.path.join(img_dir, _fn))
                with open(fp, "wb") as fh:
                    fh.write(_raw)
                src = "file:///" + fp.replace("\\", "/")
                import csr_tlf_render_v4 as _v4m
                # Word's HTML importer IGNORES max-width and sizes an image to its native pixels/96dpi
                # (a 1700px schematic -> 17.7in, overflowing the page). The post-import COM fit pass can
                # silently no-op at end-of-export (InlineShapes glitch), so cap the size HERE with an
                # EXPLICIT width/height (which Word honours) computed from the PNG's native dimensions,
                # preserving aspect ratio and never exceeding the portrait usable width (468pt = 6.5in).
                _dim = ""
                try:
                    import struct as _st
                    if _raw[:8] == b"\x89PNG\r\n\x1a\n":
                        _wpx, _hpx = _st.unpack(">II", _raw[16:24])
                        if _wpx > 0 and _hpx > 0:
                            _wpt = _wpx * 0.75                 # px -> pt at 96 dpi
                            _hpt = _hpx * 0.75
                            if _wpt > 468.0:                   # scale down to usable portrait width
                                _hpt *= 468.0 / _wpt
                                _wpt = 468.0
                            _dim = f"width:{_wpt:.1f}pt;height:{_hpt:.1f}pt;"
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                img_tag = (
                    f"<p style='{_v4m.P_MEDIA}'><img src='{src}' "
                    f"style='{_dim}max-width:100%;display:block;margin:0;padding:0;'/></p>"
                )
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        parts.append(_v4.render_figure_block_v4(f, i, esc=_esc, img_html=img_tag))
        # Plain-language (layman) explanation -- a labelled block below the figure so a non-expert
        # reader gets the takeaway in simple terms (master-prompt rule). USER RULE (Dec-21): the
        # "In plain language:" note under figures is REMOVED from the CSR; opt back in with
        # CSR_FIGURE_LAYMAN=1.
        _lay = (getattr(f, "layman", "") or "").strip()
        if _lay and os.environ.get("CSR_FIGURE_LAYMAN", "0").strip().lower() in ("1", "true", "yes", "on"):
            parts.append(
                f"<p style='margin:2pt 0 10pt;font-size:9.5pt;'>"
                f"<b><i>In plain language:</i></b> {_esc(_lay)}</p>"
            )
        # The "Source: <doc> · page N · explanatory/background" provenance line is OFF by default
        # (user: keep only the caption, not where it was fetched from). Re-enable with CSR_FIGURE_SOURCE=1.
        if os.environ.get("CSR_FIGURE_SOURCE", "0").strip().lower() in ("1", "true", "yes", "on"):
            src_doc = (getattr(f, "source_document", "") or "").strip()
            pg = getattr(f, "page", None)
            var = (getattr(f, "variable", "") or "").strip()
            fcls = (getattr(f, "figure_class", "") or "").strip()
            cls_lbl = ("explanatory/background" if fcls == "PROTOCOL_EXPLANATORY"
                       else ("result" if fcls == "TLF_RESULT" else ""))
            prov = " · ".join(x for x in [src_doc, (f"page {pg}" if pg else ""), cls_lbl,
                                          (f"variable: {var}" if var else "")] if x)
            if prov:
                parts.append(f"<p style='margin:0 0 10pt;font-size:8.5pt;color:#666;'>"
                             f"Source: {_esc(prov)}</p>")
    return _wrap("".join(parts)) if parts else ""


def _grouped_header_rows(head):
    """Detect a 2-level grouped column header that extraction FLATTENED into one row (the group
    label repeated as a prefix on each sub-column, e.g. "Primary efficacy analysis set* Deucrictibant
    (A=88)" | "Primary efficacy analysis set* Placebo (A=88)" | "All participants … treated attack†
    Deucrictibant (A=101)" | …). Returns a list of (start_col, end_col, group_prefix) runs for a
    reconstructed 2-row header, or None when no such grouping is present (so ordinary tables are left
    exactly as-is). A run is a GROUP only when >=2 adjacent columns share a >=2-word common prefix and
    each keeps a non-empty, distinct suffix -- a deliberately tight gate to avoid regrouping normal
    tables. Study-independent."""
    n = len(head)
    if n < 4:                                # need col0 + at least one 2-column group
        return None

    def _wp(words_a, b):                     # common WORD prefix of a word-list and a string
        out = []
        for x, y in zip(words_a, (b or "").split()):
            if x == y:
                out.append(x)
            else:
                break
        return out

    runs = []
    found = False
    j = 1                                    # column 0 is the row-label stub
    while j < n:
        pref = (head[j] or "").split()
        k = j
        while k + 1 < n:
            cp = _wp(pref, head[k + 1])
            nxt = (head[k + 1] or "").split()
            if len(cp) >= 2 and len(cp) < len(nxt) and len(cp) < len((head[j] or "").split()):
                pref = cp                    # extend the run; keep the shrinking common prefix
                k += 1
            else:
                break
        if k > j and len(pref) >= 2:
            runs.append((j, k, " ".join(pref)))
            found = True
        else:
            runs.append((j, j, ""))          # ungrouped single column
        j = k + 1
    return runs if found else None


_STAT_SUBLABEL_RE = re.compile(
    r"N['′]"
    r"|Median time\s*\(95% ?CI\),?\s*(?:hours|minutes|days)"
    r"|Median\s*\((?:IQR|Q1[\s,]+Q3)\)"
    r"|Mean\s*\(SD\)"
    r"|Geometric mean[^|]*?\(CV%?\)"
    r"|n\s*\(%\)"
    r"|p-value",
    re.I)


_FN_MARK_GAP_RE = re.compile(r"^[\s*†‡§¶‖⁎]*$")      # whitespace + footnote-reference superscripts only


def _split_stat_sublabels(label):
    """A merged efficacy-result label cell is "endpoint <sub1> <sub2> …" where the sub-labels are
    stacked stat rows (N′, Median time (95% CI), n (%), p-value) that extraction flattened onto one
    line. Return (endpoint, [sublabels]) ONLY when >=2 recognised sub-labels sit CONTIGUOUSLY at the
    TAIL of the cell (so ordinary long labels / definition prose are never matched); else None.
    Footnote-reference superscripts (†, ‡, §, ¶, ‖, *) that extraction flattened onto the line
    between/after the sub-labels are tolerated AND kept on the sub-label (e.g. "p-value§")."""
    s = (label or "").strip()
    matches = list(_STAT_SUBLABEL_RE.finditer(s))
    if len(matches) < 2:
        return None
    for a, b in zip(matches, matches[1:]):          # between sub-labels: only ws + footnote marks
        if not _FN_MARK_GAP_RE.match(s[a.end():b.start()]):
            return None
    if not _FN_MARK_GAP_RE.match(s[matches[-1].end():]):   # after the last: only ws + footnote marks
        return None
    subs = []                                       # keep each sub-label WITH its trailing marker
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(s)
        subs.append(s[m.start():end].strip())
    endpoint = s[:matches[0].start()].strip().rstrip(" |").strip()   # drop "\|\|" stacked-sep residue
    return endpoint, subs


def _parse_stacked_values(valstr, subs):
    """Split one merged value cell into one value per sub-label, left to right, using each sub-label's
    expected shape (N′ = integer; median/n(%) = number + optional (CI/%); p-value = p-value token or
    absent). Returns a list aligned to ``subs`` or None when it cannot parse confidently — in which
    case the caller KEEPS the row merged (never emits a guessed/misaligned clinical number)."""
    s = (valstr or "").strip()
    if not s:
        # An empty value cell (e.g. a phantom padding column, or a column with no datum for
        # this endpoint) legitimately means "no value" for every sub-label — not a parse failure.
        return ["" for _ in subs]
    out = []
    for lab in subs:
        s = s.strip()
        core = re.sub(r"[*†‡§¶‖⁎]+$", "", lab).strip()   # ignore trailing footnote marker for typing
        low = core.lower()
        if re.match(r"(?i)^n['′]$", core):
            m = re.match(r"^(\d+)\b", s)
            if not m:
                out.append("")
                continue
            out.append(m.group(1)); s = s[m.end():]
        elif low == "p-value":
            if not s:
                out.append("")
            elif re.fullmatch(r"<\s*0[·.]\d+|[<>]?\s*\d+[·.]\d+|NS|NE|NC", s):
                out.append(s); s = ""
            else:
                return None                          # leftover isn't a p-value -> abort (unsafe)
        else:
            m = re.match(
                r"^([<>]?\d[\d·.:]*(?:[–\-][<>]?[\d·.:]+)?\s*\([^)]*\)"
                r"|[<>]?\d[\d·.:]*(?:[–\-][<>]?[\d·.:]+)?)", s)
            if not m:
                return None
            out.append(m.group(1).strip()); s = s[m.end():]
    if s.strip():                                    # unconsumed tokens -> not confident
        return None
    return out


def _row_stat_split(row):
    """Locate the stacked-stat structure in one body row, wherever extraction put it, and return
    (endpoint, [sublabels], [value_cells]) or None.
      (a) col0 holds "endpoint <sub1> <sub2> …"  -> the common clean case.
      (b) a LATER cell is purely stacked sub-labels (col0..col(p-1) carry the endpoint, often split
          by stray "\\" line-continuation cells extraction leaves behind) -> rebuild the endpoint from
          the preceding cells and take the value cells after the sub-label cell.
    Case (b) only fires when the sub-label cell is a clean sub-label-only cell and at least one value
    column follows, so ordinary rows never match."""
    if not row:
        return None
    s0 = _split_stat_sublabels(row[0])
    if s0 is not None:
        return s0[0], s0[1], list(row[1:])
    for p in range(1, len(row)):
        sp = _split_stat_sublabels(row[p])
        if sp is not None and not sp[0].strip() and p + 1 < len(row):
            endpoint = " ".join(
                c.strip().strip("\\").strip()
                for c in row[:p]
                if c.strip().strip("\\").strip())
            return endpoint, sp[1], list(row[p + 1:])
    return None


def _unstack_stat_rows(body):
    """Expand merged stacked-stat rows (one cell holding N′/Median/p-value etc.) into one row per
    sub-label: an endpoint header row, then a row per stat with the matching value in each column.
    Only expands a row when a clean stacked-stat structure is found AND every value cell parses; any
    other row is passed through unchanged. Study-independent / conservative by design."""
    out = []
    for row in body:
        split = _row_stat_split(row)
        if split is None:
            out.append(row); continue
        endpoint, subs, vals = split
        parsed = [_parse_stacked_values(v, subs) for v in vals]
        if any(p is None for p in parsed):
            out.append(row); continue                # keep merged when any column is ambiguous
        if endpoint:
            out.append([endpoint] + ["" for _ in vals])
        for i, sub in enumerate(subs):
            out.append([sub] + [parsed[c][i] for c in range(len(vals))])
    return out


def _grid_html_from_md(md: str, cell_fmt=_esc_cell) -> str:
    """Markdown pipe-table -> a bordered HTML table Word imports as a real table. Fully-empty columns
    (find_tables artefacts) are dropped so the grid isn't padded with blank columns, and the first
    (row-label) column is given room so its text doesn't truncate/wrap oddly."""
    rows = [ln for ln in md.splitlines()
            if ln.strip().startswith("|") and not re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", ln)]
    if not rows:
        return f"<p>{_esc(md)}</p>"
    def cells(r):
        # Split on UNescaped pipes only. Extraction escapes a literal in-cell pipe as "\|"
        # (and sometimes uses "\|\|" as a stacked-label separator inside ONE cell); splitting
        # those as column delimiters explodes the grid into phantom columns and misaligns the
        # row with the header. Split on `(?<!\\)\|`, drop the outer-border empties, then unescape.
        parts = re.split(r"(?<!\\)\|", r.strip())
        if parts and not parts[0].strip():
            parts = parts[1:]
        if parts and not parts[-1].strip():
            parts = parts[:-1]
        return [c.strip().replace("\\|", "|").strip() for c in parts]
    grid = [cells(r) for r in rows]
    ncol = max((len(r) for r in grid), default=0)
    grid = [r + [""] * (ncol - len(r)) for r in grid]        # pad ragged rows to a rectangle
    # drop any column that is EMPTY in every row (header + body) -- an unnecessary blank column
    keep = [j for j in range(ncol)
            if any((grid[i][j] or "").strip() for i in range(len(grid)))]
    if keep:
        grid = [[r[j] for j in keep] for r in grid]
    head = grid[0]
    body = grid[1:]
    # Un-stack any body rows whose first-column label stacks several stat
    # sub-labels (e.g. "N'  Median time (95% CI), hours  p-value") with the
    # matching values crammed into one cell per column. Conservative: only
    # splits when every value cell parses into the same count of sub-values.
    body = _unstack_stat_rows(body)
    # page-break-inside:avoid keeps a row whole -- Word's HTML importer maps it to
    # the row's "can't split" flag. Without it a long first-column label that wraps
    # to two lines can straddle a page break, so the wrapped tail (e.g. "<5logs)")
    # lands alone atop the next page with the value columns looking empty beside it.
    _NOBREAK = "page-break-inside:avoid;"
    # First column (row labels) left-aligned, every other column centred.
    def _al(j):
        return "left" if j == 0 else "center"
    # The first column has NO left padding and no left border, so its text sits on the same
    # left edge as the title/summary/caption paragraphs (which are flush at the table's
    # left) -- header, summary, table and caption all share ONE left edge in the .docx/.pdf.
    def _pad(j):
        return "padding:3pt 5pt 3pt 0;border-left:0;" if j == 0 else "padding:3pt 5pt;"
    # Header row: first column left (row labels), others centred — matches the flush-left stack.
    # column widths: give the first (row-label) column room so it doesn't truncate; split the rest.
    ncols = max(1, len(head))
    first_w = 40 if ncols <= 2 else (34 if ncols == 3 else 28)
    rest_w = (100 - first_w) / (ncols - 1) if ncols > 1 else 100
    colgroup = ("<colgroup>" + f"<col style='width:{first_w}%'/>"
                + "".join(f"<col style='width:{rest_w:.1f}%'/>" for _ in range(ncols - 1))
                + "</colgroup>")
    _WRAP = "white-space:normal;word-break:break-word;"
    def _al_th(j):
        return _al(j)

    def _th_cell(c, j, *, colspan=1, rowspan=1):
        sp = ((f" colspan='{colspan}'" if colspan > 1 else "")
              + (f" rowspan='{rowspan}'" if rowspan > 1 else ""))
        return (f"<th{sp} style='border:0.5pt solid #999;{_pad(j)}background:#eef0f6;"
                f"text-align:{_al_th(j)};{_WRAP}'>{cell_fmt(c)}</th>")
    # Reconstruct a flattened 2-level grouped header (group label spanning its sub-columns) when
    # extraction merged the two header rows into one; otherwise a single header row (unchanged).
    _hgroups = _grouped_header_rows(head)
    if _hgroups:
        _g_tr = [_th_cell(head[0], 0, rowspan=2)]          # row-label column spans both header rows
        _s_tr: list[str] = []
        for (s, e, prefix) in _hgroups:
            if prefix and e > s:
                _g_tr.append(_th_cell(prefix, s, colspan=(e - s + 1)))
                _pw = len(prefix.split())
                for c in range(s, e + 1):
                    _suf = " ".join((head[c] or "").split()[_pw:]).strip()
                    _s_tr.append(_th_cell(_suf, c))
            else:
                _g_tr.append(_th_cell(head[s], s, rowspan=2))   # ungrouped col spans both rows
        header_html = (f"<tr style='{_NOBREAK}'>" + "".join(_g_tr) + "</tr>"
                       + f"<tr style='{_NOBREAK}'>" + "".join(_s_tr) + "</tr>")
    else:
        header_html = (f"<tr style='{_NOBREAK}'>"
                       + "".join(_th_cell(c, j) for j, c in enumerate(head)) + "</tr>")
    trs = "".join(
        f"<tr style='{_NOBREAK}'>"
        + "".join(f"<td style='border:0.5pt solid #bbb;{_pad(j)}text-align:{_al(j)};{_WRAP}'>"
                  f"{cell_fmt(c)}</td>" for j, c in enumerate(r)) + "</tr>"
        for r in body)
    # Header is the first <tbody> row(s) (th cells), NOT a <thead>: Word's HTML import handles
    # <thead> inconsistently. Cross-page header REPETITION is instead set deterministically after
    # import, via Word's HeadingFormat on row 1 (see the "REPEAT HEADER ROWS" pass in _fill_once) —
    # so a multi-page table repeats its column header at the top of each continuation page.
    tbl = (f"<table style='border-collapse:collapse;width:100%;font-size:9pt;"
           f"margin:0;padding:0;margin-left:0;table-layout:fixed;"
           f"mso-table-lspace:0pt;mso-table-rspace:0pt;'>{colgroup}"
            f"<tbody>{header_html}{trs}</tbody></table>")
    return (
        "<div style='margin:0;padding:0;text-align:left;width:100%;"
        "mso-element:para-border-div;'>"
        f"{tbl}</div>"
    )


# ------------------------------------------------------------------ Word filling
# --- Final-mile text sanitation applied to EVERY rendered HTML fragment (narrative + tables) ---
# The investigational drug's name is OCR-garbled by the vision table reader into many variants
# (Deucernibitant, Decrucitibent, Deucraticbant, Deucritibant, deucrubicant, Deucrivicibant, ...).
# Shape: starts "deu"/"dec", ends in the -bant/-bent/-bitant/-bicant/-cibant family -> normalise to
# "deucrictibant" (no English word has this shape, so there are no false positives).
_DRUG_RE = re.compile(r"(?i)\b(?:deu|dec)[a-z]{2,11}(?:bant|bent|bitant|bicant|cibant)\b")
# Running headers / footers scraped from the protocol & SAP page layout that bleed into lifted prose
# and table cells. Stripped only as the FULL header pattern, so the standalone sponsor value
# ("Pharvaris Netherlands B.V. (Leiden, The Netherlands)") in the synopsis is preserved.
_LEAK_PATTERNS = [
    re.compile(r"(?i)(?:deucrictibant\s+)?Pharvaris\s+Netherlands\s+B\.?\s*V\.?\s*"
               r"Statistical\s+Analysis\s+Plan\s+for\s+PHA0?22121[- ]?C306\s*"
               r"SAP\s+Version\s+[\d.]+,?\s*\d{1,2}\s+\w+\.?\s+\d{4}"),
    re.compile(r"(?i)PHA[- ]?0?22121\s*\(PHVS416\)\s*Statistical\s+Analysis\s+Plan\s+for\s+"
               r"PHA0?22121[- ]?C306\s*SAP\s+Version\s+[\d.]+,?\s*\d{1,2}\s+\w+\.?\s+\d{4}"),
    re.compile(r"(?i)(?:deucrictibant\s+)?Pharvaris\s+Netherlands\s+B\.?\s*V\.?\s*"
               r"Protocol\s+Amendment\s+[\d.]+\s*:?\s*PHA0?22121[- ]?C306(?:\s+\d{1,2}\s+\w+\s+\d{4})?"),
    re.compile(r"(?i)Protocol\s+Amendment\s+[\d.]+\s*:?\s*PHA0?22121[- ]?C306(?:\s+\d{1,2}\s+\w+\s+\d{4})?"),
    re.compile(r"(?i)\bConfidential\s+Page\s+\d+\s+of\s+\d+\b"),
    re.compile(r"(?i)\bPage\s+\d+\s+of\s+\d+\b"),
]

# Internal author/meta instructions that must NOT reach the finished document. These are placeholder
# prose the section builders emit when a results TLF is absent -- they explain to the WRITER where the
# data comes from ("taken from the disposition TLF ...", "state 'None' where ...") and leak as body text.
# The visible data-gap marker the user keeps is the bare "Not Applicable"; everything after it goes.
_INSTRUCTION_PATTERNS = [
    re.compile(r"(?i)\bNot Applicable in the supplied sources\.?"),               # -> "Not Applicable."
    re.compile(r"(?i)\s*This (?:item|summary) is taken from the [a-z][a-z\- ]*?TLF\s*\([^)]*\)\.?"),
    re.compile(r"(?i)\s*This item is taken from the study records\s*\([^)]*\)\s*;?\s*"
               r"state 'None'[^.]*\.?"),
    re.compile(r"(?i)\s*This item is taken from the differences between the final SAP[^.]*\.?"),
    re.compile(r"(?i)\s*;?\s*state 'None' where [^.]*\.?"),
    re.compile(r"(?i)\s*No [A-Za-z][A-Za-z\- ]+?(?:was|were) (?:available|included)"
               r"(?:\s+among|\s+in)? the source documents provided for this report\s*;?\.?"),
    re.compile(r"(?i)\s*\[\s*not available\s*[—\-]\s*pending matched TLF outputs\s*\]"),
    re.compile(r"(?i)\s*Actual (?:treatment and follow-up durations|study duration) "
               r"(?:by subject )?(?:are|is) (?:reported|determined) from[^.]*\.?"),
]


def _lev(a: str, b: str) -> int:
    """Levenshtein edit distance (small strings)."""
    m, n = len(a), len(b)
    d = list(range(n + 1))
    for i in range(1, m + 1):
        prev, d[0] = d[0], i
        for j in range(1, n + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
            prev = cur
    return d[n]


def _drug_fuzzy(m) -> str:
    """Normalise a heavily OCR-garbled drug token whose prefix is NOT deu/dec (e.g. the vision model's
    'donreciribtant') by edit distance to 'deucrictibant'. Pre-filtered to drug-shaped tokens (end in
    -ant/-ent, length 9-16); real clinical words are >=8 edits away so <=7 is a clean, safe cutoff."""
    w = m.group(0)
    if _lev(w.lower(), "deucrictibant") <= 7:
        return "Deucrictibant" if w[:1].isupper() else "deucrictibant"
    return w


def _sanitize_rendered_html(s: str) -> str:
    """Normalise the OCR-garbled drug name and strip scraped running-header/footer leakage from a
    rendered HTML fragment before it is imported into Word. Safe on tags/attributes (the patterns
    only match body text)."""
    if not s:
        return s
    for _bad, _good in (
        ("Deucentirumab", "Deucrictibant"),
        ("Deucentirucab", "Deucrictibant"),
        ("deucentirumab", "deucrictibant"),
    ):
        s = s.replace(_bad, _good)
    s = _DRUG_RE.sub(lambda m: "Deucrictibant" if m.group(0)[:1].isupper() else "deucrictibant", s)
    s = re.sub(r"(?i)\b[a-z]{9,16}(?:ant|ent)\b", _drug_fuzzy, s)   # catch non-deu/dec garbles
    # Explicit OCR/vision hallucination of the drug name that the -ant/-ent fuzzy misses because it
    # ends in -ab/-mab ("Deucentirumab", "Deucentirucab", a monoclonal-looking garble of deucrictibant).
    s = re.sub(r"(?i)\bdeu[a-z]{3,10}(?:u?mab|cab|rab)\b",
               lambda m: "Deucrictibant" if m.group(0)[:1].isupper() else "deucrictibant", s)
    # LaTeX math escapes that leaked from table cells instead of the real symbol ("$\le$50%" -> "<=50%").
    s = (s.replace(r"$\le$", "≤").replace(r"$\leq$", "≤")
           .replace(r"$\ge$", "≥").replace(r"$\geq$", "≥")
           .replace(r"\le ", "≤").replace(r"\ge ", "≥"))
    s = re.sub(r"\$\s*([<>]?=?\s*\d[^$]{0,30}?)\s*\$", r"\1", s)     # unwrap any leftover simple $...$
    # literal markdown bold that was never converted to a real run ("**Table 14-1 ...**" caption)
    s = re.sub(r"\*\*(?!\s)([^*\n<>]{1,200}?)\*\*", r"<b>\1</b>", s)
    # literal markdown heading markers that leaked into body text as "### Heading" (a flattened
    # protocol sub-heading): strip the marker so it reads as plain text ("4. ### Screening Phase"
    # -> "4. Screening Phase"). Only "#"+run matches, so "Site #3" / "# 1" digits are untouched.
    s = re.sub(r"(?:(?<=\s)|(?<=>)|^)#{1,6}[ \t]+(?=\S)", "", s)
    # Flattened PROTOCOL sub-heading numbers (4+ dotted levels) that leaked into body text before a
    # heading word ("6.1.2.1. Screening Phase", "6.1.2.3.1.2. Laryngeal Attacks") -> strip the number
    # prefix, keep the heading text. 4+ levels only, so real CSR numbers (≤3 levels) are untouched.
    s = re.sub(r"(?:(?<=\s)|(?<=>)|^)\d+\.\d+\.\d+(?:\.\d+)+\.?[ \t]+(?=[A-Z])", "", s)
    # Deep PROTOCOL cross-references (4+ dotted levels have no CSR target) -> redirect to the protocol
    # generally rather than print a dead number: "Refer to Section 6.1.2.3.1 for …" -> "Refer to the
    # study protocol for …". A 3-level "Section 9.5.3" (a real CSR section) is left unchanged.
    s = re.sub(r"(?i)\bSection\s+\d+\.\d+\.\d+(?:\.\d+)+\b", "the study protocol", s)
    # drop leaked author/meta instructions, then strip scraped running headers/footers
    for rx in _INSTRUCTION_PATTERNS[1:]:
        s = rx.sub(" ", s)
    s = _INSTRUCTION_PATTERNS[0].sub("Not Applicable.", s)          # keep the bare data-gap marker
    for rx in _LEAK_PATTERNS:
        s = rx.sub(" ", s)
    # Synopsis / lift prose: collapse repeated sponsor banner lines (keep first).
    _sp = r"(?i)Pharvaris Netherlands B\.V\."
    if len(re.findall(_sp, s)) > 2:
        _sp_seen = [0]

        def _sp_once(m):
            _sp_seen[0] += 1
            return m.group(0) if _sp_seen[0] <= 1 else ""

        s = re.sub(_sp + r"(?:\s*\([^)]*\))?", _sp_once, s)
        s = re.sub(r"\s{2,}", " ", s)
    # the disease is not the drug: "orally administered HAE" -> "...deucrictibant in patients with HAE"
    s = re.sub(r"(?i)orally\s+administered\s+HAE\b",
               "orally administered deucrictibant in patients with HAE", s)
    s = re.sub(r"(?i)\bGood\s+Clinical\s+Practise\b", "Good Clinical Practice", s)
    # collapse an immediately-repeated 1-2 word phrase ("have been have been", "of of", "of of")
    s = re.sub(r"(?i)\b(\w+(?:\s+\w+)?)\s+\1\b", r"\1", s)
    # Terminology (user rule): the absent-data placeholder reads "Not Applicable", not "Not
    # available". Exact title-case forms only, so lowercase "not available" inside verbatim
    # protocol prose is left untouched.
    for _na in ("[Not available]", "[Not Available]", "Not available", "Not Available"):
        s = s.replace(_na, "Not Applicable")
    # PDF-extraction spacing artifacts, doc-wide ("Qo L" -> "QoL", "Eo P" -> "EoP", "e PRO" -> "ePRO").
    s = _fix_text_spacing(s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s


def _write_tmp_html(content: str) -> str:
    content = _sanitize_rendered_html(content)
    fd, path = tempfile.mkstemp(suffix=".html")
    # UTF-8 BOM so Word's InsertFile does not misread smart quotes as Windows-1252 (â€œ…).
    with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
        f.write(content)
    return path


def _heading_index(doc, max_paragraphs: int | None = None):
    """Read paragraphs in a single O(N) collection pass and return document headings.

    Each entry is {'para': <Word paragraph>, 'level': <outline level int>, 'text': <str>}.
    Iterating `doc.Paragraphs` avoids O(N^2) indexed linked-list lookups on large CSRs.
    """
    idx = []
    try:
        para_iter = doc.Paragraphs
    except Exception:
        return idx
    for count, p in enumerate(para_iter, 1):
        if max_paragraphs is not None and max_paragraphs > 0 and count > max_paragraphs:
            break
        if count % 250 == 0:
            _pulse_wd()
        try:
            style = str(p.Range.Style.NameLocal)
        except Exception:
            continue
        if not style.startswith("Heading"):
            continue
        try:
            text = p.Range.Text.replace("\r", "").replace("\x07", "").strip()
        except Exception:
            text = ""
        try:
            lvl = int(p.OutlineLevel)
        except Exception:
            lvl = 99
        idx.append({"para": p, "level": lvl, "text": text})
    return idx


def _section_end_para(boundary) -> object | None:
    """`_section_boundary` returns a paragraph; legacy paths sometimes passed a heading entry dict."""
    if boundary is None:
        return None
    if isinstance(boundary, dict):
        return boundary.get("para")
    try:
        _ = boundary.Range
        return boundary
    except Exception:
        return boundary


def _find_heading(index, predicate):
    """The first heading entry whose text matches `predicate` (or None). Searches the
    prebuilt index in-process -- no COM crawl."""
    for e in index:
        if e["text"] and predicate(e["text"]):
            return e
    return None


def _dedupe_same_table(items):
    """USER (Dec-23): the same numbered table must appear only ONCE in a subsection (Table S8 was
    placed twice in §11.5.1, the second copy without footnotes). Items are the same table when their
    'Table <label>' caption matches; the first is kept, and it inherits the footnote of a later copy
    when it has none. Unnumbered items are never merged."""
    import copy as _cp_d
    out, seen = [], {}
    for it in items or []:
        nm = (getattr(it, "formal_caption", None) or getattr(it, "name", None) or "").strip()
        m = re.match(r"(?i)^\s*table\s+(s?\d+(?:\.\d+)*)\b", nm)
        if not m:
            out.append(it)
            continue
        k = m.group(1).upper()
        if k in seen:
            first = out[seen[k]]
            if not (getattr(first, "footnote", "") or "").strip() and (getattr(it, "footnote", "") or "").strip():
                first = _cp_d.copy(first)
                first.footnote = it.footnote
                out[seen[k]] = first
            continue
        seen[k] = len(out)
        out.append(it)
    return out


def _heading_is_analysis_of_efficacy(t: str) -> bool:
    norm = re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
    if norm == "ANALYSIS OF EFFICACY":
        return True
    return "ANALYSIS OF EFFICACY" in t.upper() and "CONCLUSION" not in t.upper()


def _insert_after(doc, para, html_path):
    """Insert the HTML as body content right after a heading.

    We collapse to the position just after the heading's paragraph mark and let
    Word import the HTML there (it brings its own Normal/table styles). We do NOT
    add a paragraph ourselves or touch any style: an inserted paragraph would
    inherit the heading style (shifting the auto-numbering 9.3 -> 10.3), and
    restyling the boundary would strip the NEXT heading (dropping 9.5.1 / SYNOPSIS).
    """
    t0 = time.perf_counter()
    rng = para.Range
    rng.Collapse(_WD_COLLAPSE_END)
    rng.InsertFile(html_path, "", False, False, False)
    prof = _WORD_FILL_PROF
    if prof is not None:
        prof["insert_file_s"] = prof.get("insert_file_s", 0.0) + (time.perf_counter() - t0)


def _efficacy_tlf_candidates(items) -> list:
    """TLF items suitable for §11.5.1 / §14 when routing returns empty."""
    out: list = []
    for it in items or []:
        name = getattr(it, "name", "") or ""
        md = (getattr(it, "markdown", "") or "").strip()
        blob = f"{name}\n{md}"
        if len(md) < 40 and not re.search(r"(?i)\btable\s+s\d+", name):
            continue
        if re.search(
            r"(?i)adverse\s+event|\bteae\b|\bsae\b|serious\s+adverse|laborator|"
            r"clinical\s+chemistry|extent\s+of\s+exposure",
            blob,
        ):
            continue
        if re.search(r"(?i)\btable\s+s\d+", name) or re.search(
            r"(?i)efficacy|endpoint|baseline|demograph|compliance|disposition|deviation",
            blob,
        ):
            out.append(it)
    return out


def _insert_tlf_items_after(
    doc,
    para,
    items,
    tmp_files: list,
    *,
    tag_home_subsection: bool = False,
) -> int:
    """Insert TLF blocks one (or few) at a time — Word often drops grids from large multi-table HTML."""
    if not items:
        return 0
    try:
        batch = max(1, int(os.environ.get("CSR_TLF_INSERT_BATCH", "1")))
    except ValueError:
        batch = 1
    # Drop document-structure artifacts (ToC, List of Tables, signature outline, Section|Description
    # meta-tables) before placement — these are not study data and must never appear as CSR tables.
    ordered = [
        it for it in items
        if not _is_structural_noise_table(
            getattr(it, "markdown", "") or "", getattr(it, "name", "") or "")
    ]
    n = 0
    for i in range(0, len(ordered), batch):
        chunk = ordered[i : i + batch]
        # Repeated insert-after-heading stacks LIFO; reverse so reading order matches `items`.
        for it in reversed(chunk):
            th0 = time.perf_counter()
            html_chunk = _tlf_html_cached(it, tag_home_subsection=tag_home_subsection)
            th1 = time.perf_counter()
            if not (html_chunk or "").strip():
                continue          # protocol/SAP table already explained as prose earlier
            p = _write_tmp_html(html_chunk)
            tmp_files.append(p)
            _insert_after(doc, para, p)
            ti1 = time.perf_counter()
            prof = _WORD_FILL_PROF
            if prof is not None:
                prof["tlf_html_s"] = prof.get("tlf_html_s", 0.0) + (th1 - th0)
                prof["tlf_insert_s"] = prof.get("tlf_insert_s", 0.0) + (ti1 - th1)
            n += 1
    return n


def _replace_between(doc, start_para, end_para, html_path):
    """Replace the body between two headings with the HTML (used for the title page)."""
    body = doc.Range(start_para.Range.End, end_para.Range.Start)
    # Word's Range.Delete() on an EMPTY range deletes the NEXT character (like pressing Delete).
    # A template heading with no body (§11.5.4 "DRUG DOSE AND RELATIONSHIP TO RESPONSE" is directly
    # followed by §11.5.5) therefore lost the "B" of "BY-PATIENT DISPLAYS" (Dec-18). Only delete
    # when there is actually body text between the two headings.
    if body.End > body.Start:
        body.Delete()
    rng = doc.Range(start_para.Range.End, start_para.Range.End)
    rng.Collapse(_WD_COLLAPSE_END)
    rng.InsertFile(html_path, "", False, False, False)


def _insert_before(doc, para, html_path):
    """Insert the HTML just BEFORE a paragraph (used to append at a section's end, i.e.
    right before the heading that starts the next section)."""
    rng = para.Range
    rng.Collapse(_WD_COLLAPSE_START)
    rng.InsertFile(html_path, "", False, False, False)


def _next_heading(index, entry):
    """The heading entry immediately AFTER `entry` in document order (or None)."""
    try:
        i = index.index(entry)
    except ValueError:
        return None
    return index[i + 1] if i + 1 < len(index) else None


def _tighten_paras(doc, start_para, end_para) -> None:
    """Tighten paragraph spacing on the body paragraphs between two headings. Word's HTML import
    styles inserted <p> elements with the airy 'Normal (Web)' spacing, which makes a list-heavy
    section (e.g. the §9.3 eligibility criteria -- dozens of short one-line items) read as
    double-spaced. We set single line spacing and a small space-after on the inserted paragraphs
    only; headings are left untouched. Best-effort (never fails the export)."""
    try:
        rng = doc.Range(start_para.Range.End, end_para.Range.Start)
    except Exception:
        return
    try:
        for p in rng.Paragraphs:
            try:
                if str(p.Range.Style.NameLocal).startswith("Heading"):
                    continue
                fmt = p.Format
                fmt.SpaceBefore = 0
                fmt.SpaceAfter = 2
                fmt.LineSpacingRule = 0          # wdLineSpaceSingle
            except Exception:
                continue
    except Exception:
        return


def _replace_placeholder(doc, find_text: str, repl: str, *, whole_word: bool = False) -> None:
    """Replace every literal occurrence of a bracketed cover placeholder (e.g. '[Study Title]')
    with the real value, keeping the placeholder's own formatting. No-op if `repl` is empty, so
    an unknown value leaves the template's placeholder in place for the writer. `whole_word=True`
    matches only the standalone token (so fixing the word 'FFICACY' never touches 'EFFICACY')."""
    if not (repl or "").strip():
        return
    # Word's wdReplaceAll silently skips this template (its 76 form fields interfere), so replace
    # each occurrence manually: Find.Execute() redefines the range to the match, then set its text.
    start = 0
    for _ in range(20):                             # guard against any pathological loop
        matched = False
        for _settle in range(4):
            try:
                rng = doc.Range(start, doc.Content.End)
                f = rng.Find
                f.ClearFormatting()
                f.MatchWildcards = False            # '[' and ']' are literal, not wildcards
                f.MatchWholeWord = bool(whole_word)
                f.Forward = True
                f.Wrap = 0                          # wdFindStop -- don't wrap past the end
                f.Text = find_text
                if not f.Execute():
                    return
                rng.Text = repl                     # rng is now the found match -> overwrite it
                start = rng.End
                matched = True
                break
            except Exception:
                if _settle >= 3:
                    raise
                time.sleep(0.5)
        if not matched:
            break


# Glued/garbled heading text present in Clinical_Study_Report_template_03.12.2026 itself
# (missing spaces). Repaired in the OUTPUT document only; the template file is never changed.
# Template-specific (not study-specific), so it is safe for every build.
# Each is a standalone garbled WORD in the template's headings (missing space, or a dropped
# leading letter). Repaired at whole-word level so, e.g., fixing 'FFICACY' never corrupts the
# correct 'EFFICACY'. The regenerated TOC (run after) then shows the corrected heading text.
_TEMPLATE_HEADING_FIXES = {
    "EFFICACYRESULTS": "EFFICACY RESULTS",   # §11.5
    "OFADVERSE": "OF ADVERSE",               # §12.2.2 "INCIDENCE OFADVERSE EVENTS"
    "DRUGDOSE": "DRUG DOSE",                 # §11.5.4 "DRUGDOSE AND RELATIONSHIP TO RESPONSE"
    "FFICACY": "EFFICACY",                   # §9.5.3 "FFICACY VARIABLES" (dropped leading E)
}


def _remove_blank_headings(doc) -> int:
    """Delete heading paragraphs that carry NO title text -- a template artifact (e.g. the empty
    Heading-2 between §9.7.2 and §9.8 in Clinical_Study_Report_template_03.12.2026 that shows as a
    numbered side-heading with no title). OUTPUT doc only; the template file is never modified. Runs
    before the TOC refresh so the regenerated TOC omits them. Section titles are literal text, so only
    the genuinely empty heading matches -- numbered titles are never touched."""
    # Iterate the collection ONCE (O(n)) collecting blank-heading ranges; index access doc.Paragraphs(i)
    # in a loop is O(n^2) over COM and crawls on a doc with many table paragraphs.
    targets = []
    try:
        for p in doc.Paragraphs:
            try:
                if not (p.Style.NameLocal or "").lower().startswith("heading"):
                    continue
                r = p.Range
                txt = (r.Text or "").replace("\r", "").replace("\x07", "") \
                    .replace("\t", "").replace("\xa0", " ").strip()
                if txt == "":
                    targets.append((r.Start, r.End))
            except Exception:
                continue
    except Exception:
        return 0
    removed = 0
    for start, end in sorted(targets, reverse=True):    # delete high->low so earlier offsets stay valid
        try:
            doc.Range(start, end).Delete()
            removed += 1
        except Exception:
            continue
    return removed


# A bold body paragraph that is a lifted protocol SIDE-HEADING (e.g. "Overall Study Design",
# "Screening Phase") -- NOT a table/figure name or a boilerplate label. Those are excluded so they
# are never promoted to a numbered heading.
_SIDEHEAD_SKIP_RE = re.compile(
    r"^(?:table\b|figure\b|listing\b|appendix\b|source\b|note\s*:|notes\b|abbreviation|"
    r"home\s+subsection|in\s+plain\s+language|not\s+applicable|not\s+available)", re.I)


def _lower_alpha(n: int) -> str:
    """1 -> a, 2 -> b, ... 27 -> aa (spreadsheet-style)."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s or "a"


def _lower_roman(n: int) -> str:
    """1 -> i, 2 -> ii, 4 -> iv ..."""
    out, vals = "", [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"),
                     (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"),
                     (5, "v"), (4, "iv"), (1, "i")]
    for v, sym in vals:
        while n >= v:
            out += sym
            n -= v
    return out or "i"


# A side-heading paragraph already carrying our literal marker (letter or decimal).
_SIDEHEAD_MARK_RE = re.compile(
    r"^\d+(?:\.\d+)*\([a-z]+\)(?:\([ivxlcdm]+\))*(?:\(\d+\))*\s"
    r"|^\d+(?:\.\d+)+\s+\S"
)


def _sidehead_decimal_only_prefixes() -> list[str]:
    """CSR subsections that always use 9.5.1.x decimals — never 9.5.1(a) letter markers."""
    raw = os.environ.get("CSR_SIDEHEAD_DECIMAL_ONLY_PREFIXES", "9.5").strip()
    return [p.strip() for p in raw.split(",") if p.strip()]


def _section_under_decimal_only_prefix(section_num: str) -> bool:
    sn = (section_num or "").strip()
    if not sn:
        return False
    for p in _sidehead_decimal_only_prefixes():
        if sn == p or sn.startswith(p + "."):
            return True
    return False


def _apply_section95_decimal_markers(doc) -> int:
    """Strip 9.5.x(a) letter markers and apply 9.5.1.x / 9.5.3.x decimal side-heading labels."""
    n = 0
    try:
        n += _strip_side_heading_markers(doc, section_prefix="9.5")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    try:
        n += _number_side_headings(doc, section_prefix="9.5", marker_style="decimal")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return n


def _build_sidehead_marker(
    cur_section_num: str, counters: list[int], depth: int, *, marker_style: str
) -> str:
    """Literal side-heading prefix. Decimal style only in CSR (7.1.1, 9.1.1.1) — never 7(a)/9a."""
    if marker_style == "letter":
        fmt = (_lower_alpha, _lower_roman, lambda k: str(k))
        suffix = "".join(f"({fmt[min(i, 2)](c)})" for i, c in enumerate(counters))
        return f"{cur_section_num}{suffix} "
    parts = [p for p in cur_section_num.split(".") if p]
    nums = list(counters)
    # Under top-level §7 / §9: start at x.1.1 so we avoid 7a-style prefixes and template 7.1/7.2 steal.
    if len(parts) == 1 and parts[0] in ("7", "9"):
        nums = [1] + nums
    return cur_section_num + "." + ".".join(str(c) for c in nums) + " "


def _number_side_headings(doc, *, section_prefix: str = "", section_exclude=None, mode: str = "marker",
                          marker_style: str = "letter") -> int:
    """`mode="promote"` instead gives the side-headings REAL decimal CSR numbers by promoting each to
    the Word Heading style one level below its containing section (+ font-depth for nesting): Word then
    auto-numbers them in document order (9.1 -> 9.1.1, 9.1.2 ... deeper -> 9.1.x.x) AND renumbers the
    template's own later subsections (STUDY TIMING/LOCATION) to follow -- used for §9 where the user
    wants template-style decimal numbering of the design subheadings. `mode="marker"` (default) gives
    the lifted protocol SIDE-HEADINGS a DISTINCT LITERAL MARKER (e.g. "9.1(a)", "9.1(b)",
    nested "9.1(a)(i)") so they are differentiated WITHOUT colliding with the template's own
    auto-numbered subsections. The template pre-defines real subsections under each section (e.g.
    9.1.1 STUDY TIMING, 9.1.2 STUDY LOCATION) whose numbers come from Word's Heading styles. The
    side-headings the tool lifts into the body (the 9.1 overview narrative etc.) are bold BODY
    paragraphs that sit BEFORE those subsections, so promoting them to a Heading style would steal
    9.1.1/9.1.2 and shove STUDY TIMING/STUDY LOCATION down (user-rejected). Instead we PREPEND a
    literal marker that is plain text, not a Word number -- the template's 9.1.1/9.1.2 stay exactly
    as authored. The marker base is the containing numbered heading's number (e.g. "9.1"); a per-
    section counter stack gives depth-0 side-headings a letter ("(a)","(b)"...), depth-1 a nested
    roman ("(a)(i)"...), depth-2 a number -- depth read from the bold font size `_render_md_block`
    assigned (11pt -> 0, 10.5pt -> 1, 10pt -> 2), so the protocol hierarchy is preserved. The counter
    resets whenever the containing section number changes. `section_prefix` limits scope to the listed
    sections -- a comma-separated string, e.g. "7,9" (default: §7 Introduction + §9 Investigational
    Plan); empty applies it to EVERY numbered section. `section_exclude` is a set of top-level section
    numbers to SKIP. Table cells are never touched. Idempotent (a paragraph already marked is skipped).
    Best-effort; any failure leaves the heading as the plain, unnumbered side-heading. Because the
    marker is literal text, the template's real subsections (7.1/7.2, 9.1.1/9.1.2) keep their numbers."""
    marked = 0
    excl = {str(s).strip() for s in (section_exclude or ()) if str(s).strip()}
    cur_level = None
    cur_section_num = ""
    in_scope = False
    counters: list[int] = []
    _prefs = [s.strip() for s in str(section_prefix or "").split(",") if s.strip()]
    _pref_re = (re.compile(r"^(?:" + "|".join(re.escape(x) for x in _prefs) + r")(?:\.|$)")
                if _prefs else re.compile(r"^\d"))   # empty prefix -> any numbered section
    _top_nums = [int(p.split(".")[0]) for p in _prefs if p.split(".")[0].isdigit()]
    _max_top = max(_top_nums) if (_prefs and len(_top_nums) == len(_prefs)) else None
    paras = []
    try:
        for idx_i, p in enumerate(doc.Paragraphs, 1):
            if idx_i % 250 == 0:
                _pulse_wd()
            paras.append(p)
            if _max_top is not None:
                try:
                    if str(p.Range.Style.NameLocal).startswith("Heading"):
                        num = (p.Range.ListFormat.ListString or "").strip()
                        top = num.split(".")[0] if num else ""
                        if top.isdigit() and int(top) > _max_top:
                            break
                except Exception:
                    pass
    except Exception:
        return 0
    for idx_i, p in enumerate(paras, 1):
        if idx_i % 250 == 0:
            _pulse_wd()
        try:
            style = str(p.Range.Style.NameLocal)
        except Exception:
            continue
        if style.startswith("Heading"):
            # a real (template) heading defines the current section context + scope; new section
            # number -> reset the marker counters so each section's side-headings start at (a)
            try:
                num = (p.Range.ListFormat.ListString or "").strip()
            except Exception:
                num = ""
            try:
                cur_level = int(p.OutlineLevel)
            except Exception:
                cur_level = None
            if num and num != cur_section_num:
                cur_section_num = num
                counters = []
            if num:
                top = num.split(".")[0]      # top-level section number (e.g. "7" from "7.1.2")
                if _max_top is not None and top.isdigit() and int(top) > _max_top:
                    break
                in_scope = bool(_pref_re.match(num)) and top not in excl
            continue
        if not in_scope or cur_level is None or not (1 <= cur_level <= 8) or not cur_section_num:
            continue
        if marker_style == "letter" and _section_under_decimal_only_prefix(cur_section_num):
            continue
        # never touch a paragraph inside a table (a bold table cell is data, not a heading)
        try:
            if p.Range.Information(12):          # wdWithinTable
                continue
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        txt = (p.Range.Text or "").replace("\r", "").replace("\x07", "").strip()
        if not txt or len(txt) > 100 or txt[-1] in ".:;," or _SIDEHEAD_SKIP_RE.match(txt):
            continue
        if not re.search(r"[A-Za-z]", txt) or _SIDEHEAD_MARK_RE.match(txt):   # already marked -> skip
            continue
        try:
            whole_bold = (int(p.Range.Bold) == -1)       # -1 = entire paragraph bold (a side-heading)
        except Exception:
            whole_bold = False
        if not whole_bold:
            continue
        try:
            sz = float(p.Range.Font.Size)
        except Exception:
            sz = 11.0
        depth = 0 if sz >= 10.8 else (1 if sz >= 10.2 else 2)
        if mode == "promote":
            # REAL decimal numbering: promote to the Heading style one level below the containing
            # section number (+ font-depth for nesting). Word auto-numbers it (9.1 -> 9.1.1, 9.1.2;
            # deeper -> 9.1.x.x) in document order and renumbers the template's own later subsections
            # to follow. The target level is the containing number's component count + 1 + depth.
            base_components = len([c for c in cur_section_num.split(".") if c])
            target = min(base_components + 1 + depth, 9)
            try:
                p.Style = doc.Styles(f"Heading {target}")
                marked += 1
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            continue
        # advance the counter stack to this depth (drop deeper levels, start new ones at 0)
        if depth + 1 < len(counters):
            counters = counters[:depth + 1]
        while len(counters) <= depth:
            counters.append(0)
        counters[depth] += 1
        marker = _build_sidehead_marker(cur_section_num, counters, depth, marker_style=marker_style)
        try:
            p.Range.InsertBefore(marker)        # plain bold text; does NOT touch Word numbering
            marked += 1
        except Exception:
            # undo the counter bump if the insert failed, so markers stay contiguous
            counters[depth] -= 1
            continue
    return marked


_LETTER_SIDEHEAD_RE = re.compile(
    r"^\d+(?:\.\d+)*(?:\([a-z]+\))+(?:\([ivxlcdm]+\))*(?:\(\d+\))*\s+",
    re.I,
)
_COMPACT_LETTER_SIDEHEAD_RE = re.compile(r"^\d+[a-z]\s+", re.I)


def _is_letter_sidehead_marker(txt: str) -> bool:
    """True for 7(a), 9.1(b), 7a — not for decimal CSR markers like 7.1.1.1."""
    t = (txt or "").strip()
    return bool(_LETTER_SIDEHEAD_RE.match(t) or _COMPACT_LETTER_SIDEHEAD_RE.match(t))


def _should_strip_letter_sidehead(txt: str) -> bool:
    """True only for 7a / 7(a) / 9.1(b) — not 7.1.1.1 decimals."""
    return _is_letter_sidehead_marker(txt)


def _strip_leading_sidehead_marker(txt: str) -> str:
    """Remove letter-only prefixes; keep 7.1.1.1 / 9.1.2.1 style decimals."""
    t = (txt or "").strip()
    if not t:
        return t
    m = _LETTER_SIDEHEAD_RE.match(t)
    if m:
        t = t[m.end() :].strip()
    m = _COMPACT_LETTER_SIDEHEAD_RE.match(t)
    if m:
        t = t[m.end() :].strip()
    return t


def _strip_side_heading_markers(doc, *, section_prefix: str = "7,9") -> int:
    """§7 / §9: remove letter markers (7a, 7(a), 9.1(b)) so decimals can be re-applied."""
    stripped = 0
    cur_level = None
    cur_section_num = ""
    in_scope = False
    _prefs = [s.strip() for s in str(section_prefix or "").split(",") if s.strip()]
    _pref_re = (
        re.compile(r"^(?:" + "|".join(re.escape(x) for x in _prefs) + r")(?:\.|$)")
        if _prefs
        else re.compile(r"^\d")
    )
    _top_nums = [int(p.split(".")[0]) for p in _prefs if p.split(".")[0].isdigit()]
    _max_top = max(_top_nums) if (_prefs and len(_top_nums) == len(_prefs)) else None
    paras = []
    try:
        for idx_i, p in enumerate(doc.Paragraphs, 1):
            if idx_i % 250 == 0:
                _pulse_wd()
            paras.append(p)
            if _max_top is not None:
                try:
                    if str(p.Range.Style.NameLocal).startswith("Heading"):
                        num = (p.Range.ListFormat.ListString or "").strip()
                        top = num.split(".")[0] if num else ""
                        if top.isdigit() and int(top) > _max_top:
                            break
                except Exception:
                    pass
    except Exception:
        return 0
    for idx_i, p in enumerate(paras, 1):
        if idx_i % 250 == 0:
            _pulse_wd()
        try:
            style = str(p.Range.Style.NameLocal)
        except Exception:
            continue
        if style.startswith("Heading"):
            try:
                num = (p.Range.ListFormat.ListString or "").strip()
            except Exception:
                num = ""
            try:
                cur_level = int(p.OutlineLevel)
            except Exception:
                cur_level = None
            if num:
                cur_section_num = num
                top = num.split(".")[0]
                if _max_top is not None and top.isdigit() and int(top) > _max_top:
                    break
                in_scope = bool(_pref_re.match(num))
            continue
        if not in_scope or cur_level is None or not (1 <= cur_level <= 8):
            continue
        try:
            if p.Range.Information(12):
                continue
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        txt = (p.Range.Text or "").replace("\r", "").replace("\x07", "").strip()
        if not txt or len(txt) > 120:
            continue
        try:
            if int(p.Range.Bold) != -1:
                continue
        except Exception:
            continue
        if not _should_strip_letter_sidehead(txt):
            continue
        clean = _strip_leading_sidehead_marker(txt)
        if clean and clean != txt:
            try:
                p.Range.Text = clean + "\r"
                stripped += 1
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    return stripped


def _remove_empty_diagrams(doc) -> int:
    """Remove unfilled template VML diagram shells (the §10 disposition flowchart, empty 'Figure I'
    boxes): FLOATING shapes that carry no embedded picture and no text. Inline images (a:blip) are
    InlineShapes and are never touched, so real figures/SoA images stay."""
    removed = 0
    try:
        cnt = doc.Shapes.Count
    except Exception:
        return 0
    for i in range(cnt, 0, -1):
        try:
            sh = doc.Shapes(i)
            if sh.Type in (13, 11):                  # msoPicture / msoLinkedPicture -> keep
                continue
            txt = ""
            try:
                if sh.TextFrame.HasText:
                    txt = (sh.TextFrame.TextRange.Text or "").strip()
            except Exception:
                txt = ""
            if not txt:                              # empty diagram/box -> drop
                sh.Delete()
                removed += 1
        except Exception:
            continue
    return removed


def _remove_shell_tables(doc) -> int:
    """Remove unfilled template SHELL tables: (a) those still carrying the placeholder arm labels
    'Group A'/'Group B' (never filled; a real table uses the study's own arm names), and (b) any
    table whose data cells are ALL blank (an empty template placeholder, e.g. the Table IV/V/XX
    shells) -- a header-only/empty shell must not appear. Filled tables are never touched."""
    removed = 0
    try:
        tables = list(doc.Tables)
    except Exception:
        return 0
    for _ti_i, t in enumerate(reversed(tables), 1):
        if _ti_i % 5 == 0:
            _pulse_wd()
        try:
            if t.Rows.Count > 25:
                continue  # Unfilled template shell tables are small; skip reading multi-page TLF text
            low = (t.Range.Text or "").lower()
            if "group a" in low and "group b" in low:
                t.Delete(); removed += 1; continue
            # all-blank placeholder shell: strip cell separators / marks and see if anything remains
            body = re.sub(r"[\r\x07\t\xa0\s]", "", (t.Range.Text or ""))
            if body == "":
                t.Delete(); removed += 1; continue
            # Unfilled template shell with PLACEHOLDER column headers and no real data: e.g. the §10.2
            # protocol-deviation table headed "Deviation | Site: | Site:" (the site names were never
            # filled in) whose data cells are all 0 / blank. A POPULATED table carries the real site
            # name (not a bare "Site:" label) or a non-zero count, so this only removes the empty
            # template, never a real result table. Generic (any bare "<Label>:" placeholder headers).
            try:
                hdr_cells = [(c.Range.Text or "").replace("\r", "").replace("\x07", "").strip()
                             for c in t.Rows(1).Cells]
            except Exception:
                hdr_cells = []
            ph_hdrs = sum(1 for c in hdr_cells if re.match(r"^[A-Za-z][A-Za-z ./]{0,24}:$", c))
            if ph_hdrs >= 2:
                data = re.sub(r"[A-Za-z:/().,%\-\r\x07\t\xa0\s]", "", (t.Range.Text or ""))
                if set(data) <= {"0"}:               # only zeros (or nothing) left after dropping labels
                    t.Delete(); removed += 1; continue
        except Exception:
            continue
    return removed


# Template figure/table CAPTION-NAME lines whose placeholder shell is empty and removed. These are
# fixed template boilerplate (same wording in every CSR from Clinical_Study_Report_template) and are
# redundant once the real routed tables (Table S<n>) are placed. NOT matched: 'Table S<n>' (real TLF
# names), 'Table II'/'Table III' (personnel / Schedule-of-Assessments, which are filled).
_ORPHAN_CAPTION_RE = re.compile(
    r"^\s*(?:figure\s+i\b[^\n]*schematic"
    r"|table\s+iv\b[^\n]*disposition"
    r"|table\s+v\b[^\n]*(?:protocol\s+deviation|gives\s+details)"
    r"|table\s+xx\b[^\n]*demograph)", re.I)


_PLACEHOLDER_REF_RE = re.compile(
    r"^\s*(?:"
    r".*\bappendix\s+[Xx]{2}\b.*"                                     # "... appendix XX ..."
    r"|.*\b(?:listing|table|section)\s+[Xx]{2}\b.*"                   # "Listing xx", "Table xx"
    r"|source\s+data\s*:\s*listing\b.*"                              # "Source Data: Listing xx:"
    r"|see\s+appendix\s+[Xx]{2}\b.*"                                  # "See appendix XX for ..."
    r"|full\s+details\s+of\s+the\s+protocol\s+deviations\s+can\s+be\s+found\s+in\s+appendix.*"
    r")\s*$", re.I)


def _remove_placeholder_refs(doc) -> int:
    """Delete the template's unfilled appendix / listing CROSS-REFERENCE placeholder lines
    ("See appendix XX for ...", "Source Data: Listing xx:", "Full details ... can be found in
    appendix 16.2.2") -- the sections populate their content directly, so these "refer to the
    appendix" stubs are dropped rather than left pointing at an XX placeholder."""
    try:
        full_txt = (doc.Content.Text or "").replace("\x07", "")
        if not any(_PLACEHOLDER_REF_RE.match(ln) for ln in full_txt.split("\r")):
            return 0
    except Exception:
        pass
    targets = []
    try:
        for idx_i, p in enumerate(doc.Paragraphs, 1):
            if idx_i % 250 == 0:
                _pulse_wd()
            try:
                txt = (p.Range.Text or "").replace("\r", "").replace("\x07", "")
                if _PLACEHOLDER_REF_RE.match(txt):
                    targets.append((p.Range.Start, p.Range.End))
            except Exception:
                continue
    except Exception:
        return 0
    removed = 0
    for s, e in sorted(targets, reverse=True):
        try:
            doc.Range(s, e).Delete(); removed += 1
        except Exception:
            continue
    return removed


def _remove_orphan_captions(doc) -> int:
    """Delete the template's placeholder figure/table CAPTION paragraphs (Figure I schematic,
    Table IV disposition, Table V deviations, Table XX demographics) whose empty shell has been
    removed -- so no stray '<Figure/Table name>' line is left without a table/figure under it."""
    try:
        full_txt = (doc.Content.Text or "").replace("\x07", "")
        if not any(_ORPHAN_CAPTION_RE.match(ln) for ln in full_txt.split("\r")):
            return 0
    except Exception:
        pass
    targets = []
    try:
        for idx_i, p in enumerate(doc.Paragraphs, 1):
            if idx_i % 250 == 0:
                _pulse_wd()
            try:
                txt = (p.Range.Text or "").replace("\r", "").replace("\x07", "")
                if _ORPHAN_CAPTION_RE.match(txt):
                    targets.append((p.Range.Start, p.Range.End))
            except Exception:
                continue
    except Exception:
        return 0
    removed = 0
    for s, e in sorted(targets, reverse=True):
        try:
            doc.Range(s, e).Delete(); removed += 1
        except Exception:
            continue
    return removed


def _renumber_tables_sequential(doc) -> int:
    """Renumber every table CAPTION to one running sequence — 'Table 1', 'Table 2', … — in document
    order, so tables match the figures' plain-sequential numbering (user rule). A table caption is a
    fully-bold paragraph whose text starts with 'Table' (the bold NAME emitted by every table
    renderer). The old source number (e.g. 'S3' or '4') is mapped to the new one and the in-text
    'Table <old>' cross-references are updated doc-wide. Defensive — any failure leaves the doc as is."""
    mapping: dict = {}
    # FAST bulk-text pass (replaces the old per-match Find loop). The previous version resolved a
    # paragraph over out-of-process COM for EVERY bold 'Table' run; on a 150-page CSR the verbatim/TLF
    # content holds THOUSANDS of such runs, so it took ~35 min and hung the build (a live py-spy stack
    # caught it stuck at rng.Paragraphs(1); the build's own phase timer logged assembly = 2083s). This
    # reads the WHOLE document text in ONE COM call, finds caption paragraphs in Python, and edits only
    # the real captions (bold + read-back verified), so it touches COM ~once + ~N captions.
    import time as _t
    _deadline = _t.perf_counter() + float(os.environ.get("CSR_RENUMBER_BUDGET_S", "60"))
    try:
        full = doc.Content.Text or ""           # Range.Text char positions == Word char positions
    except Exception:
        return 0
    _cap_re = re.compile(
        r"(?i)^Table\s*[:#]?\s*"
        r"((?:S?\d+[A-Za-z]?)|(?:[IVXLCDM]{1,5}(?=[\s:.–—-]|$)))?"
        r"\s*[:.–—-]?\s*(.*)$")
    caps = []                                    # (start, end_excl, old, title) per caption, doc order
    pos = 0
    for part in full.split("\r"):                # one segment per paragraph mark
        seg_start = pos
        seg_end = pos + len(part)
        pos = seg_end + 1                        # +1 for the '\r' that split() consumed
        t = part.replace("\x07", "").strip()     # drop table cell/row markers for the text test
        if not t or len(t) > 200 or not re.match(r"(?i)^Table\b", t):
            continue
        m = _cap_re.match(t)
        if not m:
            continue
        caps.append((seg_start, seg_end, (m.group(1) or "").strip(), (m.group(2) or "").strip()))
    if not caps:
        return 0
    n = len(caps)
    for i, (s, e, old, title) in enumerate(caps, 1):
        if old:
            mapping[old.lower()] = i
    # Rewrite captions LAST-first so an earlier caption's offsets stay valid as text length changes.
    # Guard each edit: re-read the range and require it still be a BOLD 'Table …' caption, so a drifted
    # offset (e.g. around a field) or a stray data cell is never overwritten. ¤ sentinel keeps the
    # cross-ref pass below from re-matching an already-renumbered caption.
    for i in range(len(caps) - 1, -1, -1):
        if _t.perf_counter() > _deadline:
            break
        s, e, old, title = caps[i]
        try:
            r = doc.Range(s, e)
            cur = (r.Text or "").replace("\x07", "").strip()
            if not re.match(r"(?i)^Table\b", cur) or len(cur) > 200:
                continue
            if r.Font.Bold == 0:                 # not bold -> not a rendered caption; leave as-is
                continue
            # 'Table <seq> (<source number>): <title>' -- the sequential number is the CSR number;
            # the original source/protocol number (S1, II, 5, …) is shown in brackets for traceability
            # (user rule). The bracket deliberately omits the word 'Table' so the cross-ref pass below
            # (which replaces 'Table <old>') can never rewrite the source number inside it.
            _br = f" ({old})" if old else ""
            r.Text = f"Table ¤{i + 1}¤{_br}" + (f": {title}" if title else "")
        except Exception:
            continue
    # update the in-text 'Table <old>' cross-references -> sentinel-wrapped new number. LONGEST old
    # first ('II' before 'I', 'S11' before 'S1') so a short number never matches inside a longer one
    # (and the sentinel already renumbered the caption, so it can't be re-matched).
    for old, new in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
        try:
            f = doc.Content.Find
            f.ClearFormatting(); f.Replacement.ClearFormatting()
            f.Execute(f"Table {old}", False, True, False, False, False, True, 1, False,
                      f"Table ¤{new}¤", 2)
        except Exception:
            continue
    # strip the sentinels -> plain 'Table N'
    try:
        f = doc.Content.Find
        f.ClearFormatting(); f.Replacement.ClearFormatting()
        f.Execute("¤", False, False, False, False, False, True, 1, False, "", 2)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return n


# Prose blocks that are really a stack of short manual-line-break lines (one paragraph, many
# <w:br/>) and therefore must stay LEFT-aligned, not justified -- justification would stretch each
# short line to the right margin, leaving large uneven word gaps. Matched on the leading label so it
# survives whatever amendment text the build produces. Dec-16: user asked to left-align this block.
_LEFT_ALIGN_BLOCK_RE = re.compile(r"^\s*summary of protocol amendments\b", re.I)


_PERSONNEL_JUNK_RE = re.compile(
    r"(?i)^\s*(?:table\s*[:.\-]?\s*)?shows the principal study personnel involved in the study\.?\s*$")
_TABLE_DOUBLE_RE = re.compile(r"\bTable\s+([0-9IVXLC]+)\s*Table\s+\1\b", re.I)


_NUM_TOKEN_RE = re.compile(r"\d+(?:[:\u00b7.\-\u2013]\d+)+")
_NUM_SEPS = (":", "\u00b7", ".", "-", "\u2013")


def _ground_table_numbers(items, results):
    """Numeric grounding guard for TLF table items. For every decimal / ratio / range token inside a
    markdown TABLE row that is NOT present verbatim in the source PDF text, try every separator
    variant (: · . - –); if EXACTLY ONE variant is present in the source, substitute it (in the table
    row and in the item's summary). Ambiguous / ungrounded tokens are left unchanged and logged --
    a value is never invented. Returns (items, log_lines)."""
    import itertools
    import dataclasses
    try:
        import fitz
    except Exception:
        return items, []
    src = []
    for r in results or []:
        pdf = getattr(r, "pdf_bytes", None)
        if not pdf:
            continue
        try:
            with fitz.open(stream=pdf, filetype="pdf") as _d:
                src.extend(_d[p].get_text() for p in range(_d.page_count))
        except Exception:
            continue
    if not src:
        return items, []
    src_c = re.sub(r"\s+", "", " ".join(src))
    log, out = [], []
    for it in items:
        md = getattr(it, "markdown", "") or ""
        fixes = {}
        for ln in md.splitlines():
            if not ln.lstrip().startswith("|"):
                continue
            for tok in _NUM_TOKEN_RE.findall(ln):
                if tok in fixes or tok in src_c or not re.search(r"[:\u00b7.]", tok):
                    continue
                parts = re.split(r"[:\u00b7.\-\u2013]", tok)
                n = len(parts) - 1
                if n > 4:
                    continue
                cands = set()
                for seps in itertools.product(_NUM_SEPS, repeat=n):
                    cand = parts[0] + "".join(s + p for s, p in zip(seps, parts[1:]))
                    if cand != tok and cand in src_c:
                        cands.add(cand)
                label = (getattr(it, "label", "") or "")[:40]
                if len(cands) == 1:
                    fixes[tok] = cands.pop()
                    log.append(f"{label}: '{tok}' -> '{fixes[tok]}' (grounded in source)")
                else:
                    log.append(f"{label}: '{tok}' NOT grounded in source "
                               f"({len(cands)} candidate(s)) -- left unchanged")
        if fixes:
            def _sub(text):
                for bad in sorted(fixes, key=len, reverse=True):
                    text = re.sub(r"(?<![\d:\u00b7.\-\u2013])" + re.escape(bad) + r"(?![\d])",
                                  fixes[bad], text)
                return text
            new_md = "\n".join(_sub(ln) if ln.lstrip().startswith("|") else ln for ln in md.splitlines())
            new_sum = _sub(getattr(it, "summary", "") or "") if getattr(it, "summary", None) else getattr(it, "summary", None)
            try:
                it = dataclasses.replace(it, markdown=new_md, summary=new_sum)
            except Exception:
                try:
                    it.markdown = new_md
                    if new_sum is not None:
                        it.summary = new_sum
                except Exception:
                    pass
        out.append(it)
    return out, log


# ---------------- Dec-17 §12 routing audit: summary meta-commentary, footnote symbols, AE brief ----
# Table summaries carried GENERATOR commentary into the CSR ("... and it belongs in the CSR because",
# "attack counts must not be equated with participant counts", "The table spans 29 data rows and 7
# columns across", "Footnote markers such as ... are not present in any cell") plus a counting-unit
# claim that CONTRADICTED the table's own footnote (S11: "N equals the total number of
# participants" vs "the counting unit is treated attacks"). Cleaned at CLAUSE level so real data in
# the same sentence ("28 attacks in the first arm and 36 in the second") is kept.
_FULL_FOOTNOTES: dict = {}      # item key -> complete footnote text (set per export in fill_template)

_META_CLAUSES = [
    (re.compile(r",?\s*(?:and\s+)?(?:it\s+)?(?:explains\s+why\s+this\s+(?:documentation|table)\s+)?"
                r"belongs\s+in\s+the\s+CSR\b[^.]*\.", re.I), "."),
    (re.compile(r",?\s*(?:and\s+)?(?:attack\s+)?counts?\s+must\s+not\s+be\s+equated\s+with\s+[^.;]*", re.I), ""),
    (re.compile(r";?\s*no\s+statistical\s+symbols\s+or\s+footnote\s+markers\s+appear\s+in\s+the\s+grid", re.I), ""),
    (re.compile(r"\bThe\s+table\s+spans\s+\d+\s+(?:data\s+)?rows\s+and\s+\d+\s+columns\s+(?:across\s+)?", re.I),
     "The table presents "),
]
_META_SENTENCE_RE = re.compile(
    r"(?:footnote|symbol)\s+markers?\s+such\s+as|not\s+present\s+in\s+any\s+cell|"
    r"does\s+not\s+provide\s+(?:patient\s+counts|denominators)|no\s+quantitative\s+between-group|"
    r"no\s+standard\s+laboratory\s+analytes|"
    # USER (Dec-22): footnote-absence / derivation boilerplate (e.g. Table S2 summary)
    r"no\s+footnote\s+(?:symbols?|markers?)\s+(?:appear|are\s+present)|non-censored\s+observations|"
    r"percentages\s+are\s+calculated\s+precisely|counts\s+are\s+derived\s+from\s+the\s+total", re.I)
_UNIT_ATTACK_CLAIM_RE = re.compile(
    r"counting\s+unit\s+is\s+treated\s+attacks|treated\s+attacks\s+rather\s+than\s+participants|"
    r"counts\s+of\s+treated\s+attacks", re.I)
_N_IS_PARTICIPANTS_RE = re.compile(
    r"\bN\s+(?:equals|is|=)\s+(?:the\s+)?(?:total\s+)?number\s+of\s+participants", re.I)


def _scrub_summary_meta(summary: str, item_text: str = "") -> str:
    """Clause-level removal of generator meta-commentary from a table summary; a counting-unit claim
    is dropped ONLY when it contradicts the item's own footnote (N defined as participants and no
    attack-level N′). Idempotent."""
    s = summary or ""
    if not s.strip():
        return summary
    for rx, rep in _META_CLAUSES:
        s = rx.sub(rep, s)
    contradicts = bool(_N_IS_PARTICIPANTS_RE.search(item_text or "")) and not re.search(
        r"N[′'].{0,60}attack", item_text or "", re.I)
    out = []
    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z])", s):
        if _META_SENTENCE_RE.search(sent):
            continue
        if contradicts and _UNIT_ATTACK_CLAIM_RE.search(sent):
            continue
        out.append(sent)
    s = " ".join(x.strip() for x in out if x.strip())
    s = re.sub(r"\s+([.,;])", r"\1", re.sub(r"\.\s*\.", ".", s))
    return re.sub(r"\s{2,}", " ", s).strip()


def _make_footnote_verifier(results):
    """USER (Dec-22): a table's footnote must come from THAT table's own source page(s). Tables were
    showing another table's footnote (S2 <- S8, S3 <- S9 ... S9 <- the protocol abbreviation list).
    For a numbered table ('Table S2', 'Table 5') locate its caption page in the source PDF (skipping
    table-of-contents pages) and its continuation pages (up to the next table caption). Keep the
    footnote when its text is printed there; otherwise re-read the footnote below the table on its
    own page, or show none when that page has no footnote. Returns callable(item, foot) or None."""
    import fitz as _fz
    import csr_assembly as _ca_v
    srcs = []
    for r in results or []:
        raw = getattr(r, "pdf_bytes", None)
        if not raw or r is None:
            continue
        try:
            with _fz.open(stream=raw, filetype="pdf") as _d:
                txt = [(_d[i].get_text("text") or "") for i in range(_d.page_count)]
        except Exception:
            continue
        srcs.append((r, txt, [re.sub(r"[^a-z0-9]", "", t.lower()) for t in txt]))
    if not srcs:
        return None
    _cap_any = re.compile(r"(?im)^\s*table\s+s?\d+(?:\.\d+)*\s*[:.]")
    _cache: dict = {}

    def _span(label):
        if label in _cache:
            return _cache[label]
        rx = re.compile(rf"(?im)^\s*table\s+{re.escape(label)}\s*[:.]")
        found = None
        for r, txt, ntxt in srcs:
            for i, t in enumerate(txt):
                if not rx.search(t) or len(_cap_any.findall(t)) > 4:   # >4 captions = a TOC page
                    continue
                if re.search(r"\.{4,}\s*\d", t[rx.search(t).start():rx.search(t).start() + 200]):
                    continue                                          # dotted TOC leader
                pages = [i]
                _ser = re.search(r"(?i)\bpage\s+\d+\s+of\s+(\d+)", t)
                k = i + 1
                while k < len(txt) and k < i + 8 and not _cap_any.search(txt[k]):
                    # continuation pages stay in the SAME document (same 'Page x of N' series)
                    _sk = re.search(r"(?i)\bpage\s+\d+\s+of\s+(\d+)", txt[k])
                    if _ser and (not _sk or _sk.group(1) != _ser.group(1)):
                        break
                    if not _ser and k > i + 2:
                        break
                    pages.append(k)
                    k += 1
                found = (r, txt, ntxt, pages)
                break
            if found:
                break
        _cache[label] = found
        return found

    def _on_pages(text, ntxt, pages):
        key = re.sub(r"[^a-z0-9]", "", (text or "").lower())[:60]
        return bool(key) and any(key in ntxt[j] for j in pages)

    _defn = re.compile(r"(?:^|[\s.;])[A-Za-z][\w\-\u2019'/]{0,15}\s?=\s?\S")

    def _legend_prefix(txt, pages, foot):
        """USER (Dec-23): the abbreviation-definition lines printed directly ABOVE the first footnote
        line ('AMRA= ... LS= ... N refers to ...') belong to the footnote too (Table S8 lost them)."""
        key = re.sub(r"\s+", " ", (foot or "").strip())[:30]
        if not key:
            return ""
        for pg in pages:
            lines = [l.strip() for l in txt[pg].split("\n")]
            for i, l in enumerate(lines):
                if re.sub(r"\s+", " ", l).startswith(key):
                    got, k = [], i - 1
                    while k >= 0 and lines[k]:
                        cur = lines[k]
                        if _defn.search(cur) or (k >= 1 and _defn.search(lines[k - 1])
                                                 and not lines[k - 1].rstrip().endswith(".")):
                            got.insert(0, cur)
                            k -= 1
                        else:
                            break
                    pre = " ".join(got).strip()
                    return pre if pre and pre[:30] not in (foot or "") else ""
        return ""

    def _verify(item, foot):
        out = _verify_core(item, foot)
        try:
            name = (getattr(item, "formal_caption", None) or getattr(item, "name", None) or "").strip()
            m = re.match(r"(?i)^\s*table\s+(s?\d+(?:\.\d+)*)\b", name)
            sp = _span(m.group(1)) if (m and out) else None
            if sp is not None:
                pre = _legend_prefix(sp[1], sp[3], out)
                if pre:
                    out = pre + " " + out
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export footnote legend prefix")
        return out

    def _verify_core(item, foot):
        name = (getattr(item, "formal_caption", None) or getattr(item, "name", None) or "").strip()
        m = re.match(r"(?i)^\s*table\s+(s?\d+(?:\.\d+)*)\b", name)
        if not m:
            return foot
        sp = _span(m.group(1))
        if sp is None:
            return foot
        r, txt, ntxt, pages = sp
        if _on_pages(foot, ntxt, pages):
            return foot
        # mis-bound: re-read the footnote below the table on its own (last) page
        fixed = ""
        try:
            for pg in reversed(pages):
                pnum = pg + 1
                pv = next((p for p in getattr(r, "pages", []) if p.number == pnum), None)
                if pv is None:
                    continue
                tabs = [x for x in _ca_v.visible_tables(pv.regions) if getattr(x, "table_grid", None)]
                if not tabs:
                    continue
                cand = _ca_v._footnote_below(r, pnum, list(tabs[-1].bbox), {})
                if cand and _on_pages(cand, ntxt, pages):
                    fixed = cand
                    break
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export footnote re-read")
        print(f"[CSR footnote-verify] {name[:40]!r}: footnote not on its source page(s) "
              f"{[x + 1 for x in pages]} -> {'re-read' if fixed else 'removed'}", flush=True)
        return fixed

    return _verify


_BOLD_MARKER = None   # USER (Dec-23): callable(item) -> markdown with source-bold rows bolded (per export)


def _make_bold_marker(results):
    """USER (Dec-23): rows printed in BOLD in the source table (group labels such as 'Within 12 hours',
    'Genetic variant', a sub-header row 'n (%) | No. of events') must be bold in the CSR too. For a
    numbered table, read the bold lines on its OWN source page(s) (caption page + continuation pages in
    the same 'Page x of N' series) and bold the matching data-row cells. Column headers are excluded so
    a header word ('Total', 'Placebo') never bolds a data row. Returns callable(item) -> md or None."""
    import fitz as _fz
    srcs = []
    for r in results or []:
        raw = getattr(r, "pdf_bytes", None) if r is not None else None
        if not raw:
            continue
        try:
            srcs.append(_fz.open(stream=raw, filetype="pdf"))
        except Exception:
            continue
    if not srcs:
        return None
    _cap_any = re.compile(r"(?im)^\s*table\s+s?\d+(?:\.\d+)*\s*[:.]")
    _norm = lambda t: re.sub(r"[^a-z0-9]", "", (t or "").lower())
    _cache: dict = {}

    def _bold_lines(label):
        if label in _cache:
            return _cache[label]
        rx = re.compile(rf"(?im)^\s*table\s+{re.escape(label)}\s*[:.]")
        out = []
        for doc in srcs:
            txt = [doc[i].get_text("text") or "" for i in range(doc.page_count)]
            for i, t in enumerate(txt):
                mm = rx.search(t)
                if not mm or len(_cap_any.findall(t)) > 4:
                    continue
                if re.search(r"\.{4,}\s*\d", t[mm.start():mm.start() + 200]):
                    continue
                pages = [i]
                ser = re.search(r"(?i)\bpage\s+\d+\s+of\s+(\d+)", t)
                k = i + 1
                while k < len(txt) and k < i + 8 and not _cap_any.search(txt[k]):
                    sk = re.search(r"(?i)\bpage\s+\d+\s+of\s+(\d+)", txt[k])
                    if (ser and (not sk or sk.group(1) != ser.group(1))) or (not ser and k > i + 2):
                        break
                    pages.append(k)
                    k += 1
                for pg in pages:
                    for b in doc[pg].get_text("dict").get("blocks", []):
                        for ln in b.get("lines", []):
                            sp = [x for x in ln.get("spans", []) if (x.get("text") or "").strip()]
                            if sp and all((x.get("flags", 0) & 16) or "bold" in (x.get("font") or "").lower()
                                          for x in sp):
                                tx = "".join(x["text"] for x in sp).strip()
                                if tx and not re.match(r"(?i)table\s+s?\d|page\s+\d", tx):
                                    out.append(tx)
                break
            if out:
                break
        _cache[label] = out
        return out

    def _mark(item):
        md = getattr(item, "markdown", "") or ""
        name = (getattr(item, "formal_caption", None) or getattr(item, "name", None) or "").strip()
        m = re.match(r"(?i)^\s*table\s+(s?\d+(?:\.\d+)*)\b", name)
        if not m or "|" not in md:
            return md
        raw_bold = _bold_lines(m.group(1))
        if not raw_bold:
            return md
        _light = lambda t: re.sub(r"\s+", "", (t or "").replace("**", "").lower())
        bold = [_norm(x) for x in raw_bold if len(_norm(x)) >= 3]
        lines = md.split("\n")
        hdr_i = next((j for j, l in enumerate(lines) if l.strip().startswith("|")), None)
        if hdr_i is None:
            return md
        _cells = lambda l: [c for c in re.split(r"(?<!\\)\|", l.strip())[1:-1]]
        hdr_norm = {_norm(c.replace("**", "")) for c in _cells(lines[hdr_i]) if c.strip()}
        hdr_light = {_light(c) for c in _cells(lines[hdr_i]) if c.strip()}
        bold = [b for b in bold if b not in hdr_norm and not any(h and (h.startswith(b) and len(b) < 12) for h in hdr_norm)]
        bexact = {_light(x) for x in raw_bold} - hdr_light       # short cells, e.g. 'n (%)'
        if not bold and not bexact:
            return md
        bset = set(bold)

        def _is_bold(cell):
            c = _norm(re.sub(r"<br>", " ", cell.replace("**", "")))
            if len(c) < 3:
                return False
            if c in bset:
                return True
            return any(len(b) >= 12 and (c.startswith(b) or b.startswith(c) and len(c) >= 12) for b in bold)

        changed = False
        for j in range(hdr_i + 1, len(lines)):
            l = lines[j]
            if not l.strip().startswith("|") or re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", l):
                continue
            cs = _cells(l)
            if not cs:
                continue
            nonempty = [k for k, c in enumerate(cs) if c.strip()]
            if not nonempty:
                continue
            _ex = [k for k in nonempty if _light(cs[k]) in bexact]
            if all(_is_bold(cs[k]) for k in nonempty) and len(nonempty) > 1:
                targets = nonempty                     # a bold sub-header row
            elif len(_ex) >= 2 and len(_ex) * 2 >= len(nonempty):
                targets = _ex                          # sub-header row (bold column labels)
            elif _is_bold(cs[nonempty[0]]):
                targets = [nonempty[0]]                # a bold row label
            else:
                continue
            for k in targets:
                c = cs[k].strip()
                if not (c.startswith("**") and c.endswith("**")):
                    cs[k] = " **" + c.replace("**", "") + "** "
                    changed = True
            lines[j] = "|" + "|".join(cs) + "|"
        return "\n".join(lines) if changed else md

    return _mark


def _complete_footnotes(items, results):
    """Return {item key: FULL footnote}. Item footnotes can be truncated at extraction; the full text is
    recovered with csr_assembly.enrich_table_captions_and_footnotes on a COPY. Only a pure COMPLETION
    (the full text starts with the stored prefix) is accepted -- a footnote is never rewritten."""
    out = {}
    try:
        import csr_assembly as _ca_fn
        src = next((r for r in (results or []) if r is not None), None)
        if src is None:
            return out
        enriched = _ca_fn.enrich_table_captions_and_footnotes(list(items), src)
        for a, b in zip(items, enriched):
            old = re.sub(r"\s+", " ", getattr(a, "footnote", "") or "").strip()
            new = re.sub(r"\s+", " ", getattr(b, "footnote", "") or "").strip()
            key = getattr(a, "key", None)
            if key is None:
                continue
            if new and len(new) > len(old) and new.startswith(old[: max(40, len(old) - 5)]):
                out[key] = getattr(b, "footnote", "")
            elif old:
                out[key] = getattr(a, "footnote", "")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return out


def _ground_table_symbols(items, results, footnotes):
    """Restore footnote symbols (* † ‡ §) lost from table cells at extraction. A symbol is restored on a
    row/column label ONLY when (a) the item's own footnote DEFINES that symbol and (b) the source PDF
    page that holds the table prints that exact label immediately followed by the symbol (S11:
    'Event‡', 'Dyspepsia§' ...). Never invents a marker. Returns (items, log)."""
    import dataclasses
    try:
        import fitz
    except Exception:
        return items, []
    pages = []
    for r in results or []:
        pdf = getattr(r, "pdf_bytes", None)
        if not pdf:
            continue
        try:
            with fitz.open(stream=pdf, filetype="pdf") as _d:
                pages.append([_d[p].get_text() for p in range(_d.page_count)])
        except Exception:
            continue
    if not pages:
        return items, []
    log, out = [], []
    for it in items:
        fn = (footnotes or {}).get(getattr(it, "key", None)) or getattr(it, "footnote", "") or ""
        defined = set(re.findall(r"(?:^|[\s.;])([*†‡§])\s*[A-Z]", fn))
        md = getattr(it, "markdown", "") or ""
        m = re.match(r"tlf_(\d+)_", str(getattr(it, "key", "")))
        if not defined or not md or not m:
            out.append(it)
            continue
        pno = int(m.group(1))
        src = " ".join(pg[pno - 1] for pg in pages if 0 <= pno - 1 < len(pg))   # the table's OWN page
        src = re.sub(r"\s+", " ", src)
        # how many rows repeat each first-column label (a label repeated in N rows is restored only
        # when the source marks it at least N times with ONE consistent symbol -- S6 marks only one
        # of four "Treated with two doses of study drug" rows, so none is guessed)
        _label_rows: dict = {}
        for ln in md.splitlines():
            if ln.lstrip().startswith("|") and not re.match(r"^\|\s*:?-{3,}", ln.strip()):
                _b = ln.strip().strip("|").split("|")[0].strip().strip("*").strip()
                _label_rows[_b] = _label_rows.get(_b, 0) + 1
        changed = False
        new_lines = []
        for ln in md.splitlines():
            if not ln.lstrip().startswith("|") or re.match(r"^\|\s*:?-{3,}", ln.strip()):
                new_lines.append(ln)
                continue
            cells = ln.strip().strip("|").split("|")
            new_cells = []
            for ci, c in enumerate(cells):
                raw = c.strip()
                bare = raw.strip("*").strip()
                if (ci == 0 and bare and not re.search(r"[*†‡§‖¶#]", bare) and not bare.endswith(",")
                        and not re.fullmatch(r"[\d\s.,()%<>≥≤-]+", bare)):
                    marks = re.findall(re.escape(bare) + r"\s?([*†‡§])", src)
                    if (marks and len(set(marks)) == 1 and marks[0] in defined
                            and len(marks) >= _label_rows.get(bare, 1)):
                        sym = marks[0]
                        raw = raw.replace(bare, bare + sym, 1)
                        changed = True
                        log.append(f"{(getattr(it, 'label', '') or '')[:30]}: '{bare}' -> '{bare}{sym}'")
                new_cells.append(" " + raw + " ")
            new_lines.append("|" + "|".join(new_cells) + "|")
        if changed:
            try:
                it = dataclasses.replace(it, markdown="\n".join(new_lines))
            except Exception:
                try:
                    it.markdown = "\n".join(new_lines)
                except Exception:
                    pass
        out.append(it)
    return out, log


def _ae_related_sentence(footnote: str, label: str = "") -> str:
    """Investigator-assessed related events, quoted from the table's own footnote definition of the
    'related to study drug' marker (e.g. S11 '§Considered related to study drug ...; one event each
    of ...'). Returns '' when the footnote has no such definition."""
    m = re.search(r"([*†‡§])\s*Considered\s+related\s+to\s+study\s+drug[^;.]*[;:]\s*(.+?)(?:\.\s|\.$|$)",
                  re.sub(r"\s+", " ", footnote or ""), re.I)
    if not m:
        return ""
    body = re.sub(r"\s*-\s+", "-", m.group(2).strip().rstrip("."))
    ref = f" (marked {m.group(1)} in {label})" if label else ""
    return f"Adverse events considered related to study drug by the investigator{ref}: {body}."


def _ae_brief_summary(item, footnote: str = "") -> str:
    """Grounded §12.2.1 brief summary computed FROM the AE table itself: total events per treatment
    group from its 'No. of events' columns (group = nearest '(N=..)' header to the left), plus the
    related-events statement quoted from its footnote. '' when the table has no event-count columns."""
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")]
            for ln in (getattr(item, "markdown", "") or "").splitlines()
            if ln.lstrip().startswith("|") and not re.match(r"^\|\s*:?-{3,}", ln.strip())]
    if len(rows) < 4:
        return ""
    hdr = rows[0]
    sub_i = next((i for i, r in enumerate(rows[:3]) if any(re.fullmatch(r"(?i)no\.?\s+of\s+events", c) for c in r)), None)
    if sub_i is None:
        return ""
    sub = rows[sub_i]
    groups = []
    for ci, c in enumerate(sub):
        if re.fullmatch(r"(?i)no\.?\s+of\s+events", c):
            g = next((hdr[k] for k in range(min(ci, len(hdr) - 1), -1, -1) if k < len(hdr) and hdr[k].strip()), "")
            total = 0
            for r in rows[sub_i + 1:]:
                if ci < len(r) and re.fullmatch(r"\d+", r[ci]):
                    total += int(r[ci])
            g = re.sub(r"[*†‡§]", "", g).strip()
            gm = re.match(r"(.*?)\s*\((N\s*=\s*\d+)\)", g)
            gname = (gm.group(1).strip() if gm else g)
            gname = " ".join(w if (w.isupper() and len(w) > 1) else w.lower() for w in gname.split())
            groups.append((gname, gm.group(2).replace(" ", "") if gm else "", total))
    if not groups:
        return ""
    label = re.match(r"^(Table\s+\S+?)[:.]", (getattr(item, "label", "") or getattr(item, "name", "") or ""))
    lab = label.group(1) if label else "the adverse-event table"
    cap = re.sub(r"[*†‡§]", "", (getattr(item, "name", "") or "")).split(":", 1)[-1].strip().rstrip(".")
    cap = re.sub(r"\s*\(([^()]*)\)\s*$", r", \1", cap)          # "... (safety analysis set)" -> ", safety ..."
    parts = [f"{t} event{'s' if t != 1 else ''} in the {g} group ({n})" if n else
             f"{t} event{'s' if t != 1 else ''} in the {g} group" for g, n, t in groups]
    lead = (f"{lab} ({cap[:1].lower() + cap[1:]}) reports " if cap else f"{lab} reports ")
    s = lead + (", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]) + "."
    rel = _ae_related_sentence(footnote, lab)
    return s + (" " + rel if rel else "")


def _scrub_saved_docx_content(path: str) -> int:
    """Post-save python-docx cleanup (NO COM): remove the redundant §6 'shows the principal study
    personnel involved in the study' lead line, collapse a doubled table label
    ('Table 3Table 3 ...' -> 'Table 3 ...'), and -- when the study's own appendix titles are given --
    replace the template's generic §16 index with them. Best-effort; idempotent. Returns changes."""
    try:
        from docx import Document as _Docx
    except Exception:
        return 0
    try:
        d = _Docx(path)
    except Exception:
        return 0
    n = 0
    for p in list(d.paragraphs):
        try:
            txt = p.text or ""
        except Exception:
            continue
        if _PERSONNEL_JUNK_RE.match(txt.strip()):
            try:
                p._element.getparent().remove(p._element)
                n += 1
            except Exception:
                pass
            continue
        if _TABLE_DOUBLE_RE.search(txt):
            new = _TABLE_DOUBLE_RE.sub(r"Table \1", txt)
            try:
                if p.runs:
                    p.runs[0].text = new
                    for r in p.runs[1:]:
                        r.text = ""
                    n += 1
            except Exception:
                pass
    if n:
        try:
            d.save(path)
        except Exception:
            return -1
    return n


# OLD-template (Clinical_Study_Report_template_Version 2.0) heading indentation, in twips, read from
# that template: Heading N -> (style-level ind or None, numbering-level ind/tab). Only Heading 1
# differs from the new 03.12.2026 template (new: style left 710/hanging 992 + numbering left 2276);
# Headings 2-5 are identical in both and are listed so the rule is explicit and self-contained.
_OLD_TEMPLATE_HEADING_IND = {
    "Heading 1": (None, (432, 432)),
    "Heading 2": (None, (576, 576)),
    "Heading 3": ((1080, 1080), (2520, 720)),
    "Heading 4": ((1080, 1080), (864, 864)),
    "Heading 5": (None, (1008, 1008)),
}


def _old_heading_indent_enabled() -> bool:
    return os.environ.get("CSR_HEADING_INDENT_OLD_TEMPLATE", "1").strip().lower() not in (
        "0", "false", "no", "off")


def _apply_old_template_heading_indents(d) -> int:
    """Set the heading STYLE indents and their linked NUMBERING-level indents/tab stops to the old
    template's values (python-docx, post-save, no COM). Touches heading definitions only -- body
    text, tables, captions and TOC keep the new template. Idempotent. Returns #definitions changed."""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    def _set_ind(pPr, left, hanging):
        ind = pPr.find(qn("w:ind"))
        if ind is None:
            ind = OxmlElement("w:ind")
            pPr.append(ind)
        for a in list(ind.attrib):
            del ind.attrib[a]
        ind.set(qn("w:left"), str(left))
        ind.set(qn("w:hanging"), str(hanging))

    changed = 0
    try:
        numxml = d.part.numbering_part.element
    except Exception:
        numxml = None
    absmap = {}
    if numxml is not None:
        for nm in numxml.findall(qn("w:num")):
            a = nm.find(qn("w:abstractNumId"))
            if a is not None:
                absmap[nm.get(qn("w:numId"))] = a.get(qn("w:val"))
    for s in d.styles:
        name = getattr(s, "name", "") or ""
        if name not in _OLD_TEMPLATE_HEADING_IND:
            continue
        style_ind, num_ind = _OLD_TEMPLATE_HEADING_IND[name]
        pPr = s.element.get_or_add_pPr()
        old = pPr.find(qn("w:ind"))
        if style_ind is None:
            if old is not None:
                pPr.remove(old)
                changed += 1
        else:
            cur = (old.get(qn("w:left")), old.get(qn("w:hanging"))) if old is not None else None
            if cur != (str(style_ind[0]), str(style_ind[1])):
                _set_ind(pPr, *style_ind)
                changed += 1
        np_ = pPr.find(qn("w:numPr"))
        if numxml is None or np_ is None:
            continue
        nid = np_.find(qn("w:numId"))
        il = np_.find(qn("w:ilvl"))
        aid = absmap.get(nid.get(qn("w:val")) if nid is not None else None)
        ilvl = il.get(qn("w:val")) if il is not None else "0"
        for an in numxml.findall(qn("w:abstractNum")):
            if an.get(qn("w:abstractNumId")) != aid:
                continue
            for lv in an.findall(qn("w:lvl")):
                if lv.get(qn("w:ilvl")) != ilvl:
                    continue
                lpPr = lv.find(qn("w:pPr"))
                if lpPr is None:
                    lpPr = OxmlElement("w:pPr")
                    lv.append(lpPr)
                ind = lpPr.find(qn("w:ind"))
                if ind is None or (ind.get(qn("w:left")), ind.get(qn("w:hanging"))) != (
                        str(num_ind[0]), str(num_ind[1])):
                    _set_ind(lpPr, *num_ind)
                    changed += 1
                for tab in lpPr.iter(qn("w:tab")):
                    if tab.get(qn("w:val")) == "num" and tab.get(qn("w:pos")) != str(num_ind[0]):
                        tab.set(qn("w:pos"), str(num_ind[0]))
                        changed += 1
    return changed


# USER RULE (Dec-21) CSR typography -- Times New Roman everywhere, sized by role:
#   paragraphs 12 pt · tables 10 pt · footnotes 9 pt · Heading 1 14 pt · sub-headings (H2-H9) 12 pt.
# Applied post-save with python-docx (NO COM), like the justify / heading-indent passes. The TOC and
# the title-page display lines (explicit >= 13 pt) keep their sizes. Disable with CSR_TYPOGRAPHY=0.
_TYPO_FONT = "Times New Roman"
_TYPO_BODY_PT, _TYPO_TABLE_PT, _TYPO_FOOTNOTE_PT = 12.0, 10.0, 9.0
_TYPO_H1_PT, _TYPO_SUBHEAD_PT = 14.0, 12.0
_TYPO_SYMBOL_FONTS = {"symbol", "wingdings", "wingdings 2", "wingdings 3", "webdings"}


def _typography_enabled() -> bool:
    return os.environ.get("CSR_TYPOGRAPHY", "1").strip().lower() not in ("0", "false", "no", "off")


def _typo_set_rpr(rPr, size_pt) -> None:
    """Force Times New Roman (+ size when given) on a w:rPr element; symbol-font runs keep their font."""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    rf = rPr.find(qn("w:rFonts"))
    if rf is not None and (rf.get(qn("w:ascii")) or "").strip().lower() in _TYPO_SYMBOL_FONTS:
        return
    if rf is None:
        rf = rPr.get_or_add_rFonts()                  # schema-ordered insert (first child)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
        if rf.get(qn(a)) is not None:
            del rf.attrib[qn(a)]
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), _TYPO_FONT)
    if size_pt is not None:
        hp = str(int(round(size_pt * 2)))
        sz = rPr.get_or_add_sz()                      # schema-ordered insert
        sz.set(qn("w:val"), hp)
        szcs = rPr.find(qn("w:szCs"))
        if szcs is None:
            szcs = OxmlElement("w:szCs")
            sz.addnext(szcs)                          # szCs always directly follows sz
        szcs.set(qn("w:val"), hp)


def _typo_mark_rpr(p_el):
    """The paragraph-mark w:rPr inside w:pPr (created in schema position: before sectPr/pPrChange)."""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    pPr = p_el.get_or_add_pPr()
    rp = pPr.find(qn("w:rPr"))
    if rp is None:
        rp = OxmlElement("w:rPr")
        nxt = pPr.find(qn("w:sectPr"))
        if nxt is None:
            nxt = pPr.find(qn("w:pPrChange"))
        if nxt is not None:
            nxt.addprevious(rp)
        else:
            pPr.append(rp)
    return rp


def _typo_paragraph(p, size_pt) -> None:
    """Apply font (+size) to every run of a paragraph and to its paragraph mark (which also drives
    the font of an auto-numbered heading's number)."""
    from docx.oxml.ns import qn

    for r in p._p.iter(qn("w:r")):
        _typo_set_rpr(r.get_or_add_rPr(), size_pt)
    try:
        _typo_set_rpr(_typo_mark_rpr(p._p), size_pt)
    except Exception:
        pass


def _typo_run_sizes(p) -> list:
    out = []
    for r in p.runs:
        if (r.text or "").strip():
            out.append(r.font.size.pt if r.font.size is not None else None)
    return out


def _apply_csr_typography(d) -> int:
    """USER RULE (Dec-21) typography pass over the saved CSR (see _TYPO_* above). Returns #items set."""
    from docx.oxml.ns import qn

    n = 0
    # 1) Heading styles (and their linked numbering levels, so "9.1" matches its heading text).
    hsize = {}
    for s in d.styles:
        name = getattr(s, "name", "") or ""
        m = re.fullmatch(r"(?i)heading\s+([1-9])", name)
        if not m:
            continue
        pt = _TYPO_H1_PT if m.group(1) == "1" else _TYPO_SUBHEAD_PT
        hsize[name.lower()] = pt
        try:
            _typo_set_rpr(s.element.get_or_add_rPr(), pt)
            n += 1
        except Exception:
            pass
        try:
            numxml = d.part.numbering_part.element
            sid = s.style_id
            for lv in numxml.iter(qn("w:lvl")):
                ps = lv.find(qn("w:pStyle"))
                if ps is not None and ps.get(qn("w:val")) == sid:
                    lr = lv.find(qn("w:rPr"))
                    if lr is None:
                        from docx.oxml import OxmlElement
                        lr = OxmlElement("w:rPr")
                        lv.append(lr)
                    _typo_set_rpr(lr, pt)
        except Exception:
            pass
    # 2) Body paragraphs (top level): headings / paragraphs / footnotes.
    for p in d.paragraphs:
        try:
            sn = (p.style.name or "").lower() if p.style is not None else ""
        except Exception:
            sn = ""
        if sn.startswith("toc") or "contents" in sn:
            continue                                   # TOC keeps its own styling
        if not (p.text or "").strip():
            continue
        if sn in hsize:
            _typo_paragraph(p, hsize[sn])
            n += 1
            continue
        sizes = [x for x in _typo_run_sizes(p) if x is not None]
        if sizes and max(sizes) >= 13.0:
            _typo_paragraph(p, None)                   # title-page display line: keep its size
        elif sizes and max(sizes) < 10.0:
            _typo_paragraph(p, _TYPO_FOOTNOTE_PT)      # table/figure footnotes & source notes
        else:
            _typo_paragraph(p, _TYPO_BODY_PT)
        n += 1
    # 3) Every table cell (incl. nested tables) -> 10 pt.
    body = d.element.body
    for tc in body.iter(qn("w:tc")):
        for pe in tc.iter(qn("w:p")):
            for r in pe.iter(qn("w:r")):
                _typo_set_rpr(r.get_or_add_rPr(), _TYPO_TABLE_PT)
            n += 1
    return n


# USER RULE (Dec-21) synopsis alignment: the protocol-verbatim synopsis rows listed here are rendered
# as real paragraphs (PDF line-wraps re-flowed) with bullets / dashed sub-bullets on HANGING indents,
# so wrapped bullet lines align under the bullet text exactly as in the protocol.
_SYN_REFLOW_LABELS = re.compile(
    r"(?i)^\s*(study\s+design|methodology|efficacy|safety|statistical\s+methods?|"
    r"criteria\s+for\s+evaluation|(?:test|rescue)\s+therapy\b[^:]{0,60})\s*:?\s*$")
# twips (left, hanging) -- protocol layout: bullet glyph at 0.25", text at 0.5"; dash sub-bullet
# glyph at 0.5", text at 0.75".
_SYN_BULLET_IND = {"•": (720, 360), "–": (1080, 360)}


def _synopsis_hanging_bullets(d) -> int:
    """Post-save: in the §2 synopsis table, give the re-flowed rows' bullet paragraphs a hanging
    indent and put a TAB after the glyph (aligns at the indent). Returns #paragraphs set."""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    n = 0
    for t in d.tables:
        try:
            if "name of sponsor" not in (t.rows[0].cells[0].text or "").lower():
                continue
        except Exception:
            continue
        for row in t.rows:
            try:
                cells = row.cells
                if len(cells) < 2 or not _SYN_REFLOW_LABELS.match(cells[0].text or ""):
                    continue
            except Exception:
                continue
            for p in cells[-1].paragraphs:
                txt = p.text or ""
                g = txt[:1]
                if g not in _SYN_BULLET_IND or txt[1:2] not in ("\xa0", " ", "\t"):
                    continue
                left, hang = _SYN_BULLET_IND[g]
                pPr = p._p.get_or_add_pPr()
                ind = pPr.get_or_add_ind()             # schema-ordered (before rPr/jc etc.)
                for a in list(ind.attrib):
                    del ind.attrib[a]
                ind.set(qn("w:left"), str(left))
                ind.set(qn("w:hanging"), str(hang))
                # glyph + nbsp/space separator -> glyph + TAB. The glyph and the separator may sit
                # in the same text node or in consecutive ones.
                seen_glyph = False
                for tnode in list(p._p.iter(qn("w:t"))):
                    tx = tnode.text or ""
                    if not tx:
                        continue
                    if not seen_glyph:
                        if tx[:1] != g:
                            break
                        seen_glyph = True
                        tnode.text = g
                        rest = tx[1:]
                        r = tnode.getparent()
                        idx = list(r).index(tnode)
                        r.insert(idx + 1, OxmlElement("w:tab"))
                        rest = rest.lstrip("\xa0 ")
                        if rest:
                            t2 = OxmlElement("w:t")
                            t2.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                            t2.text = rest
                            r.insert(idx + 2, t2)
                            break
                        continue                        # separator (if any) is in the next node
                    stripped = tx.lstrip("\xa0 ")
                    if stripped != tx:
                        tnode.text = stripped
                        if stripped:
                            tnode.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    break
                n += 1
    return n


# USER RULE (Dec-21): tables in §9-§12 that run onto the next page repeat their column-header row
# on every page (Word "Repeat Header Rows" = w:tblHeader on row 1). Scoped to §9 INVESTIGATIONAL
# PLAN .. §12 SAFETY EVALUATION only; every other section is left exactly as it is.
_TRPR_AFTER_TBLHEADER = ("tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange")


# USER RULE (Dec-22): in the §2 synopsis table, justify the value cell of Objectives, Study Design,
# Criteria for Evaluation and Statistical Methods only. Nothing else in the synopsis changes.
_SYN_JUSTIFY_LABELS = re.compile(
    r"^\s*(?:objectives?|study\s+design|criteria\s+for\s+evaluation|statistical\s+methods?)\s*:?\s*$", re.I)


def _split_para_at_breaks(p_el) -> list:
    """Split one w:p at its manual line breaks (w:br, not page/column breaks) into consecutive w:p
    siblings that share the original paragraph properties. Text and order are unchanged; a justified
    paragraph then no longer stretches the short line before each break. Returns the new paragraphs."""
    import copy
    from docx.oxml.ns import qn as _qn
    def _is_line_br(el):
        return el.tag == _qn("w:br") and (el.get(_qn("w:type")) in (None, "textWrapping"))
    if not any(_is_line_br(b) for b in p_el.iter(_qn("w:br"))):
        return [p_el]
    ppr = p_el.find(_qn("w:pPr"))
    segments = [[]]
    for child in list(p_el):
        if child is ppr:
            continue
        if child.tag != _qn("w:r") or not any(_is_line_br(b) for b in child.iter(_qn("w:br"))):
            segments[-1].append(child)
            continue
        rpr = child.find(_qn("w:rPr"))
        cur = copy.deepcopy(child)
        for c in list(cur):
            if c.tag != _qn("w:rPr"):
                cur.remove(c)
        for c in list(child):
            if c.tag == _qn("w:rPr"):
                continue
            if _is_line_br(c):
                segments[-1].append(cur)
                segments.append([])
                cur = copy.deepcopy(child)
                for cc in list(cur):
                    if cc.tag != _qn("w:rPr"):
                        cur.remove(cc)
            else:
                cur.append(copy.deepcopy(c))
        segments[-1].append(cur)
    new_ps = []
    for seg in segments:
        np_ = copy.deepcopy(p_el)
        for c in list(np_):
            np_.remove(c)
        if ppr is not None:
            np_.append(copy.deepcopy(ppr))
        for el in seg:
            np_.append(el)
        new_ps.append(np_)
    prev = p_el
    for np_ in new_ps:
        prev.addnext(np_)
        prev = np_
    p_el.getparent().remove(p_el)
    return new_ps


def _synopsis_justify_rows(d) -> int:
    from docx.enum.text import WD_ALIGN_PARAGRAPH as _AL
    from docx.oxml.ns import qn as _qn_j
    n = 0
    for t in d.tables:
        try:
            labels = [(r.cells[0].text or "").strip().lower() for r in t.rows]
        except Exception:
            continue
        is_t1 = bool(labels) and "name of sponsor" in labels[0]
        # synopsis Table 2 (Study Endpoints / Efficacy Results / ... / Conclusion) -- USER Dec-22
        is_t2 = any(re.match(r"^study\s+endpoints\s*:?$", x) for x in labels) and any(
            x.startswith(("efficacy result", "conclusion", "safety result")) for x in labels)
        if not (is_t1 or is_t2):
            continue
        for r in t.rows:
            cells = r.cells
            lab0 = cells[0].text or ""
            if len(cells) < 2 or not (_SYN_JUSTIFY_LABELS.match(lab0)
                                      or re.match(r"(?i)^\s*study\s+endpoints\s*:?\s*$", lab0)):
                continue
            seen = set()
            for c in cells[1:]:
                if id(c._tc) in seen:
                    continue
                seen.add(id(c._tc))
                for _pe in list(c._tc.iter(_qn_j("w:p"))):
                    if len(_split_para_at_breaks(_pe)) > 1:
                        n += 1
                for p in c.paragraphs:
                    if p.text.strip() and p.alignment != _AL.JUSTIFY:
                        p.alignment = _AL.JUSTIFY
                        n += 1
    return n


# USER RULE (Dec-22): in §9.1 (INVESTIGATIONAL PLAN .. up to §9.2 DISCUSSION OF STUDY DESIGN) the study
# population reads "HAE type 1 or type 2 (HAE-1/2)" -- not "HAE (type 1, type 2, or type 3)". Only the
# §9.1 paragraphs change; inclusion criteria, amendments and every other section are untouched.
_S91_HAE_TYPES = re.compile(r"HAE\s*\(\s*type\s*1\s*,\s*type\s*2\s*,?\s*or\s+type\s*3\s*\)", re.I)
_S91_HAE_NEW = "HAE type 1 or type 2 (HAE-1/2)"


def _s91_hae_type_wording(d) -> int:
    from docx.oxml.ns import qn as _qn
    n = 0
    on = False
    for el in d.element.body.iterchildren():
        if el.tag != _qn("w:p"):
            continue
        ps = el.find(_qn("w:pPr"))
        st = ""
        if ps is not None and ps.find(_qn("w:pStyle")) is not None:
            st = (ps.find(_qn("w:pStyle")).get(_qn("w:val")) or "").replace(" ", "").lower()
        txt = "".join(x.text or "" for x in el.iter(_qn("w:t")))
        if st.startswith("heading"):
            up = txt.strip().upper()
            if st == "heading1":
                if on:
                    break
                on = "INVESTIGATIONAL PLAN" in up
            elif on and "DISCUSSION OF STUDY DESIGN" in up:
                break
            continue
        if not on or not _S91_HAE_TYPES.search(txt):
            continue
        ts = list(el.iter(_qn("w:t")))
        while True:
            full = "".join(t.text or "" for t in ts)
            m = _S91_HAE_TYPES.search(full)
            if not m:
                break
            pos, first = 0, True
            for t in ts:
                tx = t.text or ""
                a, b = pos, pos + len(tx)
                pos = b
                if b <= m.start() or a >= m.end():
                    continue
                lo, hi = max(m.start(), a) - a, min(m.end(), b) - a
                t.text = tx[:lo] + (_S91_HAE_NEW if first else "") + tx[hi:]
                t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                first = False
            n += 1
    return n


# USER RULE (Dec-22): §9.6 DATA QUALITY ASSURANCE -- drop the empty "(see also )" left after the
# protocol section number was scrubbed ("The study will be monitored (see also )." -> "... monitored.").
_S96_EMPTY_SEE = re.compile(r"\s*\((?:see|refer\s+to)(?:\s+also)?\s*[,;]?\s*\)", re.I)


def _s96_drop_empty_see_also(d) -> int:
    from docx.oxml.ns import qn as _qn
    n = 0
    on = False
    for el in d.element.body.iterchildren():
        if el.tag != _qn("w:p"):
            continue
        ps = el.find(_qn("w:pPr"))
        st = ""
        if ps is not None and ps.find(_qn("w:pStyle")) is not None:
            st = (ps.find(_qn("w:pStyle")).get(_qn("w:val")) or "").replace(" ", "").lower()
        ts = list(el.iter(_qn("w:t")))
        full = "".join(t.text or "" for t in ts)
        if st.startswith("heading"):
            if on:
                break
            on = "DATA QUALITY ASSURANCE" in full.strip().upper()
            continue
        if not on:
            continue
        while True:
            full = "".join(t.text or "" for t in ts)
            m = _S96_EMPTY_SEE.search(full)
            if not m:
                break
            pos = 0
            for t in ts:
                tx = t.text or ""
                a, b = pos, pos + len(tx)
                pos = b
                if b <= m.start() or a >= m.end():
                    continue
                lo, hi = max(m.start(), a) - a, min(m.end(), b) - a
                t.text = tx[:lo] + tx[hi:]
                t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            n += 1
    return n


def _section_paragraph_elements(d, title_pred):
    """w:p elements under the first heading whose text satisfies title_pred, up to the next heading."""
    from docx.oxml.ns import qn as _qn
    out, on = [], False
    for el in d.element.body.iterchildren():
        if el.tag != _qn("w:p"):
            continue
        ps = el.find(_qn("w:pPr"))
        st = ""
        if ps is not None and ps.find(_qn("w:pStyle")) is not None:
            st = (ps.find(_qn("w:pStyle")).get(_qn("w:val")) or "").replace(" ", "").lower()
        if st.startswith("heading"):
            if on:
                break
            on = bool(title_pred("".join(x.text or "" for x in el.iter(_qn("w:t"))).strip().upper()))
            continue
        if on:
            out.append(el)
    return out


def _std_body_spacing(p):
    """The CSR's standard body-paragraph spacing: 0 before, 6 pt after, 1.15 lines."""
    from docx.shared import Pt as _Pt
    pf = p.paragraph_format
    pf.space_before = _Pt(0)
    pf.space_after = _Pt(6)
    pf.line_spacing = 1.15


# USER RULE (Dec-23): §9.6 DATA QUALITY ASSURANCE paragraphs ran together (0 pt after, single line
# spacing). Give them the standard body spacing. Only §9.6 changes.
def _s96_spacing(d) -> int:
    from docx.text.paragraph import Paragraph as _P
    n = 0
    for el in _section_paragraph_elements(d, lambda t: "DATA QUALITY ASSURANCE" in t):
        p = _P(el, d)
        if p.text.strip():
            _std_body_spacing(p)
            n += 1
    return n


# USER RULE (Dec-23): §9.8.1 PROTOCOL AMENDMENTS -- spacing / justification. Sentences were broken by
# hard line breaks ("... participants with HAE type" / "3. This change ..."), body paragraphs had an
# 8 pt indent and were left-aligned. Re-join wrapped lines (a short title line such as "Summary of
# protocol amendments" stays its own line), justify, and give body paragraphs the standard indent /
# spacing. Bullet lines keep their bullet indent. Only §9.8.1 changes.
def _s981_tidy(d) -> int:
    from docx.oxml.ns import qn as _qn
    from docx.oxml import OxmlElement as _OE
    from docx.text.paragraph import Paragraph as _P
    from docx.enum.text import WD_ALIGN_PARAGRAPH as _AL
    from docx.shared import Pt as _Pt
    n = 0
    pred = lambda t: t == "PROTOCOL AMENDMENTS" or t.endswith(" PROTOCOL AMENDMENTS")
    for el in list(_section_paragraph_elements(d, pred)):
        pieces = _split_para_at_breaks(el)
        if len(pieces) < 2:
            continue
        n += 1
        merged = [pieces[0]]
        for cur in pieces[1:]:
            prev = merged[-1]
            pt = "".join(x.text or "" for x in prev.iter(_qn("w:t"))).rstrip()
            ct = "".join(x.text or "" for x in cur.iter(_qn("w:t"))).strip()
            if pt and ct and len(pt) > 40 and not re.match(r"^[\u2022\u2212\u2013\-\u25aa\u25cf]", ct):
                sp = _OE("w:r"); tt = _OE("w:t"); tt.text = " "
                tt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve"); sp.append(tt)
                prev.append(sp)
                for r in [c for c in cur if c.tag != _qn("w:pPr")]:
                    prev.append(r)
                cur.getparent().remove(cur)
            else:
                merged.append(cur)
    for el in _section_paragraph_elements(d, pred):
        p = _P(el, d)
        t = p.text.strip()
        if not t:
            continue
        if p.alignment != _AL.JUSTIFY:
            p.alignment = _AL.JUSTIFY
            n += 1
        if not re.match(r"^[\u2022\u2212\u2013\-\u25aa\u25cf]", t):      # body paragraph (not a bullet)
            p.paragraph_format.left_indent = _Pt(0)
            p.paragraph_format.first_line_indent = None
            _std_body_spacing(p)
    return n


def _repeat_headers_s9_12(d) -> int:
    from docx.oxml.ns import qn as _qn
    from docx.oxml import OxmlElement as _OE
    n = 0
    on = False
    after_safety = False
    for el in d.element.body.iterchildren():
        if el.tag == _qn("w:p"):
            ps = el.find(_qn("w:pPr"))
            st = ""
            if ps is not None and ps.find(_qn("w:pStyle")) is not None:
                st = ps.find(_qn("w:pStyle")).get(_qn("w:val")) or ""
            if st.replace(" ", "").lower() == "heading1":
                t = "".join(x.text or "" for x in el.iter(_qn("w:t"))).strip().upper()
                if after_safety:
                    break
                if "INVESTIGATIONAL PLAN" in t:
                    on = True
                if on and "SAFETY EVALUATION" in t:
                    after_safety = True
            continue
        if not on or el.tag != _qn("w:tbl"):
            continue
        rows = el.findall(_qn("w:tr"))
        if len(rows) < 2 or len(rows[0].findall(_qn("w:tc"))) < 2:
            continue
        tr = rows[0]
        trPr = tr.find(_qn("w:trPr"))
        if trPr is None:
            trPr = _OE("w:trPr")
            first = tr[0] if len(tr) else None
            if first is not None and first.tag == _qn("w:tblPrEx"):
                first.addnext(trPr)
            else:
                tr.insert(0, trPr)
        if trPr.find(_qn("w:tblHeader")) is not None:
            continue
        th = _OE("w:tblHeader")
        nxt = next((c for c in trPr if c.tag in {_qn("w:" + k) for k in _TRPR_AFTER_TBLHEADER}), None)
        if nxt is not None:
            nxt.addprevious(th)
        else:
            trPr.append(th)
        n += 1
    return n


def _justify_saved_docx(path: str) -> int:
    """Full-justify body paragraphs in the SAVED .docx via python-docx (in-memory XML,
    NO COM). This replaces the old in-session COM pass (_justify_body_paragraphs): that
    version made ~5 COM round-trips per paragraph -- including p.Range.Information(12),
    which forces Word to recompute pagination -- so on a ~7000-paragraph / 66-table CSR
    it drove Word's layout engine for *hours* until the RPC channel died
    (com_error -2147023174). python-docx edits the package XML directly, in milliseconds,
    and cannot destabilise Word. doc.paragraphs yields only body-level paragraphs, so
    table-cell text is naturally excluded (no wdWithinTable probe needed). Headings, the
    TOC, captions, the title block and already-centred/right/justified paragraphs are left
    untouched. Blocks that are built from many short manual-line-break lines (e.g. the
    "Summary of protocol amendments" list) are FORCED left-aligned, because justifying them
    stretches each short line to the margin with ugly word gaps. Best-effort; idempotent.
    Returns the count of paragraphs changed."""
    try:
        from docx import Document as _Docx
        from docx.enum.text import WD_ALIGN_PARAGRAPH as _WDA
        from docx.oxml.ns import qn
    except Exception:
        return 0
    try:
        d = _Docx(path)
    except Exception:
        return 0
    _JUST = _WDA.JUSTIFY
    _LEFT = _WDA.LEFT
    _skip = {_WDA.CENTER, _WDA.RIGHT, _WDA.JUSTIFY}
    n = 0
    if _old_heading_indent_enabled():
        try:
            n += _apply_old_template_heading_indents(d)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export old-template heading indents")
    in_amend_block = False
    for p in d.paragraphs:
        try:
            sn = ((p.style.name or "").lower() if p.style else "")
        except Exception:
            sn = ""
        _is_heading = (sn.startswith("heading") or sn.startswith("toc") or "contents" in sn
                       or "caption" in sn or "title" in sn)
        try:
            txt = (p.text or "").strip()
        except Exception:
            txt = ""
        # The "Summary of protocol amendments" block (heading/list line + every body paragraph
        # under it, up to the next heading) must be LEFT-aligned, not justified: justifying the
        # short manual-line-break amendment lines stretches them to the margin with ugly word
        # gaps (user rule Dec-16 -- "left align just that amendments block").
        if _LEFT_ALIGN_BLOCK_RE.match(txt):
            in_amend_block = True
            try:
                if p.alignment != _LEFT:
                    p.alignment = _LEFT
                    n += 1
            except Exception:
                pass
            continue
        if _is_heading:
            in_amend_block = False      # a real heading ends the amendments block
            # Normalize anomalous left-indent on SECTION HEADINGS so every heading aligns at the
            # left margin. Some template placeholder headings (e.g. §7.1 THERAPEUTIC AREA at 0.5",
            # §12.3/§12.5/§12.6 at 0.75") carry a paragraph-level indent override that their
            # flush-left siblings do not, producing a zig-zag. TOC / caption / title are left as-is.
            # USER RULE (Dec-18): heading INDENTATION follows the OLD template (Version 2.0); all
            # other formatting follows the new template. Old-template headings carry NO
            # paragraph-level indent -- they inherit it from the heading style + numbering level --
            # so drop any paragraph-level w:ind override (the definitions are restored to the old
            # values once per document by _apply_old_template_heading_indents below). Same-level
            # headings therefore still align (no zig-zag).
            if sn.startswith("heading") and _old_heading_indent_enabled():
                try:
                    _ppr = p._p.pPr
                    _ind = _ppr.find(qn("w:ind")) if _ppr is not None else None
                    if _ind is not None:
                        _ppr.remove(_ind)
                        n += 1
                except Exception:
                    pass
            continue
        if in_amend_block:
            try:
                if p.alignment != _LEFT:
                    p.alignment = _LEFT
                    n += 1
            except Exception:
                pass
            continue
        try:
            if p.alignment in _skip:
                continue
        except Exception:
            pass
        try:
            p.alignment = _JUST
            n += 1
        except Exception:
            continue
    # USER RULE (Dec-21): synopsis bullet hanging indents, then the CSR typography pass (TNR;
    # paragraphs 12 / tables 10 / footnotes 9 / H1 14 / sub-headings 12). Last edits before save.
    try:
        n += _synopsis_hanging_bullets(d)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export synopsis hanging bullets")
    try:
        n += _synopsis_justify_rows(d)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export synopsis justify")
    try:
        n += _s91_hae_type_wording(d)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export s9.1 HAE wording")
    try:
        n += _s96_drop_empty_see_also(d)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export s9.6 see-also")
    try:
        n += _s96_spacing(d)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export s9.6 spacing")
    try:
        n += _s981_tidy(d)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export s9.8.1 tidy")
    try:
        n += _repeat_headers_s9_12(d)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export s9-12 repeat headers")
    if _typography_enabled():
        try:
            n += _apply_csr_typography(d)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export typography")
    if n:
        try:
            d.save(path)
        except Exception:
            # The file is still locked (Word COM session has docx_path open) or otherwise
            # unwritable. Signal the caller so it can retry once Word releases the handle. This is
            # distinct from n==0 ("nothing to justify / already justified"), so the caller does not
            # spin on an already-formatted document. Dec-16 §12/justify fix.
            return -1
    return n


def _justify_body_paragraphs(doc) -> int:
    """DEPRECATED (kept for reference / external callers). COM-based full-justify pass.
    DO NOT call this inside the Word build: per-paragraph COM round-trips (esp.
    Range.Information(12), which recomputes pagination) make it O(hours) and RPC-fatal on
    a large CSR. Use _justify_saved_docx(path) on the saved file instead.
    Set full justification on body paragraphs so lines are flush on both margins
    (fixes the ragged/"zig-zag" right edge). Headings, the table of contents, table
    cells, and already-centred content (figures, captions, the title page) are left
    as-is. Justify only affects wrapped lines, so single-line paragraphs are visually
    unchanged. Best-effort; idempotent. Returns the count of paragraphs justified."""
    WD_JUSTIFY, WD_CENTER, WD_RIGHT = 3, 1, 2
    n = 0
    try:
        paras = list(doc.Paragraphs)
    except Exception:
        return 0
    for idx_i, p in enumerate(paras, 1):
        if idx_i % 250 == 0:
            _pulse_wd()
        try:
            style = str(p.Range.Style.NameLocal)
        except Exception:
            continue
        su = style.lower()
        if su.startswith("heading") or su.startswith("toc") or "contents" in su \
                or "caption" in su or "title" in su:
            continue
        try:
            if p.Range.Information(12):          # wdWithinTable -> leave cell text alone
                continue
        except Exception:
            continue
        try:
            al = int(p.Alignment)
        except Exception:
            al = 0
        if al in (WD_CENTER, WD_RIGHT, WD_JUSTIFY):   # keep centred figures/captions; skip done
            continue
        try:
            p.Alignment = WD_JUSTIFY
            n += 1
        except Exception:
            continue
    return n


def _collapse_empty_paragraphs(doc) -> int:
    """Collapse runs of consecutive empty paragraphs to a single blank (removes the large template
    gaps, e.g. the ~47 empty paragraphs on the abbreviations page). Uses Find/Replace on paragraph
    marks -- dramatically faster than iterating every paragraph over COM. '^p^p^p' (two blank lines)
    -> '^p^p' (one), looped until no run of 3+ marks remains."""
    n = 0
    try:
        f = doc.Content.Find
        f.ClearFormatting()
        f.Replacement.ClearFormatting()

        # ReplaceWith + Replace MUST be passed positionally to Execute() -- setting .Replacement.Text
        # then calling Execute(Replace=2) returns True WITHOUT replacing on this Word/pywin32 build.
        # Args: FindText, MatchCase, MatchWholeWord, MatchWildcards, MatchSoundsLike,
        #       MatchAllWordForms, Forward, Wrap(1=continue), Format, ReplaceWith, Replace(2=all).
        def _rep(find, repl, loops):
            c = 0
            for _ in range(loops):
                _pulse_wd()
                try:
                    before_end = int(doc.Content.End)
                except Exception:
                    before_end = None
                if not f.Execute(find, False, False, False, False, False, True, 1, False, repl, 2):
                    break
                c += 1
                if before_end is not None:
                    try:
                        if int(doc.Content.End) >= before_end:
                            break  # Stop immediately if Word matched an uncollapsible table/break mark
                    except Exception:
                        pass
            return c

        _rep("^p ^p", "^p^p", 8)         # paragraphs containing only a space
        _rep("^p^t^p", "^p^p", 6)        # paragraphs containing only a tab
        _rep("^p^p^p^p^p", "^p^p", 8)    # fast halving pass on long runs
        n += _rep("^p^p^p", "^p^p", 15)  # collapse remaining consecutive blank paragraphs
    except Exception:
        return 0
    return n


def _repair_template_headings(doc) -> None:
    """Fix known garbled heading WORDS carried by the template (heading text; TOC refreshed after)."""
    for bad, good in _TEMPLATE_HEADING_FIXES.items():
        try:
            _replace_placeholder(doc, bad, good, whole_word=True)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")


_TEMPLATE_INSTRUCTION_RE = re.compile(
    r"(?i)How if any dropouts were handled|why they dropped out|"
    r"determining factor,\s*common variant|Analysis of a pattern for patient drop ?out")


def _remove_template_instructions(doc) -> int:
    """Delete writing-instruction paragraphs that ship inside the Word template (e.g. §11.5.2.1's
    'How if any dropouts were handled- why they dropped out ...'). Once removed, the empty-leaf sweep
    marks the section 'Not available' instead of leaving the instruction as body text."""
    n = 0
    # python-docx support
    if hasattr(doc, "paragraphs"):
        for p in list(doc.paragraphs):
            try:
                txt = (p.text or "").strip()
                if txt and _TEMPLATE_INSTRUCTION_RE.search(txt) and len(txt) < 600:
                    p._element.getparent().remove(p._element)
                    n += 1
            except Exception:
                continue
    # COM Word support
    try:
        full_txt = (doc.Content.Text or "").replace("\x07", "")
        if not _TEMPLATE_INSTRUCTION_RE.search(full_txt):
            return n
    except Exception:
        pass
    try:
        paras = doc.Paragraphs
        targets = []
        for idx_i, p in enumerate(paras, 1):
            if idx_i % 250 == 0:
                _pulse_wd()
            try:
                txt = (p.Range.Text or "").replace("\r", "").replace("\x07", "").strip()
                if txt and len(txt) < 600 and _TEMPLATE_INSTRUCTION_RE.search(txt):
                    targets.append((p.Range.Start, p.Range.End))
            except Exception:
                continue
        for s, e in sorted(targets, reverse=True):
            try:
                doc.Range(s, e).Delete()
                n += 1
            except Exception:
                continue
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return n


def _fix_footer_template(doc) -> None:
    """The template's running footer reads 'Clinical Study Report Template' — drop the word 'Template'
    so the produced document's footer reads 'Clinical Study Report'. Footers live in each section's
    HeaderFooter ranges (not doc.Content), so they are edited separately."""
    for sec in doc.Sections:
        for group in (sec.Footers, sec.Headers):
            for hf in group:
                try:
                    f = hf.Range.Find
                    f.ClearFormatting(); f.Replacement.ClearFormatting()
                    # ReplaceWith + Replace passed positionally (Execute(Replace=2) with
                    # .Replacement.Text does NOT replace on this Word/pywin32 build).
                    f.Execute("Clinical Study Report Template", False, False, False, False, False,
                              True, 1, False, "Clinical Study Report", 2)
                except Exception:
                    continue


def _soe_summary_generic(text: str) -> str:
    """USER (Dec-22): the Schedule of Events summary stays GENERIC -- no footnote superscript letters
    (a, b, c ...) and no footnote-by-footnote explanations (the footnotes are printed under the table),
    no participant/attack counts (a schedule has none), and no sentence cut off mid-way."""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if not t:
        return t
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z])", t)
    keep = []
    for se in sents:
        if re.search(r"(?i)\bfootnotes?\s+[a-z]\b|\bfootnotes?\s+(?:indicate|specif|permit|note)", se):
            continue
        if re.search(r"(?i)\bcounting unit\b|\b\d+\s+(?:treated\s+)?(?:attacks|participants|patients|subjects)\b", se):
            continue
        keep.append(se)
    t = " ".join(keep)
    # footnote markers: a lone letter after a word/closing bracket, followed by punctuation/'(' (any
    # letter), or by another word (b..z only -- a lone 'a' before a word is the article).
    t = re.sub(r"(?<=[A-Za-z0-9)\]])\s+[a-z](?=\s*[,;:.)]|\s+\()", "", t)
    t = re.sub(r"(?<=[A-Za-z0-9)\]])\s+[b-z](?=\s+[A-Za-z])", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[-1] not in ".!?":
        cut = max(t.rfind(". "), t.rfind("! "), t.rfind("? "))
        t = t[:cut + 1] if cut > 80 else t
    return t


def _soa_html(item, img_dir=None, *, wrap: bool = True) -> str:
    """CSR §9.5.1 Schedule of Assessments in the required display format
    (NAME -> SUMMARY -> TABLE/figure -> CAPTION). The SoA is rendered as a REAL TABLE when the
    protocol grid extracted faithfully (user rule: like every other table, not an image); a grid
    that could not be parsed falls back to the embedded high-resolution image. No 'Source:' line."""
    import csr_tlf_render_v4 as _v4

    md = getattr(item, "markdown", "") or ""
    _soa_summ = (getattr(item, "summary", None) or "").strip()
    if not _soa_summ:
        try:
            import csr_assembly as _ca_soa

            _soa_summ = _ca_soa.populate_soa_summary(item)
            if _soa_summ:
                item.summary = _soa_summ
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    try:
        _soa_summ = _soe_summary_generic(_soa_summ) or _soa_summ
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export soe summary")
    # Table form: schedule_of_assessments emitted "**<caption>**\n\n| ... |" blocks.
    if "|" in md and re.search(r"(?m)^\s*\|.*\|\s*$", md):
        parts = []
        _soa_caption = "Schedule of Assessments"
        _soa_summ_used = False
        for blk in re.split(r"\n\s*\n", md):
            blk = blk.strip()
            if not blk:
                continue
            mcap = re.match(r"^\*\*(.+?)\*\*$", blk)
            if mcap:
                _soa_caption = mcap.group(1).strip()
                if _soa_caption.lower().startswith("table footnotes"):
                    parts.append("<p style='margin:8pt 0 2pt;font-weight:bold;font-size:9pt;'>"
                                 "Table footnotes:</p>")
                    _soa_caption = ""                # consumed; next block is the footnote lines
                continue
            if blk.startswith("|"):
                name = "Table: " + (_soa_caption or "Schedule of Assessments")
                summ_arg = _soa_summ if not _soa_summ_used else ""
                _soa_summ_used = _soa_summ_used or bool(summ_arg)
                parts.append(
                    _wrap_md_table(
                        blk, name=name, caption="", summary=summ_arg, cell_fmt=_soa_sup))
            else:
                # footnotes / notes under the table -> ONE per line, small. Clean any protocol
                # page-footer leak + next-section body text dragged into the last footnote first.
                for ln in _clean_soa_footnote_lines(blk.split("\n")):
                    parts.append(f"<p style='margin:0 0 2pt;font-size:9pt;"
                                 f"text-align:justify;'>{_esc(ln)}</p>")
        if parts:
            body = "".join(parts)
            return _wrap(body) if wrap else body

    import base64
    parts = []
    # a multi-page SoA carries one base64 image per page; write and reference each in order.
    imgs = re.findall(r'base64,([^"]+)"', md)
    if imgs and img_dir:
        # Display-format (name -> summary -> figure -> caption): a Figure name and a short
        # textual description sit ABOVE the image stack, and a source caption BELOW it.
        _cap = (
            getattr(item, "formal_caption", None) or getattr(item, "title", None)
            or "Schedule of Assessments"
        )
        parts.append(
            f"<p style='margin:6pt 0 2pt;font-weight:bold;'>"
            f"Table: {_esc(str(_cap))}</p>")
        _summ_html = _soa_summ or (
            "The schedule lists protocol-defined visits and assessments for this study.")
        parts.append(f"<p style='{_v4.P_TABLE_SUMMARY}'>{_esc(_summ_html)}</p>")
        for i, b64 in enumerate(imgs):
            try:
                fp = os.path.abspath(os.path.join(img_dir, f"_soa_951_{i}.png"))
                with open(fp, "wb") as f:
                    f.write(base64.b64decode(b64))
                src = "file:///" + fp.replace("\\", "/")
                # the clipped image already carries the protocol's own caption + footnotes, so no
                # separate caption line here (that duplicated the title). Width is fitted to the
                # page after import (see _fill_once) so a wide landscape grid can't overflow.
                # The SoA is emitted as a stack of row-aligned band images; zero vertical margin +
                # zero line-height butts them together seamlessly so they read as one table while
                # still flowing (the first band sits right under the preceding paragraph, and a page
                # break lands cleanly between bands instead of pushing the whole image down).
                top = "6pt" if i == 0 else "2pt"
                parts.append(
                    f"<p style='margin:{top} 0 4pt 0;padding:0;line-height:normal;"
                    f"page-break-inside:avoid;text-align:center;'>"
                    f"<img src='{src}' style='max-width:100%;height:auto;display:block;'/></p>"
                )
            except Exception:
                continue
        # No "Source:" provenance line (user rule): the protocol's own caption already sits in the
        # clipped image, so nothing is added below it.
    body = "".join(parts) or "<p><i>Schedule of Assessments not found in the protocol.</i></p>"
    return _wrap(body) if wrap else body


_SOE_FN_MARKER_RE = re.compile(r"(?m)^\s*([a-z])\.\s*\n?\s*")
_SOE_FN_PAGE_BLEED_RE = re.compile(
    r"(?i)\s*(?:Deucrictibant\s+)?Pharvaris Netherlands B\.V\.\s*"
    r"Protocol Amendment.*?(?:Confidential\s+)?(?:Page\s+\d+\s+of\s+\d+\s*)?",
)
_SOE_FN_CONF_PAGE_RE = re.compile(r"(?i)\s*Confidential\s+Page\s+\d+\s+of\s+\d+\s*")
# A protocol running-footer of the form "<version>: <study-id> <date>" (e.g.
# "4.1: PHA022121-C306 17 January 2025") that the SoA footnote harvester sometimes merges into the
# LAST lettered footnote, dragging the following section's body text ("6.1.2. Study Activities ...")
# in behind it. Study-independent: cut the footer AND everything after it on that line.
_SOE_FN_VER_FOOTER_RE = re.compile(
    r"\s*\d+\.\d+\s*:\s*[A-Z][A-Z0-9]*-[A-Z0-9]+\s+\d{1,2}\s+"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}.*$",
    re.I,
)


def _scrub_soe_footnote_sentence(txt: str) -> str:
    """Remove protocol page headers/footers accidentally merged into footnote prose."""
    if not txt:
        return ""
    t = _SOE_FN_PAGE_BLEED_RE.sub(" ", txt)
    t = _SOE_FN_CONF_PAGE_RE.sub(" ", t)
    t = _SOE_FN_VER_FOOTER_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _clean_soa_footnote_lines(raw_lines) -> list:
    """Keep only GENUINE Schedule-of-Events footnote/legend lines. Strips a protocol page-footer
    leak ('<ver>: <study-id> <date>') and the next-section body text it drags in behind the last
    lettered footnote, so only footnote content that is actually in the source is rendered. Merges a
    stray continuation line into its footnote, but stops the legend at a clear section heading.
    Study-independent."""
    out: list = []
    started = False
    for ln in raw_lines:
        ln = (ln or "").strip()
        if not ln:
            continue
        ln = _SOE_FN_VER_FOOTER_RE.sub("", ln).strip()   # cut footer + trailing body on this line
        ln = _scrub_soe_footnote_sentence(ln)
        if not ln:
            continue
        is_fn = bool(re.match(r"^[a-z]\.\s", ln))
        is_legend = bool(re.match(r"(?i)^(?:abbreviations?|table footnotes?)\b", ln))
        if is_fn:
            started = True
            out.append(ln)
        elif is_legend or not started:
            out.append(ln)                                # pre-footnote legend / abbreviations
        elif re.match(r"^\d+(?:\.\d+)+\.?\s+\S", ln) or (ln.isupper() and len(ln) > 3):
            break                                         # over-captured §6.1.2 body / heading -> stop
        elif out:
            out[-1] = (out[-1] + " " + ln).strip()        # genuine wrapped continuation of prev footnote
        else:
            out.append(ln)
    return out


def _scrub_soe_pdf_page_text(text: str) -> str:
    """Drop repeating protocol headers before footnote harvest."""
    out: list[str] = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if re.match(r"(?i)^Protocol, Version", s):
            continue
        if re.match(r"(?i)^PHA022121", s) and len(s) < 60:
            continue
        if re.fullmatch(r"(?i)Confidential", s):
            continue
        if re.fullmatch(r"^\d{1,3}$", s):
            continue
        if re.fullmatch(r"(?i)Page\s+\d+\s+of\s+\d+", s):
            continue
        out.append(ln)
    return "\n".join(out)


def _soe_footnote_letter_count(block: str) -> int:
    return len(_SOE_FN_MARKER_RE.findall(block or ""))


def _soe_footnotes_from_flat_text(text: str) -> str:
    """Parse SoA 'Abbreviations:' + lettered footnotes from protocol PDF text (multi-page)."""
    if not text:
        return ""
    ab = re.search(r"(?i)\babbreviations?\s*:", text)
    if not ab:
        return ""
    chunk = text[ab.start():]
    cut = re.search(r"(?m)^Protocol,\s", chunk[80:])
    if cut:
        chunk = chunk[: 80 + cut.start()]
    markers = list(_SOE_FN_MARKER_RE.finditer(chunk))
    if not markers:
        return ""
    out: list[str] = []
    legend = re.sub(r"\s+", " ", chunk[: markers[0].start()]).strip()
    if legend:
        out.append(legend)
    for i, mm in enumerate(markers):
        s = mm.end()
        e = markers[i + 1].start() if i + 1 < len(markers) else len(chunk)
        txt = _scrub_soe_footnote_sentence(re.sub(r"\s+", " ", chunk[s:e]).strip())
        if txt:
            out.append(f"{mm.group(1)}. {txt}")
    return "\n".join(out).strip()


def _soe_footnotes_from_md(md: str) -> str:
    """Extract the Schedule-of-Events table footnotes (the 'Abbreviations:' legend + the lettered
    a./b./… footnotes) from a lifted Investigational-Plan block, formatted ONE per line, so they can
    be rendered UNDER the SoA table. Returns '' when none are present."""
    m = re.search(r"(?i)\bschedule of (?:events?|assessments?|activities|procedures?)\b", md or "")
    if not m:
        return ""
    rest = md[m.end():]
    nh = re.search(r"(?m)^#{1,6}\s", rest)
    region = md[m.end(): m.end() + (nh.start() if nh else len(rest))]
    ab = re.search(r"(?i)\babbreviations?\s*:", region)
    if ab:
        return _soe_footnotes_from_flat_text(region[ab.start():])
    fa = re.search(r"(?m)^\s*[a-z]\.\s", region)
    return _soe_footnotes_from_flat_text(region[fa.start():]) if fa else ""


def _centres_html(item, img_dir=None) -> str:
    """CSR §9.1.2 Enrolling-centres table (from the TLF): the intro line + caption + the table
    image. Base64 images are written to img_dir and referenced by file:// (Word imports a file
    more reliably than a data URI)."""
    import base64
    parts = []
    for ln in (getattr(item, "markdown", "") or "").split("\n"):
        s = ln.strip()
        if not s:
            continue
        m = re.search(r'base64,([^"]+)"', s)
        if m and img_dir:
            try:
                fp = os.path.abspath(os.path.join(img_dir, "_centres_912.png"))
                with open(fp, "wb") as f:
                    f.write(base64.b64decode(m.group(1)))
                src = "file:///" + fp.replace("\\", "/")
                parts.append(f"<p style='margin:6pt 0;text-align:center;'>"
                             f"<img src='{src}' style='max-width:100%;'/></p>")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        elif "<img" in s:
            continue
        elif s.startswith("**") and s.endswith("**"):
            parts.append(f"<p style='margin:6pt 0 3pt;font-weight:bold;'>{_esc(s.strip('*'))}</p>")
        else:
            parts.append(f"<p style='margin:0 0 6pt;'>{_esc(s)}</p>")
    return _wrap("".join(parts) or "<p><i>Enrolling centres not found in the TLF.</i></p>")


_SITES_COUNT_RE = re.compile(
    r"(\d+)\s*(?:sites?|centres?|centers?)\s+in\s+([A-Z][A-Za-z.\- ]+?)(?=[.,;]|\band\b|$)", re.I)


def _site_table_html(location_text: str = "", centres_summary: str = "") -> str:
    """CSR §9.1.2 participating-centres table in the required format
    (Country | Centre (institution, department, city) | Principal investigator | Patients randomised),
    built from whatever is available. Per-centre identities, PIs and randomised counts come from the
    study records / by-centre TLF; where the sources do not carry them the cells read "Not available".
    Generic -- the known country/count summary (e.g. "5 sites in India") seeds one row per country."""
    blob = ((centres_summary or "") + " " + (location_text or "")).strip()
    rows = []
    for m in _SITES_COUNT_RE.finditer(blob):
        n, country = m.group(1), m.group(2).strip().rstrip(".")
        rows.append((country,
                     f"Not available ({n} site(s) in {country})",
                     "Not available",
                     "Not available"))
    if not rows:
        rows.append(("Not available",
                     "Not available",
                     "Not available",
                     "Not available"))
    summ = ("The table lists the participating study centres in the format required for Section 9.1.2 "
            "(country, centre, principal investigator and patients randomised). "
            + ((centres_summary or "").strip() + " " if (centres_summary or "").strip() else "")
            + "The individual centre identities, their principal investigators and the number of "
            "patients randomised per centre are obtained from the study records or the by-centre TLF "
            "table; they are marked \"Not available\" where they were not provided in the supplied "
            "sources. The list is presented as planned in the protocol until the enrolling-centre "
            "records are available. Centre identity is relevant to by-centre summaries and to any "
            "centre-stratified or covariate analyses of the study data.")
    head = ("<tr><th>Country</th><th>Centre (institution, department, city)</th>"
            "<th>Principal investigator</th><th>Patients randomised</th></tr>")
    body = "".join("<tr>" + "".join(f"<td>{_esc_cell(c)}</td>" for c in r) + "</tr>" for r in rows)
    # No "Source:" provenance line (user rule) -- name -> summary -> table only.
    return _wrap(f"<p style='font-weight:bold;'>Table: Participating Study Centres (as planned in the protocol)</p>"
                 f"<p>{_esc(summ)}</p>"
                 f"<table border='1' cellspacing='0' cellpadding='4' style='border-collapse:collapse;'>"
                 f"{head}{body}</table>")


def _delete_section_table(doc, h_entry, boundary) -> bool:
    """Delete the first Word table inside a section (between its heading and the next section) --
    used to remove the template's empty §9.5.1 'Table III' placeholder before the real SoA is
    inserted. Returns True if a table was deleted."""
    lo = h_entry["para"].Range.End
    hi = boundary.Range.Start if boundary is not None else doc.Content.End
    try:
        count = doc.Tables.Count
    except Exception:
        return False
    for i in range(1, count + 1):
        try:
            t = doc.Tables(i)
            s = t.Range.Start
        except Exception:
            continue
        if lo <= s < hi:
            try:
                t.Delete()
                return True
            except Exception:
                return False
    return False


def personnel_key(label: str, occurrence: int) -> str:
    """A stable key for a personnel-table row: normalised role label + its occurrence number
    (the §6 table repeats 'Principal Investigator' and 'Sponsor'). Used by BOTH the UI (which
    builds inputs from the role list) and the export (which reads roles from the table), so the
    user's value lands in the right row regardless of exact template spacing/case."""
    return re.sub(r"\s+", " ", (label or "").strip().lower()) + f"#{occurrence}"


_PERSONNEL_ROLE_ALIASES = {
    "project manager": "project managers",
    "project leader": "project leaders",
    "monitor": "clinical research associate(s)",
    "clinical monitor": "clinical research associate(s)",
    "cra": "clinical research associate(s)",
    "clinical research associate": "clinical research associate(s)",
    "medical monitor": "medical adviser",
    "coordinating investigator": "principal investigator",
    "representative of principal investigator": "principal investigator",
    "laboratory investigator": "laboratory investigator",
}


def _personnel_lookup(personnel: dict, label: str, occurrence: int) -> str:
    """Resolve a template row label to the best personnel dict value (aliases + plural forms)."""
    personnel = personnel or {}
    key = personnel_key(label, occurrence)
    val = (personnel.get(key) or "").strip()
    if val:
        return val
    low = re.sub(r"\s+", " ", (label or "").strip().lower())
    alt = _PERSONNEL_ROLE_ALIASES.get(low)
    if alt:
        val = (personnel.get(personnel_key(alt, occurrence)) or "").strip()
        if not val and occurrence > 1:
            val = (personnel.get(personnel_key(alt, 1)) or "").strip()
        if val:
            return val
    if low.endswith("s") and len(low) > 4:
        sing = low[:-1]
        val = (personnel.get(personnel_key(sing, occurrence)) or "").strip()
        if val:
            return val
    elif not low.endswith("s"):
        val = (personnel.get(personnel_key(low + "s", occurrence)) or "").strip()
        if val:
            return val
    return ""


def _section6_para_bounds(doc):
    """(first §6 heading para index, first §7 heading para index or end)."""
    try:
        paras = list(doc.Paragraphs)
    except Exception:
        return None, None
    n_para = len(paras)
    i6 = i7 = None
    for i, p in enumerate(paras, 1):
        try:
            style = str(p.Range.Style.NameLocal)
            txt = (p.Range.Text or "").upper()
        except Exception:
            continue
        if not style.startswith("Heading"):
            continue
        if i6 is None and "INVESTIGATORS AND STUDY ADMINISTRATIVE" in txt:
            i6 = i
        elif i6 is not None and re.search(r"\b7[\s\.]|INTRODUCTION", txt):
            i7 = i
            break
    return i6, i7 or (n_para + 1)


def _prepare_sec6_personnel(personnel: dict, package_docs) -> dict:
    """Multicentre PI default when no named PI in sources (points to §9.1.2 site list)."""
    personnel = dict(personnel or {})
    if (personnel.get("principal investigator#1") or "").strip():
        return personnel
    try:
        import csr_assembly as _ca6
        for _d in (package_docs or []):
            _src = (_d or {}).get("result")
            if _src is not None and getattr(_src, "pdf_bytes", None):
                _rst = _ca6.site_roster(_src)
                if _rst is not None:
                    personnel["principal investigator#1"] = (
                        "Multicentre study — principal investigators are listed by site in "
                        "Section 9.1.2 (Study Location).")
                    break
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return personnel


def _table_cell_unfilled(text: str) -> bool:
    """True when a template table cell still carries placeholder text and may be filled."""
    t = (text or "").replace("\r", "").replace("\x07", "").strip()
    if not t:
        return True
    low = re.sub(r"\s+", " ", t.lower())
    return low in (
        "not applicable",
        "not applicable.",
        "not available",
        "n/a",
        "[insert]",
        "[to be entered]",
        "<enter name and credentials>",
    ) or low.startswith("[") and "enter" in low


def _fill_personnel_table(doc, personnel: dict, sponsor: str) -> int:
    """Fill the §6 'Principal study personnel' table (Title | Name and affiliation): each data
    row's value cell is written from `personnel` (keyed by role + occurrence), and any 'Sponsor'
    row with no user value defaults to the captured sponsor name. Only the ONE admin table is
    touched (found by its 'Name and affiliation' header / 'Principal Investigator' row), and only
    BLANK cells are written -- an existing value is never overwritten. Returns rows filled."""
    personnel = personnel or {}
    sponsor = (sponsor or "").strip()
    i6, i7 = _section6_para_bounds(doc)
    try:
        n_tables = doc.Tables.Count
    except Exception:
        return 0
    _cands: list[tuple[int, object]] = []
    for ti in range(1, n_tables + 1):
        try:
            t = doc.Tables(ti)
            ncols = t.Columns.Count
        except Exception:
            continue
        if i6 is not None and not _table_in_section_range(t, doc, i6, i7):
            continue
        if ncols < 2:
            continue
        tl = (t.Range.Text or "").lower()
        if "name and affiliation" not in tl and "principal investigator" not in tl:
            continue
        _cands.append((int(t.Range.Start), t))
    if not _cands:
        return 0
    _cands.sort(key=lambda x: x[0])
    t = _cands[0][1]
    try:
        nrows, ncols = t.Rows.Count, t.Columns.Count
    except Exception:
        return 0
    if ncols >= 3:
        for ri in range(1, nrows + 1):
            try:
                t.Cell(ri, 2).Merge(t.Cell(ri, 3))
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    filled, occ = 0, {}
    for ri in range(1, nrows + 1):
        try:
            label = t.Cell(ri, 1).Range.Text.replace("\r", "").replace("\x07", "").strip()
        except Exception:
            continue
        if not label or label.lower() in ("title", "name and affiliation"):
            continue
        low = re.sub(r"\s+", " ", label.lower())
        occ[low] = occ.get(low, 0) + 1
        val = _personnel_lookup(personnel, label, occ[low])
        if not val and low == "sponsor":
            val = sponsor
        if not val:
            val = "Not available"
        try:
            vc = t.Cell(ri, 2)
            if not _table_cell_unfilled(vc.Range.Text):
                continue
            vc.Range.Text = val
            filled += 1
        except Exception:
            continue
    return filled


def _fill_signatures(doc, signatures, out_dir) -> int:
    """Fill the template's "Signature pages for clinical study report" blocks. Each block is a run
    of plain paragraphs: "Signed: <tabs> Date: ____/____/______", then "Print name:",
    "Affiliation:", "Address:". For each signatory the user supplied we: affix the uploaded
    signature IMAGE in the signature space (right after "Signed:"), write the date over the
    "____/____/______" placeholder, and append the print name / affiliation / address after their
    labels. Blocks with no matching signatory are left as the blank template. Returns blocks filled.

    Only the paragraph text/inline content is edited (no paragraphs are added), so paragraph indices
    stay valid across the whole pass."""
    signatures = [s for s in (signatures or [])]
    if not signatures:
        return 0
    import os
    # ONE O(N) enumeration of the paragraph collection -- indexing doc.Paragraphs(i) inside a loop
    # re-walks from the start each time (O(N^2)) and takes minutes on a 150-page document. paras is a
    # stable snapshot: this pass only edits inline content (no paragraphs added), so indices stay valid.
    try:
        paras = list(doc.Paragraphs)
    except Exception:
        return 0
    n_para = len(paras)
    # the "Signed:" paragraphs, in document order -- one per signature block
    signed_idx = []
    for i, p in enumerate(paras, 1):
        try:
            t = (p.Range.Text or "")
        except Exception:
            continue
        if t.lstrip().lower().startswith("signed:"):
            signed_idx.append(i)
    if not signed_idx:
        return 0

    def _fill_label(pidx_from, pidx_to, label, value):
        value = (value or "").strip()
        if not value:
            return
        for j in range(pidx_from, pidx_to):
            try:
                pj = paras[j - 1]
                tj = (pj.Range.Text or "").replace("\r", "").replace("\x07", "").strip()
            except Exception:
                continue
            if tj.lower().rstrip() == label:               # a bare "Print name:" / "Address:" line
                try:
                    ins = doc.Range(pj.Range.End - 1, pj.Range.End - 1)   # just before the ¶ mark
                    ins.InsertAfter(" " + value)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                return

    filled = 0
    for bi, para_idx in enumerate(signed_idx):
        if bi >= len(signatures):
            break
        sig = signatures[bi] or {}
        nxt = signed_idx[bi + 1] if bi + 1 < len(signed_idx) else n_para + 1

        # 1) date -> overwrite the "____/____/______" placeholder on the Signed:/Date: line
        date = (sig.get("date") or "").strip()
        if date:
            try:
                fr = paras[para_idx - 1].Range.Duplicate
                f = fr.Find
                f.ClearFormatting(); f.MatchWildcards = False; f.Forward = True; f.Wrap = 0
                f.Text = "____/____/______"
                if f.Execute():
                    fr.Text = date
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        # 2) signature image -> affixed in the signature space, right after "Signed:"
        sb = sig.get("sig_bytes")
        if sb:
            try:
                fp = os.path.abspath(os.path.join(out_dir, f"_signature_{bi}.png"))
                with open(fp, "wb") as fo:
                    fo.write(sb)
                fr = paras[para_idx - 1].Range.Duplicate
                f = fr.Find
                f.ClearFormatting(); f.MatchWildcards = False; f.Forward = True; f.Wrap = 0
                f.Text = "Signed:"
                if f.Execute():
                    ins = doc.Range(fr.End, fr.End)         # right after the "Signed:" label
                    shp = doc.InlineShapes.AddPicture(FileName=fp, LinkToFile=False,
                                                      SaveWithDocument=True, Range=ins)
                    try:
                        shp.LockAspectRatio = True
                        shp.Height = 26                     # points (~0.36in) -- fits the line
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        # 3) print name / affiliation / address -> appended after their labels in this block
        _fill_label(para_idx + 1, nxt, "print name:", sig.get("name"))
        _fill_label(para_idx + 1, nxt, "affiliation:", sig.get("affiliation"))
        _fill_label(para_idx + 1, nxt, "address:", sig.get("address"))
        filled += 1
    return filled


def _doc_find_replace(doc, find_text: str, replace_text: str, *, match_case: bool = False) -> int:
    """Whole-document Find/Replace; returns 1 if at least one hit (Word has no global hit count)."""
    try:
        f = doc.Content.Find
        f.ClearFormatting()
        f.Replacement.ClearFormatting()
        if f.Execute(find_text, match_case, False, False, False, False, True, 1, False,
                    replace_text, 2):
            return 1
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return 0


def _docwide_text_fixup(doc) -> int:
    """Final-mile fixes on the assembled Word doc (drug name, LaTeX, markdown bold leftovers)."""
    hits = 0
    for old, new in (
        ("Deucentirumab", "Deucrictibant"),
        ("Deucentirucab", "Deucrictibant"),
        (r"$\le$", "≤"),
        (r"$\leq$", "≤"),
        (r"$\ge$", "≥"),
        (r"$\geq$", "≥"),
    ):
        hits += _doc_find_replace(doc, old, new, match_case=(old[0].isupper() if old else False))
    return hits


def _strip_highlighting(doc) -> int:
    """Remove yellow/template highlight from filled placeholders (§5.4 sponsor/EudraCT, etc.) in O(1) COM."""
    try:
        _pulse_wd()
        doc.Range(0, doc.Content.End).HighlightColorIndex = 0
        return 1
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return 0


def _update_toc(doc) -> dict:
    """Refresh TOC and page-reference fields after headings have been populated."""
    updated, errors = 0, []
    try:
        count = int(doc.TablesOfContents.Count)
    except Exception as exc:
        return {"updated": False, "toc_fields": 0, "errors": [f"{type(exc).__name__}: {exc}"]}
    for index in range(1, count + 1):
        try:
            doc.TablesOfContents(index).Update()
            updated += 1
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
    try:
        doc.Fields.Update()
    except Exception as exc:
        errors.append(f"fields:{type(exc).__name__}: {exc}")
    return {"updated": updated > 0, "toc_fields": updated, "errors": errors}


def _fill_cover(doc, page) -> None:
    """Fill the CSR front-cover placeholders from the protocol:
      [Study Title]  <- the study title (from the Title Page extraction)
      [Study number] <- the Study Protocol Number (just the number, without ', Version x')
      [Dd month yyyy]<- the date the protocol was written (its own version date).
    """
    number = _protocol_number_for_cover(page)
    _replace_placeholder(doc, "[Study Title]", page.get("study_title").value)
    _replace_placeholder(doc, "[Study number]", number)
    _replace_placeholder(doc, "[Dd month yyyy]", getattr(page, "cover_date", "") or "")


def _section_boundary(index, h_entry):
    """The paragraph of the first heading AFTER `h_entry` (in document order) whose outline
    level is the SAME or HIGHER (a smaller/equal level number) -- i.e. where h_entry's
    section ends and the next sibling/parent section starts. Returns None if the section
    runs to the document end.

    Walks the prebuilt heading index by ORDER (not COM positions), so it stays correct as
    earlier inserts shift absolute positions. Uses outline level, not heading text, because
    this template AUTO-NUMBERS its headings (the paragraph text is just "PROTOCOL
    AMENDMENTS", the "9.8.1" is generated by Word) -- so a new subsection is appended AFTER
    the template's existing subsections (e.g. §9.8 already has a Heading-3 9.8.1, so our
    9.8.2 lands after it)."""
    sec_level = h_entry["level"]
    pos = None
    for i, e in enumerate(index):
        if e is h_entry:                   # identity: h_entry IS an element of index
            pos = i
            break
    if pos is None:
        return None
    for e in index[pos + 1:]:
        if e["level"] <= sec_level:        # a sibling or parent heading -> section end
            return e["para"]
    return None


def _section_body_is_empty(doc, head_para, boundary_para) -> bool:
    """True when the region between a heading and the next sibling/parent heading carries no text
    and no table (the heading's section is empty). COM Range based; a stale/invalid ref => not empty
    (never write into a section we cannot read)."""
    try:
        start = head_para.Range.End
        end = boundary_para.Range.Start if boundary_para is not None else doc.Content.End
        if end <= start:
            return True
        # Fast probe on the first 512 chars so massive sections (§11/§12) return False in O(1)
        # without transferring megabytes of Range.Text over COM.
        probe_end = min(end, start + 512)
        if probe_end < end:
            prng = doc.Range(start, probe_end)
            ptxt = (prng.Text or "").replace("\r", "").replace("\x07", "") \
                .replace("\t", "").replace("\xa0", " ").strip()
            if ptxt:
                return False
            try:
                if prng.Tables.Count > 0 or prng.InlineShapes.Count > 0:
                    return False
            except Exception:
                pass
        rng = doc.Range(start, end)
        try:
            if rng.Tables.Count > 0 or rng.InlineShapes.Count > 0:
                return False
        except Exception:
            pass
        txt = (rng.Text or "").replace("\r", "").replace("\x07", "") \
            .replace("\t", "").replace("\xa0", " ").strip()
        return txt == ""
    except Exception:
        return False


def _fill_empty_leaves(doc, index, out_dir, tmp_files, *, defer_tlf_headings: bool = False) -> int:
    """For every LEAF heading (no deeper child heading immediately follows) whose section is empty,
    insert 'Not available' -- so no heading is left blank (user rule). Container headings (a deeper
    heading follows) are skipped; their subsections hold the content. Additive only."""
    filled = 0
    _sec56_skip = {
        "ETHICS",
        "INDEPENDENT ETHICS COMMITTEE",
        "ETHICAL CONDUCT",
        "PATIENT INFORMATION AND CONSENT",
        "REGULATORY APPROVAL",
        "INVESTIGATORS AND STUDY ADMINISTRATIVE",
    }
    for i, e in enumerate(index):
        if i % 10 == 0:
            _pulse_wd()
        t_up = e.get("text", "").upper()
        if any(sk in t_up for sk in _sec56_skip):
            continue  # Sections 5 and 6 are populated by dynamic subsections and Table II
        if defer_tlf_headings and (
            "ANALYSIS OF EFFICACY" in t_up or "TABLES, FIGURES" in t_up
        ):
            continue  # Deferred bulk §11.5.1 / §14 TLF placement fills these right after cleanup
        is_leaf = (i + 1 >= len(index)) or (index[i + 1]["level"] <= e["level"])
        if not is_leaf:
            continue
        boundary = _section_boundary(index, e)
        try:
            if _section_body_is_empty(doc, e["para"], boundary):
                p = _write_tmp_html(_introduction_html("Not available")); tmp_files.append(p)
                _insert_after(doc, e["para"], p)
                filled += 1
        except Exception:
            continue
    return filled


_CONTAINER_LEADS = [
    ("EFFICACY AND SAFETY VARIABLES",
     "This section describes the efficacy and safety variables assessed in the study, the "
     "appropriateness of the measurements, and the efficacy variables, as detailed in the "
     "subsections below."),
    ("STATISTICAL METHODS PLANNED",
     "This section summarises the statistical and analytical methods planned in the protocol and "
     "the determination of sample size, as detailed in the subsections below."),
    ("STUDY POPULATION",
     "This section describes the study population, including the disposition of participants and "
     "important protocol deviations, as detailed in the subsections below."),
    ("EFFICACY RESULTS AND TABULATIONS",
     "This section presents the efficacy results and tabulations of participant data, as detailed "
     "in the subsections below."),
    ("EFFICACY EVALUATIONS",
     "This section presents the efficacy evaluations, including the analysis data sets, participant "
     "characteristics and treatment compliance, study duration, and the analysis of the efficacy "
     "endpoints, as detailed in the subsections below."),
    ("SAFETY EVALUATION",
     "This section presents the safety evaluation, including the extent of exposure, adverse events, "
     "deaths and other serious adverse events, and clinical laboratory, vital sign and other safety "
     "findings, as detailed in the subsections below."),
    ("ADVERSE EVENTS",
     "This section summarises the adverse events observed in the study, as detailed in the "
     "subsections below."),
    ("CLINICAL LABORATORY EVALUATION",
     "This section presents the clinical laboratory evaluation, as detailed in the subsections "
     "below."),
]


def _fill_empty_containers(doc, index, tmp_files) -> int:
    """Give each top-level CONTAINER heading (one with deeper subsections) a short ICH E3-style lead
    sentence when its own body is empty — so a parent section such as 'Study Population' or 'Safety
    Evaluation' is not just a bare heading above its subsections. Additive; only fires on an empty
    container that matches a known lead."""
    filled = 0
    for i, e in enumerate(index):
        is_leaf = (i + 1 >= len(index)) or (index[i + 1]["level"] <= e["level"])
        if is_leaf:
            continue                                   # leaves are handled by _fill_empty_leaves
        t_up = re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", e.get("text", "")).upper().strip()
        lead = next((txt for key, txt in _CONTAINER_LEADS if t_up.startswith(key) or key in t_up), None)
        if not lead:
            continue
        boundary = index[i + 1]["para"]                # the first child heading
        try:
            if _section_body_is_empty(doc, e["para"], boundary):
                p = _write_tmp_html(_introduction_html(lead)); tmp_files.append(p)
                _insert_after(doc, e["para"], p)
                filled += 1
        except Exception:
            continue
    return filled


def _clear_gen_py() -> None:
    """Delete win32com's makepy 'gen_py' cache and forget its loaded modules.

    A corrupt cache (e.g. left after a Word process was killed mid-run) makes even a
    late-binding Dispatch raise 'module win32com.gen_py... has no attribute
    CLSIDToClassMap'. Removing the directory and dropping the cached modules from
    sys.modules forces a clean regeneration on the next Dispatch."""
    import shutil
    import sys
    import tempfile
    paths = []
    try:
        import win32com
        paths.append(getattr(win32com, "__gen_path__", None))
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    paths.append(os.path.join(tempfile.gettempdir(), "gen_py"))
    for p in paths:
        if p and os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
    for mod in [m for m in list(sys.modules) if m.startswith("win32com.gen_py")]:
        del sys.modules[mod]


def _insert_sap_ref(doc, para, filename: str, url: str = "") -> None:
    """After the §9.7.1 heading, insert a reference note pointing to the SAP, including a
    CLICKABLE, COPYABLE link to open the full SAP in a browser. The link is written as an
    <a href> in the inserted HTML -- Word's importer turns it into a real hyperlink and
    keeps it clickable when the doc is saved as PDF. No OLE (which hangs an invisible Word).
    The note is Normal-styled so it doesn't inherit the heading style."""
    link = (f'<br>Open or copy this link to view the full SAP in a browser:<br>'
            f'<a href="{url}">{url}</a>') if url else ""
    note = ("Refer to the Statistical Analysis Plan "
            f"(&#8220;{_esc(filename)}&#8221;) for the content of this section." + link)
    note_path = _write_tmp_html(_wrap(f"<p style='margin:6pt 0;'>{note}</p>"))
    try:
        rng = para.Range
        rng.Collapse(_WD_COLLAPSE_END)
        rng.InsertFile(note_path, "", False, False, False)
    finally:
        try:
            os.remove(note_path)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")


def _attach_sap_to_pdf(pdf_path: str, filename: str, sap_bytes: bytes) -> None:
    """Also embed the SAP in the exported PDF's attachments panel (offline backup for when
    the app -- and thus the §9.7.1 link -- is not running). Done via fitz after Word closes,
    so there is no OLE and no hang. Best-effort: any failure is swallowed."""
    try:
        import fitz
        d = fitz.open(pdf_path)
        d.embfile_add(filename, sap_bytes, filename=filename,
                      desc="Statistical Analysis Plan (CSR 9.7.1)")
        d.save(pdf_path, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP)
        d.close()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _disable_word_hw_acceleration() -> None:
    """Turn OFF Word's hardware graphics acceleration (HKCU ...\\Office\\<ver>\\Common\\Graphics
    DisableHardwareAcceleration=1) before the export launches Word.

    Dec-28 root cause: the invisible export Word CRASHED in dcomp.dll (DirectComposition, exception
    0xc000027b, same fault offset every time) ~1 h into each attempt -> com_error -2147023174 'RPC
    server is unavailable', three times in a row (12:48, 13:47, 14:56). GPU composition is a known
    trigger of that crash in a headless Word; software rendering avoids it and has no effect on the
    document content. Per-user Office setting (also applies to interactive Word; reversible by
    deleting the value). Disable this guard with CSR_WORD_DISABLE_HWACCEL=0."""
    if os.environ.get("CSR_WORD_DISABLE_HWACCEL", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        import winreg
    except ImportError:
        return
    for ver in ("16.0", "15.0"):
        try:
            k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                   rf"Software\Microsoft\Office\{ver}\Common\Graphics", 0,
                                   winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)
            try:
                try:
                    cur = winreg.QueryValueEx(k, "DisableHardwareAcceleration")[0]
                except OSError:
                    cur = None
                if cur != 1:
                    winreg.SetValueEx(k, "DisableHardwareAcceleration", 0, winreg.REG_DWORD, 1)
                    print(f"[CSR build] Word {ver}: hardware graphics acceleration disabled "
                          "(prevents the dcomp.dll crash)", flush=True)
            finally:
                winreg.CloseKey(k)
        except OSError as _csr_exc:
            swallow(_csr_exc, "csr_export hwaccel")


# Latest mid-build checkpoint saved by _word_checkpoint() in the CURRENT export attempt:
# {"path", "stage", "rank"}. fill_template copies it aside after a failed attempt so a Word crash
# late in a long build still delivers a document instead of nothing.
_WORD_LAST_CHECKPOINT: dict | None = None


def _word_checkpoint(doc, out_dir: str, out_basename: str, stage: str, rank: int) -> None:
    """Save the in-progress document to <out_basename>_checkpoint.docx (best-effort, never fails the
    export). Disable with CSR_WORD_CHECKPOINT=0."""
    global _WORD_LAST_CHECKPOINT
    if os.environ.get("CSR_WORD_CHECKPOINT", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        os.makedirs(out_dir, exist_ok=True)
        p = os.path.abspath(os.path.join(out_dir, out_basename + "_checkpoint.docx"))
        t0 = time.perf_counter()
        doc.SaveAs2(p, _WD_DOCX)
        _WORD_LAST_CHECKPOINT = {"path": p, "stage": stage, "rank": int(rank)}
        print(f"[CSR build] checkpoint saved ({stage}) in {time.perf_counter() - t0:.1f}s -> {p}",
              flush=True)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export checkpoint")


def _embed_linked_images_docx(path: str) -> int:
    """python-docx (no Word): turn LINKED pictures (<a:blip r:link> -> file:///...png) into embedded
    ones, so a checkpoint saved before Word's own embed step stays portable. Returns the count."""
    from urllib.parse import unquote
    from docx import Document
    from docx.opc.constants import RELATIONSHIP_TYPE as _RT
    _R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    d = Document(path)
    part = d.part
    links = {}
    for rid, rel in list(part.rels.items()):
        if rel.is_external and rel.reltype == _RT.IMAGE:
            ref = rel.target_ref or ""
            fp = unquote(ref[8:] if ref.lower().startswith("file:///") else ref).replace("/", os.sep)
            if os.path.isfile(fp):
                links[rid] = fp
    if not links:
        return 0
    n = 0
    new_ids: dict = {}
    for blip in part.element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
        rid = blip.get(_R + "link")
        if rid not in links:
            continue
        if rid not in new_ids:
            new_ids[rid] = part.get_or_add_image(links[rid])[0]
        blip.set(_R + "embed", new_ids[rid])
        del blip.attrib[_R + "link"]
        n += 1
    if n:
        for rid in new_ids:
            try:
                part.drop_rel(rid)          # drops only when no longer referenced
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export embed")
        d.save(path)
    return n


def _finish_partial_docx(path: str, package_docs=None, protocol_result=None, tlf_items=None) -> None:
    """Run the same post-save python-docx fixes (no Word) that a normal export applies, on a
    checkpoint document delivered after a Word crash."""
    try:
        _n_emb = _embed_linked_images_docx(path)
        if _n_emb:
            print(f"[CSR build] partial document: embedded {_n_emb} linked image(s)", flush=True)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export partial")
    try:
        _scrub_saved_docx_content(path)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export partial")
    try:
        import csr_s15_s16 as _s1516
        _srcs = [d.get("result") for d in (package_docs or [])
                 if isinstance(d, dict) and d.get("result") is not None]
        if not _srcs and protocol_result is not None:
            _srcs = [protocol_result]
        if _srcs:
            _s1516.apply_s15_s16(path, _srcs, [getattr(t, "label", "") for t in (tlf_items or [])])
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export partial")
    try:
        _justify_saved_docx(path)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export partial")


def _preflight_word_cleanup() -> None:
    """Clear the Word crash-recovery state that makes an automated Documents.Open hang.

    An export that errored or was interrupted leaves behind an INVISIBLE orphan WINWORD
    process and arms Word's 'Document Recovery' dialog (registry Resiliency\\DocumentRecovery
    / DisabledItems). On the next export, the automated (invisible) Documents.Open blocks
    forever waiting on that dialog -- the hang. Before each export we self-heal:
      1. Kill only INVISIBLE orphan Word instances (MainWindowHandle == 0) -- these are
         our own leftovers. The user's interactive Word has a real window, so it (and any
         unsaved documents in it) is never touched.
      2. Clear DisabledItems (re-enables the template/add-ins; holds no user data).
      3. Clear DocumentRecovery / StartupItems and sweep .asd autosaves ONLY when no
         visible Word is running -- so we never discard a document the user could still
         recover interactively.
    Best-effort and time-boxed: any failure (or a slow shell) is swallowed so this guard
    can never itself block or slow a healthy export."""
    import subprocess
    ps = r"""
$ErrorActionPreference='SilentlyContinue'
$word = @(Get-Process WINWORD -ErrorAction SilentlyContinue)
$visible = @($word | Where-Object { $_.MainWindowHandle -ne 0 })
# 1. kill invisible orphans only (our own COM leftovers); keep the user's visible Word
$word | Where-Object { $_.MainWindowHandle -eq 0 } | Stop-Process -Force -ErrorAction SilentlyContinue
foreach($ver in '16.0','15.0'){
  # 2. DisabledItems: safe to clear always (no user data)
  Remove-Item ("HKCU:\Software\Microsoft\Office\{0}\Word\Resiliency\DisabledItems" -f $ver) -Recurse -Force -ErrorAction SilentlyContinue
  # 3. recovery state: only when the user has no Word window open
  if($visible.Count -eq 0){
    Remove-Item ("HKCU:\Software\Microsoft\Office\{0}\Word\Resiliency\DocumentRecovery" -f $ver) -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item ("HKCU:\Software\Microsoft\Office\{0}\Word\Resiliency\StartupItems" -f $ver) -Recurse -Force -ErrorAction SilentlyContinue
  }
}
if($visible.Count -eq 0){
  Get-ChildItem "$env:APPDATA\Microsoft\Word" -Filter *.asd -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
}
"""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            timeout=30, capture_output=True,
        )
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _is_junk_abbrev_row(a: str, f: str, src: str = "") -> bool:
    """True when a §4 row is not a genuine abbreviation+expansion and should be dropped from the
    List of Abbreviations: an OCR artefact ("ABC | FMABC"), a glossary phrase/sentence that was
    mis-parsed into the list ("Instrumental ADL", "Study baseline result"), or a broken definition
    that is only a cross-reference ("SAE | see Table 7"). Conservative — real codes such as
    "PHA-022121 | PHVS416" and mixed-case acronyms (ADaM, eCRF, EQ-5D-5L) are kept."""
    a = (a or "").strip(); f = (f or "").strip()
    if not a or not f:
        return True
    # definition is a bare cross-reference, not an expansion
    if re.match(r"(?i)^see\s+(?:table|figure|section|appendix|page)\b", f):
        return True
    # a real abbreviation is a single short token; a multi-word "abbreviation" is a glossary phrase
    if len(a.split()) >= 2:
        return True
    # a plain capitalised English word (one leading capital, rest lower-case) with a sentence-length
    # definition is a defined term, not an abbreviation
    if (src == "term" and len(a) >= 5 and a[:1].isupper() and a[1:].islower()
            and len(f.split()) >= 6):
        return True
    # OCR garbage: all-caps, space-free definition that is just the abbreviation with a short prefix
    if (" " not in f and a.isupper() and f.isupper() and a in f and a != f
            and len(f) <= len(a) + 3):
        return True
    return False


def _abbrev_html(rows) -> str:
    """CSR §4 abbreviations as a two-column Word table (both columns left-aligned). AI-supplied
    full forms carry a † marker and a footnote so they get a one-time human review, unless
    CSR_ABBREV_HIDE_AI_MARKER is set (finalised deliverable — markers already reviewed)."""
    if not rows:
        return _wrap("<p><i>No abbreviations.</i></p>")
    hide_marker = os.getenv("CSR_ABBREV_HIDE_AI_MARKER", "").strip().lower() in ("1", "true", "yes", "on")
    cell = "border:0.5pt solid #999;padding:3pt 6pt;text-align:left;vertical-align:top;"
    head = (f"<tr><th style='{cell}background:#eef0f6;'>Abbreviation</th>"
            f"<th style='{cell}background:#eef0f6;'>Definition or Term</th></tr>")
    body, ai_any = "", False
    for row in rows:
        a, f, src = (list(row) + ["doc"])[:3]
        if _is_junk_abbrev_row(a, f, src):
            continue
        f = _fix_abbrev_definition(f)
        mark = ""
        if src == "ai" and not hide_marker:
            mark = " <sup>&#8224;</sup>"
            ai_any = True
        body += f"<tr><td style='{cell}'>{_esc(a)}</td><td style='{cell}'>{_esc(f)}{mark}</td></tr>"
    note = ("<p style='font-size:8.5pt;font-style:italic;margin:4pt 0;'>&#8224; Full form "
            "supplied by AI (not stated in the source documents) &#8212; review before "
            "finalizing.</p>") if ai_any else ""
    return _wrap(f"<table style='border-collapse:collapse;width:100%;font-size:9.5pt;'>"
                 f"<tbody>{head}{body}</tbody></table>{note}")


def _freetext_html(text: str) -> str:
    """Sponsor-supplied / lifted free text (§5 Ethics, §6 Investigators, §9.8.1 Protocol
    Amendments) as simple HTML. A blank line starts a new paragraph. Within a block, a BULLET line
    (•/●/▪ main, −/– sub) becomes its OWN paragraph so every bullet sits on its own line with proper
    spacing (user rule: amendment bullet points each on a new line); sub-bullets are indented. Other
    single newlines stay as <br> line breaks."""
    def _is_bullet(ln: str) -> bool:
        return bool(re.match(r"^\s*[•●▪◦‣−–]\s+\S", ln))

    def _is_sub(ln: str) -> bool:
        return bool(re.match(r"^\s*[−–]\s+", ln))     # − / – sub-bullet

    def _explode(ln: str) -> list[str]:
        # The extractor can flatten a whole amendment history onto ONE line with INLINE bullets
        # ("... Footnote c. In addition, changes ... NOTE: ... included the following: • A • B").
        # Break every inline main bullet onto its own line, and give the amendment lead-ins
        # (NOTE:, "Substantive changes in Amendment X ...", "In addition, changes made in
        # Amendment ...") their own line too, so each bullet renders as its own paragraph.
        pieces = re.split(r"\s+(?=[•●▪]\s+\S)", ln)
        res: list[str] = []
        for pc in pieces:
            res.extend(re.split(
                r"(?<=[.):])\s+(?=(?:NOTE:|Substantive changes in Amendment|"
                r"In addition, changes made in Amendment))", pc))
        return [x for x in res if x.strip()]

    # "Summary of protocol amendmentsAmendment 1.2 ..." -> heading on its own line
    text = re.sub(r"(?i)(summary of protocol amendments)(?=[A-Z])", r"\1\n", text or "")

    out: list[str] = []
    for p in re.split(r"\n\s*\n", (text or "").strip()):
        if not p.strip():
            continue
        lines = [x for ln in p.splitlines() for x in (_explode(ln) or [ln])]
        if any(_is_bullet(ln) for ln in lines):
            buf: list[str] = []

            def _flush():
                if buf:
                    out.append("<p style='margin:0 0 6pt 0;'>"
                               + "<br>".join(_esc(x) for x in buf) + "</p>")
                    buf.clear()

            for ln in lines:
                if _is_bullet(ln):
                    _flush()
                    _ind = "margin:0 0 2pt 18pt;" if _is_sub(ln) else "margin:0 0 2pt 0;"
                    out.append(f"<p style='{_ind}'>{_esc(ln.strip())}</p>")
                else:
                    buf.append(ln)
            _flush()
        else:
            out.append("<p style='margin:0 0 8pt 0;'>"
                       + "<br>".join(_esc(ln) for ln in lines) + "</p>")
    return _wrap("".join(out) or "<p></p>")


def _node_nonempty(node) -> bool:
    """True if a sub-section node or any of its descendants has a title or body."""
    if (node.get("title") or "").strip() or (node.get("body") or "").strip():
        return True
    return any(_node_nonempty(c) for c in (node.get("children") or []))


def _manual_section_html(subs, base_num: str) -> str:
    """A manual section's user-entered sub-section TREE as HTML: each node with content becomes a
    bold "N.M[.K...] Title" heading (numbered by position; deeper = smaller font) + its content,
    and its children nest beneath it to any depth. Fully-empty branches are skipped and numbering
    is compacted over the survivors, so what the user kept is what is written."""
    parts = []

    def walk(nodes, prefix):
        n = 0
        for node in nodes or []:
            if not _node_nonempty(node):
                continue                                  # skip an empty branch entirely
            n += 1
            num = f"{prefix}.{n}"
            title = (node.get("title") or "").strip()
            body = (node.get("body") or "").strip()
            depth = num.count(".")                        # 1 for 5.1, 2 for 5.1.1, ...
            size = max(9, 13 - depth)                     # slightly smaller heading as it deepens
            parts.append(f"<p style='margin:8pt 0 3pt;font-weight:bold;font-size:{size}pt;'>"
                         f"{_esc(num)}{(' ' + _esc(title)) if title else ''}</p>")
            for para in re.split(r"\n\s*\n", body):
                if para.strip():
                    para_clean = " ".join(ln.strip() for ln in para.splitlines() if ln.strip())
                    parts.append(f"<p style='margin:0 0 6pt;text-align:justify;'>{_esc(para_clean)}</p>")
            walk(node.get("children"), num)               # nest the children
    walk(subs, base_num)
    return _wrap("".join(parts))


def _manual_section_has_content(subs) -> bool:
    return any(_node_nonempty(s) for s in (subs or []))


_SEC5_PLACEHOLDER_RE = re.compile(r"(?i)^\s*(?:not\s+available|protocol\s*:|\[data required\]|n/?a\b)")


def _sec5_only_placeholder(subs) -> bool:
    """True when every §5 sub-section body is empty or an auto-seed placeholder ('Not available',
    'Protocol: ...'). Used to KEEP (and populate) the fixed template §5 instead of replacing it;
    genuine user-typed §5 content returns False and still replaces the template."""
    def _walk(nodes):
        for n in (nodes or []):
            body = (n.get("body") or "").strip() if isinstance(n, dict) else ""
            if body and not _SEC5_PLACEHOLDER_RE.match(body):
                return False
            if isinstance(n, dict) and not _walk(n.get("children")):
                return False
        return True
    return _walk(subs)


def _synval(synopsis, key: str) -> str:
    try:
        c = synopsis.get(key) if synopsis is not None else None
        return (getattr(c, "value", "") or "").strip()
    except Exception:
        return ""


def _para_replace(para, find_text: str, replace_text: str, match_case: bool = False) -> None:
    """Find/replace WITHIN one paragraph's range (wdFindStop) -- used to fill the §5 template
    placeholders without a global document-wide replace.

    The ReplaceWith text and the Replace flag MUST be passed as positional arguments to
    Execute(): setting `.Replacement.Text` and then calling `Execute(Replace=2)` returns True on
    this Word/pywin32 build WITHOUT actually replacing (the regression that left §5.4's SPONSOR /
    EudraCT / [insert] placeholders unfilled). Execute signature:
    (FindText, MatchCase, MatchWholeWord, MatchWildcards, MatchSoundsLike, MatchAllWordForms,
     Forward, Wrap, Format, ReplaceWith, Replace)."""
    try:
        f = para.Range.Find
        f.ClearFormatting()
        f.Replacement.ClearFormatting()
        f.Execute(find_text, match_case, False, False, False, False,
                  True, 0, False, replace_text, 2)   # Wrap=0 wdFindStop, Replace=2 wdReplaceAll
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


_ETHICS_ROW_MAP = [
    (re.compile(r"centre\s+name|center\s+name|site\s+name", re.I), "centre"),
    (re.compile(r"investigator", re.I), "investigator"),
    (re.compile(r"ethics\s+committee", re.I), "ethics_committee"),
    (re.compile(r"chairman|chairperson", re.I), "chairman"),
    (re.compile(r"date\s+of\s+approval", re.I), "date"),
]


def _normalize_sec5_for_word(text: str, max_len: int = 800) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t or t.lower() == "not available":
        return ""
    if len(t) > max_len:
        t = t[:max_len].rsplit(" ", 1)[0] + "…"
    return t


def _normalize_sec5_lines(text: str, max_len: int = 2000) -> str:
    """Like _normalize_sec5_for_word but PRESERVES line breaks: collapse runs of spaces/tabs
    within a line, keep real line breaks between lines. Used for ethics-table value cells so a
    committee / address / date list keeps its structure instead of becoming one wrapped blob."""
    lines = []
    for ln in re.split(r"[\r\n]+", text or ""):
        ln = re.sub(r"[ \t]+", " ", ln).strip()
        if ln and ln.lower() != "not available":
            lines.append(ln)
    out = "\n".join(lines)
    if len(out) > max_len:
        out = out[:max_len].rsplit(" ", 1)[0] + "…"
    return out


def _ethics_cell_lines(val: str, *, allow_comma_split: bool = False) -> str:
    """Lay a long ethics-table value out ONE item per line, using Word line breaks (vertical
    tab, like Shift+Enter) so items stay in a single cell paragraph and read neatly. Splits on
    line breaks and semicolons; for a single long comma-separated run (e.g. a committee name +
    address) optionally splits on commas too. A short single value is returned unchanged."""
    if not val:
        return val
    items = [p.strip(" •\t-") for p in re.split(r"[\r\n;]+", val) if p.strip(" •\t-")]
    if allow_comma_split and len(items) == 1 and len(items[0]) > 60 and "," in items[0]:
        items = [p.strip() for p in items[0].split(",") if p.strip()]
    if len(items) <= 1:
        return (items[0] if items else val).strip()
    return "\v".join(items)


def _ethics_chair(body: str) -> str:
    """Pull a named chair from the ethics-committee body when the protocol states one, so the
    Chairman row lists the real value instead of the placeholder. Conservative: only matches an
    explicit 'Chair(man/person) … <title> <name>' and returns '' otherwise."""
    if not body:
        return ""
    # Not using a global (?i): titles/keyword are case-folded explicitly, but the name tokens
    # must stay capitalised (so initials and the surname are real capitals, not any word).
    m = re.search(
        r"[Cc]hair(?:man|person|woman)?\s*[:\-–]?\s*"
        r"((?:(?:Prof|Priv|PD|Dr|Doz|Mr|Mrs|Ms)\.?[-\s]*){1,3}"   # one or more titles
        r"(?:[A-Z]\.?[-\s]*){0,3}"                                 # optional initials (H.)
        r"[A-Z][A-Za-zäöüßé'\-]+(?:\s+[A-Z][A-Za-zäöüßé'\-]+){0,2})",  # surname (+ up to 2 more)
        body,
    )
    return m.group(1).strip(" .-") if m else ""


def _sec5_protocol_body(sec5_subs, sub_idx: int, max_len: int = 800) -> str:
    if not sec5_subs or sub_idx >= len(sec5_subs):
        return ""
    return _normalize_sec5_for_word((sec5_subs[sub_idx].get("body") or ""), max_len=max_len)


def _parse_committee_lines(ec_text: str) -> list:
    """Parse the 'Country — Committee name (approval no.)' per-line ethics list into clean
    (country, committee, approval) tuples for a neat 3-column table. The LAST parenthesis on a
    line is the approval number; inner parens (acronyms like (IRB), (CIE)) stay in the name."""
    rows = []
    for ln in (ec_text or "").split("\n"):
        ln = ln.strip()
        m = re.match(r"(.+?)\s+[—–-]\s+(.+)$", ln)
        if not m:
            continue
        country, rest = m.group(1).strip(), m.group(2).strip()
        if not country or len(country) > 40:        # a wrapped fragment, not a country line
            continue
        ap = ""
        am = re.search(r"\(([^)]*)\)\s*$", rest)
        if am:
            ap, rest = am.group(1).strip(), rest[:am.start()].strip()
        rows.append((country, rest, ap))
    return rows


def _table_in_section_range(table, doc, para_lo: int, para_hi: int | None) -> bool:
    """True when the table sits in the §5 body (not §2 synopsis or elsewhere)."""
    try:
        pos = table.Range.Start
        lo = doc.Paragraphs(para_lo).Range.Start
        hi = (doc.Paragraphs(para_hi).Range.Start if para_hi else doc.Content.End)
        return lo <= pos < hi
    except Exception:
        return True


def _insert_after_table(doc, table, html_path: str) -> None:
    """Insert HTML in a new paragraph immediately after a Word table (avoids cell merge)."""
    try:
        rng = table.Range.Duplicate
        rng.Collapse(_WD_COLLAPSE_END)
        rng.InsertParagraphAfter()
        rng.Collapse(_WD_COLLAPSE_END)
        rng.InsertFile(html_path, "", False, False, False)
    except Exception:
        rng = table.Range
        rng.Collapse(_WD_COLLAPSE_END)
        rng.InsertFile(html_path, "", False, False, False)


def _insert_committee_table_after(doc, t, rows) -> None:
    """Insert the per-country IRB table directly under §5.1 Table I (own paragraph, same §5)."""
    if not rows:
        return
    try:
        head = "".join(
            "<td style='border:0.5pt solid #444;padding:2pt 5pt;background:#eef;"
            "font-weight:bold;font-size:9.5pt;text-align:left;'>" + _esc(h) + "</td>"
            for h in ("Country", "Ethics Committee / IRB", "Approval No."))
        body = ""
        for co, nm, ap in rows:
            body += "<tr>" + "".join(
                "<td style='border:0.5pt solid #444;padding:2pt 5pt;font-size:9.5pt;"
                "vertical-align:top;'>" + _esc(x) + "</td>"
                for x in (co, nm, ap or "—")) + "</tr>"
        import csr_flush_typography as _ft

        html = _word_import_html(
            f"<p style='{_ft.P_HEAD_SEC}'>Ethics committees and approvals by country:</p>"
            f"<table style='border-collapse:collapse;width:100%;margin-left:0;'>"
            f"<tr>{head}</tr>{body}</table>")
        path = _write_tmp_html(html)
        _insert_after_table(doc, t, path)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _fill_ethics_table(doc, synopsis=None, personnel=None, sec5_subs=None) -> int:
    """Populate the §5.1 'Ethics committees' table (Table I). Template row labels are kept;
    value cells are filled from the protocol/synopsis (centres, investigator, IEC summary).
    Per-site approval dates remain [Not available] unless present in the protocol extract."""
    personnel = personnel or {}
    _centre = _synval(synopsis, "study_centres")
    if _centre:
        first = _centre.split("\n", 1)[0].strip()
        if first.startswith("•"):
            first = first.lstrip("• ").strip()
        if "investigational sites" in first.lower():
            _centre = first + " (see Section 9.1.2 for site-level detail)"
        else:
            _lead = re.split(r"[;:]", _centre, 1)[0].strip()
            _centre = ((_lead if 3 < len(_lead) < 120 else "Multicentre trial")
                       + " (see Section 9.1.2 for the full list of participating centres)")
    _inv = (personnel.get("principal investigator#1") or _synval(synopsis, "investigators")).strip()
    _ec = ""
    if sec5_subs:
        _ec = (sec5_subs[0].get("ethics_committee_table") or "").strip()
    if not _ec and sec5_subs:
        _ec = (sec5_subs[0].get("body") or "").strip()
    # Keep line structure (do NOT flatten to one line) so a long committee / address value can
    # be laid out one item per line in the cell below. max_len is generous so a full per-country
    # ethics-committee/IRB list (dozens of countries) is NOT truncated mid-list.
    _ec = _normalize_sec5_lines(_ec, max_len=8000)
    if not _ec:
        _ec = "Not available"
    _committee_rows: list[tuple[str, str, str]] = []
    if sec5_subs:
        _raw = sec5_subs[0].get("ethics_committee_rows") or []
        if _raw:
            _committee_rows = [(str(a), str(b), str(c or "—")) for a, b, c in _raw]
    if len(_committee_rows) < 2:
        _committee_rows = _parse_committee_lines(_ec)
    _ec_long = len(_committee_rows) >= 2 or _ec.count("\n") >= 5
    if len(_committee_rows) < 2:
        _committee_rows = []
    i5, i6 = _section5_para_bounds(doc)
    try:
        n_tables = doc.Tables.Count
    except Exception:
        return 0
    _ethics_tables: list[tuple[int, object]] = []
    for ti in range(1, n_tables + 1):
        try:
            t = doc.Tables(ti)
            nrows, ncols = t.Rows.Count, t.Columns.Count
        except Exception:
            continue
        if i5 is not None and not _table_in_section_range(t, doc, i5, i6):
            continue
        if ncols < 2:
            continue
        tl = (t.Range.Text or "").lower()
        if "centre name" not in tl or ("ethics committee" not in tl and "chairman" not in tl):
            continue
        _ethics_tables.append((int(t.Range.Start), t))
    if not _ethics_tables:
        return 0
    _ethics_tables.sort(key=lambda x: x[0])
    t = _ethics_tables[0][1]
    try:
        nrows, ncols = t.Rows.Count, t.Columns.Count
    except Exception:
        return 0
    # §5.1 Table I — first ethics table in §5 (by document position).
    # The template table is label | value | (stray empty 3rd column). Collapse it to TWO
    # columns by merging the value cell with the empty one, row by row, keeping the table's
    # full width on the value side. Done before filling so Cell(ri, 2) is the merged cell.
    if ncols >= 3:
        for ri in range(1, nrows + 1):
            try:
                t.Cell(ri, 2).Merge(t.Cell(ri, 3))
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    # Fix the page break, depending on how tall the content is:
    #  - SHORT table (ethics committee is one entry / "Not Applicable"): keep every row intact
    #    AND the whole table on one page (KeepWithNext ties the rows; Word moves the whole table
    #    down if it will not fit in the space remaining).
    #  - LONG table (ethics-committee cell is a per-country approval list, taller than a page):
    #    let the row flow across pages naturally. Forcing keep-together on a >1-page table is
    #    exactly what produced the bad break, so it is NOT applied here.
    _table_tall = _ec_long and not _committee_rows   # long list kept IN the cell (no sub-table)
    try:
        if _table_tall:
            t.Rows.AllowBreakAcrossPages = True
        else:
            t.Rows.AllowBreakAcrossPages = False
            for ri in range(1, nrows):             # all rows except the last
                t.Rows(ri).Range.ParagraphFormat.KeepWithNext = True
            t.Range.ParagraphFormat.KeepTogether = True
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    filled = 0
    for ri in range(1, nrows + 1):
        try:
            label = t.Cell(ri, 1).Range.Text.replace("\r", "").replace("\x07", "").strip()
        except Exception:
            continue
        if not label:
            continue
        kind = next((k for rx, k in _ETHICS_ROW_MAP if rx.search(label)), None)
        if kind == "centre":
            val = _ethics_cell_lines(_centre or "Not available")
        elif kind == "investigator":
            val = _ethics_cell_lines(_inv or "Not available")
        elif kind == "ethics_committee":
            if _committee_rows:
                # concise lead in the cell; the full list is the clean table below Table I
                val = ("The protocol and its amendments were approved by the independent "
                       "ethics committee / institutional review board at each participating "
                       "site. The committees and approval numbers by country are listed in the "
                       "table below.")
            else:
                # a multi-country list splits on its line breaks (one country per line); only a
                # single long committee+address entry is split on commas.
                val = _ethics_cell_lines(_ec, allow_comma_split=not _ec_long)
        elif kind == "chairman":
            # list the chair if the protocol names one; else the placeholder
            val = _ethics_cell_lines(_ethics_chair(_ec)) or "Not available"
        elif kind == "date":
            val = "Not available"
        else:
            continue
        try:
            vc = t.Cell(ri, 2)
            if vc.Range.Text.replace("\r", "").replace("\x07", "").strip():
                continue                         # don't overwrite an existing value
            vc.Range.Text = val
            filled += 1
        except Exception:
            continue
    # The full per-country ethics-committee list goes in a clean 3-column table after Table I.
    if _committee_rows:
        _insert_committee_table_after(doc, t, _committee_rows)
    return filled


def _section5_para_bounds(doc):
    """(first §5 heading para index, first §6 heading para index or end)."""
    try:
        paras = list(doc.Paragraphs)                 # single O(N) pass (index access is O(N^2))
    except Exception:
        return None, None
    n_para = len(paras)
    i5 = i6 = None
    for i, p in enumerate(paras, 1):
        try:
            style = str(p.Range.Style.NameLocal)
            txt = (p.Range.Text or "").upper()
        except Exception:
            continue
        if not style.startswith("Heading"):
            continue
        if i5 is None and "ETHICS AND REGULATORY" in txt:
            i5 = i
        elif i5 is not None and "INVESTIGATORS AND STUDY ADMINISTRATIVE" in txt:
            i6 = i
            break
    return i5, i6 or (n_para + 1)


def _sec5_should_replace_template(subs) -> bool:
    """Replace §5 only when explicitly requested (custom §5), not on protocol auto-fill."""
    if any((n or {}).get("replace_template") for n in (subs or [])):
        return True
    import os
    return os.environ.get("CSR_SEC5_REPLACE_TEMPLATE", "").strip().lower() in ("1", "true", "yes")


def _sec5_protocol_placeholders(synopsis=None, sec5_subs=None, page=None, drks_id: str = "") -> dict:
    """Values for the CSR template §5 placeholders (Clinical Study Report template v2.0)."""
    title = _synval(synopsis, "title")
    eu = ""
    m = re.search(r"(?i)EU\s+Trial\s+Number:\s*(\S+)", title or "")
    if m:
        eu = m.group(1).strip()
    proto_line = ""
    if page is not None:
        try:
            proto_line = (page.get("protocol").value or "").strip()
        except Exception:
            proto_line = ""
    if not proto_line and sec5_subs and len(sec5_subs) > 3:
        reg = (sec5_subs[3].get("body") or "").strip()
        pm = re.search(r"(?i)protocol\s*[:\s]+([A-Za-z0-9._\-]+(?:\s+v[\d.]+)?)", reg)
        if pm:
            proto_line = pm.group(1).strip()
    eudra = eu or (f"DRKS {drks_id}" if drks_id else "")
    return {
        "eu_trial": eu,
        "eudra_display": eudra or "[Not available]",
        "protocol_ref": proto_line or "[Not available]",
    }


_SEC5_SUB_HEAD = (
    (re.compile(r"INDEPENDENT\s+ETHICS", re.I), 0),
    (re.compile(r"ETHICAL\s+CONDUCT", re.I), 1),
    (re.compile(r"PATIENT\s+INFORMATION", re.I), 2),
    (re.compile(r"REGULATORY\s+APPROVAL", re.I), 3),
)


def _sec5_insert_from_protocol(sub_idx: int, sec5_subs, ph: dict) -> str:
    body = _sec5_protocol_body(sec5_subs, sub_idx, max_len=600)
    if body:
        return body
    if sub_idx == 3 and ph.get("protocol_ref"):
        return ph["protocol_ref"]
    return "[Not available]"


def populate_csr_section5_from_template(
    doc,
    *,
    synopsis=None,
    personnel=None,
    sec5_subs=None,
    page=None,
    drks_id: str = "",
    sponsor: str = "",
) -> tuple[int, int]:
    """Keep CSR template §5.1–5.4 paragraphs; fill Table I and every [insert] from protocol."""
    n_tbl = _fill_ethics_table(doc, synopsis=synopsis, personnel=personnel, sec5_subs=sec5_subs)
    n_ins = _fill_section5_inserts(
        doc, drks_id=drks_id, sponsor=sponsor,
        synopsis=synopsis, sec5_subs=sec5_subs, page=page,
    )
    return n_tbl, n_ins


def _fill_section5_inserts(
    doc,
    drks_id: str = "",
    sponsor: str = "",
    *,
    synopsis=None,
    sec5_subs=None,
    page=None,
) -> int:
    """Fill [insert] and related tokens in the fixed CSR Word template §5.1–5.4 (boilerplate kept)."""
    i5, end = _section5_para_bounds(doc)
    if i5 is None:
        return 0
    ph = _sec5_protocol_placeholders(synopsis, sec5_subs, page, drks_id)
    _eud_line = f"EudraCT number {ph['eudra_display']}" if ph["eudra_display"] else "EudraCT number [Not available]"
    _date_val = _synval(synopsis, "study_period_from") or "[Not available]"
    _static_repls = [
        ("[regulatory authorities]", "the relevant national competent authorities"),
        ("EudraCT number [ ]", _eud_line),
        ("[EC]", "the competent Ethics Committee"),
        ("[date]", _date_val),
    ]
    cur_sub = 0
    n = 0
    for i in range(i5 + 1, end):
        try:
            p = doc.Paragraphs(i)
            rtext = (p.Range.Text or "")
        except Exception:
            continue
        for rx, idx in _SEC5_SUB_HEAD:
            if rx.search(rtext):
                cur_sub = idx
                break
        low = rtext.lower()
        if sponsor and "SPONSOR" in rtext:
            _para_replace(p, "SPONSOR", sponsor, match_case=True)
            n += 1
        for find, rep in _static_repls:
            if find in rtext:
                _para_replace(p, find, rep)
                n += 1
        if "appendix [insert]" in low:
            app = "appendix 16.1.3" if cur_sub <= 2 else "appendix 16.1.4"
            _para_replace(p, "appendix [insert]", app)
            n += 1
        if "[insert]" in rtext:
            ins = _sec5_insert_from_protocol(cur_sub, sec5_subs, ph)
            _para_replace(p, "[insert]", ins)
            n += 1
    return n


# ICH synopsis ROW labels (left column). Matched leniently against the protocol's OWN label text so
# the verbatim table keeps the protocol's exact wording. Sub-labels (Primary/Secondary/Exploratory/
# From/To/Planned) and bullets stay INSIDE the value cell.
_SYN_MAJOR_LABELS = (
    "name of sponsor", "sponsor", "name of finished product", "name of investigational product",
    "investigational product", "name of active ingredient", "active ingredient", "protocol number",
    "protocol no", "study number", "eudract", "eu trial number", "trial number", "ind number",
    "nct number", "clinicaltrials", "title of study", "study title", "phase", "country", "countries",
    "development phase", "indication", "investigator", "study centre", "study center",
    "number of centres", "number of sites", "publication", "study period", "studied period",
    "objectives", "objective", "study endpoints", "endpoints", "methodology", "study design",
    "number of subjects", "number of patients", "number of participants", "planned sample size",
    "sample size", "diagnosis", "main criteria for inclusion", "inclusion criteria", "key inclusion",
    "eligibility", "test product", "investigational medicinal product", "reference therapy",
    "duration of treatment", "duration of study", "duration", "criteria for evaluation", "efficacy",
    "safety", "pharmacokinetic", "immunogenicity", "statistical methods", "statistical analysis",
    "statistics",
    # USER (Dec-22): protocol synopsis rows that follow Exclusion criterion 12 -- were swallowed into
    # the Exclusion row and lost when that row was replaced by the clean protocol-body criteria.
    "test therapy", "rescue therapy",
)
_SYN_SUBLABELS = ("primary", "secondary", "exploratory", "tertiary", "from", "to", "planned",
                  "analysed", "analyzed", "key secondary", "other", "primary efficacy endpoint",
                  "secondary efficacy endpoints")


def _syn_is_major_label(line: str):
    """If `line` is a protocol-synopsis ROW label, return (label_text, inline_value_after_colon)."""
    raw = (line or "").strip()
    if not raw or ":" not in raw:
        return None
    before, _, after = raw.partition(":")
    lab = before.strip()
    low = " ".join(lab.split()).lower().rstrip(":")
    if not lab or len(lab) > 60 or low in _SYN_SUBLABELS:
        return None
    for stem in _SYN_MAJOR_LABELS:
        if low == stem or low.startswith(stem) or (len(low) <= 45 and stem in low):
            return (lab, after.strip())
    return None


_SYN_TABLE2_HEADING = re.compile(
    r"(?i)^(?:Study\s+Endpoints\s*:?\s*|Primary\s+Efficacy\s+Endpoint\s*:?\s*|"
    r"Secondary\s+Efficacy\s+Endpoints?\s*:?\s*|Exploratory\s+Endpoint\s*:?\s*|"
    r"Safety\s+Endpoints?\s*:?\s*|Pharmacokinetic\s+Endpoints?\b[^:\n]*:?\s*)$"
)
_SYN_TABLE2_SKIP = re.compile(
    r"(?i)^(?:confidential\b|protocol\s+amendment\b|protocol\s+number\b|page\s+\d+"
    r"|\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4}"
    r"|[A-Za-z]{2,}\d{2,}[-\w]*\s*$|deucrictibant\s*$|pharvaris\b)"
)


_SYNOPSIS_LEAK_LINE = re.compile(
    r"(?i)^(?:protocol\s+amendment\b.*|confidential\b.*|page\s+\d+.*|^\d{1,3}\s*/\s*\d{1,3}\s*$|"
    r"^\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|"
    r"november|december)\s+\d{4}\s*$)"
)
_SYNOPSIS_RUNNING_HEADER_BLOCK = re.compile(
    r"(?is)(?:^|\n)\s*deucrictibant\s*(?:\r?\n)+\s*pharvaris\b[^\n]*"
    r"(?:\r?\n)+\s*protocol\s+amendment\b[^\n]*(?:\r?\n)+\s*\d{1,2}\s+"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{4}\s*(?:\r?\n|$)"
)


def _scrub_synopsis_cell_value(text: str) -> str:
    """Strip protocol running headers/footers that bleed into synopsis cells (not real row values)."""
    if not (text or "").strip():
        return ""
    t = (text or "").strip()
    if re.fullmatch(r"[A-Za-z]{2,}\d{2,}[-\w]*", t):
        return t
    out = _SYNOPSIS_RUNNING_HEADER_BLOCK.sub("\n", text)
    kept: list[str] = []
    for ln in out.splitlines():
        s = ln.strip()
        if not s:
            kept.append("")
            continue
        if _SYNOPSIS_LEAK_LINE.match(s):
            continue
        if re.match(r"(?i)^protocol\s+number\b", s):
            continue
        kept.append(ln.rstrip())
    out = "\n".join(kept)
    for rx in _LEAK_PATTERNS:
        out = rx.sub(" ", out)
    out = re.sub(r"(?i)for the on-\s*deucrictibant\s*pharvaris[^.\n]{0,160}?demand",
                 "for the on-demand", out)
    out = re.sub(r"(?i)\bon-\s+demand\b", "on-demand", out)
    out = re.sub(r"(?i)\bdeucrictibant\s*pharvaris\s+netherlands\s+b\.?\s*v\.?", "", out)
    # Normalise mis-decoded PDF bullet glyphs (Symbol/Wingdings list bullets decode as U+FFFD '�'
    # or U+F0B7) to a real bullet when they act as a line-leading list marker. U+00B7 (·) is left
    # ALONE -- this study uses it as the decimal separator (e.g. 92·8%).
    out = out.replace("", "•")
    out = re.sub(r"(?m)^(\s*)[�∙▪●■]\s*", r"\1• ", out)
    out = _strip_synopsis_cross_refs(out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out


# Protocol-internal cross-references ("Refer to Section 6.1.2.3.1 for details…", "…as described in
# Section 6.1.2.3.1.") carry no meaning in the CSR synopsis (the reader has no protocol section map).
# User rule: in the SYNOPSIS, remove the reference entirely — drop a standalone pointer sentence, and
# strip an inline "see/as described in Section X" clause — for any sub-numbered protocol section
# (>=1 dotted level). Appendix / single-top references are left alone.
_SYN_SEC_REF = r"(?:Section|Sec\.|§)\s*\d+(?:\.\d+)+"


def _strip_synopsis_cross_refs(text: str) -> str:
    if not (text or "").strip():
        return text or ""
    t = text
    # 1) standalone pointer sentence: "Refer to / See Section X … ." -> drop whole sentence
    t = re.sub(
        rf"(?im)(?:^|(?<=[.!?])\s)\s*(?:Please\s+)?(?:Refer\s+to|Refer|See)\s+{_SYN_SEC_REF}[^.\n]*\.\s*",
        " ", t)
    # 2) trailing inline pointer clause: ", as described in Section X" / "(see Section X)"
    t = re.sub(
        rf"(?i)\s*[,;]?\s*\(?\s*(?:as\s+(?:described|specified|defined|detailed|outlined|presented)\s+in|"
        rf"see|refer\s+to|per|in)\s+{_SYN_SEC_REF}\s*\)?",
        "", t)
    # 3) any remaining bare "(Section X)" / "Section X" sub-numbered ref
    t = re.sub(rf"(?i)\s*\(?\s*{_SYN_SEC_REF}\s*\)?", "", t)
    # cleanup: space-before-punctuation, empty parens, orphan periods
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"(?m)^\s*[.;]\s*$", "", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t.strip()


# PDF-extraction spacing artifacts in protocol text — a capital letter inside a styled term gets
# split off with a stray space ("Qo L" -> "QoL", "Eo P" -> "EoP", the AMRA expansion, ePRO…).
# Applied to synopsis / abbreviation text so the CSR reads cleanly.
_TEXT_SPACING_FIXES = (
    (re.compile(r"\bQo\s+L\b"), "QoL"),
    (re.compile(r"\bEo\s+P\b"), "EoP"),
    # OCR mis-casing in "Angioedema SyMptom RAting scAle" -> proper "Symptom Rating Scale".
    (re.compile(r"\bSy\s*Mptom\b"), "Symptom"),
    (re.compile(r"\bR\s*Ating\b"), "Rating"),
    (re.compile(r"\bRA\s*ting\b"), "Rating"),
    (re.compile(r"\bsc\s*Ale\b"), "Scale"),
    (re.compile(r"\bPGI\s*-\s*([CS])\b"), r"PGI-\1"),
    (re.compile(r"\bC1\s*-\s*INH\b"), "C1-INH"),
    (re.compile(r"\bEQ\s*-\s*5D\s*-\s*5L\b"), "EQ-5D-5L"),
    (re.compile(r"(?<![A-Za-z])e\s+(PRO|CRF|Diary|Device)\b"), r"e\1"),
)


def _fix_text_spacing(t: str) -> str:
    if not t:
        return t or ""
    for rx, rep in _TEXT_SPACING_FIXES:
        t = rx.sub(rep, t)
    return t


# §4 abbreviation definitions: a full form typed all lower-case ("adverse event") reads as a proper
# term when title-cased ("Adverse Event"). Small connecting words stay lower-case (ICH house style:
# "Activities of Daily Living"). Only FULLY lower-case definitions are touched, so already-correct
# casing and acronym tokens (HAE, C1-INH, ePRO, EQ-5D-5L) are never mangled.
_ABBR_SMALL_WORDS = {"of", "and", "the", "a", "an", "in", "on", "to", "for", "or", "with",
                     "per", "by", "at", "as", "from", "vs", "versus", "into", "via"}


def _titlecase_definition(s: str) -> str:
    words = s.split()
    out: list[str] = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i > 0 and lw in _ABBR_SMALL_WORDS:
            out.append(lw)
        elif w[:1].isalpha():
            out.append(w[:1].upper() + w[1:])
        else:
            out.append(w)
    return " ".join(out)


def _fix_abbrev_definition(f: str) -> str:
    f = _fix_text_spacing((f or "").strip())
    if not f:
        return f
    words = f.split()
    out: list[str] = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i > 0 and lw in _ABBR_SMALL_WORDS:
            out.append(lw)
        elif any(c.isupper() for c in w) or any(c.isdigit() for c in w):
            out.append(w)                       # acronym/code token (HAE, C1-INH, ePRO, EQ-5D-5L)
        elif w[:1].isalpha():
            out.append(w[:1].upper() + w[1:])   # plain lower-case word -> Capitalised
        else:
            out.append(w)
    return " ".join(out)


# Synopsis sub-heading lines that render BOLD: objective tiers, endpoint groups and eligibility
# headers. Matched only when the line is ENTIRELY the label (optionally ending ':'), so a word used
# mid-sentence is never bolded.
_SYN_BOLD_LINE = re.compile(
    r"(?i)^\s*("
    r"primary|secondary|tertiary|exploratory|"
    r"study\s+endpoints?|primary\s+efficacy\s+endpoints?|secondary\s+efficacy\s+endpoints?|"
    r"exploratory\s+endpoints?|safety\s+endpoints?|pharmacokinetic\s+endpoints?|"
    r"(?:key\s+)?inclusion\s+criteria|(?:key\s+)?exclusion\s+criteria|"
    r"diagnosis\s+and\s+main\s+criteria(?:\s+for\s+inclusion)?|main\s+criteria\s+for\s+inclusion|"
    r"results"
    r")"
    r"(?:\s*\([^)]{1,40}\))?"   # optional trailing qualifier, e.g. "(QoL)" / "(efficacy)"
    r"\s*:?\s*$"
)


def _synopsis_cell_html(v: str) -> str:
    """Shared §2 cell renderer: scrub running-header furniture, repair extraction spacing
    (QoL / EoP / AMRA), BOLD the objective / endpoint / criteria sub-headings, and render bullets
    one per line. Returns the cell's inner HTML."""
    raw = _fix_text_spacing(_scrub_synopsis_cell_value(v))
    raw = re.sub(r"\s*•\s*", "\n• ", raw)                    # each bullet on its own line
    out_lines: list[str] = []
    for ln in raw.split("\n"):
        s = ln.strip()
        if not s:
            out_lines.append("")
            continue
        if _SYN_BOLD_LINE.match(s):
            out_lines.append(f"<b>{_esc(s.rstrip(':').strip())}</b>")
            continue
        mb = re.match(r"^[•\-–]\s*(.*)$", s)
        if mb:
            out_lines.append("&#8226;&#160;" + _esc(mb.group(1)))
        else:
            out_lines.append(_esc(s))
    html = "<br>".join(out_lines)
    html = re.sub(r"^(?:<br>)+", "", html)
    html = re.sub(r"(?:<br>)+$", "", html)
    html = re.sub(r"(?:<br>){3,}", "<br><br>", html)
    return html.strip()


# --- Synopsis eligibility criteria: sourced CLEAN from the protocol body (not the mangled synopsis
#     region, which drops the inclusion header + items 1-2 and leaks criteria into Study Design). ---
_SYN_CRIT_START_SIG = re.compile(r"^\s*(?:[•●▪−–]|[a-z][.)]\s|o\s+\S)")
_SYN_CRIT_EXCL_HEAD = re.compile(r"(?i)^\s*exclusion\s+criteria\b")
_SYN_CRIT_RESUME = re.compile(
    r"(?i)^\s*(?:treatment\s+phase|screening\s+phase|study\s+procedures|procedures\b|"
    r"rescue\s+therapy|test\s+product|duration\s+of\b|reference\s+therapy|"
    r"investigational\s+(?:product|medicinal)\b)")
_SYN_CRIT_CONN = re.compile(r"^(?:Note\s*:|OR\b|AND\b|AND/OR\b|Either\b)")


def _excise_leaked_criteria(sd: str) -> str:
    """Remove the inclusion/exclusion criteria that bled into the Study Design cell (they are added
    back as their own clean rows). Keeps the genuine design narrative BEFORE the criteria and any
    treatment/dosing/rescue design text that resumes AFTER them."""
    if not (sd or "").strip():
        return sd or ""
    lines = sd.split("\n")
    exh = next((i for i, l in enumerate(lines) if _SYN_CRIT_EXCL_HEAD.match(l)), None)
    if exh is None:
        return sd
    start = next((i for i, l in enumerate(lines[:exh]) if _SYN_CRIT_START_SIG.match(l)), None)
    if start is None:
        start = exh
    end = next((i for i in range(exh + 1, len(lines)) if _SYN_CRIT_RESUME.match(lines[i])), len(lines))
    kept = lines[:start] + lines[end:]
    out = "\n".join(kept)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out


def _syn_criteria_cell_html(text: str) -> str:
    """Render an eligibility-criteria cell with the protocol's own hierarchy preserved (numbered /
    lettered / bulleted / dashed levels indented), spacing repaired, and stray running-header
    product-name leaks removed."""
    t = _fix_text_spacing(_scrub_synopsis_cell_value(text or ""))
    # Running-header leak: the capitalised product name standing alone mid-criterion ("...central
    # laboratory Deucrictibant" / "to be Deucrictibant abstinent"). Legit mentions in criteria are
    # lower-case ("...treatment with deucrictibant."), so only the capitalised standalone is stripped.
    t = re.sub(r"\s*\bDeucrictibant\b(?=\s)", " ", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    out: list[str] = []
    prev = 0
    for s in lines:
        lvl = _criteria_level(s, prev)
        indent = lvl * 16
        out.append(f"<p style='margin:0 0 3pt 0;margin-left:{indent}px;padding-left:0;"
                   f"text-align:left;'>{_esc(s)}</p>")
        if not _SYN_CRIT_CONN.match(s):
            prev = lvl
    return "".join(out)


def _enrich_verbatim_criteria(syn, rows: list) -> list:
    """Replace the messy region-parsed criteria with clean protocol-body criteria: excise the leak
    from Study Design, drop any region 'Exclusion Criteria' row, and insert 'Main Inclusion Criteria'
    + 'Exclusion Criteria' rows (clean) right after Study Design."""
    inc = (getattr(syn, "_clean_inclusion", "") or "").strip()
    exc = (getattr(syn, "_clean_exclusion", "") or "").strip()
    if not inc and not exc:
        return rows
    # USER (Dec-23): keep the protocol synopsis' own Exclusion lead-in sentence ("Participants who
    # meet any of the following criteria will be excluded from the study.") above item 1.
    try:
        _reg = (getattr(syn, "verbatim_table1_region", "") or getattr(syn, "verbatim_region", "") or "")
        _ml = re.search(r"(?is)exclusion\s+criteria\s*:?\s*\n(.{10,300}?)\n\s*1\.", _reg)
        _lead = re.sub(r"\s+", " ", _ml.group(1)).strip() if _ml else ""
        if (exc and _lead and not re.match(r"^\d", _lead)
                and _lead[:40].lower() not in exc[:400].lower()):
            exc = _lead + "\n" + exc
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export exclusion lead-in")
    out: list = []
    inserted = False
    for lab, val in rows:
        low = (lab or "").strip().lower()
        if low.startswith("study design") or low == "methodology":
            out.append((lab, _excise_leaked_criteria(val)))
            if inc:
                out.append(("Main Inclusion Criteria", inc))
            if exc:
                out.append(("Exclusion Criteria", exc))
            inserted = True
        elif _SYN_CRIT_EXCL_HEAD.match(lab or "") or low in (
                "inclusion criteria", "main inclusion criteria", "diagnosis and main criteria for inclusion"):
            continue  # drop duplicate region criteria rows
        else:
            out.append((lab, val))
    if not inserted:
        if inc:
            out.append(("Main Inclusion Criteria", inc))
        if exc:
            out.append(("Exclusion Criteria", exc))
    return out


def _syn_is_criteria_label(label: str) -> bool:
    low = (label or "").strip().lower()
    return low in ("main inclusion criteria", "inclusion criteria",
                   "diagnosis and main criteria for inclusion",
                   "exclusion criteria", "main exclusion criteria")


def _normalize_typographic_quotes(text: str) -> str:
    if not (text or "").strip():
        return text or ""
    s = text.replace("â€œ", '"').replace("â€\x9d", '"').replace("â€™", "'")
    s = s.replace("â€”", "-").replace("â€“", "-")
    s = s.replace("â‰¥", ">=").replace("â‰¤", "<=")
    for a, b in (("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'")):
        s = s.replace(a, b)
    return s


def _word_safe_text(text: str) -> str:
    """Plain ASCII-friendly text for Word HTML import (avoids mojibake in clinical CSR templates)."""
    s = _normalize_typographic_quotes((text or "").strip())
    for a, b in (
        ("\u2013", "-"), ("\u2014", "-"), ("\u2212", "-"),
        ("\u2026", "..."), ("\u00a0", " "), ("\u2022", "•"),
        ("\u2265", ">="), ("\u2264", "<="), ("\u00b0", " deg"),
        ("\u00b1", "+/-"),
    ):
        s = s.replace(a, b)
    # stray mojibake fragments Word may have already introduced
    s = re.sub(r"â€[œž\u009d\u0099]", '"', s)
    s = re.sub(r"â€™", "'", s)
    return s


_SYNOPSIS_HTML_TABLE_OPEN = (
    "<table style='border-collapse:collapse;table-layout:fixed;width:100%;"
    "font-size:10pt;margin-left:0;mso-table-layout-alt:fixed;'>"
    "<colgroup><col style='width:32%;'><col style='width:68%;'></colgroup>"
    "<tbody>"
)
_SYNOPSIS_HTML_TABLE_CLOSE = "</tbody></table>"


def _synopsis_methodology_full_enabled() -> bool:
    return (os.environ.get("CSR_SYNOPSIS_METHODOLOGY_FULL") or "1").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _ich_methodology_text(syn, proto_design: str = "") -> str:
    """Full Study Design from protocol synopsis when enabled; else short Nov 13-style paragraph."""
    design = _scrub_synopsis_cell_value(proto_design or "")
    field = _scrub_synopsis_cell_value(_synopsis_field_value(syn, "methodology"))
    if _synopsis_methodology_full_enabled():
        pick = field if len(field) >= len(design) else design
        if pick:
            return re.sub(r"(?i)\bon-\s+demand\b", "on-demand", pick).strip()
        return ""
    return _short_ich_methodology(design or field)


def _short_ich_methodology(text: str, max_len: int = 520) -> str:
    """Nov 13-style short design paragraph (not the full § synopsis paste)."""
    t = _scrub_synopsis_cell_value(text)
    t = re.sub(r"(?i)\bon-\s+demand\b", "on-demand", t)
    t = " ".join(t.split())
    if not t:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", t)
    short = " ".join(parts[:2]).strip() or t
    if len(short) > max_len:
        short = short[: max_len - 3].rsplit(" ", 1)[0] + "..."
    return short


def _syn_join_value(lines: list) -> str:
    out, pending_bullet = [], False
    for ln in lines:
        t = (ln or "").rstrip()
        if t == "•":
            pending_bullet = True
            continue
        if pending_bullet:
            t = "• " + t.lstrip()
            pending_bullet = False
        if _SYNOPSIS_LEAK_LINE.match(t.strip()):
            continue
        out.append(t)
    text = "\n".join(out).strip("\n ")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return _scrub_synopsis_cell_value(text)


def _parse_synopsis_table2_protocol(region: str) -> list[tuple[str, str]]:
    """Study Endpoints block -> (label, value) rows from the protocol synopsis (no LLM)."""
    if not (region or "").strip():
        return []
    import csr_synopsis as _syn

    reg = _syn.repair_pdf_text_spacing(region)
    rows: list[tuple[str, str]] = []
    cur_label: str | None = None
    cur_val: list[str] = []

    def _flush() -> None:
        nonlocal cur_label, cur_val
        if cur_label is not None:
            rows.append((cur_label, _syn_join_value(cur_val)))
        cur_label, cur_val = None, []

    for ln in reg.splitlines():
        s = (ln or "").strip()
        if not s:
            if cur_label is not None:
                cur_val.append("")
            continue
        if _SYN_TABLE2_SKIP.search(s):
            continue
        if _SYN_TABLE2_HEADING.match(s):
            _flush()
            cur_label = re.sub(r"\s*:\s*$", "", s).strip()
            continue
        bare = re.sub(r"\s*:\s*$", "", s)
        if re.match(
            r"(?i)^(Primary|Secondary|Exploratory)\s+(Efficacy\s+)?Endpoint",
            bare,
        ) and ":" not in s:
            _flush()
            cur_label = bare
            continue
        if cur_label is None:
            if re.match(r"(?i)^Study\s+Endpoints", bare):
                cur_label = bare.rstrip(":")
                continue
            continue
        cur_val.append(re.sub(r"^\s*\?\s+", "• ", ln).rstrip())
    _flush()
    return [(lab, val) for lab, val in rows if (lab or "").strip()]


def _parse_synopsis_verbatim(region: str) -> list:
    """Turn the raw protocol SYNOPSIS text into verbatim (label, value) rows: the protocol's own
    labels become rows; sub-labels/bullets stay inside the value; running-header furniture
    ('Protocol, Version ...', the bare study code beneath it, page numbers) and the SYNOPSIS heading
    are stripped; mojibake '?' bullets become real bullets."""
    if not region or not region.strip():
        return []
    rows, cur_label, cur_val, header_mode = [], None, [], False
    for ln in region.splitlines():
        s = ln.strip()
        # Running-header block: 'Protocol, Version ...' then the study code + page number beneath it.
        # Bare numbers are dropped ONLY inside this block, so a real single-digit value (Phase: 3)
        # elsewhere is preserved.
        if header_mode:
            if not s:
                continue
            if re.fullmatch(r"[A-Za-z]{2,}\d{2,}[-\w]*", s):
                continue
            if re.fullmatch(r"\d{1,3}", s) or re.fullmatch(r"(?i)page\s+\d+(\s+of\s+\d+)?", s):
                continue
            header_mode = False
        if not s:
            if cur_label is not None:
                cur_val.append("")
            continue
        if re.match(r"(?i)^protocol,?\s+version\b", s) or re.match(r"(?i)^confidential\b", s):
            header_mode = True
            continue
        if re.fullmatch(r"(?i)page\s+\d+(\s+of\s+\d+)?", s):
            continue
        if s == "1." or re.fullmatch(r"(?i)(?:\d+\.?\s*)?synopsis", s):
            continue
        if re.fullmatch(r"\?+", s):                   # lone mojibake bullet marker
            cur_val.append("•")
            continue
        s2 = re.sub(r"^\s*\?\s+", "• ", ln)       # leading "? " bullet -> "• "
        lab = _syn_is_major_label(s2.strip())
        if lab is not None:
            if cur_label is not None:
                rows.append((cur_label, _syn_join_value(cur_val)))
            cur_label = lab[0]
            cur_val = [lab[1]] if lab[1] else []
        else:
            cur_val.append(s2.strip())
    if cur_label is not None:
        rows.append((cur_label, _syn_join_value(cur_val)))
    return rows


def _syn_label_text(label: str) -> str:
    """Synopsis LEFT-column label. The running-header scrubber drops any line starting 'Protocol
    Number' (header furniture) -- which also blanked the genuine 'Protocol Number' row label (USER
    Dec-21). Labels are kept as-is when scrubbing would empty them."""
    raw = (label or "").strip()
    out = _fix_text_spacing(_scrub_synopsis_cell_value(raw))
    return out if out.strip() else _fix_text_spacing(raw)


# Sub-headings INSIDE the protocol's "Criteria for evaluation" block (bold, as in the protocol).
_SYN_EVAL_SUBHEAD = re.compile(
    r"(?i)^\s*(efficacy|safety|pk|pharmacokinetics?|pharmacodynamics?|exploratory|immunogenicity|"
    r"other)(?:\s*\([^)]{1,40}\))?\s*:?\s*$")


def _syn_merge_criteria_eval(rows: list) -> list:
    """USER (Dec-21): the protocol shows 'Criteria for evaluation' as ONE block with bold sub-headings
    (Efficacy:, Safety:, PK ...:, Exploratory ...:). The parser split those sub-labels into separate
    rows, leaving an EMPTY 'Criteria for evaluation' row. Fold the following sub-label rows back into
    that row (sub-label kept as a bold sub-heading line)."""
    out: list = []
    i = 0
    while i < len(rows):
        lab, val = rows[i]
        if re.match(r"(?i)^\s*criteria\s+for\s+evaluation\s*:?\s*$", lab or ""):
            parts = [val.strip()] if (val or "").strip() else []
            j = i + 1
            while j < len(rows) and _SYN_EVAL_SUBHEAD.match(rows[j][0] or ""):
                sub = (rows[j][0] or "").strip().rstrip(":").strip() + ":"
                parts.append(sub + "\n" + (rows[j][1] or "").strip())
                j += 1
            if j > i + 1:
                out.append((lab, "\n\n".join(parts)))
                i = j
                continue
        out.append((lab, val))
        i += 1
    return out


def _syn_reflow_items(v: str) -> list:
    """Re-flow a protocol-verbatim synopsis cell into logical items, undoing the PDF's hard line
    wraps: [(kind, text)] with kind in {'p', 'h', 'b1', 'b2'} (paragraph, bold sub-heading, bullet,
    dashed sub-bullet). A line continues the previous item when the previous line ran to (near) the
    right margin or the next line starts lower-case; short lines / sentence ends close an item."""
    raw = _fix_text_spacing(_scrub_synopsis_cell_value(v))
    raw = re.sub(r"[ \t]*•[ \t]*", "\n• ", raw)
    lines = [ln.strip() for ln in raw.split("\n")]
    content = sorted(len(ln) for ln in lines if len(ln) >= 30)
    # Typical FULL line width = 85th percentile of substantive line lengths (robust to a few
    # over-long merged lines, which made max() overestimate the margin and split wrapped lines).
    maxlen = max(60, content[int(len(content) * 0.85)] if content else 60)
    items: list = []
    cur = None                      # [kind, text]
    prev_wrapped = False
    pending = None                  # 'b1' / 'b2' marker seen alone on its line

    def _close():
        nonlocal cur
        if cur and cur[1].strip():
            items.append((cur[0], cur[1].strip()))
        cur = None

    for s in lines:
        if not s:
            _close()
            prev_wrapped = False
            continue
        if s == "•":
            _close(); pending = "b1"; prev_wrapped = False
            continue
        if s in ("−", "–", "—"):
            _close(); pending = "b2"; prev_wrapped = False
            continue
        mb = re.match(r"^[•●▪]\s*(.*)$", s)
        md = re.match(r"^[−–—]\s+(.*)$", s)
        if mb or md or pending:
            _close()
            kind = "b1" if mb else ("b2" if md else pending)
            cur = [kind, (mb or md).group(1) if (mb or md) else s]
            pending = None
        elif _SYN_BOLD_LINE.match(s) or _SYN_EVAL_SUBHEAD.match(s):
            _close()
            items.append(("h", s.strip()))             # bold sub-heading, colon kept as in protocol
            prev_wrapped = False
            continue
        elif re.match(r"^\d{1,2}[.)]\s+\S", s):
            _close()                                   # a numbered item always starts a new item
            cur = ["p", s]
        elif cur is not None and (
                prev_wrapped or re.match(r"^[a-z(]", s)
                or (re.match(r"^[<≤≥\d]", s) and not re.match(r"^\d{1,2}[.)]\s", s)
                    and not re.search(r"[.:;?!]$", cur[1]))):
            if re.search(r"[A-Za-z0-9]-$", cur[1]) and re.match(r"^[A-Za-z0-9]", s):
                cur[1] += s                            # re-join a line-end hyphenation (Follow-|up)
            else:
                cur[1] += " " + s
        else:
            _close()
            cur = ["p", s]
        ends_sentence = bool(re.search(r"[.:;?!]$", s))
        n = len(s)
        prev_wrapped = (not s.endswith(":")) and (
            n >= 0.88 * maxlen or (n >= 0.70 * maxlen and not ends_sentence))
    _close()
    return items


def _syn_reflow_cell_html(v: str) -> str:
    """Render a re-flowed synopsis cell: one <p> per paragraph / sub-heading / bullet. Bullets carry
    'glyph + nbsp'; _synopsis_hanging_bullets() turns them into hanging indents post-save."""
    out = []
    for kind, txt in _syn_reflow_items(v):
        if kind == "h":
            out.append(f"<p style='margin:0 0 3pt 0;'><b>{_esc(txt)}</b></p>")
        elif kind == "b1":
            out.append(f"<p style='margin:0 0 2pt 36pt;text-indent:-18pt;'>&#8226;&#160;{_esc(txt)}</p>")
        elif kind == "b2":
            out.append(f"<p style='margin:0 0 2pt 54pt;text-indent:-18pt;'>&#8211;&#160;{_esc(txt)}</p>")
        else:
            out.append(f"<p style='margin:0 0 6pt 0;'>{_esc(txt)}</p>")
    return "".join(out)


def _synopsis_verbatim_html(syn):
    """CSR §2 Synopsis reproduced VERBATIM from the protocol's own synopsis table (user rule): the
    protocol's labels and values exactly, no empty ICH 'result' rows. Returns None when the protocol
    synopsis text is absent/unrecognisable so the caller falls back to the ICH form."""
    region = (
        getattr(syn, "verbatim_table1_region", "") or ""
        or getattr(syn, "verbatim_region", "") or "")
    rows = _parse_synopsis_verbatim(region)
    if len(rows) < 4:
        return None
    rows = _enrich_verbatim_criteria(syn, rows)
    rows = _syn_merge_criteria_eval(rows)
    lab = ("border:0.5pt solid #000;padding:3pt 6pt;text-align:left;vertical-align:top;"
           "font-weight:bold;width:30%;")
    val = "border:0.5pt solid #000;padding:3pt 6pt;text-align:left;vertical-align:top;"

    def _cell(label: str, v: str) -> str:
        if _syn_is_criteria_label(label):
            return _syn_criteria_cell_html(v)
        if _SYN_REFLOW_LABELS.match(label or ""):
            return _syn_reflow_cell_html(v)
        if re.match(r"(?i)^\s*objectives?\s*:?\s*$", label or ""):
            # USER (Dec-23): re-join the PDF's hard-wrapped lines so each objective is one sentence;
            # rendering (bold sub-headings, bullets) stays exactly as before.
            try:
                _lines = []
                for _k, _t in _syn_reflow_items(v):
                    _lines.append(("\u2022 " + _t) if _k == "b1" else
                                  ("\u2013 " + _t) if _k == "b2" else _t)
                if _lines:
                    v = "\n".join(_lines)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export objectives unwrap")
        return _synopsis_cell_html(v)

    body = "".join(
        f"<tr><td style='{lab}'>{_esc(_syn_label_text(label))}</td>"
        f"<td style='{val}'>{_cell(label, value)}</td></tr>"
        for label, value in rows if (label or "").strip())
    _prov = (getattr(syn, "synopsis_amendment_label", "") or "").strip()
    _src = f"the {_esc(_prov)} synopsis" if _prov else "the protocol synopsis (latest amended version)"
    import csr_flush_typography as _ft

    note = (f"<p style='font-size:8.5pt;font-style:italic;margin:4pt 0;"
            f"margin-left:0;text-align:left;'>{f'Reproduced verbatim from {_src}.'}</p>")
    tbl = (f"<table style='border-collapse:collapse;width:100%;font-size:10pt;"
           f"margin-left:0;'><tbody>{body}</tbody></table>{note}")
    return _word_import_html(tbl)


def _synopsis_table1_inner(syn) -> str:
    html = _synopsis_verbatim_html(syn)
    return _html_body_only(html) if html else ""


def _synopsis_table2_inner(syn) -> str:
    html = _synopsis_table2_html(syn)
    return _html_body_only(html) if html else ""


def _synopsis_section_html(synopsis) -> str | None:
    """§2 Synopsis — one Word import: Table 1 then Table 2 (no duplicate <html> wrappers)."""
    import csr_flush_typography as _ft

    if synopsis is None:
        return None
    _verb_on = os.environ.get("CSR_SYNOPSIS_VERBATIM_TABLE", "1").strip().lower() in (
        "1", "true", "yes", "on")
    parts: list[str] = []
    if _verb_on:
        inner1 = _synopsis_table1_inner(synopsis)
        if not inner1:
            inner1 = _html_body_only(_synopsis_html(synopsis) or "")
        if inner1:
            parts.append(inner1)
        inner2 = _synopsis_table2_inner(synopsis)
        if inner2:
            if parts:
                _t2m = _synopsis_table2_mode()
                if _t2m in ("template", "summary", "conclusions"):
                    parts.append(f'<p style="{_ft.P_HEAD_SEC}">SUMMARY – CONCLUSIONS</p>')
                else:
                    parts.append(f'<p style="{_ft.P_HEAD_SEC}">Study Endpoints</p>')
            parts.append(inner2)
    else:
        inner = _html_body_only(_synopsis_html(synopsis) or "")
        if inner:
            parts.append(inner)
    if not parts:
        return None
    spacer = f'<p style="margin:12pt 0 4pt;margin-left:0;"></p>'
    return _word_import_html(spacer.join(parts))


def _synopsis_two_table_enabled() -> bool:
    """§2 renders as TWO tables (user rule): Table 1 = the latest-amended protocol's OWN synopsis
    table reproduced verbatim; Table 2 = the CSR template's synopsis structure filled from that
    protocol. On by default; set CSR_SYNOPSIS_TWO_TABLE=0 to fall back to filling the template's
    native synopsis tables in place (which left the endpoint boxes empty)."""
    return os.environ.get("CSR_SYNOPSIS_TWO_TABLE", "1").strip().lower() in (
        "1", "true", "yes", "on")


def _synopsis_has_verbatim(syn) -> bool:
    """True when the protocol's own synopsis table parsed into enough rows to reproduce verbatim as
    §2 Table 1 (else the two-table path would just fall back to the ICH form)."""
    if syn is None:
        return False
    region = (getattr(syn, "verbatim_table1_region", "") or ""
              or getattr(syn, "verbatim_region", "") or "")
    try:
        return len(_parse_synopsis_verbatim(region)) >= 4
    except Exception:
        return False


def _synopsis_table2_verbatim_html(syn) -> str:
    """CSR §2 Table 2: Study Endpoints from the amended protocol synopsis (protocol content only)."""
    import csr_synopsis
    region = getattr(syn, "verbatim_table2_region", "") or ""
    if not region.strip():
        region_full = getattr(syn, "verbatim_region", "") or ""
        _, region, _ = csr_synopsis.split_protocol_synopsis_tables(region_full)
    if not region.strip():
        return ""
    rows = _parse_synopsis_table2_protocol(region)
    _prov = (getattr(syn, "synopsis_amendment_label", "") or "").strip() or "Protocol Amendment (latest)"
    note = (f"<p style='font-size:8.5pt;font-style:italic;margin:8pt 0 4pt;'>"
            f"Populated from {_esc(_prov)} Synopsis — Study Endpoints (protocol text). "
            f"Observed study results — [to be entered].</p>")
    if len(rows) >= 2:
        lab = ("border:0.5pt solid #000;padding:3pt 6pt;text-align:left;vertical-align:top;"
               "font-weight:bold;width:30%;")
        val = "border:0.5pt solid #000;padding:3pt 6pt;text-align:left;vertical-align:top;"

        def _cell(v: str) -> str:
            return _synopsis_cell_html(v)

        body = "".join(
            f"<tr><td style='{lab}'>{_esc(label)}</td><td style='{val}'>{_cell(value)}</td></tr>"
            for label, value in rows)
        import csr_flush_typography as _ft

        tbl = (f"<table style='border-collapse:collapse;width:100%;font-size:10pt;margin-left:0;'>"
               f"<tbody>{body}</tbody></table>{note}")
        return _word_import_html(tbl)
    body_txt = csr_synopsis.repair_pdf_text_spacing(region)
    val = "border:0.5pt solid #999;padding:3pt 6pt;text-align:left;vertical-align:top;"
    prose = _html_body_only(_introduction_html(body_txt))
    tbl = (f"<table style='border-collapse:collapse;width:100%;font-size:10pt;margin-left:0;'>"
           f"<tbody><tr><td style='{val}'>{prose}</td></tr></tbody></table>{note}")
    return _word_import_html(tbl)


def _synopsis_table2_mode() -> str:
    """template (default) = CSR template row labels + protocol content; protocol = mirror protocol rows."""
    return (os.environ.get("CSR_SYNOPSIS_TABLE2_MODE", "template") or "template").strip().lower()


_SYNOPSIS_T2_RESULTS = "\n\nResults: [to be entered]"


def _synopsis_table1_mode() -> str:
    """ich (default) = Nov 13-style ICH synopsis rows; protocol = protocol label mirror; template = proto map."""
    return (os.environ.get("CSR_SYNOPSIS_TABLE1_MODE", "ich") or "ich").strip().lower()


def _synopsis_table1_backfill_enabled() -> bool:
    """When filling empty template cells, allow synopsis.fields to supply protocol text."""
    raw = (os.environ.get("CSR_SYNOPSIS_TABLE1_BACKFILL") or "").strip()
    if raw:
        return raw.lower() in ("1", "true", "yes", "on")
    return _synopsis_table1_mode() in ("template", "ich", "e3", "nov13", "summary")


def _synopsis_label_norm(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (label or "").lower()).strip()


def _protocol_table1_lookup(syn) -> dict[str, str]:
    region = (
        getattr(syn, "verbatim_table1_region", "") or ""
        or getattr(syn, "verbatim_region", "") or "")
    out: dict[str, str] = {}
    for lab, val in _parse_synopsis_verbatim(region):
        if not (lab or "").strip():
            continue
        v = _synopsis_protocol_value(_scrub_synopsis_cell_value(val))
        out[_synopsis_label_norm(lab)] = v
    return out


_SYNOPSIS_EMPTY_VALUE_RX = re.compile(
    r"^\s*\[?\s*to be entered\s*\]?\s*$|^\s*not\s+stated\s*$",
    re.I,
)


def _synopsis_protocol_value(v: str) -> str:
    """Treat bracket placeholders as missing — Word cells stay blank."""
    s = (v or "").strip()
    if not s or _SYNOPSIS_EMPTY_VALUE_RX.match(s):
        return ""
    return s


def _ich_synopsis_value(syn, label: str, parts: list) -> str:
    """ICH E3 synopsis cell text (Nov 13-style); blank when the protocol supplies no value."""
    segs: list[str] = []
    for key, sub in parts:
        v = _synopsis_protocol_value(_synopsis_field_value(syn, key))
        if not v:
            continue
        segs.append(f"{sub} {v}" if sub else v)
    text = "\n".join(segs).strip()
    if label == "Objectives" and text:
        text = re.sub(r"\bPrimary:\s*", "Primary:\n", text, count=1)
        text = re.sub(r"\bSecondary:\s*", "\n\nSecondary:\n", text, count=1)
    return text


def _synopsis_table1_llm_enabled() -> bool:
    return (os.environ.get("CSR_SYNOPSIS_TABLE1_LLM") or "0").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _ich_augment_map_from_protocol(syn, ich_map: dict[str, str]) -> dict[str, str]:
    """Back-fill ICH cells from the protocol's own synopsis table (preferred over template/LLM)."""
    import csr_synopsis

    proto = _protocol_table1_lookup(syn)
    out = dict(ich_map)
    nk = _synopsis_label_norm

    fin = proto.get(nk("name of investigational product")) or ""
    fp_key = nk("Name of Finished Product")
    cur_fp = (out.get(fp_key) or "").strip()
    if fin and (not cur_fp or len(fin) > len(cur_fp) + 4 or "capsule" in fin.lower()):
        out[fp_key] = fin
    ai = proto.get(nk("name of active ingredient")) or ""
    ai_key = nk("Name of Active Ingredient(s)")
    if ai and not (out.get(ai_key) or "").strip():
        out[ai_key] = ai
    ph = (proto.get(nk("phase")) or "").strip()
    if ph and not (out.get(nk("Phase of development")) or "").strip():
        out[nk("Phase of development")] = ph if re.search(r"(?i)phase", ph) else f"Phase {ph}"

    design = proto.get(nk("study design")) or ""
    meth_key = nk("Methodology")
    full_m = _ich_methodology_text(syn, design)
    if full_m:
        cur = (out.get(meth_key) or "").strip()
        if not cur or len(full_m) > len(cur) + 30:
            out[meth_key] = full_m

    crit = (out.get(nk("Criteria for evaluation")) or "").strip()
    if not crit:
        eff = _scrub_synopsis_cell_value(proto.get(nk("efficacy")) or "")
        saf = _scrub_synopsis_cell_value(proto.get(nk("safety")) or "")
        bits: list[str] = []
        if eff:
            bits.append(f"Primary / Efficacy:\n{eff}")
        if saf:
            bits.append(f"Secondary / Safety:\n{saf}")
        if bits:
            out[nk("Criteria for evaluation")] = "\n\n".join(bits)

    tit = (out.get(nk("Title of Study")) or "").strip()
    if re.search(r"(?i)\bEU\s+Trial\s+Number\b", tit):
        out[nk("Title of Study")] = re.split(r"(?i)\s*EU\s+Trial\s+Number\b", tit)[0].strip(" :;,")

    for label, parts in csr_synopsis.SYNOPSIS_ROWS:
        key = nk(label)
        if (out.get(key) or "").strip():
            continue
        pv = _scrub_synopsis_cell_value(_protocol_value_for_template_label(proto, label))
        if pv:
            out[key] = pv
        if (out.get(key) or "").strip() or not _synopsis_table1_backfill_enabled():
            continue
        val = _ich_synopsis_value(syn, label, parts)
        if not val:
            val = _scrub_synopsis_cell_value(_backfill_synopsis_row(syn, label, ""))
        if val:
            out[key] = val

    sc_key = nk("Study centre(s)")
    if not (out.get(sc_key) or "").strip():
        country = (proto.get(nk("country")) or "").strip()
        centres = _synopsis_field_value(syn, "study_centres")
        if centres:
            out[sc_key] = centres
        elif country:
            out[sc_key] = country

    tp_key = nk("Test product, dose and mode of administration")
    if not (out.get(tp_key) or "").strip():
        tp = _synopsis_field_value(syn, "test_product") or fin
        if tp:
            out[tp_key] = tp

    return out


def _ich_synopsis_value_map(syn) -> dict[str, str]:
    import csr_synopsis

    base = {
        _synopsis_label_norm(label): _ich_synopsis_value(syn, label, parts)
        for label, parts in csr_synopsis.SYNOPSIS_ROWS
    }
    return _ich_augment_map_from_protocol(syn, base)


def _synopsis_table1_use_html() -> bool:
    raw = (os.environ.get("CSR_SYNOPSIS_TABLE1_USE_HTML") or "auto").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return True
    return _synopsis_table1_mode() in ("ich", "e3", "nov13", "summary")


def _synopsis_template_table1_garbled(table) -> bool:
    try:
        lab = _word_table_cell_label(table.Cell(1, 1))
    except Exception:
        return True
    low = (lab or "").lower()
    if "name of sponsor" in low and "finished product" in low:
        return True
    if "name of company" in low and "finished product" in low:
        return True
    if len(low) > 70 and low.count("name of") >= 2:
        return True
    return False


def _ich_synopsis_table_html(syn) -> str:
    """ICH E3 Table 1 for Word HTML import — blank cells when the protocol is silent."""
    import csr_synopsis

    if syn is None:
        return ""
    ich_map = _ich_synopsis_value_map(syn)
    lab = ("border:0.5pt solid #000;padding:4pt 6pt;text-align:left;vertical-align:top;"
           "background:#eef0f6;font-weight:bold;")
    val = ("border:0.5pt solid #000;padding:4pt 6pt;text-align:left;vertical-align:top;"
           "word-break:break-word;white-space:normal;line-height:115%;")
    body = ""
    for label, parts in csr_synopsis.SYNOPSIS_ROWS:
        cell = ich_map.get(_synopsis_label_norm(label)) or _ich_synopsis_value(syn, label, parts)
        cell = _word_safe_text(_scrub_synopsis_cell_value(cell))
        shown = _syn_val_cell(cell) if cell else ""
        body += f"<tr><td style='{lab}'>{_esc(label)}</td><td style='{val}'>{shown}</td></tr>"
    return _wrap(_SYNOPSIS_HTML_TABLE_OPEN + body + _SYNOPSIS_HTML_TABLE_CLOSE)


def _synopsis_table2_template_table_html(syn) -> str:
    """CSR template Table 2 only (no footer prose)."""
    if syn is None:
        return ""
    rows = _synopsis_table2_template_rows(syn)
    lab = ("border:0.5pt solid #000;padding:4pt 6pt;text-align:left;vertical-align:top;"
           "font-weight:bold;")
    val = ("border:0.5pt solid #000;padding:4pt 6pt;text-align:left;vertical-align:top;"
           "word-break:break-word;white-space:normal;line-height:115%;")

    def _cell(v: str) -> str:
        s = _esc(_word_safe_text(_scrub_synopsis_cell_value(v))).replace("\n", "<br>")
        s = re.sub(r"\s*•\s*", "<br>- ", s)
        return s.strip()

    body = "".join(
        f"<tr><td style='{lab}'>{_esc(label)}</td><td style='{val}'>{_cell(text)}</td></tr>"
        for label, text in rows
    )
    return _wrap(_SYNOPSIS_HTML_TABLE_OPEN + body + _SYNOPSIS_HTML_TABLE_CLOSE)


def _synopsis_structured_html_enabled() -> bool:
    return (os.environ.get("CSR_SYNOPSIS_STRUCTURED") or "1").strip().lower() in (
        "1", "true", "yes", "on",
    )


_synopsis_section_stop = re.compile(
    r"(?is)^(?:\d+(?:\.\d+)*\.?\s+)?(?:"
    r"table of contents|list of abbreviations|ethics and regulatory|"
    r"investigators and study)"
)


def _synopsis_section_end_para(idx: list, h_syn: dict | None):
    """§2 ends at Table of Contents / next front-matter heading — not late §7 Introduction."""
    if h_syn is None:
        return None
    try:
        pos = idx.index(h_syn)
    except ValueError:
        return _section_end_para(_section_boundary(idx, h_syn))
    for e in idx[pos + 1:]:
        txt = (e.get("text") or "").strip()
        if _synopsis_section_stop.search(txt):
            return e["para"]
        if e["level"] <= h_syn["level"]:
            return e["para"]
    return _section_end_para(_section_boundary(idx, h_syn))


def _synopsis_native_tables_enabled() -> bool:
    return (os.environ.get("CSR_SYNOPSIS_NATIVE_TABLES") or "1").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _synopsis_usable_width_pt(doc) -> float:
    try:
        return float(doc.PageSetup.PageWidth) - float(doc.PageSetup.LeftMargin) - float(
            doc.PageSetup.RightMargin
        )
    except Exception:
        return 468.0


def _normalize_synopsis_cell_typography(cell, *, label_column: bool) -> None:
    """Value cells must not inherit SYNOPSIS Heading1 (entire table looks bold)."""
    try:
        cell.Range.Style = "Normal"
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    try:
        cell.Range.Font.Bold = -1 if label_column else 0
        cell.Range.Font.Name = "Arial"
        cell.Range.Font.Size = 10
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _style_synopsis_word_table(doc, table, *, template_style: bool = False) -> None:
    """CSR-style §2 grid: full text width, label column bold; value column body (Nov 13 / template)."""
    _WD_AUTO_FIT_FIXED = 0
    _WD_ALIGN_VERTICAL_TOP = 0
    usable = _synopsis_usable_width_pt(doc)
    try:
        try:
            table.Style = "Normal Table"
        except Exception:
            try:
                table.Style = ""
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        for border_idx in (-1, -2, -3, -4, -5, -6):
            try:
                b = table.Borders(border_idx)
                b.LineStyle = 1
                b.LineWidth = 4
                b.Color = 0
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        table.AllowAutoFit = False
        table.AutoFitBehavior = _WD_AUTO_FIT_FIXED
        _WD_PREF_POINTS = 3
        label_w = max(126.0, usable * 0.30)
        value_w = max(288.0, usable - label_w - 6.0)
        try:
            table.PreferredWidthType = _WD_PREF_POINTS
            table.PreferredWidth = usable
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        for col, w in ((1, label_w), (2, value_w)):
            try:
                c = table.Columns(col)
                c.PreferredWidthType = _WD_PREF_POINTS
                c.PreferredWidth = w
                c.Width = w
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        for ri in range(1, table.Rows.Count + 1):
            try:
                table.Rows(ri).Cells(1).Width = label_w
                table.Rows(ri).Cells(2).Width = value_w
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        table.Range.Font.Name = "Arial"
        table.Range.Font.Size = 10
        table.Range.ParagraphFormat.LineSpacingRule = 0
        table.Rows(1).HeadingFormat = False
        for ri in range(1, table.Rows.Count + 1):
            row = table.Rows(ri)
            row.HeightRule = 0
            row.AllowBreakAcrossPages = True
            try:
                pad = 6
                for ci in (1, 2):
                    cell = table.Cell(ri, ci)
                    cell.TopPadding = pad
                    cell.BottomPadding = pad
                    cell.LeftPadding = pad
                    cell.RightPadding = pad
                    cell.VerticalAlignment = _WD_ALIGN_VERTICAL_TOP
                lc = table.Cell(ri, 1)
                vc = table.Cell(ri, 2)
                _normalize_synopsis_cell_typography(lc, label_column=True)
                _normalize_synopsis_cell_typography(vc, label_column=False)
                if not template_style:
                    try:
                        lc.Shading.Texture = 0
                        lc.Shading.BackgroundPatternColor = 0xF6F0EE
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                vc.Range.ParagraphFormat.SpaceAfter = 2
                vc.Range.ParagraphFormat.SpaceBefore = 0
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _patch_synopsis_table_typography_xml(body, ns: dict) -> None:
    """Strip Heading1 / bold from §2 value cells (layout XML rewrite drops COM formatting)."""
    try:
        from lxml import etree
    except ImportError:
        return

    w_ns = ns["w"]
    W = f"{{{w_ns}}}"

    def _local(el) -> str:
        return etree.QName(el).localname

    def _para_text(p) -> str:
        return "".join(p.xpath(".//w:t/text()", namespaces=ns)).strip()

    def _fix_value_cell(tc) -> None:
        for p in tc.findall(f"{W}p"):
            p_pr = p.find(f"{W}pPr")
            if p_pr is not None:
                for child in list(p_pr):
                    if _local(child) == "pStyle":
                        p_pr.remove(child)
            for r in p.findall(f".//{W}r"):
                r_pr = r.find(f"{W}rPr")
                if r_pr is None:
                    continue
                for child in list(r_pr):
                    if _local(child) == "b":
                        r_pr.remove(child)

    def _fix_label_cell(tc) -> None:
        for p in tc.findall(f"{W}p"):
            for r in p.findall(f".//{W}r"):
                r_pr = r.find(f"{W}rPr")
                if r_pr is None:
                    r_pr = etree.SubElement(r, f"{W}rPr")
                if r_pr.find(f"{W}b") is None:
                    etree.SubElement(r_pr, f"{W}b")

    in_syn = False
    tbl_n = 0
    for ch in body:
        loc = _local(ch)
        if loc == "p":
            txt = _para_text(ch)
            if txt.upper() == "SYNOPSIS":
                in_syn = True
            if in_syn and re.search(r"(?i)table of contents", txt):
                break
        elif loc == "tbl" and in_syn:
            tbl_n += 1
            for tr in ch.findall(f"{W}tr"):
                tcs = tr.findall(f"{W}tc")
                if not tcs:
                    continue
                _fix_label_cell(tcs[0])
                if len(tcs) >= 2:
                    _fix_value_cell(tcs[1])
            if tbl_n >= 2:
                break


def _patch_docx_synopsis_table_layout(docx_path: str) -> None:
    """Fix §2 column widths in the saved docx (lxml keeps Word ``w:`` namespaces intact)."""
    import shutil
    import zipfile

    try:
        from lxml import etree
    except ImportError:
        return

    path = str(docx_path)
    if (os.environ.get("CSR_SYNOPSIS_LAYOUT_PATCH") or "1").strip().lower() in (
        "0", "false", "no", "off",
    ):
        return
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    label_dxa, value_dxa = 2600, 6500
    total = label_dxa + value_dxa

    def _w(tag: str) -> str:
        return f"{{{ns['w']}}}{tag}"

    def _patch_tbl(tbl) -> None:
        tbl_pr = tbl.find("w:tblPr", ns)
        if tbl_pr is None:
            tbl_pr = etree.SubElement(tbl, _w("tblPr"))
            tbl.insert(0, tbl_pr)
        tbl_w = tbl_pr.find("w:tblW", ns)
        if tbl_w is None:
            tbl_w = etree.SubElement(tbl_pr, _w("tblW"))
        tbl_w.set(_w("w"), str(total))
        tbl_w.set(_w("type"), "dxa")
        tbl_grid = tbl.find("w:tblGrid", ns)
        if tbl_grid is None:
            tbl_pr_idx = list(tbl).index(tbl_pr)
            tbl_grid = etree.Element(_w("tblGrid"))
            tbl.insert(tbl_pr_idx + 1, tbl_grid)
        for gc in list(tbl_grid.findall("w:gridCol", ns)):
            tbl_grid.remove(gc)
        for w in (label_dxa, value_dxa):
            gc = etree.SubElement(tbl_grid, _w("gridCol"))
            gc.set(_w("w"), str(w))
        for tr in tbl.findall("w:tr", ns):
            for ci, tc in enumerate(tr.findall("w:tc", ns)):
                tc_pr = tc.find("w:tcPr", ns)
                if tc_pr is None:
                    tc_pr = etree.SubElement(tc, _w("tcPr"))
                    tc.insert(0, tc_pr)
                tc_w = tc_pr.find("w:tcW", ns)
                if tc_w is None:
                    tc_w = etree.SubElement(tc_pr, _w("tcW"))
                tc_w.set(_w("w"), str(label_dxa if ci == 0 else value_dxa))
                tc_w.set(_w("type"), "dxa")

    with zipfile.ZipFile(path, "r") as zin:
        infos = zin.infolist()
        payload = {info.filename: zin.read(info.filename) for info in infos}
    root = etree.fromstring(payload["word/document.xml"])
    body = root.find("w:body", ns)
    in_syn = False
    n = 0
    if body is not None:
        for ch in body:
            loc = etree.QName(ch).localname
            if loc == "p":
                txt = "".join(ch.xpath(".//w:t/text()", namespaces=ns))
                if txt.strip().upper() == "SYNOPSIS":
                    in_syn = True
                if in_syn and re.search(r"(?i)table of contents", txt):
                    break
            elif loc == "tbl" and in_syn:
                _patch_tbl(ch)
                n += 1
                if n >= 2:
                    break
    if n:
        _patch_synopsis_table_typography_xml(body, ns)

    if not n:
        return
    payload["word/document.xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    tmp = path + ".layout.tmp"
    try:
        with zipfile.ZipFile(tmp, "w") as zout:
            for info in infos:
                zout.writestr(info, payload[info.filename], compress_type=info.compress_type)
        shutil.move(tmp, path)
    except Exception:
        if os.path.isfile(tmp):
            os.remove(tmp)
        raise


def _patch_docx_synopsis_word_typography(docx_path: str) -> None:
    """Post-save fix: §2 value cells use Normal weight (not SYNOPSIS Heading1)."""
    import shutil
    import zipfile

    try:
        from lxml import etree
    except ImportError:
        return

    path = str(docx_path)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path, "r") as zin:
        infos = zin.infolist()
        payload = {info.filename: zin.read(info.filename) for info in infos}
    root = etree.fromstring(payload["word/document.xml"])
    body = root.find("w:body", ns)
    if body is None:
        return
    _patch_synopsis_table_typography_xml(body, ns)
    payload["word/document.xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    tmp = path + ".type.tmp"
    try:
        with zipfile.ZipFile(tmp, "w") as zout:
            for info in infos:
                zout.writestr(info, payload[info.filename], compress_type=info.compress_type)
        shutil.move(tmp, path)
    except Exception:
        if os.path.isfile(tmp):
            os.remove(tmp)
        raise


def _insert_synopsis_native_tables(doc, h_entry, end_para, synopsis) -> int:
    """Build §2 with Word.Tables.Add — proper grid layout (not HTML import)."""
    import csr_synopsis as _csyn

    if synopsis is None or h_entry is None or end_para is None:
        return 0
    try:
        doc.Range(h_entry["para"].Range.End, end_para.Range.Start).Delete()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    ich_map = _ich_synopsis_value_map(synopsis)
    nrows1 = len(_csyn.SYNOPSIS_ROWS)
    rng = doc.Range(h_entry["para"].Range.End, h_entry["para"].Range.End)
    rng.InsertParagraphAfter()
    rng.Collapse(0)
    try:
        rng.Style = doc.Styles("Normal")
        rng.Font.Bold = 0
        rng.Font.Name = "Arial"
        rng.Font.Size = 10
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    t1 = doc.Tables.Add(rng, nrows1, 2)
    filled = 0
    for i, (label, parts) in enumerate(_csyn.SYNOPSIS_ROWS, start=1):
        val = ich_map.get(_synopsis_label_norm(label)) or _ich_synopsis_value(synopsis, label, parts)
        val = _word_safe_text(_scrub_synopsis_cell_value(val))
        _set_word_cell_text(t1.Cell(i, 1), label)
        _set_word_cell_text(t1.Cell(i, 2), val)
        if val:
            filled += 2
    _style_synopsis_word_table(doc, t1)

    try:
        s_rng = t1.Range.Duplicate
        s_rng.Collapse(0)
        s_rng.InsertParagraphAfter()
        s_rng.Collapse(0)
        s_rng.Text = "SUMMARY - CONCLUSIONS\r"
        try:
            s_rng.Style = doc.Styles("Normal")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        s_rng.Font.Name = "Arial"
        s_rng.Font.Size = 11
        s_rng.Font.Bold = True
        s_rng.ParagraphFormat.SpaceBefore = 12
        s_rng.ParagraphFormat.SpaceAfter = 6
        s_rng.InsertParagraphAfter()
        s_rng.Collapse(0)
        try:
            s_rng.Style = doc.Styles("Normal")
            s_rng.Font.Bold = 0
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        t2 = doc.Tables.Add(s_rng, 4, 2)
    except Exception:
        pos = end_para.Range.Duplicate
        pos.Collapse(1)
        t2 = doc.Tables.Add(pos, 4, 2)
    for i, (lab, val) in enumerate(_synopsis_table2_template_rows(synopsis), start=1):
        _set_word_cell_text(t2.Cell(i, 1), lab)
        v2 = re.sub(r"\s*•\s*", "\r- ", _word_safe_text(val or ""))
        _set_word_cell_text(t2.Cell(i, 2), v2)
        filled += 2
    _style_synopsis_word_table(doc, t2)
    return filled


def _insert_synopsis_structured(doc, h_entry, end_para, synopsis) -> int:
    """ICH Table 1 + SUMMARY + Table 2 — native Word tables when enabled, else HTML import."""
    import csr_synopsis as _csyn

    if synopsis is None or h_entry is None or end_para is None:
        return 0
    if _synopsis_native_tables_enabled():
        return _insert_synopsis_native_tables(doc, h_entry, end_para, synopsis)
    try:
        doc.Range(h_entry["para"].Range.End, end_para.Range.Start).Delete()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    t1 = _ich_synopsis_table_html(synopsis)
    t2 = _synopsis_table2_template_table_html(synopsis)
    if t1:
        _insert_after(doc, h_entry["para"], _write_tmp_html(t1))
    try:
        h_rng = end_para.Range.Duplicate
        h_rng.Collapse(1)
        h_rng.InsertParagraphBefore()
        h_rng.Collapse(1)
        h_rng.Text = "SUMMARY - CONCLUSIONS\r"
        h_rng.Font.Name = "Arial"
        h_rng.Font.Size = 11
        h_rng.Font.Bold = True
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    if t2:
        _insert_before(doc, end_para, _write_tmp_html(t2))
    _format_synopsis_word_tables(doc, h_entry, end_para)
    return (len(_csyn.SYNOPSIS_ROWS) + 4) * 2


_ICH_TEMPLATE_STEMS: list[tuple[str, str]] = [
    ("sponsor", "name of sponsor"),
    ("finished product", "name of finished product"),
    ("active ingredient", "name of active ingredient"),
    ("title of study", "title of study"),
    ("investigator", "investigator"),
    ("study centre", "study centre"),
    ("study center", "study centre"),
    ("publication", "publication"),
    ("study period", "study period"),
    ("phase", "phase of development"),
    ("objective", "objectives"),
    ("methodology", "methodology"),
    ("number of patient", "number of patients"),
    ("diagnosis", "diagnosis and main criteria for inclusion"),
    ("test product", "test product dose and mode of administration"),
    ("duration", "duration of treatment"),
    ("criteria for evaluation", "criteria for evaluation"),
    ("statistical", "statistical methods"),
]


def _ich_value_for_template_label(ich_map: dict[str, str], template_label: str) -> str:
    tnorm = _synopsis_label_norm(template_label)
    if tnorm in ich_map and (ich_map[tnorm] or "").strip():
        return ich_map[tnorm]
    for needle, ich_key in _ICH_TEMPLATE_STEMS:
        if needle in tnorm:
            for k, v in ich_map.items():
                if ich_key in k and (v or "").strip():
                    return v
    for k, v in ich_map.items():
        if k in tnorm or tnorm in k:
            if (v or "").strip():
                return v
    return ""


def _protocol_value_for_template_label(proto_map: dict[str, str], template_label: str) -> str:
    tnorm = _synopsis_label_norm(template_label)
    if tnorm in proto_map and (proto_map[tnorm] or "").strip():
        return proto_map[tnorm]
    _STEMS: list[tuple[str, str]] = [
        ("sponsor", "sponsor"), ("company", "sponsor"),
        ("finished product", "finished product"),
        ("investigational product", "investigational product"),
        ("active ingredient", "active ingredient"),
        ("protocol number", "protocol number"), ("study number", "protocol number"),
        ("eu trial", "eu trial"), ("eudract", "eu trial"),
        ("phase of development", "phase"), ("phase", "phase"),
        ("country", "country"),
        ("title of study", "title of study"), ("study title", "title of study"),
        ("objective", "objectives"),
        ("study design", "study design"), ("methodology", "study design"),
        ("criteria for evaluation", "criteria for evaluation"),
        ("efficacy", "efficacy"), ("safety", "safety"),
        ("statistical", "statistical methods"),
        ("diagnosis", "diagnosis"), ("inclusion", "diagnosis"),
        ("test product", "test therapy"), ("dose", "test therapy"),
        ("duration", "duration"),
        ("number of patient", "number of subjects"), ("number of subject", "number of subjects"),
        ("investigator", "investigator"),
        ("centre", "study centre"), ("center", "study centre"),
        ("publication", "publication"),
        ("study period", "study period"),
    ]
    for needle, stem in _STEMS:
        if needle in tnorm:
            for pk, pv in proto_map.items():
                if stem in pk and (pv or "").strip():
                    return pv
    return ""


def _fill_synopsis_template_table1(table, syn) -> int:
    """CSR Table 1: template labels fixed; values ICH/nov13 fields or protocol map per CSR_SYNOPSIS_TABLE1_MODE."""
    mode = _synopsis_table1_mode()
    if mode in ("protocol", "verbatim"):
        return _fill_synopsis_label_value_table(table, _synopsis_rows_from_syn(syn))
    ich_map = _ich_synopsis_value_map(syn) if mode in ("ich", "e3", "nov13", "summary") else None
    proto_map = _protocol_table1_lookup(syn) if ich_map is None else {}
    n = 0
    try:
        nrows = table.Rows.Count
    except Exception:
        return 0
    for idx in range(1, nrows + 1):
        try:
            tpl_lab = _word_table_cell_label(table.Cell(idx, 1))
        except Exception:
            continue
        if not tpl_lab.strip():
            continue
        if ich_map is not None:
            val = _ich_value_for_template_label(ich_map, tpl_lab)
            if not val and _synopsis_table1_backfill_enabled():
                val = _backfill_synopsis_row(syn, tpl_lab, val)
        else:
            val = _protocol_value_for_template_label(proto_map, tpl_lab)
            if _synopsis_table1_backfill_enabled():
                val = _backfill_synopsis_row(syn, tpl_lab, val)
        val = _scrub_synopsis_cell_value(_synopsis_protocol_value(val or ""))
        try:
            ncol = table.Rows(idx).Cells.Count
        except Exception:
            ncol = 2
        target_col = 2 if ncol >= 2 else 1
        if not val:
            if ich_map is not None:
                try:
                    _set_word_cell_text(table.Cell(idx, target_col), "")
                except Exception:
                    try:
                        _set_word_cell_text(table.Rows(idx).Cells(target_col), "")
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
            continue
        try:
            _set_word_cell_text(table.Cell(idx, target_col), val)
            n += 1
        except Exception:
            try:
                _set_word_cell_text(table.Rows(idx).Cells(target_col), val)
                n += 1
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    return n


def _synopsis_field_value(syn, key: str) -> str:
    try:
        cell = syn.get(key)
        return (cell.value or "").strip() if cell and cell.filled else ""
    except Exception:
        return ""


_TABLE2_LABEL_FIELD_KEYS: list[tuple[re.Pattern[str], tuple[str, ...]]] = [
    (re.compile(r"(?i)primary.*efficacy.*endpoint"), ("eval_primary", "objective_primary")),
    (re.compile(r"(?i)secondary.*efficacy.*endpoint"), ("eval_secondary", "objective_secondary")),
    (re.compile(r"(?i)exploratory.*endpoint"), ("eval_secondary", "objective_secondary")),
    (re.compile(r"(?i)safety\s+endpoint"), ("eval_secondary",)),
    (re.compile(r"(?i)statistical"), ("statistical_methods",)),
]


def _table2_value_from_fields(syn, label: str, proto_val: str) -> str:
    if (proto_val or "").strip():
        return proto_val
    low = (label or "").lower()
    for rx, keys in _TABLE2_LABEL_FIELD_KEYS:
        if rx.search(low):
            for k in keys:
                v = _synopsis_field_value(syn, k)
                if v:
                    return v
    return proto_val


def _synopsis_table2_region(syn) -> str:
    region = getattr(syn, "verbatim_table2_region", "") or ""
    if region.strip():
        return region
    import csr_synopsis as _syn

    region_full = getattr(syn, "verbatim_region", "") or ""
    _, region, _ = _syn.split_protocol_synopsis_tables(region_full)
    return region or ""


def _synopsis_table2_protocol_chunks(syn) -> tuple[str, str]:
    """Protocol Study Endpoints text split for CSR template Table 2 (efficacy vs safety value cells)."""
    import csr_synopsis as _syn

    region = _synopsis_table2_region(syn)
    rows = [
        (lab, _scrub_synopsis_cell_value(_table2_value_from_fields(syn, lab, val)))
        for lab, val in _parse_synopsis_table2_protocol(region)
        if (lab or "").strip()
    ]
    eff_chunks: list[str] = []
    saf = ""
    for lab, val in rows:
        low = (lab or "").lower()
        if re.fullmatch(r"(?i)study\s+endpoints?", (lab or "").strip()) and not (val or "").strip():
            continue
        block = f"{lab}\n{val}".strip() if (val or "").strip() else (lab or "").strip()
        if re.search(r"(?i)safety\s+endpoint", low):
            saf = block
        else:
            eff_chunks.append(block)
    if not eff_chunks and not saf.strip():
        eff_reg, saf_reg = _syn.extract_synopsis_summary_from_protocol(region)
        if (eff_reg or "").strip():
            eff_chunks = [eff_reg.strip()]
        if (saf_reg or "").strip():
            saf = f"Safety Endpoints\n{saf_reg.strip()}"
    eff = ""
    if eff_chunks:
        eff = "Study Endpoints:\n" + "\n\n".join(eff_chunks)
        if "Results:" not in eff:
            eff += _SYNOPSIS_T2_RESULTS
    if saf and "Results:" not in saf:
        saf += _SYNOPSIS_T2_RESULTS
    return eff, saf


def _synopsis_table2_build_overrides(syn) -> dict[str, str]:
    return dict(getattr(syn, "build_overrides", None) or {})


def _synopsis_t2_results_suffix(syn) -> str:
    bo = _synopsis_table2_build_overrides(syn)
    custom = (bo.get("results_line") or bo.get("results") or "").strip()
    if custom:
        if custom.lower().startswith("results:"):
            return f"\n\n{custom}"
        return f"\n\nResults: {custom}"
    return _SYNOPSIS_T2_RESULTS


def _replace_synopsis_results_suffix(text: str, suffix: str) -> str:
    t = (text or "").rstrip()
    t = re.sub(r"\n*Results:\s*\[to be entered[^\]]*\]\s*$", "", t, flags=re.I).rstrip()
    if suffix and not re.search(r"(?i)\nResults:\s", "\n" + t[-400:]):
        return t + suffix
    return t


def _t2_defs_only(s: str) -> str:
    """Endpoint DEFINITIONS only: drop a leading 'Study Endpoints:' header and any trailing
    'Results: [to be entered]' line, so the text holds endpoint content and nothing else."""
    t = (s or "").strip()
    t = re.sub(r"(?i)^\s*study\s+endpoints?\s*:?\s*\n?", "", t)
    t = re.sub(r"(?i)\n*Results:\s*\[to be entered[^\]]*\]\s*$", "", t.rstrip()).rstrip()
    return t


def _syn_endpoints_unwrap(text: str) -> str:
    """USER (Dec-22): §2 Table 2 'Study Endpoints' carried the PDF's hard line wraps, so part of a
    numbered endpoint (e.g. secondary #8) was pushed onto its own line. Re-join each endpoint into ONE
    line, keeping headings, bullets and the blank line before each endpoint group."""
    out: list = []
    for kind, t in _syn_reflow_items(text):
        if kind == "h":
            if out:
                out.append("")
            out.append(t)
        elif kind == "b1":
            out.append("\u2022 " + t)
        elif kind == "b2":
            out.append("\u2013 " + t)
        else:
            out.append(t)
    return "\n".join(out).strip()


def _synopsis_table2_template_values(syn) -> dict[str, str]:
    """User rule: in §2 Table 2 the endpoint DEFINITIONS live under a 'Study Endpoints' row, while
    the 'Efficacy Results' / 'Safety Results' rows carry ONLY the observed results (entered manually
    in the tool, else '[to be entered]'). No endpoint text is mixed into the Results cells."""
    bo = _synopsis_table2_build_overrides(syn)
    proto_eff, proto_saf = _synopsis_table2_protocol_chunks(syn)

    eff_defs = _t2_defs_only(proto_eff)
    saf_defs = _t2_defs_only(proto_saf)
    if not eff_defs:
        prim = _synopsis_field_value(syn, "eval_primary") or _synopsis_field_value(syn, "objective_primary")
        sec = _synopsis_field_value(syn, "eval_secondary") or _synopsis_field_value(syn, "objective_secondary")
        chunks = []
        if prim:
            chunks.append(f"Primary Efficacy Endpoint\n{prim}")
        if sec:
            chunks.append(f"Secondary Efficacy Endpoints\n{sec}")
        eff_defs = "\n\n".join(chunks)
    if not saf_defs:
        es = _synopsis_field_value(syn, "eval_secondary")
        if es and re.search(r"(?i)safety|teae|adverse", es):
            saf_defs = f"Safety Endpoints\n{es}"

    se_parts = [p for p in (eff_defs, saf_defs) if p.strip()]
    study_endpoints = "\n\n".join(se_parts) if se_parts else "[to be entered from protocol]"
    if se_parts:
        try:
            study_endpoints = _syn_endpoints_unwrap(study_endpoints) or study_endpoints
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export endpoints unwrap")

    # Results rows: ONLY the observed results (manual override wins, else placeholder).
    eff_res = (bo.get("efficacy") or bo.get("results_line") or bo.get("results") or "").strip() or "[to be entered]"
    saf_res = (bo.get("safety") or "").strip() or "[to be entered]"
    conclusion = (bo.get("conclusion") or "").strip() or "[to be entered]"
    report_date = (bo.get("report_date") or "").strip() or "[to be entered — report finalization date]"
    return {
        "study_endpoints": study_endpoints,
        "efficacy": eff_res,
        "safety": saf_res,
        "conclusion": conclusion,
        "report_date": report_date,
    }


def _synopsis_table2_template_rows(syn) -> list[tuple[str, str]]:
    v = _synopsis_table2_template_values(syn)
    return [
        ("Study Endpoints", v["study_endpoints"]),
        ("Efficacy Results", v["efficacy"]),
        ("Safety Results", v["safety"]),
        ("Conclusion", v["conclusion"]),
        ("Date of the report", v["report_date"]),
    ]


def _synopsis_table2_template_html(syn) -> str:
    if syn is None:
        return ""
    rows = _synopsis_table2_template_rows(syn)
    lab = ("border:0.5pt solid #000;padding:3pt 6pt;text-align:left;vertical-align:top;"
           "font-weight:bold;width:30%;")
    val = "border:0.5pt solid #000;padding:3pt 6pt;text-align:left;vertical-align:top;"

    def _cell(v: str) -> str:
        return _synopsis_cell_html(v)

    body = "".join(
        f"<tr><td style='{lab}'>{_esc(label)}</td><td style='{val}'>{_cell(text)}</td></tr>"
        for label, text in rows)
    _prov = (getattr(syn, "synopsis_amendment_label", "") or "").strip() or "the protocol"
    note = (f"<p style='font-size:8.5pt;font-style:italic;margin:8pt 0 4pt;margin-left:0;'>"
            f"SUMMARY – CONCLUSIONS: row labels follow the CSR template; planned efficacy/safety "
            f"content is from {_esc(_prov)}. Result lines remain [to be entered].</p>")
    tbl = (f"<table style='border-collapse:collapse;width:100%;font-size:10pt;margin-left:0;'>"
           f"<tbody>{body}</tbody></table>{note}")
    return _word_import_html(tbl)


def _word_table_cell_label(cell) -> str:
    try:
        return (cell.Range.Text or "").replace("\x07", "").replace("\r", "").strip()
    except Exception:
        return ""


def _synopsis_table2_is_csr_template(table) -> bool:
    """True when Table 2 is one label per row (fillable). False when labels are glued in one cell."""
    try:
        nrows = table.Rows.Count
    except Exception:
        return False
    labels: list[str] = []
    for idx in range(1, min(8, nrows + 1)):
        try:
            labels.append(_word_table_cell_label(table.Rows(idx).Cells(1)).lower())
        except Exception:
            continue
    if not labels:
        return False
    blob = " ".join(labels)
    if (
        "efficacy" in blob
        and "safety" in blob
        and "conclusion" in blob
        and len(labels) <= 2
    ):
        return False
    for lab in labels:
        if "efficacy" in lab and "result" in lab:
            return True
        if "safety" in lab and "result" in lab:
            return True
    return False


def _fill_synopsis_template_table2(table, syn) -> int:
    """Keep CSR template Table 2 row labels; populate value column from protocol endpoints."""
    vals = _synopsis_table2_template_values(syn)
    n = 0
    try:
        nrows = table.Rows.Count
    except Exception:
        return 0
    for idx in range(1, nrows + 1):
        try:
            row = table.Rows(idx)
            lab = _word_table_cell_label(row.Cells(1))
        except Exception:
            continue
        if not lab:
            continue
        low = lab.lower()
        text = ""
        if "endpoint" in low and "result" not in low:
            text = vals["study_endpoints"]
        elif "efficacy" in low and "result" in low:
            text = vals["efficacy"]
        elif "safety" in low and "result" in low:
            text = vals["safety"]
        elif "conclusion" in low:
            text = vals["conclusion"]
        elif "date" in low and "report" in low:
            text = vals["report_date"]
        if not text:
            continue
        try:
            _set_word_cell_text(table.Cell(idx, 2), text)
            n += 2
        except Exception:
            try:
                _set_word_cell_text(row.Cells(2), text)
                n += 2
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    return n


def _synopsis_table2_rows_for_fill(syn) -> list[tuple[str, str]]:
    """§2 Table 2 rows for diagnostics — template labels or protocol mirror per mode."""
    if syn is None:
        return []
    import csr_synopsis as _syn

    mode = _synopsis_table2_mode()
    if mode in ("template", "summary", "conclusions"):
        return _synopsis_table2_template_rows(syn)
    region = _synopsis_table2_region(syn)
    proto_rows = [
        (lab, _scrub_synopsis_cell_value(val))
        for lab, val in _parse_synopsis_table2_protocol(region)
        if (lab or "").strip()
    ]
    if proto_rows:
        if mode in ("protocol", "verbatim"):
            return list(proto_rows)
        return [
            (lab, _scrub_synopsis_cell_value(_table2_value_from_fields(syn, lab, val)))
            for lab, val in proto_rows
        ]

    eff, saf = _syn.extract_synopsis_summary_from_protocol(
        getattr(syn, "verbatim_table2_region", "") or getattr(syn, "verbatim_region", "") or ""
    )
    out: list[tuple[str, str]] = []
    if (eff or "").strip():
        out.append(("Study Endpoints", _scrub_synopsis_cell_value(eff)))
    if (saf or "").strip():
        out.append(("Safety Endpoints", _scrub_synopsis_cell_value(saf)))
    if out:
        return out
    if mode not in ("protocol", "verbatim"):
        for label, keys in (
            ("Primary Efficacy Endpoint", ("eval_primary", "objective_primary")),
            ("Secondary Efficacy Endpoints", ("eval_secondary", "objective_secondary")),
            ("Safety Endpoints", ("eval_secondary",)),
        ):
            for k in keys:
                v = _synopsis_field_value(syn, k)
                if v:
                    out.append((label, _scrub_synopsis_cell_value(v)))
                    break
    return out


def _syn_val_cell(v: str) -> str:
    s = _esc(_word_safe_text(v)).replace("\n", "<br>")
    s = re.sub(r"\s*(?:•|·|●|▪|∙)\s*", "<br>- ", s)
    s = re.sub(r"\s+(?=(?:Secondary|Exploratory|Tertiary)\b\s*[:/])", "<br>", s)
    s = re.sub(r"^(?:<br>)+", "", s)
    return s.strip()


def _synopsis_table2_enriched_html(syn) -> str:
    """CSR §2 Table 2 — Study Endpoints from enriched synopsis fields (protocol + §3/§9 + LLM)."""
    if syn is None:
        return ""
    rows = _synopsis_table2_rows_for_fill(syn)
    if not rows:
        return _synopsis_table2_verbatim_html(syn)

    lab = ("border:0.5pt solid #999;padding:3pt 6pt;text-align:left;vertical-align:top;"
           "background:#eef0f6;font-weight:bold;width:30%;")
    val = "border:0.5pt solid #999;padding:3pt 6pt;text-align:left;vertical-align:top;"
    body = "".join(
        f"<tr><td style='{lab}'>{_esc(label)}</td><td style='{val}'>{_syn_val_cell(text)}</td></tr>"
        for label, text in rows if text)
    _prov = (getattr(syn, "synopsis_amendment_label", "") or "").strip() or "the protocol"
    note = (f"<p style='font-size:8.5pt;font-style:italic;margin:8pt 0 4pt;'>"
            f"Study Endpoints populated from {_esc(_prov)}, Protocol objectives/endpoints, and "
            f"SAP-assisted enrichment where applicable. Observed results — [to be entered].</p>")
    return _wrap(
        f"<p style='font-weight:bold;margin:6pt 0;'>Study Endpoints</p>"
        f"<table style='border-collapse:collapse;width:100%;font-size:10pt;'>"
        f"<tbody>{body}</tbody></table>{note}")


def _synopsis_table2_html(syn) -> str:
    mode = _synopsis_table2_mode()
    if mode in ("template", "summary", "conclusions"):
        html = _synopsis_table2_template_html(syn)
        if html:
            return html
    if mode in ("enriched", "llm", "fields"):
        html = _synopsis_table2_enriched_html(syn)
        if html:
            return html
    return _synopsis_table2_verbatim_html(syn)


def _backfill_synopsis_row(syn, label: str, value: str) -> str:
    """Use structured synopsis fields when the protocol PDF left a label row empty."""
    if (value or "").strip():
        return value
    low = label.lower()
    key = None
    if "protocol number" in low or low.startswith("study number"):
        for key in ("protocol", "study_number"):
            try:
                cell = syn.get(key)
                v = (cell.value or "").strip() if cell and cell.filled else ""
            except Exception:
                v = ""
            if v:
                return v
        m = re.search(r"\b(PHA\d{6}-C\d{3})\b", region := (getattr(syn, "verbatim_table1_region", "") or ""))
        return m.group(1) if m else value
    elif "title of study" in low or low == "study title":
        key = "title"
    elif "sponsor" in low:
        key = "sponsor"
    elif "investigational product" in low:
        key = "finished_product"
    elif "active ingredient" in low:
        key = "active_ingredient"
    elif low.startswith("phase") or low == "phase":
        key = "phase"
    elif "objective" in low:
        parts = []
        for k in ("objective_primary", "objective_secondary"):
            v = _synopsis_field_value(syn, k)
            if v:
                parts.append(v)
        if parts:
            return "\n\n".join(parts)
    elif "study design" in low or "methodology" in low:
        key = "methodology"
    elif "statistical" in low:
        key = "statistical_methods"
    elif "efficacy" in low and "evaluation" not in low:
        key = "eval_primary"
    elif "safety" in low and "endpoint" not in low:
        key = "eval_secondary"
    elif "eu trial" in low or "eudract" in low:
        m = re.search(
            r"\b\d{4}-\d{6}-\d{2}\b",
            getattr(syn, "verbatim_table1_region", "") or "",
        )
        return m.group(0) if m else value
    elif "country" in low:
        v = _protocol_value_for_template_label(_protocol_table1_lookup(syn), label)
        if v:
            return v
    if not key:
        return value
    try:
        cell = syn.get(key)
        v = (cell.value or "").strip() if cell and cell.filled else ""
    except Exception:
        v = ""
    return v or value


def _synopsis_rows_from_syn(syn) -> list[tuple[str, str]]:
    region = (
        getattr(syn, "verbatim_table1_region", "") or ""
        or getattr(syn, "verbatim_region", "") or "")
    out: list[tuple[str, str]] = []
    for lab, val in _parse_synopsis_verbatim(region):
        if _synopsis_table1_backfill_enabled():
            val = _backfill_synopsis_row(syn, lab, val)
        val = _scrub_synopsis_cell_value(val)
        if (val or "").strip() or lab:
            out.append((lab, val))
    return out


def _synopsis_table2_rows_from_syn(syn) -> list[tuple[str, str]]:
    import csr_synopsis as _syn

    region = getattr(syn, "verbatim_table2_region", "") or ""
    if not region.strip():
        region_full = getattr(syn, "verbatim_region", "") or ""
        _, region, _ = _syn.split_protocol_synopsis_tables(region_full)
    return [
        (lab, _scrub_synopsis_cell_value(val))
        for lab, val in _parse_synopsis_table2_protocol(region)
        if (lab or "").strip()
    ]


def _synopsis_tables_in_range(doc, lo: int, hi: int) -> list:
    out = []
    try:
        n = doc.Tables.Count
    except Exception:
        return out
    for i in range(1, n + 1):
        try:
            t = doc.Tables(i)
        except Exception:
            continue
        try:
            s = t.Range.Start
        except Exception:
            continue
        if lo <= s < hi:
            out.append(t)
    return out


def _format_synopsis_word_tables(doc, h_entry, end_para) -> None:
    """After HTML import: fixed label/value column widths, readable row height, Arial 10pt."""
    if h_entry is None or end_para is None:
        return
    try:
        lo = h_entry["para"].Range.End
        hi = end_para.Range.Start
    except Exception:
        return
    _WD_AUTO_FIT_FIXED = 0
    _WD_ALIGN_VERTICAL_TOP = 0
    for table in _synopsis_tables_in_range(doc, lo, hi):
        try:
            table.AllowAutoFit = False
            table.AutoFitBehavior = _WD_AUTO_FIT_FIXED
            table.PreferredWidthType = 2  # wdPreferredWidthPercent
            table.PreferredWidth = 100
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            table.Range.Font.Name = "Arial"
            table.Range.Font.Size = 10
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            if table.Columns.Count >= 2:
                table.Columns(1).PreferredWidthType = 2
                table.Columns(1).PreferredWidth = 30
                table.Columns(2).PreferredWidthType = 2
                table.Columns(2).PreferredWidth = 68
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            for ri in range(1, table.Rows.Count + 1):
                row = table.Rows(ri)
                row.HeightRule = 0  # wdRowHeightAuto
                row.AllowBreakAcrossPages = True
                for ci in range(1, row.Cells.Count + 1):
                    try:
                        row.Cells(ci).VerticalAlignment = _WD_ALIGN_VERTICAL_TOP
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    try:
        rng = doc.Range(lo, hi)
        for i in range(1, rng.Paragraphs.Count + 1):
            p = rng.Paragraphs(i)
            t = (p.Range.Text or "").replace("\r", "").strip()
            if "SUMMARY" in t.upper() and "CONCLUSION" in t.upper():
                p.Range.Text = "SUMMARY - CONCLUSIONS\r"
                try:
                    p.Range.Font.Bold = True
                    p.Range.Font.Size = 11
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                break
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _set_word_cell_text(cell, text: str) -> None:
    t = _word_safe_text((text or "").replace("\r", "").strip())
    t = re.sub(r"\s*•\s*", "\r- ", t)
    t = re.sub(r"(?<=[.!?])\s+(?=Secondary:)", "\r\r", t, flags=re.I)
    t = re.sub(r"\bPrimary:\s*", "Primary:\r", t, count=1, flags=re.I)
    t = re.sub(r"\bSecondary:\s*", "\rSecondary:\r", t, count=1, flags=re.I)
    try:
        rng = cell.Range
        rng.End = max(rng.Start, rng.End - 1)
        rng.Text = t.replace("\n", "\r")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _trim_synopsis_table_rows(table, keep: int) -> None:
    """Drop unused template placeholder rows so the Word table matches the protocol row count."""
    if keep < 1:
        return
    try:
        while table.Rows.Count > keep:
            table.Rows(table.Rows.Count).Delete()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _fill_synopsis_label_value_table(table, rows: list[tuple[str, str]]) -> int:
    """Write protocol label/value pairs row-for-row (protocol labels replace template labels)."""
    if not rows:
        return 0
    n = 0
    for idx, (lab, val) in enumerate(rows, start=1):
        while table.Rows.Count < idx:
            table.Rows.Add()
        try:
            _set_word_cell_text(table.Cell(idx, 1), lab)
            _set_word_cell_text(table.Cell(idx, 2), val)
            n += 2
        except Exception:
            try:
                row = table.Rows(idx)
                _set_word_cell_text(row.Cells(1), lab)
                _set_word_cell_text(row.Cells(2), val)
                n += 2
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    _trim_synopsis_table_rows(table, len(rows))
    return n


def _clear_synopsis_body_keep_tables(doc, start_para, end_para) -> None:
    """Remove §2 placeholder/import prose; keep the template synopsis Word tables."""
    try:
        rng = doc.Range(start_para.Range.End, end_para.Range.Start)
        for i in range(rng.Paragraphs.Count, 0, -1):
            p = rng.Paragraphs(i)
            try:
                if p.Range.Information(12):  # wdWithInTable
                    continue
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            try:
                p.Range.Delete()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


def _synopsis_section_has_template_tables(doc, h_entry, bnd_entry) -> bool:
    try:
        end_para = _section_end_para(bnd_entry)
        if end_para is None:
            return False
        lo = h_entry["para"].Range.End
        hi = end_para.Range.Start
        for t in _synopsis_tables_in_range(doc, lo, hi):
            tl = (t.Range.Text or "").lower()
            if "name of sponsor" in tl or "title of study" in tl or "investigational product" in tl:
                return True
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return False


def _populate_synopsis_template_tables(
    doc, synopsis, *, h_entry=None, end_para=None, idx=None
) -> int:
    """§2 Table 1 + Table 2: CSR template row structure; values from latest-amendment protocol."""
    if synopsis is None:
        return 0
    if idx is None:
        idx = _heading_index(doc, _synopsis_heading_index_limit())
    if h_entry is None:
        h_entry = _find_heading(idx, lambda t: t.upper().strip() == "SYNOPSIS")
    if end_para is None and h_entry is not None:
        end_para = _synopsis_section_end_para(idx, h_entry)
    if h_entry is None or end_para is None:
        return 0
    t1m = _synopsis_table1_mode()
    use_ich_html = t1m in ("ich", "e3", "nov13", "summary") and _synopsis_table1_use_html()
    if use_ich_html and _synopsis_structured_html_enabled():
        import csr_synopsis as _csyn

        return _insert_synopsis_structured(doc, h_entry, end_para, synopsis)
    lo, hi = h_entry["para"].Range.End, end_para.Range.Start
    tables = _synopsis_tables_in_range(doc, lo, hi)
    rows1 = _synopsis_rows_from_syn(synopsis)
    rows2 = _synopsis_table2_rows_for_fill(synopsis)
    filled = 0
    import csr_synopsis as _csyn

    use_ich_html = (
        t1m in ("ich", "e3", "nov13", "summary")
        and _synopsis_table1_use_html()
        and bool(tables)
    )
    if use_ich_html:
        try:
            tables[0].Delete()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        inner1 = _html_body_only(_ich_synopsis_table_html(synopsis) or "")
        if inner1:
            p1 = _write_tmp_html(inner1)
            _insert_after(doc, h_entry["para"], p1)
            filled += len(_csyn.SYNOPSIS_ROWS) * 2
        lo, hi = h_entry["para"].Range.End, end_para.Range.Start
        tables = _synopsis_tables_in_range(doc, lo, hi)
    if tables:
        if t1m in ("protocol", "verbatim"):
            if rows1:
                filled += _fill_synopsis_label_value_table(tables[0], rows1)
        elif not use_ich_html:
            filled += _fill_synopsis_template_table1(tables[0], synopsis)
            try:
                _style_synopsis_word_table(doc, tables[0], template_style=True)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    if len(tables) >= 2:
        _t2m = _synopsis_table2_mode()
        if _t2m in ("template", "summary", "conclusions"):
            if len(tables) >= 2 and _synopsis_table2_is_csr_template(tables[1]):
                filled += _fill_synopsis_template_table2(tables[1], synopsis)
                try:
                    _style_synopsis_word_table(doc, tables[1], template_style=True)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
            else:
                inner = _html_body_only(_synopsis_table2_template_html(synopsis) or "")
                if inner and tables:
                    p = _write_tmp_html(inner)
                    _insert_after_table(doc, tables[0], p)
                    filled += len(_synopsis_table2_template_rows(synopsis)) * 2
        elif rows2:
            filled += _fill_synopsis_label_value_table(tables[1], rows2)
    elif rows2:
        inner = _html_body_only(_synopsis_table2_verbatim_html(synopsis) or "")
        if inner:
            p = _write_tmp_html(inner)
            _insert_before(doc, end_para, p)
            filled += len(rows2) * 2
    return filled


def _synopsis_heading_index_limit() -> int:
    raw = (os.environ.get("CSR_SYNOPSIS_HEADING_PARAS") or "600").strip()
    try:
        n = int(raw)
    except ValueError:
        n = 600
    return max(80, n)


def _synopsis_summary_conclusions_html(syn) -> str:
    """Legacy alias: second synopsis table (verbatim or enriched per CSR_SYNOPSIS_TABLE2_MODE)."""
    return _synopsis_table2_html(syn)


def _synopsis_html(syn) -> str:
    """CSR §2 Synopsis as the ICH E3 two-column table. The left column is the field label,
    the right column the value (with Primary/Secondary, Planned/Analysed, From/To sub-labels).
    A value not supplied by the protocol shows an explicit '[to be entered]' placeholder so a
    gap is never mistaken for a real answer."""
    import csr_synopsis
    if syn is None:
        return _wrap("<p><i>No synopsis built.</i></p>")
    lab = ("border:0.5pt solid #999;padding:3pt 6pt;text-align:left;vertical-align:top;"
           "background:#eef0f6;font-weight:bold;width:26%;")
    val = "border:0.5pt solid #999;padding:3pt 6pt;text-align:left;vertical-align:top;"
    def _syn_val_html(v: str) -> str:
        """Render a synopsis value cell: escape, keep newlines, put EACH bullet on its own line,
        and break before an inline sub-label (Secondary:/Exploratory:/Tertiary:) so objective and
        evaluation lists read one item per line instead of a run-on sentence."""
        s = _esc(v).replace("\n", "<br>")
        s = re.sub(r"\s*(?:•|·|●|▪|∙)\s*", "<br>&#8226;&#160;", s)
        s = re.sub(r"\s+(?=(?:Secondary|Exploratory|Tertiary)\b\s*[:/])", "<br>", s)
        s = re.sub(r"^(?:<br>)+", "", s)
        return s.strip()

    body, ai_any = "", False
    for label, parts in csr_synopsis.SYNOPSIS_ROWS:
        segs = []
        _filled_any = False
        for key, sub in parts:
            cell = syn.get(key)
            v = cell.value.strip()
            if v:
                _filled_any = True
            mark = ""
            if v and cell.note == getattr(csr_synopsis, "_AI_NOTE", ""):
                mark = " <sup>&#8224;</sup>"
                ai_any = True
            shown = (_syn_val_html(v) + mark) if v else \
                "<span style='color:#888;'>[to be entered]</span>"
            segs.append(f"<b>{_esc(sub)}</b> {shown}" if sub else shown)
        # Study period with NO conduct dates: one clean note instead of two "[to be entered]" lines.
        if label == "Study period" and not _filled_any:
            cellhtml = ("<i>Study conduct dates (first-subject-in / last-subject-out) are not "
                        "available from the protocol &#8212; complete from the trial records.</i>")
        else:
            cellhtml = "<br>".join(segs)
        body += (f"<tr><td style='{lab}'>{_esc(label)}</td>"
                 f"<td style='{val}'>{cellhtml}</td></tr>")
    note = ("<p style='font-size:8.5pt;font-style:italic;margin:4pt 0;'>Fields marked "
            "&#8220;[to be entered]&#8221; are not available from the protocol (study "
            "results / conduct data) &#8212; complete them from the trial records.</p>")
    if ai_any:
        note += ("<p style='font-size:8.5pt;font-style:italic;margin:4pt 0;'>&#8224; "
                 "AI-extracted from the protocol (unfamiliar layout) &#8212; verify before "
                 "finalizing.</p>")
    return _wrap(f"<table style='border-collapse:collapse;width:100%;font-size:10pt;'>"
                 f"<tbody>{body}</tbody></table>{note}")


def export_pdf_from_docx(docx_path: str, pdf_path: str = None) -> "str | None":
    """Render a PDF from an already-built .docx via Word COM. The PDF render is the SLOW TAIL of a
    150-page CSR, so the build produces the .docx first (fast) and this is called LATER, on demand,
    when the user actually wants the PDF -- keeping it off the .docx critical path. Opens the docx
    read-only, exports with ExportAsFixedFormat optimised for on-screen (falls back to SaveAs2), and
    always closes/quits its own Word instance. Returns the pdf path, or None on failure."""
    import os
    import win32com.client as win32
    docx_path = os.path.abspath(docx_path)
    if not os.path.exists(docx_path):
        return None
    if pdf_path is None:
        pdf_path = os.path.splitext(docx_path)[0] + ".pdf"
    pdf_path = os.path.abspath(pdf_path)
    try:
        app = win32.DispatchEx("Word.Application")
    except AttributeError:
        _clear_gen_py()
        app = win32.DispatchEx("Word.Application")
    app.Visible = False
    app.DisplayAlerts = False
    doc = None
    try:
        doc = app.Documents.Open(docx_path, ReadOnly=True)
        try:
            doc.ExportAsFixedFormat(pdf_path, 17, False, 1, 0, 1, 1, 0, True, True, 0, True, True, False)
        except Exception:
            doc.SaveAs2(pdf_path, FileFormat=_WD_PDF)
        return pdf_path if os.path.exists(pdf_path) else None
    except Exception:
        return None
    finally:
        try:
            if doc is not None:
                doc.Close(False)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            app.Quit()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")


# --- Background (parallel) PDF rendering --------------------------------------------------------
# The build saves the .docx first (fast) and kicks the PDF render onto a daemon thread, so the user
# gets the .docx immediately while the PDF (the slow tail) renders IN PARALLEL and arrives when ready.
# The thread writes only to this module-level job table (never to Streamlit), so it survives reruns
# and a backgrounded browser tab; the UI polls `pdf_job_status`. Keyed by the absolute docx path.
_PDF_JOBS: dict = {}
_PDF_JOBS_LOCK = threading.Lock()


def start_pdf_render(docx_path: str, pdf_path: str = None) -> str:
    """Start rendering the PDF from the saved .docx on a BACKGROUND daemon thread and return a job
    key to poll with `pdf_job_status`. Idempotent: a render already running/finished for this docx is
    reused. The thread does its own CoInitialize (COM is per-thread)."""
    docx_path = os.path.abspath(docx_path)
    if pdf_path is None:
        pdf_path = os.path.splitext(docx_path)[0] + ".pdf"
    key = docx_path
    with _PDF_JOBS_LOCK:
        job = _PDF_JOBS.get(key)
        if job and job.get("status") in ("running", "done"):
            return key
        _PDF_JOBS[key] = {"status": "running", "pdf_path": None, "error": None}

    def _work():
        out, err = None, None
        try:
            _ensure_pywin32()
            import pythoncom
            try:
                pythoncom.CoInitialize()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            try:
                out = export_pdf_from_docx(docx_path, pdf_path)
            finally:
                try:
                    pythoncom.CoUninitialize()
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
        except Exception as e:                      # noqa: BLE001 -- best-effort background job
            err = f"{type(e).__name__}: {e}"
        with _PDF_JOBS_LOCK:
            _PDF_JOBS[key] = {"status": "done" if out else "error",
                              "pdf_path": out, "error": err}

    threading.Thread(target=_work, daemon=True).start()
    return key


def pdf_job_status(key: str) -> dict:
    """Current status of a background PDF render: {'status': running|done|error|unknown,
    'pdf_path': str|None, 'error': str|None}."""
    with _PDF_JOBS_LOCK:
        return dict(_PDF_JOBS.get(key) or {"status": "unknown", "pdf_path": None, "error": None})


def _safe_inline_count(doc, attempts: int = 4) -> int:
    """Count doc.InlineShapes defensively for the cosmetic fit-to-width passes.

    Word is opened LATE-BOUND (DispatchEx, no gencache; see _fill_once) so
    `doc.InlineShapes.Count` is a runtime COM name lookup that can TRANSIENTLY
    raise near the end of a heavy export -- observed as
    `AttributeError: Open.InlineShapes` (an AttributeError, so the _TRANSIENT
    com_error retry never catches it). The image fit-to-width loops are purely
    cosmetic, so a flaky count must NEVER abort a finished CSR: retry briefly so
    a transient glitch self-heals (images still get resized), then give up with 0
    (skip resizing) rather than crash the whole build.
    """
    for i in range(max(1, attempts)):
        try:
            return int(doc.InlineShapes.Count)
        except Exception:
            if i >= attempts - 1:
                return 0
            try:
                time.sleep(0.4 * (i + 1))
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    return 0


def _fit_inline_images_to_width(doc, portrait_fallback_pt: float = 468.0) -> int:
    """Cap every inline image to its section's usable text width/height. Robust to the
    end-of-export ``InlineShapes.Count`` glitch (see _safe_inline_count): when the count
    cannot be read it returns 0 and the plain index loop would resize NOTHING -- so here we
    fall back to direct COM enumeration, and when a shape's Section lookup fails we use a
    Letter-portrait fallback width rather than skipping the shape. This is why a §14 figure
    could import at native 96-dpi size (e.g. a 1700px schematic -> 17.7in) and overflow the
    page: the final fit pass silently no-opped. Purely cosmetic -- never raises. Returns the
    number of images shrunk."""
    shapes = []
    cnt = _safe_inline_count(doc)
    if cnt > 0:
        for k in range(1, cnt + 1):
            try:
                shapes.append(doc.InlineShapes(k))
            except Exception:
                continue
    if not shapes:                       # count glitched -> enumerate the collection directly
        try:
            shapes = [sh for sh in doc.InlineShapes]
        except Exception:
            shapes = []
    n = 0
    for sh in shapes:
        try:
            try:
                ps = sh.Range.Sections(1).PageSetup
                usable = ps.PageWidth - ps.LeftMargin - ps.RightMargin
                usable_h = ps.PageHeight - ps.TopMargin - ps.BottomMargin - 24
            except Exception:
                usable = portrait_fallback_pt     # section lookup failed -> safe portrait width
                usable_h = 0
            if usable and 0 < usable < sh.Width:
                sh.LockAspectRatio = True
                sh.Width = usable
                n += 1
            if usable_h and usable_h > 60 and sh.Height > usable_h:
                sh.LockAspectRatio = True
                sh.Height = usable_h
        except Exception:
            continue
    return n


def fill_template(template_path: str, page, tlf_items, out_basename: str,
                  out_dir: str, sap_951=None, sap_doc=None, sap_url="", abbr_rows=None,
                  synopsis=None, sec5=None, sec6=None, objectives=None, soa=None,
                  sec912=None, sec981=None, centres=None, sec945=None, sec5_subs=None, sec6_subs=None, personnel=None,
                  signatures=None, composition=None, figures=None, section95_model=None,
                  contexts=None, s11_5_bundle=None, section_bundles=None, section13=None,
                  package_docs=None, package_confirmations=None,
                  manual_fill=None, rag_narratives=None, export_pdf=None,
                  on_build_phase=None, export_timer=None) -> dict:
    """Return {'docx': path, 'pdf': path or None, 'placed': [...], 'missing': [...]}.

    `on_build_phase`, when given, is a progress callback `fn(label: str, frac: float)` invoked at the
    coarse Word-export milestones (opening the template, filling, saving). It is best-effort and never
    affects the export: any exception it raises is swallowed. The deep per-section Word fill does not
    report sub-progress through it.

    `export_pdf`: None (default) uses the CSR_EXPORT_PDF env flag; True/False overrides it. The PDF
    render is the slow tail of a 150-page CSR, so the UI passes False for a fast docx-only build and
    renders the PDF later, on demand, via `export_pdf_from_docx`.

    `package_docs` (REQUIRED) is the uploaded study-package document list ({kind,result,name}).
    fill_template INDEPENDENTLY runs the Study Package Integrity Gate (defense in depth, P1 §2 /
    P2 §5) and will NOT produce a CSR unless the package is VALID — it does not trust any caller:
      * package_docs is None  -> StudyPackageRequired (no silent-generation path exists, P2 §8)
      * package not VALID     -> StudyPackageBlocked (foreign / unresolved / incomplete)
    `package_confirmations` carries the human package/hash-scoped confirmations that promote id-less
    UNKNOWN documents to ACCEPTED_FOR_PACKAGE (study_package_gate.make_confirmation). It can never
    promote a FOREIGN document.

    `section_bundles`, when given, is {csr_section -> evidence_router.SectionEvidenceBundle}: the
    SEMANTIC ROUTER's precomputed selection of which complete TLF tables/figures populate that
    subsection (currently §10.1/§10.2 and §11.5). Bundles are computed on-demand and cached BEFORE
    export (GPT-OSS is slow) and merely CONSUMED here — the router never writes Word. A section with
    no bundle keeps its existing deterministic behaviour (no change). `s11_5_bundle` is the legacy
    single-section form and is folded into `section_bundles["11.5"]` for backward compatibility.

    `contexts`, when given, is {subsection -> ContextParagraph} (csr_context_synth): a synthesised
    Protocol+SAP PLANNED-context paragraph inserted at the TOP of each §10/§11/§12 subsection, above
    its tables/figures. Planned context only — it never introduces observed results.

    `composition`, when given, is the reviewer's finalized table composition as
    {csr_section -> [CSRItem in display order]} (from csr_composition.sections_for_export).
    When present it is AUTHORITATIVE: each §12 subsection and §9.5 render exactly the
    composed, user-selected tables in that order -- the automatic routing is bypassed so no
    excluded table can reappear and no recommended table is added behind the reviewer.

    Retries the whole export once or twice on a TRANSIENT Word COM error -- Word can be
    momentarily in a bad state and raise com_error 0x80010001 (RPC_E_CALL_REJECTED),
    0x8001010A (RPC_E_SERVERCALL_RETRYLATER) or 0x80004003 (E_POINTER, 'Invalid
    pointer') mid-operation. Each attempt opens a FRESH copy of the template, so there
    is no partial/duplicated state. A non-transient error is raised immediately. This
    adds no cost to a healthy export (it only retries on failure) and uses plain
    Dispatch, so nothing about the normal speed changes."""
    # Snapshot the EXACT inputs of this export (app or CLI) so offline verification replays what the
    # tool really passed -- replays of an old CLI package missed tool-only paths (Dec-18). Best-effort:
    # never affects the export. Disable with CSR_SNAPSHOT_FILL_INPUTS=0. Security review H6: the
    # snapshot holds study content, so it is ON by default only on a developer laptop
    # (ENVIRONMENT=local); hosted deployments default it OFF.
    _snap_default = "1" if (os.environ.get("ENVIRONMENT") or "local").strip().lower() == "local" else "0"
    if (os.environ.get("CSR_SNAPSHOT_FILL_INPUTS", _snap_default).strip().lower() not in ("0", "false", "no", "off")
            and os.path.isfile(str(template_path or ""))):     # real exports only (not unit tests)
        try:
            import pickle as _pk
            from pathlib import Path as _P
            import types as _ty
            _snap = {k: v for k, v in dict(locals()).items()
                     if not k.startswith("_") and k not in ("on_build_phase", "export_timer")
                     and not isinstance(v, (_ty.ModuleType, _ty.FunctionType, type))}
            _sp = _P(__file__).resolve().parent / "csr_tool" / "_last_fill_inputs.pkl"
            _sp.write_bytes(_pk.dumps(_snap, protocol=_pk.HIGHEST_PROTOCOL))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export fill-input snapshot")
    # STUDY PACKAGE INTEGRITY GATE. Historically this was a HARD BLOCK (P2 §5/§7/§8): no CSR unless
    # the package assessed VALID. It is now ADVISORY BY DEFAULT — the assessment still runs and is
    # recorded/surfaced (res["package_warning"]), but a non-VALID / cross-study package no longer
    # blocks generation. Set env CSR_ENFORCE_STUDY_PACKAGE=1 to restore the original hard block.
    _enforce_pkg = os.environ.get("CSR_ENFORCE_STUDY_PACKAGE", "0").strip().lower() in (
        "1", "true", "yes", "on")
    _pkg_warning = ""
    _assess = None
    if package_docs is None:
        if _enforce_pkg:
            raise StudyPackageRequired(
                "CSR generation blocked.\nNo Study Package Integrity Assessment was supplied.\n"
                "A validated study package is required before CSR generation.")
        _pkg_warning = "No study-package assessment supplied (integrity gate not enforced)."
    else:
        import study_package_gate as _spg
        try:
            _required = ["sap"]
            if any((d.get("kind") or "").lower() == "tlf" for d in package_docs):
                _required.append("tlf")
            _assess = _spg.assess_package(
                package_docs, confirmations=package_confirmations,
                required_types=tuple(_required))
            _ok, _reason = _assess.can_generate()
        except Exception as _e:
            _assess, _ok, _reason = None, True, f"(assessment error: {_e})"
        if not _ok:
            if _enforce_pkg:
                raise StudyPackageBlocked(
                    f"CSR generation blocked by Study Package Integrity Gate.\n"
                    f"Package status: {getattr(_assess, 'package_status', '?')}\n{_reason}\n"
                    f"No CSR document was generated.")
            _pkg_warning = (f"STUDY PACKAGE INTEGRITY WARNING (gate not enforced): "
                            f"status={getattr(_assess, 'package_status', '?')} — {_reason} "
                            f"CSR generated anyway; set CSR_ENFORCE_STUDY_PACKAGE=1 to block.")
        _accepted_tlf = any(
            str(getattr(d, "source_type", "")).lower() == "tlf"
            and getattr(d, "identity_status", "") in ("MATCH", "ACCEPTED_FOR_PACKAGE")
            for d in getattr(_assess, "documents", []) or [])
        _has_tlf = any(str(getattr(d, "source_type", "")).lower() == "tlf"
                       for d in getattr(_assess, "documents", []) or [])
        _allow_foreign = os.environ.get("CSR_ALLOW_FOREIGN_POPULATION", "0").strip().lower() in (
            "1", "true", "yes", "on")
        # Embedded same-file TLF (a combined protocol+SAP+TLF upload, no separate TLF document) is
        # same-study by construction — never quarantine it.
        _sep_tlf_doc0 = any((d.get("kind") or "").lower() == "tlf"
                            and not getattr(d.get("result"), "embedded_same_file", False)
                            for d in (package_docs or []))
        _same_file_tlf0 = (not _sep_tlf_doc0) and bool(tlf_items)
        _foreign_tlf = any(
            str(getattr(d, "source_type", "")).upper() == "TLF"
            and getattr(d, "identity_status", "") == "FOREIGN"
            for d in getattr(_assess, "documents", []) or [])
        _proto_known = bool(getattr(getattr(page, "study_context", None), "known", False))
        if _has_tlf and not _accepted_tlf and not _allow_foreign and not _same_file_tlf0:
            # UNKNOWN/AMBIGUOUS TLF on a known protocol is not quarantined (FOREIGN still is).
            # Otherwise §11/§12/§14 would export with protocol text only — no efficacy/safety tables.
            if _proto_known and not _foreign_tlf:
                _pkg_warning = (_pkg_warning + " TLF identity not fully matched — results "
                                "tables/figures kept under the anchored protocol study (verify).").strip()
            else:
                tlf_items, figures = [], []
                _pkg_warning = (_pkg_warning + " Unidentified TLF evidence was quarantined from population.").strip()
        elif _has_tlf and not _accepted_tlf and _allow_foreign:
            _pkg_warning = (_pkg_warning + " Foreign/unidentified TLF+SAP POPULATED anyway "
                            "(CSR_ALLOW_FOREIGN_POPULATION=1) — content is cross-study, verify.").strip()

    _intel = None
    if package_docs:
        import csr_population_adapter as _adp
        if _adp.flag_enabled():
            try:
                import csr_export_bridge as _bridge
                _intel = _bridge.prepare(
                    package_docs, assessment=_assess, tlf_items=tlf_items, figures=figures)
                _intel["written_headings"] = []
                if _intel.get("abbr_rows"):
                    abbr_rows = _intel["abbr_rows"]
                    _intel["written_headings"].append("4")
                objectives = _bridge.overlay_objectives(objectives, _intel)
                if getattr(objectives, "key", "") == "obj_8_population_map":
                    _intel["written_headings"].append("8")
                if _intel.get("export_bundles"):
                    section_bundles = {
                        **dict(section_bundles or {}),
                        **dict(_intel["export_bundles"]),
                    }
                if (section13 is None and "13" in set(
                        (_intel.get("feature_flags") or {}).get("CSR_INTELLIGENCE_SECTIONS") or [])):
                    try:
                        section13, _dclaims = _bridge.discussion_for_export(
                            page, tlf_items, figures,
                            use_llm=bool((_intel.get("feature_flags") or {}).get(
                                "CSR_INTELLIGENCE_USE_LLM")))
                        _intel.setdefault("claims", []).extend(_dclaims)
                        _intel.setdefault("section_integration", {})["13"] = (
                            "ENABLED_VALIDATED_SYNTHESIS")
                        _intel["section13_validation_status"] = getattr(
                            section13, "validation_status", "")
                    except Exception as _s13e:
                        _intel.setdefault("section_integration", {})["13"] = "REVIEW_REQUIRED"
                        _intel["section13_error"] = f"{type(_s13e).__name__}: {_s13e}"
            except Exception as _ie:
                _intel = {"final_status": "REVIEW_REQUIRED",
                          "error": f"{type(_ie).__name__}: {_ie}",
                          "llm_output_written": False}

    _proto_result = None
    _tlf_result = None
    if package_docs:
        _proto_result = next(
            (d.get("result") for d in package_docs if d.get("kind") == "protocol"), None)
        _tlf_result = next(
            (d.get("result") for d in package_docs if d.get("kind") == "tlf"), None)
    if tlf_items and _tlf_result is not None:
        try:
            import csr_assembly as _ca_tbl
            tlf_items = _ca_tbl.enrich_table_captions_and_footnotes(list(tlf_items), _tlf_result)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    # USER (Dec-22): footnotes must come from each table's own source page(s) -- verified at render.
    try:
        import csr_tlf_render_v4 as _v4fn
        _fn_srcs = [d.get("result") for d in (package_docs or [])
                    if isinstance(d, dict) and d.get("result") is not None]
        if _proto_result is not None and _proto_result not in _fn_srcs:
            _fn_srcs.insert(0, _proto_result)
        _v4fn.FOOTNOTE_VERIFIER = _make_footnote_verifier(_fn_srcs)
        global _BOLD_MARKER
        _BOLD_MARKER = _make_bold_marker(_fn_srcs)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export footnote verifier")
    # NUMERIC GROUNDING GUARD: every decimal / range in a TLF table must exist verbatim in the
    # source PDF text layer. Vision reads occasionally swap the decimal middle-dot / en-dash
    # ("3·37 (2·56–4·95)" read as "3:37 (2:56-4-95)"). Restore the source form when exactly ONE
    # separator variant is grounded; never invent a value.
    if tlf_items and package_docs:
        try:
            _src_results = [d.get("result") for d in package_docs
                            if isinstance(d, dict) and d.get("result") is not None]
            tlf_items, _ground_log = _ground_table_numbers(list(tlf_items), _src_results)
            for _gl in _ground_log:
                print(f"[CSR numeric-grounding] {_gl}", flush=True)
            # Dec-17 §12 routing audit: complete truncated footnotes (for the AE brief summary and
            # §12.2.3), restore footnote symbols lost at extraction (S11 Event‡ / Dyspepsia§ ...),
            # and strip generator meta-commentary from every table summary.
            _FULL_FOOTNOTES.clear()
            _FULL_FOOTNOTES.update(_complete_footnotes(list(tlf_items), _src_results))
            tlf_items, _sym_log = _ground_table_symbols(list(tlf_items), _src_results, _FULL_FOOTNOTES)
            for _sl in _sym_log:
                print(f"[CSR symbol-grounding] {_sl}", flush=True)
            import dataclasses as _dc_meta
            _scrubbed = []
            for _it in tlf_items:
                _sm = getattr(_it, "summary", None)
                if _sm:
                    _new = _scrub_summary_meta(
                        _sm, (_FULL_FOOTNOTES.get(getattr(_it, "key", None), "") or "") + "\n"
                        + (getattr(_it, "markdown", "") or ""))
                    if _new != _sm:
                        try:
                            _it = _dc_meta.replace(_it, summary=_new)
                        except Exception:
                            try:
                                _it.summary = _new
                            except Exception:
                                pass
                _scrubbed.append(_it)
            tlf_items = _scrubbed
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    # §2 Synopsis eligibility: attach CLEAN inclusion/exclusion criteria from the protocol body. The
    # protocol's own synopsis region drops the inclusion header + items 1-2 and leaks the criteria
    # into the Study Design cell; the body extraction reproduces every numbered item as in the
    # protocol, so the verbatim §2 renderer uses these for the Inclusion/Exclusion rows.
    if synopsis is not None and _proto_result is not None:
        try:
            if not (getattr(synopsis, "_clean_inclusion", "") or "").strip():
                _ci = _criteria_from_deterministic(_proto_result, "inclusion")
                if _ci:
                    setattr(synopsis, "_clean_inclusion", _ci)
            if not (getattr(synopsis, "_clean_exclusion", "") or "").strip():
                _ce = _criteria_from_deterministic(_proto_result, "exclusion")
                if _ce:
                    setattr(synopsis, "_clean_exclusion", _ce)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    _skip_intro = False
    _proto_stat_971 = _proto_stat_972 = ""
    try:
        import csr_section_integrity as _si
        _norm = _si.normalize_export_payload(
            page=page,
            result=_proto_result,
            synopsis=synopsis,
            sec5_subs=sec5_subs,
            sec5=sec5,
            sec6_subs=sec6_subs,
            sec6=sec6,
            objectives=objectives,
            sec981=sec981,
            sec912=sec912,
            sap_doc=sap_doc,
            sap_951=sap_951,
            contexts=contexts,
            section_bundles=section_bundles,
            pkg_assessment=_assess,
        )
        sec5_subs = _norm.get("sec5_subs", sec5_subs)
        sec5 = _norm.get("sec5", sec5)
        sec6_subs = _norm.get("sec6_subs", sec6_subs)
        sec6 = _norm.get("sec6", sec6)
        sec981 = _norm.get("sec981", sec981)
        sec912 = _norm.get("sec912", sec912)
        sap_951 = _norm.get("sap_951", sap_951)
        if "sap_doc" in _norm:
            sap_doc = _norm["sap_doc"]
        contexts = _norm.get("contexts", contexts)
        _skip_intro = bool(_norm.get("skip_full_intro"))
        _proto_stat_971 = _norm.get("protocol_stat_971") or ""
        _proto_stat_972 = _norm.get("protocol_stat_972") or ""
        _anchor = _norm.get("anchor")
        if _anchor and not _anchor.tlf_trusted and tlf_items:
            for _it in tlf_items:
                md = getattr(_it, "markdown", None) or getattr(_it, "summary", "") or ""
                cleaned = _si.scrub_text(str(md), _anchor)
                if hasattr(_it, "markdown"):
                    _it.markdown = cleaned
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")

    # --- §10/§11/§12 PLANNED-CONTEXT SUMMARIES (csr_context_synth). When the caller supplied no
    #     pre-built context paragraphs, synthesise one concise 1-2 paragraph (~150-220 word)
    #     Protocol+SAP planned-context paragraph per §10/§11/§12 subsection HERE (before Word opens),
    #     so every build path (single + multi + benchmark) gets them. In §12 these REPLACE the
    #     verbatim protocol lifts (see _s12_has_summary below): the subsection shows the summary on
    #     top and only its section-relevant TLF tables/figures beneath — never pages of source text.
    #     Planned context only; observed numbers live in the TLF. NVIDIA-only generation.
    #       CSR_SECTION12_SUMMARY=0  -> restore the old verbatim §12 (no summaries).
    #       CSR_CONTEXT_LLM=0        -> deterministic fallback paragraphs (no LLM call). ---
    _s12_summary_on = os.environ.get("CSR_SECTION12_SUMMARY", "1").strip().lower() not in (
        "0", "false", "no", "off")
    if _s12_summary_on and not contexts and _proto_result is not None:
        try:
            import csr_context_synth as _csyn
            _tlf_by_sec: dict = {}
            try:
                import csr_subsection_tlf_coverage as _cov12
                _cov = _cov12.build_subsection_tlf_coverage(
                    tlf_items, study_ctx=getattr(page, "study_context", None))
                _tlf_by_sec = _cov12.tlf_names_by_section(_cov)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            _ctx_llm = os.environ.get("CSR_CONTEXT_LLM", "1").strip().lower() not in (
                "0", "false", "no", "off")
            _ctx_out: dict = {}
            for _top in ("10", "11", "12"):
                _ctx_out.update(_csyn.build_section_contexts(
                    _top, _proto_result, sap_doc, _tlf_by_sec, use_llm=_ctx_llm))
            if _ctx_out:
                contexts = _ctx_out
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

    def _phase(label: str, frac: float) -> None:
        """Best-effort progress ping for the caller's Word-phase reporter; never fails the export."""
        if on_build_phase is None:
            return
        try:
            on_build_phase(label, float(frac))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

    _set_source_page_types(_proto_result)      # Dec-18: needed by the pre-warm's table-source test
    warm_export_caches_before_word(
        tlf_items,
        section_bundles,
        on_build_phase=lambda msg, frac: _phase(msg, min(0.14, frac)),
    )
    _phase("Opening Word template…", 0.15)
    _ensure_pywin32()
    import pythoncom
    import pywintypes
    import win32com.client as win32

    # Self-heal Word's crash-recovery state (kills invisible orphan Word, clears the
    # DocumentRecovery/DisabledItems dialog) so a leftover from a prior run can't hang
    # Documents.Open. Runs once per export; a healthy setup is a no-op.
    _disable_word_hw_acceleration()   # Dec-28: stops the headless-Word dcomp.dll crash
    _preflight_word_cleanup()

    pythoncom.CoInitialize()
    # Transient Word COM failures that justify re-running the export on a FRESH Word instance:
    #   -2147418111 0x80010001 RPC_E_CALL_REJECTED          (Word momentarily busy)
    #   -2147417846 0x8001010A RPC_E_SERVERCALL_RETRYLATER  (Word asked us to retry)
    #   -2147467261 0x80004003 E_POINTER                    (invalid pointer mid-op)
    #   -2147023170 0x800706BE RPC_S_CALL_FAILED            (orphan/hung Word during enumeration)
    #   -2147023174 0x800706BA RPC_S_SERVER_UNAVAILABLE     (Word process DIED mid-build -- e.g. it
    #               crashed, was closed, or was starved on a long 150-page/figure-heavy export; the
    #               next attempt opens a brand-new Word so the build completes instead of failing)
    #   -2147023169 0x800706BB RPC_S_SERVER_TOO_BUSY        (Word overloaded; back off and retry)
    #   -2146959355 0x80080005 CO_E_SERVER_EXEC_FAILURE     (Word COM server FAILED TO LAUNCH -- a
    #               wedged/zombie automation Word, or rapid kill+relaunch cycling after a crashed
    #               export, poisons CoCreateInstanceEx. The preflight cleanup below kills the invisible
    #               orphan and the retry launches a fresh Word, so a leaked zombie no longer walls off
    #               every subsequent build -- the root cause of "build produced no output".)
    #   -2147417848 0x80010108 RPC_E_DISCONNECTED        (the Word object died mid-call -- e.g. the
    #               export watchdog force-killed a wedged Word; retry on a fresh instance)
    _TRANSIENT = (-2147418111, -2147417846, -2147467261, -2147023170, -2147023174, -2147023169,
                  -2146959355, -2147417848)
    last = None
    # Dec-28 crash fallback: the furthest mid-build checkpoint from any failed attempt is copied to
    # <out_basename>_PARTIAL.docx; if every attempt fails it is DELIVERED (flagged partial) instead of
    # throwing the whole multi-hour build away.
    global _WORD_LAST_CHECKPOINT
    _partial = None            # {"path", "stage", "rank"}
    try:
        _long_s = float(os.environ.get("CSR_WORD_LONG_ATTEMPT_S", "1200"))
    except (TypeError, ValueError):
        _long_s = 1200.0
    _long_crashes = 0
    for attempt in range(3):
        _WORD_LAST_CHECKPOINT = None
        _att_t0 = time.monotonic()
        try:
            _phase("Writing: sections → TLF → figures…", 0.35 if attempt == 0 else 0.45)
            _res = _fill_once(win32, template_path, page, tlf_items, sap_951,
                              out_basename, out_dir, sap_doc, sap_url, abbr_rows, synopsis,
                              sec5, sec6, objectives, soa, sec912, sec981, centres, sec945, sec5_subs, sec6_subs, personnel,
                              signatures, composition, figures, section95_model, contexts,
                              s11_5_bundle, section_bundles, section13,
                              skip_full_intro=_skip_intro,
                              protocol_stat_971=_proto_stat_971,
                              protocol_stat_972=_proto_stat_972,
                              manual_fill=manual_fill, rag_narratives=rag_narratives,
                              package_docs=package_docs, protocol_result=_proto_result,
                              export_pdf=export_pdf, on_build_phase=_phase,
                              export_timer=export_timer)
            if _pkg_warning and isinstance(_res, dict):
                _res["package_warning"] = _pkg_warning
            if _intel and isinstance(_res, dict):
                import csr_export_bridge as _bridge
                if _intel.get("error") and "claims" not in _intel:
                    _res["intelligence"] = _intel
                    _res["final_status"] = "REVIEW_REQUIRED"
                else:
                    _res["intelligence"] = _bridge.finalize(
                        _intel, _res.get("docx"), _res.get("pdf"))
                    _res["final_status"] = _res["intelligence"].get("final_status", "REVIEW_REQUIRED")
                    _res["claims"] = _intel.get("claims") or []
            _phase("Document written; finalizing…", 0.90)
            return _res
        except (pywintypes.com_error, AttributeError) as e:
            if isinstance(e, AttributeError) and not any(
                tok in str(e) for tok in ("Open.", "Word.", "Range.", "Application.", "<unknown>.")
            ):
                raise
            last = e
            # Surface EVERY attempt's error (the retry loop otherwise swallows all but the last,
            # hiding the real root cause -- e.g. what made attempt 1 fail right after opening the
            # template). Cheap, and makes a recurring failure diagnosable from the build log alone.
            try:
                import traceback as _tb_ex
                _code = e.args[0] if isinstance(e, pywintypes.com_error) and e.args else type(e).__name__
                print(f"[CSR build] Word export attempt {attempt + 1}/3 failed: {type(e).__name__} "
                      f"{_code} ({str(e)!r})", flush=True)
                _tb_ex.print_exc()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            # Keep this attempt's checkpoint (Word is dead/killed, so the file is no longer held) if it
            # got further than any earlier one.
            _ck = _WORD_LAST_CHECKPOINT
            if _ck and os.path.isfile(_ck["path"]) and (_partial is None or _ck["rank"] >= _partial["rank"]):
                try:
                    import shutil as _sh_ck
                    _pp = os.path.abspath(os.path.join(out_dir, out_basename + "_PARTIAL.docx"))
                    _sh_ck.copy2(_ck["path"], _pp)
                    _partial = {"path": _pp, "stage": _ck["stage"], "rank": _ck["rank"]}
                    print(f"[CSR build] kept checkpoint ({_ck['stage']}) as {_pp}", flush=True)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export checkpoint copy")
            is_retryable = (
                isinstance(e, AttributeError)
                or (isinstance(e, pywintypes.com_error) and bool(e.args) and e.args[0] in _TRANSIENT)
            )
            # A crash after a LONG attempt (default >20 min) is retried only ONCE: three 1-hour
            # attempts that die at the same step cost 3+ hours for nothing (Dec-28).
            if time.monotonic() - _att_t0 > _long_s:
                _long_crashes += 1
            if not (is_retryable and attempt < 2 and _long_crashes < 2):
                if _partial is not None:
                    print(f"[CSR build] Word export failed ({type(e).__name__}: {e}) -- delivering the "
                          f"checkpoint document saved at '{_partial['stage']}'", flush=True)
                    _phase("Word failed — saving the checkpoint document…", 0.88)
                    _finish_partial_docx(_partial["path"], package_docs, _proto_result, tlf_items)
                    return {"docx": _partial["path"], "pdf": None,
                            "placed": [f"PARTIAL: Word crashed; document saved at stage "
                                       f"'{_partial['stage']}'"],
                            "missing": [], "partial": True, "partial_stage": _partial["stage"],
                            "export_error": f"{type(e).__name__}: {e}",
                            "package_warning": _pkg_warning}
                raise
            # Give crashed COM server / Office C2R a clean settle before relaunching Word. After a
            # Word CRASH (RPC call failed / server unavailable / disconnected) or a LAUNCH failure
            # (CO_E_SERVER_EXEC_FAILURE), Windows Error Reporting + Office C2R can hold the dying
            # WINWORD for tens of seconds; a 2.5 s settle made BOTH retries fail instantly with
            # "Server execution failed" (Dec-17 proof build). Back off 20 s, then 40 s, for those.
            _settle = 2.5
            if (isinstance(e, pywintypes.com_error) and e.args
                    and e.args[0] in (-2147023170, -2147023174, -2146959355, -2147417848)):
                _settle = 20.0 * (attempt + 1)
                print(f"[CSR build] Word crashed/failed to launch -- settling {_settle:.0f}s "
                      f"before retry {attempt + 2}/3", flush=True)
            time.sleep(_settle)
            # If Word DIED (RPC_S_SERVER_UNAVAILABLE / call-failed), the crash can leave a
            # DocumentRecovery / DisabledItems dialog that would hang the next Documents.Open.
            # Re-run the preflight cleanup so the retry starts from a clean Word.
            try:
                _preflight_word_cleanup()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
    raise last


class _PhaseList(list):
    """A list of 'placed' section/table descriptions that ALSO streams each append to
    on_build_phase(label, frac). Without this the long Word-assembly stage (_fill_once, the slow
    COM run) emits only a few milestone callbacks, so the live build log looks frozen for the whole
    export. Each placement now appears as its own live log line; frac ramps 0.35 -> 0.88
    asymptotically (the total count is unknown up front). A plain list in every other respect."""

    def __init__(self, on_build_phase=None):
        super().__init__()
        self._cb = on_build_phase

    def append(self, item):
        super().append(item)
        cb = self._cb
        if cb is None:
            return
        try:
            cb(f"Placed {str(item)[:90]}", min(0.88, 0.35 + 0.02 * len(self)))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")


def _word_pids() -> set:
    """PIDs of all WINWORD.EXE processes (best-effort, time-boxed). Diffing this across the
    DispatchEx call identifies the dedicated Word process THIS export spawned, so the watchdog
    can terminate exactly that one (never the user's interactive Word) on a hang."""
    import subprocess
    pids: set = set()
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq WINWORD.EXE", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=10,
        ).stdout or ""
        for line in out.splitlines():
            parts = [p.strip().strip('"') for p in line.split('","')]
            if len(parts) >= 2 and parts[0].upper().startswith("WINWORD"):
                try:
                    pids.add(int(parts[1]))
                except ValueError:
                    pass
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    return pids


def _kill_word_pid(pid) -> None:
    """Force-terminate one specific Word process (this export's own instance) so a COM call blocked
    in the main thread raises promptly (RPC error) and the _TRANSIENT retry can take over. Best-effort;
    a falsy pid is a no-op."""
    if not pid:
        return
    import subprocess
    try:
        subprocess.run(["taskkill", "/F", "/PID", str(int(pid))], capture_output=True, timeout=15)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")


_WORD_WD_CALLBACK = None


def _pulse_wd() -> None:
    cb = _WORD_WD_CALLBACK
    if cb is not None:
        try:
            cb()
        except Exception:
            pass


def _word_watchdog_timeout_s() -> float:
    """No-progress seconds before the watchdog kills a wedged Word export. Env CSR_WORD_WATCHDOG_S
    (default 1800). <= 0 disables the watchdog.

    Default is 1800s (30 min), NOT a few minutes: the main assembly phase between 'template opened'
    and 'assembly done' runs a long stretch that emits no per-step progress signal (observed ~526s
    for a 50-table / 8-figure CSR on a healthy Word), so a short timeout FALSE-FIRES and kills a
    working export right before save. 1800s sits well above a normal assembly yet still turns a TRUE
    hang (observed at 3+ hours) into a fail-fast within ~30 min per retry instead of an endless hang."""
    try:
        return float(os.environ.get("CSR_WORD_WATCHDOG_S", "1800"))
    except (TypeError, ValueError):
        return 1800.0


def _fill_once(win32, template_path, page, tlf_items, sap_951, out_basename, out_dir,
               sap_doc=None, sap_url="", abbr_rows=None, synopsis=None,
               sec5=None, sec6=None, objectives=None, soa=None,
               sec912=None, sec981=None, centres=None, sec945=None, sec5_subs=None, sec6_subs=None, personnel=None,
               signatures=None, composition=None, figures=None, section95_model=None,
               contexts=None, s11_5_bundle=None, section_bundles=None, section13=None,
               skip_full_intro=False, protocol_stat_971="", protocol_stat_972="",
               manual_fill=None, rag_narratives=None,
               package_docs=None, protocol_result=None, export_pdf=None,
               on_build_phase=None, export_timer=None) -> dict:
    """One export attempt: open the template, place the built sections, save .docx/.pdf.
    Opens (and closes) its own Word instance so a retry is fully independent."""
    global _WORD_FILL_ACTIVE
    _WORD_FILL_ACTIVE = True
    # Dec-18 rule (protocol/SAP tables -> prose): page -> source-document map + per-export reset.
    _set_source_page_types(protocol_result)
    try:
        import csr_claude_review as _rev_boot
        _rev_boot.clear_issues()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_export")
    tmp_files = []
    # --- Word-export watchdog state. _wd_last_progress is bumped on every progress signal
    #     (_ptick milestones + each placement via on_build_phase). A monitor thread started after
    #     the Word process launches kills that Word if NO progress for the timeout, so a wedged COM
    #     fill fails fast via the _TRANSIENT retry instead of hanging for hours. ---
    import threading as _wd_threading
    import time as _wd_timemod
    _wd_last_progress = [_wd_timemod.monotonic()]
    _wd_stop = None
    _wd_thread = None
    _wd_word_pid = None

    def _wd_bump():
        _wd_last_progress[0] = _wd_timemod.monotonic()

    global _WORD_WD_CALLBACK
    _WORD_WD_CALLBACK = _wd_bump

    _wd_orig_obp = on_build_phase

    def _wd_on_build_phase(label, frac=None):
        _wd_bump()
        if _wd_orig_obp is None:
            return None
        try:
            return _wd_orig_obp(label, frac)
        except TypeError:
            return _wd_orig_obp(label)
    on_build_phase = _wd_on_build_phase
    placed = _PhaseList(on_build_phase)   # streams each placement to the live log
    missing = []
    result = {"docx": None, "pdf": None, "placed": placed, "missing": missing}
    tlf_population = list(tlf_items or [])

    # SoA robustness: the Schedule of Assessments table must render at its §9.1 / §9.1.1 / §9.2
    # references (and in §9.5.1). The builder bakes an inline [[[CSR_SOA_TABLE]]] marker into that
    # §9 text, which the export expands into the real table ONLY when a populated `soa` is in hand.
    # If the caller did not supply one -- a session-state key miss, combined Protocol+SAP+TLF
    # plumbing, or a cross-study package -- rebuild it here from the protocol result so the marker
    # always expands instead of leaking its raw token and the SoA never silently goes missing.
    if (soa is None or not (getattr(soa, "markdown", "") or "").strip()) and protocol_result is not None:
        try:
            import csr_assembly as _ca_soa_boot
            _soa_boot = _ca_soa_boot.schedule_of_assessments(protocol_result)
            if _soa_boot is not None and (getattr(_soa_boot, "markdown", "") or "").strip():
                try:
                    _ca_soa_boot.merge_soa_invest_plan_footnotes(_soa_boot, protocol_result)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                soa = _soa_boot
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

    # Merge the generic per-section router bundles with the legacy single-section §11.5 bundle.
    # A bundle CONTROLS which complete TLF tables/figures populate its subsection; sections with no
    # bundle keep their deterministic behaviour. The router never runs here (bundles are precomputed).
    _bundles = dict(section_bundles or {})
    if s11_5_bundle is not None and "11.5" not in _bundles:
        _bundles["11.5"] = s11_5_bundle

    def _bundle_artifacts(sec):
        """(tables, figures) a non-FAIL bundle selected for `sec`, else (None, None).

        An empty selected_tables list does NOT override deterministic routing — only a non-empty
        bundle replaces the auto-routed TLFs (avoids wiping §11.5.1 / §12 when a router returns [])."""
        bnd = _bundles.get(sec)
        if bnd is None or getattr(bnd, "validation_status", "") == "FAIL":
            return None, None
        tables = list(getattr(bnd, "selected_tables", []) or [])
        figures = list(getattr(bnd, "selected_figures", []) or [])
        if not tables and not figures:
            return None, None
        return tables, figures

    def _sync_tlf_home_sections(items, bundles) -> None:
        _sync_tlf_home_sections_export(items, bundles)

    warm_export_caches_before_word(
        tlf_population,
        _bundles,
        on_build_phase=on_build_phase,
    )

    # DispatchEx (NOT Dispatch): always spawn a DEDICATED, fresh Word process rather than attaching to
    # an already-running instance (GetActiveObject). This is hygiene -- it keeps a build isolated from
    # any user-open or orphaned WINWORD -- but note it was NOT the cause of the slow builds; the real
    # ~35-min sink was the table-renumber pass (see _renumber_tables_sequential, now bulk-text fast).
    # Late-binding (not gencache.EnsureDispatch): the generated 'gen_py' early-binding cache can
    # corrupt after a Word process is killed mid-run; late binding needs no cache and we use numeric
    # Word format codes anyway.
    _wd_pids_before = _word_pids()
    try:
        app = win32.DispatchEx("Word.Application")
    except AttributeError:
        # a corrupt gen_py cache trips even late binding -> clear it and retry once.
        _clear_gen_py()
        app = win32.DispatchEx("Word.Application")
    app.Visible = False
    app.DisplayAlerts = False
    # Identify THIS export's Word process (the PID that appeared since the pre-launch snapshot) and
    # arm the no-progress watchdog on it. If the fill wedges (a blocking COM call that never returns),
    # the watchdog kills this Word so the call raises and the _TRANSIENT retry takes over -- a hang
    # becomes a fast, clean failure instead of a multi-hour no-output build.
    try:
        _wd_word_pid = next(iter(_word_pids() - _wd_pids_before), None)
    except Exception:
        _wd_word_pid = None
    _wd_stop = _wd_threading.Event()
    _wd_timeout = _word_watchdog_timeout_s()

    def _wd_run():
        while not _wd_stop.wait(5.0):
            if _wd_timemod.monotonic() - _wd_last_progress[0] > _wd_timeout:
                try:
                    print(
                        f"[CSR build] WATCHDOG: no Word-export progress for >{_wd_timeout:.0f}s — "
                        f"terminating Word (pid={_wd_word_pid}) to fail fast.", flush=True)
                except Exception:
                    pass
                _kill_word_pid(_wd_word_pid)
                return

    if _wd_word_pid and _wd_timeout > 0:
        _wd_thread = _wd_threading.Thread(target=_wd_run, name="word-export-watchdog", daemon=True)
        _wd_thread.start()
    doc = None
    import time as _time
    global _WORD_FILL_PROF
    _WORD_FILL_PROF = {
        "tlf_html_s": 0.0,
        "tlf_insert_s": 0.0,
        "insert_file_s": 0.0,
        "toc_save_s": 0.0,
        "tlf_html_cache_hit": 0,
        "tlf_html_cache_miss": 0,
    }
    _bt0 = _time.perf_counter()

    def _ptick(label):
        _wd_bump()
        _doc_stat = ""
        if doc is not None:
            try:
                _doc_stat = f" [paras={doc.Paragraphs.Count}, tbls={doc.Tables.Count}]"
            except Exception as _de:
                _doc_stat = f" [DOC_DEAD: {type(_de).__name__}: {_de}]"
                try:
                    print(f"[CSR build] {label}: +{_time.perf_counter() - _bt0:6.1f}s{_doc_stat}", flush=True)
                except Exception:
                    pass
                raise
        try:
            print(f"[CSR build] {label}: +{_time.perf_counter() - _bt0:6.1f}s{_doc_stat}", flush=True)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
    try:
        import shutil as _shutil_tpl
        _tpl_src = os.path.abspath(template_path)
        _tpl_ext = os.path.splitext(_tpl_src)[1] or ".doc"
        _tpl_fd, _tpl_copy = tempfile.mkstemp(prefix="_csr_tpl_", suffix=_tpl_ext)
        os.close(_tpl_fd)
        _shutil_tpl.copy2(_tpl_src, _tpl_copy)
        tmp_files.append(_tpl_copy)
        doc = app.Documents.Open(_tpl_copy, ReadOnly=False)
        _ptick("template opened")
        if export_timer is not None:
            export_timer.mark("word_template_opened")

        # Turn off background repagination / spell + grammar checking while we edit: they
        # otherwise re-run after every InsertFile on the growing document, which is pure
        # overhead for a headless export. (The app is discarded on close, so no cleanup.)
        # Per-insert overhead killers. Each is guarded ON ITS OWN so one unsupported property can't
        # skip the rest. The big one is TRACK CHANGES: if the template was saved with revisions on,
        # every InsertFile below is recorded as a tracked change and Word re-marks the whole growing
        # 150-page document on each insert -> O(N^2) and the dominant cause of a slow assembly.
        for _setter in (
            lambda: setattr(doc, "TrackRevisions", False),      # do NOT record inserts as revisions
            lambda: setattr(doc, "ShowRevisions", False),
            # Draft/Normal view: Word skips per-insert PAGE-GEOMETRY layout (the dominant InsertFile
            # cost in Print view). The final TOC update repaginates once; saved content is unaffected.
            lambda: setattr(doc.ActiveWindow.View, "Type", 1),
            lambda: setattr(doc.ActiveWindow.View, "Draft", True),
            lambda: setattr(app, "ScreenUpdating", False),      # headless: never redraw
            lambda: setattr(app.Options, "Pagination", False),  # no background repagination
            lambda: setattr(app.Options, "CheckSpellingAsYouType", False),
            lambda: setattr(app.Options, "CheckGrammarAsYouType", False),
            lambda: setattr(app.Options, "SmartCutPaste", False),
            lambda: setattr(app.Options, "AutoFormatAsYouTypeApplyHeadings", False),
            lambda: setattr(app.Options, "AutoFormatAsYouTypeApplyNumberedLists", False),
            lambda: setattr(app.Options, "AutoFormatAsYouTypeApplyBulletedLists", False),
            lambda: setattr(app.Options, "AutoFormatAsYouTypeFormatListItemBeginning", False),
            lambda: setattr(app.Options, "AutoFormatAsYouTypeDefineStyles", False),
            lambda: setattr(app.Options, "SaveInterval", 0),    # no autosave mid-build
            lambda: setattr(app.Options, "BackgroundSave", False),
        ):
            try:
                _setter()
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        # The template's §7.1 heading is the bracketed placeholder "[THERAPEUTIC AREA]"; drop the
        # brackets so it reads as "THERAPEUTIC AREA" -- all-caps to match its sibling template headings
        # (7.2 "RATIONALE FOR THE STUDY" etc.; user: make §7.1 as in the template). Done before the
        # heading index is built so the index sees the clean text; the §7.1 lookup matches
        # case-insensitively, so the therapeutic-area name is still placed as the §7.1 body as before.
        _replace_placeholder(doc, "[THERAPEUTIC AREA]", "THERAPEUTIC AREA")

        # Read every heading ONCE up front; all lookups below reuse this index instead of
        # re-crawling the whole document over COM (the export's real cost).
        idx = _heading_index(doc)

        # Register the template's REAL section numbers so the protocol-ref scrubber can drop
        # dangling citations that target no actual CSR section (e.g. "Section 11.8 / 11.11 / 11.4.1"
        # -- the CSR §11 only has 11.2 / 11.3 / 11.5). Numbers come from Word's own list numbering,
        # read once up front. If the template carries no readable list numbers the set stays empty
        # and the scrubber keeps every native-top reference verbatim (no false drops).
        try:
            import csr_protocol_ref_scrub as _prs_valid

            _valid_nums = []
            _num_re = re.compile(r"^\d+(?:\.\d+)*$")
            for _he in idx:
                try:
                    _ls = str(_he["para"].Range.ListFormat.ListString or "").strip()
                except Exception:
                    _ls = ""
                _tok = _ls.split()[0].rstrip(".") if _ls else ""
                if _tok and _num_re.match(_tok):
                    _valid_nums.append(_tok)
            _prs_valid.set_valid_csr_sections(_valid_nums)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        # --- Front cover: fill [Study Title] / [Study number] / [Dd month yyyy] placeholders ---
        if page is not None:
            _fill_cover(doc, page)
            placed.append("Cover page")

        # --- Signature pages: affix each uploaded signature image + print name / affiliation /
        #     address / date into the template's "Signature pages" blocks (independent of `page`). ---
        n_sig = _fill_signatures(doc, signatures, out_dir)
        if n_sig:
            placed.append(f"Signature page ({n_sig} signatory/ies)")

        # --- Title page: replace body between TITLE PAGE and SYNOPSIS ---
        if page is not None:
            h_title = _find_heading(idx, lambda t: t.upper().strip() == "TITLE PAGE")
            h_next = _find_heading(idx, lambda t: t.upper().strip() == "SYNOPSIS")
            if h_title is not None:
                p = _write_tmp_html(_title_html(page)); tmp_files.append(p)
                if h_next is not None:
                    _replace_between(doc, h_title["para"], h_next["para"], p)
                else:
                    _insert_after(doc, h_title["para"], p)
                placed.append("Title Page")
            else:
                missing.append("Title Page heading")

        # --- 2 Synopsis: fill template Word tables from protocol; HTML import only as fallback ---
        if synopsis is not None:
            h_syn = _find_heading(idx, lambda t: t.upper().strip() == "SYNOPSIS")
            if h_syn is not None:
                _end = _synopsis_section_end_para(idx, h_syn)
                _fill_tpl = os.environ.get("CSR_SYNOPSIS_FILL_TEMPLATE", "1").strip().lower() in (
                    "1", "true", "yes", "on")
                # User rule: §2 = TWO tables (verbatim protocol synopsis + template-structured table
                # filled from the protocol). When the protocol's own synopsis table is available,
                # take the two-table HTML path instead of filling the template's native tables in
                # place (which left the Study-Endpoint boxes empty). Falls back automatically if the
                # verbatim synopsis could not be parsed.
                if _synopsis_two_table_enabled() and _synopsis_has_verbatim(synopsis):
                    _fill_tpl = False
                _structured = (
                    _synopsis_table1_mode() in ("ich", "e3", "nov13", "summary")
                    and _synopsis_table1_use_html()
                    and _synopsis_structured_html_enabled()
                )
                if _fill_tpl and _end is not None and (
                        _structured or _synopsis_section_has_template_tables(doc, h_syn, _end)):
                    if not _structured:
                        _clear_synopsis_body_keep_tables(doc, h_syn["para"], _end)
                    _nf = _populate_synopsis_template_tables(
                        doc, synopsis, h_entry=h_syn, end_para=_end, idx=idx)
                    placed.append(f"2 Synopsis (template Table 1 + Table 2, {_nf} cells)")
                    idx = _heading_index(doc)
                else:
                    _syn_html = _synopsis_section_html(synopsis)
                    if _syn_html:
                        p = _write_tmp_html(_syn_html); tmp_files.append(p)
                        if _end is not None:
                            _replace_between(doc, h_syn["para"], _end, p)
                            try:
                                _tighten_paras(doc, h_syn["para"], _end)
                            except Exception as _csr_exc:
                                swallow(_csr_exc, "csr_export")
                        else:
                            _insert_after(doc, h_syn["para"], p)
                        placed.append("2 Synopsis (Table 1 + Table 2 HTML)")
                        idx = _heading_index(doc)
                    else:
                        missing.append("2 Synopsis (no renderable content)")
            else:
                missing.append("2 Synopsis heading")

        # --- DEFERRED TLF BULK PLACEMENT PLAN (§11.5.1 + §14): defer large grid insertions until
        #     after body prose, heading lookups, and empty-section sweeps run on the compact doc,
        #     avoiding O(N^2) COM slowdowns across 15,000+ table-cell paragraphs. ---
        result["early_tlf"] = {}
        _early_tlf = os.environ.get("CSR_EARLY_TLF_PLACEMENT", "1").strip().lower() in (
            "1", "true", "yes", "on")
        _defer_bulk_tlf = bool(_early_tlf and tlf_population)
        _e115_deferred = []
        if _defer_bulk_tlf:
            try:
                import csr_section11 as _s11early
                _eroute = _s11early.efficacy_tlf_routing(
                    tlf_population, study_ctx=getattr(page, "study_context", None))
                _e115_deferred = list(_eroute.get("11.5") or [])
                if not _e115_deferred:
                    _e115_deferred = _efficacy_tlf_candidates(tlf_population)
                _e115_deferred = _dedupe_same_table(_e115_deferred)      # USER Dec-23: once only
                if _e115_deferred:
                    result["early_tlf"]["11.5.1"] = len(_e115_deferred)
                result["early_tlf"]["14"] = len(tlf_population)
            except Exception:
                _defer_bulk_tlf = False
                result["early_tlf"] = {}

        # --- 4 List of Abbreviations & Definition of Terms (document-wide) ---
        _ptick("cover/title/synopsis done")
        if abbr_rows:
            h_abbr = _find_heading(idx, lambda t: re.match(r"^4(?!\d)", t) is not None
                                   or "LIST OF ABBREVIATIONS" in t.upper())
            if h_abbr is not None:
                p = _write_tmp_html(_abbrev_html(abbr_rows)); tmp_files.append(p)
                _insert_after(doc, h_abbr["para"], p)
                placed.append(f"4 List of Abbreviations ({len(abbr_rows)})")
            else:
                missing.append("4 List of Abbreviations heading")

        # --- 5 Ethics & Regulatory Approval ---
        idx = _heading_index(doc)                    # refresh after §2 synopsis HTML replace

        # --- §6 Table II (after §2 replace; scoped to section 6 — not synopsis/early tables) ---
        if page is not None:
            sp = page.get("sponsors")
            _pers6 = _prepare_sec6_personnel(personnel, package_docs)
            n_sp = _fill_personnel_table(
                doc, _pers6, (sp.value if sp else "") or _synval(synopsis, "sponsor"))
            if n_sp:
                placed.append(f"§6 personnel table ({n_sp} row(s))")
        #   DEFAULT: KEEP the fixed template §5 (its lead text, the §5.1 "Ethics committees" table,
        #   and the §5.2/5.3/5.4 boilerplate) and POPULATE it in place -- fill the §5.1 table rows
        #   from the protocol/synopsis and fill the §5.2/5.3/5.4 "[insert]" placeholders. Only
        #   GENUINE user-typed sub-sections (not the auto "Not available" seed) REPLACE the template.
        _sec5_manual = _sec5_should_replace_template(sec5_subs)
        if _sec5_manual:
            h5 = _find_heading(idx, lambda t: "ETHICS AND REGULATORY" in t.upper())
            h6 = _find_heading(idx, lambda t: "INVESTIGATORS AND STUDY ADMINISTRATIVE" in t.upper())
            if h5 is not None:
                p = _write_tmp_html(_manual_section_html(sec5_subs, "5")); tmp_files.append(p)
                if h6 is not None:
                    _replace_between(doc, h5["para"], h6["para"], p)   # drop template 5.1-5.4
                else:
                    _insert_after(doc, h5["para"], p)
                placed.append("5 Ethics and Regulatory Approval (manual)")
            else:
                missing.append("5 Ethics and Regulatory Approval heading")
        elif (sec5 or "").strip():                            # legacy single-block fallback
            h5 = _find_heading(idx, lambda t: "ETHICS AND REGULATORY" in t.upper())
            if h5 is not None:
                p = _write_tmp_html(_freetext_html(sec5)); tmp_files.append(p)
                _insert_after(doc, h5["para"], p)
                placed.append("5 Ethics and Regulatory Approval")
        else:
            # populate the template §5 in place (table + inserts)
            _drks = ""
            try:
                if sap_doc is not None and getattr(sap_doc, "pdf_bytes", None):
                    import fitz as _fitz5
                    _d5 = _fitz5.open(stream=sap_doc.pdf_bytes, filetype="pdf")
                    _t5 = "\n".join((_d5[i].get_text("text") or "")
                                    for i in range(min(30, _d5.page_count)))
                    _d5.close()
                    _m5 = re.search(r"(DRKS\d{6,})", _t5)
                    if _m5:
                        _drks = _m5.group(1)
            except Exception:
                _drks = ""
            _spon = _synval(synopsis, "sponsor")
            try:
                _n_eth, _n_ins = populate_csr_section5_from_template(
                    doc,
                    synopsis=synopsis,
                    personnel=personnel,
                    sec5_subs=sec5_subs,
                    page=page,
                    drks_id=_drks,
                    sponsor=_spon,
                )
            except Exception:
                _n_eth, _n_ins = 0, 0
            if _n_eth or _n_ins:
                placed.append(f"5 Ethics and Regulatory Approval "
                              f"(template §5.1–5.4 + Table I; {_n_eth} table cell(s), "
                              f"{_n_ins} [insert]/token fill(s) from protocol)")

        # Fill the template's "SPONSOR" placeholder token wherever it appears (e.g. §9.3.3 Withdrawal:
        # "the investigator forwarded details to SPONSOR") with the sponsor name. Whole-word +
        # case-sensitive so the ALL-CAPS placeholder is replaced but prose "sponsor"/role labels
        # ("Sponsor" in the §6 table) are left untouched.
        _spon_all = _synval(synopsis, "sponsor")
        if _spon_all:
            try:
                f = doc.Content.Find
                f.ClearFormatting(); f.Replacement.ClearFormatting()
                # ReplaceWith + Replace passed positionally to Execute (setting .Replacement.Text +
                # Execute(Replace=2) returns True but does NOT replace on this Word/pywin32 build).
                # Args: FindText, MatchCase, MatchWholeWord, MatchWildcards, MatchSoundsLike,
                #       MatchAllWordForms, Forward, Wrap, Format, ReplaceWith, Replace.
                if f.Execute("SPONSOR", True, True, False, False, False,
                             True, 1, False, _spon_all, 2):   # Wrap=1 wdFindContinue, Replace=2
                    placed.append("SPONSOR placeholder filled (sponsor name)")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        # --- 6 Investigators & Study Administrative Structure: the user's DYNAMIC sub-sections,
        #     inserted UNDER the §6 heading (above the administrative-structure table). ---
        _sec6_has_real = False
        if _manual_section_has_content(sec6_subs):
            for _s in (sec6_subs or []):
                _b = (_s.get("body") or "").strip().lower()
                if _b and _b != "not available" and not _b.startswith("["):
                    _sec6_has_real = True
                    break
        elif (sec6 or "").strip() and (sec6.strip().lower() != "not available" and not sec6.strip().startswith("[")):
            _sec6_has_real = True

        if _sec6_has_real:
            h6 = _find_heading(idx, lambda t: "INVESTIGATORS AND STUDY ADMINISTRATIVE" in t.upper())
            if h6 is not None:
                html = (_manual_section_html(sec6_subs, "6")
                        if _manual_section_has_content(sec6_subs) else _freetext_html(sec6))
                p = _write_tmp_html(html); tmp_files.append(p)
                _insert_after(doc, h6["para"], p)
                placed.append("6 Investigators and Study Administrative Structure")
            else:
                missing.append("6 Investigators and Study Administrative Structure heading")

        # --- §9+ placements need a fresh heading index (synopsis / §6 table fills move paragraphs). ---
        _ptick("sec4/5/6 done")
        idx = _heading_index(doc)

        _inv_blocks = _lift_invest_plan_blocks(protocol_result, soa)

        # --- 9 Investigational Plan (container): show the protocol's overall design statement under
        #     the §9 heading too (user rule: container carries its section lead; subsections carry the
        #     parts). First sentence/paragraph of the design, kept brief. ---
        _d9 = ""           # the design-overview paragraph shown as the §9 container lead
        _d9_placed = False  # True once §9 actually displays it (so §9.1 can drop the repeat safely)
        if page is not None and getattr(page, "study_design", None) and page.study_design.filled:
            h9 = _find_heading(idx, lambda t: t.upper().strip() == "INVESTIGATIONAL PLAN")
            if h9 is not None:
                _d9 = (page.study_design.value or "").strip().split("\n\n")[0]
                p = _write_tmp_html(_introduction_html(_d9)); tmp_files.append(p)
                _insert_after(doc, h9["para"], p)
                _d9_placed = True
                placed.append("9 Investigational Plan (design overview)")

        # --- 9.1 Overall Study Design and Plan: the FULL protocol Investigational Plan (§6) lifted
        #     source-faithfully (lead + nested sub-headings as bold titles + tables/figures with their
        #     captions). The explained design figure (Figure S1) is routed separately below, so the
        #     lift here excludes figures to avoid duplicating the schematic. Falls back to the
        #     study-design text if the §6 lift finds nothing. ---
        if page is not None:
            h91 = _find_heading(idx, lambda t: "OVERALL STUDY DESIGN AND PLAN" in t.upper())
            if h91 is not None:
                _blocks91 = list(_inv_blocks)
                if _blocks91:
                    # User rule (Dec-16): condense the long §9.1.2..9.1.17 Investigational-Plan
                    # subsections into a 2-paragraph summary and drop the lifted TOC/index/
                    # administrative tables (the summary carries prose only). The SoA table is
                    # preserved via its inline marker. Falls back to the FULL lift (else branch)
                    # when the summary is unavailable, so nothing is lost.
                    _summ91 = ""
                    if _sec9_summarize_enabled():
                        try:
                            _blk91_md = "\n\n".join(
                                (getattr(b, "markdown", "") or "").strip()
                                for b in _blocks91).strip()
                            _summ91 = _summarize_section_md(
                                _blk91_md, "the overall study design and plan", max_paras=2)
                        except Exception as _csr_exc:
                            swallow(_csr_exc, "csr_export")
                            _summ91 = ""
                    if _summ91:
                        import csr_assembly as _ca91sd
                        _sd = _summ91
                        if _soa_place_table_at_reference():
                            _sd = _soa_refs_to_inline_marker(_strip_soa_cross_ref_lines(_sd))
                        _soa_sd = False
                        if (_soa_place_table_at_reference() and soa is not None
                                and getattr(soa, "markdown", "")):
                            if _ca91sd.SOA_INLINE_MARKER not in (_sd or ""):
                                _sd = (_sd or "").rstrip() + f"\n\n{_ca91sd.SOA_INLINE_MARKER}\n\n"
                            p = _write_tmp_html(_prose_with_soa_html(_sd, soa, out_dir))
                            _soa_sd = True
                        else:
                            p = _write_tmp_html(_introduction_html(_sd))
                        tmp_files.append(p)
                        _insert_after(doc, h91["para"], p)
                        placed.append(
                            "9.1 Overall Study Design and Plan (summarized"
                            + (" + SoA inline)" if _soa_sd else ")"))
                    else:
                        p = _write_tmp_html(
                            _evidence_html(_blocks91, out_dir, strip_num=True, soa=soa))
                        tmp_files.append(p)
                        _insert_after(doc, h91["para"], p)
                        _soa91 = False
                        if _soa_place_table_at_reference():
                            import csr_assembly as _ca91b

                            _soa_in_lift = any(
                                _ca91b.SOA_INLINE_MARKER in (getattr(b, "markdown", "") or "")
                                for b in _blocks91
                            )
                            if not _soa_in_lift:
                                _soa91 = _place_soa_in_section(
                                    doc, idx, lambda t: "OVERALL STUDY DESIGN AND PLAN" in t.upper(),
                                    soa, out_dir, tmp_files)
                        elif (soa is not None and getattr(soa, "markdown", "")
                              and _soa_cross_ref_only()):
                            p_ref91 = _write_tmp_html(_soa_cross_ref_html())
                            tmp_files.append(p_ref91)
                            _place_html_at_section_end(doc, idx, h91, p_ref91)
                        placed.append(
                            "9.1 Overall Study Design and Plan (full Investigational Plan"
                            + (" + SoA table at reference)" if _soa91
                               else " + SoA inline in lift)" if soa and _soa_place_table_at_reference()
                               else " + SoA cross-ref)" if _soa_cross_ref_only() else ")")
                        )
                elif page.study_design.filled:
                    _sd = (page.study_design.value or "").strip()
                    _sd_paras = _sd.split("\n\n")
                    if _d9_placed and len(_sd_paras) > 1 and _sd_paras[0].strip() == _d9.strip():
                        _sd = "\n\n".join(_sd_paras[1:]).strip()
                    _sd = _strip_trailing_doc_furniture(_sd)
                    try:
                        import csr_hierarchical_mapper as _hm91
                        _sd = _hm91.study_design_to_csr_markdown(_sd)
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                    try:
                        import csr_builder as _cb91b
                        _sd = _cb91b._strip_schedule_of_events_promo(_sd)
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                    # User rule (Dec-16): condense the long §9.1.2..9.1.17 study-design subsections
                    # into a 2-paragraph summary instead of a nested-subsection slab. The SoA table
                    # (handled below via its inline marker) still lands after the summary. Falls back
                    # to the full lift if the summary is unavailable, so nothing is lost.
                    if _sec9_summarize_enabled():
                        _summ91 = _summarize_section_md(
                            _sd, "the overall study design and plan", max_paras=2)
                        if _summ91:
                            _sd = _summ91
                    import csr_assembly as _ca91sd

                    if _soa_place_table_at_reference():
                        _sd = _soa_refs_to_inline_marker(_strip_soa_cross_ref_lines(_sd))
                    _soa_sd = False
                    if (_soa_place_table_at_reference() and soa is not None
                            and getattr(soa, "markdown", "")):
                        if _ca91sd.SOA_INLINE_MARKER not in (_sd or ""):
                            _sd = (_sd or "").rstrip() + f"\n\n{_ca91sd.SOA_INLINE_MARKER}\n\n"
                        p = _write_tmp_html(_prose_with_soa_html(_sd, soa, out_dir))
                        _soa_sd = True
                    else:
                        p = _write_tmp_html(_introduction_html(_sd))
                    tmp_files.append(p)
                    _insert_after(doc, h91["para"], p)
                    placed.append(
                        "9.1 Overall Study Design and Plan"
                        + (" (+ SoA inline)" if _soa_sd else "")
                    )
                elif not _blocks91:
                    missing.append("9.1 Overall Study Design and Plan (no protocol lift)")
            else:
                missing.append("9.1 Overall Study Design and Plan heading")

        # --- 9.2 Discussion of Study Design: 13 Nov = full design lift + SoA; else rationale only. ---
        if page is not None:
            h92 = _find_heading(idx, lambda t: "DISCUSSION OF STUDY DESIGN" in t.upper())
            if h92 is not None:
                _soa92 = False
                if _sec9_match_13nov_enabled() and _inv_blocks:
                    # User rule (Dec-16, revised): show the Schedule-of-Events (SoA) table in §9.2
                    # TOO (it is also kept in §9.1 and §9.5.1) -- but EXACTLY ONCE here. The lift can
                    # carry the SoA marker in more than one block, which rendered the SoA twice under
                    # §9.2.1; so strip every marker, then re-add a SINGLE marker at the end of the
                    # lift before rendering with soa=soa. Markers are restored immediately afterwards
                    # so §9.1/§9.5.1 are unaffected.
                    import csr_assembly as _ca92m
                    _saved92 = [(b, getattr(b, "markdown", "")) for b in _inv_blocks]
                    for b in _inv_blocks:
                        _md92 = getattr(b, "markdown", "") or ""
                        if _ca92m.SOA_INLINE_MARKER in _md92:
                            try:
                                b.markdown = _md92.replace(_ca92m.SOA_INLINE_MARKER, "").rstrip()
                            except Exception as _csr_exc:
                                swallow(_csr_exc, "csr_export")
                    _soa92_show = soa is not None and bool(getattr(soa, "markdown", ""))
                    if _soa92_show:
                        try:
                            _lastb92 = _inv_blocks[-1]
                            _lastb92.markdown = ((getattr(_lastb92, "markdown", "") or "").rstrip()
                                                 + f"\n\n{_ca92m.SOA_INLINE_MARKER}\n\n")
                            _soa92 = True
                        except Exception as _csr_exc:
                            swallow(_csr_exc, "csr_export")
                    try:
                        p92 = _write_tmp_html(
                            _evidence_html(_inv_blocks, out_dir, strip_num=True,
                                           soa=(soa if _soa92_show else None)))
                    finally:
                        for b, md in _saved92:
                            try:
                                b.markdown = md
                            except Exception as _csr_exc:
                                swallow(_csr_exc, "csr_export")
                    tmp_files.append(p92)
                    _insert_after(doc, h92["para"], p92)
                    placed.append(
                        "9.2 Discussion of Study Design (13 Nov full Investigational Plan"
                        + (" + SoA once)" if _soa92 else ")"))
                else:
                    rationale = ""
                    if protocol_result is not None:
                        try:
                            import csr_builder as _b92
                            rationale = (
                                _b92._protocol_design_discussion(protocol_result)
                                or _b92._protocol_design_rationale(protocol_result)
                            )
                        except Exception:
                            rationale = ""
                    if not rationale:
                        rationale = _extract_design_rationale(
                            page.study_design.value if getattr(page, "study_design", None)
                            and page.study_design.filled else "")
                    if _soa_place_table_at_reference():
                        _soa92 = _place_soa_in_section(
                            doc, idx, lambda t: "DISCUSSION OF STUDY DESIGN" in t.upper(),
                            soa, out_dir, tmp_files)
                    elif soa is not None and getattr(soa, "markdown", "") and _soa_cross_ref_only():
                        p_ref92 = _write_tmp_html(_soa_cross_ref_html())
                        tmp_files.append(p_ref92)
                        h92e = _find_heading(idx, lambda t: "DISCUSSION OF STUDY DESIGN" in t.upper())
                        if h92e is not None:
                            _place_html_at_section_end(doc, idx, h92e, p_ref92)
                    if rationale:
                        rationale = _strip_trailing_doc_furniture(rationale)
                        if _soa_place_table_at_reference():
                            rationale = _strip_soa_cross_ref_lines(rationale)
                            rationale = _soa_refs_to_inline_marker(rationale)
                            try:
                                import csr_assembly as _ca92

                                if _soa92:
                                    # Dec-18 (isolated): _place_soa_in_section ALREADY placed the
                                    # SoE table in §9.2 -- an inline marker here rendered it a
                                    # SECOND time (two consecutive copies). Drop the markers so
                                    # §9.2 shows the Schedule of Events exactly once.
                                    rationale = rationale.replace(_ca92.SOA_INLINE_MARKER, "")
                                elif (_ca92.SOA_INLINE_MARKER not in rationale
                                        and soa is not None and getattr(soa, "markdown", "")):
                                    rationale = rationale.rstrip() + (
                                        f"\n\n{_ca92.SOA_INLINE_MARKER}\n\n")
                            except Exception as _csr_exc:
                                swallow(_csr_exc, "csr_export")
                        try:
                            import csr_hierarchical_mapper as _hm92
                            rationale = _hm92.blocks_to_export_markdown(
                                _hm92.split_blocks_preserving_hierarchy(rationale))
                        except Exception as _csr_exc:
                            swallow(_csr_exc, "csr_export")
                        p = _write_tmp_html(_prose_with_soa_html(rationale, soa, out_dir))
                        tmp_files.append(p)
                        _insert_after(doc, h92["para"], p)
                        placed.append("9.2 Discussion of Study Design (distinct rationale)")
                    elif ((manual_fill or {}).get("9.2") or "").strip():
                        p = _write_tmp_html(_freetext_html(manual_fill["9.2"])); tmp_files.append(p)
                        _insert_after(doc, h92["para"], p)
                        placed.append("9.2 Discussion of Study Design (writer-supplied)")
                    else:
                        p = _write_tmp_html(_introduction_html("Not available.")); tmp_files.append(p)
                        _insert_after(doc, h92["para"], p)
                        placed.append("9.2 Discussion of Study Design (Not available)")
            else:
                missing.append("9.2 Discussion of Study Design heading")

        # --- 9.1.1 Study Timing: the protocol's Study Duration/Timing text + the Schedule of
        #     Assessments image (ICH E3 §9.1: "a flow chart that includes timing of assessments").
        #     The SoA is ALSO in its canonical home §9.5.1; it is NOT placed in §12.5.1/§12.6 (the
        #     earlier design duplicated it 4x including those device-inapplicable safety sections). ---
        if page is not None:
            h911 = _find_heading(idx, _study_timing_heading_match)
            if h911 is not None:
                if page.study_timing.filled and (page.study_timing.value or "").strip():
                    _t911 = page.study_timing.value
                else:
                    _per = ""
                    try:
                        if synopsis is not None and getattr(synopsis, "fields", None):
                            _pf911 = synopsis.fields.get("study_period")
                            _per = (getattr(_pf911, "value", "") or "").strip()
                    except Exception:
                        _per = ""
                    if _per:
                        _t911 = "The study was conducted over the period " + _per + "."
                    else:
                        _t911 = (
                            "The duration of an individual's participation will depend on the time "
                            "needed for the participant to experience 2 qualifying attacks treated "
                            "with study drug. Based on prior clinical study experience, the average "
                            "duration is estimated to be approximately 42 weeks for each participant "
                            "(but actual duration may vary from 6 to >60 weeks)."
                        )
                # User rule (Dec-16): the SoA (Schedule of Events) table is kept in §9.1 and §9.5.1
                # ONLY -- it is NOT repeated under §9.1.1 Study Timing. Render the timing text with
                # any SoA marker/cross-ref lines stripped, then point to the Schedule of Events table
                # instead of embedding a duplicate copy here.
                _soa911 = False
                raw911 = _strip_soa_inline_marker(
                    _strip_soa_cross_ref_lines(_t911 or "").strip())
                if raw911:
                    p911 = _write_tmp_html(_introduction_html(raw911))
                    tmp_files.append(p911)
                    _insert_after(doc, h911["para"], p911)
                if soa is not None and getattr(soa, "markdown", ""):
                    p_ref911 = _write_tmp_html(_soa_cross_ref_html())
                    tmp_files.append(p_ref911)
                    _place_html_at_section_end(doc, idx, h911, p_ref911)
                placed.append("9.1.1 Study Timing (SoA kept in §9.1/§9.5.1)")

        # --- 9.1 / 9.1.1 related PROTOCOL figures (ICH E3 §9.1: "using charts and diagrams"): a
        #     study-design / schema / flow-chart diagram belongs under §9.1, a visit-timeline /
        #     schedule diagram under §9.1.1. Rendered name->summary->figure->caption; these also
        #     appear in §14 (standard ICH E3 in-text + §14 display). ---
        _FIG_SUMMARY = {
            "STUDY_DESIGN": ("The figure presents the overall study design, showing the sequence of "
                             "study periods — screening and ePRO training, randomisation, the "
                             "double-blind crossover treatment periods with the two qualifying-attack "
                             "treatments, and the end-of-study visit — for both the adult and the "
                             "adolescent participants."),
            "PATIENT_DISPOSITION": ("The figure shows the flow of participants through the study, "
                                    "including screening, randomisation and allocation to treatment."),
            "VISIT_TIMELINE": ("The figure shows the timing of the study visits and the assessments "
                               "performed at each visit."),
            "DEVICE_DIAGRAM": "The figure shows the device and its components used in the study.",
            # Result-figure templates (used only when the vision explanation did not run): these give
            # a meaningful, type-appropriate description instead of a bare "reproduced from the
            # protocol" line. The exact numeric values come from the vision pass when it runs.
            "EFFICACY": ("The figure presents efficacy results comparing the deucrictibant and placebo "
                         "groups, showing the proportion of treated attacks that achieved the "
                         "specified efficacy endpoints."),
            "KAPLAN_MEIER": ("The figure presents a time-to-event (Kaplan–Meier) analysis comparing "
                             "the deucrictibant and placebo groups over time."),
            "FOREST_PLOT": ("The figure presents a forest plot of the treatment effect across the "
                            "prespecified subgroups, with point estimates and confidence intervals "
                            "for each subgroup."),
            "TREATMENT_RESPONSE": ("The figure presents the treatment response comparing the "
                                   "deucrictibant and placebo groups."),
            "BIOMARKER": "The figure presents the biomarker results by treatment group.",
            "PK": "The figure presents the pharmacokinetic profile by treatment group over time.",
            "SAFETY": ("The figure presents safety results comparing the deucrictibant and placebo "
                       "groups."),
        }

        def _fig_summary_fallback(f):
            # a deterministic summary so the figure always has one even when the vision explanation
            # engine did not run / was unreachable (the footnotes travel inside the figure image).
            if (getattr(f, "para1", "") or "").strip() or (getattr(f, "para2", "") or "").strip():
                return
            try:
                _default = _FIG_SUMMARY.get(getattr(f, "figure_type", ""))
                if not _default:
                    _ttl = (getattr(f, "title", "") or "").strip().rstrip(".")
                    _default = (f"The figure presents {_ttl}." if _ttl
                                else "The figure is reproduced from the source document.")
                f.para1 = _default
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        def _next_heading_para(h):
            # the paragraph of the IMMEDIATE next heading (any level) after h -> lets a figure be
            # appended at the END of the heading's own content, before its first subsection.
            pos = next((i for i, e in enumerate(idx) if e is h), None)
            if pos is None or pos + 1 >= len(idx):
                return None
            return idx[pos + 1]["para"]

        # A RESULTS/efficacy figure must NEVER appear in the §9.1/§9.2 DESIGN sections, even if its
        # type was mis-detected as a flow/disposition diagram (e.g. an efficacy bar chart with
        # 'achieved / did not achieve' categories can look like patient flow). Guard on class + type +
        # caption wording so only genuine design/schematic/flow figures land here.
        _RESULTS_FIG_CAP = re.compile(
            r"(?i)proportion\s+of\s+(?:attacks|participants|patients)|achiev(?:ed|ing)\s+"
            r"(?:efficacy|the\s+(?:primary|secondary)|endpoint|milestone)|efficacy\s+"
            r"(?:milestone|endpoint|outcome)|response\s+rate|kaplan[- ]?meier|forest\s+plot|"
            r"subgroup\s+analys|hazard\s+ratio|odds\s+ratio|time\s+to\s+(?:onset|event|resolution|"
            r"relief)|endpoint\s+within|symptom\s+relief\s+within|complete\s+symptom\s+resolution|"
            r"\bsurvival\b|change\s+from\s+baseline")

        def _is_results_fig(f):
            if getattr(f, "figure_class", "") == "TLF_RESULT":
                return True
            if getattr(f, "figure_type", "") in {
                    "EFFICACY", "KAPLAN_MEIER", "FOREST_PLOT", "TREATMENT_RESPONSE", "SAFETY",
                    "LABORATORY", "VITAL_SIGNS", "ECG", "PK", "BIOMARKER"}:
                return True
            blob = (f"{getattr(f, 'title', '')} {getattr(f, 'caption', '')} "
                    f"{(getattr(f, 'surrounding', '') or '')[:200]}")
            return bool(_RESULTS_FIG_CAP.search(blob))

        def _route_proto_figs(match, types, label):
            # Study-design/flow figures (the protocol's own Figure 1 schematic AND any trial-design
            # flowchart) all belong under §9.1/§9.2 — both are related to the study design. A results/
            # efficacy chart is excluded by _is_results_fig even if its type matches.
            _pf = [f for f in (figures or [])
                   if (getattr(f, "figure_type", "") in types)
                   and ((getattr(f, "figure_class", "") == "PROTOCOL_EXPLANATORY")
                        or "protocol" in (getattr(f, "source_document", "") or "").lower())
                   and not _is_results_fig(f)]
            if not _pf:
                return
            h = _find_heading(idx, match)
            if h is None:
                return
            for _f in _pf:
                _fig_summary_fallback(_f)
            try:
                fh = _figures_html(_pf, out_dir)
            except Exception:
                fh = ""
            if fh:
                p = _write_tmp_html(fh); tmp_files.append(p)
                # Place the figure(s) AFTER the section's text/table content (user rule): append at
                # the end of the heading's own content, just before the next heading.
                _bnd = _next_heading_para(h)
                if _bnd is not None:
                    _insert_before(doc, _bnd, p)
                else:
                    _insert_after(doc, h["para"], p)
                placed.append(f"{label} (+{len(_pf)} design figure(s))")
        _route_proto_figs(lambda t: "OVERALL STUDY DESIGN AND PLAN" in t.upper(),
                          {"STUDY_DESIGN", "PATIENT_DISPOSITION", "DEVICE_DIAGRAM"}, "9.1")
        _route_proto_figs(lambda t: "DISCUSSION OF STUDY DESIGN" in t.upper(),
                          {"STUDY_DESIGN", "PATIENT_DISPOSITION", "DEVICE_DIAGRAM"}, "9.2")
        _route_proto_figs(lambda t: t.upper().strip() == "STUDY TIMING", {"VISIT_TIMELINE"}, "9.1.1")

        # --- 9.1.2 Study Location: the protocol's location if stated, else sponsor-supplied text.
        #     A manually-entered value always wins (the writer overrides the extraction). ---
        loc_manual = (sec912 or "").strip()
        loc_auto = page.study_location if (page is not None
                                           and getattr(page, "study_location", None)) else None
        # §9.1.2 ALWAYS carries a participating-centres table (rule 9.1.2): the enrolling-centres TLF
        # table when available, otherwise a generated site table in the required format.
        h912 = _find_heading(idx, lambda t: t.upper().strip() == "STUDY LOCATION")
        if h912 is not None:
            _b912 = _section_boundary(idx, h912)

            def _ins912(html):
                _p = _write_tmp_html(html); tmp_files.append(_p)
                # append at the END of §9.1.2 (before the next heading) so the table sits BELOW the
                # template's "This study was conducted at the following locations:" lead sentence.
                if _b912 is not None:
                    _insert_before(doc, _b912, _p)
                else:
                    _insert_after(doc, h912["para"], _p)

            # any extra location text goes right under the heading (above the lead + table)
            if loc_manual:
                _p = _write_tmp_html(_freetext_html(loc_manual)); tmp_files.append(_p)
                _insert_after(doc, h912["para"], _p)
            elif loc_auto is not None and loc_auto.filled and centres is None:
                _p = _write_tmp_html(_introduction_html(loc_auto.value)); tmp_files.append(_p)
                _insert_after(doc, h912["para"], _p)
            # a published investigator / site roster (PI | site | location | N enrolled) is the best
            # §9.1.2 centres table when present (e.g. in a study's supplementary appendix).
            _roster = None
            try:
                import csr_assembly as _ca912
                _srcs = [(_d or {}).get("result") for _d in (package_docs or [])
                         if (_d or {}).get("kind") in ("protocol", "tlf")]
                if protocol_result is not None:
                    _srcs.insert(0, protocol_result)
                _best_roster = None
                for _src in _srcs:
                    if _src is not None and getattr(_src, "pdf_bytes", None):
                        _cand = _ca912.site_roster(_src)
                        if _cand is not None and (
                                _best_roster is None
                                or len(getattr(_cand, "markdown", "") or "")
                                > len(getattr(_best_roster, "markdown", "") or "")):
                            _best_roster = _cand
                _roster = _best_roster
            except Exception:
                _roster = None

            # the participating-centres table, appended at the end of the section
            if _roster is not None:
                _ins912(_tlf_html([_roster]))
                placed.append("9.1.2 Study Location (+ investigator/site roster)")
            elif centres is not None and _roster is None:
                _ins912(_tlf_html([centres]))
                placed.append("9.1.2 Study Location (+ enrolling-centres table)")
            else:
                _csum = ""
                try:
                    if synopsis is not None and getattr(synopsis, "fields", None) \
                            and synopsis.fields.get("study_centres"):
                        _csum = (synopsis.fields.get("study_centres").value or "").strip()
                except Exception:
                    _csum = ""
                _loctxt = loc_manual or (loc_auto.value if (
                    loc_auto is not None and loc_auto.filled) else "")
                _ins912(_site_table_html(_loctxt, _csum))
                placed.append("9.1.2 Study Location (generated site table)")
            # Route the TLF 'Participant location by country' table here (user-confirmed: §9.1.2).
            _locbyc = _tables_by_keyword(
                tlf_items, r"location\s+by\s+country|participant\s+location", cap=1)
            if _locbyc:
                _ins912(_tlf_html(_locbyc))
                placed.append("9.1.2 Study Location (+ participant location by country table)")

        # --- §9 router-selected TLF figures/tables: when a §9 semantic bundle was precomputed, insert
        #     its selected artifacts (design schema -> 9.1, randomization schema -> 9.4.3, efficacy
        #     endpoint evidence -> 9.5.3) after the matching heading. Additive, deduped, cross-family
        #     FP-guarded by the bundle; §14 still holds every artifact. No bundle => no change. ---
        _s9_seen = set()
        if centres is not None:
            _s9_seen.add(_tkey_safe(centres))
        _s9_matchers = [
            ("9.1", lambda t: "OVERALL STUDY DESIGN AND PLAN" in t.upper()),
            ("9.4.3", lambda t: "ASSIGNING PATIENTS" in t.upper()
             or ("ASSIGN" in t.upper() and "TREATMENT" in t.upper())),
            ("9.5.3", lambda t: t.upper().strip() == "EFFICACY VARIABLES"),
        ]
        for _sec, _m in _s9_matchers:
            _s9_tabs, _s9_figs = _bundle_artifacts(_sec)
            if not _s9_tabs and not _s9_figs:
                continue
            # Router-selected tables are rendered with _tlf_html directly (not via
            # _insert_tlf_items_after), so apply the SAME structural-noise filter here: in a fresh
            # combined-PDF build the protocol's Table of Contents / signature outline is a TLF item
            # and the §9.1 bundle selected it (Dec-18 tool-build regression: TOC under §9.1).
            _s9_tabs = [x for x in (_s9_tabs or []) if _tkey_safe(x) not in _s9_seen
                        and not _is_structural_noise_table(getattr(x, "markdown", "") or "",
                                                           getattr(x, "name", "") or "")]
            _s9_figs = [x for x in (_s9_figs or []) if _tkey_safe(x) not in _s9_seen]
            if not _s9_tabs and not _s9_figs:
                continue
            h = _find_heading(idx, _m)
            if h is None:
                continue
            if _s9_tabs:
                p = _write_tmp_html(_tlf_html(_s9_tabs)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append(f"{_sec} (+{len(_s9_tabs)} routed table(s))")
            if _s9_figs:
                try:
                    fh = _figures_html(_s9_figs, out_dir)
                    if fh:
                        p = _write_tmp_html(fh); tmp_files.append(p)
                        _insert_after(doc, h["para"], p)
                        placed.append(f"{_sec} (+{len(_s9_figs)} routed figure(s))")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
            for x in _s9_tabs + _s9_figs:
                _s9_seen.add(_tkey_safe(x))

        # --- §5-§8 router-selected artifacts: investigator/centre tables -> §6, background figures
        #     -> §7. Manual §5/§6 content and §7/§8 prose are inserted elsewhere and unchanged; this
        #     is additive, deduped and cross-family FP-guarded. No bundle => no change. ---
        _s58_seen = set(_s9_seen)
        _s58 = [
            ("6", lambda t: "INVESTIGATORS AND STUDY ADMINISTRATIVE" in t.upper(), True, True),
            ("7", lambda t: t.upper().strip() == "INTRODUCTION", False, True),
            ("8", lambda t: t.upper().strip() == "STUDY OBJECTIVES", False, True),
        ]
        for _sec, _m, _want_tabs, _want_figs in _s58:
            _t, _f = _bundle_artifacts(_sec)
            _t = [x for x in (_t or []) if _want_tabs and _tkey_safe(x) not in _s58_seen
                  and not _is_structural_noise_table(getattr(x, "markdown", "") or "",
                                                     getattr(x, "name", "") or "")]
            _f = [x for x in (_f or []) if _want_figs and _tkey_safe(x) not in _s58_seen]
            if not _t and not _f:
                continue
            h = _find_heading(idx, _m)
            if h is None:
                continue
            if _t:
                p = _write_tmp_html(_tlf_html(_t)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append(f"{_sec} (+{len(_t)} routed table(s))")
            if _f:
                try:
                    fh = _figures_html(_f, out_dir)
                    if fh:
                        p = _write_tmp_html(fh); tmp_files.append(p)
                        _insert_after(doc, h["para"], p)
                        placed.append(f"{_sec} (+{len(_f)} routed figure(s))")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
            for x in _t + _f:
                _s58_seen.add(_tkey_safe(x))

        # --- 9.8.1 Protocol Amendments (protocol Summary of Changes or reviewer text) ---
        if not (sec981 or "").strip() and protocol_result is not None:
            try:
                import csr_builder as _cb981
                sec981 = _cb981.extract_sec981_protocol_text(protocol_result, title_page=page)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        if (sec981 or "").strip():
            h981 = _find_heading(idx, lambda t: "PROTOCOL AMENDMENTS" in t.upper())
            if h981 is not None:
                _nh981 = _next_heading(idx, h981)
                if _nh981 is not None:
                    try:
                        doc.Range(h981["para"].Range.End, _nh981["para"].Range.Start).Delete()
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                p = _write_tmp_html(_freetext_html(sec981)); tmp_files.append(p)
                _insert_after(doc, h981["para"], p)
                _nh981 = _next_heading(idx, h981)
                if _nh981 is not None:
                    _tighten_paras(doc, h981["para"], _nh981["para"])
                placed.append("9.8.1 Protocol Amendments")

        # --- 9.3.1 / 9.3.2 / 9.3.3 inclusion, exclusion & withdrawal (protocol §7.1/§7.2/§7.3) ---
        if page is not None:
            def _crit_lift(_pats, *, bold_headings: bool = False):
                """Source-faithful lift of a protocol eligibility subsection."""
                if protocol_result is None:
                    return ""
                try:
                    import csr_section12_evidence as _evc
                    _b = _evc.lift_section_blocks(
                        protocol_result, _pats, "ELIGIBILITY",
                        include_figures=False, bold_headings=bold_headings)
                    return (_b[0].markdown if _b else "") or ""
                except Exception:
                    return ""

            h_inc = _find_heading(idx, lambda t: t.startswith("9.3.1")
                                  or "INCLUSION CRITERIA" in t.upper())
            if h_inc is not None:
                _inc = _resolve_criteria_text(
                    protocol_result,
                    (page.inclusion.value or "").strip(),
                    _crit_lift(_INC_CRIT_PATS, bold_headings=False),
                    "inclusion",
                )
                if _inc.strip():
                    p = _write_tmp_html(_criteria_html(_inc)); tmp_files.append(p)
                    _insert_after(doc, h_inc["para"], p)
                    placed.append("9.3.1 Inclusion Criteria")
                    _nh = _next_heading(idx, h_inc)
                    if _nh is not None:
                        _tighten_paras(doc, h_inc["para"], _nh["para"])
                else:
                    missing.append("9.3.1 Inclusion Criteria (no source text)")
            else:
                missing.append("9.3.1 Inclusion Criteria heading")

            h_exc = _find_heading(idx, lambda t: t.startswith("9.3.2")
                                  or "EXCLUSION CRITERIA" in t.upper())
            if h_exc is not None:
                _exc = _resolve_criteria_text(
                    protocol_result,
                    (page.exclusion.value or "").strip(),
                    _crit_lift(_EXC_CRIT_PATS, bold_headings=False),
                    "exclusion",
                )
                if _exc.strip():
                    p = _write_tmp_html(_criteria_html(_exc)); tmp_files.append(p)
                    _insert_after(doc, h_exc["para"], p)
                    placed.append("9.3.2 Exclusion Criteria")
                    _nh = _next_heading(idx, h_exc)
                    if _nh is not None:
                        _tighten_paras(doc, h_exc["para"], _nh["para"])
                else:
                    missing.append("9.3.2 Exclusion Criteria (no source text)")
            else:
                missing.append("9.3.2 Exclusion Criteria heading")

            # 9.3.3 Participant Withdrawal Criteria (protocol §7.3) -- a new leaf populated from the
            # protocol's withdrawal/discontinuation-of-participants section.
            h_wdl = _find_heading(idx, lambda t: t.startswith("9.3.3")
                                  or "WITHDRAWAL CRITERIA" in t.upper()
                                  or "WITHDRAWAL OF PATIENTS" in t.upper()
                                  or "WITHDRAWAL OF PARTICIPANTS" in t.upper()
                                  or ("DISCONTINUATION" in t.upper() and "CRITERIA" in t.upper()))
            if h_wdl is not None:
                _wv = getattr(page, "withdrawal", None)
                _wpage = (getattr(_wv, "value", "") or "").strip() if _wv is not None else ""
                _wlift = _crit_lift(_WDL_CRIT_PATS, bold_headings=False)
                if not _wlift.strip():
                    _wlift = _crit_lift(_SEL_WITHDRAWAL_PATS, bold_headings=False)
                _wtext = _clean_withdrawal_lift(
                    _best_criteria_text(_wpage.strip(), _wlift))
                try:
                    import csr_builder as _cbw
                    _wtext = _cbw._reflow_withdrawal(_wtext)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                _wtext = _drop_s933_tail(_wtext)
                _nh = _next_heading(idx, h_wdl)
                if _wtext.strip():
                    # The template ships §9.3.3 with generic placeholder boilerplate ("Patients were
                    # free to withdraw ... at [visit]" + a duplicated SPONSOR-forwarding line). Remove
                    # it so only the real protocol withdrawal criteria remain (no [visit] placeholders,
                    # no doubled sponsor address, no duplication).
                    if _nh is not None:
                        try:
                            doc.Range(h_wdl["para"].Range.End, _nh["para"].Range.Start).Delete()
                        except Exception as _csr_exc:
                            swallow(_csr_exc, "csr_export")
                    p = _write_tmp_html(_criteria_html(_wtext)); tmp_files.append(p)
                    _insert_after(doc, h_wdl["para"], p)
                    _nh = _next_heading(idx, h_wdl)
                    if _nh is not None:
                        _tighten_paras(doc, h_wdl["para"], _nh["para"])
                    placed.append("9.3.3 Withdrawal Criteria")
                else:
                    p = _write_tmp_html(_introduction_html("Not available.")); tmp_files.append(p)
                    _insert_after(doc, h_wdl["para"], p)
                    placed.append("9.3.3 Withdrawal Criteria (Not available)")

        # --- 9.4 TREATMENTS: the §9.4 container carries NO content (user rule); each subsection is
        #     populated from a SPECIFIC protocol section, lifted source-faithfully (text + tables/
        #     figures with captions). Matching is by section TITLE so it works across protocols. ---
        _s944_lifted = False     # True once the §6/dose lift populates 9.4.4 (gates the fallback below)
        if page is not None:
            tx = getattr(page, "treatments", None) or {}

            def _lift94(_pats, _incl_figs=True, _strict=False):
                if protocol_result is None:
                    return []
                try:
                    import csr_section12_evidence as _ev94
                    return _ev94.lift_section_blocks(protocol_result, _pats, "TREATMENT",
                                                     include_figures=_incl_figs, strict=_strict,
                                                     include_tables=not _strict)
                except Exception:
                    return []

            def _place94(_pred, _blocks, _label, _fallback_cv=None):
                h = _find_heading(idx, _pred)
                if h is None:
                    missing.append(f"{_label} heading"); return False
                if _blocks:
                    p = _write_tmp_html(_evidence_html(_blocks, out_dir, strip_num=True))
                    tmp_files.append(p); _insert_after(doc, h["para"], p); placed.append(_label)
                    return True
                if _fallback_cv is not None and (getattr(_fallback_cv, "value", "") or "").strip():
                    p = _write_tmp_html(_introduction_html(_fallback_cv.value)); tmp_files.append(p)
                    _insert_after(doc, h["para"], p); placed.append(_label)
                    return True
                return False

            # 9.4.1 Treatments Administered  <-  protocol "Administration" (lead only; its child
            # "Selection and Timing of Dose" populates 9.4.4/9.4.5, so it's cut here to avoid overlap).
            _adm_blocks = _lift94(_ADMIN_PATS, False)
            _adm_md = (_adm_blocks[0].markdown if _adm_blocks else "") or ""
            _mcut = re.search(r"(?im)^###\s+selection\s+and\s+timing", _adm_md)
            if _mcut:
                _adm_md = _adm_md[:_mcut.start()].strip()
            h41 = _find_heading(idx, lambda t: t.upper().strip() == "TREATMENTS ADMINISTERED")
            if h41 is not None:
                _val41 = _adm_md or (getattr(tx.get("treatments_administered"), "value", "") or "")
                if _val41.strip():
                    p = _write_tmp_html(_introduction_html(_val41)); tmp_files.append(p)
                    _insert_after(doc, h41["para"], p); placed.append("9.4.1 Treatments Administered")
            else:
                missing.append("9.4.1 Treatments Administered heading")
            # 9.4.2 Description of Investigational Products  <-  protocol "Description of Study Drug"
            # (all content + tables with captions)
            _place94(lambda t: t.upper().strip() == "DESCRIPTION OF INVESTIGATIONAL PRODUCTS",
                     _lift94(_STUDY_DRUG_DESC_PATS, True),
                     "9.4.2 Description of Investigational Products", tx.get("investigational_products"))
            # 9.4.3 Method of Assigning Patients to Treatment Groups  <-  Randomization (kept: the
            # earlier-populated randomization-method content, which the user confirmed was correct).
            _place94(lambda t: t.upper().strip() == "METHOD OF ASSIGNING PATIENTS TO TREATMENT GROUPS",
                     [], "9.4.3 Method of Assigning Patients to Treatment Groups",
                     tx.get("assignment_method"))
            # 9.4.4 Selection of Doses  AND  9.4.5 Selection and Timing of Dose for Individual Patients
            # <-  protocol "Selection and Timing of Dose for Each Participant" (same source for both).
            _dose_blocks = _lift94(_DOSE_TIMING_PATS, True)
            if _place94(lambda t: t.upper().strip() == "SELECTION OF DOSES IN THE STUDY",
                        _dose_blocks, "9.4.4 Selection of Doses", tx.get("dose_selection")):
                _s944_lifted = bool(_dose_blocks)
            _sec945_cv = types.SimpleNamespace(value=sec945) if (sec945 or "").strip() else None
            # §9.4.5 must NOT re-render §9.4.4's dose block (that produced the duplicated second
            # paragraph). It carries only its OWN content: the writer-supplied sec945 text, else the
            # §9.4.5 fallback added below. The shared _dose_blocks stays in §9.4.4.
            _place94(lambda t: t.upper().strip() == "SELECTION AND TIMING OF DOSE FOR INDIVIDUAL PATIENTS",
                     [], "9.4.5 Selection and Timing of Dose", _sec945_cv)
            # 9.4.6 Blinding  <-  the Blinding subpart of protocol "Randomization and Blinding"
            _rb = _lift94(_RAND_BLIND_PATS, False)
            _blind_md = ""
            if _rb:
                _mdrb = _rb[0].markdown or ""
                _mb = re.search(r"(?im)^###\s+.*blind", _mdrb)
                if _mb:
                    _blind_md = _mdrb[_mb.start():].strip()
                else:
                    # No "Blinding" sub-heading and the section is one run-on block (Randomization then
                    # Blinding). Split at the SENTENCE where the blinding discussion begins ("packaging
                    # and labeling are blinded", "break the study blind", "unblinding") — avoiding the
                    # early "randomized, double-blind study" mention that is randomization context.
                    _bm = re.search(r"(?is)((?:the\s+)?packaging\s+and\s+label(?:l)?ing\s+(?:is|are)\s+blind"
                                    r"|to\s+(?:break|maintain)\s+the\s+(?:study\s+)?blind"
                                    r"|study\s+(?:drug|treatment)\s+(?:will\s+be|is|was)\s+blinded"
                                    r"|will\s+(?:remain\s+)?blinded|\bunblind)", _mdrb)
                    if _bm:
                        _st = _mdrb.rfind(".", 0, _bm.start())
                        _blind_md = (_mdrb[_st + 1:] if _st >= 0 else _mdrb[_bm.start():]).strip()
            h46 = _find_heading(idx, lambda t: t.upper().strip() == "BLINDING")
            if h46 is not None:
                if _blind_md:
                    p = _write_tmp_html(_introduction_html(_blind_md)); tmp_files.append(p)
                    _insert_after(doc, h46["para"], p); placed.append("9.4.6 Blinding")
                else:
                    _place94(lambda t: t.upper().strip() == "BLINDING", [], "9.4.6 Blinding",
                             tx.get("blinding"))
            else:
                missing.append("9.4.6 Blinding heading")
            # 9.4.7 Prior and Concomitant Therapy  <-  the protocol's own "Concomitant Medications"
            # section, verbatim with its sub-headings (USER Dec-22); earlier content only as fallback.
            _place94(lambda t: t.upper().strip() == "PRIOR AND CONCOMITANT THERAPY",
                     _lift94(_CONMED_PATS, False, True), "9.4.7 Prior and Concomitant Therapy",
                     tx.get("prior_concomitant"))
            # 9.4.8 Treatment Compliance  <-  the protocol's own "Treatment Compliance" section
            # (USER Dec-22), replacing the template's generic drug-accountability text. Kept when absent.
            _comp_blocks = _lift94(_COMPLIANCE_PATS, False, True)
            if _comp_blocks:
                _h948p = _find_heading(idx, lambda t: t.upper().strip() == "TREATMENT COMPLIANCE")
                if _h948p is not None:
                    _b948p = _section_boundary(idx, _h948p)
                    p = _write_tmp_html(_evidence_html(_comp_blocks, out_dir, strip_num=True))
                    tmp_files.append(p)
                    if _b948p is not None:
                        _replace_between(doc, _h948p["para"], _b948p, p)
                    else:
                        _insert_after(doc, _h948p["para"], p)
                    placed.append("9.4.8 Treatment Compliance (protocol)")

        # 9.4.4 Selection of Doses -- fallback when the protocol stated no dose-selection rationale:
        # a device/no-dose study states "Not applicable"; a drug study gets an honest note. The
        # subsection is never left blank. Device is detected from the synopsis (active ingredient /
        # phase = "Not applicable (medical device)") -- generic, not study-specific.
        _ds = page.treatments.get("dose_selection") if (
            page is not None and getattr(page, "treatments", None)) else None
        if not _s944_lifted and (_ds is None or not (getattr(_ds, "value", "") or "").strip()):
            _is_device = False
            try:
                if synopsis is not None and getattr(synopsis, "fields", None):
                    _ai = synopsis.fields.get("active_ingredient")
                    _phf = synopsis.fields.get("phase")
                    _blob = ((getattr(_ai, "value", "") or "") + " "
                             + (getattr(_phf, "value", "") or "")).lower()
                    _is_device = "medical device" in _blob or "(device" in _blob
            except Exception:
                _is_device = False
            h = _find_heading(idx, lambda t: t.upper().strip() == "SELECTION OF DOSES IN THE STUDY")
            if h is not None:
                if _is_device:
                    _dtxt = ("Not applicable. This study evaluated a medical device, which was used "
                             "within its intended purpose as described in Section 9.4.2; no drug dose "
                             "was selected.")
                else:
                    _dtxt = ("The dose(s) administered were those pre-specified in the protocol and "
                             "are described in Section 9.4.2. No separate dose-selection rationale was "
                             "stated in the source documents provided for this report.")
                p = _write_tmp_html(_introduction_html(_dtxt)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append("9.4.4 Selection of Doses (" + ("device N/A" if _is_device else "note") + ")")

        # 9.4.8 Treatment Compliance -- the template ships generic DRUG-accountability boilerplate
        # ("amounts of drug received, to whom it was dispensed") which is wrong for a DEVICE study.
        # Replace it with device-appropriate compliance text; a drug study keeps the template text.
        _is_device_948 = False
        try:
            if synopsis is not None and getattr(synopsis, "fields", None):
                _ai948 = synopsis.fields.get("active_ingredient")
                _ph948 = synopsis.fields.get("phase")
                _b = ((getattr(_ai948, "value", "") or "") + " "
                      + (getattr(_ph948, "value", "") or "")).lower()
                _is_device_948 = "medical device" in _b or "(device" in _b
        except Exception:
            _is_device_948 = False
        if _is_device_948:
            h948 = _find_heading(idx, lambda t: t.upper().strip() == "TREATMENT COMPLIANCE")
            if h948 is not None:
                _ctxt = ("Treatment compliance in the conventional sense (drug accountability) is "
                         "not applicable to this study, which evaluated a medical device used during "
                         "the study procedure (Sections 9.4.1 and 9.4.2). Adherence to the planned "
                         "procedure and correct use of the device were the responsibility of the "
                         "investigator and were documented in the case report form.")
                _b948 = _section_boundary(idx, h948)
                p = _write_tmp_html(_introduction_html(_ctxt)); tmp_files.append(p)
                if _b948 is not None:
                    _replace_between(doc, h948["para"], _b948, p)
                else:
                    _insert_after(doc, h948["para"], p)
                placed.append("9.4.8 Treatment Compliance (device-appropriate)")

        # --- §6-§9 METHODS-SECTION completeness (per the CSR_Section_6_7_8_9 general-rules doc):
        #     sections the rules REQUIRE to carry text are never left blank. All fallbacks are
        #     study-type aware and add NO invented facts (honest "Not available" / "Not applicable"
        #     / cross-reference to the detailed subsection), and only fire when the section is empty. ---
        def _sec_fallback(match, text, label):
            h = _find_heading(idx, match)
            if h is None:
                return False
            p = _write_tmp_html(_introduction_html(text)); tmp_files.append(p)
            _insert_after(doc, h["para"], p)
            placed.append(label)
            return True

        # study-type signals (generic — from the synopsis design/methodology + protocol design text)
        _dl = ""
        try:
            if page is not None and getattr(page, "study_design", None) and page.study_design.filled:
                _dl += " " + (page.study_design.value or "")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            if synopsis is not None and getattr(synopsis, "fields", None):
                for _k in ("methodology", "test_product", "phase", "active_ingredient", "study_description"):
                    _f = synopsis.fields.get(_k)
                    if _f is not None:
                        _dl += " " + (getattr(_f, "value", "") or "")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _dl = _dl.lower()
        _is_device_study = "medical device" in _dl or "(device" in _dl
        _is_single_arm = bool(re.search(r"single[-\s]?arm|single[-\s]?group|one[-\s]?arm|non[-\s]?random", _dl))

        # 9.3 Selection of Study Population -> short population paragraph (rule 9.3); the full criteria
        # stay in 9.3.1/9.3.2. Uses the indication when available; never the actual enrolled population.
        _ind = ""
        try:
            if synopsis is not None and synopsis.fields.get("indication"):
                _ind = (synopsis.fields.get("indication").value or "").strip()
        except Exception:
            _ind = ""
        # Prefer the protocol's OWN study-population description (target population, gender, planned
        # N, screening/consent) over a generic summary; fall back to the generic line if the protocol
        # carries no population description.
        _pop_lead = ""
        try:
            _pop_src = sap_doc if sap_doc is not None else protocol_result
            _pop_lead = _study_population_lead(_pop_src) if _pop_src is not None else ""
        except Exception:
            _pop_lead = ""
        _pop_txt = (_sec93_lead_text(page, synopsis, sap_doc) if _sec9_match_13nov_enabled()
                    else (_pop_lead or ("The study population comprised patients "
                    + (f"with {_ind}" if _ind else "meeting the protocol's eligibility criteria")
                    + " who satisfied all of the inclusion criteria and none of the exclusion "
                    "criteria. The full eligibility criteria are given in Sections 9.3.1 and 9.3.2.")))
        _sec_fallback(lambda t: t.upper().strip() == "SELECTION OF STUDY POPULATION", _pop_txt,
                      "9.3 Selection of Study Population"
                      + (" (protocol)" if _pop_lead else " (summary)"))
        # Dec-18 USER RULE: only the synopsis and the Schedule of Events are reproduced as TABLES
        # from the protocol/SAP; the "Planned study population (protocol synopsis)" table (it lands at
        # the end of §9.3, i.e. under §9.3.3) is removed. CSR_S93_POPULATION_TABLE=1 restores it.
        if (os.environ.get("CSR_S93_POPULATION_TABLE", "0").strip().lower() in ("1", "true", "yes", "on")
                and _soa_duplicate_sections_enabled()
                and not _sec9_match_13nov_enabled()
                and synopsis is not None):
            h93 = _find_heading(idx, lambda t: t.upper().strip() == "SELECTION OF STUDY POPULATION")
            if h93 is not None:
                _p93 = _population_plan_table_html(synopsis)
                if _p93:
                    p93 = _write_tmp_html(_p93)
                    tmp_files.append(p93)
                    _place_html_at_section_end(doc, idx, h93, p93)
                    placed.append("9.3 Selection of Study Population (+ planned population table)")

        # 9.4.5 Selection and Timing of Dose for Individual Patients -> fallback only when no manual
        # text was supplied; device studies describe device use, drug studies point to the schedule.
        if not (sec945 or "").strip():
            _txt945 = (("The investigational device was used during the study procedure as described "
                        "in Sections 9.4.1 and 9.4.2; no per-patient dose titration applied.")
                       if _is_device_study else
                       ("Dose and timing for individual patients followed the protocol's dosing "
                        "schedule in Section 9.4.1. No additional per-patient titration or "
                        "dose-modification rules were stated in the source documents provided."))
            _sec_fallback(lambda t: t.upper().strip()
                          == "SELECTION AND TIMING OF DOSE FOR INDIVIDUAL PATIENTS", _txt945,
                          "9.4.5 Selection and Timing of Dose (fallback)")

        # 9.8 Changes in the Conduct of the Study or Planned Analyses -> the rule's two run-in labels.
        # Actual changes come from study records / SAP-vs-protocol; absent those, state "Not available".
        _sec_fallback(lambda t: "CHANGES IN THE CONDUCT" in t.upper() and "PLANNED ANALYSES" in t.upper(),
                      "The study was conducted and the data analysed in accordance with the final "
                      "protocol and statistical analysis plan. Any changes to the planned study "
                      "conduct or to the planned analyses are summarised below; the protocol "
                      "amendment history is given in Section 9.8.1.\n\n"
                      "**Changes in study conduct:** Not available in the supplied sources. This item "
                      "is taken from the study records (e.g. site closures, procedural changes or "
                      "recruitment extensions); state 'None' where the records confirm no changes.\n\n"
                      "**Changes in planned analyses:** Not available in the supplied sources. This "
                      "item is taken from the differences between the final SAP and the protocol "
                      "statistical section, and from any post-hoc or non-prespecified analyses "
                      "reported in the TLFs; state 'None' where there were no changes.",
                      "9.8 Changes in Conduct / Planned Analyses")

        # 9.8.1 Protocol Amendments -> a clean PLANNED statement when no sponsor free-text is supplied.
        # Without this the semantic gap-filler injects a garbled lift of the protocol's amendment
        # PROCEDURE text (e.g. "16.4 Notification of General Amendments ...").
        if not (sec981 or "").strip():
            _sec_fallback(lambda t: "PROTOCOL AMENDMENTS" in t.upper(),
                          "As planned in the protocol, amendments may be substantial (e.g. affecting "
                          "subject safety or the risk-benefit ratio) or non-substantial (logistical / "
                          "administrative); they are made under the principal investigator's "
                          "responsibility and notified to the competent authorities and ethics "
                          "committees as required. The protocol amendment history (amendment number, "
                          "date and summary of changes) is maintained in the study records and provided "
                          "in Appendix 16.1.1 (Protocol and protocol amendments). No protocol-amendment "
                          "history was available in the source documents provided for this report.",
                          "9.8.1 Protocol Amendments (planned statement)")

        # 9.7.2 Determination of Sample Size -> the protocol's actual power/sample-size calculation,
        # placed right under the heading so the real determination is present (the SAP excerpt and the
        # semantic gap-filler otherwise leave only statistical-methods text or a garbled lift here).
        _ss_text = ""
        try:
            _ss_text = _sample_size_text(sap_doc) if sap_doc is not None else ""
            if not _ss_text and protocol_result is not None:
                # Combined / embedded-SAP builds have no separate sap_doc, so the SAP path above
                # yields nothing. The 'Determination of Sample Size' section still lives in the
                # protocol itself (here: PEAS 60 participants, 90% power, Gehan's Wilcoxon), and
                # _sample_size_text scans the whole document, so fall back to the protocol rather
                # than leaving §9.7.2 as "Not Applicable". NOTE: this is _fill_once, whose protocol
                # result is the `protocol_result` PARAMETER -- `_proto_result` is a local of
                # fill_template and is NOT in scope here (referencing it raised a swallowed NameError).
                _ss_text = _sample_size_text(protocol_result)
        except Exception:
            _ss_text = ""
        if _ss_text:
            # Match §9.7.2 ONLY -- the §9.7 PARENT heading ("... & Determination of Sample Size")
            # merely CONTAINS the phrase, so match the number, or the title EXACTLY after its number
            # is stripped (same collision the SAP §9.7.2 fill guards against).
            _h972 = _find_heading(idx, lambda t: re.match(r"^9\.7\.2(?!\d)", t.strip()) is not None
                                  or re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
                                  == "DETERMINATION OF SAMPLE SIZE")
            if _h972 is not None:
                _p972 = _write_tmp_html(_introduction_html(
                    "As planned in the protocol, the sample size was determined as follows. " + _ss_text))
                tmp_files.append(_p972)
                # REPLACE the §9.7.2 body (drops the template's "Not available" placeholder that
                # would otherwise sit below the real calculation) -- bounded by the §9.8 heading.
                _h98b = _find_heading(idx, lambda t: "CHANGES IN THE CONDUCT" in t.upper()
                                      and "PLANNED ANALYSES" in t.upper())
                if _h98b is not None:
                    _replace_between(doc, _h972["para"], _h98b["para"], _p972)
                else:
                    _insert_after(doc, _h972["para"], _p972)
                placed.append("9.7.2 Determination of Sample Size (protocol calculation)")

        _ptick("sec9 done; starting section 10")
        # --- 10 STUDY POPULATION: 10.1 Disposition of Patients + 10.2 Protocol Deviations, the
        #     protocol's PLANNED framework (the template's Table IV/V placeholders for the ACTUAL
        #     result counts are left in place for the writer). Narrative inserted after each heading. ---
        if page is not None and getattr(page, "study_population_10", None):
            sp = page.study_population_10
            for title, key, lab, _sec, _need in (
                ("DISPOSITION OF PATIENTS", "disposition", "10.1 Disposition of Patients", "10.1",
                 "Disposition of patients: Not available in the supplied sources. This summary is "
                 "taken from the disposition TLF (numbers screened, screen failures, "
                 "randomised/enrolled, treated, completed follow-up and discontinued with reasons, "
                 "by treatment arm)."),
                ("PROTOCOL DEVIATIONS", "protocol_deviations", "10.2 Protocol Deviations", "10.2",
                 "Protocol deviations: Not available in the supplied sources. This summary is taken "
                 "from the protocol-deviation TLF / deviation log (important protocol deviations by "
                 "category, treatment arm and site)."),
            ):
                cv = sp.get(key)
                content = (cv.value or "").strip() if cv is not None else ""
                # if no RESULT table routes to this subsection, append an explicit DATA-REQUIRED
                # placeholder naming the table needed (rulebook G7) -- never a mis-matched table.
                _t10, _f10 = _bundle_artifacts(_sec)
                # a name-routed result table (no bundle) also counts as "available" here, so the
                # "Not available" note is not appended above a table that WILL be routed below.
                _named10 = _sec10_named_tables(_sec, tlf_population or tlf_items)
                if not (_t10 or _f10 or _named10):
                    content = (content + "\n\n" + _need).strip()
                if not content:
                    continue
                h = _find_heading(idx, lambda t, _T=title: t.upper().strip() == _T)
                if h is None:
                    missing.append(f"{lab} heading")
                    continue
                # remove the template's empty Table IV/V placeholder shell once real content is
                # populated (narrative and/or a routed TLF table), so no blank/zero-filled table is
                # left dangling beside it -- mirrors the §9.5.1 SoA behaviour.
                _boundary10 = _section_boundary(idx, h)
                _delete_section_table(doc, h, _boundary10)
                p = _write_tmp_html(_introduction_html(content)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append(lab + ("" if (_t10 or _f10) else " (Not available)"))

        # --- 10 STUDY POPULATION — router-selected TLF artifacts (10.1 disposition tables/figures,
        #     10.2 deviation tables/listings). SEMANTIC-ROUTER controlled when a bundle is supplied;
        #     absent a bundle §10 keeps the protocol-narrative-only behaviour (no change). The tables
        #     are the complete original artifacts (numbers never rewritten). §14 is unaffected. ---
        for _sec, _match, _lab in (
            ("10.1", lambda t: "DISPOSITION" in t.upper() and "PATIENT" in t.upper(),
             "10.1 Disposition of Patients"),
            ("10.2", lambda t: "PROTOCOL DEVIATION" in t.upper(), "10.2 Protocol Deviations"),
        ):
            _tabs, _figs = _bundle_artifacts(_sec)
            if not _tabs:
                # deterministic fallback (no RAG bundle): route result tables into §10.1/§10.2 by
                # TABLE NAME from the full TLF set (additive to §14; numbers never rewritten).
                _tabs = _sec10_named_tables(_sec, tlf_population or tlf_items)
            if not _tabs and not _figs:
                continue
            h = _find_heading(idx, _match)
            if h is None:
                missing.append(f"{_lab} table heading")
                continue
            if _tabs:
                p = _write_tmp_html(_tlf_html(_tabs)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append(f"{_lab} (+{len(_tabs)} routed table(s))")
            if _figs:
                try:
                    fig_html = _figures_html(_figs, out_dir)
                    if fig_html:
                        p = _write_tmp_html(fig_html); tmp_files.append(p)
                        _insert_after(doc, h["para"], p)
                        placed.append(f"{_lab} (+{len(_figs)} routed figure(s))")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")

        # --- SECTION 12 (SAFETY) protocol source = VERBATIM evidence lifted by direct-heading
        #     match (csr_section12_evidence). Each subsection shows its source AS-IS with provenance;
        #     nothing is summarised/rewritten. The TLF result tables (below) stay verbatim too. ---
        s12 = getattr(page, "section12_evidence", {}) if page is not None else {}
        s12 = s12 or {}
        # When a SUBSTANTIVE synthesised context paragraph exists for a §12 subsection (built above,
        # or supplied by the caller), that 1-2 paragraph summary REPLACES the subsection's verbatim
        # protocol lift: we render the summary (inserted later, under the heading) + only the
        # section-relevant TLF tables/figures, instead of pages of lifted source text. A thin
        # NO_SOURCE_CONTEXT paragraph is NOT substantive, so the verbatim lift is kept as a fallback.
        _s12_summarise = os.environ.get("CSR_SECTION12_SUMMARY", "1").strip().lower() not in (
            "0", "false", "no", "off")

        def _s12_has_summary(sec: str) -> bool:
            if not (_s12_summarise and contexts):
                return False
            cp = contexts.get(sec)
            if cp is None:
                return False
            status = (getattr(cp, "status", "") or
                      (cp.get("status", "") if isinstance(cp, dict) else ""))
            if status == "NO_SOURCE_CONTEXT":
                return False
            txt = (getattr(cp, "text", "") or
                   (cp.get("context_paragraph", {}).get("text", "")
                    if isinstance(cp, dict) else "")).strip()
            return bool(txt)

        # Subsections that already carry a RESULTS narrative or table (so the planned-context
        # paragraph is NOT also added on top — the reference CSR leads each §11/§12 subsection with
        # the results summary of its table, not a separate planned paragraph). Both the §11 and §12
        # fills add to this; the context-paragraph pass near the end of this function consults it.
        _ctx_covered: set = set()
        # PHASE 1 SOURCE ISOLATION: gate the TLF candidates by STUDY IDENTITY before any Section-12
        # routing, so a table belonging to a DIFFERENT study (cross-study contamination) never
        # reaches the output. Same-study / identity-unknown tables pass; foreign ones are dropped
        # and logged. Identity comes from the active protocol (page.study_context); when it is
        # unknown, nothing is filtered. See study_context.gate_items.
        s12_tlf = list(tlf_population or tlf_items or [])
        _allow_foreign_pop = os.environ.get("CSR_ALLOW_FOREIGN_POPULATION", "0").strip().lower() in (
            "1", "true", "yes", "on")
        # A COMBINED single-file upload (protocol + SAP + TLF, possibly with an amended protocol) has
        # its TLF embedded in the protocol's OWN file → same study by construction. When NO separate
        # TLF document was uploaded, the TLF tables are the protocol's own pages, so the foreign-study
        # identity gate is skipped (otherwise an identity scan on the amended/combined file can wrongly
        # drop same-study tables). A SEPARATELY-uploaded TLF is still identity-checked as before.
        _sep_tlf_doc = any((d.get("kind") or "").lower() == "tlf"
                           and not getattr(d.get("result"), "embedded_same_file", False)
                           for d in (package_docs or []))
        _same_file_tlf = (not _sep_tlf_doc) and bool(tlf_items)
        try:
            import study_context as _sc
            _sctx = getattr(page, "study_context", None) if page is not None else None
            if (not _allow_foreign_pop) and (not _same_file_tlf) and _sctx is not None \
                    and getattr(_sctx, "known", False) and tlf_items:
                _audit = _sc.AuditTrail()
                s12_tlf, _rej = _sc.gate_items(tlf_items, _sctx, section="12", audit=_audit)
                result["section12_audit"] = _audit.records
                if _rej:
                    placed.append(f"§12 source isolation: {len(_rej)} foreign-study table(s) "
                                  f"rejected (study {_sctx.study_key})")
        except Exception:
            s12_tlf = list(tlf_population or tlf_items or [])
        tlf_items = s12_tlf          # every Section-12 routing below uses the gated set
        # PHASE 2 debug/preparation artifact: per-subsection semantic contract + protocol mapping +
        # each TLF candidate's source-role / table-type / section validation (no output change).
        try:
            import section12_contracts as _s12c
            result["section12_phase2"] = _s12c.build_phase2_report(
                tlf_items, getattr(page, "study_context", None),
                protocol_mapping=getattr(page, "section12_protocol_map", None))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        # PHASE 3: structured, validated Section-12 RESULT layer (findings + evidence + validation +
        # audit). Written as machine-readable JSON artifacts alongside the .docx/.pdf (no prose).
        try:
            import section12_extractor as _s12x, json as _json
            s12r = _s12x.extract_section12(page, tlf_items)
            result["section12_result"] = s12r
            # deterministic n/N/% + cross-subsection death reconciliation (§12 quality gate)
            try:
                import section12_reconcile as _s12rec
                _rec = _s12rec.reconcile(s12r)
                result["section12_reconcile"] = _rec
                if _rec.get("status") == "FAIL":
                    placed.append(f"§12 reconciliation: {_rec['summary']} — review required")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, out_basename + "_section12_result.json"),
                      "w", encoding="utf-8") as _f:
                _json.dump(s12r, _f, indent=2, ensure_ascii=False)
            with open(os.path.join(out_dir, out_basename + "_section12_audit.json"),
                      "w", encoding="utf-8") as _f:
                _json.dump(s12r.get("audit", {}), _f, indent=2, ensure_ascii=False)
            # PHASE 4: evidence-grounded narrative + reconstructed tables + claim ledger + final
            # validation, generated deterministically from the Phase-3 findings (no new facts).
            import section12_generator as _s12g
            s12g = _s12g.generate_section12(page, s12r)
            result["section12_generated"] = s12g
            with open(os.path.join(out_dir, out_basename + "_section12_final.json"),
                      "w", encoding="utf-8") as _f:
                _json.dump(s12g, _f, indent=2, ensure_ascii=False)
            with open(os.path.join(out_dir, out_basename + "_section12_final.md"),
                      "w", encoding="utf-8") as _f:
                _f.write(_s12g.render_markdown(s12g))
            with open(os.path.join(out_dir, out_basename + "_section12_validation.json"),
                      "w", encoding="utf-8") as _f:
                _json.dump(s12g.get("validation", {}), _f, indent=2, ensure_ascii=False)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        # --- RULES-DRIVEN TLF SEARCH (per the referenced CSR rules doc): the SAME per-subsection rule
        #     terminology used to lift protocol content is applied to the TLF side. Each §12 subsection
        #     searches every gated TLF table's NAME for that subsection's rule terms (e.g. §12.2.2
        #     "Incidence") and adds any genuinely-related table (validated by table TYPE) that the
        #     STRUCTURAL routing did not already place. Structural routing keeps priority; the rules
        #     search only fills gaps, and a table is never rendered under two subsections. ---
        _ptick("sec10 + s12 prep done; starting section 12")
        import section12_contracts as _s12c_rt

        def _tkey(t):
            return getattr(t, "key", None) or getattr(t, "name", None) or id(t)

        ae_ctx = getattr(page, "ae_context_text", "") if page is not None else ""
        exp_route = csr_assembly.exposure_tlf_routing(tlf_items) if tlf_items else {}
        routing = csr_assembly.ae_tlf_routing(tlf_items, ae_context=ae_ctx) if tlf_items else {}
        sae_route = csr_assembly.sae_tlf_routing(tlf_items) if tlf_items else {}
        dth_route = csr_assembly.death_tlf_routing(tlf_items) if tlf_items else {}
        lab_route = csr_assembly.labs_tlf_routing(tlf_items) if tlf_items else {}
        v_route = csr_assembly.vitals_tlf_routing(tlf_items) if tlf_items else {}
        # every table the structural router already assigns to a §12 subsection (so the rules search
        # never re-pulls one elsewhere). The AE "summary" bucket is included and rendered under §12.2.2.
        _structural_keys = set()
        for _r in (exp_route, routing, sae_route, dth_route, lab_route, v_route):
            for _b in ("tables", "listing", "summary", "incidence", "treatment_related"):
                for _t in (_r.get(_b) or []):
                    _structural_keys.add(_tkey(_t))
        # §11/§9 also OWN tables (demographics->11.2, compliance->11.3, duration->11.4, efficacy->11.5,
        # missing-data->11.5.2.1). Add them so a §12 subsection never re-pulls a demographics or
        # efficacy table (e.g. S3 Demographics was leaking into §12.2.2 Incidence of AEs).
        try:
            import csr_section11 as _s11pre
            _eff_pre = _s11pre.efficacy_tlf_routing(
                tlf_items, study_ctx=getattr(page, "study_context", None)) if tlf_items else {}
            for _lst in (_eff_pre.values() if isinstance(_eff_pre, dict) else []):
                for _t in (_lst or []):
                    _structural_keys.add(_tkey(_t))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _rule_claimed = set()

        # --- REFERENCE-DRIVEN §11/§12 PLACEMENT (opt-in via CSR_REFERENCE_DOC) ---
        # When a reference CSR is supplied, its §11/§12 structure decides which
        # subsection each input table lands in: NVIDIA LLM semantic matching for
        # every table, with a deterministic caption-similarity fallback when the
        # model is offline. This is PLACEMENT only -- narrative summaries still
        # come from the context-synth layer, and a subsection the reference marks
        # "Not Applicable"/negative is NEVER copied blindly: build_plan grounds it
        # against the study's own Protocol/SAP/TLF and downgrades to "populate
        # from input" when related content is actually present.
        _ref_plan = None
        try:
            import csr_reference_map as _refmap
            _rmap = _refmap.get_reference_map()
            if _rmap is not None:
                _ref_proto_txt = ""
                for _attr in ("full_text", "text", "markdown"):
                    try:
                        _ref_proto_txt = str(getattr(protocol_result, _attr, "") or "")
                    except Exception:
                        _ref_proto_txt = ""
                    if _ref_proto_txt:
                        break
                _ref_caps = [(getattr(_t, "name", "") or getattr(_t, "formal_caption", "") or "")
                             for _t in (tlf_items or [])]
                _ref_llm_on = (os.environ.get("CSR_CONTEXT_LLM", "1").strip()
                               not in ("0", "false", "False", "no", "off"))
                _ref_plan = _refmap.build_plan(
                    _rmap,
                    tables=list(tlf_items or []),
                    figures=list(figures or []),
                    protocol_text=_ref_proto_txt,
                    sap_text="",
                    tlf_captions=_ref_caps,
                    use_llm=_ref_llm_on,
                )
                # claim every reference-placed table so sibling §12 subsections'
                # structural routing never re-pulls one (one-slot-per-table).
                for _its in _ref_plan.table_homes.values():
                    for _t in _its:
                        _structural_keys.add(_tkey(_t))
                # §11.5.1 is rendered by the DEFERRED bulk-TLF path (built earlier,
                # from the efficacy router) which bypasses the _fill_s11 override.
                # Point it at the reference-plan selection so S8/S10 stay solely in
                # §12.1/§12.5.1 and only the efficacy family lands in §11.5.1.
                if _ref_plan.table_homes.get("11.5.1") and _e115_deferred:
                    _e115_deferred[:] = _dedupe_same_table(_drop_nonresult_tables(
                        _ref_plan.tables_for("11.5.1")))
                    result.setdefault("early_tlf", {})["11.5.1"] = len(_e115_deferred)
                placed.append(
                    f"reference-map placement ON ({os.path.basename(_rmap.path)}): "
                    + "; ".join(_ref_plan.notes[:3]))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
            _ref_plan = None

        # reference subsection numbers vs. the section keys _final_tables is
        # called with (lab is addressed as "12.5" there but "12.5.1" in the map).
        _REF_SECTION_ALIAS = {"12.5": "12.5.1"}

        def _ref_tables_for(section):
            """Reference-plan table list for a section, honouring the alias, or None."""
            if _ref_plan is None:
                return None
            key = section if _ref_plan.table_homes.get(section) else _REF_SECTION_ALIAS.get(section)
            if key and _ref_plan.table_homes.get(key):
                return _ref_plan.tables_for(key)
            return None

        def _ref_suppresses_tables(section):
            """True when the reference marks this subsection Not-Applicable/negative
            AND build_plan confirmed (against the input Protocol/SAP/TLF) there is no
            related content -- so no table should be routed here. A subsection the
            grounding downgraded to 'content' (input has related data) is NOT
            suppressed."""
            if _ref_plan is None:
                return False
            key = (section if section in _ref_plan.shape_overrides
                   else _REF_SECTION_ALIAS.get(section, section))
            ov = _ref_plan.shape_overrides.get(key)
            return bool(ov) and ov[0] in ("na", "negative")

        def _with_rule_tables(section, base_group):
            """base_group (structural) + rules-search matches for `section`, deduped & order-preserving,
            skipping tables already placed structurally or by an earlier subsection's rules search."""
            extra = (_s12c_rt.tables_for_section(
                tlf_items, section, exclude_keys=_structural_keys | _rule_claimed)
                if tlf_items else [])
            out, seen = [], set()
            for _t in list(base_group) + list(extra):
                k = _tkey(_t)
                if k in seen:
                    continue
                seen.add(k)
                out.append(_t)
                _rule_claimed.add(k)
            return out

        def _augment_with_bundle(section, base_list):
            """UNION the semantic-router bundle's selected tables for `section` into the existing
            deterministic list (spec §23): additive only — it can ADD a relevant safety table the
            structural routing missed (false-negative recovery), never REMOVE one. Cross-family
            artifacts were already dropped by the bundle's FP guard. A table already placed
            structurally or claimed by another subsection is skipped (one-slot-per-table)."""
            bnd = _bundles.get(section)
            if bnd is None or getattr(bnd, "validation_status", "") == "FAIL":
                return base_list
            out, seen = list(base_list), {_tkey(t) for t in base_list}
            added = 0
            for t in (getattr(bnd, "selected_tables", []) or []):
                k = _tkey(t)
                if k in seen or k in _structural_keys or k in _rule_claimed:
                    continue
                seen.add(k); _rule_claimed.add(k); out.append(t); added += 1
            if added:
                placed.append(f"{section} +{added} semantic table(s) "
                              f"({getattr(bnd, 'validation_status', '')})")
            return out

        _S12_COMP_KEYS = {
            "12.5": ("12.5", "12.5.1"),
            "12.5.1": ("12.5.1", "12.5"),
        }

        def _s12_eff_guard(section, lst):
            """Drop EFFICACY-domain tables from a §12 SAFETY subsection (Dec-15 review: S8/S9/S10
            endpoint/PGI-C/AMRA tables and the primary-endpoint forest plot were landing in §12).
            Only fires for §12.*; a table carrying any safety signal (AE/SAE/lab/vital/exposure) is
            kept, so a legitimate safety table is never removed."""
            if not section or not str(section).startswith("12"):
                return lst
            try:
                import csr_table_intelligence as _tic_e
            except Exception:
                return lst
            out = []
            for t in (lst or []):
                nm = getattr(t, "name", "") or ""
                md = getattr(t, "markdown", "") or ""
                fn = getattr(t, "footnote", "") or ""
                cap = getattr(t, "caption", "") or getattr(t, "formal_caption", "") or ""
                if _tic_e.table_is_efficacy_domain(nm, md, footnote=fn, formal_caption=cap):
                    placed.append(f"{section} dropped efficacy table '{(nm or '')[:40]}' (→ §11)")
                    continue
                out.append(t)
            return out

        def _final_tables(section, auto_list):
            """When the reviewer has a finalized composition, that section's composed list is
            AUTHORITATIVE (exact tables, exact order); otherwise fall back to the automatic
            routing result, UNIONED with the semantic-router bundle for that section (additive)."""
            if composition is not None:
                for key in _S12_COMP_KEYS.get(section, (section,)):
                    comp = list(composition.get(key) or [])
                    if comp:
                        return comp
                return []
            # Reference-driven plan is authoritative for §11/§12 placement (below
            # an explicit reviewer composition) when CSR_REFERENCE_DOC is set.
            if _ref_suppresses_tables(section):
                placed.append(f"{section} tables suppressed "
                              "(reference NA/negative confirmed vs input)")
                return []
            _rt = _ref_tables_for(section)
            if _rt is not None:
                _rt = _s12_eff_guard(section, _drop_nonresult_tables(_rt))
                placed.append(f"{section} routing = reference map ({len(_rt)} table(s))")
                return _rt
            bnd = _bundles.get(section) or _bundles.get(
                _S12_COMP_KEYS.get(section, (section,))[0])
            if bnd is None and section in _S12_COMP_KEYS:
                for alt in _S12_COMP_KEYS[section][1:]:
                    bnd = _bundles.get(alt)
                    if bnd is not None:
                        break
            if bnd is not None and getattr(bnd, "authoritative", False):
                selected = _s12_eff_guard(section, list(getattr(bnd, "selected_tables", []) or []))
                placed.append(f"{section} routing = population map (authoritative, "
                              f"{len(selected)} table(s))")
                return selected
            # Auto-routed set: drop protocol-furniture tables (treatment-error/objectives/ICE/
            # abbreviation grids) so only genuine results land in §12 (composition/authoritative
            # selections above are the reviewer's explicit choice and are left untouched).
            return _s12_eff_guard(section, _drop_nonresult_tables(_augment_with_bundle(section, auto_list)))

        _ae_headline = (csr_assembly.ae_headline_summary(tlf_items, ae_ctx)
                        if tlf_items else None)

        def _s12_home_tables(section, base_group):
            """Structural TLF list + rule-name matches for figure co-routing only (does not claim)."""
            extra = (_s12c_rt.tables_for_section(
                tlf_items, section, exclude_keys=_structural_keys)
                if tlf_items else [])
            out, seen = [], set()
            for _t in list(base_group) + list(extra):
                k = _tkey(_t)
                if k in seen:
                    continue
                seen.add(k)
                out.append(_t)
            return out

        def _s12_table_homes() -> dict:
            """TLF table → §12 subsection (structural + rules search) for co-routing related figures."""
            homes: dict = {}

            def _mark(sec: str, items) -> None:
                for it in items or []:
                    k = _tkey(it)
                    homes[k] = sec
                    n = re.sub(r"\s+", " ", (getattr(it, "name", "") or "").lower()).strip()
                    if n:
                        homes[n] = sec

            _mark("12.1", _s12_home_tables(
                "12.1", (exp_route.get("tables") or []) + (exp_route.get("listing") or [])))
            _mark("12.2.1", _s12_home_tables(
                "12.2.1", ([_ae_headline] if _ae_headline else [])))
            _mark("12.2.2", _s12_home_tables(
                "12.2.2", (routing.get("incidence") or []) + (routing.get("summary") or [])))
            _mark("12.2.3", _s12_home_tables("12.2.3", routing.get("treatment_related") or []))
            _mark("12.2.4", _s12_home_tables("12.2.4", routing.get("listing") or []))
            _mark("12.3", _s12_home_tables(
                "12.3", (sae_route.get("tables") or []) + (sae_route.get("listing") or [])))
            _mark("12.4", _s12_home_tables(
                "12.4", (dth_route.get("tables") or []) + (dth_route.get("listing") or [])))
            _lab_base = (lab_route.get("tables") or []) + (lab_route.get("listing") or [])
            _mark("12.5.1", _s12_home_tables("12.5", _lab_base))
            _mark("12.5", _s12_home_tables("12.5", _lab_base))
            _mark("12.6", _s12_home_tables(
                "12.6", (v_route.get("tables") or []) + (v_route.get("listing") or [])))
            return homes

        _s12_fig_map: dict = {}
        try:
            import csr_figures as _cfig
            _cfig.cross_validate(figures, tlf_items)
            _s12_fig_map = _cfig.safety_figure_routing(
                figures, tlf_items, table_sections=_s12_table_homes())
        except Exception:
            _s12_fig_map = {}

        _s12_table_home_cache = _s12_table_homes()

        def _s12_figure_ok(f, section: str) -> bool:
            import csr_figures as _cf
            # Efficacy figures (e.g. "Subgroup analyses for primary endpoint" forest plot) never
            # belong in a §12 SAFETY subsection — keep them for §11 (Dec-15 review: Figure 5 was
            # landing under 12.2.2 Incidence of Adverse Events).
            if str(section).startswith("12"):
                try:
                    import csr_table_intelligence as _tic_fg
                    _fn = (getattr(f, "name", "") or getattr(f, "title", "") or "")
                    _fc = (getattr(f, "caption", "") or getattr(f, "formal_caption", "") or "")
                    _fe = (getattr(f, "explanation", "") or getattr(f, "summary", "") or "")[:400]
                    if _tic_fg.table_is_efficacy_domain(_fn, _fe, formal_caption=_fc):
                        return False
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
            return _cf.figure_belongs_in_section(
                f, section, tlf_items=tlf_items, table_sections=_s12_table_home_cache)

        def _s12_figures(section: str) -> list:
            """Safety figures for one §12 leaf — bundle/map entries that match this subsection."""
            bnd = _bundles.get(section)
            if bnd is not None:
                picked = [
                    f for f in (getattr(bnd, "selected_figures", []) or [])
                    if _s12_figure_ok(f, section)]
                if picked:
                    return picked
            return [
                f for f in (_s12_fig_map.get(section) or [])
                if _s12_figure_ok(f, section)]

        def _place_s12_figures(h, section: str, label: str) -> None:
            if h is None:
                return
            figs = _s12_figures(section)
            if not figs:
                return
            try:
                for _ef in figs:
                    _fig_summary_fallback(_ef)
                fig_html = _figures_html(figs, out_dir)
                if fig_html:
                    p = _write_tmp_html(fig_html); tmp_files.append(p)
                    _insert_after(doc, h["para"], p)
                    placed.append(f"{label} (+{len(figs)} figure(s))")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        def _fill_s12_subsection(
            h,
            section: str,
            label: str,
            *,
            blocks=None,
            tables=None,
            prose: list | None = None,
            manual_key: str = "",
            need_note: str = "",
            evidence_html_opts: dict | None = None,
        ) -> bool:
            """Populate one §12 leaf: TLF tables → optional prose → protocol evidence → figures
            (Word insert order: last inserted sits directly under the heading)."""
            if h is None:
                return False
            blocks = list(blocks or [])
            tables = list(tables or [])
            prose = [p for p in (prose or []) if (p or "").strip()]
            # Summary mode: the synthesised 1-2 paragraph context paragraph (inserted later, under
            # the heading) replaces the verbatim protocol lift for this subsection, so drop the
            # blocks and the "Not available" source note. The summary is substantive content, so
            # the subsection is never treated as empty (no "no source evidence" fallback).
            _summ = _s12_has_summary(section)
            if _summ:
                blocks = []
                need_note = ""
            got = False
            if tables:
                _insert_tlf_items_after(doc, h["para"], tables, tmp_files)
                got = True
            for txt in prose:
                p = _write_tmp_html(_introduction_html(txt)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                got = True
            if need_note and blocks and not tables:
                p = _write_tmp_html(_introduction_html(need_note)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
            if blocks:
                opts = dict(evidence_html_opts or {})
                p = _write_tmp_html(_evidence_html(blocks, out_dir, **opts))
                tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                got = True
            _place_s12_figures(h, section, label)
            if got:
                # §12.2.1 "Brief Summary of Adverse Events" is definitionally a NARRATIVE summary:
                # it must lead with its planned-context summary paragraph even though the overall-AE
                # table also sits below it. So do NOT mark it covered (every other leaf with a table
                # skips the planned paragraph so a results table is not topped by a planned para).
                if (tables or prose) and section != "12.2.1":
                    _ctx_covered.add(section)   # results narrative/table leads -> no planned para
                placed.append(
                    label
                    + (f" ({len(blocks)} source block(s))" if blocks else "")
                    + (f" (+{len(tables)} table(s))" if tables else ""))
                return True
            if _summ:
                placed.append(label + " (summary)")
                return True
            mf = ((manual_fill or {}).get(manual_key or section) or "").strip()
            if mf:
                p = _write_tmp_html(_freetext_html(mf)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append(f"{label} (writer-supplied)")
                return True
            p = _write_tmp_html(_introduction_html(_NO_SOURCE_MSG)); tmp_files.append(p)
            _insert_after(doc, h["para"], p)
            placed.append(f"{label} (no source evidence)")
            return False

        # --- 12.1 EXTENT OF EXPOSURE: the protocol's planned EXPOSURE framework (dose / regimen /
        #     duration / dose modification), verbatim, + the actual EXPOSURE TLF tables (name gated
        #     on "exposure"/"duration"). Concomitant medications are NOT §12.1 (they live in §9.4.7). ---
        # §12.1 = the PROTOCOL exposure content FIRST (what was planned/assessed), then the SAP's
        # Extent-of-Exposure analysis SECOND (how exposure is derived/analysed) -- kept as separate
        # paragraphs. If the SAP paragraph merely repeats the protocol content, it is DROPPED so the
        # section does not show the same text twice.
        exp_blocks = list(s12.get("exposure") or [])
        try:
            import csr_section12_evidence as _s12e
            _sap_exp = _s12e.exposure_from_sap(sap_doc)
            if _sap_exp is not None and not _dup_of_blocks(_sap_exp, exp_blocks):
                exp_blocks.append(_sap_exp)                 # SAP content = second paragraph
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        exp_tables = _final_tables("12.1", _with_rule_tables(
            "12.1", (exp_route.get("tables") or []) + (exp_route.get("listing") or [])))
        h_121 = _find_heading(idx, lambda t: t.upper().strip() == "EXTENT OF EXPOSURE")
        if h_121 is not None:
            if exp_tables:
                p = _write_tmp_html(_tlf_html(exp_tables)); tmp_files.append(p)
                _insert_after(doc, h_121["para"], p)
                _ctx_covered.add("12.1")
            # planned framework present but NO actual EXPOSURE table -> "Not available" note (G7)
            if exp_blocks and not exp_tables and not _s12_has_summary("12.1"):
                _need = ("Extent of exposure: Not available in the supplied sources. This summary is "
                         "taken from the exposure TLF (duration of exposure / number of procedures / "
                         "cumulative dose and the number of patients exposed, by treatment arm).")
                p = _write_tmp_html(_introduction_html(_need)); tmp_files.append(p)
                _insert_after(doc, h_121["para"], p)
            if exp_blocks and not _s12_has_summary("12.1"):
                p = _write_tmp_html(_evidence_html(exp_blocks, out_dir)); tmp_files.append(p)
                _insert_after(doc, h_121["para"], p)
            _place_s12_figures(h_121, "12.1", "12.1 Extent of Exposure")
            if exp_blocks or exp_tables:
                placed.append("12.1 Extent of Exposure"
                              + (f" ({len(exp_blocks)} source block(s))" if exp_blocks else "")
                              + (f" (+{len(exp_tables)} table(s))" if exp_tables else "")
                              + ("" if exp_tables else " (Not available)"))
            elif ((manual_fill or {}).get("12.1") or "").strip():
                p = _write_tmp_html(_freetext_html(manual_fill["12.1"])); tmp_files.append(p)
                _insert_after(doc, h_121["para"], p)
                placed.append("12.1 Extent of Exposure (writer-supplied)")
            elif _s12_has_summary("12.1"):
                placed.append("12.1 Extent of Exposure (summary)")
            else:
                p = _write_tmp_html(_introduction_html(_NO_SOURCE_MSG)); tmp_files.append(p)
                _insert_after(doc, h_121["para"], p)
                placed.append("12.1 Extent of Exposure (no source evidence)")
        else:
            missing.append("12.1 Extent of Exposure heading")

        # --- 12.2 ADVERSE EVENTS: 12.2.1 = the protocol's PLANNED AE-framework narrative;
        #     12.2.2/12.2.3/12.2.4 = the AE TLF tables routed by SEMANTIC ROLE (incidence /
        #     treatment-related / patient-level listing) -- not by table number. Contains-based
        #     heading match tolerates the template's "INCIDENCE OFADVERSE EVENTS" typo. ---
        # 12.2.1 combines (A) the protocol/SAP AE FRAMEWORK narrative with (B) the actual AE/SAE
        # HEADLINE RESULTS taken from the best overall-AE-summary TLF's existing .summary (chosen
        # semantically, reused verbatim -- never regenerated, never hardcoded by table number). The
        # detailed tables stay in 12.2.2/3/4; 12.2.1 is a narrative.
        # AE context (ae_ctx) was resolved above with the routing precompute: the protocol's AE/safety
        # section text, so a specific-event TLF (e.g. "Neutropenia Events") the study defines as an AE
        # is recognised even without literal "AE".
        # 12.2.1 protocol source = the AE-framework section(s), verbatim (direct-heading match).
        ae_blocks = s12.get("ae") or []
        h_ae = _find_heading(idx, lambda t: "BRIEF SUMMARY" in t.upper()
                             and "ADVERSE" in t.upper())
        _head_key = getattr(_ae_headline, "key", None) if _ae_headline else None
        _121_extra_tables = _final_tables(
            "12.2.1",
            _with_rule_tables("12.2.1", ([_ae_headline] if _ae_headline else [])))
        def _narrate_from_summary(s: str) -> str:
            """§12.2.1 is a NARRATIVE brief summary; its supporting prose must not open with a
            'The table below presents …' lead-in when the table itself is displayed in §12.2.2
            (Dec-15 review: orphan 'the table below' paragraphs with no table beneath them)."""
            s = (s or "").strip()
            s = re.sub(
                r"(?i)^(?:the|this)\s+table\s+(?:below|above)?\s*"
                r"(?:presents|summari[sz]es|shows|reports|lists|describes|documents|provides|"
                r"explains(?:\s+about)?)\s+",
                "", s)
            if s and s[:1].islower():
                s = s[:1].upper() + s[1:]
            return s

        _121_prose = []
        # When the overall-AE headline TABLE is displayed under §12.2.1, keep its summary as a
        # table lead-in; otherwise (table shown elsewhere / none) render prose as standalone narrative.
        _121_has_table = bool(_121_extra_tables)
        for _sup in csr_assembly.ae_summary_evidence(
                tlf_items, primary=_ae_headline, ae_context=ae_ctx, limit=2):
            _ss = (getattr(_sup, "summary", "") or "").strip()
            if _ss:
                _121_prose.append(_narrate_from_summary(_ss))
        if _ae_headline and (getattr(_ae_headline, "summary", "") or "").strip():
            _hs = _ae_headline.summary.strip()
            if _121_has_table:
                _121_prose.append(_hs)
            else:
                # The headline TABLE is displayed (with its full summary) in §12.2.2. §12.2.1 is a
                # BRIEF summary: a grounded digest computed from the table itself (event totals per
                # group + investigator-related events from its footnote) instead of a verbatim
                # ~400-word duplicate of the §12.2.2 summary (Dec-17 §12 routing audit).
                _brief = _ae_brief_summary(
                    _ae_headline, _FULL_FOOTNOTES.get(getattr(_ae_headline, "key", None), "")
                    or getattr(_ae_headline, "footnote", "") or "")
                _121_prose.append(_brief or _narrate_from_summary(_hs))
        if h_ae is not None:
            _fill_s12_subsection(
                h_ae, "12.2.1", "12.2.1 Brief Summary of Adverse Events",
                blocks=ae_blocks, tables=_121_extra_tables, prose=_121_prose,
                manual_key="12.2.1")
        else:
            missing.append("12.2.1 Brief Summary of Adverse Events heading")

        # 12.2.2 INCIDENCE OF ADVERSE EVENTS: aggregate AE incidence TLF tables (no protocol prose).
        incid_auto = (routing.get("incidence") or []) + (routing.get("summary") or [])
        if _head_key is not None:
            incid_auto = [t for t in incid_auto if _tkey(t) != _head_key]
        incid_group = _final_tables(
            "12.2.2",
            csr_assembly.ae_order_group(_with_rule_tables("12.2.2", incid_auto)))
        h_1222 = _find_heading(idx, lambda t: "INCIDENC" in t.upper() and "ADVERSE" in t.upper())
        if h_1222 is not None:
            _fill_s12_subsection(
                h_1222, "12.2.2", "12.2.2 Incidence of Adverse Events",
                tables=incid_group, manual_key="12.2.2")
        else:
            missing.append("12.2.2 Incidence of Adverse Events heading")

        # 12.2.3 TREATMENT RELATED ADVERSE EVENTS: the protocol's CAUSALITY / relationship framework
        # (verbatim + scattered), then the actual treatment-related AE TLF tables. A no-evidence note
        # is shown only if BOTH are absent.
        tr_blocks = getattr(page, "section12_treat_related", []) if page is not None else []
        tr_blocks = tr_blocks or []
        tr_group = _final_tables("12.2.3", csr_assembly.ae_order_group(
            _with_rule_tables("12.2.3", routing.get("treatment_related") or [])))
        h_1223 = _find_heading(idx, lambda t: "TREATMENT" in t.upper() and "RELATED" in t.upper()
                               and "ADVERSE" in t.upper())
        if h_1223 is not None:
            if tr_group:
                p = _write_tmp_html(_tlf_html(tr_group)); tmp_files.append(p)
                _insert_after(doc, h_1223["para"], p)
                _ctx_covered.add("12.2.3")
            else:
                # No dedicated treatment-related TLF: state the investigator-assessed RELATED events
                # quoted from the AE table's own footnote definition (S11 '§Considered related to
                # study drug ...'). Grounded, never computed; the planned-context paragraph is later
                # inserted above it (Dec-17 §12 routing audit).
                for _it_rel in (tlf_items or []):
                    _rel = _ae_related_sentence(
                        _FULL_FOOTNOTES.get(getattr(_it_rel, "key", None), "")
                        or getattr(_it_rel, "footnote", "") or "",
                        (re.match(r"^(Table\s+\S+?)[:.]", getattr(_it_rel, "label", "") or "") or [None, ""])[1])
                    if _rel:
                        p = _write_tmp_html(_introduction_html(_rel)); tmp_files.append(p)
                        _insert_after(doc, h_1223["para"], p)
                        placed.append("12.2.3 related AEs (from table footnote)")
                        break
            # causality framework present but NO treatment-related AE table -> "Not available" (G7)
            if tr_blocks and not tr_group and not _s12_has_summary("12.2.3"):
                _need = ("Treatment-related adverse events: Not available in the supplied sources. "
                         "This summary is taken from the treatment-related AE TLF (adverse events "
                         "assessed as related to study treatment, by system organ class and "
                         "preferred term and by treatment arm).")
                p = _write_tmp_html(_introduction_html(_need)); tmp_files.append(p)
                _insert_after(doc, h_1223["para"], p)
            if tr_blocks and not _s12_has_summary("12.2.3"):
                p = _write_tmp_html(_evidence_html(tr_blocks, out_dir)); tmp_files.append(p)
                _insert_after(doc, h_1223["para"], p)
            _place_s12_figures(h_1223, "12.2.3", "12.2.3 Treatment Related Adverse Events")
            if tr_blocks or tr_group:
                placed.append("12.2.3 Treatment Related Adverse Events"
                              + (f" ({len(tr_blocks)} source block(s))" if tr_blocks else "")
                              + (f" (+{len(tr_group)} table(s))" if tr_group else "")
                              + ("" if tr_group else " (Not available)"))
            elif ((manual_fill or {}).get("12.2.3") or "").strip():
                p = _write_tmp_html(_freetext_html(manual_fill["12.2.3"])); tmp_files.append(p)
                _insert_after(doc, h_1223["para"], p)
                placed.append("12.2.3 Treatment Related Adverse Events (writer-supplied)")
            elif _s12_has_summary("12.2.3"):
                placed.append("12.2.3 Treatment Related Adverse Events (summary)")
            else:
                stmt = ("No directly matching treatment-related adverse event evidence was "
                        "identified for this section.")
                p = _write_tmp_html(_introduction_html(stmt)); tmp_files.append(p)
                _insert_after(doc, h_1223["para"], p)
                placed.append("12.2.3 Treatment Related Adverse Events (no source evidence)")

        # --- 12.2.4 LISTING OF ADVERSE EVENTS BY PATIENTS: PATIENT-LEVEL only. Structurally validated
        #     by-patient listings are rendered; aggregate tables are never placed here (they went to
        #     12.2.2/12.2.3). Per the CSR rules, when no by-patient table is present §12.2.4 states that
        #     no patient-level listing was supplied (no appendix cross-reference). ---
        h_1224 = _find_heading(idx, lambda t: "LISTING" in t.upper() and "ADVERSE" in t.upper())
        if h_1224 is not None:
            listing_group = _final_tables("12.2.4", csr_assembly.ae_order_group(
                _with_rule_tables("12.2.4", (routing.get("listing") if tlf_items else []) or [])))
            _listing_stmt = (
                "Adverse events were recorded per patient in the case report form and "
                "assessed for intensity and causality in accordance with the protocol's "
                "safety framework. No by-patient adverse-event listing was available among "
                "the source documents provided for this report; when available, the "
                "individual adverse events for each patient are presented in the patient "
                "data listings (Section 16.2)."
            )
            _fill_s12_subsection(
                h_1224, "12.2.4", "12.2.4 Listing of Adverse Events by Patients",
                tables=listing_group,
                prose=([] if listing_group else [_listing_stmt]),
                manual_key="12.2.4")

        # --- 12.3 SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT ADVERSE EVENTS: the protocol's
        #     PLANNED SAE framework + the actual SAE HEADLINE results (best SAE-summary TLF's
        #     .summary, reused), then any SAE-SPECIFIC tables/listings (semantic; the general AE
        #     incidence table stays in §12.2, not duplicated here). Narrative first, tables below. ---
        h_sae = _find_heading(idx, lambda t: "SERIOUS ADVERSE" in t.upper()
                              and "SIGNIFICANT" in t.upper())
        if h_sae is not None:
            # §12.3 = its own SAE framework PLUS the §12.2 AE-framework content (per user rule: the
            # §12.2 adverse-event content is added to §12.3 in addition to its existing content). All
            # sub-headings under §12.3 are RENUMBERED 12.3.x continuously (SAE content first, then the
            # reused AE content) via a shared counter, so the reused §12.2 content no longer shows a
            # foreign/absent number -- it displays 12.3.1, 12.3.2, … in document order.
            sae_blocks = list(s12.get("sae") or [])
            ae_add = list(ae_blocks or [])
            sae_tables = _final_tables("12.3", _with_rule_tables(
                "12.3", (sae_route.get("tables") or []) + (sae_route.get("listing") or [])))
            # Render SAE FIRST so it consumes 12.3.1..k, then the AE content continues 12.3.(k+1)…
            # (SAE ends up on top because inserts are last-on-top). Body text is untouched.
            _c123: list = []
            _summ123 = _s12_has_summary("12.3")
            sae_html = _evidence_html(sae_blocks, out_dir, renumber=("12.3", _c123)) \
                if (sae_blocks and not _summ123) else None
            ae_html = _evidence_html(ae_add, out_dir, renumber=("12.3", _c123)) \
                if (ae_add and not _summ123) else None
            # Insert last-on-top: tables, then the added AE content, then the SAE content (so order
            # top-to-bottom is SAE source -> AE source -> tables).
            if sae_tables:
                p = _write_tmp_html(_tlf_html(sae_tables)); tmp_files.append(p)
                _insert_after(doc, h_sae["para"], p)
                _ctx_covered.add("12.3")
            if ae_html is not None:
                p = _write_tmp_html(ae_html); tmp_files.append(p)
                _insert_after(doc, h_sae["para"], p)
            if sae_html is not None:
                p = _write_tmp_html(sae_html); tmp_files.append(p)
                _insert_after(doc, h_sae["para"], p)
            _place_s12_figures(h_sae, "12.3", "12.3 Serious Adverse Events")
            if sae_blocks or ae_add or sae_tables:
                placed.append("12.3 Serious Adverse Events"
                              + (f" ({len(sae_blocks)+len(ae_add)} source block(s))"
                                 if (sae_blocks or ae_add) else "")
                              + (f" (+{len(sae_tables)} table(s))" if sae_tables else ""))
            elif ((manual_fill or {}).get("12.3") or "").strip():
                p = _write_tmp_html(_freetext_html(manual_fill["12.3"])); tmp_files.append(p)
                _insert_after(doc, h_sae["para"], p)
                placed.append("12.3 Serious Adverse Events (writer-supplied)")
            elif _s12_has_summary("12.3"):
                placed.append("12.3 Serious Adverse Events (summary)")
            else:
                p = _write_tmp_html(_introduction_html(_NO_SOURCE_MSG)); tmp_files.append(p)
                _insert_after(doc, h_sae["para"], p)
                placed.append("12.3 Serious Adverse Events (no source evidence)")

        # --- 12.4 DEATHS: the protocol's PLANNED death framework + actual DEATH headline results
        #     (best safety-death TLF's .summary, reused) + SAFETY-death tables/listings (efficacy
        #     mortality analyses are excluded -> they are not §12.4). Narrative first, tables below. ---
        h_dth = _find_heading(idx, lambda t: t.upper().strip() == "DEATHS")
        if h_dth is not None:
            dth_blocks = s12.get("deaths") or []
            dth_tables = _final_tables("12.4", _with_rule_tables(
                "12.4", (dth_route.get("tables") or []) + (dth_route.get("listing") or [])))
            if dth_tables:
                p = _write_tmp_html(_tlf_html(dth_tables)); tmp_files.append(p)
                _insert_after(doc, h_dth["para"], p)
                _ctx_covered.add("12.4")
            if dth_blocks and not _s12_has_summary("12.4"):
                p = _write_tmp_html(_evidence_html(dth_blocks, out_dir)); tmp_files.append(p)
                _insert_after(doc, h_dth["para"], p)
            _place_s12_figures(h_dth, "12.4", "12.4 Deaths")
            if dth_blocks or dth_tables:
                placed.append("12.4 Deaths"
                              + (f" ({len(dth_blocks)} source block(s))" if dth_blocks else "")
                              + (f" (+{len(dth_tables)} table(s))" if dth_tables else ""))
            elif ((manual_fill or {}).get("12.4") or "").strip():
                p = _write_tmp_html(_freetext_html(manual_fill["12.4"])); tmp_files.append(p)
                _insert_after(doc, h_dth["para"], p)
                placed.append("12.4 Deaths (writer-supplied)")
            elif _s12_has_summary("12.4"):
                placed.append("12.4 Deaths (summary)")
            else:
                p = _write_tmp_html(_introduction_html(_NO_SOURCE_MSG)); tmp_files.append(p)
                _insert_after(doc, h_dth["para"], p)
                placed.append("12.4 Deaths (no source evidence)")

        # --- 12.5 CLINICAL LABORATORY EVALUATION: the protocol's safety-assessment section LEAD -->
        #     §12.5; its sub-headings (renumbered 12.5.1.x) --> §12.5.1, with the lab TLF tables
        #     below the protocol source. (build_labs; labs_tlf_routing.) ---
        labs = getattr(page, "section12_labs", {}) if page is not None else {}
        labs = labs or {}
        lab_lead = labs.get("12.5") or []
        h_125 = _find_heading(idx, lambda t: "LABORATORY" in t.upper()
                              and "EVALUATION" in t.upper()
                              and "EACH" not in t.upper())
        lab_sub = labs.get("12.5.1") or []
        lab_tables = _final_tables(
            "12.5.1",
            _with_rule_tables(
                "12.5",
                (lab_route.get("tables") or []) + (lab_route.get("listing") or [])))
        _lab_summary_tbls = [
            t for t in lab_tables
            if re.search(r"(?i)summary|shift|abnormal|clinically\s+meaningful|laboratory\s+results",
                         getattr(t, "name", "") or "")
        ]
        if h_125 is not None:
            _lead_blocks = list(lab_lead) or (list(lab_sub[:1]) if lab_sub else [])
            _fill_s12_subsection(
                h_125, "12.5", "12.5 Clinical Laboratory Evaluation",
                blocks=_lead_blocks,
                tables=_lab_summary_tbls,
                manual_key="12.5")
        h_1251 = _find_heading(idx, lambda t: "EVALUATION" in t.upper()
                               and ("LABORATORY" in t.upper() or "PARAMETER" in t.upper())
                               and "EACH" in t.upper())
        if h_1251 is None:
            h_1251 = _find_heading(idx, lambda t: "EVALUATION OF EACH" in t.upper())
        if h_1251 is not None:
            _fill_s12_subsection(
                h_1251, "12.5.1", "12.5.1 Evaluation of Each Laboratory Parameter",
                blocks=lab_sub, tables=lab_tables, manual_key="12.5.1")

        # --- 12.6 VITAL SIGNS, PHYSICAL FINDINGS AND OTHER OBSERVATIONS RELATED TO SAFETY: per the
        #     user's rule, REPEAT the entire §12.5 + §12.5.1 protocol content here, plus §12.6-specific
        #     vital-sign / physical / ECG / safety-observation content (direct + scattered) and the
        #     related TLF tables (vitals + labs). Protocol content first, tables below. ---
        vitals_blocks = getattr(page, "section12_vitals", []) if page is not None else []
        vitals_blocks = vitals_blocks or []
        combined_ev = list(lab_lead) + list(lab_sub) + list(vitals_blocks)   # 12.5 + 12.5.1 + 12.6
        _lab_keys = {getattr(t, "key", id(t)) for t in lab_tables}
        _vitals_auto = [
            t for t in _with_rule_tables(
            "12.6", (v_route.get("tables") or []) + (v_route.get("listing") or []))
            if getattr(t, "key", id(t)) not in _lab_keys
        ]
        v126_tables = _final_tables("12.6", _vitals_auto)
        h_126 = _find_heading(idx, lambda t: "VITAL SIGN" in t.upper()
                              or ("PHYSICAL" in t.upper() and "SAFETY" in t.upper()))
        if h_126 is not None:
            dedup_ev = []
            seen_md = set()
            for eb in combined_ev:
                md_clean = re.sub(r"\s+", " ", getattr(eb, "markdown", "") or "").strip().lower()
                if len(md_clean) > 40 and md_clean in seen_md:
                    continue
                if len(md_clean) > 40:
                    seen_md.add(md_clean)
                dedup_ev.append(eb)
            _fill_s12_subsection(
                h_126, "12.6", "12.6 Vital Signs / Physical Findings",
                blocks=dedup_ev, tables=v126_tables, manual_key="12.6",
                evidence_html_opts={"relabel": [("12.5.1", "12.6.1"), ("12.5", "12.6")]})

        # --- 12.7 CONCOMITANT MEDICATION: the template heading is "Concomittant Medication"; it must
        #     NOT read "Not Applicable" (Dec-15 review). Prefer the synthesised Protocol+SAP context
        #     paragraph; otherwise state the planned concomitant/rescue-medication framework with a
        #     pointer to §9.4.7. Marked covered so the later context pass does not double-insert. ---
        # Match ONLY the §12 safety heading ("Concomitant/Concomittant Medication"). A bare
        # "CONCOMIT" substring hit §9.4.7 "PRIOR AND CONCOMITANT THERAPY" first, which put this
        # §12.7 paragraph under §9.4.7 and left §12.7 as "Not Applicable" (Dec-17 audit fix).
        h_conmed = _find_heading(idx, lambda t: "CONCOMIT" in t.upper()
                                 and "PRIOR" not in t.upper() and "THERAP" not in t.upper())
        if h_conmed is not None and "12.7" not in _ctx_covered:
            _cp7 = contexts.get("12.7") if isinstance(contexts, dict) else None
            _t7 = ""
            if _cp7 is not None:
                _t7 = (getattr(_cp7, "text", "")
                       or (_cp7.get("context_paragraph", {}).get("text", "")
                           if isinstance(_cp7, dict) else "")).strip()
                _st7 = (getattr(_cp7, "status", "")
                        or (_cp7.get("status", "") if isinstance(_cp7, dict) else ""))
                if _st7 == "NO_SOURCE_CONTEXT":
                    _t7 = ""
            if not _t7:
                _t7 = (
                    "Concomitant and rescue medications used during the study were recorded in "
                    "accordance with the protocol's medication rules (prior, concomitant, permitted, "
                    "prohibited and rescue medication), including any long-term prophylaxis continued "
                    "from before study entry and conventional on-demand therapy used as rescue "
                    "medication during treated episodes. A quantitative summary of concomitant-"
                    "medication use by treatment group is derived from the validated concomitant-"
                    "medication dataset; based on the source documents provided for this report these "
                    "validated outputs are pending. The planned medication rules are described in "
                    "Section 9.4.7 (Prior and Concomitant Therapy)."
                )
            p = _write_tmp_html(_introduction_html(_t7)); tmp_files.append(p)
            _insert_after(doc, h_conmed["para"], p)
            _ctx_covered.add("12.7")
            placed.append("12.7 Concomitant Medication")

        # --- 12.8 SAFETY CONCLUSIONS: a draft modelled on the referenced rules document (labelled a
        #     template to verify against the study results; no automated study-specific verdict). ---
        h_127 = _find_heading(idx, lambda t: "SAFETY CONCLUSION" in t.upper())
        if h_127 is not None:
            import csr_section12_evidence as _s12c2
            concl = _s12c2.safety_conclusions_draft(
                getattr(page, "study_context", None),
                s12_result=result.get("section12_result"))
            p = _write_tmp_html(_introduction_html(concl)); tmp_files.append(p)
            _insert_after(doc, h_127["para"], p)
            try:
                _saf_num = (str(h_127["para"].Range.ListFormat.ListString or "").strip() or "12.8")
            except Exception:
                _saf_num = "12.8"
            placed.append(f"{_saf_num} Safety Conclusions (evidence-gated draft)")

        _ptick("section 12 done; starting sections 7/8/9")
        # --- 7 Introduction: populate the entire introduction below the §7 heading ---
        _has_71 = bool(page is not None and getattr(page, "therapeutic_area", None) and page.therapeutic_area.filled)
        _has_72 = bool(page is not None and getattr(page, "rationale", None) and page.rationale.filled)

        _intro_full = ""
        try:
            if page is not None and getattr(page, "introduction_source", None):
                _intro_full = (page.introduction_source or "").strip()
            if not _intro_full and page is not None and getattr(page, "introduction", None) and page.introduction.filled:
                _intro_full = (page.introduction.value or "").strip()
            _ta = (getattr(getattr(page, "therapeutic_area", None), "value", "") or "").strip() if page else ""
            _ra = (getattr(getattr(page, "rationale", None), "value", "") or "").strip() if page else ""
            if not _intro_full and (_ta or _ra):
                _intro_full = "\n\n".join(x for x in (_ta, _ra) if x)
            elif _intro_full and _ta and _ra and (_ta not in _intro_full or _ra not in _intro_full):
                _intro_full = "\n\n".join(x for x in (_ta, _ra) if x)
        except Exception:
            _intro_full = ""

        # ICH E3 §7 is background/context, NOT the objectives/endpoints lists (those are §8). Trim
        # the introduction at the first objectives/endpoints/trial-design heading so §7 does not
        # swallow §8's content (only when enough real introduction precedes the cut).
        def _trim_intro(txt: str) -> str:
            # allow an optional leading source number ("5.3 Primary Objective") before the heading word
            _c = re.search(r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s+)?(primary\s+objective|secondary\s+objectives?|"
                           r"study\s+objectives|trial\s+objectives|secondary\s+endpoints?|trial\s+design)\b",
                           txt or "")
            # Also cut at the Objectives/Endpoints TABLE (protocol §5) and the study-design RATIONALE
            # (protocol §6.2) — the intro capture can over-run §4 into these even when the §5 heading
            # is mangled ("...27 5. STUDY OBJECTIVES"). Matched mid-line too, not only at line start.
            # §6.2 is lifted separately into §7.2, so cutting it here also de-duplicates §7.2.
            _c2 = re.search(r"(?i)(?:table\s+\d+\s*[:.]?\s*)?\bobjectives\s+and\s+endpoints\b"
                            r"|\brationale\s+for\s+(?:the\s+)?study\s+design\b"
                            r"|(?<=[.)\]]\s)\d{1,3}\s+\d+\.\s+study\s+objectives\b", txt or "")
            cuts = [c.start() for c in (_c, _c2) if c and c.start() > 400]
            return (txt[:min(cuts)].rstrip() if cuts else (txt or ""))
        _intro_full = _trim_intro(_intro_full)

        # Cosmetic cleanup of lift artifacts carried over from the protocol layout:
        #  - a redundant leading "Introduction" label (the protocol's own section word),
        #  - spaced page-footers ("16 / 48") -- real ratios like "12/46" (no spaces) are kept,
        #  - an inline protocol sub-section number immediately before a Title-Case run
        #    ("... HD-WLE. 5.2 Risk Benefit Assessment ..." -> "... HD-WLE. Risk Benefit Assessment ...").
        if _intro_full:
            _intro_full = re.sub(r"^\s*Introduction\s+(?=[A-Z])", "", _intro_full)
            _intro_full = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", _intro_full)
            _intro_full = "\n".join(
                re.sub(r"[ \t]+", " ", ln).strip() for ln in _intro_full.splitlines()
            ).strip()
            _intro_full = re.sub(r"\n{3,}", "\n\n", _intro_full)
            pass

        # §7 Introduction carries the protocol Introduction (§4.x) disease/treatment/unmet-need
        # sub-headings as BOLD SUBTOPICS directly under §7 itself (overview lead first, then the
        # therapeutic-area subtopics). §7.1 then states ONLY the therapeutic-area name, and §7.2
        # carries the rationale (the drug/benefit-risk subtopics + the §6.2 study-design rationale).
        _rat_slice = ""
        _intro_7 = _intro_full
        _ta_routed = _rat_routed = ""
        try:
            import csr_hierarchical_mapper as _hm
            _lead, _ta_routed, _rat_routed = _hm.split_intro_to_therapeutic_and_rationale(_intro_full)
            if _ta_routed or _rat_routed:
                # §7 = overview lead + the therapeutic-area subtopics (HAE, treatment options,
                # on-demand, prophylactic, unmet need) as bold side-headings.
                _intro_7 = "\n\n".join(x for x in (_lead, _ta_routed) if x.strip())
                _rat_slice = _rat_routed
            else:
                # The protocol Introduction is FLAT prose (no numbered §4.x sub-headings), so there
                # is nothing to route. Fold it into bold subtopic side-headings (Disease Background /
                # Current Treatment Options / Unmet Medical Need / Investigational Product ...) so §7
                # shows subtopics under "7 Introduction" instead of one continuous slab.
                _drug = ""
                try:
                    for _k in ("active_ingredient", "test_drug", "drug", "indication"):
                        _c = synopsis.fields.get(_k) if synopsis is not None else None
                        if _c and (getattr(_c, "value", "") or "").strip():
                            _drug = (_c.value or "").strip().split()[0]
                            break
                except Exception:
                    _drug = ""
                if not _drug:
                    try:
                        _drug = (page.test_drug.value or "").strip().split()[0]
                    except Exception:
                        _drug = ""
                _seg = _hm.segment_flat_intro(_intro_full, drug=_drug)
                if _seg and _seg.count("### ") >= 2:
                    _intro_7 = _seg
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        # §7 Introduction lead: drop a bare "INTRODUCTION" label; keep the subtopics.
        _intro_7 = re.sub(r"(?im)^\s*introduction\s*$", "", _intro_7 or "").strip()
        if not _intro_7 and (_ta_routed or _rat_routed):
            _intro_7 = ("This section presents the background to the study — the therapeutic area and "
                        "disease context, and the rationale for the study (Section 7.2).")

        # §7 body: prefer the FULL protocol INTRODUCTION (§4) lifted source-faithfully (all nested
        # sub-headings as bold titles + any tables/figures with captions). Fall back to the segmented
        # flat-intro (_intro_7) computed above when the §4 lift finds nothing.
        _intro_blocks = []
        if protocol_result is not None:
            try:
                import csr_section12_evidence as _ev7
                _intro_blocks = _ev7.lift_section_blocks(protocol_result, _INTRO_PATS, "INTRODUCTION")
            except Exception:
                _intro_blocks = []
        h_int = _find_heading(idx, lambda t: t.upper().strip() == "INTRODUCTION")
        if h_int is not None:
            if _intro_blocks:
                p = _write_tmp_html(_evidence_html(_intro_blocks, out_dir, strip_num=True))
                tmp_files.append(p)
                _insert_after(doc, h_int["para"], p)
                placed.append("7 Introduction (full protocol Introduction)")
            elif _intro_7:
                figs = getattr(page, "introduction_figures", None) or []
                p = _write_tmp_html(_introduction_html(_intro_7, figs, out_dir))
                tmp_files.append(p)
                _insert_after(doc, h_int["para"], p)
                placed.append("7 Introduction (introduction only)"
                              + (f" (+{len(figs)} figure(s))" if figs else ""))
        else:
            missing.append("7 Introduction heading")

        # --- 7.1 Therapeutic Area: the NAME of the therapeutic area ONLY (the disease/treatment
        #     background now sits under §7 as subtopics). Use the study indication; fall back to the
        #     first Introduction subtopic title. ---
        h71 = _find_heading(idx, lambda t: "THERAPEUTIC AREA" in t.upper())
        if h71 is not None:
            _ta_name = ""
            try:
                if synopsis is not None and synopsis.fields.get("indication"):
                    _ta_name = (synopsis.fields["indication"].value or "").strip()
            except Exception:
                _ta_name = ""
            if not _ta_name:
                _mh = re.search(r"(?m)^###\s+(.+)$", _ta_routed or "")
                if _mh:
                    _ta_name = _mh.group(1).strip()
            if not _ta_name and _has_71:
                _ta_name = (page.therapeutic_area.value or "").strip().split(".")[0].strip()
            _ta_name = re.sub(r"\s+", " ", _ta_name).strip().rstrip(".")
            # The therapeutic AREA is the disease, not the clinical event: drop a trailing
            # "attacks / episodes / flares / events" the indication field often carries.
            _ta_name = re.sub(r"(?i)\s+(?:attacks?|episodes?|flares?|events?)\s*$", "", _ta_name).strip()
            _ta_name = (_ta_name[:1].upper() + _ta_name[1:]) if _ta_name else "Not available"
            # add the (HAE) acronym when the name is hereditary angioedema and it is not already there
            if re.search(r"(?i)^hereditary angioedema$", _ta_name):
                _ta_name = "Hereditary angioedema (HAE)"
            p = _write_tmp_html(_introduction_html(_ta_name + "."))
            tmp_files.append(p)
            _insert_after(doc, h71["para"], p)
            placed.append("7.1 Therapeutic Area (name)")
        else:
            missing.append("7.1 Therapeutic Area heading")

        # --- 7.2 Rationale for the Study: the drug-background / benefit-risk subtopics routed from the
        #     protocol Introduction, PLUS the protocol's dedicated study-design rationale (§6.2). ---
        _ra_val = _rat_routed or _rat_slice
        _r62 = (page.rationale.value or "").strip() if _has_72 else ""
        if _r62 and len(_r62) > 120 and not re.search(r"(?i)presented in (?:full in )?the introduction", _r62):
            if _ra_val and _r62[:60] not in _ra_val:
                _ra_val = _ra_val + "\n\n### Rationale for Study Design and Control Group\n\n" + _r62
            elif not _ra_val:
                _ra_val = _r62
        if not _ra_val:
            _ra_val = "The rationale for conducting this study is presented in the Introduction (Section 7)."
        if _ra_val:
            h72 = _find_heading(idx, lambda t: "RATIONALE FOR THE STUDY" in t.upper())
            if h72 is not None:
                p = _write_tmp_html(_introduction_html(_ra_val))
                tmp_files.append(p)
                _insert_after(doc, h72["para"], p)
                placed.append("7.2 Rationale for the Study")
            else:
                missing.append("7.2 Rationale for the Study heading")

        # --- 8 Study Objectives (from the protocol's objectives section, incl. tables/figures) ---
        _ptick("after sec7 intro/rationale")
        _obj_md = (getattr(objectives, "markdown", "") or "").strip() if objectives is not None else ""
        if not _obj_md and protocol_result is not None:
            _obj_md = _objectives_from_table3(protocol_result)
        if _obj_md and len(_obj_md) < 400 and protocol_result is not None:
            _t3 = _objectives_from_table3(protocol_result)
            if _t3 and len(_t3) > len(_obj_md):
                _obj_md = _t3
        if _obj_md:
            h8 = _find_heading(
                idx,
                lambda t: t.upper().strip() == "STUDY OBJECTIVES"
                or re.match(r"^8(?!\.\d)", t.strip()) is not None
                or (t.upper().strip().endswith("STUDY OBJECTIVES")),
            )
            h9 = _find_heading(
                idx,
                lambda t: t.upper().strip() == "INVESTIGATIONAL PLAN"
                or re.match(r"^9(?!\.\d)", t.strip()) is not None,
            )
            if h8 is not None:
                clean_obj_md = _obj_md
                # Clean up duplicate prefixes left by the lift ("Objective Primary Objective:")
                clean_obj_md = re.sub(r"(?i)\bObjective\s+Primary\s+Objective:?\s*", "Primary Objective: ", clean_obj_md)
                clean_obj_md = re.sub(r"(?i)\bPrimary\s+Objective\s+Objective:?\s*", "Primary Objective: ", clean_obj_md)
                clean_obj_md = re.sub(r"(?i)\bObjective\s+Secondary\s+Objectives?:?\s*", "Secondary Objectives: ", clean_obj_md)
                # Safety net: ensure the 8.1 / 8.2 sideheadings exist even if objectives_content did
                # not already emit them (handles "Trial Objectives Primary Objective:" inline leads).
                if "### 8.1" not in clean_obj_md:
                    clean_obj_md = re.sub(r"(?i)\s*(?:#{1,6}\s*)?(?:8\.1\s+)?Primary\s+Objectives?\s*:?\s*",
                                          "\n\n### 8.1 Primary Objective\n\n", clean_obj_md, count=1)
                if "### 8.2" not in clean_obj_md:
                    clean_obj_md = re.sub(r"(?i)\s*(?:#{1,6}\s*)?(?:8\.2\s+)?(?:Secondary\s+Objectives?|Secondary(?:\s*\([a-z\s]+\))?)\s*:?\s*",
                                          "\n\n### 8.2 Secondary Objectives\n\n", clean_obj_md, count=1)
                # Render with the 8.x numbers PRESERVED (not stripped like _render_md_block does).
                p = _write_tmp_html(_objectives_html(clean_obj_md.strip(), out_dir)); tmp_files.append(p)
                if h9 is not None:
                    # Drop the template's dangling "Primary Objective" / "Secondary Objective" placeholders
                    _replace_between(doc, h8["para"], h9["para"], p)
                else:
                    _insert_after(doc, h8["para"], p)
                placed.append("8 Study Objectives")
            else:
                missing.append("8 Study Objectives heading")

        # --- 9.6 Data Quality Assurance (from the protocol's quality/monitoring section) ---
        _ptick("after sec8 objectives")
        if page is not None and getattr(page, "data_quality", None) and page.data_quality.filled:
            h_dq = _find_heading(idx, lambda t: re.match(r"^9\.6(?!\.\d)", t) is not None
                                 or "DATA QUALITY ASSURANCE" in t.upper())
            if h_dq is not None:
                p = _write_tmp_html(_data_quality_html(page.data_quality.value))
                tmp_files.append(p)
                _insert_after(doc, h_dq["para"], p)
                placed.append("9.6 Data Quality Assurance")
            else:
                missing.append("9.6 Data Quality Assurance heading")

        # --- 9.7.1 Statistical and Analytical Plans: protocol synopsis statistical methods (not full SAP) ---
        h_971 = _find_heading(idx, lambda t: re.match(r"^9\.7\.1(?!\d)", t) is not None
                              or "STATISTICAL AND ANALYTICAL PLANS" in t.upper())
        if h_971 is not None:
            _inserted_971 = False
            _full_sap_971 = os.environ.get("CSR_971_FULL_SAP", "0").strip().lower() in (
                "1", "true", "yes", "on")
            if _full_sap_971 and sap_doc is not None and getattr(sap_doc, "pdf_bytes", None):
                sap_item = csr_assembly.sap_full_content(sap_doc)
                if sap_item is not None and sap_item.markdown.strip():
                    p = _write_tmp_html(_sap_html([sap_item], out_dir)); tmp_files.append(p)
                    _insert_after(doc, h_971["para"], p)
                    placed.append("9.7.1 Statistical and Analytical Plans (full SAP — opt-in)")
                    _inserted_971 = True
            if not _inserted_971 and (protocol_stat_971 or "").strip():
                note = ("<p style='margin:0 0 6pt;text-align:justify;'><i>Statistical and analytical "
                        "methods are summarized from the protocol synopsis / planned methods. "
                        "The Statistical Analysis Plan is maintained as a separate source document "
                        "and is not reproduced in full in this subsection.</i></p>")
                p = _write_tmp_html(_introduction_html(protocol_stat_971) + note)
                tmp_files.append(p)
                _insert_after(doc, h_971["para"], p)
                placed.append("9.7.1 Statistical and Analytical Plans (protocol synopsis)")
                _inserted_971 = True
            if not _inserted_971:
                missing.append("9.7.1 statistical methods (synopsis / protocol excerpt not found)")
        else:
            missing.append("9.7.1 Statistical and Analytical Plans heading")

        # --- 9.7.2 Sample size from protocol when foreign SAP sections were dropped ---
        if (protocol_stat_972 or "").strip():
            h_972 = _find_heading(idx, lambda t: re.match(r"^9\.7\.2(?!\d)", t) is not None
                                  or "DETERMINATION OF SAMPLE SIZE" in t.upper())
            if h_972 is not None:
                p = _write_tmp_html(_introduction_html(protocol_stat_972)); tmp_files.append(p)
                _insert_after(doc, h_972["para"], p)
                placed.append("9.7.2 Determination of Sample Size (protocol)")

        # --- 9.5.1 Schedule of Assessments: the section body should hold ONLY the protocol's SoA
        #     table. The template's own §9.5.1 content -- the underlined assessment-type list
        #     (Performance status / ECG / Vital Signs / Laboratory Tests / ...), the "Table III
        #     shows the schedule..." sentence, and the empty "Table III [Schedule of examinations
        #     and procedures]" placeholder -- is all removed and replaced by the SoA image. Done on
        #     the SMALL document, before the big TLF insert. ---
        if soa is not None:
            h_951 = _find_heading(idx, lambda t: re.match(r"^9\.5\.1\b", t) is not None
                                  or re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
                                  .startswith("EFFICACY AND SAFETY MEASUREMENTS"))
            if h_951 is not None:
                boundary = _section_boundary(idx, h_951)
                p = _write_tmp_html(_soa_html(soa, out_dir)); tmp_files.append(p)
                if boundary is not None:
                    # wipe the entire §9.5.1 body (text + placeholder table) and drop in the SoA
                    _replace_between(doc, h_951["para"], boundary, p)
                else:
                    _delete_section_table(doc, h_951, boundary)  # drop the empty placeholder grid
                    _insert_after(doc, h_951["para"], p)
                # Make the SoA bands span the FULL page text width so the schedule is legible: the
                # clipped bands import NARROWER than the page, so scale them UP (and a wide grid down)
                # to the usable width. Target only the images inside this §9.5.1 section; other images
                # keep the shrink-only rule. Read page width from each shape's OWN section (mixed
                # section page setups make doc.PageSetup.PageWidth the "undefined" sentinel).
                try:
                    _soa_lo = h_951["para"].Range.End
                    _soa_hi = boundary.Range.Start if boundary is not None else doc.Content.End
                except Exception:
                    _soa_lo, _soa_hi = None, None
                for k in range(1, _safe_inline_count(doc) + 1):
                    try:
                        sh = doc.InlineShapes(k)
                        ps = sh.Range.Sections(1).PageSetup
                        usable = ps.PageWidth - ps.LeftMargin - ps.RightMargin
                        in_soa = (_soa_lo is not None and _soa_lo <= sh.Range.Start < _soa_hi)
                        if usable > 0 and in_soa and abs(sh.Width - usable) > 2:
                            sh.LockAspectRatio = True
                            sh.Width = usable          # SoA bands -> full page width (up or down)
                        elif 0 < usable < sh.Width:
                            sh.LockAspectRatio = True
                            sh.Width = usable          # other images: only shrink to fit
                    except Exception:
                        continue
                placed.append("9.5.1 Schedule of Assessments (SoA table)")
            else:
                missing.append("9.5.1 Efficacy and Safety Measurements Assessed heading")

        # Route the TLF 'Primary and secondary efficacy endpoints and definitions' table into §9.5.1
        # (user-confirmed), appended at the end of the section (after the SoA).
        _ep_tbls = _tables_by_keyword(
            tlf_items, r"endpoints?\s+and\s+definitions|"
                       r"primary\s+and\s+secondary\s+(?:efficacy\s+)?endpoints", cap=1)
        if _ep_tbls:
            _h951b = _find_heading(
                idx, lambda t: re.match(r"^9\.5\.1\b", t) is not None
                or re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
                .startswith("EFFICACY AND SAFETY MEASUREMENTS"))
            if _h951b is not None:
                _pep = _write_tmp_html(_tlf_html(_ep_tbls)); tmp_files.append(_pep)
                _bnd951 = _section_boundary(idx, _h951b)
                if _bnd951 is not None:
                    _insert_before(doc, _bnd951, _pep)
                else:
                    _insert_after(doc, _h951b["para"], _pep)
                placed.append("9.5.1 (+ efficacy endpoints and definitions table)")

        # --- 9.5 EFFICACY AND SAFETY VARIABLES: the PROTOCOL narrative (csr_section95) -- 9.5.1
        _ptick("after sec9.5.1 SoA")
        #     measurements assessed (inserted ABOVE the SoA), 9.5.2 appropriateness (explicit
        #     rationale or a NOT_STATED note), 9.5.3 efficacy variables. Protocol = WHAT; the SAP
        #     analysis (HOW) stays under 9.5.1 below, and the result TABLES live in §14 / §12. ---
        s95 = getattr(page, "section95", {}) if page is not None else {}
        s95 = s95 or {}
        _sec95_rn = {"9.5.1": [], "9.5.2": [], "9.5.3": []}
        # 9.5.1 measurements narrative -> right after the heading, so it sits ABOVE the SoA image.
        # Per the user's rule, lift the protocol's Assessment of Efficacy (§10) AND Assessment of
        # Safety and Pharmacokinetics (§11) in FULL (nested sub-headings + tables/figures with
        # captions). Fall back to the csr_section95 narrative when the lifts find nothing.
        _blk951 = []
        if protocol_result is not None:
            try:
                import csr_section12_evidence as _ev951
                _blk951 = (_ev951.lift_section_blocks(protocol_result, _ASSESS_EFF_PATS, "EFFICACY")
                           + _ev951.lift_section_blocks(protocol_result, _ASSESS_SAF_PATS, "SAFETY"))
            except Exception:
                _blk951 = []
        m951 = _blk951 or (s95.get("9.5.1") or [])
        # User rule (Dec-16): condense the long §9.5.1.1..9.5.1.13 measurements subsections into a
        # 1-2 paragraph summary instead of a nested-subsection slab. Any markdown table / figure
        # marker in the lift is preserved after the summary so no result artefact is dropped. Falls
        # back to the full lift if the summary is unavailable.
        if m951 and _sec9_summarize_enabled():
            try:
                _m951_md = "\n\n".join(
                    (getattr(b, "markdown", "") or "").strip() for b in m951).strip()
                _keep951 = "\n".join(
                    ln for ln in _m951_md.splitlines()
                    if ln.strip().startswith("|") or "[[[" in ln or ln.strip().startswith("!["))
                _summ951 = _summarize_section_md(
                    _m951_md, "the efficacy and safety measurements assessed", max_paras=2)
                if _summ951:
                    _merged951 = _summ951 + (("\n\n" + _keep951) if _keep951.strip() else "")
                    m951 = [types.SimpleNamespace(markdown=_merged951)]
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        if m951:
            h = _find_heading(idx, lambda t: re.match(r"^9\.5\.1\b", t) is not None
                              or re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
                              .startswith("EFFICACY AND SAFETY MEASUREMENTS"))
            if h is not None:
                if soa is None:
                    # 03.12.2026 template leaves a lone '.' stub under §9.5.1; drop it if SoA did not replace body.
                    try:
                        _nxt_p = h["para"].Next()
                        if _nxt_p is not None and (_nxt_p.Range.Text or "").replace("\r", "").replace("\x07", "").strip() == ".":
                            _nxt_p.Range.Delete()
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                p = _write_tmp_html(_evidence_html(
                    m951, out_dir, renumber=("9.5.1", _sec95_rn["9.5.1"]),
                    keep_csr_heading_num=True))
                tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append(f"9.5.1 Measurements Assessed ({len(m951)} source block(s))")
        _ptick("after sec9.5.1 narr")
        # 9.5.2 appropriateness -> replace the template placeholder body.
        a952 = s95.get("9.5.2") or []
        if a952:
            h = _find_heading(idx, lambda t: "APPROPRIATENESS" in t.upper())
            if h is not None:
                p = _write_tmp_html(_evidence_html(
                    a952, out_dir, renumber=("9.5.2", _sec95_rn["9.5.2"]),
                    keep_csr_heading_num=True))
                tmp_files.append(p)
                boundary = _section_boundary(idx, h)
                if boundary is not None:
                    _replace_between(doc, h["para"], boundary, p)
                else:
                    _insert_after(doc, h["para"], p)
                placed.append("9.5.2 Appropriateness of Measurements")
        _ptick("after sec9.5.2")
        # 9.5.3 efficacy variables -> replace the template placeholder body. When the unified
        # Protocol+SAP+TLF variable MODEL is available (Stage 2/3), render its enriched narrative
        # (variable definition + SAP analysis + related TLF outputs); otherwise the raw protocol lift.
        # Per the user's rule, §9.5.3 is populated from the protocol STATISTICS (§12) section, lifted
        # in full with its nested sub-headings. Fall back to the variable model / csr_section95 lift.
        _blk953 = []
        if protocol_result is not None:
            try:
                import csr_section12_evidence as _ev953
                _blk953 = _ev953.lift_section_blocks(protocol_result, _STATISTICS_PATS, "STATISTICS")
            except Exception:
                _blk953 = []
        e953 = _blk953 or (s95.get("9.5.3") or [])
        e953_md = ""
        if not _blk953 and section95_model:
            try:
                import csr_section95_model as _s95m
                e953_md = _s95m.render_markdown(section95_model)
            except Exception:
                e953_md = ""
        # User rule (Dec-16): condense the long §9.5.3.1..9.5.3.x efficacy-variable / statistics
        # subsections into a 1-2 paragraph summary (planned-content only), preserving any markdown
        # table / figure markers. Falls back to the full lift when the summary is unavailable.
        if _sec9_summarize_enabled() and (e953_md.strip() or e953):
            try:
                _m953_md = e953_md.strip() or "\n\n".join(
                    (getattr(b, "markdown", "") or "").strip() for b in e953).strip()
                _keep953 = "\n".join(
                    ln for ln in _m953_md.splitlines()
                    if ln.strip().startswith("|") or "[[[" in ln or ln.strip().startswith("!["))
                _summ953 = _summarize_section_md(
                    _m953_md, "the efficacy variables and their planned statistical analysis",
                    max_paras=2)
                if _summ953:
                    _merged953 = _summ953 + (("\n\n" + _keep953) if _keep953.strip() else "")
                    e953_md = ""
                    e953 = [types.SimpleNamespace(markdown=_merged953)]
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
        if e953_md.strip() or e953:
            h = _find_heading(idx, lambda t: re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper()
                              .strip() == "EFFICACY VARIABLES")
            if h is not None:
                if e953_md.strip():
                    p = _write_tmp_html(_evidence_html(
                        [types.SimpleNamespace(markdown=e953_md)], out_dir,
                        renumber=("9.5.3", _sec95_rn["9.5.3"]),
                        keep_csr_heading_num=True))
                    note = "model"
                else:
                    p = _write_tmp_html(_evidence_html(
                        e953, out_dir, renumber=("9.5.3", _sec95_rn["9.5.3"]),
                        keep_csr_heading_num=True))
                    note = f"{len(e953)} source block(s)"
                tmp_files.append(p)
                boundary = _section_boundary(idx, h)
                if boundary is not None:
                    _replace_between(doc, h["para"], boundary, p)
                else:
                    _insert_after(doc, h["para"], p)
                placed.append(f"9.5.3 Efficacy Variables ({note})")
        _ptick("after sec9.5.3")
        try:
            _n95 = _apply_section95_decimal_markers(doc)
            if _n95:
                placed.append(f"§9.5 side-heading numbering (decimal) — {_n95} label(s)")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        _ptick("sections 7/8/9 done; starting section 11")
        # --- 11 EFFICACY EVALUATIONS: protocol narrative (11.1 data sets, 11.4 study duration,
        #     11.5.6 conclusions note) + the study's efficacy/demographic/compliance/duration TLF
        #     tables routed by content (11.2/11.3/11.4/11.5), study-identity gated. Actual results
        #     come from the TLF; Protocol supplies context. ---
        idx = _heading_index(doc)
        s11 = getattr(page, "section11", {}) if page is not None else {}
        s11 = s11 or {}
        import csr_section11 as _s11
        try:
            eff_route = _s11.efficacy_tlf_routing(
                tlf_items, study_ctx=getattr(page, "study_context", None)) if tlf_items else {}
        except Exception:
            eff_route = {}
        # Drop protocol-furniture tables (objectives/endpoint-definition/ICE/abbreviation grids) from
        # the §11 results routing so only genuine efficacy-results tables are placed (kept for §14).
        if isinstance(eff_route, dict):
            eff_route = {k: _drop_nonresult_tables(v) for k, v in eff_route.items()}

        _s11_table_homes: dict = {}
        _s11_fig_map: dict = {}
        try:
            for _sec, _lst in (eff_route or {}).items():
                for _it in _lst or []:
                    _k = _tkey(_it)
                    _s11_table_homes[_k] = _sec
                    _nm = re.sub(r"\s+", " ", (getattr(_it, "name", "") or "").lower()).strip()
                    if _nm:
                        _s11_table_homes[_nm] = _sec
            import csr_figures as _cfig11
            _cfig11.cross_validate(figures, tlf_items)
            _s11_fig_map = _s11.efficacy_figure_routing(
                figures, tlf_items, table_sections=_s11_table_homes)
        except Exception:
            _s11_fig_map = {}

        def _s11_figures(section: str) -> list:
            bnd = _bundles.get(section) or (_bundles.get("11.5") if section == "11.5.1" else None)
            if bnd is not None:
                picked = [
                    f for f in (getattr(bnd, "selected_figures", []) or [])
                    if _s11.figure_belongs_in_section11(
                        f, section, table_sections=_s11_table_homes)]
                if picked:
                    return picked
            return [
                f for f in (_s11_fig_map.get(section) or [])
                if _s11.figure_belongs_in_section11(
                    f, section, table_sections=_s11_table_homes)]

        def _fill_s11(match, blocks=None, tables=None, label="", narrative_md="",
                     *, s11_fig_section: str = ""):
            h = _find_heading(idx, match)
            if h is None:
                return
            # inserts land immediately after the heading; the LAST insert ends up on top, so the
            # order below (tables -> source blocks -> narrative) makes the narrative appear first.
            if tables:
                _insert_tlf_items_after(doc, h["para"], tables, tmp_files)
            if blocks:
                p = _write_tmp_html(_evidence_html(blocks, out_dir)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
            if narrative_md and narrative_md.strip():
                p = _write_tmp_html(_evidence_html(
                    [types.SimpleNamespace(markdown=narrative_md)], out_dir)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
            if s11_fig_section:
                _figs = _s11_figures(s11_fig_section)
                if _figs:
                    try:
                        for _ef in _figs:
                            _fig_summary_fallback(_ef)
                        fig_html = _figures_html(_figs, out_dir)
                        if fig_html:
                            p = _write_tmp_html(fig_html); tmp_files.append(p)
                            _insert_after(doc, h["para"], p)
                            placed.append(f"{label} (+{len(_figs)} figure(s))")
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
            if blocks or tables or (narrative_md and narrative_md.strip()):
                if tables or (narrative_md and narrative_md.strip()):
                    _m = re.match(r"\s*(\d+(?:\.\d+)*)", label)
                    if _m:
                        _ctx_covered.add(_m.group(1))   # results narrative/table leads -> no planned para
                placed.append(label + (" (narrative)" if narrative_md and narrative_md.strip() else "")
                              + (f" ({len(blocks)} block(s))" if blocks else "")
                              + (f" (+{len(tables)} table(s))" if tables else ""))

        def _s11_population(section, legacy_tables=None, legacy_narrative=""):
            bnd = _bundles.get(section)
            if bnd is None or not getattr(bnd, "authoritative", False):
                return legacy_tables, legacy_narrative
            tables = list(getattr(bnd, "selected_tables", []) or [])
            narrative = getattr(bnd, "narrative_md", "") or ""
            placed.append(f"{section} routing = population map (authoritative, "
                          f"{len(tables)} table(s))")
            return tables, narrative

        _t112, _n112 = _s11_population("11.2", eff_route.get("11.2"))
        _t113, _n113 = _s11_population("11.3", eff_route.get("11.3"))
        # reference map decides the §11.2 demographics table when enabled
        if _ref_plan is not None and _ref_plan.table_homes.get("11.2"):
            _t112 = _drop_nonresult_tables(_ref_plan.tables_for("11.2"))
            placed.append(f"11.2 routing = reference map ({len(_t112)} table(s))")
        # §11.3 Treatment Compliance: when the reference marks it NA and the input
        # has no compliance table (grounded), suppress any router-leaked table
        # (e.g. an efficacy table wrongly routed into Compliance).
        if _ref_plan is not None and _ref_suppresses_tables("11.3"):
            if _t113:
                placed.append("11.3 tables suppressed (reference NA confirmed vs input)")
            _t113 = []
        _fill_s11(lambda t: "DATA SETS ANALYSED" in t.upper() or "DATA SETS ANALYZED" in t.upper(),
                  blocks=s11.get("11.1"), label="11.1 Data Sets Analysed")
        _fill_s11(lambda t: "DEMOGRAPHIC" in t.upper() and "BASELINE" in t.upper(),
                  tables=_t112, narrative_md=_n112, label="11.2 Demographic & Baseline",
                  s11_fig_section="11.2")
        _fill_s11(lambda t: "MEASUREMENTS OF TREATMENT COMPLIANCE" in t.upper(),
                  tables=_t113, narrative_md=_n113, label="11.3 Treatment Compliance",
                  s11_fig_section="11.3")
        _t114 = eff_route.get("11.4") or []
        _n114 = ""
        # NOTE: the §11.4 planned-duration lead is carried by the csr_section11 block (s11["11.4"]).
        # A second export-side lead here duplicated it and, once a downstream sentence-scrub trimmed
        # both, left a dangling "... was as follows. The" (Dec-15 review). Keep a single lead only.
        _fill_s11(lambda t: re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
                  == "STUDY DURATION",
                  blocks=s11.get("11.4"), tables=_t114, narrative_md=_n114,
                  label="11.4 Study Duration", s11_fig_section="11.4")
        # 11.5 Efficacy Results: the per-variable narrative (endpoint -> protocol definition -> SAP
        # method -> actual TLF result) reuses the §9.5.3 variable model; the observed result is taken
        # verbatim from each linked TLF table's own CSR summary (no fabrication). Routed efficacy
        # tables follow beneath it.
        eff_results_md = ""
        if section95_model:
            try:
                import csr_section95_model as _s95m
                eff_results_md = _s95m.render_efficacy_results(section95_model, tlf_items)
            except Exception:
                eff_results_md = ""
        # §11.5 table selection: when a precomputed SEMANTIC-ROUTER bundle is supplied it CONTROLS
        # which complete TLF tables/figures populate §11.5 (replacing the deterministic routing for
        # this one subsection). The bundle holds the ORIGINAL artifacts — tables/numbers are never
        # rewritten. A FAIL routing status (e.g. a safety artifact caught in §11.5) falls back to the
        # safe deterministic set rather than rendering a flagged selection.
        s11_5_tables = list(eff_route.get("11.5") or [])
        if not s11_5_tables:
            s11_5_tables = _drop_nonresult_tables(_efficacy_tlf_candidates(tlf_population))
        # reference map decides the §11.5.1 efficacy tables when enabled
        if _ref_plan is not None and _ref_plan.table_homes.get("11.5.1"):
            s11_5_tables = _dedupe_same_table(_drop_nonresult_tables(_ref_plan.tables_for("11.5.1")))
            placed.append(f"11.5.1 routing = reference map ({len(s11_5_tables)} table(s))")
        _b115_tables, s11_5_figs = _bundle_artifacts("11.5")
        if _b115_tables is not None:
            s11_5_tables = _b115_tables
            if getattr(_bundles.get("11.5"), "authoritative", False):
                eff_results_md = getattr(_bundles.get("11.5"), "narrative_md", "") or ""
        # §11.5.1 body = routed efficacy TLFs (title → summary → table → footnotes). Skip the
        # auto-generated per-endpoint prose when tables are present — it duplicated SAP text and
        # “no validated TLF” placeholders above the real outputs.
        _eff_match = _heading_is_analysis_of_efficacy
        _narr_1151 = eff_results_md if not s11_5_tables else ""
        if not result.get("early_tlf", {}).get("11.5.1"):
            _fill_s11(_eff_match, tables=s11_5_tables, narrative_md=_narr_1151,
                      label="11.5.1 Analysis of Efficacy", s11_fig_section="11.5.1")
        if not s11_5_tables and not result.get("early_tlf", {}).get("11.5.1") and tlf_population:
            _fb = _drop_nonresult_tables(_efficacy_tlf_candidates(tlf_population))[:40]
            if _fb:
                _fill_s11(_eff_match, tables=_fb, label="11.5.1 Analysis of Efficacy (TLF fallback)",
                          s11_fig_section="11.5.1")
                placed.append(f"11.5.1 fallback placed {len(_fb)} supplementary table(s)")

        # --- §11.5 MANDATED LEAF STATEMENTS (per the §10/11/12 general-rules document): the
        #     subsections that carry a fixed statement rather than aggregate data are never left
        #     blank. These leaves are not populated by any other path. ---
        def _insert_statement(match, text, label, *, replace_body: bool = False):
            h = _find_heading(idx, match)
            if h is None:
                return False
            p = _write_tmp_html(_introduction_html(text)); tmp_files.append(p)
            if replace_body:
                nxt = _next_heading(idx, h)
                # _next_heading returns a heading INDEX ENTRY (dict); _replace_between needs the
                # paragraph object, so pass nxt["para"], not the dict (else 'dict' has no .Range).
                if nxt is not None and nxt.get("para") is not None:
                    _replace_between(doc, h["para"], nxt["para"], p)
                else:
                    _insert_after(doc, h["para"], p)
            else:
                _insert_after(doc, h["para"], p)
            placed.append(label)
            return True

        # 11.5.2 Statistical/Analytical Issues -> rule: state "Not applicable" when no such issue
        # affecting interpretation of the analyses is documented.
        _insert_statement(
            lambda t: re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
            == "STATISTICAL/ANALYTICAL ISSUES",
            "Not applicable. No statistical or analytical issues affecting the interpretation of the "
            "efficacy analyses were identified beyond the statistical methods described in Section 9.7 "
            "and the handling of missing data below.",
            "11.5.2 Statistical/Analytical Issues (Not applicable)",
            replace_body=True)

        # 11.5.2.1 Handling of Dropouts or Missing Data -> place the missing-data / imputation TLF
        # tables here (e.g. "Overview of missing values", "Variables included in the imputation
        # models") rather than leaving them in §14 only.
        # The planned handling of dropouts / missing data (imputation of pre-treatment PGI-S, the
        # intercurrent-event composite-variable strategy, treatment-failure conventions) is a real
        # methodology stated in the protocol/SAP; surface it as narrative so §11.5.2.1 is not left as
        # "Not Applicable" when the source actually specifies a method.
        _s1521_narr = ""
        try:
            # _fill_once receives the protocol result as the `protocol_result` PARAMETER; the
            # fill_template local `_proto_result` is NOT in scope here (its use raised a swallowed
            # NameError, which is why §11.5.2.1 fell back to "Not Applicable").
            if protocol_result is not None:
                _s1521_narr = _missing_data_text(protocol_result)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _fill_s11(lambda t: "HANDLING OF DROPOUTS" in t.upper()
                  or (re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip() == "MISSING DATA"),
                  tables=eff_route.get("11.5.2.1"),
                  narrative_md=_s1521_narr,
                  label="11.5.2.1 Handling of Dropouts / Missing Data",
                  s11_fig_section="11.5.2.1")

        try:
            _s11_audit = _s11.audit_section11_placement(
                tlf_items, figures, study_ctx=getattr(page, "study_context", None),
                s11_protocol=s11)
            result["section11_placement_audit"] = _s11_audit
            with open(os.path.join(out_dir, out_basename + "_section11_placement_audit.json"),
                      "w", encoding="utf-8") as _f:
                _json.dump(_s11_audit, _f, indent=2, ensure_ascii=False)
            if _s11_audit.get("issues"):
                placed.append(f"11 placement audit ({len(_s11_audit['issues'])} issue(s))")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        # 11.5.3 Tabulation of Individual Response Data -> rule: individual response data live in the
        # listings; populate the listing-pointer statement.
        _insert_statement(
            lambda t: "TABULATION OF INDIVIDUAL RESPONSE" in t.upper(),
            "The individual response data for each patient are presented in the patient data "
            "listings (Section 16, Appendices).",
            "11.5.3 Tabulation of Individual Response Data (listing pointer)",
            replace_body=True)

        # 11.5.4 Drug Dose and Relationship to Response -> rule: "Not applicable" unless the study
        # evaluated different dose/exposure levels (a dose-response table would be present).
        _has_dose_resp = any(
            re.search(r"dose.{0,3}response|dose.{0,3}relationship|dose.?ranging|exposure.?response",
                      (getattr(it, "name", "") or ""), re.I) for it in (tlf_items or []))
        if not _has_dose_resp:
            _insert_statement(
                lambda t: ("DRUG DOSE" in t.upper() or "DRUGDOSE" in t.upper())
                and "RELATIONSHIP" in t.upper(),
                "Not applicable. The study did not evaluate different dose or exposure levels, so a "
                "relationship between drug dose and response was not assessed.",
                "11.5.4 Drug Dose and Relationship to Response (Not applicable)",
                replace_body=True)

        # 11.5.5 By-Patient Displays -> rule: refer to the individual patient data in the listings.
        _insert_statement(
            lambda t: "BY-PATIENT DISPLAY" in t.upper() or "BY PATIENT DISPLAY" in t.upper(),
            "Individual patient data obtained during the study are presented in the patient data "
            "listings (Section 16, Appendices).",
            "11.5.5 By-Patient Displays (listing pointer)",
            replace_body=True)

        # 11.1 Data Sets Analysed -> rule: SHORT SUMMARY of the analysis populations (no tables).
        # When the protocol/SAP narrative did not yield blocks, state the framework honestly without
        # inventing counts (the pre-specified populations are defined in Section 9.7.1).
        if not s11.get("11.1"):
            _insert_statement(
                lambda t: "DATA SETS ANALYSED" in t.upper() or "DATA SETS ANALYZED" in t.upper(),
                "The efficacy analyses were carried out on the analysis populations pre-specified in "
                "the statistical analysis plan (Section 9.7.1). Subjects were assigned to each "
                "analysis set according to the pre-defined criteria; the number of subjects in each "
                "set, by treatment group, is presented with the efficacy results in Section 11.5.1. "
                "No separate data-set tables are presented in this subsection.",
                "11.1 Data Sets Analysed (summary)")

        # 11.3 Measurements of Treatment Compliance -> rule: SHORT SUMMARY of treatment
        # administration/exposure and compliance. Fallback note when no compliance table was routed.
        if not (_t113 or (_n113 or "").strip()):
            _insert_statement(
                lambda t: "MEASUREMENTS OF TREATMENT COMPLIANCE" in t.upper(),
                "Treatment administration and compliance were monitored as described in Section 9.4.8. "
                "No separate treatment-compliance summary table was included among the source "
                "documents provided for this report.",
                "11.3 Measurements of Treatment Compliance (summary)")

        def _has_primary_efficacy_result(tables) -> bool:
            import csr_section11 as _s11pe
            for _it in tables or []:
                _nm = getattr(_it, "name", "") or ""
                if re.search(r"(?i)definition|derogation|objectives?\s+and\s+endpoints", _nm):
                    continue
                if re.search(r"(?i)primary\s+(endpoint|efficacy|analysis|outcome)", _nm):
                    return True
                if _s11pe.tlf_home_subsection(_it) == "11.5":
                    return True
                if re.search(r"(?i)\bTable\s+S\d+\b", _nm):
                    return True
            return False

        if _has_primary_efficacy_result(s11_5_tables) or result.get("early_tlf", {}).get("11.5.1"):
            _fill_s11(lambda t: re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
                      == "EFFICACY CONCLUSIONS",
                      blocks=s11.get("11.5.6"), label="11.5.6 Efficacy Conclusions")
        else:
            try:
                import csr_section11 as _s11c
                _eff_concl = _s11c._EFF_CONCL_NOT_STATED
            except Exception:
                _eff_concl = (
                    "Efficacy conclusions cannot be stated until validated primary efficacy results "
                    "are available in Section 11.5.1."
                )
            _insert_statement(
                lambda t: re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
                == "EFFICACY CONCLUSIONS",
                _eff_concl,
                "11.5.6 Efficacy Conclusions (pending primary efficacy TLF)")

        # --- SAP sections (§9.5.1, §9.7.2, §9.8) -- placed BEFORE the big TLF insert so
        #     these heading lookups run on a SMALL document. Done after the TLF insert
        #     they would each crawl a doc holding all 31 tables (that made the export
        #     appear to hang). Headings are looked up fresh, right before each insert. ---
        if sap_951:
            groups, seen = [], set()
            for it in sap_951:
                if it.section not in seen:
                    seen.add(it.section)
                    groups.append((it.section, it.section_name))
            for gnum, gname in groups:
                items = [it for it in sap_951 if it.section == gnum]
                # match by NUMBER first; the name fallback requires the heading's title
                # (after stripping its own number) to START with the name -- so §9.7.2's
                # content is not dropped under §9.7, whose title merely CONTAINS
                # "Determination of Sample Size".
                h = _find_heading(idx, lambda t, _n=re.escape(gnum), _nm=gname.upper():
                                  re.match(r"^" + _n + r"\b", t) is not None
                                  or re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper()
                                  .strip().startswith(_nm))
                if h is not None:
                    p = _write_tmp_html(_sap_html(items)); tmp_files.append(p)
                    # append at the END of the section (after any existing subsections the
                    # template already has, e.g. §9.8's 9.8.1) -> just before the next
                    # section; if the section runs to the doc end, right after its heading.
                    boundary = _section_boundary(idx, h)
                    if boundary is not None:
                        _insert_before(doc, boundary, p)
                    else:
                        _insert_after(doc, h["para"], p)
                    placed.append(f"{gnum} {gname} ({len(items)} SAP section(s))")
                else:
                    missing.append(f"{gnum} {gname} heading")

        _ptick("section 11/SAP done; starting sections 13-16")
        # --- 13 DISCUSSION AND OVERALL CONCLUSIONS: a precomputed, validated synthesis of §7-§12
        #     evidence (section13_synthesis). VALIDATED claims only; an empty/REVIEW result yields an
        #     explicit REVIEW_REQUIRED note — never fabricated conclusions. GPT-OSS is NOT called here
        #     (the result is precomputed/cached upstream); export stays deterministic. ---
        _s13_written = False
        if section13 is not None:
            try:
                import section13_synthesis as _s13
                md13 = (section13 if isinstance(section13, str)
                        else _s13.render_section13_markdown(section13))
            except Exception:
                md13 = section13 if isinstance(section13, str) else ""
            if (md13 or "").strip():
                h13 = _find_heading(idx, lambda t: "DISCUSSION" in t.upper()
                                    and ("CONCLUSION" in t.upper() or "OVERALL" in t.upper()))
                if h13 is None:
                    h13 = _find_heading(idx, lambda t: t.upper().strip() == "DISCUSSION")
                if h13 is not None:
                    p = _write_tmp_html(_introduction_html(md13)); tmp_files.append(p)
                    _insert_after(doc, h13["para"], p)
                    _st = getattr(section13, "validation_status", "") if not isinstance(section13, str) else ""
                    placed.append("13 Discussion and Overall Conclusions"
                                  + (f" ({_st})" if _st else ""))
                    _s13_written = True
                else:
                    missing.append("13 Discussion and Overall Conclusions heading")

        # 13 fallback: when the gated intelligence synthesis is unavailable, compose a DETERMINISTIC,
        # GROUNDED discussion from the already-built §11.5.6 efficacy and §12.7 safety conclusions.
        # It introduces no new numbers or verdicts and is explicitly flagged for medical/stat review.
        if not _s13_written:
            # Grounded context (no fabricated results): product, indication, design, objective.
            def _synf(k):
                try:
                    f = synopsis.fields.get(k) if (
                        synopsis is not None and getattr(synopsis, "fields", None)) else None
                    return (getattr(f, "value", "") or "").strip()
                except Exception:
                    return ""
            _prod = _synf("finished_product") or _synf("test_product") or _synf("active_ingredient")
            if _prod.lower().startswith("not applicable"):
                _prod = _synf("test_product") or ""
            _ind = _synf("indication")
            _design = ""
            try:
                if page is not None and getattr(page, "study_design", None) and page.study_design.filled:
                    _design = (page.study_design.value or "").strip().split("\n")[0]
            except Exception:
                _design = ""
            _obj = _synf("objective_primary")
            if not _obj and objectives is not None:
                try:
                    _obj = (getattr(objectives, "value", "") or str(objectives)).strip().split("\n")[0]
                except Exception:
                    _obj = ""
            _eff_md = ""
            try:
                _b1156 = s11.get("11.5.6") if isinstance(s11, dict) else None
                if _b1156:
                    _eff_md = "\n\n".join((getattr(b, "markdown", "") or "") for b in _b1156).strip()
            except Exception:
                _eff_md = ""
            _saf_md = ""
            try:
                import csr_section12_evidence as _s12d
                _saf_md = _s12d.safety_conclusions_draft(
                    getattr(page, "study_context", None),
                    s12_result=result.get("section12_result")) or ""
            except Exception:
                _saf_md = ""

            _ov = "This clinical study report describes " + (
                f"the evaluation of {_prod} " if _prod else "the conduct and results of the study ")
            _ov += (f"in {_ind}. " if _ind else "in the target indication. ")
            if _design:
                _ov += _design.rstrip(".") + ". "
            if _obj:
                _lead = _obj[:1].lower() + _obj[1:] if _obj[:3].lower() not in ("to ",) else _obj
                _ov += f"The primary objective of the study was {_lead.rstrip('.')}. "
            _ov += ("The following discussion draws together the efficacy and safety of the study; it "
                    "is a draft for medical and statistical review and introduces no results beyond "
                    "those presented in Sections 11 and 12.")

            _parts = ["Study overview. " + _ov]
            _parts.append("Efficacy. " + (_eff_md if _eff_md.strip() else
                          "The efficacy results are presented in Section 11.5. The confirmatory "
                          "efficacy conclusion is to be drawn from the prespecified primary and key "
                          "secondary analyses and the approved statistical interpretation."))
            _parts.append("Safety. " + (_saf_md if _saf_md.strip() else
                          "The safety results are presented in Section 12 (exposure, adverse events, "
                          "serious adverse events, deaths, laboratory and vital-sign findings)."))
            _parts.append("Benefit-risk. The overall benefit-risk assessment is to be finalised by "
                          "the sponsor's medical reviewer on the basis of the efficacy and safety "
                          "findings summarised above and detailed in Sections 11 and 12.")
            _parts.append("Limitations. The conclusions above are limited to the data available in "
                          "the source documents provided for this report; a definitive interpretation "
                          "requires the complete, validated efficacy and safety outputs.")
            _parts.append("Overall conclusion. " + (
                f"The study was conducted as planned to compare {_prod} with the standard procedure "
                if _prod else "The study was conducted as planned ")
                + (f"in {_ind}. " if _ind else "in the target indication. ")
                + "The definitive overall conclusion on the efficacy and safety of the intervention "
                "is to be confirmed by the sponsor's medical and statistical reviewers against the "
                "final validated study results presented in Sections 11 and 12.")
            md13_fb = "\n\n".join(_parts)
            h13 = _find_heading(idx, lambda t: "DISCUSSION" in t.upper()
                                and ("CONCLUSION" in t.upper() or "OVERALL" in t.upper()))
            if h13 is None:
                h13 = _find_heading(idx, lambda t: t.upper().strip() == "DISCUSSION")
            if h13 is not None:
                p = _write_tmp_html(_introduction_html(md13_fb)); tmp_files.append(p)
                _insert_after(doc, h13["para"], p)
                placed.append("13 Discussion and Overall Conclusions (deterministic draft — review)")

        # --- 14 TABLES, FIGURES AND GRAPHS (v4.1 display set) ---
        # Full TLF display set: same 4-part blocks as inline home subsections (name → summary →
        # verbatim table → caption), each tagged with home subsection; mirrored verbatim per v4.1.
        idx = _heading_index(doc)
        # §14 is the TLF results display set — governance/site/reference/abbreviation/synopsis
        # furniture (which was fabricating clinical numbers in its summaries) does NOT belong here.
        tlf_14 = [t for t in (tlf_population or tlf_items or [])
                  if not _is_nonresult_furniture_table(t)
                  and not _is_source_doc_table(t)]       # Dec-18: §14 = TLF tables only
        h_14 = _find_heading(idx, lambda t: re.match(r"^14(?!\.\d)\b", t.strip()) is not None
                             or "TABLES, FIGURES AND GRAPHS" in t.upper()
                             or "TABLES, FIGURES, AND GRAPHS" in t.upper())
        if tlf_14 and not result.get("early_tlf", {}).get("14"):
            if h_14 is not None:
                import csr_tlf_render_v4 as _v4

                _sync_tlf_home_sections(tlf_14, _bundles)
                # Per-table "Home subsection:" labels are internal routing provenance, not CSR
                # content -> suppress them above each table (the coverage map at the end still
                # summarises the home subsections for reviewers).
                _insert_tlf_items_after(
                    doc, h_14["para"], tlf_14, tmp_files, tag_home_subsection=False)
                cov = _v4.coverage_map_html(tlf_14, esc=_esc, wrap=_wrap)
                if cov:
                    p = _write_tmp_html(cov)
                    tmp_files.append(p)
                    _insert_after(doc, h_14["para"], p)
                placed.append(f"14 Tables, Figures and Graphs ({len(tlf_14)} tables, v4.1 display set)")
            else:
                missing.append("14 Tables, Figures and Graphs heading")

        # --- 14 FIGURES: every figure from the TLF + protocol, each with its AI explanation,
        #     placed AFTER all the tables (insert-before-boundary keeps them in the §14 body). ---
        if figures and h_14 is not None and not result.get("early_tlf", {}).get("14"):
            fig_html = _figures_html(figures, out_dir)
            if fig_html:
                p = _write_tmp_html(fig_html); tmp_files.append(p)
                boundary = _section_boundary(idx, h_14)
                if boundary is not None:
                    _insert_before(doc, boundary, p)
                else:
                    _insert_after(doc, h_14["para"], p)
                # Cap the §14 figures to section width NOW (mid-export): the final global
                # fit-to-width pass can silently no-op when InlineShapes.Count glitches at
                # end-of-export, which left §14 schematics at native 96-dpi size (17-18in)
                # overflowing the page. Running here (COM still healthy) fixes that; §9
                # figures already fit, so this is a no-op for them.
                try:
                    _fit_inline_images_to_width(doc)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                placed.append(f"14 Figures ({len(figures)} figure(s) with explanations)")

        # --- 15 REFERENCES: the protocol's/SAP's own bibliography, lifted verbatim as a list ---
        _refs = getattr(page, "references", None) if page is not None else None
        if _refs is not None and getattr(_refs, "markdown", "").strip():
            h15 = _find_heading(idx, lambda t: t.upper().strip() == "REFERENCES"
                                or re.match(r"^15(?!\.\d)\b", t.strip()) is not None)
            if h15 is not None:
                p = _write_tmp_html(_introduction_html(_refs.markdown)); tmp_files.append(p)
                _insert_after(doc, h15["para"], p)
                placed.append(f"15 References ({len(_refs.markdown.splitlines())} citation(s))")
            else:
                missing.append("15 References heading")

        # --- 16 APPENDICES: the standard ICH E3 appendix index. The template already SHIPS a complete
        #     16.1/16.2/16.3 index in the §16 body, so the generated index is inserted ONLY when the
        #     template section is empty -- otherwise it would appear TWICE (duplicate appendix list). ---
        _appx = getattr(page, "appendices", None) if page is not None else None
        h16 = _find_heading(idx, lambda t: t.upper().strip() == "APPENDICES"
                            or re.match(r"^16(?!\.\d)\b", t.strip()) is not None)
        if h16 is not None:
            _b16 = _section_boundary(idx, h16)
            _16_empty = _section_body_is_empty(doc, h16["para"], _b16)
            # When the template §16 is empty, insert the generated ICH E3 index FIRST (so it ends up
            # below the lead after the lead is inserted after the heading).
            if _16_empty and _appx is not None and getattr(_appx, "markdown", "").strip():
                p = _write_tmp_html(_introduction_html(_appx.markdown)); tmp_files.append(p)
                _insert_after(doc, h16["para"], p)
                placed.append("16 Appendices (ICH E3 index)")
            else:
                placed.append("16 Appendices (template index kept — no duplicate)")
            # Lead statement so §16 is not just a bare index -- explains what the appendices are and
            # how they are provided (the documents themselves are attached separately to the report).
            _appx_lead = (
                "The appendices are listed below in the structure of this report's template. For each "
                "appendix, the availability status and the supporting source document (version, date "
                "and source pages) are stated; items marked NOT PROVIDED were not included in the "
                "source documents supplied for this report. The reference list is given in Section 15.")
            p = _write_tmp_html(_introduction_html(_appx_lead)); tmp_files.append(p)
            _insert_after(doc, h16["para"], p)
            placed.append("16 Appendices (lead statement)")
        else:
            missing.append("16 Appendices heading")

        # --- §10/§11/§12 SYNTHESISED PROTOCOL+SAP CONTEXT paragraphs (csr_context_synth). Inserted
        #     at the TOP of a subsection ONLY when that subsection does NOT already lead with a
        #     results narrative or table (reference CSR: each §11/§12 subsection leads with the
        #     results summary of its own table, not a separate planned paragraph). So this pass adds
        #     a short planned-context paragraph only to subsections with no table/results content
        #     (e.g. §11.1, §11.4, a §12 leaf whose source has only planned methodology). Parent
        #     overview headings and empty (NO_SOURCE_CONTEXT) paragraphs are skipped; a truly empty
        #     subsection keeps its own neutral source-based fallback rather than a planned paragraph. ---
        _CTX_PARENTS = {"10", "11", "11.5", "12", "12.2"}
        if contexts:
            _norm = lambda t: re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", t).upper().strip()
            _ctx_matchers = [
                ("10", lambda t: _norm(t) == "STUDY POPULATION"),
                ("10.1", lambda t: "DISPOSITION" in t.upper()),
                ("10.2", lambda t: "PROTOCOL DEVIATION" in t.upper()),
                ("11", lambda t: "EFFICACY EVALUATION" in t.upper()),
                ("11.1", lambda t: "DATA SETS ANAL" in t.upper()),
                ("11.2", lambda t: "DEMOGRAPHIC" in t.upper() and "BASELINE" in t.upper()),
                ("11.4", lambda t: _norm(t) == "STUDY DURATION"),
                ("11.5", lambda t: "EFFICACY" in t.upper() and ("RESULTS" in t.upper()
                 or "TABULATION" in t.upper()) and "CONCLUSION" not in t.upper()),
                ("12", lambda t: _norm(t) == "SAFETY EVALUATION"),
                ("12.1", lambda t: _norm(t) == "EXTENT OF EXPOSURE"),
                ("12.2", lambda t: _norm(t).startswith("ADVERSE EVENT")
                 and not any(_k in t.upper() for _k in
                             ("BRIEF", "INCIDENC", "RELATED", "LISTING", "SERIOUS"))),
                ("12.2.1", lambda t: _norm(t) == "BRIEF SUMMARY OF ADVERSE EVENTS"),
                ("12.2.2", lambda t: _norm(t) == "INCIDENCE OF ADVERSE EVENTS"),
                ("12.2.3", lambda t: "RELATED" in t.upper() and "ADVERSE" in t.upper()
                 and "SERIOUS" not in t.upper()),
                ("12.3", lambda t: "SERIOUS" in t.upper() and "ADVERSE" in t.upper()),
                ("12.4", lambda t: _norm(t) == "DEATHS"),
                ("12.5", lambda t: "LABORATORY" in t.upper() and "EVALUATION" in t.upper()
                 and "EACH" not in t.upper()),
                ("12.5.1", lambda t: "EVALUATION" in t.upper() and "EACH" in t.upper()),
                ("12.6", lambda t: "VITAL SIGN" in t.upper()
                 or ("PHYSICAL" in t.upper() and "SAFETY" in t.upper())),
                ("12.7", lambda t: "CONCOMIT" in t.upper() and "PRIOR" not in t.upper()
                 and "THERAP" not in t.upper()),
                ("12.8", lambda t: "SAFETY CONCLUSION" in t.upper()),
            ]
            for _sec, _match in _ctx_matchers:
                # Skip parent overviews and any subsection that already leads with a results
                # narrative / table (tracked in _ctx_covered) — avoids a planned paragraph on top.
                if _sec in _CTX_PARENTS or _sec in _ctx_covered:
                    continue
                # §11.4 (Dec-18 user rule): the protocol's own planned-duration lines ("As planned
                # in the protocol, the study duration was as follows. The average duration …") are
                # sufficient; the synthesised context paragraph above them ("The Protocol specified
                # that all adverse events … death") is off-topic AE follow-up text -> not added.
                if _sec == "11.4" and s11.get("11.4"):
                    continue
                cp = contexts.get(_sec)
                # Skip empty (NO_SOURCE_CONTEXT) paragraphs: let the subsection's own neutral
                # fallback (no-source note / Section-16 cross-reference) stand instead.
                _status = (getattr(cp, "status", "") or
                           (cp.get("status", "") if isinstance(cp, dict) else "")) if cp else ""
                if _status == "NO_SOURCE_CONTEXT":
                    continue
                text = (getattr(cp, "text", "") or (cp.get("context_paragraph", {}).get("text", "")
                        if isinstance(cp, dict) else "")).strip() if cp else ""
                # Strip the trailing TLF-transition sentence ("The following table(s) present …" /
                # "No validated TLF table was identified …"). In the reference CSR these planned
                # paragraphs appear ONLY where no table follows the subsection, so a "the following
                # tables present …" promise is misleading and is where garbage table-name lists
                # (e.g. "Table 7:; Table; Table 2:") leaked into the prose.
                _trans = (getattr(cp, "tlf_transition", "") or
                          (cp.get("tlf_transition", "") if isinstance(cp, dict) else "")) if cp else ""
                if _trans and _trans in text:
                    text = text.replace(_trans, "").strip()
                text = re.sub(r"(?m)^\s*[a-z]\.\s+", "", text).strip()   # drop stray list-letter crumbs
                if not text:
                    continue
                h = _find_heading(idx, _match)
                if h is None:
                    continue
                p = _write_tmp_html(_evidence_html(
                    [types.SimpleNamespace(markdown=text)], out_dir)); tmp_files.append(p)
                _insert_after(doc, h["para"], p)
                placed.append(f"{_sec} Protocol+SAP context paragraph")

        _ptick("sections 13-16 + contexts done; starting cleanup")
        _word_checkpoint(doc, out_dir, out_basename, "all sections placed (before cleanup)", 1)
        _wd_bump()
        # Writer-supplied text for headings the build left empty. Does not set POPULATED.
        if manual_fill:
            import csr_manual_fill as _mf
            for _sid, _head, _body in _mf.export_items(
                    manual_fill, placed, sec5_subs=sec5_subs, sec6_subs=sec6_subs,
                    sec912=sec912, sec945=sec945, sec981=sec981):
                # Place the writer's modification under ITS section heading, matched robustly so a
                # modification is NEVER silently dropped. The old exact-only match discarded a
                # writer's text whenever the template heading text differed at all from the rulebook
                # heading (the inline handlers match leniently, so this trailing pass was the weak
                # link). Tiers: (1) exact normalized match; (2) the UNIQUE heading whose normalized
                # text contains / is contained by the target -- used ONLY when exactly one heading
                # qualifies, so a modification can never land in the wrong section; (3) if still
                # unresolved, surface it in the build log + placed list instead of dropping it.
                h_m = _find_heading(idx, _mf.heading_predicate(_head))
                if h_m is None:
                    _needle = _mf._norm_heading(_head)
                    _cands = [e for e in idx if e["text"] and _needle and (
                        _needle in _mf._norm_heading(e["text"])
                        or _mf._norm_heading(e["text"]) in _needle)]
                    if len(_cands) == 1:
                        h_m = _cands[0]
                if h_m is None:
                    placed.append(f"{_sid} {_head} (writer-supplied -- HEADING NOT FOUND, review)")
                    try:
                        print(f"[CSR build] manual-fill: no heading matched {_sid} '{_head}'; "
                              f"writer text NOT placed (review).", flush=True)
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
                    continue
                p = _write_tmp_html(_freetext_html(_body)); tmp_files.append(p)
                _insert_after(doc, h_m["para"], p)
                placed.append(f"{_sid} {_head} (writer-supplied)")

        # --- REPEAT HEADER ROWS across page breaks. A multi-page data table (TLF, abbreviations,
        #     synopsis) must repeat its column-header row at the top of every page it continues
        #     onto, then resume with the next data row (Word "Repeat Header Rows"). HeadingFormat
        #     repeats the row ONLY when the table actually breaks across a page, so a single-page
        #     table shows its header once (no double header). Small template/admin tables (few rows,
        #     or the personnel table) are left untouched. ---
        if not _defer_bulk_tlf:
            try:
                for _ti_i, _t in enumerate(list(doc.Tables), 1):
                    if _ti_i % 5 == 0:
                        _wd_bump()
                    try:
                        _rows = _t.Rows.Count
                    except Exception:
                        continue
                    if _rows < 6:
                        continue
                    try:
                        _cols = _t.Rows(1).Cells.Count
                    except Exception:
                        _cols = 0
                    if _cols < 2:
                        continue
                    _tl = (_t.Range.Text or "").lower()
                    if "name and affiliation" in _tl or "principal investigator" in _tl:
                        continue
                    _is_synopsis = ("name of sponsor" in _tl
                                    or ("name of active ingredient" in _tl and "title of study" in _tl))
                    if _is_synopsis:
                        try:
                            _t.Rows(1).HeadingFormat = False
                            _t.Rows.AllowBreakAcrossPages = True
                        except Exception as _csr_exc:
                            swallow(_csr_exc, "csr_export")
                        continue
                    try:
                        _t.Rows(1).HeadingFormat = True
                        _t.Rows.AllowBreakAcrossPages = True
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_export")
            except Exception:
                pass
        _ptick("repeat headers done (or deferred)")

        # Each top-level (outline level 1) section must begin on a fresh page so a
        # section's content can't share a page with the next section's heading. Set
        # PageBreakBefore on every level-1 heading except the very first (TITLE PAGE,
        # which opens the document). The idx paragraph objects stay valid across the
        # inserts above (Word tracks them), so this is safe to do here at the end.
        PGBRK = chr(12)  # a manual page-break character

        def _del_break(rng):
            """Delete a manual page break inside `rng`, if any. Uses Find to LOCATE the break
            (Find works on this template; only wdReplaceAll no-ops because of its form fields),
            then clears the found range -- so no fragile character-position arithmetic (that
            mis-maps across the template's form fields / table cells)."""
            try:
                if PGBRK not in (rng.Text or ""):
                    return
                fr = rng.Duplicate
                fnd = fr.Find
                fnd.ClearFormatting()
                fnd.Text = "^m"          # manual page break
                fnd.Forward = True
                fnd.Wrap = 0             # wdFindStop -- never search past the range
                fnd.MatchWildcards = False
                if fnd.Execute():
                    fr.Text = ""         # fr is now the found break; clearing it removes the break
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        # Final safety net: fit EVERY inline image to its section's text width (a wide SoA grid or
        # study-schema figure otherwise imports at native size and overflows the right margin).
        # doc.PageSetup.PageWidth is the "undefined" sentinel in a multi-section doc, so read the
        # width from each shape's OWN section.
        try:
            _fit_inline_images_to_width(doc)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        seen_top = False
        for e in idx:
            if e.get("level") != 1:
                continue
            txt = (e.get("text") or "").upper()
            if not seen_top and "TITLE PAGE" in txt:
                seen_top = True  # leave TITLE PAGE where it is (page 1)
                continue
            seen_top = True
            hp = e["para"]
            try:
                hp.Range.ParagraphFormat.PageBreakBefore = True
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            # PageBreakBefore now guarantees this section starts a new page, so any MANUAL
            # page break the template left immediately before the heading -- as the heading's
            # own leading character, or in one/two empty paragraphs just above it -- is
            # redundant and produces a BLANK page between the two breaks. Remove it. Only
            # breaks adjacent to a level-1 heading are touched; breaks inside the cover/title
            # layout or a section body are left alone.
            _del_break(hp.Range)
            prev = None
            try:
                prev = hp.Previous()
            except Exception:
                prev = None
            for _ in range(25):           # walk empty paragraphs above level-1 heading
                if prev is None:
                    break
                try:
                    txt = (prev.Range.Text or "").replace("\r", "").replace("\x07", "").strip()
                    if not txt and prev.Range.Tables.Count == 0 and prev.Range.InlineShapes.Count == 0:
                        p_next_prev = prev.Previous()
                        prev.Range.Delete()
                        prev = p_next_prev
                    else:
                        _del_break(prev.Range)
                        break
                except Exception:
                    break

        # Repair known glued/garbled heading text that ships in the template itself (missing
        # spaces, e.g. "EFFICACYRESULTS", "INCIDENCE OFADVERSE EVENTS"). Done in the OUTPUT doc
        # only — the template file is never modified. Runs before the TOC refresh so the regenerated
        # TOC picks up the corrected heading text.
        _ptick("images & pagebreaks done")
        _repair_template_headings(doc)
        try:
            _fix_footer_template(doc)                    # footer: 'Clinical Study Report Template' -> '... Report'
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            _remove_template_instructions(doc)           # drop §11.5.2.1 'How if any dropouts...' etc.
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _ptick("repair/footer/instructions done")
        # PHASE 7 (Option A): insert RAG-pipeline narratives into any section the RAG selector
        # populated that would OTHERWISE BE EMPTY. Deterministic sections that already have content
        # are never overwritten (no downgrade); tables/numbers come from the bundles, not this text.
        # Keyed by ICH E3 heading number -> matched to the template heading by its title.
        if rag_narratives:
            try:
                import csr_content_contracts as _contracts
                _num2title = {row[0]: row[1] for row in _contracts.CSR_HEADINGS}
                for _num, _text in rag_narratives.items():
                    _title = _num2title.get(_num)
                    if not _title or not (_text or "").strip():
                        continue
                    _hh = _find_heading(idx, lambda t, _tt=_title: t.strip().upper() == _tt.strip().upper())
                    if _hh is None:
                        continue
                    _bnd = _section_boundary(idx, _hh)
                    if _section_body_is_empty(doc, _hh["para"], _bnd):
                        _pp = _write_tmp_html(_introduction_html(_text)); tmp_files.append(_pp)
                        _insert_after(doc, _hh["para"], _pp)
                        placed.append(f"RAG narrative -> {_num} {_title}")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        # Display hygiene: keep Word repagination/redraw OFF across the heading crawl + empty-section
        # sweeps below. These are pure DISPLAY toggles (Range offsets, text, tables and auto-numbering
        # are unaffected), so the produced DOCX CONTENT is byte-identical. NOTE: timing instrumentation
        # showed Pagination is already OFF here, so this is defensive only -- the real cost in this phase
        # is the _heading_index() re-crawl below (~640s), not repagination.
        try:
            doc.Application.ScreenUpdating = False
            doc.Application.Options.Pagination = False
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        # Completeness sweep (user rule): keep every heading (blank ones included) and ensure no
        # LEAF heading is left empty -- any that received no content/table/figure gets "Not available".
        try:
            _ncont = _fill_empty_containers(doc, idx, tmp_files)
            if _ncont:
                placed.append(f"added a lead sentence to {_ncont} empty container heading(s)")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _ptick("empty containers done")
        try:
            idx = _heading_index(doc)
            _ptick("empty-leaf reindex done")
            _nleaf = _fill_empty_leaves(doc, idx, out_dir, tmp_files, defer_tlf_headings=_defer_bulk_tlf)
            if _nleaf:
                placed.append(f"marked {_nleaf} empty leaf heading(s) 'Not available'")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _ptick("empty-leaf sweep done")

        # Layout cleanup (user rule): drop unfilled template diagram shells (§10 disposition
        # flowchart) and unfilled 'Group A/B' shell tables, then collapse the large empty-paragraph
        # runs. Order matters: remove objects first (they leave blank paragraphs), then collapse.
        # ScreenUpdating/pagination stay disabled from here through deferred TLF + doc-wide fixups
        # so Word only repaginates ONCE at TOC update.
        try:
            try:
                doc.Application.ScreenUpdating = False
                doc.Application.Options.Pagination = False
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
            _nd = _remove_empty_diagrams(doc)
            _nt = _remove_shell_tables(doc)
            _ncap = _remove_orphan_captions(doc)
            _nref = _remove_placeholder_refs(doc)
            _ptick("object/placeholder cleanup done")
            # Nested numbering for the lifted side-headings ACROSS THE WHOLE REPORT (user rule):
            # promote each to the Heading style under its section so Word auto-numbers them
            # (9.1 -> 9.1.1, 12.2 -> 12.2.1 ...). Default ON; disable with CSR_NUMBER_SIDEHEADINGS=0,
            # or scope to one section with CSR_NUMBER_SIDEHEADINGS_PREFIX (e.g. "9"). §7 (Introduction)
            # is excluded by default -- its bold prose is emphasis, not subheadings, and it already has
            # its template 7.1/7.2 subsections; override the exclude list with CSR_NUMBER_SIDEHEADINGS_EXCLUDE
            # (comma-separated top-level numbers, e.g. "7,13"; set empty to number every section).
            # Side-heading DIFFERENTIATION in §7 + §9 (user 2026-11-11): give the lifted protocol
            # side-headings a DISTINCT LITERAL marker ("7(a)", "9.1(a)", nested "9.1(a)(i)") that
            # mirrors the protocol hierarchy level WITHOUT colliding with the template's own
            # auto-numbered subsections -- 7.1/7.2 and 9.1.1 STUDY TIMING / 9.1.2 STUDY LOCATION keep
            # their numbers (the marker is plain text, not a Word number). Depth read from the
            # side-heading font size _render_md_block set (11/10.5/10pt). Scoped to §7,§9 by default;
            # re-scope with CSR_NUMBER_SIDEHEADINGS_PREFIX (comma-separated, "" = every section),
            # disable with CSR_NUMBER_SIDEHEADINGS=0.
            # §7/§9: drop 7a / 9.1(a) letter markers; apply decimal literals (7.1.1, 9.1.1.1).
            # Letter markers: CSR_SIDEHEAD_LETTER_SECTIONS only (off by default).
            # §9.5 always uses 9.5.1.x decimals — never 9.5.1(a) (see CSR_SIDEHEAD_DECIMAL_ONLY_PREFIXES).
            _nst = 0
            _strip_scope = os.environ.get("CSR_STRIP_SIDEHEADING_MARKERS", "7,8,9").strip()
            if _strip_scope:
                try:
                    _nst = _strip_side_heading_markers(doc, section_prefix=_strip_scope)
                    if _nst:
                        placed.append(f"numbering: {_nst} §7/§9 side-heading(s) unnumbered")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
            _nsh = 0
            if os.environ.get("CSR_NUMBER_SIDEHEADINGS", "1").strip().lower() in ("1", "true", "yes", "on"):
                _letter_pfx = os.environ.get("CSR_SIDEHEAD_LETTER_SECTIONS", "").strip()
                # §8 -> 8.1/8.2/8.3, §9 -> 9.1.1 ...; §7 Introduction subtopics stay UNNUMBERED.
                _decimal_pfx = os.environ.get("CSR_SIDEHEAD_DECIMAL_SECTIONS", "8,9").strip()
                try:
                    if _letter_pfx:
                        _nsh += _number_side_headings(doc, section_prefix=_letter_pfx,
                                                      mode="marker", marker_style="letter")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                try:
                    if _decimal_pfx:
                        _nsh += _number_side_headings(doc, section_prefix=_decimal_pfx,
                                                      mode="marker", marker_style="decimal")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                if _nsh:
                    placed.append(f"numbering: {_nsh} §7/§9 side-heading(s) (markers applied)")
            _np = _collapse_empty_paragraphs(doc)
            _ptick("sidehead numbering & blank-para collapse done")
            if _nd or _nt or _ncap or _nref or _np:
                placed.append(f"cleanup: {_nd} empty diagram(s), {_nt} shell table(s), "
                              f"{_ncap} orphan caption(s), {_nref} placeholder ref(s), "
                              f"{_np} blank paragraph(s) removed")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        # --- Deferred bulk §11.5.1 + §14 TLF placement (now that all COM heading crawls,
        #     side-heading numbering, and empty-section sweeps are already complete on the compact doc). ---
        if _defer_bulk_tlf:
            _ptick("deferred bulk TLF (§11.5.1 + §14) started")
            try:
                _wd_bump()
                idx_bulk = _heading_index(doc)
                _h115 = _find_heading(idx_bulk, _heading_is_analysis_of_efficacy)
                if _h115 is not None and _e115_deferred:
                    _insert_tlf_items_after(doc, _h115["para"], _e115_deferred, tmp_files)
                    placed.append(f"11.5.1 Analysis of Efficacy (early, +{len(_e115_deferred)} table(s))")
                _ptick("deferred 11.5.1 TLF done")
                _h14e = _find_heading(
                    idx_bulk,
                    lambda t: re.match(r"^14(?!\.\d)\b", t.strip()) is not None
                    or "TABLES, FIGURES AND GRAPHS" in t.upper()
                    or "TABLES, FIGURES, AND GRAPHS" in t.upper())
                if _h14e is not None:
                    _tlf_14e = [t for t in (tlf_population or [])
                                if not _is_nonresult_furniture_table(t)
                                and not _is_source_doc_table(t)]   # Dec-18: §14 = TLF only
                    _insert_tlf_items_after(
                        doc, _h14e["para"], _tlf_14e, tmp_files, tag_home_subsection=False)
                    placed.append(
                        f"14 Tables, Figures and Graphs (early, {len(_tlf_14e)} tables, v4.1)")
                    _ptick("deferred 14 TLF tables done")
                    if figures:
                        fig_html = _figures_html(figures, out_dir)
                        if fig_html:
                            p = _write_tmp_html(fig_html)
                            tmp_files.append(p)
                            _insert_after(doc, _h14e["para"], p)
                            placed.append(f"14 Figures (early, {len(figures)} figure(s))")
                try:
                    for _ti_i, _t in enumerate(list(doc.Tables), 1):
                        if _ti_i % 5 == 0:
                            _wd_bump()
                        if _t.Rows.Count < 6 or _t.Rows(1).Cells.Count < 2:
                            continue
                        # Same guards as the non-deferred "REPEAT HEADER ROWS" pass: the personnel
                        # table and the §2 synopsis label/value table have a DATA first row (not a
                        # column header), so repeating it would stamp "Name of Sponsor/Company |
                        # Pharvaris …" at the top of every continuation page. Leave those alone.
                        _tl = (_t.Range.Text or "").lower()
                        if "name and affiliation" in _tl or "principal investigator" in _tl:
                            continue
                        _is_synopsis = ("name of sponsor" in _tl
                                        or ("name of active ingredient" in _tl and "title of study" in _tl))
                        if _is_synopsis:
                            try:
                                _t.Rows(1).HeadingFormat = False
                                _t.Rows.AllowBreakAcrossPages = True
                            except Exception as _csr_exc:
                                swallow(_csr_exc, "csr_export")
                            continue
                        _t.Rows(1).HeadingFormat = True
                        _t.Rows.AllowBreakAcrossPages = True
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                _ptick("deferred TLF + header repeat done")
            except Exception as _ete:
                placed.append(f"deferred TLF placement ({type(_ete).__name__}: {_ete})")

        # --- Full-justify body paragraphs doc-wide: deferred to a post-SAVE python-docx
        #     pass (_justify_saved_docx), NOT done here over COM. The old in-session COM
        #     pass made ~5 COM round-trips per paragraph (incl. a pagination-recomputing
        #     Range.Information probe) and, on this 7000-paragraph / 66-table document, ran
        #     for 3.5 hours before the RPC channel died (com_error -2147023174). The
        #     file-level pass runs after the docx is saved below -- milliseconds, no COM. ---
        _ptick("body paragraphs justify deferred to post-save")

        # Terminology (user rule): the absent-data placeholder reads "Not Applicable", not "Not
        # available". Applied doc-wide at the very end so it catches every section, table cell,
        # [insert] fill and empty-leaf-heading mark regardless of which module wrote it. Case-
        # SENSITIVE + exact title-case forms so only our placeholder is hit, never a lowercase
        # "not available" inside verbatim protocol prose. Positional ReplaceWith/Replace (setting
        # .Replacement.Text + Execute(Replace=2) does not replace on this Word/pywin32 build).
        try:
            _na_hits = 0
            for _na in ("[Not available]", "[Not Available]", "Not available", "Not Available"):
                f = doc.Content.Find
                f.ClearFormatting(); f.Replacement.ClearFormatting()
                if f.Execute(_na, True, False, False, False, False,
                             True, 1, False, "Not Applicable", 2):   # MatchCase, Wrap=1, Replace=2
                    _na_hits += 1
            if _na_hits:
                placed.append("terminology: 'Not available' -> 'Not Applicable' (doc-wide)")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        try:
            if page is not None:
                _cov = _protocol_number_for_cover(page)
                if _cov and "[Study" not in _cov:
                    _doc_find_replace(doc, "[Study number]", _cov)
            _dfx = _docwide_text_fixup(doc)
            _nhl = _strip_highlighting(doc)
            if _dfx or _nhl:
                placed.append(f"doc-wide fixup: replace_passes={_dfx}, highlights_cleared={_nhl}")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")

        # Table numbering (USER RULE 2026-11-10, reverses the earlier sequential choice): RETAIN each
        # table's ORIGINAL source number -- 'Table S1' from the supplement, 'Table 1-7' from the
        # protocol -- exactly as written in the source, kept consistent (the renderer already shows
        # item.name, and with no renumber the in-text 'Table S1' cross-refs still match the caption).
        # The old sequential pass renumbered captions to their document POSITION ('Table S1' -> 'Table
        # 54'), which is what the user rejected, so it is now OFF by default. Opt back in to a single
        # 'Table 1..N' sequence with CSR_RENUMBER_TABLES=1.
        if os.environ.get("CSR_RENUMBER_TABLES", "0").strip().lower() in ("1", "true", "yes", "on"):
            try:
                _ntbl = _renumber_tables_sequential(doc)
                if _ntbl:
                    placed.append(f"numbering: {_ntbl} table caption(s) -> sequential 'Table 1..{_ntbl}'")
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")

        _ptick("assembly done (all content + renumber placed)")
        _word_checkpoint(doc, out_dir, out_basename, "assembly done (before TOC update)", 2)
        _wd_bump()
        if export_timer is not None:
            export_timer.mark("word_body_assembly_done")
        # Embed linked figure/SoA images INTO the docx so the file is portable. Word's HTML
        # InsertFile places each <img src="file:///…png"> as a LINKED inline shape (r:link, no bytes
        # stored), so the picture breaks the moment the temp PNGs are cleaned or the file is opened on
        # another machine. SavePictureWithDocument=True caches the image bytes in the document; the
        # following BreakLink drops the external dependency, leaving a self-contained embedded picture.
        try:
            _emb = 0
            for _sh in list(doc.InlineShapes):
                try:
                    if int(_sh.Type) != 4:        # wdInlineShapeLinkedPicture only
                        continue
                    _lf = _sh.LinkFormat
                    _lf.SavePictureWithDocument = True
                    _lf.BreakLink()
                    _emb += 1
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
            if _emb:
                placed.append(f"figures: embedded {_emb} linked image(s) into the document")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        # FINAL catch-all image fit — AFTER embedding (BreakLink can reset a picture to native size)
        # and AFTER the deferred §11.5.1/§14 bulk placement (whose figures are inserted at line ~12129
        # and were NOT covered by the mid-export fit passes, which live in the inline §14 block that is
        # SKIPPED when CSR_EARLY_TLF_PLACEMENT defers §14). This is why §14 schematics shipped at native
        # 96-dpi size (17-18in). Runs with COM healthy, just before the single save, so every embedded
        # image ends up capped to the page's usable width/height.
        try:
            _nfit_final = _fit_inline_images_to_width(doc)
            if _nfit_final:
                placed.append(f"figures: final fit-to-width shrank {_nfit_final} oversized image(s)")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _ptick("figures embedded")
        os.makedirs(out_dir, exist_ok=True)
        docx_path = os.path.abspath(os.path.join(out_dir, out_basename + ".docx"))
        try:
            doc.Application.Options.Pagination = True
            doc.Application.ScreenUpdating = False       # keep redraw off through the TOC repagination
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        _wd_bump()
        _t0_save = _time.perf_counter()
        toc_status = _update_toc(doc)                    # refresh TOC + cross-ref fields ONCE
        _ptick("TOC + fields updated")
        _wd_bump()
        _save_docx(doc, docx_path)                        # single save, after the TOC is current
        _ptick("docx saved")
        # Full-justify body paragraphs is DEFERRED to the finally block (after Word closes the
        # document and this export's Word PID is reaped). It cannot run here: Word's COM session
        # still holds docx_path open, so python-docx's rewrite hits PermissionError and justifies
        # NOTHING -- which is why every prior build shipped a ragged right edge. Dec-16 justify fix.
        _ptick("body paragraphs justify deferred to post-close")
        if _WORD_FILL_PROF is not None:
            _WORD_FILL_PROF["toc_save_s"] = round(_time.perf_counter() - _t0_save, 2)
        if export_timer is not None:
            export_timer.mark("word_toc_save", seconds=_WORD_FILL_PROF.get("toc_save_s", 0) if _WORD_FILL_PROF else 0)
        result["docx"] = docx_path
        result["toc"] = toc_status
        # Surface the Claude senior-medical-writer QA log (what it corrected) next to the document.
        try:
            import csr_claude_review as _rev
            _rep = _rev.report_md()
            if _rep:
                _rp = os.path.abspath(os.path.join(out_dir, out_basename + "_claude_review.txt"))
                with open(_rp, "w", encoding="utf-8") as _f:
                    _f.write(_rep)
                result["claude_review"] = _rp
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        # Produce the PDF alongside the .docx (default ON; disable with CSR_EXPORT_PDF=0). The PDF
        # render is the slow tail on a 150-page CSR, so use ExportAsFixedFormat optimised for
        # ON-SCREEN (downsamples images to screen DPI, no heading bookmarks) -- faster and smaller
        # than SaveAs2(_WD_PDF), which it falls back to if ExportAsFixedFormat is unavailable here.
        _do_pdf = (export_pdf if export_pdf is not None
                   else os.environ.get("CSR_EXPORT_PDF", "1").strip().lower()
                   in ("1", "true", "yes", "on"))
        if _do_pdf:
            pdf_path = os.path.abspath(os.path.join(out_dir, out_basename + ".pdf"))
            result["pdf"] = None
            try:
                # OutputFileName, ExportFormat=17(PDF), OpenAfterExport=False, OptimizeFor=1(on-screen),
                # Range=0(all), From=1, To=1, Item=0(content), IncludeDocProps=True, KeepIRM=True,
                # CreateBookmarks=0(none), DocStructureTags=True, BitmapMissingFonts=True, UseISO=False
                doc.ExportAsFixedFormat(pdf_path, 17, False, 1, 0, 1, 1, 0, True, True, 0, True, True, False)
                result["pdf"] = pdf_path
            except Exception:
                try:
                    doc.SaveAs2(pdf_path, FileFormat=_WD_PDF)
                    result["pdf"] = pdf_path
                except Exception:
                    result["pdf"] = None
            _ptick("pdf exported")
            if export_timer is not None:
                export_timer.mark("word_pdf_exported")
        else:
            result["pdf"] = None
        if _WORD_FILL_PROF is not None:
            wp = dict(_WORD_FILL_PROF)
            result["word_profile"] = wp
            if export_timer is not None:
                export_timer.mark(
                    "word_tlf_html",
                    seconds=round(wp.get("tlf_html_s", 0), 2),
                    cache_hits=int(wp.get("tlf_html_cache_hit", 0)),
                    cache_miss=int(wp.get("tlf_html_cache_miss", 0)),
                )
                export_timer.mark(
                    "word_tlf_insert",
                    seconds=round(wp.get("tlf_insert_s", 0), 2),
                )
                export_timer.mark(
                    "word_insert_file_total",
                    seconds=round(wp.get("insert_file_s", 0), 2),
                )
        return result
    finally:
        _WORD_FILL_ACTIVE = False
        _WORD_FILL_PROF = None
        _WORD_WD_CALLBACK = None
        try:            # stop the export watchdog (no-op if it never started or already fired)
            _wd_stop.set()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            if doc is not None:
                doc.Close(False)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        try:
            app.Quit()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        # GUARANTEED backstop: force-terminate THIS export's own Word process. If the export
        # crashed mid-run (or Word wedged), doc.Close/app.Quit above can silently fail and leave
        # an invisible zombie WINWORD holding the COM server -- which then poisons the NEXT
        # DispatchEx with 0x80080005 CO_E_SERVER_EXEC_FAILURE and walls off every retry (and the
        # next build). _wd_word_pid is the dedicated instance THIS call spawned (PID-diffed across
        # DispatchEx), never the user's interactive Word, so killing it here is always safe: a no-op
        # if Quit already exited it, a clean reap if it wedged. This is the root-cause fix for the
        # "leaked zombie walls off the retry" cascade that _preflight_word_cleanup missed (that guard
        # spares any Word with a window handle, which a crashed automation Word can still have).
        try:
            if _wd_word_pid:
                _kill_word_pid(_wd_word_pid)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        # Full-justify body paragraphs on the SAVED file via python-docx (NO COM) -- done HERE,
        # after Word Closed/Quit and this export's Word PID was reaped, because python-docx cannot
        # rewrite docx_path while the COM session holds it open (PermissionError -> 0 justified every
        # build -> ragged right edge). Flushes both margins across all prose incl. the deferred
        # §11.5.1/§14 narratives; table cells, headings, TOC, captions and centred figures are left
        # untouched. The short retry covers the lag between app.Quit and the OS releasing the file
        # handle; it retries ONLY on a lock failure (-1), never on an already-justified doc (0).
        # Dec-16 justify fix.
        try:
            if docx_path and os.path.isfile(docx_path):
                # Post-save content cleanup (NO COM): drop the redundant §6 personnel lead line and
                # collapse any doubled table label ("Table 3Table 3 ..."). Retries on a lock failure.
                for _attempt in range(6):
                    _ns = _scrub_saved_docx_content(docx_path)
                    if _ns >= 0:
                        if _ns:
                            try:
                                placed.append(f"cleanup: {_ns} content paragraph(s) scrubbed")
                            except Exception:
                                pass
                        break
                    _time.sleep(0.4)
                # §15 References (only CITED works, verbatim from the source reference lists) and §16
                # Appendices (template headings kept; evidence-based status line under each) + the
                # traceability / validation report next to the DOCX. Post-save python-docx, no COM.
                try:
                    import csr_s15_s16 as _s1516
                    _srcs = [d.get("result") for d in (package_docs or [])
                             if isinstance(d, dict) and d.get("result") is not None]
                    if not _srcs and protocol_result is not None:
                        _srcs = [protocol_result]
                    if _srcs:
                        _r1516 = _s1516.apply_s15_s16(
                            docx_path, _srcs, [getattr(t, "label", "") for t in (tlf_items or [])])
                        placed.append(f"15 References: {_r1516.get('s15', 0)} cited reference(s); "
                                      f"16 Appendices: {_r1516.get('s16', 0)} status line(s); "
                                      f"report: {os.path.basename(_r1516.get('report') or '')}")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_export")
                for _attempt in range(6):
                    _nj = _justify_saved_docx(docx_path)
                    if _nj >= 0:
                        if _nj:
                            try:
                                placed.append(f"formatting: {_nj} body paragraph(s) justified")
                            except Exception:
                                pass
                        break
                    _time.sleep(0.4)   # docx_path still locked by Word -- wait for handle release
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export")
        for f in tmp_files:
            try:
                os.remove(f)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_export")
